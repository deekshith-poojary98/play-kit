"""Text objects, fonts, and their glyph atlases.

Glyphs are rasterized once per font and pixel size and packed into a shared atlas.
Drawing a string then emits one image quad per character. Changing the text
does not rebuild the application or the atlas.

A `Font` is the default font, a font file, or a picture of letters. Each of them
hands out a `_Face` for a text size: something with glyphs, measured in the pixels of
its picture, and the size of such a pixel on the canvas.
"""

from __future__ import annotations

import io
import math
import os
import re
from collections.abc import Hashable
from dataclasses import dataclass
from typing import Any, Protocol

from .color import Color, ColorLike
from .errors import ResourceError
from .images import Image, _missing, _whole
from .objects import Visual, _flag, _number, _shown, _size
from .rendering.drawlist import DrawList
from .rendering.resources import MAX_IMAGE_SIZE, ImageData, file_identity

DEFAULT_SIZE = 24.0
_ATLAS_START = 256
_ATLASES = 64
"""Pixel sizes that one font keeps ready. Texts on screen keep theirs in any case."""
_PADDING = 1
_PRINTABLE = frozenset(chr(code) for code in range(32, 127))
_ALIGNMENTS = frozenset({"left", "center", "right"})

# Strong cache: canvas.text(font="...") objects last one frame, and a font must survive that.
_files: dict[Hashable, Font] = {}


@dataclass(frozen=True, slots=True)
class _Glyph:
    """One letter of an atlas, measured in the pixels of its picture.

    Sizes on the canvas depend on the display too, so they are worked out by each text:
    size 30 at two pixels per unit and size 60 at one share this glyph.
    """

    advance: float
    width: int
    height: int
    source: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class _Placement:
    source: tuple[float, float, float, float]
    x: float
    y: float
    width: float
    height: float


class _Glyphs(Protocol):
    @property
    def data(self) -> ImageData: ...

    def glyph(self, character: str) -> _Glyph: ...


@dataclass(frozen=True, slots=True)
class _Face:
    """A font at one text size."""

    glyphs: _Glyphs
    line_height: float
    """In pixels of the glyphs, like everything about them."""
    unit: float
    """Size of one such pixel on the canvas."""


class GlyphAtlas:
    """Packed glyphs of one font at one physical pixel size. Shared by every such text."""

    __slots__ = (
        "_antialias",
        "_cursor_x",
        "_cursor_y",
        "_font",
        "_glyphs",
        "_row_height",
        "_surface",
        "data",
        "pixel_size",
        "size",
    )

    def __init__(self, pixel_size: int, font: Any, *, antialias: bool = True) -> None:
        from ._pygame import pygame

        self.pixel_size = pixel_size
        self._font = font
        self._antialias = antialias
        self.size = _ATLAS_START
        self._surface = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
        self._glyphs: dict[str, _Glyph] = {}
        self._cursor_x = _PADDING
        self._cursor_y = _PADDING
        self._row_height = 0
        self.data = _surface_data(self._surface)

    @property
    def line_height(self) -> int:
        return int(self._font.get_linesize())

    def glyph(self, character: str) -> _Glyph:
        cached = self._glyphs.get(character)
        if cached is not None:
            return cached
        font = self._font
        surface = font.render(character, self._antialias, (255, 255, 255, 255))
        width, height = surface.get_size()
        if width < 1:
            width = 1
            surface = _blank(width, max(height, 1))
            height = surface.get_height()
        self._ensure_fit(width, height)
        x, y = self._cursor_x, self._cursor_y
        self._surface.blit(surface, (x, y))
        metrics = font.metrics(character)[0]
        advance = float(metrics[4] if metrics is not None else width)
        glyph = _Glyph(
            advance=advance,
            width=width,
            height=height,
            source=(float(x), float(y), float(x + width), float(y + height)),
        )
        self._glyphs[character] = glyph
        self._cursor_x += width + _PADDING
        self._row_height = max(self._row_height, height)
        self.data = _surface_data(self._surface)
        return glyph

    def _ensure_fit(self, width: int, height: int) -> None:
        fits_row = self._cursor_x + width + _PADDING <= self.size
        fits_page = self._cursor_y + height + _PADDING <= self.size
        if fits_row and fits_page:
            return
        if self._cursor_x > _PADDING:
            self._cursor_x = _PADDING
            self._cursor_y += self._row_height + _PADDING
            self._row_height = 0
        if self._cursor_y + height + _PADDING <= self.size:
            return
        self._grow(width, height)

    def _grow(self, width: int, height: int) -> None:
        from ._pygame import pygame

        new_size = self.size
        while new_size < MAX_IMAGE_SIZE and (
            self._cursor_y + height + _PADDING > new_size or width + 2 * _PADDING > new_size
        ):
            new_size *= 2
        if new_size > MAX_IMAGE_SIZE or self._cursor_y + height + _PADDING > new_size:
            raise ValueError(
                f"The text atlas cannot grow past {MAX_IMAGE_SIZE}x{MAX_IMAGE_SIZE} pixels."
            )
        grown = pygame.Surface((new_size, new_size), pygame.SRCALPHA)
        grown.blit(self._surface, (0, 0))
        self._surface = grown
        self.size = new_size
        self.data = _surface_data(self._surface)


class _ImageGlyphs:
    """Letters cut from a picture, in cells of one size."""

    __slots__ = ("_advance", "_cells", "_image")

    def __init__(self, image: Image, cells: dict[str, Image], advance: float) -> None:
        self._image = image
        self._cells = cells
        self._advance = advance

    @property
    def data(self) -> ImageData:
        return self._image._data

    def glyph(self, character: str) -> _Glyph:
        cell = self._cells.get(character)
        if cell is None:  # a space without a picture
            return _Glyph(self._advance, 0, 0, (0.0, 0.0, 0.0, 0.0))
        return _Glyph(self._advance, cell.width, cell.height, cell._source(False, False))


class Font:
    """Letters for `Text`. Create one with ``pk.load_font`` or ``pk.Font.from_image``."""

    __slots__ = ("_atlases", "_cells", "_file", "_known", "_name", "_smooth", "_spacing")

    _atlases: dict[int, GlyphAtlas]  # strong: glyphs must survive texts that last one frame
    _cells: _ImageGlyphs | None
    _file: bytes | None
    _known: dict[str, bool]
    _name: str
    _smooth: bool
    _spacing: tuple[int, float]

    def __init__(self) -> None:
        raise TypeError("Fonts are created with pk.load_font() or pk.Font.from_image().")

    @classmethod
    def _create(cls, name: str, file: bytes | None, *, smooth: bool) -> Font:
        font = object.__new__(cls)
        font._name = name
        font._file = file
        font._smooth = smooth
        font._atlases = {}
        font._cells = None
        font._known = {}
        font._spacing = (0, 0.0)
        return font

    @classmethod
    def from_image(
        cls,
        image: Image,
        characters: str,
        width: int,
        height: int,
        *,
        spacing: float = 1.0,
        smooth: bool = False,
    ) -> Font:
        """A font from a picture of letters, for pixel art lettering.

        The picture is a grid of cells of ``width`` x ``height`` pixels. ``characters``
        names them from left to right, then row by row. White letters can take any color.
        ``spacing`` is the gap after each letter, in pixels of the picture; it may be
        negative. A space needs no cell. The text size is the height of a cell on the
        canvas, so whole multiples of ``height`` look sharpest.
        """
        if not isinstance(image, Image):
            raise TypeError(f"image must be a pk.Image, got {_shown(image)}.")
        if not isinstance(characters, str):
            raise TypeError(f"characters must be a string, got {_shown(characters)}.")
        width, height = _whole("width", width), _whole("height", height)
        if width < 1 or height < 1:
            raise ValueError(f"Letters need a positive size, got {width}x{height}.")
        if not characters or len(set(characters)) != len(characters) or "\n" in characters:
            raise ValueError("characters must name every letter once, without line breaks.")
        columns, rows = image.width // width, image.height // height
        if len(characters) > columns * rows:
            raise ValueError(
                f"A {image.width}x{image.height} image has room for {columns * rows} letters "
                f"of {width}x{height}, but characters names {len(characters)}."
            )
        cells = {
            character: image.region(i % columns * width, i // columns * height, width, height)
            for i, character in enumerate(characters)
        }
        font = cls._create(f"{len(characters)} letters", None, smooth=_flag("smooth", smooth))
        gap = _number("spacing", spacing)
        font._cells = _ImageGlyphs(image, cells, width + gap)
        font._spacing = (height, gap)
        font._known = {**dict.fromkeys(characters, True), " ": True}
        return font

    def _face(self, size: float, pixel_scale: float) -> _Face:
        if self._cells is not None:
            height, gap = self._spacing
            return _Face(self._cells, height + gap, size / height)
        pixel_size = _pixel_size(size, pixel_scale)
        atlas = self._atlas(pixel_size)
        return _Face(atlas, atlas.line_height, 1.0 / pixel_scale)

    def _atlas(self, pixel_size: int) -> GlyphAtlas:
        atlas = self._atlases.get(pixel_size)
        if atlas is None:
            atlas = GlyphAtlas(pixel_size, self._open(pixel_size), antialias=self._smooth)
            self._atlases[pixel_size] = atlas
            if len(self._atlases) > _ATLASES:  # resizing a window asks for many sizes
                del self._atlases[next(iter(self._atlases))]
        else:
            self._atlases[pixel_size] = self._atlases.pop(pixel_size)  # used last
        return atlas

    def _open(self, pixel_size: int) -> Any:
        from ._pygame import pygame

        if not pygame.font.get_init():
            pygame.font.init()
        source = None if self._file is None else io.BytesIO(self._file)
        return pygame.font.Font(source, pixel_size)

    def supports(self, text: str) -> bool:
        """Whether the font has every letter of ``text``. Check what a player typed with it."""
        if not isinstance(text, str):
            raise TypeError(f"text must be a string, got {_shown(text)}.")
        return all(character == "\n" or self._has(character) for character in text)

    def _has(self, character: str) -> bool:
        """Whether the font can draw a character. The answer is kept."""
        known = self._known.get(character)
        if known is None:
            if self._file is None:
                known = self._cells is None and character in _PRINTABLE
            else:
                known = character.isprintable() and (
                    character.isspace() or not self._is_placeholder(character)
                )
            self._known[character] = known
        return known

    def _is_placeholder(self, character: str) -> bool:
        """Font files draw one box for everything they lack, such as this non-character."""
        from ._pygame import pygame

        font = self._open(32)
        drawn = [
            pygame.image.tobytes(font.render(letter, True, (255, 255, 255)), "RGBA")
            for letter in (character, "\uffff")
        ]
        return drawn[0] == drawn[1]

    def __repr__(self) -> str:
        return f"Font({self._name})"


_default = Font._create("default", None, smooth=True)


def load_font(path: str | os.PathLike[str], *, smooth: bool = True) -> Font:
    """Load a TrueType or OpenType font file for `Text`.

    The same file gives the same `Font`, which is kept until the program ends.
    ``smooth=False`` draws hard edges, for pixel fonts: use them at the size they were
    drawn for, or a whole multiple of it. A missing file raises `ResourceError`, which
    is also a `FileNotFoundError`.
    """
    _flag("smooth", smooth)
    try:
        resolved, identity = file_identity(path)
        key = (identity, smooth)
        font = _files.get(key)
        if font is None:
            font = Font._create(resolved.name, resolved.read_bytes(), smooth=smooth)
            _check_font_file(font, path)
            _files[key] = font
    except FileNotFoundError:
        raise _missing("font", path) from None
    except OSError as exc:
        raise ResourceError(f"Could not read font {os.fspath(path)}: {exc}") from exc
    return font


def _check_font_file(font: Font, path: str | os.PathLike[str]) -> None:
    from ._pygame import pygame

    try:
        # pygame opens files that are no font without complaint, and crashes the program
        # when asked for their line height. Measuring a letter raises an error instead.
        font._open(16).size("A")
    except (pygame.error, ValueError) as exc:
        raise ResourceError(f"Could not load font {os.fspath(path)}: {exc}") from exc


def _as_font(value: Font | str | os.PathLike[str] | None) -> Font:
    if value is None:
        return _default
    if isinstance(value, Font):
        return value
    if isinstance(value, (str, os.PathLike)):
        return load_font(value)
    raise TypeError(f"font must be a pk.Font, a path, or None, got {_shown(value)}.")


def atlas_for(pixel_size: int) -> GlyphAtlas:
    """The default font's atlas for one physical pixel size."""
    return _default._atlas(pixel_size)


def _blank(width: int, height: int) -> Any:
    from ._pygame import pygame

    return pygame.Surface((width, height), pygame.SRCALPHA)


def _surface_data(surface: Any) -> ImageData:
    from ._pygame import pygame

    straight = pygame.image.tobytes(surface, "RGBA")
    premultiplied = pygame.image.frombytes(straight, surface.get_size(), "RGBA").premul_alpha()
    width, height = surface.get_size()
    return ImageData(pygame.image.tobytes(premultiplied, "RGBA"), width, height)


def _pixel_size(size: float, pixel_scale: float) -> int:
    return max(1, round(size * pixel_scale))


def _validate_text(value: object, font: Font) -> str:
    if not isinstance(value, str):
        raise TypeError(f"text must be a string, got {value!r}.")
    known = font._known
    for character in value:
        if not known.get(character) and character != "\n" and not font._has(character):
            if font is _default:
                raise ValueError(
                    f"Text supports Basic Latin characters, digits, spaces and punctuation; "
                    f"got {character!r}. Load a font file with pk.load_font() for others."
                )
            raise ValueError(f"{font!r} has no letter {character!r}.")
    return value


def _wrap(value: object) -> float | None:
    if value is None:
        return None
    number = _size("wrap", value)
    if number <= 0:
        raise ValueError(f"wrap must be more than 0, or None, got {value!r}.")
    return number


def _break(row: str, limit: float, face: _Face) -> list[str]:
    """Break one line where words end, so that each part is at most ``limit`` wide.

    The spaces at a break disappear. A word that is too long for a line breaks inside.
    """
    lines, line, width = [], "", 0.0
    for piece in re.findall(r" +|[^ ]+", row):
        size = sum(face.glyphs.glyph(character).advance for character in piece)
        if width + size <= limit + 1e-6:
            line, width = line + piece, width + size
            continue
        if piece[0] == " ":
            if line:
                lines.append(line)
            line, width = "", 0.0
            continue
        if line.strip(" "):
            lines.append(line.rstrip(" "))
        line, width = "", 0.0
        for character in piece:
            advance = face.glyphs.glyph(character).advance
            if line and width + advance > limit + 1e-6:
                lines.append(line)
                line, width = "", 0.0
            line, width = line + character, width + advance
    if line or not lines:
        lines.append(line)
    return lines


def _align(value: object) -> str:
    if value not in _ALIGNMENTS:
        raise ValueError(f'align must be "left", "center" or "right", got {value!r}.')
    return str(value)


class Text(Visual):
    """A string, centered on ``(x, y)``. ``font`` is a `Font`, a font file, or None."""

    __slots__ = (
        "_align",
        "_color",
        "_face",
        "_font",
        "_height",
        "_layout",
        "_layout_key",
        "_pixel_scale",
        "_size",
        "_text",
        "_width",
        "_wrap",
    )

    def __init__(
        self,
        text: str,
        x: float = 0.0,
        y: float = 0.0,
        *,
        size: float = DEFAULT_SIZE,
        font: Font | str | os.PathLike[str] | None = None,
        color: ColorLike = "white",
        align: str = "center",
        wrap: float | None = None,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        super().__init__(
            x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow
        )
        self._font = _as_font(font)
        self._text = _validate_text(text, self._font)
        self._size = _positive_size(size)
        self._color = Color.parse(color)
        self._align = _align(align)
        self._wrap = _wrap(wrap)
        self._pixel_scale = 1.0
        self._face: _Face | None = None
        self._layout: tuple[_Placement, ...] = ()
        self._layout_key: tuple[object, ...] | None = None
        self._width = 0.0
        self._height = 0.0
        self._ensure_layout(1.0)

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        self._text = _validate_text(value, self._font)
        self._layout_key = None

    @property
    def font(self) -> Font:
        return self._font

    @font.setter
    def font(self, value: Font | str | os.PathLike[str] | None) -> None:
        font = _as_font(value)
        _validate_text(self._text, font)
        self._font = font
        self._layout_key = None

    @property
    def size(self) -> float:
        return self._size

    @size.setter
    def size(self, value: float) -> None:
        self._size = _positive_size(value)
        self._layout_key = None

    @property
    def color(self) -> Color:
        return self._color

    @color.setter
    def color(self, value: ColorLike) -> None:
        self._color = Color.parse(value)

    @property
    def align(self) -> str:
        return self._align

    @align.setter
    def align(self, value: str) -> None:
        self._align = _align(value)
        self._layout_key = None

    @property
    def wrap(self) -> float | None:
        """The width at which lines break, between words. None breaks only at ``"\\n"``."""
        return self._wrap

    @wrap.setter
    def wrap(self, value: float | None) -> None:
        self._wrap = _wrap(value)
        self._layout_key = None

    @property
    def width(self) -> float:
        self._ensure_layout(self._pixel_scale)
        return self._width

    @property
    def height(self) -> float:
        self._ensure_layout(self._pixel_scale)
        return self._height

    def contains(self, x: float, y: float) -> bool:
        lx, ly = self._local_point(x, y)
        return abs(lx) <= self.width / 2 and abs(ly) <= self.height / 2

    def _emit(self, draw_list: DrawList) -> None:
        self._ensure_layout(draw_list.pixel_scale * draw_list.text_detail)
        if self._face is None or not self._layout:
            return
        data, smooth = self._face.glyphs.data, self._font._smooth
        angle = math.radians(self._rotation)
        cosine, sine = math.cos(angle), math.sin(angle)
        for placement in self._layout:
            width, height = placement.width, placement.height
            local_x = placement.x - self._width / 2 + width / 2
            local_y = placement.y - self._height / 2 + height / 2
            if self._rotation:
                draw_x = self._x + local_x * cosine - local_y * sine
                draw_y = self._y + local_x * sine + local_y * cosine
            else:
                draw_x, draw_y = self._x + local_x, self._y + local_y
            draw_list.add_image(
                data,
                draw_x,
                draw_y,
                width / 2,
                height / 2,
                self._rotation,
                placement.source,
                self._color,
                self._opacity,
                smooth,
                crisp=True,
            )

    def _ensure_layout(self, pixel_scale: float) -> None:
        key = (self._text, self._size, self._align, self._wrap, pixel_scale)
        if key == self._layout_key:
            return
        face = self._font._face(self._size, pixel_scale)
        unit = face.unit
        rows = self._text.split("\n")
        if self._wrap is not None:
            limit = self._wrap / unit
            rows = [line for row in rows for line in _break(row, limit, face)]
        lines = [[face.glyphs.glyph(character) for character in row] for row in rows]
        widths = [sum(glyph.advance for glyph in line) for line in lines]
        width = max(widths)
        placements: list[_Placement] = []
        for index, (line, line_width) in enumerate(zip(lines, widths, strict=True)):
            if self._align == "left":
                cursor = 0.0
            elif self._align == "right":
                cursor = width - line_width
            else:
                cursor = (width - line_width) / 2
            top = index * face.line_height
            for glyph in line:
                if glyph.width:
                    placements.append(
                        _Placement(glyph.source, cursor * unit, top * unit,
                                   glyph.width * unit, glyph.height * unit)
                    )  # fmt: skip
                cursor += glyph.advance
        self._face = face
        self._layout = tuple(placements)
        self._width = max(0.0, width * unit)
        self._height = max(0.0, face.line_height * len(lines) * unit)
        self._pixel_scale = pixel_scale
        self._layout_key = key

    def __repr__(self) -> str:
        return f"Text({self._text!r}, x={self.x:g}, y={self.y:g}, size={self._size:g})"


def _positive_size(value: object) -> float:
    number = _size("size", value)
    if number <= 0:
        raise ValueError(f"size must be greater than 0, got {value!r}.")
    return number
