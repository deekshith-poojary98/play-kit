"""Pixel data shared by images, and how renderers learn to forget their copies of it.

An `ImageData` is the decoded, premultiplied RGBA8 pixels of one image file (or
buffer). It may be drawn by any number of renderers, each of which keeps its own
copy (a GPU texture, a CPU surface) keyed by `ImageData.id`. Its size never changes.
`replace` gives it new pixels and a new `version`, and a renderer whose copy has
another version refreshes it the next time it draws the image.

Renderers never poll for stale copies. Each open renderer registers a release
queue here; `release_everywhere` pushes an id onto every queue, and a renderer
drops its copies of the queued ids at the start of its next frame, on its own
thread. That happens when an `ImageData` is garbage-collected (its finalizer)
and when its renderer copies are released on request: the pixels stay, so a
later draw simply uploads them again. Finalizers may run on any thread, so they
only ever call `SimpleQueue.put`.

Loading the same file twice should give the same object: `file_identity` keys a
file by device, inode, size and modification time (so different spellings of
one file agree, and a rewritten file does not), and `WeakCache` keeps an entry
exactly as long as something else keeps its value alive.
"""

from __future__ import annotations

import itertools
import os
import threading
import weakref
from collections.abc import Callable, Hashable
from pathlib import Path
from queue import SimpleQueue
from typing import Generic, TypeVar

MAX_IMAGE_SIZE = 4096
"""Largest width or height of an image, in pixels. Larger images are rejected, not tiled."""

_ids = itertools.count(1)
_queues: dict[int, SimpleQueue[int]] = {}
_tokens = itertools.count(1)


def release_everywhere(image_id: int) -> None:
    """Ask every open renderer to drop its copies of ``image_id`` before its next frame."""
    for queue in tuple(_queues.values()):
        queue.put(image_id)


def register_renderer() -> tuple[int, SimpleQueue[int]]:
    """A release queue for a new renderer, and the token that unregisters it."""
    token = next(_tokens)
    queue: SimpleQueue[int] = SimpleQueue()
    _queues[token] = queue
    return token, queue


def unregister_renderer(token: int) -> None:
    _queues.pop(token, None)


def drain(queue: SimpleQueue[int]) -> list[int]:
    """Every id queued so far (empty in almost every frame, so cheap to call per frame)."""
    released: list[int] = []
    while not queue.empty():
        released.append(queue.get_nowait())
    return released


class ImageData:
    """Decoded pixels: premultiplied RGBA8, top row first.

    Renderer copies are found by `id`, which is never reused. When the last
    reference goes, every open renderer is told to drop its copies.
    """

    __slots__ = ("__weakref__", "height", "id", "pixels", "version", "width")

    def __init__(self, pixels: bytes, width: int, height: int) -> None:
        check_image_size(width, height)
        if len(pixels) != width * height * 4:
            raise ValueError(
                f"Expected {width * height * 4} bytes of RGBA pixels for a {width}x{height} "
                f"image, got {len(pixels)}."
            )
        self.pixels = bytes(pixels)
        self.width = width
        self.height = height
        self.id = next(_ids)
        self.version = 0
        weakref.finalize(self, release_everywhere, self.id)

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    def replace(self, pixels: bytes, x: int, y: int, width: int, height: int) -> None:
        """Put new premultiplied pixels into a rectangle, which must lie inside the image."""
        if width == self.width and height == self.height:
            self.pixels = pixels
        else:
            whole = bytearray(self.pixels)
            row = width * 4
            for line in range(height):
                at = ((y + line) * self.width + x) * 4
                whole[at : at + row] = pixels[line * row : (line + 1) * row]
            self.pixels = bytes(whole)
        self.version += 1

    def release_renderer_copies(self) -> None:
        """Make every renderer drop its texture or surface; the pixels stay and stay valid."""
        release_everywhere(self.id)

    def __repr__(self) -> str:
        return f"ImageData(id={self.id}, {self.width}x{self.height})"


def check_image_size(width: object, height: object) -> None:
    for name, value in (("width", width), ("height", height)):
        if type(value) is not int:
            raise TypeError(f"Image {name} must be a whole number, got {value!r}.")
        if not 1 <= value <= MAX_IMAGE_SIZE:
            raise ValueError(
                f"Images can be at most {MAX_IMAGE_SIZE}x{MAX_IMAGE_SIZE} pixels; this one is "
                f"{width}x{height}. Scale it down, or split it into several images."
            )


def decode_image_file(path: str | os.PathLike[str]) -> ImageData:
    """Read an image file (PNG, JPEG, BMP, ...) into premultiplied pixels."""
    from .._pygame import pygame

    surface = pygame.image.load(os.fspath(path))
    width, height = surface.get_size()
    check_image_size(width, height)
    straight = pygame.image.tobytes(surface, "RGBA")
    premultiplied = pygame.image.frombytes(straight, (width, height), "RGBA").premul_alpha()
    return ImageData(pygame.image.tobytes(premultiplied, "RGBA"), width, height)


def file_identity(path: str | os.PathLike[str]) -> tuple[Path, Hashable]:
    """The resolved path of an existing file, and a key that identifies its current contents.

    Different spellings of one file (letter case on a case-insensitive disk, symlinks,
    ``..``, hard links) share a key; a rewrite with a new size or modification time gets
    a new one. A filesystem without inode numbers falls back to the normalized path.
    Raises `FileNotFoundError` for a missing file.
    """
    resolved = Path(path).expanduser().resolve(strict=True)
    stat = os.stat(resolved)
    if stat.st_ino:
        return resolved, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
    return resolved, ("path", os.path.normcase(str(resolved)), stat.st_size, stat.st_mtime_ns)


T = TypeVar("T")


class WeakCache(Generic[T]):
    """Values by key, kept only while something outside the cache uses them. Thread-safe.

    Creating a value happens outside the lock, so a slow decode does not block other
    keys; if two threads create the same key at once, both get the first one stored.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: weakref.WeakValueDictionary[Hashable, T] = weakref.WeakValueDictionary()

    def get_or_create(self, key: Hashable, create: Callable[[], T]) -> T:
        with self._lock:
            value = self._entries.get(key)
        if value is not None:
            return value
        created = create()
        with self._lock:
            value = self._entries.get(key)
            if value is None:
                self._entries[key] = value = created
        return value

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
