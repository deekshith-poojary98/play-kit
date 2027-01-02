# Troubleshooting

## pygame is the wrong package

Upstream `pygame` and `pygame-ce` both install a module named `pygame`. Play-Kit
needs pygame-ce. If the other package is installed, Play-Kit raises
`pk.BackendError` with the repair commands:

```bash
python -m pip uninstall -y pygame pygame-ce
python -m pip install pygame-ce
```

Use a virtual environment so the repair does not affect other programs.

## Which renderer am I using?

```python
import play_kit as pk

app = pk.create_app()


@app.on_start
def report():
    print(app.backend)
    app.stop()


app.start()
```

`backend="auto"` uses the GPU when a hardware OpenGL 3.3 driver is available and
falls back to the CPU renderer with a warning otherwise. Force a renderer with
`pk.create_app(backend="cpu")` or `backend="gpu"`, or set
`PLAY_KIT_BACKEND=cpu`.

On a machine with no OpenGL 3.3, `backend="gpu"` raises `pk.BackendError`.

## The window does not advance

With vsync on, a GPU window waits for the display. If the display is asleep or
locked, the window does not advance until the display wakes. For unattended
runs, pass `vsync=False` or use `play_kit.testing.run_headless`.

The CPU renderer cannot confirm vsync. `app.display.vsync` is then `False`.

## A second window raises an error

Only one application can run at a time. A second `app.start()` raises
`pk.LifecycleError`. Switch content with `app.scene`, or open another window for
the same application with [`app.open_window`](interface.md#more-windows), which
needs Play-Kit 0.2.0.

## An effect is not visible

Effects need the GPU renderer. Look at `app.backend`. The CPU renderer, and every
window from `app.open_window`, draws without effects and warns once.

## Other computers can't join a game

Look at the address that the host shows, and try it from a second program on the
same computer first. If that works, the network is in the way: let the firewall of
the host accept connections for Python, and check that both computers are in the same
network. Guest networks often keep computers apart. See
[Playing over a network](networking.md#over-the-internet).

## An image will not load

`pk.load_image` raises `pk.ResourceError` when the file is missing or cannot be
decoded. A missing file is also a `FileNotFoundError`. The message includes the
resolved path. Check the working directory, or pass an absolute path.

Images wider or taller than 4096 pixels are rejected.

## The sprite is the wrong size

A sprite starts at the image's pixel size. `scale=2` doubles both axes.
`width` and `height` set the drawn size. Do not pass `scale` together with
`width` or `height`. If `scale_x` and `scale_y` differ, read those properties
instead of `scale`.
