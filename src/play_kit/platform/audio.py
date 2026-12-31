"""Sound output: what the mixer needs from it, and an output that makes no sound.

`AudioOutput` is the contract. `sdl_audio` implements it for real devices and is only
imported when a sound is loaded or played. `SilentOutput` stands in when there is no
device, and in headless runs: its sounds take as long as real ones, in frame time.
"""

from __future__ import annotations

from typing import Protocol

RATE = 44100
SAMPLE_BYTES = 4  # two channels of 16 bits
VOICES = 32
"""How many sounds can play at once."""


class SoundData:
    """Decoded sound: 16-bit stereo at `RATE`."""

    __slots__ = ("__weakref__", "samples")

    def __init__(self, samples: bytes) -> None:
        self.samples = samples

    @property
    def seconds(self) -> float:
        return len(self.samples) / (RATE * SAMPLE_BYTES)


class AudioOutput(Protocol):
    """Numbered voices that each play one sound, and one stream of music. Times are seconds."""

    def advance(self, dt: float) -> None:
        """Called once in every frame."""

    def play(self, voice: int, data: SoundData, *, loop: bool, fade_in: float) -> None: ...

    def set_volume(self, voice: int, left: float, right: float) -> None: ...

    def set_paused(self, voice: int, paused: bool) -> None: ...

    def stop(self, voice: int, fade_out: float) -> None: ...

    def is_busy(self, voice: int) -> bool:
        """Whether the voice still has something to play, paused or not."""

    def play_music(self, path: str, *, loop: bool, fade_in: float) -> None: ...

    def set_music_volume(self, volume: float) -> None: ...

    def set_music_paused(self, paused: bool) -> None: ...

    def stop_music(self, fade_out: float) -> None: ...

    def is_music_busy(self) -> bool: ...

    def close(self) -> None: ...


class _Timer:
    """How long something silent still plays."""

    def __init__(self, seconds: float | None) -> None:
        self.left = seconds
        self.paused = False

    def advance(self, dt: float) -> None:
        if self.left is not None and not self.paused:
            self.left -= dt

    def stop(self, fade_out: float) -> None:
        self.left = fade_out if self.left is None else min(self.left, fade_out)

    @property
    def busy(self) -> bool:
        return self.left is None or self.left > 1e-9


class SilentOutput:
    """Plays nothing, for the right length of time."""

    def __init__(self) -> None:
        self._voices: dict[int, _Timer] = {}
        self._music: _Timer | None = None

    def advance(self, dt: float) -> None:
        for timer in self._voices.values():
            timer.advance(dt)
        if self._music is not None:
            self._music.advance(dt)

    def play(self, voice: int, data: SoundData, *, loop: bool, fade_in: float) -> None:
        self._voices[voice] = _Timer(None if loop else data.seconds)

    def set_volume(self, voice: int, left: float, right: float) -> None:
        pass

    def set_paused(self, voice: int, paused: bool) -> None:
        self._voices[voice].paused = paused

    def stop(self, voice: int, fade_out: float) -> None:
        self._voices[voice].stop(fade_out)

    def is_busy(self, voice: int) -> bool:
        return self._voices[voice].busy

    def play_music(self, path: str, *, loop: bool, fade_in: float) -> None:
        from .sdl_audio import check_music, music_seconds

        if loop:
            check_music(path)
        self._music = _Timer(None if loop else music_seconds(path))

    def set_music_volume(self, volume: float) -> None:
        pass

    def set_music_paused(self, paused: bool) -> None:
        if self._music is not None:
            self._music.paused = paused

    def stop_music(self, fade_out: float) -> None:
        if self._music is not None:
            self._music.stop(fade_out)

    def is_music_busy(self) -> bool:
        return self._music is not None and self._music.busy

    def close(self) -> None:
        self._voices.clear()
        self._music = None
