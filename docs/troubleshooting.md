# Troubleshooting

## pygame is the wrong package

Upstream `pygame` and `pygame-ce` both install a module named `pygame`. Play-Kit
needs pygame-ce. If the other package is installed, Play-Kit raises
`pk.BackendError` with the repair commands:

```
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

Play-Kit allows one window per process. A second `app.start()` raises
`pk.LifecycleError`. Switch content with `app.scene` instead of opening another
window.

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
