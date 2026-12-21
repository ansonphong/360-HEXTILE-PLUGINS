# hextile.edit.sdxl
kind: tool
synopsis: SDXL Base as a tile-pass model: the steady one. 12 tiles at 0.50 is a light clean-up; 0.75 kept the broad layout on the travel scene; 0.85 rewrites; Style Prompts, negative prompts and style LoRAs work.

## What it is good at

SDXL respects what is there. It rounds and enriches forms, follows directional prompts and keeps
the layout. It is also the model family of two 360 LoRA seeds
(360 Redmond and 360 Panorama), so a seed and its first pass speak the same language.

Reach for it when the composition is right and should survive. Use `sdxl-base-1.0`, not
`sdxl-inpaint-0.1`: on the same scene the Inpaint model came out muddy. Differential diffusion
already blends tile edges, so an inpaint model is not needed for that.

Pick another model when the picture should be redrawn with a bolder line or needs crisp
illustrated detail at many tiles: FLUX.2 Klein (`hextile.edit.flux2klein`) redraws cleanly at 12
tiles 0.70 and adds crisp detail at 72 tiles 0.60 (`jjnkmk7e`), while SDXL's 72-tile finish
barely changed (`s2getarf`). For crisp hard-edged finish use SD 3.5 (`hextile.edit.sd35`); for
quiet painterly surface use SD 2.1 (`hextile.edit.sd21`); for loud line work use SD 1.5
(`hextile.edit.sd15`).

## Settings

`"pipeline": "sdxl"`, `"diffusion": {"model": "sdxl-base-1.0", "num_inference_steps": 24,
"guidance_scale": 7.5, "strength": ...}`. The phase 3 grid used seed 4242, 24 steps, guidance 7.5,
input 6400x3200, output 8192x4096, Style lock 0 and Post Process effects off.

Templates: 12 tiles is `Dodecahedron` / `tpl_4BC9D3DN`; 72 is `Goldberg_GP_2_1_72` /
`tpl_B7JK77R8`; 42 is `Chamfered_Dodecahedron` / `tpl_PS3QNB0N`. Change `template` and
`template_id` together (`tile-pass`).

## Strength by tiles

All grid renders: 24 steps, seed 4242, output 8192x4096, Post Process off, lock 0.

| Render | Tiles | Strength | Guidance | What it did |
|---|---|---|---|---|
| `j9bpy3z5` | 42 | 0.50 | 7.5 | almost identical to the input: a very light clean-up (Phong: 0.5 barely changes); 230 s |
| `d1kp4fse` | 12 | 0.75 | 7.5 | saved template: bolder flat shapes, new small details (deck chairs, figures), layout kept; 70 s |
| `gjhd3qfd` | 12 | 0.75 | 7.5 | overlap 0.10, fov_margin 20: layout close to S2, smoother water, a few zenith cuts; 64 s |
| `yhygnv8j` | 12 | 0.75 | 7.5 | overlap 0.15, fov_margin 25: cleaner joins but repainted a different picture (buildings redrawn, new bird); 67 s |
| `za8dt2wa` | 12 | 0.70 | 7.5 | overlap 0.10, fov_margin 20, papercut LoRA 0.8: best SDXL result, layered cut-paper depth; 111 s |
| `ey5fwjn4` | 12 | 0.85 | 7.5 | overlap 0.15, fov_margin 25: rewrites, a whole second town painted into the sky; 68 s |
| `s2getarf` | 72 | 0.35 | 7.5 | on S4: hardly changed, a little crisper paper texture, one small figure cleaned; 293 s |
| `yx04ygcn` | 12 | 0.65 | 7.5 | overlap 0.10, fov_margin 20, ukiyo-e LoRA 0.8: strongest woodblock character, invented a ribbon arch; 150 s |
| `d5hvswb3` | 20 (512 px) | 0.60 | 7.5 | quick-scout, dense-jungle LoRA 0.8 picked by Routing: swamped, tentacle vines over the whole sphere, place lost; 128 s |
| `jxe2bjn7` | 20 (512 px) | 0.60 | 7.5 | same with dense-jungle LoRA 0.5: readable jungle (horizon, ferns, mossy ground), some swirls left from the small tiles; 145 s |

## Recipes

- **Light clean-up:** 42 tiles at 0.50 (`j9bpy3z5`) was a light clean-up. An earlier 12-tile
  run at 0.50 was also a light clean-up. Choose it when the picture is right and only needs a
  gentle tidy; expect little change.
- **Deepen, layout kept:** 12 tiles at 0.75 with the saved template (`d1kp4fse`) or `overlap:
  0.10, fov_margin: 20` (`gjhd3qfd`). On the travel scene this kept the broad layout; the wider
  framing and a strong LoRA can change subjects even within this strength band. Choose it when
  the composition must survive and the style already fits.
- **Cut-paper restyle:** 12 tiles at 0.70, `overlap: 0.10, fov_margin: 20`, papercut-sdxl LoRA
  0.8 with "papercut" first (`za8dt2wa`). Choose it when the picture already leans papercut; leave
  its paper texture unfinished.
- **Woodblock restyle:** 12 tiles at 0.65, `overlap: 0.10, fov_margin: 20`,
  civitai-ukiyoe-art-sdxl 0.8 with "Ukiyo-e Art" first (`yx04ygcn`). Choose it for carved
  woodblock character. If the woodblock LoRA invents subjects, try lowering pass strength to
  0.55 or LoRA strength to 0.6 and compare.
- **Finishing detail pass:** 72 tiles at 0.35 on the 12-tile result, same styles and LoRA
  (`s2getarf`). Choose it only when fine detail matters: it took 293 s for a slight gain.

## Prompts

- Style Prompts lead the prompt and are heard in every direction. They are the control that matters most.
- Directional prompts work: the grid used sky (pitch -90) "open sky, flat cream clouds" and ground
  (pitch 90) "calm turquoise water, reflections", with global "bright Mediterranean afternoon light".
- The negative prompt works. Name what keeps appearing, for example "text, letters, border, photograph, blurry".
- Style lock hardly showed here: on a picture already in its style, 0 and 0.5 looked nearly the same;
  on a new style 0.25 added nothing and cost a house. Start at 0. The builtin `painters-pass` sets
  0.25, so send `"lock_strength": 0` yourself.
- Words that name an object or a setting are painted literally (a "poster" drew a paper border; a
  "folding screen" drew panel lines). Name the look, not the object it hangs on.

## Look for

A straight cut where a large flat shape (a sun, a moon, a roof) crosses from one tile to the next:
at 12 tiles the tiles are big and the cut is long. Consider one Spot covering the cut as an option to try. Count lighthouses,
windows and figures against the input; small additions are normal at 0.60 to 0.75. At 0.75 the
ground prompt turned a bay at the nadir into a swimming pool, and the zenith became a busy leaf
collage with a few straight cuts. At 0.85 a whole second town appeared in the sky.

## Style LoRAs

The SDXL library includes (for example ntc sliders for oil, watercolor, heavy inking, cel-shaded
and low poly; civitai-watercolor; midnight-gouache; ukiyoe-art; graphic-novel; papercut; cloudify;
better-landscapes; detail-tweaker-xl; film photography). Two SDXL LoRAs were tested here:

- **papercut-sdxl at 0.8** (trigger "papercut" first), 12 tiles at 0.70, `overlap: 0.10, fov_margin: 20`:
  the best SDXL result; layered cut-paper depth, cleaner shapes, palette and layout kept. Its
  paper texture and soft shadows are the finish; grain or grading would fight them.
- **civitai-ukiyoe-art-sdxl at 0.8** (trigger "Ukiyo-e Art" first), 12 tiles at 0.65, `overlap:
  0.10, fov_margin: 20`: strongest woodblock character, carved wave crests, patterned textile,
  pine trees and a red seal stamp. It also invented a large patterned ribbon arch across the
  foreground: at 0.65 the LoRA pushes subjects. If the woodblock LoRA invents subjects, try
  lowering pass strength to 0.55 or LoRA strength to 0.6 and compare.
- **civitai-dense-jungle-sdxl** (trigger "dense jungle 3nv1r0nm3nt"), on 20 small 512 px tiles at 0.60:
  0.8 swamped the picture with vines (`d5hvswb3`); 0.5 kept a readable jungle (`jxe2bjn7`). Small
  tiles let a subject LoRA repaint every tile as its subject; use 12 tiles or a lower LoRA strength.

Set LoRAs per pass in `diffusion.lora`; see `style-loras`, whose Routing section picks a library LoRA that matches the prompt (40 SDXL LoRAs in the library).

## Failure signs and the cheapest fix

- **The picture barely changed:** 0.50 is a clean-up, not a restyle. Raise the
  strength; on the travel scene 12 tiles at 0.75 kept the broad layout with the
  saved template or `overlap: 0.10, fov_margin: 20`.
- **A second town, extra buildings or new structures appear:** strength is too
  high for 12 tiles (0.85 rewrites). On the travel scene, 12 tiles at 0.75 kept
  the broad layout with the saved template or `overlap: 0.10, fov_margin: 20`.
  The wider framing and a strong LoRA can change subjects even within this
  strength band.
- **Small buildings, figures or windows melted or redrawn:** when a local
  defect matters at the intended viewing size, inspect it and consider one Spot
  covering the affected area. Frame the subject and some surroundings. Adjust
  framing, strength and variation count to the scene and budget. Keep a result
  only if it improves the area (`spot`).
- **A straight tile cut in flat sky or at the zenith:** preview the masks with
  `preview_template_masks` and see `technique.tile-blending`. On the stock
  Dodecahedron the saved masks already touch the tile edge on 4 tiles
  (`edge_max` 0.051); overlap 0.10 or `blend_blur_radius` 90 alone made all 12
  touch. Adding `fov_margin` 20-25 cleared every tile. `overlap: 0.10, fov_margin: 20`
  kept the layout closer to the original; `overlap: 0.15, fov_margin: 25` joined
  cleaner but repainted a different picture (buildings redrawn, a new bird).
- **A LoRA invents a subject or takes over:** if the woodblock LoRA invents
  subjects, try lowering pass strength to 0.55 or LoRA strength to 0.6 and
  compare; both are untested.
- **Muddy output:** check the model is `sdxl-base-1.0`, not the Inpaint model.
- **Post Process effects changed the colour unexpectedly:** send
  `"post_process": {"enabled": false}` to judge diffusion alone. Temperature
  below 6500 cools; above 6500 warms.

## Cost

On an RTX 4090, 12 tiles at 6400x3200 took 64 to 70 s on the grid (111 s with
the papercut LoRA load, 150 s for the ukiyo-e LoRA run), about 64 to 77 s in
earlier runs. On the grid (6400x3200 input, 8192x4096 output), the 42-tile
0.50 run took 230 s with a VRAM peak near 24 GB; 72 tiles took 293 s.

For a smaller card, prefer 12 tiles and a smaller output size: the 42-tile run
filled most of a 24 GB card. How much smaller cards save was not measured.

## Not yet measured

- SDXL Base at 72 tiles above 0.45.
- The 0.65 to 0.75 band on more than this grid scene; 0.55 and 0.60 restyles
  were not re-run on the grid.
- The papercut and ukiyo-e LoRAs at lowered strengths (pass 0.55, LoRA 0.6) to
  confirm the layout-saving fix.
- Most of the SDXL library LoRAs; only papercut and ukiyo-e were tested. Check `list_installed_models` for this machine's inventory.
- Tile seams at full size for 12-tile runs; checks were at reduced size.
- Peak memory for 12-tile runs and for cards smaller than 24 GB.
- A Post Process finish on SDXL itself (F1-F4 were measured on other models).

## Combines with

- **360 seed to pass:** SDXL is the family of 360 Redmond (default, trigger
  "360", 1600x800, style and subject together, flat scroll-like geometry) and
  360 Panorama (trigger "equirectangular 360", true camera geometry, ignores
  style). Seed, upscale, then pass; `hextile.lora360` covers seeds.
- **Upscale then pass:** the grid fed a 4x upscale, 1600x800 to 6400x3200 in
  12.4 s, then wrote 8192x4096. The tested 4× upscale supplied the larger input
  canvas; the diffusion pass then changed the surface or structure.
- **Pass then pass (S4 to S5):** `s2getarf` on `za8dt2wa` (finishing recipe).
- **Tile pass then Spot detail sweep:** for melted small pieces or one wrong
  place; see `spot` and `technique.multipass`.
- **Tile pass then Post Process effects:** F1-F4 were tested on other models
  (see the other model cards); on SDXL the papercut result was left unfinished
  on purpose.
- **By hand:** run the first pass through `run_workflow` with its tile template
  and overrides, then feed the `output_path` into the next pass; for two passes
  in one run, give the `passes` list each pass's own diffusion strength and
  `hextile.template_overrides`. `technique.multipass` is the card for chains.

## Worked example

**S4 `za8dt2wa`** on the upscaled 4x Redmond travel picture (`h45mgv0n`,
6400x3200): pipeline sdxl, model sdxl-base-1.0, 24 steps, guidance 7.5, seed
4242, 12 tiles, strength 0.70, `template_overrides` overlap 0.10 and fov_margin
20, LoRA papercut-sdxl at 0.8 with trigger "papercut" as the first Style
Prompt, styles "mid-century travel illustration", "flat screenprinted shapes,
crisp geometric silhouettes", "teal, mustard, coral and off-white palette",
"subtle paper grain", global "bright Mediterranean afternoon light", negative
"text, letters, border, photograph, blurry", sky "open sky, flat cream clouds",
ground "calm turquoise water, reflections", Post Process off, lock 0, output
8192x4096. 111 s. Look: the best SDXL result so far, with layered cut-paper
depth, cleaner shapes, palette and layout kept and a clean sky.

Read the person's notes for this model first: `model_notes.<pipeline>` in get_agent_preferences, built from what they keep, favourite and reject (`technique.learn-from-kept-renders`). Start from them when the job matches.
