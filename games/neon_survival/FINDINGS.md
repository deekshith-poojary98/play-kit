# Findings from building Neon Survival

Notes on Play-Kit 0.1.0 and on the game itself. First written on 2026-12-30 after rebuilding Neon
Survival with pixel art, glow, and a scrolling world. Updated on 2026-12-31 after adding upgrades,
titans, gems, breakable crates, crowds, pausing, and a saved best score. The game uses only Play-Kit's public API, and Play-Kit was not changed to build it.

## Summary

- Play-Kit 0.1.0 can already run a busy, glowing, scrolling action game at full speed on a GPU.
- The biggest gap is a **camera**. The game handles scrolling by hand throughout its code.
- The second biggest is **drawing many different images**, which costs about twice what it could.
- The game now has progression, bosses, and crowds. It needs people to play it, to judge how it
  feels, and it needs sound.

## Play-Kit

### Pros

| What worked | Why it mattered |
|---|---|
| GPU speed | About 5 ms a frame in the worst case tried: 90 enemies, 51 bolts, 82 gems, and 1,852 scene objects, at Retina resolution |
| `tint` on sprites | One white picture serves every color, hit flash, and warning |
| `Image.from_bytes` | All the art is made in code, so there are no image files or extra dependencies |
| Layers on scene objects | Ground, scenery, enemies, and player stack in the right order |
| Matching renderers | GPU and CPU frames looked the same when compared by eye |
| `run_headless` with scripted input | Tests, screenshots, and difficulty runs all worked without a window |

### Cons

| Limitation | Workaround in the game | On the roadmap? |
|---|---|---|
| No camera | World positions are converted to screen positions by hand in `game.py`, `actors.py`, and `world.py` | Yes, after 0.1 |
| Canvas drawings always appear above scene objects, whatever their layer | The player's light had to become a sprite, because on the canvas it tinted the player | No |
| No glow or additive blending | `art.py` makes a blurred copy of every picture | No |
| No way to group visuals | The `Glowing` class moves a sprite and its glow together | Only collision groups |
| No custom fonts | `art.py` contains a hand-made pixel font | No |
| Each switch to another image is a separate GPU draw call | None yet. 1,000 sprites alternating between two images took 4.5 ms a frame, against 2.2 ms as two regions of one image | No |
| No buttons or other interface pieces | The upgrade cards do their own layout, hover, click, and highlight | No |
| No pause or time control | Every state is checked by hand, and a separate clock drives menu timing | Scenes with behaviour, Phase 3, may help |
| No lines | Lightning and warning beams are thin rotated rectangles | Yes, Phase 3 |
| Headless runs draw every frame | None. The original 38 tests went from about 5 s to 38 s when the scene got richer, and the suite is now run in parallel parts | No |
| CPU renderer is slow at Retina resolution | None. About 108 ms a frame in the worst case above, or 9 fps, and 39 ms at normal resolution | Phase 4 measures it |
| No audio or fullscreen | None. The game is silent and windowed | Yes, Phase 3 |

### Suggestions, in order

1. **Camera.** Move it ahead of its current "after 0.1" place. It should cover scene objects,
   canvas drawings, and mouse position, with a way to keep the HUD fixed on screen. Screen shake
   then becomes a one-line effect.
2. **Batch different images together**, for example by packing small images into a shared atlas
   automatically. This needs no public API and helps every game with many kinds of sprites.
   Until then, the docs could recommend one sheet with `image.region`.
3. **Canvas layers.** Allow canvas drawings below scene objects, for example with a `layer`
   option or a separate background hook.
4. **Audio**, as already planned. It would add more to this game than any further visual work.
5. **Lines**, as already planned.
6. **A headless option that skips drawing**, for tests that only check game logic.
7. **Groups**, so several visuals can move, hide, and fade as one.
8. **Additive blending** for images. Overlapping lights would then brighten each other.
9. **Custom fonts** through `pk.Text`.

Items 1, 3, and 6 to 9 add public API, so each needs a design decision first.

## The game

### Pros

- It has a clear look: red-orange for the world and its dangers, cyan for the player.
- Enemies have different shapes, and chargers flash yellow before they lunge.
- Runs differ: gems lead to levels, and each level offers three of ten upgrades.
- Every fifth wave has titans, which must be fought differently from the rest.
- The rules are covered by 91 tests.
- Outrun enemies return, so a wave can always be finished.

### Cons

- **Balance is only roughly tuned.** A simple bot that never dodges or dashes, and always takes the
  first upgrade offered, gives a rough guide:

  | Version | Standing still | Moving |
  |---|---|---|
  | Before the ring and slashes did damage | 59 to 60 s | 53 to 73 s |
  | With damaging ring and slashes | 81 to 89 s | 99 s to over 120 s |
  | Now | 34 to 35 s | 39 to 90 s |

  Standing still now loses to the first titan, which is intended.
- **Rocks block nothing**, so the ground itself does not affect tactics.
- **Only four kinds of enemy**, and titans reuse the ghost picture at a larger size.
- **Slow on the CPU renderer** when the screen is full.
- **No sound.**

### Fixed since the first notes

- Too easy, with no progression: added bigger waves, packs, titans, gems, and upgrades.
- Enemies stacked on each other: they now push apart.
- Crates did nothing: slashes and dashes break them for gems and powerups.
- The best score was lost: it is now saved.
- The HUD could cover the player: it now fades.
- Knockback was stronger at low frame rates, because it faded per frame and not per second.

### Suggestions, in order

1. **Play it and adjust the balance.** The numbers are at the top of `actors.py`, `game.py`, and
   `upgrades.py`.
2. **Put the art on one sheet** with `image.region`, for faster drawing on the GPU.
3. **Sound**, once Play-Kit supports it.
4. **Solid rocks**, so there are places to retreat to. Enemies would need to walk around them.
5. **More enemies**, such as one that shoots, and a titan with its own picture.

## How this was checked

- Frame times were measured without a window, on an Apple M4.
- The look was judged from rendered frames. Nobody had reported on playing it in a live window
  when these notes were written, so feel and difficulty still need a person's opinion.
- Windows and Linux were not tested.
