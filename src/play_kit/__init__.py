"""Play-Kit: a friendly Python framework for 2D graphics, animation, and games.

import play_kit as pk

app = pk.create_app(800, 600, "Hello")

@app.on_draw
def draw(canvas):
    canvas.circle(400, 300, 80, fill="#00d4ff")

app.start()
"""

from .app import Application, create_app
from .camera import Camera
from .canvas import Canvas
from .click import ClickArea
from .color import Color, ColorLike
from .display import DisplayInfo
from .errors import (
    BackendError,
    BackendFallbackWarning,
    ColorError,
    InputError,
    LifecycleError,
    PlayKitError,
    ResourceError,
    SoundUnavailableWarning,
)
from .gamepad import Gamepad
from .group import Group
from .images import Image, Sprite, load_image
from .input import GamepadEvent, Keyboard, Mouse, MouseEvent
from .objects import Circle, Line, Rectangle, Shape, Visual
from .overlap import find_overlaps
from .rendering.backend import BackendInfo
from .scene import Scene
from .shapes import Arc, Curve, Ellipse, Polygon
from .sound import Music, Playback, Sound, load_sound
from .text import Font, Text, load_font
from .timing import Frame

__version__ = "0.1.0"

__all__ = [
    "Application",
    "Arc",
    "BackendError",
    "BackendFallbackWarning",
    "BackendInfo",
    "Camera",
    "Canvas",
    "Circle",
    "ClickArea",
    "Color",
    "ColorError",
    "ColorLike",
    "Curve",
    "DisplayInfo",
    "Ellipse",
    "Font",
    "Frame",
    "Gamepad",
    "GamepadEvent",
    "Group",
    "Image",
    "InputError",
    "Keyboard",
    "LifecycleError",
    "Line",
    "Mouse",
    "MouseEvent",
    "Music",
    "PlayKitError",
    "Playback",
    "Polygon",
    "Rectangle",
    "ResourceError",
    "Scene",
    "Shape",
    "Sound",
    "SoundUnavailableWarning",
    "Sprite",
    "Text",
    "Visual",
    "__version__",
    "create_app",
    "find_overlaps",
    "load_font",
    "load_image",
    "load_sound",
]
