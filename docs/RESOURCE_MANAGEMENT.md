# Resource management design

Status: **images, text, and sound are implemented.** The rules below
still describe the design. Where the implementation differs, the current
behavior is called out.

Current image behavior:

- `pk.load_image(path)` works before `app.start()` and returns a `pk.Image`.
- The same live file returns the same image. The cache key is the file's
  device, inode, size, and modification time, not the path string alone.
- `image.unload()` drops renderer copies. The image stays usable.
- The CPU renderer copies pixels with `pygame.image.frombytes`. It does not
  view the image buffer with `frombuffer`.
- `image.update(pixels)` replaces the pixel buffer and raises the image's version.
  Renderers then refresh their copies. Images shared through the load cache refuse it.
- `pk.load_font(path)` and `pk.Font.from_image(...)` return a `pk.Font`. A font holds
  no size; the size belongs to the text. Loaded font files are kept for the process.
- Glyphs are cached in one atlas per font and pixel size. The atlas stays alive for the
  process so immediate `canvas.text` calls reuse it. Renderers drop their copies
  when they close.
- `pk.load_sound(path)` decodes a file into memory, 16-bit stereo at 44,100 Hz (10 seconds
  take 1.7 MB), and shares it like an image. The sound device keeps its own copy, made at
  the first `play`. Music is streamed from its file.
- Async loading, preload, and texture-budget eviction are not implemented.

## 1. Goals and non-negotiables

1. **No backend objects in the public API.** Users hold `pk.Image` and
   `pk.Font`, never a GL texture, a moderngl object or a pygame `Surface`.
2. **Every GPU object is a cache.** Anything a renderer creates can be thrown
   away and rebuilt from CPU-side data. This single rule gives context-loss
   recovery, runtime GPU-to-CPU fallback and safe shutdown for free.
3. **Python reference counting is the lifetime model.** A beginner never has
   to call `unload()` or `release()`. Explicit control exists for advanced use,
   but is optional.
4. **Decode once, copy as little as possible.** One decoded copy in system
   memory, one driver-owned copy on the GPU, nothing else.
5. **Loading never needs a running application.** `pk.load_image(...)` works
   at module level, before `app.start()`, in tests, and without a GPU.
6. **The same `Image` works on both renderers**, and on a renderer created
   after the image was loaded.

## 2. Objects and ownership

| Object | Owned by | Contains | Lifetime |
|---|---|---|---|
| `pk.Image` (public) | the user (normal Python references) | size, a `ResourceId`, an immutable pixel buffer (`bytes`, RGBA8, premultiplied alpha), a `version` | until the last reference goes away |
| `pk.Font` (public) | the user | font file data, one glyph atlas for each size, grown on demand | same |
| `ResourceId` (internal) | `Image` | process-unique integer | same as its image |
| GPU texture (internal) | the renderer's `TextureCache` | backend object created from the image's pixels | until evicted, the image dies, or the renderer closes |
| CPU surface (internal) | the CPU renderer's cache | a pygame `Surface` copied from the image's `bytes` | same |

Rules:

- Renderers hold **no strong reference** to a public `Image`; caches are keyed
  by `ResourceId`. An image the user drops is collected normally.
- An `Image`'s pixel buffer is immutable. `Image.update` replaces the whole buffer and
  raises the version. Render targets are a later, separate type.
- Sub-images (`image.region(x, y, w, h)`, sprite sheets, atlas entries) share
  the parent's `ResourceId` and carry a UV rectangle. They cost no memory and
  keep batching intact.

## 3. How resources reach a renderer: the draw list

The draw list stays the only boundary. It gains a **per-frame resource table**
and records refer to it by small integer slot:

```text
DrawList
  records      flat float32, 16 per drawable (unchanged stride)
  resources    list of image data for this frame, slot -> (ResourceId, version, pixels, size)
```

An image record reuses the existing 16-float layout (no stride change):

| floats | shapes today | images (proposed) |
|---|---|---|
| 0-3 | x, y, half_width, half_height | same |
| 4 | kind (0 circle, 1 rectangle) | 2 = image |
| 5 | rotation | same |
| 6 | outline width | (unused, 0) |
| 7 | reserved | resource slot (exact as float32 up to 2^24) |
| 8-11 | fill rgba | tint rgba (multiplied with the texture) |
| 12-15 | outline rgba | UV rectangle u0, v0, u1, v1 |

Why a per-frame table rather than raw ids in records: the renderer can upload
every new texture for the frame before drawing, the GPU renderer can split the
instanced draw into **runs** (one draw call per run of up to 16 images, still one
per frame when everything comes from one atlas), and the CPU renderer gets
direct access to the pixels without a global registry.

## 4. Creation

```text
pk.load_image(path) -> Image
  1. resolve path; look up the load cache (section 6); return the live Image if found
  2. read file bytes
  3. decode to RGBA8 (internally through pygame-ce's SDL_image, so no new
     dependency; the platform module returns plain bytes, no Surface leaks)
  4. premultiply alpha once, here, on the CPU
  5. wrap in Image(bytes, width, height); assign ResourceId
```

- Decoding is pure CPU work and may run on a background thread (a future
  `pk.load_images_async`); GPU upload never does.
- **Upload is lazy:** a texture is created the first time a frame references
  the image, inside `renderer.render`, on the thread that owns the GL context.
  Large first-frame uploads can hitch; `app.preload(*images)` (future) uploads
  ahead of time. Upload cost has **not been measured** yet and must be before
  any preload API is designed in detail.
- Errors: a missing file raises a `ResourceError` (subclass of `PlayKitError`
  and `FileNotFoundError`) naming the resolved path and suggesting close
  matches in the same folder (`did_you_mean`). An undecodable file raises
  `ResourceError` with the format detected.

## 5. Destruction

- When an `Image` is garbage-collected, a `weakref.finalize` callback puts its
  `ResourceId` on a thread-safe "released" queue. **It does not touch the GPU**:
  finalizers can run on any thread, during interpreter shutdown, or when no
  context is current.
- At the start of every `render`, the renderer drains the queue and releases
  the matching cached textures/surfaces.
- Optional explicit control for advanced users: `image.unload()` asks every
  open renderer to drop its copies before the next frame. The image stays
  usable and uploads again on the next draw.

## 6. Caching and duplicate loads

- **Load cache:** `load_image` keeps a weak cache keyed by the file's device,
  inode, size, and modification time. If the filesystem has no inode, the key
  falls back to the normalized path, size, and modification time. Loading the
  same file twice returns the **same** `Image` while one is alive. When all
  references are dropped the entry disappears by itself. `load_image(path,
  cache=False)` forces a fresh, independent image.
- **Texture cache:** per renderer, `ResourceId -> (version, backend object,
  last_used_frame, bytes)`. A version mismatch re-uploads.
- **Fonts:** `pk.load_font(path)` is cached the same way, keyed by
  `(resolved path, size)`. Glyphs are rasterized on the CPU (pygame-ce
  freetype, internally) into the font's glyph atlas `Image` on first use, so
  text becomes textured quads from one atlas, which renders identically on both
  renderers. A small LRU cache of laid-out strings (`(font, text) -> glyph
  quads`) avoids re-shaping static labels every frame.

## 7. Memory and copies

For a W x H image:

| Copy | Size | Necessary? |
|---|---|---|
| encoded file bytes | file size | transient, freed after decoding |
| decoded RGBA8 pixels in `Image` | 4·W·H | yes: source of truth for upload, CPU rendering, context restore, pixel-exact collision |
| GPU texture | 4·W·H (driver-managed) | yes, GPU renderer only |
| CPU renderer surface | 4·W·H | The current CPU renderer copies the pixels with `frombytes`. The earlier `frombuffer` view was rejected because a surface must not alias image memory |

- No other copies are allowed. In particular, the CPU renderer must not
  `convert()` images into new surfaces each frame, and premultiplication
  happens once at load time.
- Keeping the CPU copy after upload doubles memory for GPU-only users. That is
  accepted for v0.x (correctness and recovery first); a future opt-in
  `keep_pixels=False` can drop it at the cost of making that image
  unrecoverable after context loss.
- **Budget:** the texture cache tracks bytes uploaded. Over a soft budget
  (default to be decided by measurement), textures not used for N frames are
  evicted (LRU). Because images keep their pixels, eviction is always safe.
- Diagnostics (future): texture count and bytes exposed next to `app.backend`,
  so "why is memory high" has an answer without a profiler.

## 8. CPU/GPU synchronization

- Immutable images mean an upload never races with a draw that is in flight:
  the texture is created once and only read afterwards.
- Dynamic images (later) re-upload with a fresh texture (orphaning) or a
  sub-image update; OpenGL's implicit synchronization keeps this correct.
  Stalls must be measured before choosing between them.
- Reading pixels back (`read_pixels`, screenshots, tests) is the only
  intentional synchronization point and is documented as slow.
- The per-frame instance buffer (shapes today) is already overwritten while the
  previous frame may execute; measured submit times show no stall on Apple M4
  (PERFORMANCE_BASELINE.md 4.7).

## 9. Context loss, restore and renderer changes

Because every GPU object is a cache (rule 2), recovery is the same operation in
every case: **discard the renderer's caches and let the next frames re-upload
lazily.**

| Event | Detection | Action |
|---|---|---|
| Window recreated (future fullscreen toggle, resize to new context) | the platform layer knows | close old renderer (releasing everything), open new one; images re-upload on use |
| Runtime fallback GPU -> CPU | renderer start or draw fails | new CPU renderer; images are copied from their bytes |
| Device reset (Windows driver timeout, eGPU unplug) | `GL_ARB_robustness` reset status or a failing draw | drop caches without calling GL (objects are already gone), recreate context, continue |
| Two renderers at once (tests, tools) | n/a | each has its own cache; images are shared |

Detection of device reset is **not** proposed for Phase 3 (rare on desktop
OpenGL, hard to test); the cache-only rule keeps the door open.

## 10. Shutdown

Order, enforced by `Application._run` (already the case for shapes):

1. Loop stops; `on_stop` hooks run (they may still use images).
2. `renderer.close()` releases every cached texture, buffer and program, then
   the context if it owns one; afterwards it ignores the released queue.
3. `window.close()`.

Images may outlive the application (module-level globals, tests): they are
plain CPU data and remain valid for the next `app.start()`. Finalizers that
run after the renderer is closed, or at interpreter exit, only enqueue an
integer and never call into GL or SDL.

## 11. What the implementation did

- `DrawList` gained image records (`KIND_IMAGE`) and an image table. Shape
  records are unchanged.
- `RenderBackend` has no new public method. Each renderer caches copies and
  `close` releases them.
- GPU renderer: a second fragment path samples the texture and multiplies by
  the tint. Consecutive records that share an image are drawn together.
- CPU renderer: copies image bytes into a surface, then blits, rotates, and
  scales that surface with the same premultiplied compositing used for shapes.
- Parity tests for images on both renderers, plus lifetime tests, are in the
  suite.
