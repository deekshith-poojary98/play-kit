"""Networking, over real sockets on this computer."""

from __future__ import annotations

import json
import os
import random
import socket
import struct
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest

import play_kit as pk
from play_kit import network

GAME = f"test game {os.getpid()}"  # two test runs at the same time must not find each other


class Table:
    """A host, its players, and what everyone was told."""

    def __init__(self, **options: Any) -> None:
        self.host = pk.Host(GAME, port=0, only_here=True, findable=False, **options)
        self.links: list[pk.Connection] = []
        self.events: list[tuple[Any, ...]] = []
        self.host.on_join(lambda player: self.events.append(("join", player.name)))
        self.host.on_leave(lambda player: self.events.append(("leave", player.name)))
        self.host.on_message(lambda player, m: self.events.append(("host", player.name, m)))

    def join(self, name: str, game: str = GAME) -> pk.Connection:
        link = pk.Connection(game, "127.0.0.1", port=self.host.port, name=name)
        link.on_open(lambda: self.events.append(("open", name)))
        link.on_message(lambda message: self.events.append((name, message)))
        link.on_lost(lambda reason: self.events.append(("lost", name, reason)))
        self.links.append(link)
        return link

    def until(self, done: Callable[[], bool], seconds: float = 5.0) -> None:
        end = time.monotonic() + seconds
        while not done():
            assert time.monotonic() < end, f"nothing happened: {self.events}"
            self.host.update()
            for link in self.links:
                link.update()
            time.sleep(0.001)

    def wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        self.until(lambda: time.monotonic() > end)

    def close(self) -> None:
        for link in self.links:
            link.close()
        self.host.close()


@pytest.fixture
def table() -> Iterator[Table]:
    made = Table()
    yield made
    made.close()


def test_players_join_talk_and_leave(table: Table) -> None:
    ada = table.join("Ada")
    assert ada.state == "connecting"
    ada.send({"early": True})  # kept until the host has answered
    table.until(lambda: ("host", "Ada", {"early": True}) in table.events)
    assert ada.connected
    assert table.events[:1] in ([("open", "Ada")], [("join", "Ada")])
    ben = table.join("Ben")
    table.until(lambda: len(table.host.players) == 2)
    assert [player.name for player in table.host.players] == ["Ada", "Ben"]
    first, second = table.host.players
    table.host.send(["to", "all"])
    table.host.send("but Ada", but=first)
    second.send(None)
    table.until(lambda: ("Ben", None) in table.events and ("Ada", ["to", "all"]) in table.events)
    assert [e for e in table.events if e[0] == "Ben"] == [
        ("Ben", ["to", "all"]), ("Ben", "but Ada"), ("Ben", None),
    ]  # fmt: skip
    ben.close()
    table.until(lambda: ("leave", "Ben") in table.events)
    assert second.reason == "the other side left"
    table.wait(0.05)
    assert not [e for e in table.events if e[0] == "lost"]  # Ben left on purpose


def test_messages_arrive_complete_and_in_order(table: Table) -> None:
    link = table.join("Ada")
    rng = random.Random(1)
    sent = [{"n": n, "text": "é\U0001f600" * rng.randrange(0, 1500)} for n in range(400)]
    for message in sent:
        link.send(message)
    got = lambda: [e[2] for e in table.events if e[0] == "host"]  # noqa: E731
    table.until(lambda: len(got()) == len(sent))
    assert got() == sent


def test_what_was_sent_right_before_closing_arrives(table: Table) -> None:
    link = table.join("Ada")
    table.until(lambda: link.connected and bool(table.host.players))
    for n in range(50):
        link.send(n)  # unread by the host when it says goodbye
    table.host.send("x" * 500_000)
    table.host.send("game over")
    table.host.close()
    table.until(lambda: ("Ada", "game over") in table.events)
    table.until(lambda: any(e[0] == "lost" for e in table.events))
    assert not link.connected


def test_the_goodbye_arrives_although_the_other_side_keeps_sending(table: Table) -> None:
    link = table.join("Ada")
    table.until(lambda: link.connected and bool(table.host.players))
    table.host.send("game over")
    started = time.monotonic()
    table.host.close()
    assert time.monotonic() - started < 0.5  # it must not hold up the program
    for n in range(100):  # a slow frame: nothing is read, and the game does not know yet
        link.send(n)
        time.sleep(0.002)
    assert link.connected
    table.until(lambda: ("Ada", "game over") in table.events)
    table.until(lambda: not link.connected)
    assert link.reason == "the other side left"


def test_fast_messages(table: Table) -> None:
    link = table.join("Ada")
    table.until(lambda: link._udp_works and bool(table.host.players))
    player = table.host.players[0]
    for n in range(100):
        link.send(n, fast=True)
        player.send(-n, fast=True)
        table.wait(0.001)
    table.wait(0.05)
    up = [e[2] for e in table.events if e[0] == "host"]
    down = [-e[1] for e in table.events if e[0] == "Ada"]
    for numbers in (up, down):
        assert len(numbers) > 50  # some may get lost, even here
        assert numbers == sorted(set(numbers))
    link.send("y" * 5000, fast=True)  # too large for a packet: takes the usual way
    table.until(lambda: ("host", "Ada", "y" * 5000) in table.events)


def test_fast_messages_arrive_where_packets_do_not(table: Table) -> None:
    assert table.host._udp is not None
    table.host._udp.close()
    table.host._udp = None
    link = table.join("Ada")
    table.until(lambda: link.connected and bool(table.host.players))
    link.send("up", fast=True)
    table.host.send("down", fast=True)
    table.until(lambda: ("host", "Ada", "up") in table.events)
    table.until(lambda: ("Ada", "down") in table.events)


def test_old_and_repeated_packets_are_dropped(table: Table) -> None:
    link = table.join("Ada")
    table.until(lambda: link.connected)
    messages: list[Any] = []

    def packet(number: int, token: bytes = link._token) -> None:
        link._take_packet(struct.pack(">8sI", token, number) + str(number).encode(), messages)

    link._seen = 0xFFFFFFF0
    for number in (0xFFFFFFF1, 0xFFFFFFF1, 0xFFFFFFF0, 3, 0xFFFFFFFF, 2, 4):
        packet(number)
    packet(9, b"wrong!!!")
    assert messages == [0xFFFFFFF1, 3, 4]


def test_the_delay_is_measured(table: Table) -> None:
    link = table.join("Ada")
    table.until(lambda: link.delay is not None and table.host.players[0].delay is not None)
    assert link.delay is not None
    assert 0 <= link.delay < 0.5


def test_who_can_not_join_is_told_why() -> None:
    table = Table(most=1)
    try:
        table.join("Ada")
        table.until(lambda: len(table.host.players) == 1)
        table.join("Ben")
        table.until(lambda: ("lost", "Ben", "the game is full") in table.events)
        table.join("Eve", game="chess")
        table.until(lambda: ("lost", "Eve", f"this is another game: {GAME}") in table.events)
        assert len(table.host.players) == 1
    finally:
        table.close()


def test_an_unreachable_host_is_reported() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    link = pk.Connection(GAME, "127.0.0.1", port=port)
    reasons: list[str] = []
    link.on_lost(reasons.append)
    end = time.monotonic() + 5
    while not reasons and time.monotonic() < end:
        link.update()
        time.sleep(0.005)
    assert reasons
    assert reasons[0].startswith("could not reach 127.0.0.1")
    link.update()
    link.send("nothing happens")
    assert len(reasons) == 1


def test_silence_ends_a_connection(table: Table, monkeypatch: pytest.MonkeyPatch) -> None:
    table.join("Ada")
    table.until(lambda: len(table.host.players) == 1)
    links, table.links = table.links, []  # Ada's program hangs
    monkeypatch.setattr(network, "SILENCE", 0.1)
    table.until(lambda: ("leave", "Ada") in table.events)
    table.links = links


def attack(table: Table, data: bytes, *, finish: bool = True) -> bytes:
    """Send something to the host as a stranger, and return what comes back."""
    with socket.create_connection(("127.0.0.1", table.host.port), timeout=5) as sock:
        sock.sendall(data)
        if finish:
            sock.shutdown(socket.SHUT_WR)
        sock.setblocking(False)
        answer = b""
        end = time.monotonic() + 5
        while time.monotonic() < end:
            table.host.update()
            try:
                part = sock.recv(65536)
            except BlockingIOError:
                time.sleep(0.001)
                continue
            except OSError:
                break
            if not part:
                break
            answer += part
        else:
            pytest.fail("the host did not hang up")
        return answer


def frame(kind: int, value: Any) -> bytes:
    data = value if isinstance(value, bytes) else json.dumps(value).encode()
    return struct.pack(">IB", len(data), kind) + data


HELLO = frame(0, {"game": GAME, "protocol": 1, "name": "Mallory"})


@pytest.mark.parametrize(
    "data",
    [
        b"GET / HTTP/1.1\r\nHost: x\r\n\r\n",
        b"\xff" * 100,
        frame(0, []),
        frame(0, {"game": GAME, "protocol": 1, "name": 5}),
        frame(3, "a message before the greeting"),
        HELLO + HELLO,
        HELLO + frame(3, b"{not json"),
        HELLO + frame(3, b"NaN"),
        HELLO + frame(3, b"[" * 200_000),
        HELLO + frame(3, b"\xff\xfe"),
        HELLO + frame(1, {"token": "00" * 8}),
        HELLO + struct.pack(">IB", 2**31, 3),
        HELLO + frame(5, int("9" * 400)) + frame(6, b""),
    ],
)
def test_nonsense_only_ends_the_connection_it_came_from(table: Table, data: bytes) -> None:
    link = table.join("Ada")
    table.until(lambda: len(table.host.players) == 1)
    attack(table, data)
    link.send("still here")
    table.until(lambda: ("host", "Ada", "still here") in table.events)
    assert [player.name for player in table.host.players] == ["Ada"]


def test_random_data_never_raises(table: Table) -> None:
    rng = random.Random(5)
    for _ in range(150):
        data = bytearray(HELLO + frame(3, {"a": [1, 2, {"b": None}]}) + frame(4, 1.5))
        for _ in range(rng.randrange(1, 6)):
            data[rng.randrange(len(data))] = rng.randrange(256)
        attack(table, bytes(data) + frame(6, b"") + b"\xff" * 5)
    assert not table.host.players


def test_a_silent_stranger_is_sent_away(table: Table, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(network, "_HELLO_TIME", 0.05)
    attack(table, b"\x00", finish=False)


def test_functions_may_close_everything(table: Table) -> None:
    @table.host.on_message
    def end(player: pk.Connection, message: Any) -> None:
        table.host.close()

    link = table.join("Ada")
    link.send(1)
    link.send(2)
    table.until(lambda: any(e[0] == "lost" for e in table.events))
    assert [e[2] for e in table.events if e[0] == "host"] == [1]


def test_a_port_can_be_used_by_one_host_only(table: Table) -> None:
    with pytest.raises(pk.NetworkError, match="Is another host running"):
        pk.Host(GAME, port=table.host.port, only_here=True)
    port = table.host.port
    table.host.close()
    pk.Host(GAME, port=port, only_here=True).close()  # free again at once


def test_games_are_found() -> None:
    try:
        search = pk.GameSearch(GAME)
    except pk.NetworkError as exc:
        pytest.skip(str(exc))
    host = pk.Host(GAME, port=0, only_here=True, most=4)
    other = pk.Host("another game", port=0, only_here=True)
    try:
        end = time.monotonic() + 4
        while not search.found and time.monotonic() < end:
            host.update()
            other.update()
            search.update()
            time.sleep(0.005)
        assert search.found == [pk.FoundGame(GAME, "127.0.0.1", host.port, 0, 4)]
        search._seen = {key: (heard - 60, game) for key, (heard, game) in search._seen.items()}
        search.update()
        assert search.found == []
    finally:
        search.close()
        host.close()
        other.close()


@pytest.mark.parametrize(
    "data",
    [
        b"", b"play-kit-game", b"play-kit-game[1,2,3,4]", b"xx" * 50,
        b'play-kit-game["a",70000,1,1]', b'play-kit-game{"a":1}',
    ],
)  # fmt: skip
def test_strange_calls_are_ignored(data: bytes) -> None:
    assert network._read_call(data, "10.0.0.1") is None


def test_mistakes_are_explained(table: Table) -> None:
    for message in ({1, 2}, object(), float("nan"), b"bytes"):
        with pytest.raises(TypeError, match="A message can hold"):
            table.host.send(message)
    with pytest.raises(ValueError, match="at most 1,048,576 bytes"):
        table.host.send("x" * 2_000_000)
    with pytest.raises(ValueError, match="port must be"):
        pk.Connection(GAME, "x", port=0)
    with pytest.raises(TypeError, match="game must be text"):
        pk.Host(5)  # type: ignore[arg-type]
    table.join("Ada")
    table.until(lambda: len(table.host.players) == 1)
    with pytest.raises(pk.NetworkError, match=r"host\.update"):
        table.host.players[0].update()
