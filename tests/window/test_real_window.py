"""Real native windows: lifecycle, input, vsync and HiDPI.

These open actual OS windows, so they need a display server (a desktop session,
or ``xvfb-run`` on Linux CI) and are skipped, with the skip reported, without
one. ``pytest --require=window`` turns that skip into a failure. Tests that also
need OpenGL carry the ``gpu`` marker; the vsync timing test needs real graphics
hardware.

Input is injected by posting events to SDL's queue, which exercises everything
from the queue onward (translation, input state, frame loop). Whether the OS
delivers physical key presses and mouse movement to the window is *not* covered:
that needs a person, or an automation tool with accessibility permissions.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import warnings
from collections.abc import Callable
from pathlib import Path

import pytest

import play_kit as pk
from play_kit._pygame import pygame
from play_kit.platform.sdl import ensure_available
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.selection import open_window

pytestmark = pytest.mark.window

BACKENDS = ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)]
SIZE = (160, 120)


def make_app(backend: str, **options: object) -> pk.Application:
    options.setdefault("vsync", False)
    options.setdefault("fps", 240)
    return pk.create_app(*SIZE, "play-kit window test", backend=backend, **options)  # type: ignore[arg-type]


def stop_after(app: pk.Application, frames: int = 600) -> None:
    """Never let a broken test hang the suite."""
    app.on_update(lambda frame: app.stop() if frame.number >= frames else None)


def post(kind: int, **attributes: object) -> None:
    pygame.event.post(pygame.event.Event(kind, **attributes))


def script(app: pk.Application, steps: dict[int, Callable[[], None]], *, last: int) -> None:
    """Run ``steps[n]()`` during frame n, and stop the application after frame ``last``."""

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number in steps:
            steps[frame.number]()
        if frame.number >= last:
            app.stop()


@pytest.fixture(autouse=True)
def window_is_released_afterwards() -> object:
    yield
    ensure_available()  # raises if a test leaked its window
    assert not pygame.display.get_init()
    assert not pygame.joystick.get_init()  # or the next application misses joysticks


# Lifecycle -------------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_start_runs_frames_and_stops_cleanly(backend: str) -> None:
    app = make_app(backend)
    seen: list[int] = []
    stops: list[bool] = []
    app.add(pk.Circle(80, 60, 20, fill="orange"))
    app.on_update(lambda frame: seen.append(frame.number))
    app.on_stop(lambda: stops.append(True))
    script(app, {}, last=10)
    app.start()
    assert seen[:3] == [0, 1, 2] and seen[-1] == 10
    assert stops == [True]
    assert app.backend is not None and app.backend.kind == backend
    assert app.display is not None and app.display.size == SIZE
    assert not app.is_running


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("kind", [pygame.QUIT, pygame.WINDOWCLOSE])
def test_closing_the_window_stops_the_application(backend: str, kind: int) -> None:
    app = make_app(backend)
    frames: list[int] = []
    stops: list[bool] = []
    app.on_update(lambda frame: frames.append(frame.number))
    app.on_stop(lambda: stops.append(True))
    stop_after(app)
    script(app, {2: lambda: post(kind)}, last=500)
    app.start()
    assert frames[-1] < 20  # the close request, not the safety net, ended the run
    assert stops == [True]


@pytest.mark.parametrize("backend", BACKENDS)
def test_stop_inside_on_start_runs_no_frames(backend: str) -> None:
    app = make_app(backend)
    frames: list[int] = []
    stops: list[bool] = []
    app.on_start(app.stop)
    app.on_update(lambda frame: frames.append(frame.number))
    app.on_stop(lambda: stops.append(True))
    app.start()
    assert frames == [] and stops == [True]


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_error_in_user_code_cleans_up_and_the_next_app_starts(backend: str) -> None:
    app = make_app(backend)

    @app.on_update
    def boom() -> None:
        raise ZeroDivisionError("bug in user code")

    with pytest.raises(ZeroDivisionError):
        app.start()
    assert not app.is_running

    again = make_app(backend)
    again.on_update(again.stop)
    again.start()  # the window of the failed run was released


@pytest.mark.parametrize("backend", BACKENDS)
def test_errors_in_on_start_and_on_stop_release_the_window(backend: str) -> None:
    for hook in ("on_start", "on_stop"):
        app = make_app(backend)
        getattr(app, hook)(lambda: 1 / 0)
        app.on_update(app.stop)
        with pytest.raises(ZeroDivisionError):
            app.start()
        ensure_available()


@pytest.mark.parametrize("backend", BACKENDS)
def test_many_start_stop_cycles_work(backend: str) -> None:
    for _ in range(5):
        app = make_app(backend)
        app.on_update(app.stop)
        app.start()
        assert not pygame.display.get_init()


@pytest.mark.parametrize("backend", BACKENDS)
def test_switching_scenes_while_running(backend: str) -> None:
    app = make_app(backend)
    other = pk.Scene(pk.Circle(10, 10, 5))
    script(app, {2: lambda: setattr(app, "scene", other)}, last=5)
    app.add(pk.Circle(80, 60, 20))
    app.start()
    assert app.scene is other


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_title_can_change_while_running(backend: str) -> None:
    app = make_app(backend)
    script(app, {1: lambda: setattr(app, "title", "renamed")}, last=3)
    app.start()
    assert app.title == "renamed"


# One window per process -----------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_second_window_is_refused_with_a_clear_error(backend: str) -> None:
    first, second = make_app(backend), make_app(backend)
    outcome: list[BaseException | None] = []

    def try_second() -> None:
        try:
            second.start()
        except BaseException as exc:
            outcome.append(exc)
        else:
            outcome.append(None)

    script(first, {2: try_second}, last=4)
    first.start()
    (error,) = outcome
    assert isinstance(error, pk.LifecycleError)
    assert "Only one application can run at a time" in str(error)
    assert not isinstance(error, pk.BackendError)  # and it was not mistaken for a GPU failure
    assert not second.is_running


def test_the_refusal_is_not_reported_as_a_gpu_fallback() -> None:
    first, second = make_app("auto"), make_app("auto")
    outcome: list[BaseException] = []
    during_refusal: list[warnings.WarningMessage] = []

    def try_second() -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                second.start()
            except pk.LifecycleError as exc:
                outcome.append(exc)
        during_refusal.extend(caught)

    script(first, {2: try_second}, last=4)
    with warnings.catch_warnings():
        # A machine whose only OpenGL is a software rasterizer legitimately warns when the
        # first window opens; only the refused second start is under test.
        warnings.simplefilter("ignore", pk.BackendFallbackWarning)
        first.start()
    assert len(outcome) == 1
    assert not [w for w in during_refusal if issubclass(w.category, pk.BackendFallbackWarning)]


AUTO_PROGRAM = """
import warnings
import play_kit as pk
warnings.simplefilter("ignore", pk.BackendFallbackWarning)
app = pk.create_app(120, 90, backend="auto", vsync=False)
app.on_update(lambda frame: app.stop() if frame.number >= 2 else None)
app.start()
print("backend:", app.backend.kind)
"""


def test_auto_backend_ends_cleanly_whatever_the_opengl_driver_is() -> None:
    """A machine with no usable OpenGL 3.3 must fall back to the CPU renderer, not crash.

    Run in a child process: a native crash (as opposed to an exception) would otherwise
    end the whole test session without saying which test caused it.
    """
    environment = {k: v for k, v in os.environ.items() if k != "PLAY_KIT_BACKEND"}
    result = subprocess.run(
        [sys.executable, "-X", "faulthandler", "-c", AUTO_PROGRAM],
        capture_output=True,
        text=True,
        timeout=45,
        env=environment,
        check=False,
    )
    assert result.returncode == 0, (
        f"the process ended with code {result.returncode}\n{result.stdout}\n{result.stderr}"
    )
    assert result.stdout.strip().splitlines()[-1] in ("backend: gpu", "backend: cpu")


@pytest.mark.parametrize("backend", BACKENDS)
def test_after_the_first_window_closes_another_can_open(backend: str) -> None:
    for _ in range(2):
        app = make_app(backend)
        app.on_update(app.stop)
        app.start()


# Input ------------------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_keyboard_events_reach_the_application(backend: str) -> None:
    app = make_app(backend)
    log: dict[int, tuple[bool, bool, bool]] = {}

    @app.on_update
    def record(frame: pk.Frame) -> None:
        kb = app.keyboard
        log[frame.number] = (kb.is_down("space"), kb.was_pressed("space"), kb.was_released("space"))

    script(
        app,
        {
            1: lambda: post(pygame.KEYDOWN, key=pygame.K_SPACE),
            3: lambda: post(pygame.KEYUP, key=pygame.K_SPACE),
        },
        last=6,
    )
    app.start()
    assert log[2] == (True, True, False)
    assert log[3] == (True, False, False)
    assert log[4] == (False, False, True)
    assert log[5] == (False, False, False)


@pytest.mark.parametrize("backend", BACKENDS)
def test_mouse_events_reach_the_application(backend: str) -> None:
    app = make_app(backend)
    log: dict[int, tuple[tuple[float, float], bool]] = {}
    app.on_update(
        lambda frame: log.__setitem__(frame.number, (app.mouse.position, app.mouse.is_down()))
    )
    script(
        app,
        {
            1: lambda: post(pygame.MOUSEMOTION, pos=(30, 40), rel=(0, 0), buttons=(0, 0, 0)),
            2: lambda: post(pygame.MOUSEBUTTONDOWN, pos=(31, 41), button=1),
            3: lambda: post(pygame.MOUSEBUTTONUP, pos=(32, 42), button=1),
        },
        last=5,
    )
    app.start()
    assert log[2] == ((30, 40), False)
    assert log[3] == ((31, 41), True)
    assert log[4] == ((32, 42), False)


@pytest.mark.parametrize("backend", BACKENDS)
def test_losing_focus_releases_held_keys(backend: str) -> None:
    app = make_app(backend)
    held: dict[int, frozenset[str]] = {}
    app.on_update(lambda frame: held.__setitem__(frame.number, app.keyboard.keys_down))
    script(
        app,
        {
            1: lambda: post(pygame.KEYDOWN, key=pygame.K_LEFT),
            3: lambda: post(pygame.WINDOWFOCUSLOST),
        },
        last=6,
    )
    app.start()
    assert held[2] == {"left"} and held[3] == {"left"}
    assert held[4] == frozenset()


@pytest.mark.parametrize("backend", BACKENDS)
def test_input_state_is_cleared_when_the_application_stops(backend: str) -> None:
    app = make_app(backend)
    script(app, {1: lambda: post(pygame.KEYDOWN, key=pygame.K_a)}, last=3)
    app.start()
    assert not app.keyboard.keys_down


# Display: vsync and HiDPI ---------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_display_info_describes_the_real_window(backend: str) -> None:
    app = make_app(backend)
    app.on_update(app.stop)
    app.start()
    display = app.display
    assert display is not None
    assert display.size == SIZE
    assert display.pixel_scale >= 1.0
    assert display.pixel_size == (
        round(SIZE[0] * display.pixel_scale),
        round(SIZE[1] * display.pixel_scale),
    )
    assert display.refresh_rate is None or display.refresh_rate > 0
    assert display.vsync is False  # vsync=False was requested


def test_the_cpu_renderer_never_claims_vsync() -> None:
    app = make_app("cpu", vsync=True)
    app.on_update(app.stop)
    app.start()
    assert app.display is not None and app.display.vsync is False


@pytest.mark.gpu
def test_vsync_off_is_reported_off_on_the_gpu_renderer() -> None:
    app = make_app("gpu", vsync=False)
    app.on_update(app.stop)
    app.start()
    assert app.display is not None and app.display.vsync is False


VSYNC_PROGRAM = """
import itertools, json, statistics, time
import play_kit as pk
app = pk.create_app(160, 120, backend="gpu", vsync=True, fps={fps})
stamps = []
@app.on_update
def update(frame):
    stamps.append(time.perf_counter())
    if frame.number >= {frames}:
        app.stop()
app.start()
d = app.display
interval = statistics.median(b - a for a, b in itertools.pairwise(stamps[10:]))
print(json.dumps({{"vsync": d.vsync, "refresh": d.refresh_rate, "interval": interval}}))
"""
VSYNC_TIMEOUT = 25.0


def measure_vsynced_frames(fps: int | None, frames: int) -> dict[str, float]:
    """Run a vsynced GPU app in a child process: a blocked swap must fail one test, not hang all.

    With vsync on, OpenGL's buffer swap waits for the display. If the display is asleep,
    locked or disconnected, nothing refreshes and the swap never returns (observed on macOS).
    """
    try:
        result = subprocess.run(
            [sys.executable, "-c", VSYNC_PROGRAM.format(fps=fps, frames=frames)],
            capture_output=True,
            text=True,
            timeout=VSYNC_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(
            f"a vsynced frame did not finish within {VSYNC_TIMEOUT:.0f} s. The display is "
            "probably asleep, locked or disconnected, so nothing refreshes and the buffer swap "
            "blocks. Wake the display and re-run."
        )
    assert result.returncode == 0, result.stderr
    measured: dict[str, float] = json.loads(result.stdout.strip().splitlines()[-1])
    return measured


@pytest.mark.hardware_gpu
def test_vsync_is_confirmed_and_paces_frames_to_the_display() -> None:
    measured = measure_vsynced_frames(fps=None, frames=50)
    assert measured["vsync"], "the driver did not confirm vsync"
    assert measured["refresh"], "the refresh rate is unknown"
    expected = 1.0 / measured["refresh"]
    assert expected * 0.8 < measured["interval"] < expected * 1.25, (
        f"median frame {measured['interval'] * 1000:.2f} ms, expected {expected * 1000:.2f} ms"
    )


@pytest.mark.hardware_gpu
def test_a_lower_fps_cap_is_kept_with_vsync_on() -> None:
    measured = measure_vsynced_frames(fps=30, frames=40)
    assert 1 / 30 * 0.85 < measured["interval"] < 1 / 30 * 1.2


class ReplyingSDL:
    """The native SDL hook, answering the swap-interval request with ``reply``."""

    def __init__(self, reply: int | None) -> None:
        self.reply = reply

    def refresh_rate(self, window_id: int) -> float | None:
        return 60.0

    def set_swap_interval(self, interval: int) -> int | None:
        return self.reply

    def opengl_version(self) -> tuple[int, int] | None:
        return (3, 3)

    def current_context(self) -> tuple[int, int] | None:
        return None


class LegacyDriverSDL(ReplyingSDL):
    """A driver that returns a window but only an OpenGL 1.1 context (a bare Windows machine)."""

    def opengl_version(self) -> tuple[int, int] | None:
        return (1, 1)


@pytest.mark.gpu
@pytest.mark.parametrize(
    ("native", "expected"),
    [(None, False), (ReplyingSDL(None), False), (ReplyingSDL(0), False), (ReplyingSDL(1), True)],
    ids=["no-native-hook", "driver-refused", "driver-reports-0", "driver-confirms"],
)
def test_vsync_is_reported_only_when_the_driver_confirms_it(
    monkeypatch: pytest.MonkeyPatch, native: ReplyingSDL | None, expected: bool
) -> None:
    from play_kit.platform import _sdl_native
    from play_kit.platform.sdl import SDLWindow

    monkeypatch.setattr(_sdl_native, "load", lambda window_id: native)
    window = SDLWindow(*SIZE, "vsync confirmation", opengl=True, vsync=True)
    try:
        assert window.vsync is expected
    finally:
        window.close()


def test_a_legacy_opengl_context_is_refused_before_moderngl_can_crash_on_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from play_kit.platform import _sdl_native

    monkeypatch.setattr(_sdl_native, "load", lambda window_id: LegacyDriverSDL(1))
    with pytest.raises(pk.BackendError, match=r"OpenGL 1\.1.*3\.3 is required"):
        open_window(*SIZE, "legacy driver", "gpu", vsync=False)


def test_auto_falls_back_to_the_cpu_when_the_context_is_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from play_kit.platform import _sdl_native

    monkeypatch.setattr(_sdl_native, "load", lambda window_id: LegacyDriverSDL(1))
    with pytest.warns(pk.BackendFallbackWarning, match=r"OpenGL 1\.1"):
        window, renderer, info = open_window(*SIZE, "legacy driver", "auto", vsync=False)
    try:
        assert info.kind == "cpu"
    finally:
        renderer.close()
        window.close()


def test_vsync_must_be_a_bool() -> None:
    with pytest.raises(TypeError, match="vsync"):
        pk.create_app(vsync="yes")  # type: ignore[arg-type]


@pytest.mark.parametrize("backend", BACKENDS)
def test_drawing_uses_logical_coordinates_whatever_the_pixel_scale(backend: str) -> None:
    window, renderer, info = open_window(100, 80, "hidpi test", backend, vsync=False)
    try:
        scale = window.pixel_scale
        width, height = window.pixel_size
        assert (width, height) == (round(100 * scale), round(80 * scale))
        draw_list = DrawList(viewport=(100, 80))
        draw_list.reset(pk.Color(0, 0, 0))
        pk.Circle(50, 40, 20, fill="red")._emit(draw_list)
        renderer.render(draw_list)
        pixels = renderer.read_pixels()
        assert len(pixels) == width * height * 4

        def red_at(x: float, y: float) -> int:
            i = (int(y * scale) * width + int(x * scale)) * 4
            return pixels[i]

        assert red_at(50, 40) == 255  # the center, in logical coordinates
        assert red_at(50 + 25, 40) == 0  # beyond the radius
        assert red_at(50 - 15, 40) == 255  # inside it
        row = (int(40 * scale) * width) * 4
        covered = sum(pixels[row + 4 * x] > 127 for x in range(width))
        assert abs(covered - 40 * scale) <= 2  # the diameter is 40 logical pixels
        assert info.kind == backend
    finally:
        renderer.close()
        window.close()


# Backend selection with real windows ---------------------------------------------------


@pytest.mark.gpu
def test_a_gpu_failure_falls_back_to_the_cpu_with_a_warning_and_no_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from play_kit.rendering import gpu

    def broken(cls: type, width: int, height: int) -> None:
        raise RuntimeError("simulated driver failure")

    monkeypatch.setattr(gpu.OpenGLBackend, "for_window", classmethod(broken))
    app = make_app("auto")
    app.on_update(app.stop)
    with pytest.warns(pk.BackendFallbackWarning, match="simulated driver failure"):
        app.start()
    assert app.backend is not None and app.backend.kind == "cpu"
    ensure_available()


@pytest.mark.gpu
def test_an_explicit_gpu_request_that_fails_raises_instead_of_falling_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from play_kit.rendering import gpu

    def broken(cls: type, width: int, height: int) -> None:
        raise RuntimeError("simulated driver failure")

    monkeypatch.setattr(gpu.OpenGLBackend, "for_window", classmethod(broken))
    with pytest.raises(pk.BackendError, match="simulated driver failure"):
        make_app("gpu").start()
    ensure_available()


# Mouse lock --------------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_locking_the_mouse_in_a_real_window(backend: str) -> None:
    app = make_app(backend)
    stop_after(app)
    seen: dict[str, object] = {}

    def native() -> tuple[bool, bool]:
        return pygame.mouse.get_relative_mode(), pygame.mouse.get_visible()

    def move() -> None:
        seen["locked"] = native()
        post(pygame.MOUSEMOTION, pos=(80, 60), rel=(500, -20), buttons=(0, 0, 0))

    def check() -> None:
        # The person at the computer may move the mouse too, so allow for some more.
        seen["dx"] = app.mouse.dx
        app.mouse.locked = False

    def hide() -> None:
        seen["unlocked"] = native()
        app.mouse.visible = False

    script(
        app,
        {
            1: lambda: setattr(app.mouse, "locked", True),
            3: move,
            4: check,
            6: hide,
            8: lambda: seen.update(hidden=native()),
        },
        last=9,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        # Other tests in this process loaded sounds, and this computer may have no sound device.
        warnings.simplefilter("ignore", pk.SoundUnavailableWarning)
        app.start()
    assert seen["locked"] == (True, False)
    assert seen["dx"] == pytest.approx(500, abs=200)
    assert seen["unlocked"] == (False, True)
    assert seen["hidden"] == (False, False)


# Size, fullscreen, typed text and gamepads --------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_real_window_changes_its_size(backend: str) -> None:
    app = make_app(backend, resizable=True, background="black")
    app.add(pk.Rectangle(80, 60, 160, 120, fill="red"))
    scales: list[float] = []
    pictures: list[tuple[int, int, bytes]] = []

    def resize() -> None:
        app._window._window.size = (480, 240)  # type: ignore[union-attr]

    def look() -> None:
        assert app.display is not None
        scales.append(app.display.pixel_scale)

    def draw() -> None:
        if app._frame_number == 30:
            assert app._renderer is not None
            layout = app._layout
            pictures.append((layout.width, layout.height, app._renderer.read_pixels()))

    app.on_draw(draw)
    script(app, {1: look, 2: resize, 25: look}, last=32)
    app.start()
    assert app.size == SIZE
    assert scales[1] == pytest.approx(2 * scales[0])
    ((width, height, pixels),) = pictures
    assert width == round(160 * scales[1]) and height == round(120 * scales[1])
    middle = (height // 2 * width + width // 2) * 4
    assert pixels[middle] > 200 and pixels[-4] > 200  # the picture reaches its last corner


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_canvas_can_follow_a_real_window(backend: str) -> None:
    app = make_app(backend, resizable=True, scaling=False)
    sizes: list[tuple[int, int]] = []
    app.on_resize(lambda: sizes.append(app.size))

    def resize() -> None:
        app._window._window.size = (300, 200)  # type: ignore[union-attr]

    script(app, {2: resize}, last=30)
    app.start()
    assert sizes == [(300, 200)]


@pytest.mark.parametrize("backend", BACKENDS)
def test_wheel_and_text_arrive_from_the_system_queue(backend: str) -> None:
    app = make_app(backend)
    wheel: list[float] = []
    text: list[str] = []
    app.on_mouse_wheel(lambda event: wheel.append(event.wheel))
    app.on_text(text.append)

    def send() -> None:
        post(pygame.MOUSEWHEEL, x=0, y=1, precise_x=0.0, precise_y=1.25, flipped=False)
        post(pygame.TEXTINPUT, text="é")

    script(app, {2: send}, last=5)
    app.start()
    assert wheel == [1.25] and text == ["é"]


class VirtualGamepad:
    """A gamepad that SDL itself simulates, so everything above the driver is real."""

    def __init__(self) -> None:
        import ctypes

        from play_kit.platform import _sdl_native

        paths = _sdl_native.sdl_paths(_sdl_native._loaded_libraries())
        self.sdl = next(
            lib
            for lib in map(ctypes.CDLL, paths)
            if lib.SDL_WasInit(0x20)  # the one in use
        )
        self.sdl.SDL_JoystickOpen.restype = ctypes.c_void_p
        # Kind 1 is a game controller; it has 6 axes, 15 buttons and no hats.
        self.index = self.sdl.SDL_JoystickAttachVirtual(1, 6, 15, 0)
        if self.index < 0:
            pytest.skip("this SDL cannot simulate gamepads")
        self.device = ctypes.c_void_p(self.sdl.SDL_JoystickOpen(self.index))

    def button(self, button: int, down: int) -> None:
        self.sdl.SDL_JoystickSetVirtualButton(self.device, button, down)

    def axis(self, axis: int, value: int) -> None:
        self.sdl.SDL_JoystickSetVirtualAxis(self.device, axis, value)

    def unplug(self) -> None:
        self.sdl.SDL_JoystickDetachVirtual(self.index)


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_simulated_gamepad_works_from_plugging_in_to_unplugging(backend: str) -> None:
    os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"  # test windows have no focus
    app = make_app(backend)
    log: list[object] = []
    pads: list[VirtualGamepad] = []
    app.on_gamepad_press(lambda e: log.append(f"+{e.button}"))
    app.on_gamepad_release(lambda e: log.append(f"-{e.button}"))

    def look() -> None:
        pad = app.gamepad
        log.append((pad.connected, pad.left_stick, round(pad.right_trigger)))

    steps = {
        1: lambda: pads.append(VirtualGamepad()),
        10: look,
        11: lambda: (pads[0].button(0, 1), pads[0].axis(0, 32767), pads[0].axis(5, 32767)),
        20: look,
        21: lambda: app.gamepad.rumble(0.5, 0.1),
        22: lambda: pads[0].button(0, 0),
        30: lambda: pads[0].unplug(),
        40: look,
    }
    try:
        script(app, steps, last=42)  # type: ignore[arg-type]
        app.start()
    finally:
        del os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"]
    assert log[0] == (True, (0, 0), 0)
    assert sorted(map(str, log[1:3])) == ["+a", "+right_trigger"]
    assert log[3] == (True, (1, 0), 1)
    assert log[4:6] == ["-a", "-right_trigger"]
    assert log[6] == (False, (0, 0), 0)


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("own", [False, True])
def test_every_window_has_the_icon_of_the_program(
    backend: str, own: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[tuple[int, tuple[int, int], bytes]] = []

    class Window(pygame.Window):
        def set_icon(self, icon: pygame.Surface) -> None:
            shown.append((self.id, icon.get_size(), pygame.image.tobytes(icon, "RGBA")))
            super().set_icon(icon)

    monkeypatch.setattr(pygame, "Window", Window)
    app = make_app(backend)
    usual = pk.load_image(Path(pk.__file__).with_name("icon.png"))
    red, blue = pk.Image.blank(32, 32, "red"), pk.Image.blank(64, 64, "blue")
    if own:
        app.icon = red
    seen = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        seen.append(len(shown))
        if frame.number == 2:
            app.open_window(100, 80, "Side")
        elif frame.number == 5:
            app.icon = blue
        elif frame.number == 7:
            app.stop()

    app.start()
    first = red if own else usual
    assert shown[0][1] == first.size  # from the first moment, and never another one before
    before, after = shown[: seen[5]], shown[seen[5] :]
    assert {size for _, size, _ in before} == {first.size}
    assert len({window for window, _, _ in before}) == 2
    assert len(after) == 2 and {size for _, size, _ in after} == {blue.size}
    if own:
        assert shown[0][2] == bytes([255, 0, 0, 255]) * 32 * 32
