"""Play-Kit: a friendly Python framework for 2D graphics, animation, and games.

import play_kit as pk

app = pk.create_app(800, 600, "Hello")

@app.on_draw
def draw(canvas):
    canvas.circle(400, 300, 80, fill="#00d4ff")

app.start()
"""

from .animation import Animation
from .app import Application, create_app
from .camera import Camera
from .canvas import Canvas
from .click import ClickArea
from .color import Color, ColorLike
from .display import DisplayInfo
from .effects import Effect
from .errors import (
    BackendError,
    BackendFallbackWarning,
    ColorError,
    EffectError,
    EffectsUnavailableWarning,
    InputError,
    LifecycleError,
    NetworkError,
    PlayKitError,
    ResourceError,
    SoundUnavailableWarning,
)
from .gamepad import Gamepad
from .group import Group
from .images import Image, Sprite, load_image
from .input import GamepadEvent, Keyboard, Mouse, MouseEvent, Pointer, Touch
from .interface import Button, Checkbox, Slider, TextField
from .joystick import Joystick, JoystickEvent
from .level import load_level
from .network import Connection, FoundGame, GameSearch, Host
from .objects import Circle, Line, Rectangle, Shape, Visual
from .overlap import find_overlaps
from .particles import Particles
from .physics import Body, Hit, Joint, Physics
from .rendering.backend import BackendInfo
from .scene import Scene
from .shapes import Arc, Curve, Ellipse, Polygon
from .side_window import SideWindow
from .sound import Music, Playback, Sound, load_sound
from .text import Font, Text, load_font
from .tilemap import Blocked, TileMap
from .timeline import Glide, Timer
from .timing import Frame

__version__ = "0.3.1"

__all__ = [
    "Animation",
    "Application",
    "Arc",
    "BackendError",
    "BackendFallbackWarning",
    "BackendInfo",
    "Blocked",
    "Body",
    "Button",
    "Camera",
    "Canvas",
    "Checkbox",
    "Circle",
    "ClickArea",
    "Color",
    "ColorError",
    "ColorLike",
    "Connection",
    "Curve",
    "DisplayInfo",
    "Effect",
    "EffectError",
    "EffectsUnavailableWarning",
    "Ellipse",
    "Font",
    "FoundGame",
    "Frame",
    "GameSearch",
    "Gamepad",
    "GamepadEvent",
    "Glide",
    "Group",
    "Hit",
    "Host",
    "Image",
    "InputError",
    "Joint",
    "Joystick",
    "JoystickEvent",
    "Keyboard",
    "LifecycleError",
    "Line",
    "Mouse",
    "MouseEvent",
    "Music",
    "NetworkError",
    "Particles",
    "Physics",
    "PlayKitError",
    "Playback",
    "Pointer",
    "Polygon",
    "Rectangle",
    "ResourceError",
    "Scene",
    "Shape",
    "SideWindow",
    "Slider",
    "Sound",
    "SoundUnavailableWarning",
    "Sprite",
    "Text",
    "TextField",
    "TileMap",
    "Timer",
    "Touch",
    "Visual",
    "__version__",
    "create_app",
    "find_overlaps",
    "load_font",
    "load_image",
    "load_level",
    "load_sound",
]
