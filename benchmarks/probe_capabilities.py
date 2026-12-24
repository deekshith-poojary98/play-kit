"""Report what the candidate platform/rendering dependencies actually provide.

Run: python benchmarks/probe_capabilities.py

This is an investigation tool, not part of the framework. It prints the real
OpenGL vendor/renderer string (so "GPU" claims can be verified), whether a
windowed GL 3.3 core context can be created through SDL, and which SDL render
drivers exist.
"""

from __future__ import annotations

import os
import platform
import sys

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def section(title: str) -> None:
    print(f"\n== {title} ==")


def probe_standalone_gl() -> None:
    section("moderngl standalone (offscreen) context")
    try:
        import moderngl

        ctx = moderngl.create_standalone_context(require=330)
        info = ctx.info
        print("version :", ctx.version_code)
        print("vendor  :", info["GL_VENDOR"])
        print("renderer:", info["GL_RENDERER"])
        print("max tex :", info["GL_MAX_TEXTURE_SIZE"])
        ctx.release()
    except Exception as exc:  # investigation script: report any failure
        print("FAILED:", type(exc).__name__, exc)


def probe_sdl_window_gl() -> None:
    section("pygame-ce (SDL2) window + OpenGL 3.3 core + moderngl")
    try:
        import moderngl
        import pygame

        pygame.display.init()
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
        pygame.display.gl_set_attribute(
            pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE
        )
        pygame.display.gl_set_attribute(
            pygame.GL_CONTEXT_FLAGS, pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG
        )
        pygame.display.set_mode((320, 240), pygame.OPENGL | pygame.DOUBLEBUF | pygame.HIDDEN)
        ctx = moderngl.create_context()
        print("SDL version:", pygame.version.SDL)
        print("GL version :", ctx.version_code)
        print("renderer   :", ctx.info["GL_RENDERER"])
        ctx.release()
        pygame.display.quit()
    except Exception as exc:
        print("FAILED:", type(exc).__name__, exc)


def probe_sdl_render_drivers() -> None:
    section("SDL render drivers (pygame-ce)")
    try:
        from pygame._sdl2 import video

        for drv in video.get_drivers():
            print(f"{drv.name:12} hardware={bool(drv.flags & 2)}")
    except Exception as exc:
        print("FAILED:", type(exc).__name__, exc)


def main() -> None:
    print("python  :", sys.version.split()[0], platform.platform())
    probe_standalone_gl()
    probe_sdl_window_gl()
    probe_sdl_render_drivers()


if __name__ == "__main__":
    main()
