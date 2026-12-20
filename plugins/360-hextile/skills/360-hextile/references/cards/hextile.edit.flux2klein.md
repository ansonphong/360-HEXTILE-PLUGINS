# hextile.edit.flux2klein
kind: tool
synopsis: FLUX.2 Klein as a tile-pass model: the boldest hand for line, shape and colour. 12 tiles at 0.70 redraws a picture in its style, 72 tiles at 0.60 is a light style pass; what breaks it and how to word its prompts.

## What it is good at

Klein draws. It turns soft shapes into crisp, deliberate ones and follows the Style
Prompts harder than SDXL does. It is quick: 12 tiles took 43 to 93 s at 6400x3200.

Reach for it when a picture has a good composition and a graphic or illustrated style
that should look more certain. Reach for SDXL (`hextile.edit.sdxl`) when the layout has
to stay put and only deepen.

## Settings

`"pipeline": "flux2_klein"`, `"diffusion": {"model": "flux2-klein-4b", "num_inference_steps": 8,
"guidance_scale": 1, "scheduler": "flow_euler", "strength": ...}`. Klein never reads a
negative prompt, at any guidance: say what you want, not what you do not want.
Klein hears Style Prompts through the semantic blend and has no Style lock.

| Job | Tiles | Strength | What it did |
|---|---|---|---|
| Redraw in the style | 12 | 0.70 | new linework, mountains became real grids, layout kept |
| Light style pass | 72 | 0.60 | same shapes, crisper facets and edges |
| Heavy style pass | 72 | 0.75 | rebuilt the mountains finer, added rivers |
| Only sharpen | 72 | 0.40 | hardly changed; usually too little to be worth the time |
| Too far | 12 | 0.85 | tile outlines showed, a melted shape appeared |

The app turns strength into noise on a curve, so steps near the top are larger than they look.

## The picture should already carry the style

At 72 tiles and 0.60 a vaporwave picture whose seed was born in that style held together
in every direction. The same strength on a photographic sky broke into tile-shaped arcs
(`wvt4z8qr`). When the style is new to the picture, change it with 12 tiles first, then
refine with 72. `technique.commit-to-a-style` has the words.

## Wording

- Anything in the global prompt can be painted in every tile. "Setting sun glow" there
  put suns along the whole horizon (`yqyr7cqy`). Moved to the one direction that has the
  sun, with "cosmic dusk" as the global prompt, nearly all of them went (`zytmab4m`).
- For a direction that should stay quiet, name the quiet: "plain orange gradient sky".
- Klein takes words literally. "Dry calligraphic brushstrokes" made it write large characters
  over the water of an ink landscape (`f1fap91j`), and the negative prompt cannot stop it.
  Describe the mark ("dry broken black strokes"), not a thing it could draw.
- It likes solid, physical styles: cut paper came out crisper and more real than on any
  other model (`g5rzpzw5`).
- Crisp can tip over. At 12 tiles and 0.70 it drew pencil dots, dashes and stitches on one paper
  world; an SDXL pass over it (12 tiles, 0.45) removed nearly all of them and kept the folds
  (`f9zjhnap`, then `7f5kf561`). On a second world the same setting tore the mountains into scraps,
  and SDXL straight from the upscale did better (`p56sc0rf`, `rxc2nkkp`).

## Look for

Extra suns, moons and floating mountains in the sky; pale tile-sized arcs in flat
gradients; a river or ridge that stops at a straight edge; writing; small things turned into
other things (lantern reflections became lily pads in `99r05883`). One wrong place is a job for
`spot`, not another pass.

## What was measured

One vaporwave scene, 6400x3200, seed 7, Post Process off: `zytmab4m` (12, 0.70, 43 s),
`ddchw1n7` (72, 0.60, 232 s), `2s3dyn20` (72, 0.75, 263 s), `9z0hhc83` (12, 0.85, 56 s),
`yeje2p4t` (72, 0.40, 153 s). The person called 72 at 0.60 right for a light style pass
and 0.40 too low. Three more worlds at 12 tiles and 0.70: ink, cut paper and a night
photograph, the runs named above; layout and style held in all three. A coast is in `tile-pass`.

## Related

`tile-pass`, `hextile.edit.sdxl`, `hextile.edit.sd21`, `technique.more-tiles-less-strength`.
