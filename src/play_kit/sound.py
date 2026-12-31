"""Sounds and music.

A `Sound` is decoded and kept in memory, for effects: it starts at once and can play many
times over itself. Music is read from its file while it plays, one track at a time.

The application owns a `_Mixer` while it runs. It hands out the voices and combines the
volumes; an `AudioOutput` makes the actual noise, or none (see `platform.audio`).
"""

from __future__ import annotations

import math
import os
import warnings
import wave
from array import array
from collections.abc import Callable, Iterable
from io import BytesIO
from typing import TYPE_CHECKING

from .errors import BackendError, LifecycleError, ResourceError, SoundUnavailableWarning
from .images import _missing
from .objects import _flag, _number, _shown, _size
from .platform.audio import VOICES, SilentOutput, SoundData
from .rendering.resources import WeakCache, file_identity

if TYPE_CHECKING:
    from .platform.audio import AudioOutput

_cache: WeakCache[Sound] = WeakCache()
_active: _Mixer | None = None
"""The mixer of the running application."""
_wanted = False
"""Whether this program uses sound at all. If not, no device is ever opened."""


def _volume(name: str, value: object) -> float:
    number = _number(name, value)
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"{name} must be between 0 (silent) and 1 (full), got {value!r}.")
    return number


def _pan(value: object) -> float:
    number = _number("pan", value)
    if not -1.0 <= number <= 1.0:
        raise ValueError(f"pan must be from -1 (left) to 1 (right), got {value!r}.")
    return number


def load_sound(path: str | os.PathLike[str]) -> Sound:
    """Load a sound file, such as WAV, OGG, or MP3, for effects.

    The same file returns the same `Sound` while it is in use. A missing file raises
    `ResourceError`, which is also a `FileNotFoundError`. For long music, use
    ``app.music.play(path)`` instead, which does not keep the whole track in memory.
    """
    global _wanted
    try:
        resolved, key = file_identity(path)

        def load() -> Sound:
            from .platform.sdl_audio import decode

            try:
                return Sound._create(decode(resolved.read_bytes()), resolved.name)
            except ValueError as exc:
                raise ResourceError(f"Could not load sound {resolved}: {exc}") from exc

        sound = _cache.get_or_create(key, load)
    except FileNotFoundError:
        raise _missing("sound", path) from None
    except ResourceError:
        raise
    except OSError as exc:
        raise ResourceError(f"Could not read sound {os.fspath(path)}: {exc}") from exc
    _wanted = True
    return sound


class Sound:
    """A sound in memory. Create one with ``pk.load_sound`` or ``pk.Sound.from_samples``."""

    __slots__ = ("__weakref__", "_data", "_name")

    _data: SoundData
    _name: str

    def __init__(self) -> None:
        raise TypeError("Sounds are created with pk.load_sound() or pk.Sound.from_samples().")

    @classmethod
    def _create(cls, data: SoundData, name: str) -> Sound:
        sound = object.__new__(cls)
        sound._data = data
        sound._name = name
        return sound

    @classmethod
    def from_samples(cls, samples: Iterable[float], *, rate: int = 44100) -> Sound:
        """A sound computed by your program: ``rate`` numbers for each second.

        Numbers go from -1 to 1. Whatever lies beyond is cut off, which sounds harsh.
        """
        global _wanted
        if type(rate) is not int:
            raise TypeError(f"rate must be a whole number, got {_shown(rate)}.")
        if not 1000 <= rate <= 192_000:
            raise ValueError(f"rate must be from 1000 to 192000 samples a second, got {rate}.")
        try:
            numbers = array("d", samples)
        except TypeError:
            raise TypeError("samples must be numbers from -1 to 1.") from None
        if not numbers:
            raise ValueError("A sound needs at least one sample.")
        if not math.isfinite(sum(map(abs, numbers))):
            raise ValueError("samples must be finite numbers.")
        from .platform.sdl_audio import decode

        whole = array("h", [round(max(-1.0, min(1.0, n)) * 32767) for n in numbers])
        file = BytesIO()
        with wave.open(file, "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(rate)
            writer.writeframes(whole.tobytes())  # wave swaps the bytes where that is needed
        sound = cls._create(decode(file.getvalue()), "samples")
        _wanted = True
        return sound

    @property
    def seconds(self) -> float:
        """How long the sound is."""
        return self._data.seconds

    def play(
        self, *, volume: float = 1.0, pan: float = 0.0, loop: bool = False, fade_in: float = 0.0
    ) -> Playback:
        """Play the sound, over any that already play, and return a `Playback` to control it.

        ``pan`` is where it comes from: -1 is left, 1 is right. At most 32 sounds play at
        once. After that, the oldest one that does not loop makes room.
        """
        playback = Playback(self, volume, pan, _flag("loop", loop))
        fade_in = _size("fade_in", fade_in)
        if _active is None:
            raise LifecycleError(
                "Sounds can only be played while the application runs. "
                "To play one at the start, use an @app.on_start function."
            )
        _active.play(playback, fade_in)
        return playback

    def stop(self, *, fade_out: float = 0.0) -> None:
        """Stop this sound wherever it is playing."""
        fade_out = _size("fade_out", fade_out)
        if _active is not None:
            for playback in list(_active.voices.values()):
                if playback.sound is self:
                    playback.stop(fade_out=fade_out)

    def __repr__(self) -> str:
        return f"Sound({self._name}, {self.seconds:.2f} s)"


class Playback:
    """One playing of a `Sound`. Once it has ended, changing it does nothing."""

    __slots__ = ("_loop", "_mixer", "_pan", "_paused", "_sound", "_voice", "_volume")

    def __init__(self, sound: Sound, volume: float, pan: float, loop: bool) -> None:
        self._sound = sound
        self._volume = _volume("volume", volume)
        self._pan = _pan(pan)
        self._loop = loop
        self._paused = False
        self._mixer: _Mixer | None = None
        self._voice = -1

    @property
    def sound(self) -> Sound:
        return self._sound

    @property
    def playing(self) -> bool:
        """True until the sound has ended or was stopped. A paused sound is still playing."""
        return self._output() is not None

    @property
    def volume(self) -> float:
        """From 0 to 1, before `Application.sound_volume`."""
        return self._volume

    @volume.setter
    def volume(self, value: float) -> None:
        self._volume = _volume("volume", value)
        self._send_volume()

    @property
    def pan(self) -> float:
        """Where the sound comes from: -1 is left, 0 is the middle, and 1 is right."""
        return self._pan

    @pan.setter
    def pan(self, value: float) -> None:
        self._pan = _pan(value)
        self._send_volume()

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, value: bool) -> None:
        paused = _flag("paused", value)
        output = self._output()
        if output is not None and paused != self._paused:
            output.set_paused(self._voice, paused)
            self._paused = paused

    def stop(self, *, fade_out: float = 0.0) -> None:
        """Stop, at once or over ``fade_out`` seconds."""
        fade_out = _size("fade_out", fade_out)
        output = self._output()
        if output is not None:
            # A paused sound would never get to the end of its fade.
            output.stop(self._voice, 0.0 if self._paused else fade_out)

    def _output(self) -> AudioOutput | None:
        """The output if this is still playing, or None."""
        mixer = self._mixer
        if mixer is None or mixer.output is None or mixer.voices.get(self._voice) is not self:
            return None
        if not mixer.output.is_busy(self._voice):
            del mixer.voices[self._voice]
            self._mixer = None
            return None
        return mixer.output

    def _send_volume(self) -> None:
        output = self._output()
        if output is not None and self._mixer is not None:
            level = self._volume * self._mixer.volume
            left, right = min(1.0, 1.0 - self._pan), min(1.0, 1.0 + self._pan)
            output.set_volume(self._voice, level * left, level * right)

    def __repr__(self) -> str:
        return f"<Playback of {self._sound!r}, {'playing' if self.playing else 'ended'}>"


class Music:
    """The music of an application, ``app.music``. One track plays at a time."""

    __slots__ = ("_mixer", "_paused", "_volume", "_waiting")

    def __init__(self, mixer: _Mixer) -> None:
        self._mixer = mixer
        self._volume = 1.0
        self._paused = False
        self._waiting: tuple[str, bool, float] | None = None

    def play(
        self, path: str | os.PathLike[str], *, loop: bool = True, fade_in: float = 0.0
    ) -> None:
        """Play a music file, such as OGG, MP3, or WAV, instead of the current one.

        Before ``app.start()``, it waits for the application to start.
        """
        global _wanted
        loop, fade_in = _flag("loop", loop), _size("fade_in", fade_in)
        try:
            resolved, _ = file_identity(path)
        except FileNotFoundError:
            raise _missing("music", path) from None
        except OSError as exc:
            raise ResourceError(f"Could not read music {os.fspath(path)}: {exc}") from exc
        if not self._mixer.running:
            from .platform.sdl_audio import check_music

            with _explained(str(resolved)):  # now, where the mistake is
                check_music(str(resolved))
        _wanted = True
        self._paused = False
        self._waiting = (str(resolved), loop, fade_in)
        if self._mixer.running:
            self._begin()

    def stop(self, *, fade_out: float = 0.0) -> None:
        fade_out = _size("fade_out", fade_out)
        self._waiting = None
        self._paused = False
        if self._mixer.output is not None:
            self._mixer.output.stop_music(fade_out)

    @property
    def playing(self) -> bool:
        """True until the track has ended or was stopped. Paused music is still playing."""
        output = self._mixer.output
        return output is not None and output.is_music_busy()

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, value: bool) -> None:
        paused = _flag("paused", value)
        if self.playing and paused != self._paused:
            assert self._mixer.output is not None
            self._mixer.output.set_music_paused(paused)
            self._paused = paused

    @property
    def volume(self) -> float:
        """From 0 to 1. It stays the same for the next track."""
        return self._volume

    @volume.setter
    def volume(self, value: float) -> None:
        self._volume = _volume("volume", value)
        if self._mixer.output is not None:
            self._mixer.output.set_music_volume(self._volume)

    def _begin(self) -> None:
        """Start the track that waits, if any."""
        if self._waiting is None:
            return
        (path, loop, fade_in), self._waiting = self._waiting, None
        output = self._mixer.ready()
        output.set_music_volume(self._volume)
        with _explained(path):
            output.play_music(path, loop=loop, fade_in=fade_in)


class _explained:
    """Turns the output's `ValueError` about a music file into a `ResourceError`."""

    def __init__(self, path: str) -> None:
        self._path = path

    def __enter__(self) -> None:
        pass

    def __exit__(self, kind: object, error: BaseException | None, trace: object) -> None:
        if isinstance(error, ValueError):
            raise ResourceError(f"Could not load music {self._path}: {error}") from error


class _Mixer:
    """The voices and volumes of one application."""

    def __init__(self) -> None:
        self.output: AudioOutput | None = None
        self.voices: dict[int, Playback] = {}  # oldest first
        self.volume = 1.0
        self.music = Music(self)
        self.running = False
        self.played: list[Sound] = []
        """Every sound of a headless run, for tests."""
        self._open: Callable[[], AudioOutput] = SilentOutput
        self._before: _Mixer | None = None

    def start(self, open_output: Callable[[], AudioOutput]) -> None:
        global _active
        self._open = open_output
        self._before, _active = _active, self
        self.running = True
        self.played = []
        if _wanted:
            self.ready()  # now, because opening a device can take longer than a frame
        self.music._begin()

    def ready(self) -> AudioOutput:
        if self.output is None:
            try:
                self.output = self._open()
            except BackendError as exc:
                warnings.warn(
                    f"There is no sound: no device could be opened ({exc}).",
                    SoundUnavailableWarning,
                    stacklevel=2,
                )
                self.output = SilentOutput()
        return self.output

    def advance(self, dt: float) -> None:
        if self.output is not None:
            self.output.advance(dt)

    def play(self, playback: Playback, fade_in: float) -> None:
        output = self.ready()
        if self._open is SilentOutput:
            self.played.append(playback.sound)
        voice = self._free_voice()
        if voice is None:
            return  # 32 loops: the new sound is not heard
        self.voices.pop(voice, None)
        self.voices[voice] = playback
        playback._mixer, playback._voice = self, voice
        output.play(voice, playback.sound._data, loop=playback._loop, fade_in=fade_in)
        playback._send_volume()

    def _free_voice(self) -> int | None:
        for voice in range(VOICES):
            playback = self.voices.get(voice)
            if playback is None or not playback.playing:
                return voice
        return next((voice for voice, old in self.voices.items() if not old._loop), None)

    def set_volume(self, value: float) -> None:
        self.volume = value
        for playback in list(self.voices.values()):
            playback._send_volume()

    def close(self) -> None:
        global _active
        self.running = False
        _active, self._before = self._before, None
        self.voices.clear()
        self.music._paused = False
        output, self.output = self.output, None
        if output is not None:
            output.close()
