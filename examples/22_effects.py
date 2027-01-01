"""Effects in GLSL, the language of graphics cards. They need the GPU renderer.

Press 1 to 4 to choose an effect for the whole picture. Click to send out a wave.
"""

import play_kit as pk

app = pk.create_app(800, 600, "Effects", background="#22304f")

effects = {
    "1": None,
    "2": pk.Effect(  # an old television
        """
        vec4 effect(vec2 at) {
            vec2 middle = at / size - 0.5;
            at += middle * dot(middle, middle) * 90.0;
            if (at.x < 0.0 || at.y < 0.0 || at.x > size.x || at.y > size.y) return vec4(0, 0, 0, 1);
            vec4 color = picture(at);
            color.r = picture(at + vec2(shift, 0)).r;
            color.b = picture(at - vec2(shift, 0)).b;
            float line = 0.85 + 0.15 * sin(at.y * 3.14159);
            return vec4(color.rgb * line * (1.1 - dot(middle, middle)), 1);
        }
        """,
        shift=2,
    ),
    "3": pk.Effect(  # soft light around bright things
        """
        vec4 effect(vec2 at) {
            vec3 light = vec3(0);
            float all = 0.0;
            for (int x = -6; x <= 6; x++)
                for (int y = -6; y <= 6; y++) {
                    float weight = exp(-float(x * x + y * y) / 12.0);
                    light += max(picture(at + vec2(x, y) * 2.0).rgb - 0.5, 0.0) * weight;
                    all += weight;
                }
            return vec4(picture(at).rgb + light / all * strength, 1);
        }
        """,
        strength=1.5,
    ),
}
wave = pk.Effect(
    """
    vec4 effect(vec2 at) {
        float far = distance(at, center);
        float ring = exp(-pow((far - age * 500.0) / 40.0, 2.0)) * max(1.0 - age, 0.0);
        return picture(at + normalize(at - center + 0.001) * ring * 30.0);
    }
    """,
    center=(0, 0),
    age=1,
)
effects["4"] = wave


def star() -> pk.Image:
    """Transparent edges give the effect of the sprite room to draw."""
    image = pk.Image.blank(120, 120)
    with image.draw() as canvas:
        canvas.polygon(
            [(60, 15), (73, 45), (105, 48), (81, 70), (88, 102), (60, 85), (32, 102), (39, 70),
             (15, 48), (47, 45)],
            fill="gold",
        )  # fmt: skip
    return image


outline = pk.Effect(
    """
    vec4 effect(vec2 at) {
        vec4 color = picture(at);
        float near = 0.0;
        for (int i = 0; i < 16; i++) {
            float angle = float(i) * 0.3927;
            near = max(near, picture(at + vec2(cos(angle), sin(angle)) * width).a);
        }
        return mix(vec4(line.rgb, near), color, color.a);
    }
    """,
    width=5,
    line="white",
)
burn = pk.Effect(
    """
    float noise(vec2 p) { return fract(sin(dot(floor(p / 5.0), vec2(12.99, 78.23))) * 43758.5); }

    vec4 effect(vec2 at) {
        vec4 color = picture(at);
        float left = noise(at) - gone;
        if (left < 0.0) return vec4(0);
        return left < 0.1 ? vec4(1.0, 0.5, 0.1, color.a) : color;
    }
    """,
    gone=0,
)
image = star()
app.add(pk.Sprite(image, 200, 300, scale=1.6))
app.add(pk.Sprite(image, 400, 300, scale=1.6, effect=outline))
app.add(pk.Sprite(image, 600, 300, scale=1.6, effect=burn))
for x, text in ((200, "No effect"), (400, "Outline"), (600, "Burning")):
    app.add(pk.Text(text, x, 430, size=18))
label = app.add(pk.Text("Press 1 to 4, or click", 400, 40, size=20))

app.glide(outline, 0.6, width=9, back=True, repeat=True)
app.glide(burn, 2.5, gone=1, back=True, repeat=True)


@app.on_key_press
def choose(key: str) -> None:
    if key in effects:
        app.effect = effects[key]


@app.on_mouse_press
def drop(event: pk.MouseEvent) -> None:
    app.effect = wave
    wave.center, wave.age = (event.x, event.y), 0
    app.glide(wave, 1.2, age=1, ease="steady")


if __name__ == "__main__":
    app.start()
