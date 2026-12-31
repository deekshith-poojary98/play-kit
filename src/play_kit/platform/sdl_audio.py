"""Sound through SDL2's mixer (via pygame-ce): decoding files, and a real device.

pygame can only decode while its mixer is open, and sounds are often loaded before the
window opens. Decoding then uses a mixer without a device (SDL's "dummy" driver), which
stays open until a device is needed.

Once the mixer is closed, ``Sound.play`` of pygame never returns. Nothing outside this
module holds pygame sounds or channels, so they can't be used after `SDLOutput.close`.
"""

from __future__ import annotations

import io
import os
import weakref

from .._pygame import pygame
from ..errors import BackendError
from .audio import RATE, VOICES, SoundData

_FORMAT = (RATE, -16, 2)
_BUFFER = 512
"""Samples per block, about 12 ms: the delay between playing a sound and hearing it."""


def _start_mixer(buffer: int) -> None:
    pygame.mixer.init(*_FORMAT, buffer, allowedchanges=0)


def _ready_to_decode() -> None:
    current = pygame.mixer.get_init()
    if current == _FORMAT:
        return
    if current is not None:
        raise BackendError(
            "Something else in this program has started pygame.mixer with its own settings. "
            "Play-Kit needs it for itself: play sounds with pk.load_sound() instead."
        )
    before = os.environ.get("SDL_AUDIODRIVER")
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    try:
        _start_mixer(_BUFFER)
    finally:
        if before is None:
            del os.environ["SDL_AUDIODRIVER"]
        else:
            os.environ["SDL_AUDIODRIVER"] = before


def decode(content: bytes) -> SoundData:
    """The samples of a sound file. Raises `ValueError` if it is not one."""
    _ready_to_decode()
    try:
        return SoundData(bytes(pygame.mixer.Sound(io.BytesIO(content)).get_raw()))
    except pygame.error as exc:
        raise ValueError(str(exc)) from exc


def check_music(path: str) -> None:
    """Raise `ValueError` if the file is not music that can be played."""
    _ready_to_decode()
    try:
        pygame.mixer.music.load(path)
        pygame.mixer.music.unload()
    except pygame.error as exc:
        raise ValueError(str(exc)) from exc


def music_seconds(path: str) -> float:
    with open(path, "rb") as file:
        return decode(file.read()).seconds


class SDLOutput:
    """The default sound device. Raises `BackendError` if there is none."""

    def __init__(self) -> None:
        pygame.mixer.quit()  # the decoder's mixer, which has no device
        try:
            _start_mixer(_BUFFER)
        except pygame.error as exc:
            raise BackendError(str(exc)) from exc
        pygame.mixer.set_num_channels(VOICES)
        self._channels = [pygame.mixer.Channel(i) for i in range(VOICES)]
        self._sounds: weakref.WeakKeyDictionary[SoundData, pygame.mixer.Sound] = (
            weakref.WeakKeyDictionary()
        )
        self._music_paused = False

    def advance(self, dt: float) -> None:
        pass

    def play(self, voice: int, data: SoundData, *, loop: bool, fade_in: float) -> None:
        sound = self._sounds.get(data)
        if sound is None:
            sound = self._sounds[data] = pygame.mixer.Sound(buffer=data.samples)
        channel = self._channels[voice]
        channel.stop()  # also ends a pause
        channel.play(sound, loops=-1 if loop else 0, fade_ms=round(fade_in * 1000))

    def set_volume(self, voice: int, left: float, right: float) -> None:
        self._channels[voice].set_volume(left, right)

    def set_paused(self, voice: int, paused: bool) -> None:
        channel = self._channels[voice]
        if paused:
            channel.pause()
        else:
            channel.unpause()

    def stop(self, voice: int, fade_out: float) -> None:
        if fade_out:
            self._channels[voice].fadeout(round(fade_out * 1000))
        else:
            self._channels[voice].stop()

    def is_busy(self, voice: int) -> bool:
        return bool(self._channels[voice].get_busy())

    def play_music(self, path: str, *, loop: bool, fade_in: float) -> None:
        music = pygame.mixer.music
        music.stop()  # SDL would wait for the end of a fade before loading the next file
        try:
            music.load(path)
            music.play(loops=-1 if loop else 0, fade_ms=round(fade_in * 1000))
        except pygame.error as exc:
            raise ValueError(str(exc)) from exc
        self._music_paused = False

    def set_music_volume(self, volume: float) -> None:
        pygame.mixer.music.set_volume(volume)

    def set_music_paused(self, paused: bool) -> None:
        self._music_paused = paused
        if paused:
            pygame.mixer.music.pause()
        else:
            pygame.mixer.music.unpause()

    def stop_music(self, fade_out: float) -> None:
        if fade_out and not self._music_paused:
            pygame.mixer.music.fadeout(round(fade_out * 1000))
        else:
            pygame.mixer.music.stop()
            self._music_paused = False

    def is_music_busy(self) -> bool:
        return self._music_paused or bool(pygame.mixer.music.get_busy())

    def close(self) -> None:
        self._sounds.clear()
        self._channels.clear()
        pygame.mixer.quit()
