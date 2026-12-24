"""Backend selection: GPU only when it is real, and never a silent fallback."""

from __future__ import annotations

import warnings

import pytest

import play_kit as pk
from play_kit.rendering import selection
from play_kit.rendering.gpu import is_software_renderer


class FakeBackend:
    def __init__(self, kind: str, hardware: bool, device: str = "Fake device") -> None:
        self.kind = kind
        self.name = "fake-" + kind
        self.device = device
        self.hardware_accelerated = hardware
        self.closed = False

    def render(self, draw_list: object) -> None: ...

    def read_pixels(self) -> bytes:
        return b""

    def close(self) -> None:
        self.closed = True


def select(preference: str, gpu: FakeBackend | Exception):  # type: ignore[no-untyped-def]
    cpu = FakeBackend("cpu", hardware=False)

    def open_gpu() -> tuple[None, FakeBackend]:
        if isinstance(gpu, Exception):
            raise gpu
        return None, gpu

    _, backend, info = selection._select(
        preference,  # type: ignore[arg-type]
        open_gpu,  # type: ignore[arg-type]
        lambda: (None, cpu),  # type: ignore[arg-type,return-value]
        lambda _, b: b.close(),
    )
    return backend, info


def test_auto_uses_a_hardware_gpu_without_warning() -> None:
    gpu = FakeBackend("gpu", hardware=True)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        backend, info = select("auto", gpu)
    assert backend is gpu
    assert info.kind == "gpu" and info.hardware_accelerated and info.requested == "auto"


def test_auto_falls_back_loudly_when_the_gpu_fails() -> None:
    with pytest.warns(pk.BackendFallbackWarning, match="could not start"):
        backend, info = select("auto", RuntimeError("no GL 3.3"))
    assert backend.kind == "cpu"
    assert "no GL 3.3" in info.reason


def test_auto_rejects_software_opengl_drivers() -> None:
    gpu = FakeBackend("gpu", hardware=False, device="llvmpipe (LLVM 15)")
    with pytest.warns(pk.BackendFallbackWarning, match="software-only"):
        backend, info = select("auto", gpu)
    assert backend.kind == "cpu" and gpu.closed
    assert "llvmpipe" in info.reason


def test_explicit_gpu_raises_instead_of_falling_back() -> None:
    with pytest.raises(pk.BackendError, match="requested"):
        select("gpu", RuntimeError("no GL 3.3"))


def test_explicit_gpu_on_a_software_driver_is_allowed_but_labelled() -> None:
    backend, info = select("gpu", FakeBackend("gpu", hardware=False, device="llvmpipe"))
    assert backend.kind == "gpu" and not info.hardware_accelerated
    assert "software" in info.reason


def test_explicit_cpu_never_touches_the_gpu() -> None:
    backend, info = select("cpu", AssertionError("GPU must not be opened"))
    assert backend.kind == "cpu" and info.requested == "cpu"


def test_environment_variable_overrides_only_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(selection.ENV_VAR, "CPU")
    assert selection.resolve_preference("auto") == "cpu"
    assert selection.resolve_preference("gpu") == "gpu"
    monkeypatch.setenv(selection.ENV_VAR, "metal")
    with pytest.raises(pk.BackendError, match=selection.ENV_VAR):
        selection.resolve_preference("auto")


@pytest.mark.parametrize(
    ("renderer", "software"),
    [
        ("Apple M4", False),
        ("NVIDIA GeForce RTX 4070/PCIe/SSE2", False),
        ("AMD Radeon Pro 5500M OpenGL Engine", False),
        ("llvmpipe (LLVM 15.0.7, 256 bits)", True),
        ("Apple Software Renderer", True),
        ("Google SwiftShader", True),
        ("GDI Generic", True),
    ],
)
def test_software_renderer_detection(renderer: str, software: bool) -> None:
    assert is_software_renderer(renderer) is software


def test_backend_info_is_recorded_on_the_app() -> None:
    from play_kit.testing import run_headless

    app = pk.create_app(10, 10)
    assert app.backend is None
    run_headless(app, frames=1, backend="cpu")
    assert app.backend is not None and app.backend.kind == "cpu"
    assert "cpu renderer" in str(app.backend)
