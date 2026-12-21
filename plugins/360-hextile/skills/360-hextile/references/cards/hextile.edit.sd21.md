# hextile.edit.sd21
kind: model
synopsis: Stable Diffusion 2.1 as a style finishing pass: many tiles at 0.45 to 0.65 over a picture already in the style. 512 and 768 px tiles are both full options; why middle strength gives patchy tiles on a photo-like picture.

## What it is good at

SD 2.1 is an old model and a weak one for inventing scenes or drawing clean objects. It is very
good at surface: brushwork, colour and flow. So it earns its place last, when the composition is
settled and the picture wants a richer hand.

It reads about 77 tokens and drops the rest, so keep Style Prompts short and directional prompts
shorter. Negative prompts work strongly. Style words by medium and handling do more than artist
names. Its tiles are 768 px or 512 px and suit many small tiles: 42, 72 or 92.

## Settings

`"pipeline": "sd21"`, `"diffusion": {"model": "sd21-base-768", "num_inference_steps": 36,
"guidance_scale": 9, "strength": ...}`. Also `sd21-base-512`: set the hextile tile input and output
width and height to match the tile size (768 or 512). The grids used seed 4242, Post Process
effects off and Style lock 0.

Templates: 42 is `Chamfered_Dodecahedron` / `tpl_PS3QNB0N`; 72 is `Goldberg_GP_2_1_72` /
`tpl_B7JK77R8`; 92 is `Goldberg_GP_3_0` / `tpl_0CQXTF6V`. 512 px tiles for smaller graphics
cards (less memory, faster); 768 px tiles for detail. Side by side on the same scene, 512 was not
a lesser option: it was faster and more graphic, with more small invention, while 768 gave finer
texture inside shapes.

Over a picture already in the style, 72 tiles:

- **0.45**: same shapes, deeper colour, softer and smoother surfaces.
- **0.55**: the grid setting: style deepens everywhere and the layout holds.
- **0.65**: lines turn into flowing strokes, clouds and ground are repainted, the layout still holds;
  the person kept this one as a favourite.
- On three earlier worlds at 0.55, ink gained fine needles and dry strokes, cut paper gained layers
  and kept layout better than 12 tiles of Klein or SDXL, and a night photograph held its light but
  grew grassy branches and a dark blue shape in the mist: the weakest of the three. Prefer it for
  made things, not photographs.

Guidance 16 instead of 9 gave the same ink picture with slightly harder lines, so it is a small
seasoning, not the way to more style.

## Prompts

- Style Prompts lead and are heard in every direction; the grid used "ukiyo-e woodblock print",
  "flat colour, bold outlines", "indigo, cream and vermilion palette", global "calm evening", sky
  "plain dark evening sky" and ground "curling waves".
- Negative prompts work strongly. When clouds are big and plain, "face, people" in the negative is
  the cheap guard against faces.
- Words by medium and handling do more than artist names. Keep them short: the model drops tokens
  past about 77.
- Run the same Style Prompts, word for word, on the style pass and the SD 2.1 finish.

## Look for

Compare neighbouring tiles in the plain areas, sky first: thickness of paint, sharpness and colour.
Then small objects (windows, boats, masts), which this model redraws loosely. On the grid 768 px
pass (`863ycjen`): fine carved texture lines in trees and waves, pagodas kept, style deepened
everywhere, but a pale face painted into a cloud at the bottom right. The 512 px pass
(`b7jf09hg`) was as good and more graphic, with crisper outlines and cleaner red architecture,
but invented more small things per area (boats, birds, small peaks) and had no ghost face. The
92-tile 768 px pass at 0.65 (`v4r7ckgx`) was the most intricate of all, with dense carved
patterns in hills, water and trees and a ship; its cost was that the cloud face grew into a large
sleeping face and small figures appeared.

## Style LoRAs

Two SD 2.1 library LoRAs are installed: mishi pastel (`civitai-mishi-pastel-sd21`)
and a coloringbook LoRA.

- **mishi pastel at 0.6** on the 512 px model, 12 tiles at 0.55, on the Art Nouveau valley upscale
  with sky and ground prompts: the calmest and most coherent Art Nouveau pass, a soft pastel
  lithograph with village houses back on the shore and clean water bands. SD 2.1 with a soft style
  LoRA beats SD 1.5 for a quiet finish; SD 1.5 is for loud line work.
- The coloringbook LoRA has not been tested in a render.
- See `style-loras` for setting a LoRA in `diffusion.lora`.

## Failure signs and the cheapest fix

- **Patchy tiles: some tiles turn to thick paint while their neighbours stay photographic.** Each
  tile starts from its own noise; at a middle strength, with the old look still in the picture,
  some tiles tip into the new style and some do not. This showed when a photo-like coast was asked
  to become thick impasto: 0.35 gave hardly any paint, 0.50 gave two neighbouring sky tiles that
  looked like different pictures. More Style lock did not cure it: at 0.6 the paint mostly
  disappeared and painting tools appeared on the rocks, with Suppress Subjects off or a plain
  target as well. The fix is to give every tile the same starting point:
  1. Put the style into the picture first: start the seed prompt with the style words, or run a
     12-tile SDXL or Klein pass strong enough to change the medium.
  2. Then finish with SD 2.1 and the same Style Prompts, word for word.
- **A ghost face or small figures in clouds or hills:** add "face, people" to
  the negative, stay near 0.55 instead of 0.65, or lower the tile count. At 92
  tiles and 0.65 the cloud face grew. A Spot on the one place is also cheaper
  than another pass.
- **Melted small buildings after the pass:** a tile pass at 0.55 leaves small buildings melted;
  finish with a Spot per building, fov 30-45, strength 0.5-0.6, the object named first and the
  run's Style Prompts after it, 2 variations. This is the detail sweep in `spot`. On the pastel
  pass (`vpf94dc2`) one Spot at yaw -150, pitch 3, fov 40, strength 0.55, 2 variations, about
  40 s gave crisp roofs, chimneys and windows; variation 2 (version `19b956beca89`) was kept and
  blended with no visible edge.
- **Small buildings melted at 12 tiles with big plain areas:** a wider inpaint mask helped: the
  same pastel pass with `blur_radius` 400 (`jq9m0jyq`) turned melted farmhouses into a coherent
  red-roofed village in 48 s against 69 s. See `technique.tile-blending`.
- **Empty sky inventing faces:** name the sky plainly in the negative or keep
  strength at or below 0.55 when clouds are big and plain.

## Cost

On an RTX 4090, 6400x3200 input:

- 72 tiles at 768 px, 36 steps, 0.55: 157 s (about 2 s a tile); 512 px: 140 s.
- 92 tiles at 768 px, 0.65: 219 s.
- 12 tiles at 512 px with the pastel LoRA: 69 s (the tuned `blur_radius` 400
  pass: 48 s).
- Earlier 72-tile runs at 6400x3200 or 8192x4096 took 196 to 313 s, with about
  14 GB of card memory.

For a smaller card, 512 px tiles are the lighter, faster choice; the memory
difference between 512 and 768 was not measured side by side.

## Not yet measured

- 42 tiles.
- The coloringbook LoRA.
- Side-by-side memory of 512 and 768 px tiles on the same scenes; only time was
  compared.
- Strength 0.45 on the grid scene; 0.45 and 0.55 come from earlier scenes.
- A Post Process finish on SD 2.1 besides the one F3 run on the pastel pass.

## Combines with

- **Style pass then SD 2.1 finish:** put the style into the picture first with
  a seed prompt or a 12-tile SDXL or Klein pass, then finish with SD 2.1 and
  the same Style Prompts. `technique.multipass` is the card for chains.
- **Upscale then pass:** the grids worked on 4x upscales (the ukiyo-e seed
  upscale `5rqhtt34`, 6400x3200; the Art Nouveau upscale `9xp2xstx`,
  4096x2048). Upscale adds no detail; the pass does.
- **Tile pass then Spot detail sweep:** the tested example above (`vpf94dc2`,
  Spot at the houses, keep `19b956beca89`). Also see `spot`.
- **Tile pass then Post Process effects:** F3 `33502w8m` on `vpf94dc2` after
  the Spot keep: vibrance -0.1 + film grain 0.10 size 2 colour 0, 15 s. Barely
  visible (mean difference 1.4, fine noise 2.20 to 2.42); a light touch that
  suits a soft lithograph, though a bigger grain size or intensity near 0.2
  would be needed to read as paper.
- **Dynamic Templates:** a wider inpaint mask (`blur_radius` 400) helped the
  pastel pass draw whole buildings. See `technique.tile-blending`.
- **By hand:** a Spot is `try_edit` with a spot target, then `finish_edit` to
  keep or discard the chosen variation. A Post Process finish is `run_workflow`
  `post-process-still` with `post_process.hooks` and the `post_render` event.
  `post-process` lists the effects.

## Worked example

**U1 `863ycjen` and U2 `b7jf09hg`** on the upscaled 4x Redmond ukiyo-e seed
(`5rqhtt34`, 6400x3200): pipeline sd21, seed 4242, 72 tiles, strength 0.55, 36
steps, guidance 9, Post Process off, lock 0, styles "ukiyo-e woodblock print",
"flat colour, bold outlines", "indigo, cream and vermilion palette", global
"calm evening", sky "plain dark evening sky", ground "curling waves". U1 used
`sd21-base-768` with 768 px tiles, 157 s: fine carved texture lines in trees and
waves, pagodas kept, style deepened everywhere, with one pale face painted into
a cloud. U2 used `sd21-base-512` with 512 px tiles, 140 s: as good and more
graphic, crisper outlines, cleaner red architecture, more small invention and
no ghost face.

**U4 `vpf94dc2`** on the Art Nouveau upscale: `sd21-base-512`, 12 tiles at
0.55, 36 steps, guidance 9, mishi pastel LoRA at 0.6, same sky and ground
prompts as the SD 1.5 pass, 69 s: a calm pastel lithograph, then the Spot fix
above.

Read the person's saved notes for this model first (get_agent_preferences); they outrank this card.
