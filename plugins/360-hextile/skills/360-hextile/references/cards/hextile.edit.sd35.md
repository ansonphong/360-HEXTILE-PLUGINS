# hextile.edit.sd35
kind: tool
synopsis: SD 3.5 as a tile-pass model: high guidance for detail. Medium at 0.60 / guidance 5 looked soft; 0.75 / guidance 5 rewrote much of the scene; the tested crisp finish was 0.66 / guidance 10. Large is richer but invents more at 2.2x the time.

## What it is good at

SD 3.5 Medium is a finishing-pass model when the picture already has a style and
the person wants crisper, harder edges and readable texture. Guidance is its
main dial: at a high guidance it sharpens facets, raises contrast and brings
out print texture; at a low guidance it turns soft and dreamy.

Reach for SD 3.5 Large when the most detail matters more than keeping every
shape: it is richer but invents more. Reach for SD 3.5 Large Turbo for flat
graphic styles on a budget: it keeps clean flat shapes and the layout with
fewer inventions than Large, and less fine texture.

Pick another model when the pass should change the style, soften the surface or
work fast: SDXL (`hextile.edit.sdxl`) keeps the broad layout at 12 tiles 0.75 on
the travel scene with the saved template or `overlap: 0.10, fov_margin: 20`, FLUX.2 Klein (`hextile.edit.flux2klein`) restyles boldly at 0.70, SD
2.1 (`hextile.edit.sd21`) gives painterly brushwork finish, and SD 1.5
(`hextile.edit.sd15`) loud line work. SD 3.5 is for crisp, hard-edged finishing.

## Settings

`"pipeline": "sd35"`, `"diffusion": {"model": "sd35-medium", "num_inference_steps": 32,
"guidance_scale": 10, "strength": ...}`. The phase 3 grid used seed 4242, 32
steps for Medium and Large, 4 steps and guidance 1 for Large Turbo, Post
Process effects off and Style lock 0. The 12-tile template is `Dodecahedron` /
`tpl_4BC9D3DN`; change `template` and `template_id` together (`tile-pass`).

## Strength by tiles

All measured renders: seed 4242, Post Process off, lock 0.

| Render | Model | Tiles | Strength | Guidance | What it did |
|---|---|---|---|---|---|
| `vzj2ydtb` | `sd35-medium` | 12 | 0.60 | 5 | layout kept, but edges went soft and airbrushed: mushy; 32 steps, 193 s |
| `xg3thb98` | `sd35-medium` | 12 | 0.75 | 5 | rewrites much of the picture (arches in the sky, a house, new blocks) and still soft; 32 steps, 171 s |
| `drp4hs8e` | `sd35-medium` | 12 | 0.66 | 10 | crisp, harder facet edges, more contrast, halftone dots readable; layout kept with small additions; 32 steps, 157 s |
| `5pzb6dc9` | `sd35-medium` | 12 | 0.66 | 10 | T3 settings + `blur_radius` 400: almost the same picture, 191 s |
| `racp4b68` | `sd35-large` | 12 | 0.66 | 10 | richest detail, but invents more (red domes, sculptures, faint giant arcs in the sky); 32 steps, 351 s |
| `311nefvq` | `sd35-large-turbo` | 12 | 0.66 | 1 | clean, crisp flat shapes, layout kept, fewer inventions, less fine texture; 4 steps, 146 s |

Medium at 0.60 / guidance 5 looked soft, and 0.75 / guidance 5 rewrote much of
the scene. The tested crisp finish was 0.66 / guidance 10. Use those pairs as
starting points for the intended effect. Every pass has a different effect, so
choose by what the person wants (dreamy or detail, finish or rewrite), not one
setting for all.

## Recipes

- **Crisp finishing pass:** 12 tiles at 0.66, guidance 10, 32 steps,
  `sd35-medium` (`drp4hs8e`). Choose it when the picture already has a style and
  wants harder edges, contrast and readable print texture.
- **Richer detail:** 12 tiles at 0.66, guidance 10, 32 steps, `sd35-large`
  (`racp4b68`). Choose it when detail matters more than keeping every shape;
  take strength down a step for a finish.
- **Flat graphic on a budget:** 12 tiles at 0.66, 4 steps, guidance 1,
  `sd35-large-turbo` (`311nefvq`). Choose it for flat graphic styles; it is the
  cheap way to Large's look.
- **Deliberate dreamy pass:** 12 tiles at 0.60, guidance 5, `sd35-medium`
  (`vzj2ydtb`). Choose it only when a soft, airbrushed look is the goal, not for
  detail.
- **Poster finish:** T3 plus `levels` 0.04-0.96 and `film_grain` 0.08 size 1
  (`0cmzwste`). Choose it for firmer poster contrast and print grain.

## Prompts

- Style Prompts lead and are heard in every direction. The grid used "Russian
  constructivist graphic design", "bold flat shapes, hard diagonal edges" and
  "red, black and cream palette with halftone texture".
- Directional prompts work: global "alien desert at dusk", sky "plain pale grey
  sky", ground "flat cream and red desert floor".
- Keep the prompt small and specific; this grid had no negative-prompt trial
  recorded.
- A wider inpaint mask (`blur_radius` 400) on the T3 settings gave almost the
  same picture (`5pzb6dc9`): it made little difference in the tested SD 3.5
  finish at 0.66. See `technique.tile-blending`.

## Look for

At guidance 5 the signs are soft, airbrushed edges and low contrast: at 0.60 it
looked soft and at 0.75 it rewrote much of the scene. The tested crisp finish
was 0.66 / guidance 10: hard facet edges and readable halftone dots. Compare
small additions against the input: on the grid at 0.66 the layout kept and
gained an arch and distant blocks; with Large at the same strength came red
domes, sculptures and faint giant arcs in the sky. Large Turbo stayed closer to
the layout, with clean flat shapes and less fine texture. Guidance 10 with a
high strength can dissolve a painted pole dot (see Failure signs).

## Style LoRAs

Ten SD 3.5 library LoRAs are installed, including chinese line art, futuristic
bronze, handpainted sketchfab 3D, linear red light, pencil sketch, rustic
whimsy, simple doodle, and anime, photorealistic and realism looks. None was
tested in the phase 3 grid; see the Not yet measured list and `style-loras` for
how to set one in `diffusion.lora` and how its Routing section picks one that matches the prompt.

## Failure signs and the cheapest fix

- **Soft, airbrushed, dreamy edges:** Medium at 0.60 /
  guidance 5 looked soft; the tested crisp finish was 0.66 / guidance 10.
- **The picture rewrites itself (arches in the sky, a new house, new blocks):**
  0.75 / guidance 5 rewrote much of the scene; the tested
  crisp finish was 0.66 / guidance 10. On Large, take strength down a step for
  a finish.
- **Too many invented details (red domes, sculptures, arcs in the sky):** Large
  invents more than Medium at the same strength. Lower the strength, or use
  Medium or Large Turbo.
- **Large is too slow:** it took 351 s against 157 s (2.2x Medium; load about
  100 s, then about 22 s a tile). Large Turbo did 12 tiles in 146 s, mostly
  model load, with fewer inventions.
- **A black dot at a pole:** a 12-tile pass at 0.66 guidance 10 dissolved the
  north black dot on the constructivist upscale to a smudge (severity 3 to 1);
  the south dot stayed as a graphic eye (`drp4hs8e`). For one painted dot that
  needs repair, a targeted Spot is a candidate; Clone Spot remains untested and
  requires the person's yes; see `technique.poles-and-seam`.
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
- **Upscale then pass:** the tested 4× upscale supplied the larger input canvas; the diffusion pass then changed the surface or structure.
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

Read the person's notes for this model first: `model_notes.<pipeline>` in get_agent_preferences, built from what they keep, favourite and reject (`technique.learn-from-kept-renders`). Start from them when the job matches.
