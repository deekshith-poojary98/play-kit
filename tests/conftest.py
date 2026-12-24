from __future__ import annotations

import os

import pytest

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Keep test runs independent of a developer's shell configuration.
os.environ.pop("PLAY_KIT_BACKEND", None)


def _gpu_available() -> bool:
    try:
        import moderngl

        ctx = moderngl.create_standalone_context(require=330)
        ctx.release()
        return True
    except Exception:
        return False


GPU_AVAILABLE = _gpu_available()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if GPU_AVAILABLE:
        return
    skip = pytest.mark.skip(reason="no OpenGL 3.3 context available on this machine")
    for item in items:
        if "gpu" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(params=["cpu", pytest.param("gpu", marks=pytest.mark.gpu)])
def backend(request: pytest.FixtureRequest) -> str:
    """Run a test once per renderer; the GPU run is skipped when there is no GPU."""
    return str(request.param)
