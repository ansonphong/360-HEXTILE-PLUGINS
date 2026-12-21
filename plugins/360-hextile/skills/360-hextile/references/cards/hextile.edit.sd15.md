# hextile.edit.sd15
kind: tool
synopsis: Stable Diffusion 1.5 as a style pass: 512 px tiles, 12 tiles at 0.55, 40 steps, guidance 10. Its strength is loud stylization through Style Prompts and style LoRAs from about 0.5; name what belongs in empty directions.

## What it is good at

SD 1.5 is the model for loud line work and strong graphic stylization: Art Nouveau whiplash
lines, woodblock crests, bold illustration. It is fast and it follows a style LoRA strongly. It is
not the model for quiet finishes or for small subjects: small towns and buildings turn into
smears or ornament, and it can invent a figure in an empty direction.

Reach for SD 1.5 when the person wants bold linework, regardless of whether the seed came from
LatentLabs360.

Pick another model when a quiet finish is wanted: SD 2.1 (`hextile.edit.sd21`) with a soft style
LoRA beats SD 1.5 for a quiet finish. When small subjects or clean buildings must survive, or a
bold restyle and detail pass are needed, use SDXL (`hextile.edit.sdxl`) or FLUX.2 Klein
(`hextile.edit.flux2klein`); for a clean known-style restyle Z-Image (`hextile.edit.zimage`); for
crisp hard-edged finish SD 3.5 (`hextile.edit.sd35`).

## Settings

`"pipeline": "sd15"`, `"diffusion": {"model": "sd15-base", "num_inference_steps": 40,
"guidance_scale": 10, "strength": 0.55}` with 512 px tiles. The phase 3 grid used 12 tiles
(Dodecahedron, `tpl_4BC9D3DN`), 12 tiles at 0.55, seed unrecorded, Post Process effects off and
Style lock 0.

Start from saved values and preview the masks when a join is visible. `blur_radius: 400` helped
SD 1.5's sky at 0.55, SD 2.1's pastel village at 0.55, and Z-Image's invented figure and cloud
faces at 0.45. It made little difference in the tested SD 3.5 finish at 0.66. Preview overlap and
`fov_margin` together. Compare the content too. See `technique.tile-blending` and
`preview_template_masks`.

## Strength by tiles

All measured renders: 512 px tiles, 12 tiles unless noted, 40 steps, guidance 10, Post Process
off, lock 0.

| Render | Tiles | Strength | Guidance | What it did |
|---|---|---|---|---|
| `e4aczkee` | 12 | 0.55 | 10 | Art Nouveau on 4096x2048 upscale: strong whiplash line, palette held; a Mucha woman at the zenith; 44 s |
| `fe2ty0vc` | 12 | 0.55 | 10 | L1 + sky/ground tile prompts: woman gone, only an abstract swirl overhead; 51 s |
| `mta6v89g` | 12 | 0.55 | 10 | ukiyo-e LoRA 0.8 on ukiyo-e upscale: overcooked collage, grainy halftone, cartoon figures, eye at zenith; 73 s |
| `cwntn9z3` | 12 | 0.55 | 10 | ukiyo-e LoRA 0.5: coherent woodblock bay, peaks, boats, Great-Wave crests; zenith kept a dark fanged knot; 51 s |
| `g4pvenyz` | 12 | 0.55 | 10 | L2 + blur_radius 20: hard straight cut through sky + new flying figure; 45 s |
| `b7aee7yq` | 12 | 0.55 | 10 | L2 + blur_radius 400: cleanest, one continuous sky, village back; 33 s |
| `2mg14pna` | 12 then 72 | 0.55 then 0.30 | 10 | two-pass run: 72-tile second pass turned houses into ornament, added a scaly dome; 148 s |

Blend sweep on L2 settings (12 tiles, 0.55): in this sweep, changing `blend_blur_radius`
(`vsy1b2g9`, `c8em2d80`) or `blend_clip` 0.35 (`d0wd829f`) had little visible effect at overlap
0.05. `overlap_opacity` 0.6 (`k5p5kcs0`) did change the sky (no dark band, more flowing lines).

## Recipes

- **Bold style pass:** 12 tiles at 0.55, 40 steps, guidance 10, 512 px tiles, strong Style
  Prompts plus directional prompts naming what belongs there (`fe2ty0vc`). Choose it when the
  person wants bold linework.
- **Style LoRA pass:** 12 tiles at 0.55 with `civitai-ukiyoe-japanese-sd15` at 0.5 and trigger
  `ukiyoeStyleX` first (`cwntn9z3`). Choose it for woodblock character; start around LoRA 0.5,
  since 0.8 overdrives (`mta6v89g`).
- **Clean sky on a strong restyle:** the tested pass with `blur_radius` 400 (`b7aee7yq`).
  Choose it when a tile edge cuts a hard straight line through the sky.

## Prompts

- Style Prompts carry the style; use strong, specific style words and the same ones through every pass.
- On the Art Nouveau valley, naming empty sky and lake water in their directions removed the
  invented zenith figure. Name what belongs in that direction on the current image.
- The LatentLabs seed takes its style words in the seed prompt; carry those same words on as Style Prompts.

## Look for

At the poles first for invented figures: a person, a face, an eye or a dark knot straight up. On
the grid the zenith grew a Mucha woman until the sky prompt stopped it; on the ukiyo-e pass the
zenith kept a dark fanged knot that came from the seed's black star-shaped sky, not from the LoRA.
Check small built things (houses, roofs) around the horizon: SD 1.5 at 0.55 can smear them or
turn them into ornament. In a strong style pass look at the sky for a straight cut along a tile
edge, and at the overall line weight: if it becomes a crowded collage with grain and cartoon
figures, the LoRA is too strong.

## Style LoRAs

The SD 1.5 library includes 1990s fantasy oil (kpartstyle), cosmic landscapes, gouache scenery
(lkfengjing), greenaway victorian, linocut, ukiyoe, ghibli, pixel art, futuristicscape,
add-more-details, epi-noiseoffset (contrast) and an ink look filed in the SD 1.5 folder. One
SD 1.5 LoRA was tested here. Check `list_installed_models` for this machine's inventory.

Tested: `civitai-ukiyoe-japanese-sd15`, trigger `ukiyoeStyleX` as the first Style Prompt.

- At **0.8** with pass strength 0.55 (`mta6v89g`): overcooked, a crowded collage with grainy
  halftone, cartoon figures and an eye at the zenith.
- At **0.5** (`cwntn9z3`): coherent woodblock bay with peaked mountains, boats, Great-Wave
  crests and a pine. The best SD 1.5 LoRA setting here.

Rule found: SD 1.5 style LoRAs start around 0.5 on a tile pass; 0.8 overdrives at 0.55 strength.
See `style-loras` for `diffusion.lora`, and its Routing section for picking one that matches the prompt.

## Failure signs and the cheapest fix

- **A figure, face or eye appears at the zenith or in empty sky:** name what belongs in that
  direction on the current image (on the Art Nouveau valley, naming empty sky and lake water
  removed the invented zenith figure); then a Spot if anything remains.
- **A dark knot at a pole:** if it comes from the seed's own black star shape, it is not a LoRA
  step. For one painted dot that needs repair, a targeted Spot is a candidate; T3 `drp4hs8e`
  softened the dot when a whole-sphere pass was useful; Clone Spot remains untested and requires
  the person's yes. See `technique.poles-and-seam`.
- **A hard straight cut through the sky on a strong pass:** a narrow inpaint mask caused it
  (`blur_radius` 20, `g4pvenyz`). Widen `blur_radius` to 400 (`b7aee7yq`); the sky became one
  continuous field and the village came back on the shore.
- **Blend settings have no visible effect:** in this sweep, changing `blend_blur_radius` or
  `blend_clip` had little visible effect at overlap 0.05. `overlap_opacity` did change the sky
  (a content change, not a seam fix).
- **The picture is a crowded collage or grainy:** on the tested ukiyo-e LoRA, lowering LoRA
  strength from 0.8 to 0.5 made the composition more coherent (`cwntn9z3`). Check the LoRA
  strength first before lowering the pass strength.
- **A 72-tile second pass turns houses into ornament and adds a scaly dome:** keep SD 1.5 second
  passes at 12 tiles or use Spot work (`spot`).
- **Small buildings melted after a 0.55 pass:** when a local defect matters at the intended
  viewing size, inspect it and consider one Spot covering the affected area. Frame the subject
  and some surroundings. Adjust framing, strength and variation count to the scene and budget.
  Keep a result only if it improves the area. No SD 1.5 Spot has been measured yet.
- **Post Process effects:** send `"post_process": {"enabled": false}` to judge diffusion alone.
  Temperature below 6500 cools; above 6500 warms.

## Cost

On the RTX 4090, 12 tiles of 512 px, 40 steps, guidance 10:

- On the 4096x2048 Art Nouveau upscale (`9xp2xstx`): L1 44 s; L2 51 s; Dynamic Templates sweep
  on L2 settings: 33 to 45 s for 12 tiles; L5 two passes (12 then 72 tiles): 148 s. The 4x
  upscale before the passes: 6 s.
- On the 6400x3200 ukiyo-e upscale (`5rqhtt34`): L3 with the ukiyo-e LoRA 0.8: 73 s; L4 with
  LoRA 0.5: 51 s.

Card memory on a smaller GPU was not measured; use 512 px tiles, 12 at a time.

## Not yet measured

- Card memory, and any run on a card smaller than 24 GB.
- Style LoRAs besides the ukiyo-e LoRA. Check `list_installed_models` for this machine's inventory.
- Guidance values other than 10, steps other than 40, and strengths other than 0.55 (plus one
  0.30 second pass).
- 42, 72 or 92 tile templates as a single pass; 72 was only tried as the second pass of L5.
- Dynamic Templates on a light pass; the sweep here was one strong restyle.
- A Spot pass on SD 1.5 itself and a Post Process finish on SD 1.5.

## Combines with

- **LatentLabs360 seed, upscale, SD 1.5 style pass:** LatentLabs360 generates a 1024×512 seed
  and needs no trigger. The library records strength 1.0. `generate_seed` has no strength field.
  It is fast and strong at bold graphic looks, weak at small subjects (it drops villages and
  towns and makes them pattern). The tested path is a LatentLabs seed, a 4x upscale (`9xp2xstx`,
  4096x2048, 6 s) and then an SD 1.5 style pass.
- **Upscale then pass:** the grid's L1 and L2 ran on the upscaled A4 Art Nouveau seed; L3 and L4
  ran on the upscaled D1 ukiyo-e seed (`5rqhtt34`, 6400x3200). The tested 4× upscale supplied
  the larger input canvas; the diffusion pass then changed the surface or structure.
- **Two-pass chain in one run (tested, then avoided):** L5 `2mg14pna` used per-pass
  `hextile.template_overrides` and `diffusion.strength` in one `run_workflow`; 72 tiles at 0.30
  turned houses into ornament and added a scaly dome. Keep a second pass at 12 tiles or use Spot
  work. `technique.multipass` is the card for chains.
- **Tile pass then Spot detail sweep:** `spot`; not yet run on SD 1.5 itself.
- **Tile pass then Post Process effects:** F1-F4 were measured on other models (F2 on SD 3.5, F3
  on SD 2.1, F4 on Z-Image, F1 on Klein); none on SD 1.5. `post-process` lists the effects.
- **By hand:** use `run_workflow` with a `passes` list and each pass's own strength and
  `hextile.template_overrides`. Inspect `template_settings` during validation and confirm each
  pass's applied values with `get_render_config` after the run.
  `apply_config_delta` writes to the document open in the studio, so prefer `passes` for an
  agent-safe two-setting run.

## Worked example

**L2 `fe2ty0vc`** on the upscaled LatentLabs Art Nouveau seed (`9xp2xstx`,
4096x2048): pipeline sd15, model sd15-base, 512 px tiles, 12 tiles
(Dodecahedron), strength 0.55, 40 steps, guidance 10, Art Nouveau style words,
sky prompt "plain swirling clouds, empty sky", ground prompt "rippling lake
water", saved template values (`blur_radius` 148, `blend_blur_radius` 45,
`overlap` 0.05), 51 s. Look: strong whiplash line work over every surface,
palette held; the Mucha woman from L1 was gone and only an abstract swirl stood
overhead.

**L4 `cwntn9z3`** on the upscaled Redmond ukiyo-e seed (`5rqhtt34`): same
pipeline, 512 px tiles, 12 tiles, 0.55, 40 steps, guidance 10,
`civitai-ukiyoe-japanese-sd15` at 0.5 with `ukiyoeStyleX` first, 51 s. Look: a
coherent woodblock bay with peaks, boats, Great-Wave crests and a pine; the
zenith kept the seed's dark fanged knot.

Read the person's notes for this model first: `model_notes.<pipeline>` in get_agent_preferences, built from what they keep, favourite and reject (`technique.learn-from-kept-renders`). Start from them when the job matches.
