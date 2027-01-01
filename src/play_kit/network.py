"""Networking: programs on several computers that send each other messages.

One program is the `Host`, and the others open a `Connection` to it. Messages are plain
data (what JSON can hold), never code: whatever arrives from outside is checked and can do no
more than be wrong. There are no threads to think of, except for finding and reaching the
host: everything happens in ``update()``, and so do the calls of the program's functions.

A connection is a TCP stream of frames: four bytes of length, one byte that names the kind,
and JSON. Messages sent with ``fast=True`` go as single UDP packets: a random number that the
host gave to this connection, a counter, and JSON. A packet that is lost stays lost, and one
that was overtaken by a newer one is dropped. Where UDP does not get through, they take the
usual way.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import socket
import struct
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from .errors import NetworkError
from .objects import _flag, _shown

Callback = TypeVar("Callback", bound=Callable[..., Any])

DEFAULT_PORT = 50500
SEARCH_PORT = 50499
PROTOCOL = 1

MAX_MESSAGE = 1024 * 1024
"""Bytes of the largest message, as JSON."""
MAX_WAITING = 8 * 1024 * 1024
"""A connection that has this much left to send is given up: the other side is too slow."""
MAX_PACKET = 1200
"""Bytes of the largest UDP packet that every network passes on in one piece."""
_READ_AT_ONCE = 2 * 1024 * 1024  # per connection and update, so that nobody can stall a frame
_HELLO_TIME = 5.0
_PING_TIME = 1.0
SILENCE = 10.0
"""Seconds without any sign of life after which a connection counts as lost."""
_GOODBYE_TIME = 2.0  # for the other side to read what was sent before closing
_CALL_TIME = 1.0  # between the calls of a host on the local network

_FRAME = struct.Struct(">IB")
_PACKET = struct.Struct(">8sI")
_HELLO, _WELCOME, _REFUSE, _MESSAGE, _PING, _PONG, _BYE = range(7)
_CALL = b"play-kit-game"

_now = time.monotonic


def _encode(message: object) -> bytes:
    try:
        data = json.dumps(
            message, separators=(",", ":"), allow_nan=False, ensure_ascii=False
        ).encode()
    except (TypeError, ValueError, RecursionError) as exc:
        raise TypeError(
            "A message can hold numbers, text, True, False, None, lists, and dictionaries with "
            f"text as keys, got {_shown(message)} ({exc})."
        ) from None
    if len(data) > MAX_MESSAGE:
        raise ValueError(f"A message can have at most {MAX_MESSAGE:,} bytes, got {len(data):,}.")
    return data


class _Bad(Exception):
    """The other side sent something that this protocol does not know."""


def _decode(data: bytes) -> Any:
    def refuse(_: str) -> None:
        raise ValueError

    try:
        return json.loads(data.decode(), parse_constant=refuse)
    except (ValueError, RecursionError):
        raise _Bad("unreadable message") from None


def _text(name: str, value: object, longest: int = 80) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be text, got {_shown(value)}.")
    if len(value) > longest:
        raise ValueError(f"{name} can have at most {longest} letters, got {len(value)}.")
    return value


def _port(value: object, *, zero: bool = False) -> int:
    lowest = 0 if zero else 1
    if type(value) is not int or not lowest <= value <= 65535:
        raise ValueError(f"port must be a whole number from 1 to 65535, got {value!r}.")
    return value


class _Stream:
    """A TCP socket that never waits: frames in, frames out."""

    def __init__(self, sock: socket.socket) -> None:
        sock.setblocking(False)
        with contextlib.suppress(OSError):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = sock
        self._incoming = bytearray()
        self._outgoing = bytearray()
        self.heard = _now()

    def send(self, kind: int, data: bytes = b"") -> None:
        """Send a frame, or as much of it as the system takes now. Raises OSError."""
        self._outgoing += _FRAME.pack(len(data), kind) + data
        self.flush()
        if len(self._outgoing) > MAX_WAITING:
            raise OSError("the other side is too slow")

    def flush(self) -> None:
        while self._outgoing:
            try:
                sent = self.sock.send(memoryview(self._outgoing)[: 256 * 1024])
            except (BlockingIOError, InterruptedError):
                return
            del self._outgoing[:sent]

    def receive(self) -> tuple[list[tuple[int, bytes]], bool]:
        """The frames that arrived, and whether the other side is still there.

        Raises OSError, or `_Bad` for data that is not from this protocol."""
        open_ = True
        room = _READ_AT_ONCE
        while room > 0:
            try:
                data = self.sock.recv(min(room, 256 * 1024))
            except (BlockingIOError, InterruptedError):
                break
            if not data:
                open_ = False
                break
            self._incoming += data
            room -= len(data)
            self.heard = _now()
        frames = []
        at = 0
        while len(self._incoming) - at >= _FRAME.size:
            size, kind = _FRAME.unpack_from(self._incoming, at)
            if size > MAX_MESSAGE or kind > _BYE:
                raise _Bad("not a Play-Kit program")
            end = at + _FRAME.size + size
            if len(self._incoming) < end:
                break
            frames.append((kind, bytes(self._incoming[at + _FRAME.size : end])))
            at = end
        del self._incoming[:at]
        return frames, open_

    def finish(self) -> None:
        """Send what is left, and close once the other side has read it.

        Closing while the other side still sends would make its system throw away what it has
        not read yet. So this waits for it to close as well, in a thread, to not hold up the
        program. It is no daemon: a program that ends right away still says goodbye.
        """
        try:
            threading.Thread(target=self._finish, name="play-kit-goodbye").start()
        except RuntimeError:  # Python is shutting down
            self._finish()

    def _finish(self) -> None:
        end = _now() + _GOODBYE_TIME
        with contextlib.suppress(OSError):
            self.sock.settimeout(_GOODBYE_TIME)
            self.sock.sendall(self._outgoing)
            self.sock.shutdown(socket.SHUT_WR)
            while (left := end - _now()) > 0:
                self.sock.settimeout(left)
                if not self.sock.recv(65536):
                    break
        with contextlib.suppress(OSError):
            self.sock.close()


class Connection:
    """The way to another program. Open one to join a game::

        connection = pk.Connection("Space race", "192.168.1.20", name="Ada")

        @connection.on_message
        def receive(message):
            print("The host says", message)

        @app.on_update
        def update(frame):
            connection.update()

    The first word must be the same as the host's. Connecting takes a moment and does not
    hold up the program: messages sent before are kept until then. On the host, each player
    is a `Connection`, too.
    """

    def __init__(
        self, game: str, address: str, *, port: int = DEFAULT_PORT, name: str = ""
    ) -> None:
        self._game = _text("game", game)
        self._address = _text("address", address, 255)
        self._port = _port(port)
        self._name = _text("name", name)
        self._setup()
        self._result: socket.socket | OSError | None = None
        self._early: list[bytes] = []
        self._started = _now()
        threading.Thread(target=self._reach, name="play-kit-connect", daemon=True).start()

    def _setup(self) -> None:
        self._state = "connecting"
        self._reason = ""
        self._own_choice = False  # closed by the program itself, which needs no message
        self._told = False
        self._stream: _Stream | None = None
        self._host: Host | None = None
        self._udp: socket.socket | None = None
        self._udp_address: Any = None  # on the host: where the packets of this player come from
        self._udp_works = False
        self._udp_tries = 0
        self._udp_next = 0.0
        self._token = b""
        self._sent = self._seen = 0
        self._delay: float | None = None
        self._ping_at = 0.0
        self._message_hooks: list[Callable[[Any], object]] = []
        self._open_hooks: list[Callable[[], object]] = []
        self._lost_hooks: list[Callable[[str], object]] = []

    @classmethod
    def _accepted(cls, host: Host, stream: _Stream, address: str, port: int) -> Connection:
        connection = object.__new__(cls)
        connection._game = host._game
        connection._address, connection._port, connection._name = address, port, ""
        connection._setup()
        connection._stream, connection._host = stream, host
        connection._token = secrets.token_bytes(8)
        connection._started = _now()
        return connection

    def _reach(self) -> None:
        """Find and reach the host, in a thread of its own, because both may take long."""
        try:
            sock = socket.create_connection((self._address, self._port), timeout=_HELLO_TIME * 2)
        except OSError as exc:
            self._result = exc
        else:
            self._result = sock
            if self._state == "closed":  # nobody is waiting for it anymore
                sock.close()

    # What it is ------------------------------------------------------------------

    @property
    def name(self) -> str:
        """The name of the player who joined."""
        return self._name

    @property
    def address(self) -> str:
        return self._address

    @property
    def connected(self) -> bool:
        return self._state == "connected"

    @property
    def state(self) -> str:
        """``"connecting"``, ``"connected"``, or ``"closed"``."""
        return self._state

    @property
    def reason(self) -> str:
        """Why it was closed, in plain words. Empty before that."""
        return self._reason

    @property
    def delay(self) -> float | None:
        """Seconds that a message needs to get there, or None if that is not known yet."""
        return self._delay

    # Talking ---------------------------------------------------------------------

    def send(self, message: Any, *, fast: bool = False) -> None:
        """Send numbers, text, lists, or dictionaries. Tuples arrive as lists.

        Messages arrive complete and in order. ``fast=True`` is for what is out of date a
        moment later, such as positions: such a message may get lost, and never holds up
        the next one. Sending on a closed connection does nothing.
        """
        data = _encode(message)
        if self._state == "closed":
            return
        if self._state == "connecting":
            if not fast:
                self._early.append(data)
                if sum(map(len, self._early)) > MAX_WAITING:
                    raise NetworkError("Too many messages were sent before the host answered.")
            return
        if fast and self._udp_works and len(data) + _PACKET.size <= MAX_PACKET:
            self._sent += 1
            self._send_packet(data)
            return
        self._send_frame(_MESSAGE, data)

    def _send_frame(self, kind: int, data: bytes = b"") -> None:
        assert self._stream is not None
        if self._state == "closed":
            return
        try:
            self._stream.send(kind, data)
        except OSError as exc:
            self._fail(f"the connection broke ({exc})")

    def _send_packet(self, data: bytes) -> None:
        packet = _PACKET.pack(self._token, self._sent & 0xFFFFFFFF) + data
        sock = self._udp if self._host is None else self._host._udp
        if sock is not None:
            with contextlib.suppress(OSError):  # as if it were lost on the way
                if self._host is None:
                    sock.send(packet)
                else:
                    sock.sendto(packet, self._udp_address)

    def close(self) -> None:
        """Say goodbye. The other side notices at once."""
        if self._state == "connected":
            self._send_frame(_BYE)
        self._own_choice = self._state != "closed"
        self._end("closed by this program")

    # Functions of the program ----------------------------------------------------

    def on_open(self, function: Callback) -> Callback:
        """Run ``function()`` when the host has answered."""
        self._open_hooks.append(_checked("on_open", function))
        return function

    def on_message(self, function: Callback) -> Callback:
        """Run ``function(message)`` for every message that arrives."""
        self._message_hooks.append(_checked("on_message", function))
        return function

    def on_lost(self, function: Callback) -> Callback:
        """Run ``function(reason)`` when it ends, or when the host could not be reached.

        It does not run after your own ``close()``.
        """
        self._lost_hooks.append(_checked("on_lost", function))
        return function

    # Work ------------------------------------------------------------------------

    def update(self) -> None:
        """Receive what arrived, and call the functions that wait for it. Call it once in
        every update. On the host, ``host.update()`` does this for every player."""
        if self._host is not None:
            raise NetworkError("The connections of a host are updated by host.update().")
        if self._state == "connecting" and self._stream is None:
            self._greet()
        if self._stream is not None:
            for message in self._collect():
                for hook in list(self._message_hooks):
                    if self._own_choice:
                        return
                    hook(message)
        self._tell_lost()

    def _tell_lost(self) -> None:
        if self._state == "closed" and not self._told:
            self._told = True
            if not self._own_choice:
                for hook in list(self._lost_hooks):
                    hook(self._reason)

    def _greet(self) -> None:
        result = self._result
        if result is None:
            return
        if isinstance(result, OSError):
            self._end(f"could not reach {self._address} ({result})")
            return
        self._stream = _Stream(result)
        hello = {"game": self._game, "protocol": PROTOCOL, "name": self._name}
        self._started = _now()
        self._send_frame(_HELLO, _encode(hello))

    def _collect(self) -> list[Any]:
        """Take in everything that arrived. Returns the messages."""
        assert self._stream is not None
        messages: list[Any] = []
        if self._state == "closed":  # the stream belongs to its last thread now
            return messages
        try:
            frames, open_ = self._stream.receive()
            for kind, data in frames:
                self._take(kind, data, messages)
                if self._state == "closed":
                    return messages
            self._stream.flush()
        except _Bad as exc:
            self._fail(f"the other side sent something wrong ({exc})")
            return messages
        except OSError as exc:
            self._fail(f"the connection broke ({exc})")
            return messages
        if self._host is None:
            self._read_packets(messages)
        now = _now()
        if not open_:
            self._fail("the other side is gone")
        elif self._state == "connecting":
            if now - self._started > _HELLO_TIME:
                self._fail("the other side did not answer")
        elif now - self._stream.heard > SILENCE:
            self._fail("nothing was heard for too long")
        elif now >= self._ping_at:
            self._ping_at = now + _PING_TIME
            self._send_frame(_PING, _encode(now))
        if self._host is None and self._state == "connected":
            self._open_fast_way(now)
        return messages

    def _take(self, kind: int, data: bytes, messages: list[Any]) -> None:
        if kind == _MESSAGE and self._state == "connected":
            messages.append(_decode(data))
        elif kind == _PING:
            self._send_frame(_PONG, data)
        elif kind == _PONG:
            sent, now = _decode(data), _now()
            if isinstance(sent, float) and now - 60.0 < sent <= now:
                trip = (now - sent) / 2
                self._delay = trip if self._delay is None else self._delay * 0.8 + trip * 0.2
        elif kind == _BYE:
            self._end("the other side left")
        elif kind == _HELLO and self._host is not None and self._state == "connecting":
            self._host._welcome(self, _decode(data))
        elif kind == _WELCOME and self._host is None and self._state == "connecting":
            self._begin(_decode(data))
        elif kind == _REFUSE and self._host is None:
            answer = _decode(data)
            self._end(answer[:200] if isinstance(answer, str) else "the host refused")
        else:
            raise _Bad("unexpected answer")

    def _begin(self, answer: Any) -> None:
        try:
            self._token = bytes.fromhex(answer["token"])
        except (TypeError, KeyError, ValueError):
            raise _Bad("unexpected answer") from None
        if len(self._token) != 8:
            raise _Bad("unexpected answer")
        self._state = "connected"
        assert self._stream is not None
        try:
            family = self._stream.sock.family
            self._udp = socket.socket(family, socket.SOCK_DGRAM)
            self._udp.setblocking(False)
            self._udp.connect(self._stream.sock.getpeername())
        except OSError:
            self._udp = None
        early, self._early = self._early, []
        for data in early:
            self._send_frame(_MESSAGE, data)
        for hook in list(self._open_hooks):
            hook()

    def _open_fast_way(self, now: float) -> None:
        """Send empty packets until one comes back: only then are packets used."""
        if self._udp_works or self._udp is None or now < self._udp_next or self._udp_tries >= 20:
            return
        self._udp_tries += 1
        self._udp_next = now + 0.25
        self._sent += 1
        self._send_packet(b"")

    def _read_packets(self, messages: list[Any]) -> None:
        if self._udp is None:
            return
        for _ in range(1000):
            try:
                packet = self._udp.recv(65536)
            except OSError:  # nothing more, or nobody listens there
                return
            self._take_packet(packet, messages)

    def _take_packet(self, packet: bytes, messages: list[Any]) -> None:
        if len(packet) < _PACKET.size or self._state != "connected":
            return
        token, number = _PACKET.unpack_from(packet)
        if not secrets.compare_digest(token, self._token):
            return
        self._udp_works = True
        # Counted around the clock: a difference of less than half of it is newer.
        if (number - self._seen) & 0xFFFFFFFF >= 0x80000000 or number == self._seen:
            return
        self._seen = number
        if len(packet) > _PACKET.size:
            with contextlib.suppress(_Bad):
                messages.append(_decode(packet[_PACKET.size :]))

    def _fail(self, reason: str) -> None:
        if self._state != "closed":
            self._end(reason)

    def _end(self, reason: str) -> None:
        if self._state == "closed":
            return
        self._state, self._reason = "closed", reason
        if self._stream is not None:
            self._stream.finish()
        elif isinstance(self._result, socket.socket):
            self._result.close()
        if self._udp is not None:
            self._udp.close()
            self._udp = None

    def __repr__(self) -> str:
        who = f"{self._name!r} at " if self._name else ""
        return f"<Connection to {who}{self._address}, {self._state}>"


class Host:
    """Lets other programs join, on the local network or, with some setup, from anywhere::

        host = pk.Host("Space race")

        @host.on_join
        def joined(player):
            player.send({"hello": player.name})

        @host.on_message
        def receive(player, message):
            host.send({"from": player.name, "text": message})

        @app.on_update
        def update(frame):
            host.update()

    ``game`` names the game: only programs with the same name can join. Keep in mind that
    messages are not encrypted, and that anyone on the network can join.
    """

    def __init__(
        self,
        game: str,
        *,
        port: int = DEFAULT_PORT,
        most: int = 16,
        only_here: bool = False,
        findable: bool = True,
    ) -> None:
        self._game = _text("game", game)
        _port(port, zero=True)
        if type(most) is not int or most < 1:
            raise ValueError(f"most must be a whole number of at least 1, got {most!r}.")
        self._most = most
        self._udp: socket.socket | None = None
        self._call: socket.socket | None = None
        self._call_at = 0.0
        self._only_here = _flag("only_here", only_here)
        self._findable = _flag("findable", findable)
        self._players: list[Connection] = []
        self._waiting: list[Connection] = []
        self._join_hooks: list[Callable[[Connection], object]] = []
        self._leave_hooks: list[Callable[[Connection], object]] = []
        self._message_hooks: list[Callable[[Connection, Any], object]] = []
        self._new: list[Connection] = []
        self._open = True
        where = "127.0.0.1" if only_here else ""
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if sys.platform != "win32":  # there it would let two hosts share a port
                self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._listener.bind((where, port))
            self._listener.listen(16)
            self._listener.setblocking(False)
            self._port = int(self._listener.getsockname()[1])
        except OSError as exc:
            self._listener.close()
            raise NetworkError(
                f"Could not host on port {port}: {exc}. Is another host running? "
                "Choose another port, and the same one for the players."
            ) from exc
        try:
            self._udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._udp.setblocking(False)
            self._udp.bind((where, self._port))
        except OSError:  # then every message takes the usual way
            if self._udp is not None:
                self._udp.close()
            self._udp = None

    @property
    def port(self) -> int:
        return self._port

    @property
    def address(self) -> str:
        """The address of this computer on the local network, to tell the other players."""
        if self._only_here:
            return "127.0.0.1"
        with (
            contextlib.suppress(OSError),
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe,
        ):
            probe.connect(("192.0.2.1", 9))  # sends nothing: it only picks the way out
            return str(probe.getsockname()[0])
        return "127.0.0.1"

    @property
    def players(self) -> tuple[Connection, ...]:
        """Everyone who is connected, in the order in which they joined."""
        return tuple(self._players)

    def send(self, message: Any, *, fast: bool = False, but: Connection | None = None) -> None:
        """Send a message to every player, or to all ``but`` one. See `Connection.send`."""
        _encode(message)  # so that a mistake shows even while nobody is connected
        for player in self.players:
            if player is not but:
                player.send(message, fast=fast)

    def on_join(self, function: Callback) -> Callback:
        """Run ``function(player)`` when someone has joined."""
        self._join_hooks.append(_checked("on_join", function))
        return function

    def on_leave(self, function: Callback) -> Callback:
        """Run ``function(player)`` when someone is gone. ``player.reason`` says why."""
        self._leave_hooks.append(_checked("on_leave", function))
        return function

    def on_message(self, function: Callback) -> Callback:
        """Run ``function(player, message)`` for every message that arrives.

        Players can send anything. Check a message before you rely on it.
        """
        self._message_hooks.append(_checked("on_message", function))
        return function

    def update(self) -> None:
        """Let players in, and receive what they sent. Call it once in every update."""
        if not self._open:
            return
        self._accept()
        packets: dict[int, list[Any]] = {}
        self._read_packets(packets)
        self._call_out()
        for connection in list(self._waiting):
            messages = connection._collect()
            if connection._state != "connecting":
                self._waiting.remove(connection)
            if connection in self._new:
                self._new.remove(connection)
                self._players.append(connection)
                for join in list(self._join_hooks):
                    join(connection)
                self._pass_on(connection, messages)
        for player in self.players:
            if player._state == "connected":
                self._pass_on(player, player._collect() + packets.get(id(player), []))
        for player in self.players:
            if player._state == "closed":
                self._players.remove(player)
                for leave in list(self._leave_hooks):
                    leave(player)

    def _pass_on(self, player: Connection, messages: list[Any]) -> None:
        for message in messages:
            for hook in list(self._message_hooks):
                if self._open and not player._own_choice:
                    hook(player, message)

    def _accept(self) -> None:
        for _ in range(16):
            try:
                sock, address = self._listener.accept()
            except OSError:
                return
            if len(self._waiting) >= 64:  # more than any group of friends
                sock.close()
                continue
            stream = _Stream(sock)
            self._waiting.append(Connection._accepted(self, stream, address[0], address[1]))

    def _welcome(self, connection: Connection, hello: Any) -> None:
        """Answer someone who wants to join."""
        refusal = None
        if not isinstance(hello, dict) or not isinstance(hello.get("name"), str):
            raise _Bad("unexpected greeting")
        if hello.get("game") != self._game:
            refusal = f"this is another game: {self._game}"
        elif hello.get("protocol") != PROTOCOL:
            refusal = "the host has another version of Play-Kit"
        elif len(self._players) >= self._most:
            refusal = "the game is full"
        if refusal is not None:
            connection._send_frame(_REFUSE, _encode(refusal))
            connection._end(refusal)
            return
        name = "".join(letter for letter in hello["name"] if letter.isprintable())
        connection._name = name[:80]
        connection._send_frame(_WELCOME, _encode({"token": connection._token.hex()}))
        if connection._state == "connecting":
            connection._state = "connected"
            self._new.append(connection)

    def _read_packets(self, packets: dict[int, list[Any]]) -> None:
        if self._udp is None:
            return
        by_token = {player._token: player for player in self._players}
        for _ in range(4000):
            try:
                packet, address = self._udp.recvfrom(65536)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:  # Windows reports players that are gone here
                continue
            player = by_token.get(packet[:8])
            if player is None:
                continue
            first = not player._udp_works
            player._take_packet(packet, packets.setdefault(id(player), []))
            player._udp_address = address
            if first or len(packet) == _PACKET.size:
                player._sent += 1
                player._send_packet(b"")  # tell the player that packets arrive

    def _call_out(self) -> None:
        """Tell the local network about this game, for `GameSearch`."""
        now = _now()
        if not self._findable or now < self._call_at:
            return
        self._call_at = now + _CALL_TIME
        about = _encode([self._game, self._port, len(self._players), self._most])
        try:
            if self._call is None:
                self._call = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self._call.setblocking(False)
                self._call.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            return
        for address in ("127.0.0.1",) if self._only_here else ("127.0.0.1", "255.255.255.255"):
            with contextlib.suppress(OSError):
                self._call.sendto(_CALL + about, (address, SEARCH_PORT))

    def close(self) -> None:
        """Send everyone away, and let nobody in anymore."""
        if not self._open:
            return
        self._open = False
        for connection in (*self._players, *self._waiting):
            connection.close()
        self._players.clear()
        self._waiting.clear()
        for sock in (self._listener, self._udp, self._call):
            if sock is not None:
                sock.close()

    def __repr__(self) -> str:
        return f"<Host of {self._game!r} on port {self._port} with {len(self._players)} players>"


@dataclass(frozen=True, slots=True)
class FoundGame:
    """A game on the local network. Join it with ``pk.Connection(game, address, port=port)``."""

    game: str
    address: str
    port: int
    players: int
    most: int


class GameSearch:
    """Finds the hosts of a game on the local network, so that nobody has to type addresses.

    Call ``update()`` in every update, and show ``found``. Some networks do not allow it,
    such as those of schools and hotels: let players type an address as well.
    """

    def __init__(self, game: str) -> None:
        self._game = _text("game", game)
        self._seen: dict[tuple[str, int], tuple[float, FoundGame]] = {}
        self._sock: socket.socket | None = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self._sock.setblocking(False)
            # Several programs on one computer may search at the same time.
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                with contextlib.suppress(OSError):
                    self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            self._sock.bind(("", SEARCH_PORT))
        except OSError as exc:
            self._sock.close()
            raise NetworkError(f"Could not search the local network: {exc}") from exc

    @property
    def found(self) -> list[FoundGame]:
        """The games that can be joined now, in the order in which they were found."""
        return [game for _, game in self._seen.values()]

    def update(self) -> None:
        """Listen for hosts. They call about once a second."""
        now = _now()
        for _ in range(200):
            if self._sock is None:
                break
            try:
                data, (address, _) = self._sock.recvfrom(2048)
            except OSError:
                break
            game = _read_call(data, address)
            if game is None or game.game != self._game:
                continue
            # A host on this computer is heard twice: on the way out, and here.
            key = (address, game.port)
            if address == "127.0.0.1" and any(
                port == game.port and other in _own_addresses() for other, port in self._seen
            ):
                continue
            if address != "127.0.0.1" and address in _own_addresses():
                self._seen.pop(("127.0.0.1", game.port), None)
            self._seen[key] = (now, game)
        for key, (heard, _) in list(self._seen.items()):
            if now - heard > 3.5 * _CALL_TIME:
                del self._seen[key]

    def close(self) -> None:
        """Stop searching."""
        if self._sock is not None:
            self._sock.close()
            self._sock = None


def _own_addresses() -> set[str]:
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return {str(probe.getsockname()[0])}
    return set()


def _read_call(data: bytes, address: str) -> FoundGame | None:
    if not data.startswith(_CALL):
        return None
    try:
        game, port, players, most = _decode(data[len(_CALL) :])
    except (_Bad, TypeError, ValueError):
        return None
    numbers = (port, players, most)
    if not isinstance(game, str) or any(type(value) is not int for value in numbers):
        return None
    if not 1 <= port <= 65535:
        return None
    return FoundGame(game[:80], address, port, players, most)


def _checked(name: str, function: Callback) -> Callback:
    if not callable(function):
        raise TypeError(f"@{name} must be used on a function, got {function!r}.")
    return function
