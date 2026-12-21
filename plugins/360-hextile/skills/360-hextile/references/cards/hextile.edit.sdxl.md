# hextile.edit.sdxl
kind: model
synopsis: SDXL Base as a tile-pass model: the steady one. 12 tiles at 0.50 is a light clean-up, 0.65 to 0.75 restyles and keeps the layout, 0.85 rewrites; Style Prompts, negative prompts and style LoRAs work.

## What it is good at

SDXL respects what is there. It rounds and enriches forms, follows directional prompts and keeps
mountains, rivers and horizon where they were. It is also the model family of two 360 LoRA seeds
(360 Redmond and 360 Panorama), so a seed and its first pass speak the same language.

Reach for it when the composition is right and should survive. Reach for FLUX.2 Klein
(`hextile.edit.flux2klein`) when the picture should be redrawn with a bolder line. Use
`sdxl-base-1.0`, not `sdxl-inpaint-0.1`: on the same scene the Inpaint model came out muddy.
Differential diffusion already blends tile edges, so an inpaint model is not needed for that.

## Settings

`"pipeline": "sdxl"`, `"diffusion": {"model": "sdxl-base-1.0", "num_inference_steps": 24,
"guidance_scale": 7.5, "strength": ...}`. The phase 3 grid used seed 4242, 24 steps, guidance 7.5,
input 6400x3200, output 8192x4096, Style lock 0 and Post Process effects off to judge diffusion alone.

Templates: 12 tiles is `Dodecahedron` / `tpl_4BC9D3DN`; 72 is `Goldberg_GP_2_1_72` /
`tpl_B7JK77R8`; 42 is `Chamfered_Dodecahedron` / `tpl_PS3QNB0N`. Change `template` and
`template_id` together (`tile-pass`).

On 12 tiles the strength band is:

| Job | Tiles | Strength | What it did |
|---|---|---|---|
| Light clean-up | 12 | 0.50 | almost identical to the input; a very light clean-up (Phong: 0.5 barely changes) |
| Real change, layout kept | 12 | 0.65 to 0.75 | bold shapes, new small details, same layout and style |
| Rewrite | 12 | 0.85 | paints a new structure into the picture; too much for 12 tiles |
| Smooth | 72 | 0.30 | softer than the input |
| Finishing touch | 72 | 0.35 | little change: crisper texture, a small figure cleaned |

At 72 tiles and 0.45 on an earlier coast picture, detail was gained but small buildings and figures
were redrawn; at 0.30 the picture mostly softened.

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
at 12 tiles the tiles are big and the cut is long. A Spot across it fixes that. Count lighthouses,
windows and figures against the input; small additions are normal at 0.60 to 0.75 (birds, deck
chairs, figures, a faint pagoda). On the grid at 0.75 the ground prompt turned a bay at the nadir
into a swimming pool with a painted polygon mosaic, and the zenith became a busy leaf collage with
a few straight cuts. At 0.85 a whole second town appeared painted into the sky.

## Style LoRAs

40 SDXL library LoRAs are installed (for example ntc sliders for oil, watercolor, heavy inking,
cel-shaded and low poly; civitai-watercolor; midnight-gouache; ukiyoe-art; graphic-novel; papercut;
cloudify; better-landscapes; detail-tweaker-xl; film photography). Two were tested on the grid:

- **papercut-sdxl at 0.8** (trigger "papercut" as the first Style Prompt), 12
  tiles at 0.70, overlap 0.10, fov 20: the best SDXL result. Layered cut-paper
  depth, cleaner shapes, palette and layout kept, sky clean. The LoRA fits a
  look the picture already had. Its paper texture and soft shadows are the
  finish; grain or grading would fight them, so leave this one unfinished on
  purpose.
- **civitai-ukiyoe-art-sdxl at 0.8** (trigger "Ukiyo-e Art" first), 12 tiles at
  0.65, overlap 0.10, fov 20: the strongest woodblock character of all, with
  carved wave crests, patterned textile, pine trees and a red seal stamp. It
  also invented a large patterned ribbon arch (a koi or dragon body) across the
  foreground: at 0.65 the LoRA pushes subjects. Drop the pass to 0.55 or the
  LoRA to 0.6 to keep the layout.

Set LoRAs per pass in `diffusion.lora`; see `style-loras`.

## Failure signs and the cheapest fix

- **The picture barely changed:** 0.50 is a clean-up, not a restyle. Raise the
  strength toward 0.65 to 0.75.
- **A second town, extra buildings or new structures appear:** strength is too
  high for 12 tiles (0.85 rewrites). Lower it to 0.65 to 0.75.
- **Small buildings, figures or windows melted or redrawn:** repair one place
  with a Spot detail sweep (`spot`): fov 30-45, strength 0.5-0.6, the object
  named first and the same Style Prompts after it, 2 variations to choose from.
- **A straight tile cut in flat sky or at the zenith:** preview the masks with
  `preview_template_masks` and see `technique.tile-blending`. On the stock
  Dodecahedron the saved masks already touch the tile edge on 4 tiles
  (`edge_max` 0.051); overlap 0.10 or `blend_blur_radius` 90 alone made all 12
  touch. Adding `fov_margin` 20-25 cleared every tile. overlap 0.10 / fov 20 kept
  the layout closer to the original; overlap 0.15 / fov 25 joined cleaner but
  repainted a different picture (buildings redrawn, a new bird).
- **A LoRA invents a subject or takes over:** lower the LoRA strength first
  (0.8 to 0.6), then the pass strength.
- **Muddy output:** check the model is `sdxl-base-1.0`, not the Inpaint model.
- **Post Process effects changed the colour unexpectedly:** they run after
  diffusion in the same pass and change tone; send
  `"post_process": {"enabled": false}` to judge diffusion alone. Temperature
  below 6500 cools the picture; to warm it, go above 6500.

## Cost

On an RTX 4090, 12 tiles at 6400x3200 took 64 to 70 s on the grid (111 s with
the papercut LoRA load, 150 s for the ukiyo-e LoRA run); earlier 12-tile runs
were about 64 to 77 s, longer when other work shared the card. On the grid
(6400x3200 input, 8192x4096 output), the 42-tile 0.50 run took 230 s with a
VRAM peak near 24 GB; 72 tiles took 293 s. Earlier 72-tile runs were 233 to
340 s.

For a smaller card, prefer 12 tiles and a smaller output size: the 42-tile run
filled most of a 24 GB card. How much smaller cards save was not measured.

## Not yet measured

- SDXL Base at 72 tiles above 0.45.
- The 0.65 to 0.75 band on more than this grid scene; 0.55 and 0.60 restyles
  were not re-run on the grid.
- The papercut and ukiyo-e LoRAs at lowered strengths (pass 0.55, LoRA 0.6) to
  confirm the layout-saving fix.
- Most of the 40 installed SDXL LoRAs; only papercut and ukiyo-e were tested.
- Tile seams at full size for 12-tile runs; checks were at reduced size.
- Peak memory for 12-tile runs and for cards smaller than 24 GB.
- A Post Process finish on SDXL itself (F1-F4 were measured on other models).

## Combines with

- **360 seed to pass:** SDXL is the family of 360 Redmond (default, trigger
  "360", 1600x800, style and subject together, flat scroll-like geometry) and
  360 Panorama (trigger "equirectangular 360", true camera geometry, ignores
  style). Seed, upscale, then pass; `hextile.lora360` covers seeds.
- **Upscale then pass:** the grid fed a 4x upscale, 1600x800 to 6400x3200 in
  12.4 s, then wrote 8192x4096. Upscale adds no detail; the tile pass does.
- **Pass then pass (S4 to S5):** 12 tiles at 0.70 with the papercut LoRA, then
  72 tiles at 0.35 with the same styles and LoRA on the saved 72 tile template.
  It hardly changed the picture: a little crisper paper texture, one small
  figure cleaned. On SDXL a 72-tile finish at 0.35 is worth its 5 minutes only
  when fine detail matters.
- **Tile pass then Spot detail sweep:** for melted small pieces or one wrong
  place; see `spot` and `technique.multipass`.
- **Tile pass then Post Process effects:** F1-F4 were tested on other models
  (see the worked examples in the other model cards); on SDXL the papercut
  result was left unfinished on purpose.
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

Read the person's saved notes for this model first (get_agent_preferences); they outrank this card.
