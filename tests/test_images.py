"""Public images: loading, the cache, regions, unload, and the section 3.3 lifetime tests."""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import threading
import weakref
from pathlib import Path

import pytest

import play_kit as pk
from play_kit._pygame import pygame
from play_kit.images import _cache
from play_kit.rendering import resources
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import DrawList


def save_png(
    path: Path,
    width: int = 4,
    height: int = 4,
    rgba: tuple[int, int, int, int] = (255, 0, 0, 255),
) -> Path:
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    surface.fill(rgba)
    pygame.image.save(surface, str(path))
    return path


def draw(backend: object, image: pk.Image | None) -> None:
    draw_list = DrawList(viewport=(32, 32))
    draw_list.reset(pk.Color(0, 0, 0))
    if image is not None:
        pk.Sprite(image, 16, 16)._emit(draw_list)
    backend.render(draw_list)  # type: ignore[attr-defined]


def copies(backend: object) -> dict[int, object]:
    """Renderer-owned copies: GPU textures or CPU surfaces, keyed by image id."""
    textures = getattr(backend, "_textures", None)
    if textures is not None:
        return textures  # type: ignore[no-any-return]
    return backend._images  # type: ignore[attr-defined]


def pixel(backend: object) -> bytes:
    raw = backend.read_pixels()  # type: ignore[attr-defined]
    return bytes(raw[(16 * 32 + 16) * 4 :][:3])


def watch_image_textures(backend: object) -> tuple[list[object], list[object]]:
    """Count GPU textures created and released after the renderer is already open."""
    allocated: list[object] = []
    released: list[object] = []
    context = backend._ctx  # type: ignore[attr-defined]
    original_texture = context.texture

    def texture(*args: object, **kwargs: object) -> object:
        created = original_texture(*args, **kwargs)
        allocated.append(created)
        original_release = created.release

        def release() -> None:
            released.append(created)
            original_release()

        created.release = release
        return created

    context.texture = texture
    return allocated, released


def count_decodes(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    calls = {"n": 0}
    original = resources.decode_image_file

    def counting(target: object) -> object:
        calls["n"] += 1
        return original(target)  # type: ignore[arg-type]

    monkeypatch.setattr(resources, "decode_image_file", counting)
    monkeypatch.setattr("play_kit.images.decode_image_file", counting)
    return calls


def test_load_image_is_exported() -> None:
    assert pk.load_image is not None
    assert issubclass(pk.ResourceError, pk.PlayKitError)
    assert issubclass(pk.ResourceError, OSError)


def test_same_path_twice_is_the_same_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = save_png(tmp_path / "player.png")
    calls = {"n": 0}
    original = resources.decode_image_file

    def counting(target: object) -> object:
        calls["n"] += 1
        return original(target)  # type: ignore[arg-type]

    monkeypatch.setattr(resources, "decode_image_file", counting)
    monkeypatch.setattr("play_kit.images.decode_image_file", counting)
    a = pk.load_image(path)
    b = pk.load_image(str(path))
    assert a is b
    assert calls["n"] == 1
    backend = SoftwareBackend.offscreen(32, 32)
    try:
        draw(backend, a)
        draw(backend, b)
        assert len(backend._images) == 1
    finally:
        backend.close()


@pytest.mark.gpu
def test_same_path_twice_uploads_one_gpu_texture(tmp_path: Path) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    path = save_png(tmp_path / "player.png")
    a = pk.load_image(path)
    b = pk.load_image(path)
    assert a is b
    backend = OpenGLBackend.offscreen(32, 32)
    allocated, released = watch_image_textures(backend)
    try:
        draw(backend, a)
        draw(backend, b)
        assert len(allocated) == 1
        assert released == []
        assert len(backend._textures) == 1
        assert list(backend._textures) == [a._data.id]
        backend.close()
        assert len(released) == 1
        assert backend._textures == {}
    finally:
        backend.close()


def test_spellings_of_one_file_share_an_image(tmp_path: Path) -> None:
    path = save_png(tmp_path / "Player.png")
    (tmp_path / "sub").mkdir()
    spellings: list[Path] = [path, tmp_path / "sub" / ".." / "Player.png"]
    try:
        os.symlink(path, tmp_path / "link.png")
        spellings.append(tmp_path / "link.png")
    except OSError:
        pass
    os.link(path, tmp_path / "hard.png")
    spellings.append(tmp_path / "hard.png")
    if (tmp_path / "player.PNG").exists():
        spellings.append(tmp_path / "player.PNG")
    images = [pk.load_image(spelling) for spelling in spellings]
    assert all(image is images[0] for image in images)


def test_cache_false_is_independent(tmp_path: Path) -> None:
    path = save_png(tmp_path / "a.png")
    cached = pk.load_image(path)
    other = pk.load_image(path, cache=False)
    again = pk.load_image(path)
    assert other is not cached and again is cached
    assert other._data.id != cached._data.id
    backend = SoftwareBackend.offscreen(32, 32)
    try:
        draw(backend, cached)
        draw(backend, other)
        assert len(backend._images) == 2
    finally:
        backend.close()


@pytest.mark.gpu
def test_cache_false_uploads_a_second_gpu_texture(tmp_path: Path) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    path = save_png(tmp_path / "a.png")
    cached = pk.load_image(path)
    other = pk.load_image(path, cache=False)
    assert pk.load_image(path) is cached
    backend = OpenGLBackend.offscreen(32, 32)
    allocated, released = watch_image_textures(backend)
    try:
        draw(backend, cached)
        draw(backend, other)
        assert len(allocated) == 2
        assert released == []
        assert len(backend._textures) == 2
        assert set(backend._textures) == {cached._data.id, other._data.id}
        backend.close()
        assert len(released) == 2
        assert backend._textures == {}
    finally:
        backend.close()


def test_unload_keeps_the_image_and_its_region_drawable(tmp_path: Path) -> None:
    image = pk.load_image(save_png(tmp_path / "a.png", 8, 8))
    same = image
    region = image.region(2, 2, 4, 4)
    backend = SoftwareBackend.offscreen(32, 32)
    try:
        draw(backend, image)
        assert len(backend._images) == 1
        image.unload()
        image.unload()
        draw(backend, None)
        assert len(backend._images) == 0
        draw(backend, same)
        assert len(backend._images) == 1
        assert pixel(backend) == bytes([255, 0, 0])
        draw(backend, None)
        assert len(backend._images) == 1
        draw(backend, region)
        assert len(backend._images) == 1
        assert pixel(backend) == bytes([255, 0, 0])
    finally:
        backend.close()


@pytest.mark.gpu
def test_unload_releases_and_reuploads_one_gpu_texture(tmp_path: Path) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    image = pk.load_image(save_png(tmp_path / "a.png", 8, 8))
    same = image
    region = image.region(2, 2, 4, 4)
    backend = OpenGLBackend.offscreen(32, 32)
    try:
        draw(backend, image)
        assert len(backend._textures) == 1
        image.unload()
        draw(backend, None)
        assert len(backend._textures) == 0
        draw(backend, same)
        assert len(backend._textures) == 1
        assert pixel(backend) == bytes([255, 0, 0])
        draw(backend, region)
        assert len(backend._textures) == 1
        assert pixel(backend) == bytes([255, 0, 0])
    finally:
        backend.close()


@pytest.mark.gpu
def test_unload_clears_cpu_and_gpu_then_a_later_renderer_uploads(tmp_path: Path) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    image = pk.load_image(save_png(tmp_path / "a.png"))
    cpu, gpu = SoftwareBackend.offscreen(32, 32), OpenGLBackend.offscreen(32, 32)
    try:
        draw(cpu, image)
        draw(gpu, image)
        assert copies(cpu) and copies(gpu)
        image.unload()
        draw(cpu, None)
        draw(gpu, None)
        assert copies(cpu) == {} and copies(gpu) == {}
    finally:
        cpu.close()
        gpu.close()
    later_cpu = SoftwareBackend.offscreen(32, 32)
    later_gpu = OpenGLBackend.offscreen(32, 32)
    allocated, released = watch_image_textures(later_gpu)
    try:
        assert later_cpu._images == {} and later_gpu._textures == {}
        draw(later_cpu, image)
        draw(later_gpu, image)
        assert len(later_cpu._images) == 1
        assert len(allocated) == 1 and released == []
        assert list(later_gpu._textures) == [image._data.id]
        assert pixel(later_cpu) == bytes([255, 0, 0])
        assert pixel(later_gpu) == bytes([255, 0, 0])
    finally:
        later_cpu.close()
        later_gpu.close()


@pytest.mark.gpu
def test_collecting_the_last_view_empties_cpu_and_gpu_caches(tmp_path: Path) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    image = pk.load_image(save_png(tmp_path / "a.png"))
    image_id = image._data.id
    cpu, gpu = SoftwareBackend.offscreen(32, 32), OpenGLBackend.offscreen(32, 32)
    try:
        draw(cpu, image)
        draw(gpu, image)
        assert list(cpu._images) == [image_id]
        assert list(gpu._textures) == [image_id]
        del image
        gc.collect()
        draw(cpu, None)
        draw(gpu, None)
        assert cpu._images == {}
        assert gpu._textures == {}
    finally:
        cpu.close()
        gpu.close()
    # The collected image cannot be drawn; a renderer opened afterwards starts empty.
    cpu_later = SoftwareBackend.offscreen(32, 32)
    gpu_later = OpenGLBackend.offscreen(32, 32)
    try:
        assert cpu_later._images == {} and gpu_later._textures == {}
    finally:
        cpu_later.close()
        gpu_later.close()


def test_collecting_the_root_keeps_a_live_region(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = save_png(tmp_path / "a.png", 8, 8)
    decodes = count_decodes(monkeypatch)
    image = pk.load_image(path)
    region = image.region(0, 0, 4, 4)
    data_id = image._data.id
    backend = SoftwareBackend.offscreen(32, 32)
    released: list[int] = []
    original = backend._release_images

    def spy(ids: list[int]) -> None:
        released.extend(ids)
        original(ids)

    backend._release_images = spy  # type: ignore[method-assign]
    try:
        draw(backend, image)
        del image
        gc.collect()
        draw(backend, region)
        assert released == []
        assert data_id in backend._images
        assert pixel(backend) == bytes([255, 0, 0])
        del region
        gc.collect()
        draw(backend, None)
        assert released == [data_id]
        assert data_id not in backend._images
        assert len(_cache) == 0
        again = pk.load_image(path)
        assert decodes["n"] == 2
        assert again._data.id != data_id
    finally:
        backend.close()


@pytest.mark.gpu
def test_collecting_the_last_view_evicts_once_per_renderer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    path = save_png(tmp_path / "a.png", 8, 8)
    decodes = count_decodes(monkeypatch)
    image = pk.load_image(path)
    region = image.region(0, 0, 4, 4)
    data_id = image._data.id
    cpu, gpu = SoftwareBackend.offscreen(32, 32), OpenGLBackend.offscreen(32, 32)
    cpu_released: list[int] = []
    gpu_released: list[int] = []
    cpu_release, gpu_release = cpu._release_images, gpu._release_textures

    def cpu_spy(ids: list[int]) -> None:
        cpu_released.extend(ids)
        cpu_release(ids)

    def gpu_spy(ids: list[int]) -> None:
        gpu_released.extend(ids)
        gpu_release(ids)

    cpu._release_images = cpu_spy  # type: ignore[method-assign]
    gpu._release_textures = gpu_spy  # type: ignore[method-assign]
    try:
        draw(cpu, image)
        draw(gpu, image)
        del image
        gc.collect()
        draw(cpu, region)
        draw(gpu, region)
        assert cpu_released == [] and gpu_released == []
        del region
        gc.collect()
        draw(cpu, None)
        draw(gpu, None)
        assert cpu_released == [data_id]
        assert gpu_released == [data_id]
        assert data_id not in cpu._images and data_id not in gpu._textures
        assert len(_cache) == 0
        again = pk.load_image(path)
        assert decodes["n"] == 2
        assert again._data.id != data_id
    finally:
        cpu.close()
        gpu.close()


def test_rewriting_a_file_loads_new_pixels(tmp_path: Path) -> None:
    path = save_png(tmp_path / "a.png", rgba=(255, 0, 0, 255))
    old = pk.load_image(path)
    save_png(path, rgba=(0, 0, 255, 255))
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    new = pk.load_image(path)
    assert new is not old
    backend = SoftwareBackend.offscreen(32, 32)
    try:
        draw(backend, old)
        pixel = backend.read_pixels()[(16 * 32 + 16) * 4 :][:3]
        assert pixel == bytes([255, 0, 0])
        draw(backend, new)
        pixel = backend.read_pixels()[(16 * 32 + 16) * 4 :][:3]
        assert pixel == bytes([0, 0, 255])
    finally:
        backend.close()


def test_missing_file_is_resource_error_and_file_not_found(tmp_path: Path) -> None:
    save_png(tmp_path / "player.png")
    missing = tmp_path / "playre.png"
    with pytest.raises(pk.ResourceError) as caught:
        pk.load_image(missing)
    assert isinstance(caught.value, FileNotFoundError)
    message = str(caught.value)
    resolved = str(missing.resolve())
    assert resolved in message
    # repr() doubles Windows backslashes; the message must keep the path unescaped.
    escaped = resolved.replace("\\", "\\\\")
    if escaped != resolved:
        assert escaped not in message
    assert "player.png" in message


def run_finalizer_without_gl(directory: str) -> None:
    """Child process: no GL context exists, and opening one fails the check."""
    import moderngl

    gl_calls: list[str] = []

    def refuse(name: str) -> object:
        def blocked(*_args: object, **_kwargs: object) -> object:
            gl_calls.append(name)
            raise AssertionError(f"GL call during image finalization: {name}")

        return blocked

    moderngl.create_context = refuse("create_context")  # type: ignore[method-assign, assignment]
    moderngl.create_standalone_context = refuse(  # type: ignore[method-assign, assignment]
        "create_standalone_context"
    )
    moderngl.init_context = refuse("init_context")  # type: ignore[method-assign, assignment]
    assert moderngl._store.default_context is None

    image = pk.load_image(save_png(Path(directory) / "a.png"), cache=False)
    image_id = image._data.id
    backend = SoftwareBackend.offscreen(32, 32)
    threads: list[str] = []
    original = backend._release_images

    def spy(ids: list[int]) -> None:
        threads.append(threading.current_thread().name)
        original(ids)

    backend._release_images = spy  # type: ignore[method-assign]
    try:
        draw(backend, image)
        holder = [image]
        del image

        def drop() -> None:
            holder.clear()
            gc.collect()

        worker = threading.Thread(target=drop, name="worker")
        worker.start()
        worker.join()
        if image_id not in backend._images:
            raise AssertionError("image copy was released before the render thread ran")
        if gl_calls or moderngl._store.default_context is not None:
            raise AssertionError(f"GL activity on the worker thread: {gl_calls}")
        draw(backend, None)
        if threads != [threading.current_thread().name]:
            raise AssertionError(f"eviction ran on {threads}")
        if image_id in backend._images:
            raise AssertionError("image copy was still cached after the next render")
        if gl_calls or moderngl._store.default_context is not None:
            raise AssertionError(f"GL activity during eviction: {gl_calls}")
    finally:
        backend.close()
    print("gl_calls=0")


def test_finalizer_from_another_thread_waits_for_render(tmp_path: Path) -> None:
    """Runs in a fresh process so a leftover context from another test cannot hide a GL call."""
    env = os.environ.copy()
    source = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = source + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "gl_calls=0" in completed.stdout


def test_from_bytes_copies_and_premultiplies() -> None:
    straight = bytes([200, 100, 50, 128]) * 4
    image = pk.Image.from_bytes(straight, 2, 2)
    assert image.size == (2, 2)
    assert image._data.pixels[3] == 128
    assert image._data.pixels[0] == pytest.approx(100, abs=1)
    twin = pk.Image.from_bytes(straight, 2, 2)
    assert twin is not image
    raw = bytearray(straight)
    kept = pk.Image.from_bytes(raw, 2, 2, premultiplied=True)
    raw[0] = 0
    assert kept._data.pixels[0] == 200


def test_region_shares_pixels_and_rejects_bad_rectangles() -> None:
    image = pk.Image.from_bytes(bytes([9, 8, 7, 255]) * 16, 4, 4, premultiplied=True)
    region = image.region(1, 1, 2, 2)
    assert region.size == (2, 2)
    assert region._data is image._data
    with pytest.raises(ValueError, match="outside"):
        image.region(3, 0, 2, 1)
    with pytest.raises(TypeError, match="whole number"):
        image.region(0.5, 0, 1, 1)  # type: ignore[arg-type]


def test_images_over_4096_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="4096"):
        pk.Image.from_bytes(b"", 4097, 1)
    path = save_png(tmp_path / "wide.png", 4097, 1)
    with pytest.raises(ValueError, match="4097"):
        pk.load_image(path)


def test_image_constructor_is_closed() -> None:
    with pytest.raises(TypeError, match="load_image"):
        pk.Image()


def test_root_weakref_does_not_keep_the_cache(tmp_path: Path) -> None:
    image = pk.load_image(save_png(tmp_path / "a.png"))
    ref = weakref.ref(image)
    del image
    gc.collect()
    assert ref() is None
    assert len(_cache) == 0


if __name__ == "__main__":
    run_finalizer_without_gl(sys.argv[1])
