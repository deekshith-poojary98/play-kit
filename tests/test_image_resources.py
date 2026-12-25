"""Image pixel data: size limits, decoding, file identity, the load cache, and how renderers
release their copies (on request and when the data is garbage-collected)."""

from __future__ import annotations

import gc
import os
import threading
import weakref
from pathlib import Path

import pytest

import play_kit as pk
from play_kit._pygame import pygame
from play_kit.rendering import resources
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.resources import (
    MAX_IMAGE_SIZE,
    ImageData,
    WeakCache,
    decode_image_file,
    file_identity,
)

WHITE = pk.Color(255, 255, 255)


def solid(r: int, g: int, b: int, a: int = 255, size: int = 4) -> ImageData:
    return ImageData(bytes([r, g, b, a]) * (size * size), size, size)


def draw(draw_list: DrawList, data: ImageData, x: float = 8.0) -> None:
    w, h = data.size
    draw_list.add_image(data, x, 8, w / 2, h / 2, 0, (0, 0, w, h), WHITE, 1.0, False)


def frame(backend: SoftwareBackend, *images: ImageData) -> bytes:
    dl = DrawList(viewport=(32, 16))
    dl.reset(pk.Color(0, 0, 0))
    for i, data in enumerate(images):
        draw(dl, data, 8 + 16 * i)
    backend.render(dl)
    return backend.read_pixels()


def save_png(path: Path, width: int, height: int, rgba: tuple[int, int, int, int]) -> Path:
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    surface.fill(rgba)
    pygame.image.save(surface, str(path))
    return path


# Pixel data ----------------------------------------------------------------------------


@pytest.mark.parametrize(("width", "height"), [(0, 1), (1, 0), (MAX_IMAGE_SIZE + 1, 1)])
def test_image_sizes_outside_1_to_4096_are_refused(width: int, height: int) -> None:
    with pytest.raises(ValueError, match="at most 4096x4096"):
        ImageData(b"", width, height)


def test_a_4096_pixel_wide_image_is_accepted() -> None:
    data = ImageData(bytes(MAX_IMAGE_SIZE * 4), MAX_IMAGE_SIZE, 1)
    assert data.size == (MAX_IMAGE_SIZE, 1)


def test_pixel_buffers_of_the_wrong_length_are_refused() -> None:
    with pytest.raises(ValueError, match="Expected 64 bytes"):
        ImageData(bytes(63), 4, 4)
    with pytest.raises(TypeError, match="whole number"):
        ImageData(bytes(64), 4.0, 4)  # type: ignore[arg-type]


def test_image_data_copies_its_input_and_ids_are_never_reused() -> None:
    buffer = bytearray(64)
    a = ImageData(buffer, 4, 4)
    buffer[0] = 255
    assert a.pixels[0] == 0
    b = ImageData(buffer, 4, 4)
    assert a.id != b.id


def test_decoding_premultiplies(tmp_path: Path) -> None:
    path = save_png(tmp_path / "half.png", 3, 2, (200, 100, 50, 128))
    data = decode_image_file(path)
    assert data.size == (3, 2)
    r, g, b, a = data.pixels[:4]
    assert a == 128
    assert (r, g, b) == pytest.approx((100, 50, 25), abs=1)


def test_decoding_refuses_images_over_the_limit(tmp_path: Path) -> None:
    path = save_png(tmp_path / "wide.png", MAX_IMAGE_SIZE + 1, 1, (0, 0, 0, 255))
    with pytest.raises(ValueError, match="4097x1"):
        decode_image_file(path)


# File identity -------------------------------------------------------------------------


def test_spellings_of_one_file_share_an_identity(tmp_path: Path) -> None:
    path = save_png(tmp_path / "Player.png", 2, 2, (1, 2, 3, 255))
    (tmp_path / "sub").mkdir()
    spellings = [path, tmp_path / "sub" / ".." / "Player.png", str(path)]
    if hasattr(os, "symlink"):
        try:
            os.symlink(path, tmp_path / "link.png")
            spellings.append(tmp_path / "link.png")
        except OSError:  # Windows without symlink rights
            pass
    os.link(path, tmp_path / "hard.png")
    spellings.append(tmp_path / "hard.png")
    if (tmp_path / "player.PNG").exists():  # a case-insensitive file system
        spellings.append(tmp_path / "player.PNG")
    keys = {file_identity(spelling)[1] for spelling in spellings}
    assert len(keys) == 1


def test_a_rewritten_file_gets_a_new_identity(tmp_path: Path) -> None:
    path = save_png(tmp_path / "a.png", 2, 2, (1, 2, 3, 255))
    before = file_identity(path)[1]
    save_png(path, 2, 2, (9, 9, 9, 255))  # same size on disk
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert file_identity(path)[1] != before


def test_a_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        file_identity(tmp_path / "missing.png")


# The load cache ------------------------------------------------------------------------


def test_the_cache_returns_the_same_object_while_it_is_used() -> None:
    cache: WeakCache[ImageData] = WeakCache()
    made: list[ImageData] = []

    def create() -> ImageData:
        made.append(solid(1, 2, 3))
        return made[-1]

    a = cache.get_or_create("key", create)
    b = cache.get_or_create("key", create)
    assert a is b and len(made) == 1
    del a, b, made[:]
    gc.collect()
    assert len(cache) == 0
    cache.get_or_create("key", create)
    assert len(made) == 1  # decoded again after the last user let go


def test_concurrent_loads_of_one_key_agree() -> None:
    cache: WeakCache[ImageData] = WeakCache()
    barrier = threading.Barrier(8)
    results: list[ImageData] = []

    def create() -> ImageData:
        return solid(1, 2, 3)

    def load() -> None:
        barrier.wait()
        results.append(cache.get_or_create("key", create))

    threads = [threading.Thread(target=load) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({id(result) for result in results}) == 1


# Renderer copies (CPU renderer; the GPU equivalents are in test_rendering_runs.py) -------


def test_a_cpu_renderer_keeps_one_surface_per_image_and_releases_it_on_request() -> None:
    backend = SoftwareBackend.offscreen(32, 16)
    red = solid(255, 0, 0)
    first = frame(backend, red, red)
    assert list(backend._images) == [red.id]
    red.release_renderer_copies()
    red.release_renderer_copies()  # twice is harmless
    frame(backend)
    assert backend._images == {} and backend._transformed == {}
    assert frame(backend, red, red) == first  # uploaded again, same picture
    assert list(backend._images) == [red.id]
    backend.close()


def test_the_surface_is_a_copy_of_the_pixels() -> None:
    backend = SoftwareBackend.offscreen(32, 16)
    data = solid(255, 0, 0)
    frame(backend, data)
    surface = backend._images[data.id]
    surface.fill((0, 255, 0, 255))
    assert data.pixels[:4] == bytes([255, 0, 0, 255])
    backend.close()


def test_collecting_image_data_releases_every_renderers_copy() -> None:
    a, b = SoftwareBackend.offscreen(32, 16), SoftwareBackend.offscreen(32, 16)
    data = solid(0, 0, 255)
    data_id = data.id
    frame(a, data)
    frame(b, data)
    del data
    gc.collect()
    frame(a)
    frame(b)
    assert data_id not in a._images and data_id not in b._images
    a.close()
    b.close()


def test_a_frame_in_flight_keeps_its_images_alive() -> None:
    backend = SoftwareBackend.offscreen(32, 16)
    dl = DrawList(viewport=(32, 16))
    data = solid(0, 255, 0)
    ref = weakref.ref(data)
    draw(dl, data)
    del data
    gc.collect()
    assert ref() is not None
    backend.render(dl)
    assert backend.read_pixels()[(8 * 32 + 8) * 4 : (8 * 32 + 8) * 4 + 3] == bytes([0, 255, 0])
    dl.reset(pk.Color(0, 0, 0))
    gc.collect()
    assert ref() is None
    backend.close()


def test_releasing_from_another_thread_waits_for_the_render_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = SoftwareBackend.offscreen(32, 16)
    holder = [solid(9, 9, 9)]
    image_id = holder[0].id
    frame(backend, holder[0])
    renderer_threads: list[str] = []
    original = backend._release_images

    def spy(ids: list[int]) -> None:
        renderer_threads.append(threading.current_thread().name)
        original(ids)

    monkeypatch.setattr(backend, "_release_images", spy)
    worker = threading.Thread(target=lambda: (holder.clear(), gc.collect()), name="worker")
    worker.start()
    worker.join()
    assert image_id in backend._images  # nothing touched the renderer on the worker
    frame(backend)
    assert renderer_threads == [threading.current_thread().name]
    assert image_id not in backend._images
    backend.close()


def test_closed_renderers_stop_receiving_releases() -> None:
    queues_before = len(resources._queues)
    backend = SoftwareBackend.offscreen(8, 8)
    assert len(resources._queues) == queues_before + 1
    backend.close()
    assert len(resources._queues) == queues_before
    solid(1, 1, 1).release_renderer_copies()  # no renderer left to tell: fine


def test_an_unclosed_renderer_unregisters_when_collected() -> None:
    queues_before = len(resources._queues)
    backend = SoftwareBackend.offscreen(8, 8)
    del backend
    gc.collect()
    assert len(resources._queues) == queues_before


def test_a_renderer_opened_after_a_release_uploads_lazily() -> None:
    data = solid(200, 100, 0)
    data.release_renderer_copies()
    backend = SoftwareBackend.offscreen(32, 16)
    assert backend._images == {}
    pixels = frame(backend, data)
    assert pixels[(8 * 32 + 8) * 4 : (8 * 32 + 8) * 4 + 3] == bytes([200, 100, 0])
    backend.close()
