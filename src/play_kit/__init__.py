"""Play-Kit: a friendly Python framework for 2D graphics, animation, and games.

import play_kit as pk

app = pk.create_app(800, 600, "Hello")

@app.on_draw
def draw(canvas):
    canvas.circle(400, 300, 80, fill="#00d4ff")

app.start()
"""

from .app import Application, create_app
from .canvas import Canvas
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
)
from .images import Image, Sprite, load_image
from .input import Keyboard, Mouse
from .objects import Circle, Rectangle, Shape, Visual
from .rendering.backend import BackendInfo
from .scene import Scene
from .text import Text
from .timing import Frame

__version__ = "0.1.0.dev0"

__all__ = [
    "Application",
    "BackendError",
    "BackendFallbackWarning",
    "BackendInfo",
    "Canvas",
    "Circle",
    "Color",
    "ColorError",
    "ColorLike",
    "DisplayInfo",
    "Frame",
    "Image",
    "InputError",
    "Keyboard",
    "LifecycleError",
    "Mouse",
    "PlayKitError",
    "Rectangle",
    "ResourceError",
    "Scene",
    "Shape",
    "Sprite",
    "Text",
    "Visual",
    "__version__",
    "create_app",
    "load_image",
]
