"""Images, the load cache, and sprites.

An `Image` is decoded pixels. Loading the same file again returns the same
object while anyone still holds it. `unload()` only asks renderers to drop
their copies; the pixels stay, and the next draw uploads them again. `update()`
gives an image new pixels. It is refused for images that other code may have got from
the load cache.

A `Sprite` draws an image (or a rectangular region of one). Its size is the
region's size times `scale_x` and `scale_y`.
"""

from __future__ import annotations

import contextlib
import math
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from .color import Color, ColorLike
from .errors import ResourceError, _MissingResourceError, did_you_mean
from .objects import Visual, _flag, _number, _shown, _size
from .rendering.drawlist import DrawList
from .rendering.resources import (
    ImageData,
    WeakCache,
    check_image_size,
    decode_image_file,
    file_identity,
)

if TYPE_CHECKING:
    from .animation import Animation, _Playing
    from .canvas import Canvas
    from .effects import Effect

MAX_BRIGHTNESS = 8.0
_WHITE = Color(255, 255, 255)

_cache: WeakCache[Image] = WeakCache()


def load_image(path: str | os.PathLike[str], *, cache: bool = True) -> Image:
    """Load an image file. The same file returns the same `Image` while it is in use.

    ``cache=False`` always decodes a new image and does not replace a cached one.
    A missing file raises `ResourceError`, which is also a `FileNotFoundError`.
    """
    if not isinstance(cache, bool):
        raise TypeError(f"cache must be True or False, got {cache!r}.")
    try:
        resolved, key = file_identity(path)
    except FileNotFoundError:
        raise _missing("image", path) from None
    except OSError as exc:
        raise ResourceError(f"Could not read image {os.fspath(path)}: {exc}") from exc
    if not cache:
        return Image._from_data(_decode(resolved))
    return _cache.get_or_create(key, lambda: Image._from_data(_decode(resolved), shared=True))


def _decode(path: Path) -> ImageData:
    try:
        return decode_image_file(path)
    except ValueError:
        raise
    except Exception as exc:
        raise ResourceError(f"Could not load image {path}: {exc}") from exc


def _missing(kind: str, path: str | os.PathLike[str]) -> _MissingResourceError:
    requested = Path(path).expanduser()
    try:
        resolved = requested.resolve(strict=False)
    except OSError:
        resolved = requested
    names: list[str] = []
    with contextlib.suppress(OSError):
        names = [entry.name for entry in resolved.parent.iterdir() if entry.is_file()]
    hint = did_you_mean(resolved.name, names)
    return _MissingResourceError(f"Could not find {kind} {resolved}.{hint}")


def _premultiply(pixels: bytes, width: int, height: int) -> bytes:
    from ._pygame import pygame

    straight = pygame.image.frombytes(pixels, (width, height), "RGBA")
    return bytes(pygame.image.tobytes(straight.premul_alpha(), "RGBA"))


class Image:
    """Decoded pixels. Two images are equal only when they are the same object."""

    __slots__ = ("__weakref__", "_data", "_height", "_shared", "_width", "_x", "_y")

    _data: ImageData
    _height: int
    _shared: bool
    _width: int
    _x: int
    _y: int

    def __init__(self) -> None:
        raise TypeError("Make images with pk.load_image(), Image.blank(), or Image.from_bytes().")

    @classmethod
    def _view(
        cls, data: ImageData, x: int, y: int, width: int, height: int, *, shared: bool
    ) -> Image:
        image = object.__new__(cls)
        image._data = data
        image._x = x
        image._y = y
        image._width = width
        image._height = height
        image._shared = shared
        return image

    @classmethod
    def _from_data(cls, data: ImageData, *, shared: bool = False) -> Image:
        return cls._view(data, 0, 0, data.width, data.height, shared=shared)

    @classmethod
    def from_bytes(
        cls,
        pixels: bytes | bytearray | memoryview,
        width: int,
        height: int,
        *,
        premultiplied: bool = False,
    ) -> Image:
        """An image from raw RGBA bytes, top row first. The input is copied and never cached."""
        check_image_size(width, height)
        raw = _pixel_bytes(pixels, width, height, premultiplied)
        return cls._from_data(ImageData(raw, width, height))

    @classmethod
    def blank(cls, width: int, height: int, color: ColorLike | None = None) -> Image:
        """An image of one color, or a transparent one without ``color``, to `draw` on."""
        check_image_size(width, height)
        channels = (0, 0, 0, 0) if color is None else _channels(Color.parse(color))
        return cls.from_bytes(bytes(channels) * (width * height), width, height)

    @contextlib.contextmanager
    def draw(self) -> Iterator[Canvas]:
        """Draw on the image itself, with the same functions as in ``@app.on_draw``::

            card = pk.Image.blank(200, 300, "white")
            with card.draw() as canvas:
                canvas.circle(100, 150, 60, fill="crimson")
                canvas.text("Ace", 20, 20, color="black")

        The pixel ``(0, 0)`` is in the top left corner. What was drawn before stays, and
        everything that shows the image shows the change from the next frame. If the block
        fails, the image stays as it was.

        Images from `load_image` may be shared: load those with ``cache=False``.
        """
        self._check_own()
        from ._pygame import pygame
        from .canvas import Canvas
        from .rendering.cpu import SoftwareBackend
        from .rendering.drawlist import DrawList

        draw_list = DrawList(viewport=self.size)
        nothing = Color(0, 0, 0, 0)
        draw_list.reset(nothing)
        draw_list.set_layer(math.inf)
        canvas = Canvas(draw_list, *self.size)
        canvas._active = True
        try:
            yield canvas
        finally:
            canvas._active = False
        draw_list.arrange()
        surface = pygame.image.frombytes(self._region_pixels(), self.size, "RGBA")
        color = draw_list.clear_color
        if color is not nothing:
            surface.fill(_channels(color))
            surface = surface.premul_alpha()
        renderer = SoftwareBackend(surface)
        try:
            renderer.render_onto(draw_list)
        finally:
            renderer.close()
        pixels = pygame.image.tobytes(surface, "RGBA")
        if draw_list.has_glow():
            pixels = _cover_light(pixels, self.size)
        self._data.replace(pixels, self._x, self._y, self._width, self._height)

    @property
    def width(self) -> int:
        """Width of this image or region, in pixels."""
        return self._width

    @property
    def height(self) -> int:
        """Height of this image or region, in pixels."""
        return self._height

    @property
    def size(self) -> tuple[int, int]:
        return (self._width, self._height)

    def region(self, x: int, y: int, width: int, height: int) -> Image:
        """A view of a rectangle inside this image. Shares pixels; copies nothing."""
        x, y, width, height = (
            _whole(name, value)
            for name, value in (("x", x), ("y", y), ("width", width), ("height", height))
        )
        if width < 1 or height < 1:
            raise ValueError(f"A region needs a positive size, got {width}x{height}.")
        if x < 0 or y < 0 or x + width > self._width or y + height > self._height:
            raise ValueError(
                f"Region ({x}, {y}, {width}, {height}) lies outside this "
                f"{self._width}x{self._height} image."
            )
        return Image._view(self._data, self._x + x, self._y + y, width, height, shared=self._shared)

    def grid(self, columns: int, rows: int = 1) -> list[Image]:
        """Cut a sheet into equal pictures, row by row, for animations and tiles."""
        columns, rows = _whole("columns", columns), _whole("rows", rows)
        if columns < 1 or rows < 1:
            raise ValueError(f"A grid needs at least 1 column and row, got {columns} x {rows}.")
        if self._width % columns or self._height % rows:
            raise ValueError(
                f"This {self._width}x{self._height} image can't be cut into {columns} x {rows} "
                "equal pictures of whole pixels."
            )
        width, height = self._width // columns, self._height // rows
        return [
            self.region(column * width, row * height, width, height)
            for row in range(rows)
            for column in range(columns)
        ]

    def update(
        self, pixels: bytes | bytearray | memoryview, *, premultiplied: bool = False
    ) -> None:
        """Replace the pixels of this image, or of this region of one.

        ``pixels`` are RGBA bytes for exactly this size, and are copied. Everything that
        draws the image shows them from the next drawn frame. This is much cheaper than
        making a new image for every frame.

        Images from `load_image` may be shared, so they can't be changed. Load the file
        with ``cache=False`` to get one that can.
        """
        self._check_own()
        raw = _pixel_bytes(pixels, self._width, self._height, premultiplied)
        self._data.replace(raw, self._x, self._y, self._width, self._height)

    def _check_own(self) -> None:
        if self._shared:
            raise ValueError(
                "This image came from pk.load_image(), so other code may be using it too. "
                "Load it with cache=False to get a copy that can be updated."
            )

    def save(self, path: str | os.PathLike[str]) -> None:
        """Write this image, or this region of one, to a PNG, JPEG, or BMP file.

        The ending of ``path`` chooses the kind. Only PNG keeps transparency. An existing
        file is replaced.
        """
        target = _picture_path(path)
        _save_picture(target, _straight(self._region_pixels()), self._width, self._height)

    def _region_pixels(self) -> bytes:
        """The premultiplied pixels of this region alone."""
        data = self._data
        if (self._width, self._height) == data.size:
            return data.pixels
        row, start = data.width * 4, self._x * 4
        return b"".join(
            data.pixels[y * row + start : y * row + start + self._width * 4]
            for y in range(self._y, self._y + self._height)
        )

    def unload(self) -> None:
        """Drop renderer copies of these pixels. The image and its regions stay valid."""
        self._data.release_renderer_copies()

    def _source(self, flip_x: bool, flip_y: bool) -> tuple[float, float, float, float]:
        left, top = float(self._x), float(self._y)
        right, bottom = left + self._width, top + self._height
        if flip_x:
            left, right = right, left
        if flip_y:
            top, bottom = bottom, top
        return (left, top, right, bottom)

    def __repr__(self) -> str:
        full = (self._x, self._y, self._width, self._height) == (
            0,
            0,
            self._data.width,
            self._data.height,
        )
        if full:
            return f"Image({self._width}x{self._height})"
        return (
            f"Image({self._width}x{self._height} region at ({self._x}, {self._y}) "
            f"of {self._data.width}x{self._data.height})"
        )


def _cover_light(pixels: bytes, size: tuple[int, int]) -> bytes:
    """Give light its own coverage: a premultiplied color can't be more than its alpha.

    Light is added without covering anything, so on a transparent image it would be lost.
    """
    from ._pygame import pygame

    surface = pygame.image.frombytes(pixels, size, "RGBA")
    for shift in range(3):  # reading the bytes from another one on makes a color the alpha
        color = pygame.image.frombytes(pixels[shift:] + pixels[:shift], size, "ARGB")
        color.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MULT)
        surface.blit(color, (0, 0), special_flags=pygame.BLEND_RGBA_MAX)
    return bytes(pygame.image.tobytes(surface, "RGBA"))


def _channels(color: Color) -> tuple[int, int, int, int]:
    return color.r, color.g, color.b, color.a


def _pixel_bytes(pixels: object, width: int, height: int, premultiplied: object) -> bytes:
    """Checked, copied and premultiplied RGBA bytes for a ``width`` x ``height`` image."""
    if not isinstance(pixels, (bytes, bytearray, memoryview)):
        raise TypeError(f"pixels must be bytes, bytearray or memoryview, got {_shown(pixels)}.")
    raw = bytes(pixels)
    expected = width * height * 4
    if len(raw) != expected:
        raise ValueError(
            f"Expected {expected} bytes of RGBA pixels for a {width}x{height} image, "
            f"got {len(raw)}."
        )
    if premultiplied is not True and premultiplied is not False:
        raise TypeError(f"premultiplied must be True or False, got {premultiplied!r}.")
    return raw if premultiplied else _premultiply(raw, width, height)


_PICTURE_KINDS = (".png", ".jpg", ".jpeg", ".bmp")


def _picture_path(path: str | os.PathLike[str]) -> Path:
    """A path that a picture can be written to, checked before there is a picture."""
    if not isinstance(path, (str, os.PathLike)):
        raise TypeError(f"path must be a file name, got {_shown(path)}.")
    target = Path(path).expanduser()
    if target.suffix.lower() not in _PICTURE_KINDS:
        raise ValueError(f"Pictures can be saved as .png, .jpg or .bmp files, got {target.name!r}.")
    if not target.parent.is_dir():
        raise ResourceError(f"Can't save {target.name}: there is no folder {target.parent}.")
    return target


def _save_picture(path: Path, pixels: bytes, width: int, height: int) -> None:
    from ._pygame import pygame

    surface = pygame.image.frombytes(pixels, (width, height), "RGBA")
    if path.suffix.lower() != ".png":  # those kinds have no transparency: put it on black
        opaque = pygame.Surface((width, height))
        opaque.blit(surface, (0, 0))
        surface = opaque
    try:
        pygame.image.save(surface, os.fspath(path))
    except (OSError, pygame.error) as exc:
        raise ResourceError(f"Could not save {path}: {exc}") from exc


def _straight(pixels: bytes) -> bytes:
    """Undo premultiplication. Only pixels that are partly transparent need work."""
    alphas = pixels[3::4]
    if alphas.count(255) + alphas.count(0) == len(alphas):
        return pixels
    straight = bytearray(pixels)
    for i, alpha in enumerate(alphas):
        if 0 < alpha < 255:
            at = i * 4
            for channel in range(at, at + 3):
                straight[channel] = min((pixels[channel] * 255 + alpha // 2) // alpha, 255)
    return bytes(straight)


def _whole(name: str, value: object) -> int:
    if type(value) is not int:
        raise TypeError(f"{name} must be a whole number, got {value!r}.")
    return value


def _as_image(value: Image | str | os.PathLike[str]) -> Image:
    if isinstance(value, Image):
        return value
    if isinstance(value, (str, os.PathLike)):
        return load_image(value)
    raise TypeError(f"image must be an Image or a path, got {_shown(value)}.")


class Sprite(Visual):
    """An image, or a region of one, drawn centered on ``(x, y)``."""

    __slots__ = (
        "_brightness",
        "_effect",
        "_flash",
        "_flash_color",
        "_flip_x",
        "_flip_y",
        "_image",
        "_playing",
        "_scale_x",
        "_scale_y",
        "_smooth",
        "_tint",
    )

    def __init__(
        self,
        image: Image | str | os.PathLike[str],
        x: float = 0.0,
        y: float = 0.0,
        *,
        width: float | None = None,
        height: float | None = None,
        scale: float | None = None,
        tint: ColorLike = "white",
        brightness: float = 1.0,
        flash: float = 0.0,
        flash_color: ColorLike = "white",
        flip_x: bool = False,
        flip_y: bool = False,
        smooth: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
        effect: Effect | None = None,
    ) -> None:
        super().__init__(
            x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow
        )
        self._effect: Effect | None = None
        if effect is not None:
            self.effect = effect
        self._playing: _Playing | None = None
        self._image = _as_image(image)
        self._scale_x = 1.0
        self._scale_y = 1.0
        if scale is not None and (width is not None or height is not None):
            raise ValueError("Pass scale, or width and height, but not both.")
        if scale is not None:
            self.scale = scale
        if width is not None:
            self.width = width
        if height is not None:
            self.height = height
        self.tint = tint
        self._brightness = 1.0
        self._flash = 0.0
        self._flash_color = _WHITE
        # Most sprites use none of these, and games may create hundreds each frame.
        if brightness != 1.0:
            self.brightness = brightness
        if flash != 0.0:
            self.flash = flash
        if flash_color != "white":
            self.flash_color = flash_color
        self.flip_x = flip_x
        self.flip_y = flip_y
        self.smooth = smooth

    @property
    def image(self) -> Image:
        return self._image

    @image.setter
    def image(self, value: Image | str | os.PathLike[str]) -> None:
        self._image = _as_image(value)
        self._playing = None

    def play(
        self, animation: Animation, *, then: Animation | None = None, restart: bool = False
    ) -> None:
        """Show the pictures of an `Animation`, one after another.

        Playing what is playing already changes nothing, so you can call this in every
        update. ``restart=True`` begins again. ``then`` follows when one that does not repeat
        is over. Setting ``image`` ends it.
        """
        from .animation import Animation, _Playing

        for value in (animation, then):
            if not isinstance(value, Animation) and (value is not None or value is animation):
                raise TypeError(f"play() needs a pk.Animation, got {_shown(value)}.")
        playing = self._playing
        if playing is not None and playing.animation is animation and not restart:
            playing.then = then
            return
        self._playing = _Playing(animation, then)
        self._image = animation.images[0]

    @property
    def animation(self) -> Animation | None:
        """The animation that is playing, or None."""
        return None if self._playing is None else self._playing.animation

    @property
    def finished(self) -> bool:
        """Whether an animation that does not repeat has reached its end."""
        return self._playing is not None and self._playing.finished

    @property
    def scale_x(self) -> float:
        return self._scale_x

    @scale_x.setter
    def scale_x(self, value: float) -> None:
        self._scale_x = _size("scale_x", value)

    @property
    def scale_y(self) -> float:
        return self._scale_y

    @scale_y.setter
    def scale_y(self, value: float) -> None:
        self._scale_y = _size("scale_y", value)

    @property
    def scale(self) -> float:
        """The shared scale. Raises if `scale_x` and `scale_y` differ."""
        if self._scale_x != self._scale_y:
            raise ValueError(
                f"scale is only defined when scale_x equals scale_y "
                f"(now {self._scale_x:g} and {self._scale_y:g})."
            )
        return self._scale_x

    @scale.setter
    def scale(self, value: float) -> None:
        number = _size("scale", value)
        self._scale_x = number
        self._scale_y = number

    @property
    def width(self) -> float:
        return self._image.width * self._scale_x

    @width.setter
    def width(self, value: float) -> None:
        self._scale_x = _size("width", value) / self._image.width

    @property
    def height(self) -> float:
        return self._image.height * self._scale_y

    @height.setter
    def height(self, value: float) -> None:
        self._scale_y = _size("height", value) / self._image.height

    @property
    def tint(self) -> Color:
        return self._tint

    @tint.setter
    def tint(self, value: ColorLike) -> None:
        self._tint = Color.parse(value)

    @property
    def brightness(self) -> float:
        """Multiplies the colors, from 0 (black) to 8. Above 1 the image gets brighter."""
        return self._brightness

    @brightness.setter
    def brightness(self, value: float) -> None:
        number = _number("brightness", value)
        if not 0.0 <= number <= MAX_BRIGHTNESS:
            raise ValueError(f"brightness must be from 0 to {MAX_BRIGHTNESS:g}, got {value!r}.")
        self._brightness = number

    @property
    def flash(self) -> float:
        """How far the image is blended toward ``flash_color``: 0.0 not at all, 1.0 fully.

        Set it to 1 when something is hit, and let it fall back to 0.
        """
        return self._flash

    @flash.setter
    def flash(self, value: float) -> None:
        number = _number("flash", value)
        if not 0.0 <= number <= 1.0:
            raise ValueError(f"flash must be between 0.0 and 1.0, got {value!r}.")
        self._flash = number

    @property
    def flash_color(self) -> Color:
        return self._flash_color

    @flash_color.setter
    def flash_color(self, value: ColorLike) -> None:
        self._flash_color = Color.parse(value)

    @property
    def effect(self) -> Effect | None:
        """An `Effect` that changes how the image looks, or None. Tint, brightness, flash, and
        opacity come after it."""
        return self._effect

    @effect.setter
    def effect(self, value: Effect | None) -> None:
        from .effects import as_effect

        self._effect = as_effect(value)

    @property
    def flip_x(self) -> bool:
        return self._flip_x

    @flip_x.setter
    def flip_x(self, value: bool) -> None:
        self._flip_x = _flag("flip_x", value)

    @property
    def flip_y(self) -> bool:
        return self._flip_y

    @flip_y.setter
    def flip_y(self, value: bool) -> None:
        self._flip_y = _flag("flip_y", value)

    @property
    def smooth(self) -> bool:
        return self._smooth

    @smooth.setter
    def smooth(self, value: bool) -> None:
        self._smooth = _flag("smooth", value)

    def contains(self, x: float, y: float) -> bool:
        lx, ly = self._local_point(x, y)
        return abs(lx) <= self.width / 2 and abs(ly) <= self.height / 2

    def _emit(self, draw_list: DrawList) -> None:
        if self._playing is not None:
            self._image = self._playing.advance(draw_list.timeline)
        image = self._image
        if self._effect is not None:
            draw_list.set_effect(self._effect)
        draw_list.add_image(
            image._data,
            self._x,
            self._y,
            self.width / 2,
            self.height / 2,
            self._rotation,
            image._source(self._flip_x, self._flip_y),
            self._tint,
            self._opacity,
            self._smooth,
            self._brightness,
            self._flash,
            self._flash_color,
        )
        if self._effect is not None:
            draw_list.set_effect(None)

    def __repr__(self) -> str:
        return f"Sprite(x={self.x:g}, y={self.y:g}, width={self.width:g}, height={self.height:g})"
