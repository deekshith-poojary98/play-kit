"""Sounds and music. Nothing here can be heard: runs are headless, or use SDL's dummy device."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import textwrap
import wave
from pathlib import Path

import pytest

import play_kit as pk
from play_kit._pygame import pygame
from play_kit.testing import run_headless

EXAMPLES = Path(pygame.__file__).parent / "examples" / "data"  # comes with pygame-ce


def beep(seconds: float = 0.5, rate: int = 22050) -> pk.Sound:
    return pk.Sound.from_samples(
        [math.sin(i * 0.1) * 0.5 for i in range(round(seconds * rate))], rate=rate
    )


def wav(path: Path, seconds: float = 0.5, value: int = 1000) -> Path:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(22050)
        file.writeframes(value.to_bytes(2, "little") * round(22050 * seconds))
    return path


def in_app(*steps: object, dt: float = 0.1) -> pk.Application:
    """Run one step in each frame of a headless application."""
    app = pk.create_app(20, 20)
    app.on_update(lambda frame: steps[frame.number]())  # type: ignore[operator]
    run_headless(app, frames=len(steps), dt=dt)
    return app


# Loading ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["house_lo.wav", "house_lo.ogg", "house_lo.mp3"])
def test_common_formats_load_before_any_application(name: str) -> None:
    if not (EXAMPLES / name).exists():
        pytest.skip("this pygame-ce has no example files")
    sound = pk.load_sound(EXAMPLES / name)
    assert sound.seconds == pytest.approx(7.1, abs=0.2)


def test_a_file_is_shared_while_in_use(tmp_path: Path) -> None:
    path = wav(tmp_path / "a.wav")
    sound = pk.load_sound(path)
    assert pk.load_sound(str(path)) is sound
    assert sound.seconds == pytest.approx(0.5, abs=0.001)
    wav(path, seconds=1)
    assert pk.load_sound(path).seconds == pytest.approx(1, abs=0.001)


def test_file_mistakes_are_explained(tmp_path: Path) -> None:
    (tmp_path / "jump.wav").write_bytes(b"this is not a sound")
    (tmp_path / "empty.ogg").write_bytes(b"")
    with pytest.raises(FileNotFoundError, match=r"find sound .*Did you mean 'jump\.wav'"):
        pk.load_sound(tmp_path / "jmp.wav")
    app = pk.create_app()
    with pytest.raises(pk.ResourceError, match=r"find music .*Did you mean 'jump\.wav'"):
        app.music.play(tmp_path / "jmp.wav")
    for name in ("jump.wav", "empty.ogg"):
        with pytest.raises(pk.ResourceError, match="Could not load sound"):
            pk.load_sound(tmp_path / name)
        with pytest.raises(pk.ResourceError, match="Could not load music"):
            app.music.play(tmp_path / name)
        with pytest.raises(pk.ResourceError, match="Could not load music"):
            in_app(lambda name=name: pk.sound._active.music.play(tmp_path / name))  # type: ignore[attr-defined]
    with pytest.raises(pk.ResourceError):
        pk.load_sound(tmp_path)
    run_headless(app, frames=1)  # the rejected files are not waiting to be played
    with pytest.raises(TypeError, match="load_sound"):
        pk.Sound()


def test_sounds_from_samples() -> None:
    sound = pk.Sound.from_samples([0, 1, -1, 5, -5, 0.5], rate=44100)
    values = memoryview(sound._data.samples).cast("h").tolist()
    assert values[0::2] == values[1::2]
    assert values[0::2] == pytest.approx([0, 32767, -32767, 32767, -32767, 16384], abs=1)
    assert beep(0.5, rate=11025).seconds == pytest.approx(0.5, abs=0.001)
    with pytest.raises(ValueError, match="at least one sample"):
        pk.Sound.from_samples([])
    with pytest.raises(ValueError, match="finite"):
        pk.Sound.from_samples([0, float("nan")])
    with pytest.raises(TypeError, match="samples must be numbers"):
        pk.Sound.from_samples(["loud"])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="rate must be from 1000"):
        pk.Sound.from_samples([0], rate=10)


# Playing ----------------------------------------------------------------------------------


def test_playing_needs_a_running_application() -> None:
    with pytest.raises(pk.LifecycleError, match="on_start"):
        beep().play()
    in_app(lambda: None)
    with pytest.raises(pk.LifecycleError):
        beep().play()


def test_headless_sounds_end_after_their_length() -> None:
    sound, plays, seen = beep(0.25), [], []
    in_app(
        lambda: plays.extend([sound.play(), sound.play(loop=True)]),
        *[lambda: seen.append([p.playing for p in plays])] * 4,
    )
    assert seen == [[True, True], [True, True], [False, True], [False, True]]
    assert not plays[1].playing  # the application has ended
    plays[1].volume = 0.5
    plays[1].stop()


def test_pausing_and_fading() -> None:
    plays: list[pk.Playback] = []
    seen = []
    in_app(
        lambda: plays.append(beep(0.15).play()),
        lambda: setattr(plays[0], "paused", True),
        lambda: None,
        lambda: seen.append((plays[0].playing, plays[0].paused)),
        lambda: setattr(plays[0], "paused", False),
        lambda: seen.append(plays[0].playing),
        lambda: plays.append(beep(5).play()),
        lambda: plays[1].stop(fade_out=0.15),
        lambda: seen.append(plays[1].playing),
        lambda: seen.append(plays[1].playing),
        lambda: plays.append(beep(5).play()),
        lambda: setattr(plays[2], "paused", True),
        lambda: plays[2].stop(fade_out=9),
        lambda: seen.append(plays[2].playing),
    )
    assert seen == [(True, True), False, True, False, False]


def test_stopping_a_sound_stops_all_of_its_playbacks() -> None:
    a, b = beep(), beep()

    def step() -> None:
        plays = [a.play(), b.play(), a.play(loop=True)]
        a.stop()
        assert [p.playing for p in plays] == [False, True, False]

    in_app(step)


def test_the_oldest_sound_that_does_not_loop_makes_room() -> None:
    sound = beep(9)

    def step() -> None:
        loop = sound.play(loop=True)
        plays = [sound.play() for _ in range(33)]
        assert loop.playing
        assert [p.playing for p in plays] == [False] * 2 + [True] * 31

    def only_loops() -> None:
        sound.stop()
        loops = [sound.play(loop=True) for _ in range(32)]
        assert not sound.play().playing
        assert all(p.playing for p in loops)

    in_app(step, only_loops)


def test_volumes_and_pan_reach_the_output(monkeypatch: pytest.MonkeyPatch) -> None:
    from play_kit.platform.audio import SilentOutput

    sent: list[tuple[float, float]] = []
    monkeypatch.setattr(SilentOutput, "set_volume", lambda self, voice, *pair: sent.append(pair))
    app = pk.create_app(20, 20)
    app.sound_volume = 0.5

    @app.on_update
    def update() -> None:
        play = beep().play(volume=0.8, pan=-1)
        play.pan = 0.5
        app.sound_volume = 1
        play.volume = 0.2

    run_headless(app, frames=1)
    assert [pytest.approx(pair) for pair in sent] == [(0.4, 0), (0.2, 0.4), (0.4, 0.8), (0.1, 0.2)]


def test_bad_values_are_refused() -> None:
    sound, app = beep(), pk.create_app()
    for value in (-0.1, 1.1):
        with pytest.raises(ValueError, match="volume must be between 0"):
            sound.play(volume=value)
        with pytest.raises(ValueError, match="sound_volume must be between 0"):
            app.sound_volume = value
        with pytest.raises(ValueError, match="volume must be between 0"):
            app.music.volume = value
    with pytest.raises(ValueError, match="pan must be from -1"):
        sound.play(pan=2)
    with pytest.raises(TypeError, match="loop must be True or False"):
        sound.play(loop=3)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="fade_in can't be negative"):
        sound.play(fade_in=-1)


def test_headless_results_list_the_sounds() -> None:
    jump, land = beep(), beep()
    app = pk.create_app(20, 20)
    app.on_update(lambda frame: (jump if frame.number == 0 else land).play())
    assert run_headless(app, frames=3).sounds == (jump, land, land)
    assert run_headless(app, frames=1).sounds == (jump,)


# Music ------------------------------------------------------------------------------------


def test_music_waits_for_the_start(tmp_path: Path) -> None:
    app = pk.create_app(20, 20)
    app.music.play(wav(tmp_path / "song.wav", 0.25), loop=False)
    assert not app.music.playing
    seen = []
    app.on_update(lambda: seen.append(app.music.playing))
    run_headless(app, frames=4, dt=0.1)
    assert seen == [True, True, False, False]
    assert not app.music.playing


def test_music_controls(tmp_path: Path) -> None:
    app = pk.create_app(20, 20)
    music = app.music
    path = wav(tmp_path / "song.wav", 0.25)
    seen = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 0:
            music.play(path)
        if frame.number == 5:
            seen.append(music.playing)  # it loops
            music.paused = True
            seen.append((music.playing, music.paused))
            music.play(path)
            seen.append((music.playing, music.paused))
            music.stop(fade_out=0.15)
        if frame.number in (6, 7):
            seen.append(music.playing)

    run_headless(app, frames=8, dt=0.1)
    assert seen == [True, (True, True), (True, False), True, False]


# The real output, with SDL's dummy device ---------------------------------------------------


def run_script(code: str, driver: str) -> str:
    """In its own process, so that a freeze or a crash is a failure and not the end of the run."""
    environment = {**os.environ, "SDL_AUDIODRIVER": driver, "PYTHONPATH": os.pathsep.join(sys.path)}
    setup = """
        import time, warnings, faulthandler
        faulthandler.dump_traceback_later(30, exit=True)
        import play_kit as pk
        from play_kit.app import Application
        from play_kit.platform.sdl_audio import SDLOutput
        from play_kit.rendering.selection import open_offscreen
        from play_kit.testing import _ScriptedWindow
        from play_kit.timing import FixedClock

        def run(app, frames=1):
            renderer, info = open_offscreen(app.width, app.height, "cpu", scale=1.0)
            window = _ScriptedWindow(frames, {}, app.size, 1.0)
            app._run(window, renderer, info, FixedClock(0.1), SDLOutput)

        sound = pk.Sound.from_samples([0.0] * 4410)
        app = pk.create_app(20, 20)
    """
    program = textwrap.dedent(setup) + textwrap.dedent(code)
    result = subprocess.run(
        [sys.executable, "-c", program], env=environment, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_the_real_output_plays_pauses_fades_and_closes(tmp_path: Path) -> None:
    path = wav(tmp_path / "song.wav", 30)
    out = run_script(
        f"""
        kept = []
        @app.on_update
        def update():
            loop = sound.play(loop=True, fade_in=0.05, pan=-0.5)
            once = sound.play()
            kept.extend([loop, once])
            app.music.play({str(path)!r}, fade_in=0.05)
            assert loop.playing and once.playing and app.music.playing
            time.sleep(0.4)
            assert loop.playing and not once.playing
            loop.paused = app.music.paused = True
            assert loop.playing and app.music.playing
            loop.paused = app.music.paused = False
            loop.stop(fade_out=0.05)
            app.music.stop(fade_out=5)
            began = time.perf_counter()
            app.music.play({str(path)!r})  # must not wait for the fade
            assert time.perf_counter() - began < 1
            time.sleep(0.4)
            assert not loop.playing and app.music.playing
            app.music.volume = app.sound_volume = 0.3
            kept.append(sound.play(loop=True))
        run(app)
        # pygame freezes when a sound is played on a closed mixer.
        assert not any(play.playing for play in kept) and not app.music.playing
        kept[-1].stop(); kept[-1].volume = 0.5
        try: sound.play()
        except pk.LifecycleError: print("refused")
        run(app)
        print("again")
        """,
        "dummy",
    )
    assert out.split() == ["refused", "again"]


def test_without_a_device_there_is_one_warning_and_no_sound() -> None:
    out = run_script(
        """
        app.on_update(lambda frame: print(sound.play().playing))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            run(app, frames=2)
        print(len(caught), caught[0].category.__name__, "no device" in str(caught[0].message))
        """,
        "no_such_driver",
    )
    assert out.split() == ["True", "True", "1", "SoundUnavailableWarning", "True"]


def test_programs_without_sound_never_open_a_device() -> None:
    out = run_script(
        """
        import play_kit.sound
        play_kit.sound._wanted = False
        from play_kit._pygame import pygame
        pygame.mixer.quit()
        app.on_update(lambda: print(pygame.mixer.get_init()))
        run(app)
        """,
        "dummy",
    )
    assert out == "None"


def test_decoding_leaves_the_users_driver_choice_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    for value in (None, "coreaudio"):
        pygame.mixer.quit()
        if value is None:
            monkeypatch.delenv("SDL_AUDIODRIVER", raising=False)
        else:
            monkeypatch.setenv("SDL_AUDIODRIVER", value)
        beep()
        assert os.environ.get("SDL_AUDIODRIVER") == value
    pygame.mixer.quit()


def test_another_user_of_the_mixer_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    pygame.mixer.quit()
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pygame.mixer.init(22050, -16, 1, allowedchanges=0)
    try:
        with pytest.raises(pk.BackendError, match="its own settings"):
            beep()
    finally:
        pygame.mixer.quit()
