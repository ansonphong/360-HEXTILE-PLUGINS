# hextile.edit.sd35
kind: model
synopsis: SD 3.5 as a tile-pass model: high guidance for detail. 12 tiles at 0.66 and guidance 10 is a crisp finishing pass on Medium; 0.75 rewrites, low guidance is mushy, Large is richer but invents more at 2.2x the time.

## What it is good at

SD 3.5 Medium is a finishing-pass model when the picture already has a style and
the person wants crisper, harder edges and readable texture. Guidance is its
main dial: at a high guidance it sharpens facets, raises contrast and brings
out print texture; at a low guidance it turns soft and dreamy.

Reach for SD 3.5 Large when the most detail matters more than keeping every
shape: it is richer but invents more. Reach for SD 3.5 Large Turbo for flat
graphic styles on a budget: it keeps clean flat shapes and the layout with
fewer inventions than Large, and less fine texture.

## Settings

`"pipeline": "sd35"`, `"diffusion": {"model": "sd35-medium", "num_inference_steps": 32,
"guidance_scale": 10, "strength": ...}`. The phase 3 grid used seed 4242, 32
steps for Medium and Large, 4 steps and guidance 1 for Large Turbo, Post
Process effects off and Style lock 0.

| Model | Steps | Guidance | 12-tile strength | What it did | 12-tile time |
|---|---|---|---|---|---|
| `sd35-medium` | 32 | 10 | 0.66 | crisp, harder facet edges, more contrast, halftone dots readable; layout kept with small additions | 157 s |
| `sd35-medium` | 32 | 5 | 0.60 | layout kept, but edges went soft and airbrushed: mushy | 193 s |
| `sd35-medium` | 32 | 5 | 0.75 | rewrites much of the picture and still soft | 171 s |
| `sd35-large` | 32 | 10 | 0.66 | richest detail, but invents more at the same strength | 351 s |
| `sd35-large-turbo` | 4 | 1 | 0.66 | clean, crisp flat shapes, layout kept, fewer inventions, less fine texture | 146 s |

The 12-tile template is `Dodecahedron` / `tpl_4BC9D3DN`. Change `template` and
`template_id` together (`tile-pass`).

Phong's settings, which the grid confirms: high guidance (10) for detail; low
guidance is mushy and dreamy; 0.66 at guidance 10 is a good finishing pass;
0.75 rewrites, not a finish. Every pass has a different effect, so choose by
what the person wants (dreamy or detail, finish or rewrite), not one setting
for all.

## Prompts

- Style Prompts lead and are heard in every direction. The grid used "Russian
  constructivist graphic design", "bold flat shapes, hard diagonal edges" and
  "red, black and cream palette with halftone texture".
- Directional prompts work: global "alien desert at dusk", sky "plain pale grey
  sky", ground "flat cream and red desert floor".
- Keep the prompt small and specific; this grid had no negative-prompt trial
  recorded.
- A wider inpaint mask (`blur_radius` 400) on the T3 settings gave almost the
  same picture (191 s against 157 s): at a finishing strength SD 3.5 does not
  need it. See `technique.tile-blending`.

## Look for

At guidance 5 the signs are soft, airbrushed edges and low contrast: the line
between shapes blurs. At guidance 10 the same strength brings hard facet edges
and readable halftone dots. Compare small additions against the input: on the
grid at 0.66 the layout kept and gained an arch and distant blocks; with Large
at the same strength came red domes, sculptures and faint giant arcs in the sky.
Large Turbo stayed closer to the layout, with clean flat shapes and less fine
texture.

## Style LoRAs

Ten SD 3.5 library LoRAs are installed, including chinese line art, futuristic
bronze, handpainted sketchfab 3D, linear red light, pencil sketch, rustic
whimsy, simple doodle, and anime, photorealistic and realism looks. None was
tested in the phase 3 grid; see the Not yet measured list and `style-loras` for
how to set one in `diffusion.lora`.

## Failure signs and the cheapest fix

- **Soft, airbrushed, dreamy edges:** guidance is too low. Raise guidance to 10;
  at 5 the model blurs even when strength is raised.
- **The picture rewrites itself (arches in the sky, a new house, new blocks):**
  strength is too high. 0.75 rewrites; come down to the finishing strength
  0.66. On Large, take strength down a step for a finish.
- **Too many invented details (red domes, sculptures, arcs in the sky):** Large
  invents more than Medium at the same strength. Lower the strength, or use
  Medium or Large Turbo.
- **Large is too slow:** it took 351 s against 157 s (2.2x Medium; load about
  100 s, then about 22 s a tile). Large Turbo did 12 tiles in 146 s, mostly
  model load, with fewer inventions.
- **A soft smudge or a black dot at a pole:** a 12-tile pass at 0.66 guidance 10
  dissolved the north black dot on the constructivist upscale to a soft smudge
  (severity 3 to 1); the south dot stayed as a graphic eye. De-Pinch only moves
  a painted dot and cannot remove it; see `technique.poles-and-seam`.
- **Post Process effects changing tone:** send `"post_process": {"enabled":
  false}` to judge diffusion alone. Temperature below 6500 cools the picture;
  above 6500 warms it.

## Cost

On an RTX 4090, 12 tiles at 8192x4096:

- Medium: 157 s; VRAM about 13 GB.
- Large: 351 s (model load about 100 s, then about 22 s a tile); VRAM about
  15 GB.
- Large Turbo: 146 s, mostly model load; VRAM about 15 GB.
- Tuned `blur_radius` 400 pass on Medium: 191 s.
- No failures in these runs.

For a smaller card, Medium is the sensible first choice (about 13 GB sampled,
the lowest here); Large and Turbo sit near 15 GB. Cards smaller than 24 GB were
not measured.

## Not yet measured

- All ten installed SD 3.5 style LoRAs; none was tried.
- 0.75 at guidance 10; the 0.75 rewrite was at guidance 5.
- Strengths between 0.66 and 0.75 at guidance 10.
- Larger tile counts at any setting.
- Large and Large Turbo on other guidance values and strengths, and Turbo at
  more than 4 steps.
- Negative prompts on SD 3.5.
- Memory and speed on cards smaller than 24 GB.
- Tile seams at full size.

## Combines with

- **Seed to pass:** the grid took the 360 Redmond constructivist seed (C1),
  upscaled 4x to `8rmnn2qt` at 6400x3200, and ran SD 3.5 on it. The same render
  carried the seed's pole faults; the 12-tile SD 3.5 pass softened the north
  black dot. `hextile.lora360` covers seeds; `technique.multipass` is the card
  for chains.
- **Upscale then pass:** upscale adds no detail; the tile pass does.
- **Tile pass then Spot detail sweep:** for small melted objects or one wrong
  place (`spot`).
- **Tile pass then Post Process effects:** F2 `0cmzwste` on T3: levels in
  0.04-0.96 + film grain 0.08 size 1, 12 s. Good: firmer poster contrast and
  print grain (fine noise 3.85 to 4.63, +20 %), colour unchanged (mean
  difference 5.7). See `post-process`.
- **By hand:** run the pass through `run_workflow` with the 12-tile Dodecahedron
  template and the overrides above; for a finish, run `post-process-still` with
  `post_process.hooks` on the `post_render` event. `technique.multipass`
  explains chains.

## Worked example

**T3 `drp4hs8e`** on the upscaled 4x constructivist seed (`8rmnn2qt`,
6400x3200): pipeline sd35, model sd35-medium, 32 steps, guidance 10, seed 4242,
12 tiles (Dodecahedron), strength 0.66, Post Process off, lock 0; styles
"Russian constructivist graphic design", "bold flat shapes, hard diagonal
edges", "red, black and cream palette with halftone texture", global "alien
desert at dusk", sky "plain pale grey sky", ground "flat cream and red desert
floor". 157 s. Look: crisper, harder facet edges, more contrast, halftone dots
readable; layout kept with small additions (an arch and distant blocks). Phong
called the settings nice.

Read the person's saved notes for this model first (get_agent_preferences); they outrank this card.
