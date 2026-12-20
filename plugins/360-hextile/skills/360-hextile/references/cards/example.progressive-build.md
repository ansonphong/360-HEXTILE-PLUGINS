# example.progressive-build
kind: example
synopsis: How one person built a mountain panorama they kept: a plain seed, large faces repainted one at a time, then gentler passes on smaller faces, a Spot, a turn of the sphere, and film grain last.

## What was being made

A high peak above a sea of cloud at sunset: `p948x4cn`, a render its owner finished
and kept. This account is read from its saved graph, so it shows what was done. The
reasons are our reading, except where marked.

## What happened, in order

1. `hextile.lora360`, then `upscale`. The seed was calm and plain: one main peak, a
   level horizon, a sun, soft cloud. It had the arrangement and little else.
2. `tiles`, on four of the large faces, one at a time, at high strength. The single smooth peak
   became a group of jagged ones and the flat band of sunset became a lit, broken
   sky. The horizon, the sun and the foreground ridge stayed where they were.
3. `tiles` on the remaining large faces, more gently, with a `spot` in between. The
   rest of the sphere was brought up to match without a second rebuild.
4. `tiles` on some of the smaller faces, mostly gentler still, with a LoRA for cloud.
   The mountains gained rock and snow, and the composition stayed the same.
5. `hextile.edit.offset`: the sphere was turned so the main group sat where its owner
   wanted the viewer to face first.
6. `post-process`: film grain, and then the final size.

## Why the order worked

Big changes came first, while there was nothing to lose, on faces large enough to hold
mountain, horizon and sky together. The small faces at the end saw less of the scene
and were mostly allowed to change less of it. `technique.more-tiles-less-strength` explains that trade.

Working face by face meant that a weak result cost one face, not a pass. The owner's
own account of the habit is several variations per face, one kept, then the next.

Turning the sphere came late because it changes no content, only where the front is.
Grain came last because any repaint after it would have painted over it.

## What to take from it, and what not to

This is slow, hands-on work by someone who enjoyed each choice. A single `tile-pass`
gets a sound picture much sooner. The slow way earns its time when the seed has the
right arrangement but a dull scene, or when the person wants to choose as it grows.
