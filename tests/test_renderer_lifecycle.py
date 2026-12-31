"""Renderers and apps clean up, refuse use after close, and never leak backend errors."""

from __future__ import annotations

from typing import Any, ClassVar

import pytest

import play_kit as pk
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import KIND_CIRCLE, DrawList
from play_kit.testing import run_headless


def one_circle() -> DrawList:
    draw_list = DrawList()
    draw_list.add_shape(
        KIND_CIRCLE, 10.0, 10.0, 5.0, 5.0, 0.0, pk.Color.parse("red"), None, 0.0, 1.0
    )
    return draw_list


# CPU renderer -----------------------------------------------------------------------------


def test_a_closed_cpu_renderer_refuses_every_use() -> None:
    backend = SoftwareBackend.offscreen(32, 32)
    backend.render(one_circle())
    backend.close()
    with pytest.raises(pk.LifecycleError, match="closed"):
        backend.render(one_circle())
    with pytest.raises(pk.LifecycleError, match="closed"):
        backend.read_pixels()


def test_closing_a_cpu_renderer_twice_is_harmless() -> None:
    backend = SoftwareBackend.offscreen(8, 8)
    backend.close()
    backend.close()


def test_a_pygame_failure_while_drawing_becomes_a_backend_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from play_kit._pygame import pygame

    backend = SoftwareBackend.offscreen(16, 16)

    def broken(*args: Any) -> None:
        raise pygame.error("surface was lost")

    monkeypatch.setattr(backend, "_draw_shape", broken)
    with pytest.raises(
        pk.BackendError, match="CPU renderer failed while drawing: surface was lost"
    ):
        backend.render(one_circle())


def test_a_failure_creating_the_cpu_image_becomes_a_backend_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from play_kit._pygame import pygame

    def broken(*args: Any, **kwargs: Any) -> None:
        raise pygame.error("out of memory")

    monkeypatch.setattr(pygame, "Surface", broken)
    with pytest.raises(pk.BackendError, match="could not create its image: out of memory"):
        SoftwareBackend.offscreen(16, 16)


# GPU renderer (a fake OpenGL context, so every failure can be provoked) -------------------


class Released:
    def __init__(self, log: list[str], name: str) -> None:
        self.log, self.name = log, name

    def release(self) -> None:
        self.log.append(self.name)


class FakeContext:
    """Just enough of a moderngl context for the renderer to initialize, failing on request."""

    info: ClassVar[dict[str, str]] = {"GL_RENDERER": "Fake GPU"}
    version_code = 330

    def __init__(self, *, fail_at: str | None = None) -> None:
        self.log: list[str] = []
        self.fail_at = fail_at
        self.blend_func = None

    def _make(self, name: str) -> Released:
        if self.fail_at == name:
            raise RuntimeError(f"{name} failed")
        return Released(self.log, name)

    def simple_framebuffer(self, size: tuple[int, int], components: int) -> Any:
        target = self._make("framebuffer")
        target.size = size  # type: ignore[attr-defined]
        return target

    def program(self, **sources: str) -> Any:
        program = self._make("program")
        program.__class__ = type("Program", (Released,), {"__getitem__": lambda s, k: Slot()})
        return program

    def buffer(self, *args: Any, **kwargs: Any) -> Any:
        return self._make("buffer")

    def texture(self, *args: Any, **kwargs: Any) -> Any:
        return self._make("texture")

    def vertex_array(self, *args: Any, **kwargs: Any) -> Any:
        return self._make("vao")

    def enable(self, flag: int) -> None:
        pass

    def release(self) -> None:
        self.log.append("context")


class Slot:
    value: Any = None


@pytest.fixture
def gpu_module() -> Any:
    pytest.importorskip("moderngl")
    from play_kit.rendering import gpu

    return gpu


def test_a_failed_gpu_init_releases_what_it_already_created(gpu_module: Any) -> None:
    ctx = FakeContext(fail_at="vao")
    with pytest.raises(RuntimeError, match="vao failed"):
        gpu_module.OpenGLBackend(ctx, 32, 32, offscreen=True)
    assert set(ctx.log) == {"framebuffer", "program", "buffer", "texture", "context"}


def test_a_failed_gpu_init_releases_even_when_release_itself_fails(gpu_module: Any) -> None:
    ctx = FakeContext(fail_at="program")

    def failing_release() -> None:
        raise RuntimeError("context already lost")

    ctx.release = failing_release  # type: ignore[method-assign]
    with pytest.raises(
        RuntimeError, match="program failed"
    ):  # the original error, not the cleanup's
        gpu_module.OpenGLBackend(ctx, 32, 32, offscreen=True)


def test_a_window_renderer_never_releases_the_windows_context(gpu_module: Any) -> None:
    ctx = FakeContext(fail_at="program")
    ctx.detect_framebuffer = lambda: ctx._make("framebuffer")  # type: ignore[attr-defined]
    ctx.detect_framebuffer().size = (64, 64)  # type: ignore[attr-defined]
    with pytest.raises(Exception):  # noqa: B017, PT011 - size missing or program failure
        gpu_module.OpenGLBackend(ctx, 32, 32, offscreen=False)
    assert "context" not in ctx.log and "framebuffer" not in ctx.log


@pytest.mark.gpu
def test_a_closed_gpu_renderer_refuses_every_use() -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    backend = OpenGLBackend.offscreen(32, 32)
    backend.render(one_circle())
    backend.close()
    for action in (
        lambda: backend.render(one_circle()),
        backend.read_pixels,
        backend.finish,
    ):
        with pytest.raises(pk.LifecycleError, match="closed"):
            action()
    backend.close()  # twice is harmless


@pytest.mark.gpu
def test_a_gpu_failure_while_drawing_becomes_a_backend_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import moderngl

    from play_kit.rendering.gpu import OpenGLBackend

    backend = OpenGLBackend.offscreen(32, 32)
    try:

        def broken(*args: Any, **kwargs: Any) -> None:
            raise moderngl.Error("context lost")

        monkeypatch.setattr(backend, "_ensure_capacity", broken)
        with pytest.raises(
            pk.BackendError, match="GPU renderer failed while drawing: context lost"
        ):
            backend.render(one_circle())
    finally:
        monkeypatch.undo()
        backend.close()


@pytest.mark.gpu
def test_many_offscreen_renderers_can_be_opened_and_closed() -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    for _ in range(20):
        backend = OpenGLBackend.offscreen(16, 16)
        backend.render(one_circle())
        backend.close()


# Application ------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [1, 0, "yes", None, 1.0])
def test_vsync_must_be_a_real_boolean(bad: object) -> None:
    with pytest.raises(TypeError, match="vsync must be True or False"):
        pk.create_app(vsync=bad)  # type: ignore[arg-type]
    app = pk.create_app()
    with pytest.raises(TypeError, match="vsync must be True or False"):
        app.vsync = bad  # type: ignore[assignment]
    assert app.vsync is True


def test_vsync_can_be_turned_off_and_back_on() -> None:
    app = pk.create_app(vsync=False)
    assert app.vsync is False
    app.vsync = True
    assert app.vsync is True


def test_display_is_unknown_until_the_app_starts_and_known_after() -> None:
    app = pk.create_app(400, 300)
    assert app.display is None
    run_headless(app, frames=1, pixel_scale=2.0)
    assert app.display == pk.DisplayInfo(
        size=(400, 300), pixel_size=(800, 600), pixel_scale=2.0, vsync=False, refresh_rate=None
    )


class FakeWindow:
    def __init__(self, *, vsync: bool, refresh_rate: float | None) -> None:
        self.vsync, self.refresh_rate = vsync, refresh_rate


@pytest.mark.parametrize(
    ("requested", "fps", "window", "pacing"),
    [
        (True, 60, (True, 60.0), "vsync"),  # real vsync, fps near refresh: the display paces
        (True, None, (True, 60.0), "vsync"),
        (True, 30, (True, 60.0), "vsync"),  # lower fps: sleeps, aims at a refresh
        (True, None, (False, 60.0), "sleep"),  # CPU renderer: capped at refresh, by sleeping
        (False, None, (False, 60.0), "uncapped"),  # explicitly unlimited
        (True, None, (False, None), "uncapped"),  # no known refresh rate
        (False, 60, (False, 60.0), "sleep"),
    ],
)
def test_pacing_follows_what_the_window_can_really_do(
    requested: bool, fps: int | None, window: tuple[bool, float | None], pacing: str
) -> None:
    app = pk.create_app(vsync=requested, fps=fps)
    clock = app._clock_for(FakeWindow(vsync=window[0], refresh_rate=window[1]))  # type: ignore[arg-type]
    assert clock.pacing == pacing


def test_a_cap_emulated_for_the_cpu_renderer_uses_the_refresh_rate() -> None:
    app = pk.create_app(vsync=True, fps=None)
    clock = app._clock_for(FakeWindow(vsync=False, refresh_rate=120.0))  # type: ignore[arg-type]
    assert clock._fps == pytest.approx(120.0)
