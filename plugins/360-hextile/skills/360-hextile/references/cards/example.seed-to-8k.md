# example.seed-to-8k
kind: example
synopsis: A real run from one sentence to a finished 8K panorama: scouts, one pick, upscale, one tile pass, two Spot repairs. What was looked at between steps, what each step fixed, and what stayed weak.

## What was being made

A redwood forest with a creek at dawn, from a text prompt, finished at 8192x4096.
Seed batch `9aef7d0f`, upscale `2rnjyxba`, tile pass `8hzf3x11` (2026-12-18). About
thirteen minutes from the first scout to the last look.

## What happened, in order

1. `hextile.lora360`: four small scouts from one prompt. Side by side they were four
   versions of the same idea. `2b23de8e2212` was picked because the creek gave the eye
   a path and the dawn light was already in it. Composition and light were decided
   here, while changing them was cheap.
2. `upscale`: the picked scout, enlarged. Nothing new appeared, and nothing was meant
   to. It gave the next step room to paint into.
3. `tile-pass`: one pass over the whole sphere. It kept the scout's look and added
   convincing moss and fern. The around view and close views showed what the panorama
   hid: the creek in the foreground was smeared, the nearest trunk was soft, nothing
   held the eye, and straight up and straight down were smeared too.
4. `spot`, on the creek: several variations, one kept. A subtle gain.
5. `spot`, on the trunk: one variation had furrowed bark and buttress roots and was
   kept. Another had grown a stray branch and was passed over. This gave the picture
   its subject.

## Why the order worked

Each step settled one question and left the next a smaller one. The scouts settled
the idea, the pass settled the surface, and the Spots settled the places the pass
could not. Repairing the creek before the pass would have been wasted, since the pass
repaints everything.

The pass was not run again. Its faults were in a few places, and a second whole pass
would have put the good moss at risk to reach them.

## What stayed weak

Straight up and straight down were still soft at the end. Nobody went back for them.
`technique.poles-and-seam` covers what could have been done.
