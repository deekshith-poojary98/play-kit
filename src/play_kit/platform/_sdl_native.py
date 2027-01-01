"""The few SDL2 calls pygame-ce does not expose, made on the SDL library it already loaded.

``pygame.Window`` offers HiDPI but no swap interval (vsync) and no per-window
refresh rate. SDL has both. pygame-ce ships its own SDL2 library; to change
*that* library's OpenGL context we must call into the same loaded instance, so
the library is found among the modules already mapped into this process rather
than loaded again by name (which could pick a different copy, or none).

Everything here is best-effort: any failure yields ``None``, and callers report
vsync as unavailable instead of claiming it. Found modules are verified by asking
them about the real window (`SDL_GetWindowFromID`).

Windows is implemented from the documented Win32 API but has not been tested.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import re
import sys
from collections.abc import Iterable
from typing import Any

# "libSDL2-2.0.0.dylib", "libSDL2-2.0.so.0", "SDL2.dll", "SDL2-<hash>.dll" -- but not
# "libSDL2_image", "libSDL2_ttf", "SDL2_mixer.dll"...
_SDL_NAME = re.compile(r"^(?:lib)?SDL2(?![_a-zA-Z])", re.IGNORECASE)


def is_sdl_library(path: str) -> bool:
    """True when ``path`` looks like the SDL2 core library (not SDL2_image and friends)."""
    return _SDL_NAME.match(os.path.basename(path)) is not None


def sdl_paths(candidates: Iterable[str]) -> list[str]:
    """The distinct SDL2 core libraries among ``candidates``, in order."""
    found: list[str] = []
    for path in candidates:
        if is_sdl_library(path) and path not in found:
            found.append(path)
    return found


def parse_proc_maps(text: str) -> list[str]:
    """File paths mapped into a process, from the text of ``/proc/<pid>/maps``."""
    paths = []
    for line in text.splitlines():
        parts = line.split(None, 5)
        if len(parts) == 6 and parts[5].startswith("/"):
            paths.append(parts[5].removesuffix(" (deleted)"))
    return paths


def _loaded_libraries() -> list[str]:
    """Paths of the libraries currently loaded into this process."""
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None)
        libc._dyld_image_count.restype = ctypes.c_uint32
        libc._dyld_get_image_name.restype = ctypes.c_char_p
        libc._dyld_get_image_name.argtypes = [ctypes.c_uint32]
        names = (libc._dyld_get_image_name(i) for i in range(libc._dyld_image_count()))
        return [name.decode() for name in names if name]
    if sys.platform.startswith("linux"):
        with open("/proc/self/maps", encoding="utf-8", errors="replace") as maps:
            return parse_proc_maps(maps.read())
    if sys.platform == "win32":
        return _windows_modules()
    return []


def name_program(title: str) -> None:
    """Tell Windows that this is a program of its own, and not one more window of Python.

    Without it, the taskbar may show the icon of Python. Nothing happens on other systems, in a
    packaged program, which has its own file, or when the program has a name already.
    """
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    with contextlib.suppress(OSError, AttributeError):  # pragma: no cover - needs Windows
        shell32 = ctypes.WinDLL("shell32")
        name = ctypes.c_wchar_p()
        if shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(name)) != 0:
            shell32.SetCurrentProcessExplicitAppUserModelID(program_name(title))


def program_name(title: str) -> str:
    """A name as Windows wants it: short, and without spaces."""
    return "PlayKit." + (re.sub(r"\W+", "", title)[:100] or "Program")


def _windows_modules() -> list[str]:  # pragma: no cover - needs Windows
    if sys.platform != "win32":
        return []
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EnumProcessModules.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.HMODULE),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    psapi.GetModuleFileNameExW.argtypes = [
        wintypes.HANDLE,
        wintypes.HMODULE,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    process = kernel32.GetCurrentProcess()
    needed = wintypes.DWORD()
    count = 1024
    modules = (wintypes.HMODULE * count)()
    if not psapi.EnumProcessModules(process, modules, ctypes.sizeof(modules), ctypes.byref(needed)):
        return []
    paths = []
    buffer = ctypes.create_unicode_buffer(1024)
    for i in range(min(needed.value // ctypes.sizeof(wintypes.HMODULE), count)):
        if psapi.GetModuleFileNameExW(process, modules[i], buffer, len(buffer)):
            paths.append(buffer.value)
    return paths


def parse_gl_version(text: str) -> tuple[int, int] | None:
    """(major, minor) from a GL_VERSION string such as "3.3.0 NVIDIA 5xx" or "4.1 Metal"."""
    match = re.match(r"\s*(?:OpenGL ES\s+)?(\d+)\.(\d+)", text)
    return (int(match.group(1)), int(match.group(2))) if match else None


_FULLSCREEN = 0x1  # SDL_WINDOW_FULLSCREEN, also part of SDL_WINDOW_FULLSCREEN_DESKTOP


class _DisplayMode(ctypes.Structure):
    _fields_ = [
        ("format", ctypes.c_uint32),
        ("w", ctypes.c_int),
        ("h", ctypes.c_int),
        ("refresh_rate", ctypes.c_int),
        ("driverdata", ctypes.c_void_p),
    ]


class NativeSDL:
    """Handles to the SDL calls Play-Kit needs, on a verified library instance."""

    def __init__(self, library: Any, path: str) -> None:
        self.path = path
        self._lib = library
        lib = library
        lib.SDL_GL_SetSwapInterval.argtypes = [ctypes.c_int]
        lib.SDL_GL_SetSwapInterval.restype = ctypes.c_int
        lib.SDL_GL_GetSwapInterval.restype = ctypes.c_int
        lib.SDL_GetWindowFromID.argtypes = [ctypes.c_uint32]
        lib.SDL_GetWindowFromID.restype = ctypes.c_void_p
        lib.SDL_GetWindowFlags.argtypes = [ctypes.c_void_p]
        lib.SDL_GetWindowFlags.restype = ctypes.c_uint32
        lib.SDL_GL_GetDrawableSize.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
        ]
        lib.SDL_GL_GetDrawableSize.restype = None
        lib.SDL_GetWindowDisplayIndex.argtypes = [ctypes.c_void_p]
        lib.SDL_GetWindowDisplayIndex.restype = ctypes.c_int
        lib.SDL_GetCurrentDisplayMode.argtypes = [ctypes.c_int, ctypes.POINTER(_DisplayMode)]
        lib.SDL_GetCurrentDisplayMode.restype = ctypes.c_int

    def current_context(self) -> tuple[int, int] | None:
        """The OpenGL window and context that drawing goes to, for `restore_context`."""
        lib = self._lib
        lib.SDL_GL_GetCurrentWindow.restype = ctypes.c_void_p
        lib.SDL_GL_GetCurrentContext.restype = ctypes.c_void_p
        lib.SDL_GL_MakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.SDL_GL_MakeCurrent.restype = ctypes.c_int
        window, context = lib.SDL_GL_GetCurrentWindow(), lib.SDL_GL_GetCurrentContext()
        return (window, context) if window and context else None

    def restore_context(self, context: tuple[int, int]) -> None:
        """Draw there again. On some systems, showing another window changes it."""
        self._lib.SDL_GL_MakeCurrent(*context)

    def owns_window(self, window_id: int) -> bool:
        """True when this SDL instance created the window with this id."""
        return bool(self._lib.SDL_GetWindowFromID(window_id))

    def drawable_size(self, window_id: int) -> tuple[int, int] | None:
        """The size of an OpenGL window in physical pixels, or None if unknown."""
        window = self._lib.SDL_GetWindowFromID(window_id)
        if not window:
            return None
        width, height = ctypes.c_int(), ctypes.c_int()
        self._lib.SDL_GL_GetDrawableSize(window, ctypes.byref(width), ctypes.byref(height))
        if width.value < 1 or height.value < 1:
            return None
        return width.value, height.value

    def is_fullscreen(self, window_id: int) -> bool | None:
        """Whether the window covers the whole display, or None if unknown."""
        window = self._lib.SDL_GetWindowFromID(window_id)
        if not window:
            return None
        return bool(self._lib.SDL_GetWindowFlags(window) & _FULLSCREEN)

    def set_swap_interval(self, interval: int) -> int | None:
        """Set the swap interval of the current OpenGL context; return what SDL reports after.

        None means the driver refused (or the call failed).
        """
        if self._lib.SDL_GL_SetSwapInterval(interval) != 0:
            return None
        return int(self._lib.SDL_GL_GetSwapInterval())

    def opengl_version(self) -> tuple[int, int] | None:
        """The (major, minor) version of the current OpenGL context, or None if unknown.

        Asked through SDL's own function loader, which also resolves the OpenGL 1.1 entry
        points of a legacy driver. Needed because SDL can hand back a window whose context
        is older than the one requested (a Windows machine without a real OpenGL driver),
        and moderngl then calls entry points that do not exist and crashes the process.
        """
        try:
            lib = self._lib
            lib.SDL_GL_GetProcAddress.argtypes = [ctypes.c_char_p]
            lib.SDL_GL_GetProcAddress.restype = ctypes.c_void_p
            address = lib.SDL_GL_GetProcAddress(b"glGetString")
            if not address:
                return None
            prototype = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)  # Windows-only name
            get_string = prototype(ctypes.c_char_p, ctypes.c_uint)(address)
            text = get_string(0x1F02)  # GL_VERSION
        except Exception:
            return None
        return parse_gl_version(text.decode("ascii", "replace")) if text else None

    def refresh_rate(self, window_id: int) -> float | None:
        """The refresh rate (Hz) of the display the window is on, or None if unknown."""
        window = self._lib.SDL_GetWindowFromID(window_id)
        if not window:
            return None
        index = self._lib.SDL_GetWindowDisplayIndex(window)
        if index < 0:
            return None
        mode = _DisplayMode()
        if self._lib.SDL_GetCurrentDisplayMode(index, ctypes.byref(mode)) != 0:
            return None
        return float(mode.refresh_rate) if mode.refresh_rate > 0 else None


def load(window_id: int) -> NativeSDL | None:
    """The SDL library that owns window ``window_id``, or None if it cannot be found."""
    try:
        paths = sdl_paths(_loaded_libraries())
    except Exception:
        return None
    for path in paths:
        try:
            native = NativeSDL(ctypes.CDLL(path), path)
            if native.owns_window(window_id):
                return native
        except Exception:
            continue
    return None
