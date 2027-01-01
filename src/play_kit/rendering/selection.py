"""Choosing a renderer: GPU when it is real and working, CPU otherwise, never silently."""

from __future__ import annotations

import os
import warnings
from collections.abc import Callable
from typing import TYPE_CHECKING, TypeVar

from ..errors import BackendError, BackendFallbackWarning, LifecycleError
from .backend import BackendInfo, BackendPreference, RenderBackend

if TYPE_CHECKING:
    from ..platform import Window

ENV_VAR = "PLAY_KIT_BACKEND"
PREFERENCES: tuple[BackendPreference, ...] = ("auto", "gpu", "cpu")

T = TypeVar("T")


def validate_preference(value: str) -> BackendPreference:
    for preference in PREFERENCES:
        if value == preference:
            return preference
    raise BackendError(f"backend must be 'auto', 'gpu' or 'cpu', got {value!r}.")


def resolve_preference(requested: str) -> BackendPreference:
    """Apply the ``PLAY_KIT_BACKEND`` environment override, which only replaces ``"auto"``."""
    preference = validate_preference(requested)
    if preference == "auto":
        override = os.environ.get(ENV_VAR, "").strip().lower()
        if override:
            try:
                return validate_preference(override)
            except BackendError:
                raise BackendError(
                    f"{ENV_VAR} must be 'auto', 'gpu' or 'cpu', got {override!r}."
                ) from None
    return preference


def open_window(
    width: int,
    height: int,
    title: str,
    requested: str,
    *,
    vsync: bool = True,
    resizable: bool = False,
    fullscreen: bool = False,
    icon: tuple[bytes, int, int] | None = None,
) -> tuple[Window, RenderBackend, BackendInfo]:
    """Open a window with the best renderer allowed by ``requested``.

    Importing the platform layer verifies pygame-ce first, and a second window
    is refused before any renderer is tried, so neither can look like (or
    trigger) a GPU fallback.
    """
    from ..platform.sdl import SDLWindow, ensure_available

    ensure_available()

    def open_native(*, opengl: bool) -> SDLWindow:
        return SDLWindow(
            width, height, title, opengl=opengl, vsync=vsync, resizable=resizable,
            fullscreen=fullscreen, icon=icon,
        )  # fmt: skip

    def open_gpu() -> tuple[Window, RenderBackend]:
        from .gpu import OpenGLBackend

        window = open_native(opengl=True)
        try:
            backend = OpenGLBackend.for_window(width, height)
            window.adopt_pixel_size(backend.pixel_size)
            return window, backend
        except BaseException:
            window.close()
            raise

    def open_cpu() -> tuple[Window, RenderBackend]:
        from .cpu import SoftwareBackend

        window = open_native(opengl=False)
        backend = SoftwareBackend(
            window.surface, scale=window.pixel_scale, window=lambda: window.surface
        )
        return window, backend

    def close(window: Window, backend: RenderBackend) -> None:
        backend.close()
        window.close()

    return _select(resolve_preference(requested), open_gpu, open_cpu, close)


def open_side_window(
    parent: Window, width: int, height: int, title: str, *, resizable: bool
) -> tuple[Window, RenderBackend, BackendInfo]:
    """Open one more window, which belongs to the main one. The CPU renderer draws it."""
    from ..platform.sdl import SDLWindow
    from .cpu import SoftwareBackend

    assert isinstance(parent, SDLWindow)
    window = SDLWindow(width, height, title, opengl=False, resizable=resizable, parent=parent)
    try:
        backend = SoftwareBackend(
            window.surface, scale=window.pixel_scale, window=lambda: window.surface
        )
    except BaseException:
        window.close()
        raise
    return _finish("cpu", (window, backend), "more windows are drawn by the CPU renderer")


def open_offscreen(
    width: int, height: int, requested: str, *, scale: float = 1.0
) -> tuple[RenderBackend, BackendInfo]:
    """Create a renderer that draws into an image instead of a window.

    ``scale`` is the number of image pixels per logical pixel.
    """

    def open_gpu() -> tuple[None, RenderBackend]:
        from .gpu import OpenGLBackend

        return None, OpenGLBackend.offscreen(width, height, scale=scale)

    def open_cpu() -> tuple[None, RenderBackend]:
        from .cpu import SoftwareBackend

        return None, SoftwareBackend.offscreen(width, height, scale=scale)

    _, backend, info = _select(
        resolve_preference(requested), open_gpu, open_cpu, lambda _, b: b.close()
    )
    return backend, info


def _select(
    preference: BackendPreference,
    open_gpu: Callable[[], tuple[T, RenderBackend]],
    open_cpu: Callable[[], tuple[T, RenderBackend]],
    close: Callable[[T, RenderBackend], None],
) -> tuple[T, RenderBackend, BackendInfo]:
    if preference == "cpu":
        return _finish(preference, open_cpu(), "the CPU renderer was requested")

    try:
        opened = open_gpu()
    except LifecycleError:
        raise  # a usage error, not a reason to try another renderer
    except Exception as exc:
        if preference == "gpu":
            raise BackendError(
                f"The GPU renderer was requested but could not start: {exc}"
            ) from exc
        return _fall_back(preference, open_cpu, f"the GPU renderer could not start ({exc})")

    backend = opened[1]
    if preference == "gpu":
        reason = "the GPU renderer was requested"
        if not backend.hardware_accelerated:
            reason += f"; note that the driver ({backend.device}) rasterizes in software"
        return _finish(preference, opened, reason)
    if backend.hardware_accelerated:
        return _finish(preference, opened, "a hardware-accelerated OpenGL 3.3 driver is available")

    device = backend.device
    close(*opened)
    return _fall_back(preference, open_cpu, f"the only OpenGL driver ({device}) is software-only")


def _fall_back(
    preference: BackendPreference,
    open_cpu: Callable[[], tuple[T, RenderBackend]],
    why: str,
) -> tuple[T, RenderBackend, BackendInfo]:
    reason = f"fell back to the CPU renderer because {why}"
    warnings.warn(
        f"Play-Kit {reason}. Rendering large scenes will be slower. "
        f"Check `app.backend` for details, or set {ENV_VAR}=cpu to choose it explicitly.",
        BackendFallbackWarning,
        stacklevel=5,  # point at the user's app.start() / run_headless() call
    )
    return _finish(preference, open_cpu(), reason)


def _finish(
    preference: BackendPreference, opened: tuple[T, RenderBackend], reason: str
) -> tuple[T, RenderBackend, BackendInfo]:
    resource, backend = opened
    info = BackendInfo(
        kind=backend.kind,
        name=backend.name,
        device=backend.device,
        hardware_accelerated=backend.hardware_accelerated,
        requested=preference,
        reason=reason,
    )
    return resource, backend, info
