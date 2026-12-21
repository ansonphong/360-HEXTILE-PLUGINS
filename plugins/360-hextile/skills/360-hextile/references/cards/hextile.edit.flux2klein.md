# hextile.edit.flux2klein
kind: tool
synopsis: FLUX.2 Klein as a tile-pass model: the boldest hand for line, shape and colour. 12 tiles at 0.70 redraws in the style, 72 tiles at 0.60 adds crisp detail; the 12-then-72 chain is the restyle recipe.

## What it is good at

Klein draws. It turns soft shapes into crisp, deliberate ones and follows Style
Prompts harder than SDXL does. It is quick: 12 tiles took 43 to 93 s at
6400x3200, and 94 s on the 5632x2816 grid.

Reach for it when a picture has a good composition and a graphic or illustrated
style that should look more certain, or when a new style should be painted over
a photographic source.

Pick another model when the layout must stay put and only deepen: SDXL
(`hextile.edit.sdxl`) holds layout at 12 tiles 0.65 to 0.75. For crisp
high-guidance finishing use SD 3.5 (`hextile.edit.sd35`); for soft brushwork
finish SD 2.1 (`hextile.edit.sd21`); for loud line work SD 1.5
(`hextile.edit.sd15`); for a clean known-style restyle without a LoRA
Z-Image (`hextile.edit.zimage`).

## Settings

`"pipeline": "flux2_klein"`, `"diffusion": {"model": "flux2-klein-4b",
"num_inference_steps": 8, "guidance_scale": 1, "scheduler": "flow_euler",
"strength": ...}`. The phase 3 grid used seed 4242 and Post Process effects off.
Klein never reads a negative prompt, at any guidance: say what you want, not
what you do not want. It hears Style Prompts through the semantic blend and has
no Style lock.

Strength is not linear: the app maps strength `s` to starting noise
`1 - (1 - s)^2`, so 0.25 -> 0.44, 0.35 -> 0.58, 0.45 -> 0.70, 0.6 -> 0.84,
0.7 -> 0.91, 1.0 -> 1.0. Its default is 0.7. Older notes and runs (0.42 meaning
about 85 % noise) predate this curve: an old 0.42 reads roughly as a new 0.6, an
old 0.5 as a new 0.7. Templates: 12 tiles is `Dodecahedron` /
`tpl_4BC9D3DN`; 72 is `Goldberg_GP_2_1_72` / `tpl_B7JK77R8`. Change `template`
and `template_id` together (`tile-pass`).

## Strength by tiles

All grid renders: 8 steps, guidance 1, flow_euler, seed 4242, Post Process off.

| Render | Tiles | Strength | Guidance | What it did |
|---|---|---|---|---|
| `ybckk5cq` | 12 | 0.70 | 1 | clean restyle from photo to painted 1970s SF: island, towers, waterfalls kept, stars added; 94 s |
| `mwq67r6p` | 12 | 0.85 | 1 | full rewrite in strong 70s SF style; hard rectangular sky block at back and straight line at zenith; 67 s |
| `g7kgqfzg` | 12 | 0.85 | 1 | K2 + overlap 0.15, fov 25: rectangular block gone, horizon smooth; still a full rewrite; 66 s |
| `jjnkmk7e` | 72 | 0.60 | 1 | on K1: large gain, crisp illustrated detail (pools, steps, waterfalls, domes), clean sky; 190 s |
| `jkgjkx9g` | 12 | 0.70 | 1 | K1 settings + light-fantasy LoRA 0.8: close to K1, softer, warmer greens, more glow; 70 s |

Earlier runs: 72 tiles at 0.75 rebuilt mountains finer and added rivers; 72 tiles at 0.40 barely
changed and is usually too little to be worth the time.

## Recipes

- **Restyle a photograph:** 12 tiles at 0.70, 8 steps, guidance 1, flow_euler (`ybckk5cq`).
  Choose it when the layout is good and a new style should be painted over it cleanly.
- **Restyle then add detail:** 12 tiles at 0.70, then 72 tiles at 0.60 with the same prompts
  (`ybckk5cq` to `jjnkmk7e`). Choose it when crisp illustrated detail on structures matters.
- **Full rewrite:** 12 tiles at 0.85 with overlap 0.15 and fov_margin 25 (`g7kgqfzg`). Choose it
  only when a full new picture is wanted; tile-outline blocks are cured, the rewrite is not.
- **Subtle mood lift:** K1 settings plus `light-fantasy-flux2-klein` LoRA 0.8 with trigger
  "light_fantasy" first (`jkgjkx9g`). Choose it for softer, warmer greens; it is a subtle mood
  LoRA, not a style changer.

## Prompts

- Klein takes words literally. "Dry calligraphic brushstrokes" made it write
  large characters over the water of an ink landscape, and the negative prompt
  cannot stop it. Describe the mark ("dry broken black strokes"), not a thing
  it could draw.
- Anything in the global prompt can be painted in every tile. "Setting sun
  glow" there put suns along the whole horizon; moved to the one direction that
  has the sun, with "cosmic dusk" as the global prompt, nearly all of them went.
- For a direction that should stay quiet, name the quiet: "plain orange gradient
  sky".
- It likes solid, physical styles: cut paper came out crisper and more real
  than on any other model.
- Crisp can tip over. At 12 tiles and 0.70 it drew pencil dots, dashes and
  stitches on one paper world; an SDXL pass over it (12 tiles, 0.45) removed
  nearly all of them and kept the folds. On a second world the same setting
  tore the mountains into scraps, and SDXL straight from the upscale did better.

## Look for

Extra suns, moons and floating mountains in the sky; pale tile-sized arcs in
flat gradients; a river or ridge that stops at a straight edge; writing; small
things turned into other things (lantern reflections became lily pads). On the
grid, K1 turned a photographic floating city into a painted 1970s science
fiction illustration with the island, towers and waterfalls kept and stars added;
K2 at 0.85 made a full rewrite with a chrome armoured woman, spaceships and a
ringed planet arc, plus a hard straight rectangular sky block at the back and a
straight white line at the zenith. One wrong place is a job for `spot`, not
another pass.

## Style LoRAs

Only two Klein LoRAs are installed: a light fantasy style LoRA
(`light-fantasy-flux2-klein`) and a 360 outpaint LoRA
(`flux2-klein-360-erp-outpaint-v1`). LoRAs are a minor note on this model.

Tested: `light-fantasy-flux2-klein` at 0.8 with trigger "light_fantasy" as the
first Style Prompt on the K1 settings (`jkgjkx9g`). It came out very close to
K1: a little softer, warmer greens, more glow. A subtle mood LoRA, not a style
changer.

## Failure signs and the cheapest fix

- **Tile outlines, a hard rectangular sky block or a straight line at the
  zenith at high strength:** use Dynamic Templates. Same K2 settings with
  `template_overrides` overlap 0.15 and fov_margin 25 (`g7kgqfzg`) removed the
  rectangular block at the back and smoothed the horizon. The zenith line
  stayed: it was a painted ring edge, content not a join. These settings cure
  tile-outline steps at high Klein strength, but they do not stop the rewrite.
- **A full rewrite at 0.85:** lower the strength; 12 tiles at 0.70 already
  restyles and keeps the layout.
- **Tile-shaped arcs in a flat sky at 72 tiles:** the style is new to the
  picture. Change the style with 12 tiles at 0.70 first, then refine with 72 at
  0.60. Also see `technique.more-tiles-less-strength`.
- **Global words appearing everywhere:** move the subject word to one
  direction, keep light and style in the global prompt
  (`technique.prompts-for-tile-passes`).
- **Writing or an unwanted mark:** describe the stroke, not a word or an
  object; a negative prompt will not stop it.
- **Crispness tipping into dots, dashes or torn shapes:** a light SDXL pass
  (12 tiles, 0.45) cleaned one case and kept the folds; on another, SDXL
  straight from the upscale did better. Test before committing.
- **One wrong object or a small melted piece:** a Spot (`spot`), not another
  pass.

## Cost

On the RTX 4090: 12 tiles at 6400x3200 took 43 to 93 s in earlier runs and 94 s
on the 5632x2816 grid, with a VRAM peak sampled between about 12 and 24 GB
during the K1 pass. 72 tiles took 190 s on the grid; earlier 72-tile runs took
153 to 263 s (about 2.1 to 2.7 s a tile). K2 67 s, K2b 66 s, K4 70 s.

For a smaller card, use 12 tiles first: it is the quicker and lighter pass and
the entry to the 12-then-72 recipe. Smaller-card memory was not measured.

## Not yet measured

- Memory on cards smaller than 24 GB.
- 72 tiles at 0.70 or higher on the new curve on more scenes.
- 0.55 to 0.65 at 12 tiles (between light clean-up and restyle).
- The 360 outpaint LoRA in a tile pass.
- A Post Process finish on Klein: F1 (`gs6wg099`) was measured on K3 and was
  overdone for a night sky (see Combines with and `post-process`).
- Tile seams at full size for 12-tile runs.

## Combines with

- **Pass then pass (K1 to K3), the tested recipe:** K1 (12 tiles at 0.70)
  restyles the picture cleanly; K3 (72 tiles at 0.60, same prompts, saved 72
  tile template) adds a large gain, unlike SDXL's 72-tile finish: crisp
  illustrated detail on the island (pools, steps, waterfalls, domes) and a clean
  sky. `technique.multipass` is the card for chains.
- **Upscale then pass:** the grid fed a 4x upscale of the Flux seed
  (`sdvjcrq5`, 1408x704 to 5632x2816) into Klein. Upscale adds no detail; the
  pass does.
- **Tile pass then Spot detail sweep:** for one wrong object or a melted small
  piece (`spot`).
- **Tile pass then Post Process effects:** F1 `gs6wg099` ran on K3: split
  toning (shadow 190 sat 0.25, highlight 35 sat 0.2, intensity 0.4) + halation
  0.25 + film grain 0.12 size 1.5, 28 s. It was overdone: luma 107 to 126, G/B
  +25/+21, deep space lifted from near-black to navy and lost depth; grain did
  not show. On a night or space picture keep shadow saturation at or below 0.1
  or skip split toning. See `post-process`.
- **By hand:** run K1 through `run_workflow` with the 12-tile template, then feed
  its `output_path` into a second pass with `Goldberg_GP_2_1_72` /
  `tpl_B7JK77R8` and strength 0.60; or send both in one `passes` list with each
  pass's own strength and template overrides. `technique.multipass` explains
  chains.

## Worked example

**K1 `ybckk5cq` then K3 `jjnkmk7e`** on the upscaled 4x airbrush seed
(`sdvjcrq5`, 5632x2816): pipeline flux2_klein, model flux2-klein-4b, 8 steps,
guidance 1, scheduler flow_euler, seed 4242, Post Process off. K1: 12 tiles,
strength 0.70, saved template, 94 s. Look: a clean restyle from photograph to
painted 1970s science fiction illustration; island, towers and waterfalls kept,
clouds painterly, stars and shooting stars added, clean starfield at the zenith.
K3: 72 tiles, strength 0.60, same prompts, saved 72 tile template, 190 s. Look:
crisp illustrated detail on the island (pools, steps, waterfalls, domes) and a
clean sky. Styles: "airbrushed 1970s science fiction illustration", "smooth
airbrush gradients, chrome highlights", "peach, violet and teal palette";
global "dawn light above the clouds"; tiles include sky, city, back and ground.

Read the person's notes for this model first: `model_notes.<pipeline>` in get_agent_preferences, built from what they keep, favourite and reject (`technique.learn-from-kept-renders`). They outrank this card.
