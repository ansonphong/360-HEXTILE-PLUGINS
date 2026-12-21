# hextile.edit.sd21
kind: tool
synopsis: Stable Diffusion 2.1 as a style finishing pass: many tiles at 0.45 to 0.65 over a picture already in the style. 512 and 768 px tiles are both full options; why middle strength gives patchy tiles on a photo-like picture.

## What it is good at

SD 2.1 is an old model and a weak one for inventing scenes or drawing clean objects. It is very
good at surface: brushwork, colour and flow. So it earns its place last, when the composition is
settled and the picture wants a richer hand.

It reads about 77 tokens and drops the rest, so keep Style Prompts short and directional prompts
shorter. Negative prompts work strongly. Style words by medium and handling do more than artist
names. Its tiles are 768 px or 512 px and suit many small tiles: 42, 72 or 92.

Pick another model when the picture needs loud line work or a bold graphic restyle: SD 1.5
(`hextile.edit.sd15`) is the model for loud line work, while SD 2.1 with a soft style LoRA is for
a quiet finish. To change the composition or draw clean objects, use SDXL (`hextile.edit.sdxl`)
or Klein (`hextile.edit.flux2klein`). For a clean restyle from a known style, Z-Image
(`hextile.edit.zimage`) at 12 tiles; for crisp hard-edged finish, SD 3.5 (`hextile.edit.sd35`).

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

## Strength by tiles

All measured renders: 36 steps, guidance 9, seed 4242, Post Process off, lock 0.

| Render | Tiles | Strength | Guidance | What it did |
|---|---|---|---|---|
| `863ycjen` | 72 | 0.55 | 9 | 768 px on ukiyo-e upscale: fine carved lines, pagodas kept, style deepened; pale face in a cloud; 157 s |
| `b7jf09hg` | 72 | 0.55 | 9 | 512 px: as good, more graphic, crisper outlines, inventing more small things, no ghost face; 140 s |
| `v4r7ckgx` | 92 | 0.65 | 9 | 768 px, Goldberg_GP_3_0: most intricate; cloud face grew into a large sleeping face and figures appeared; 219 s |
| `vpf94dc2` | 12 | 0.55 | 9 | 512 px + mishi pastel LoRA 0.6 on Art Nouveau upscale: calm pastel lithograph, village back; 69 s |
| `jq9m0jyq` | 12 | 0.55 | 9 | same as U4 with blur_radius 400: melted farmhouses became a coherent village; 48 s |

Over a picture already in the style at 72 tiles, 0.45 gave same shapes, deeper colour and softer
surfaces; 0.65 turned lines into flowing strokes and repainted clouds and ground while the layout
still held (a favourite). On three earlier worlds at 0.55, made things gained layers; a night
photograph grew grassy branches and a dark blue shape, the weakest case. Prefer it for made
things, not photographs. Guidance 16 instead of 9 gave slightly harder lines: a small seasoning,
not the way to more style.

## Recipes

- **Style finish on many tiles:** 72 tiles at 0.55, 36 steps, guidance 9, 768 px (`863ycjen`) or
  512 px (`b7jf09hg`), same Style Prompts as the style pass, word for word. Choose it when the
  composition is settled and the picture wants a richer hand.
- **Maximum ornament:** 92 tiles at 0.65, 768 px, `Goldberg_GP_3_0` (`v4r7ckgx`). Choose it for
  dense carved patterns; describe the wanted sky in the positive directional prompt, and if
  unwanted faces or people appear try the negative prompt, a gentler pass, or Spot.
- **Quiet pastel finish:** 12 tiles at 0.55, 512 px + `civitai-mishi-pastel-sd21` at 0.6 with sky
  and ground prompts (`vpf94dc2`). Choose it for a calm soft lithograph.
- **Keep a village coherent:** the 12-tile pastel pass with `blur_radius` 400 (`jq9m0jyq`).
  Choose it when small buildings melt on a 12-tile pass.
- **Fix one melted building:** when only a few houses look distorted, one Spot on `vpf94dc2` at
  yaw -150, pitch 3, fov 40, strength 0.55 worked; variation 2 of 2 was kept (`19b956beca89`).
  Adjust framing, strength and variation count to the scene and budget.

## Prompts

- Style Prompts lead and are heard in every direction; the grid used "ukiyo-e woodblock print",
  "flat colour, bold outlines", "indigo, cream and vermilion palette", global "calm evening", sky
  "plain dark evening sky" and ground "curling waves".
- Negative prompts work strongly. Describe the wanted sky in the positive directional prompt. If
  unwanted faces or people appear, try those words in the negative prompt, compare a gentler pass,
  or Spot the affected area. The negative-prompt remedy was suggested and was not run on this grid.
- Words by medium and handling do more than artist names. Keep them short: the model drops tokens
  past about 77.
- Run the same Style Prompts, word for word, on the style pass and the SD 2.1 finish.

## Look for

Compare neighbouring tiles in the plain areas, sky first: thickness of paint, sharpness and colour.
Then small objects (windows, boats, masts), which this model redraws loosely. The 512 px pass was
as good as 768 px and more graphic, with crisper outlines and cleaner red architecture, but
invented more small things per area and had no ghost face. At 92 tiles and 0.65 the cloud face
grew into a large sleeping face and small figures appeared.

## Style LoRAs

Two SD 2.1 library LoRAs are installed: mishi pastel (`civitai-mishi-pastel-sd21`)
and a coloringbook LoRA.

- **mishi pastel at 0.6** on the 512 px model, 12 tiles at 0.55 (`vpf94dc2`): the calmest and
  most coherent Art Nouveau pass, a soft pastel lithograph with village houses back on the shore
  and clean water bands. SD 2.1 with a soft style LoRA beats SD 1.5 for a quiet finish; SD 1.5 is
  for loud line work.
- The coloringbook LoRA has not been tested in a render.
- See `style-loras` for setting a LoRA in `diffusion.lora`, and its Routing section for picking one that matches the prompt.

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
- **A ghost face or small figures in clouds or hills:** describe the wanted sky
  in the positive directional prompt. If unwanted faces or people appear, try those words in the
  negative prompt, compare a gentler pass, or Spot the affected area. The negative-prompt remedy
  was suggested and was not run on this grid.
- **Melted small buildings after the pass:** when a local defect matters at the intended viewing
  size, inspect it and consider one Spot covering the affected area. Frame the subject and some
  surroundings. On the U4 farmhouses, fov 40 and strength 0.55 worked, and variation 2 of 2 was
  kept (`19b956beca89`). Adjust framing, strength and variation count to the scene and budget.
  Keep a result only if it improves the area. This is the detail sweep in `spot`.
- **Small buildings melted at 12 tiles with big plain areas:** `blur_radius` 400 turned melted
  farmhouses into a coherent village (`jq9m0jyq`). See `technique.tile-blending`.

## Cost

On an RTX 4090, 36 steps, guidance 9:

- On the 6400x3200 ukiyo-e upscale (`5rqhtt34`): 72 tiles at 768 px, 0.55: 157 s
  (about 2 s a tile); 512 px: 140 s; 92 tiles at 768 px, 0.65: 219 s.
- On the 4096x2048 Art Nouveau upscale (`9xp2xstx`): 12 tiles at 512 px with the pastel LoRA:
  69 s (the tuned `blur_radius` 400 pass: 48 s).
- Earlier 72-tile runs at 6400x3200 or 8192x4096 took 196 to 313 s, with about
  14 GB of card memory.

For a smaller card, 512 px tiles are the lighter, faster choice; the memory
difference between 512 and 768 was not measured side by side.

## Not yet measured

- 42 tiles.
- The coloringbook LoRA.
- Side-by-side memory of 512 and 768 px tiles on the same scenes; only time was
  compared.
- Strength 0.45 on the grid scene; 0.45 was not rerun on this grid. U1 and U2 used 0.55.
- A Post Process finish on SD 2.1 besides the one F3 run on the pastel pass.

## Combines with

- **Style pass then SD 2.1 finish:** put the style into the picture first with
  a seed prompt or a 12-tile SDXL or Klein pass, then finish with SD 2.1 and
  the same Style Prompts. `technique.multipass` is the card for chains.
- **Upscale then pass:** the grids worked on 4x upscales (the ukiyo-e seed
  upscale `5rqhtt34`, 6400x3200; the Art Nouveau upscale `9xp2xstx`,
  4096x2048). The tested 4× upscale supplied the larger input canvas; the
  diffusion pass then changed the surface or structure.
- **Tile pass then Spot detail sweep:** the tested example above (`vpf94dc2`,
  Spot at the houses, keep `19b956beca89`). Also see `spot`.
- **Tile pass then Post Process effects:** F3 `33502w8m` on `vpf94dc2` after
  the Spot keep: vibrance -0.1 + film grain 0.10 size 2 colour 0, 15 s. Subtle
  (mean difference 1.4, fine noise 2.20 to 2.42) and a light touch that suits a
  soft lithograph; larger grain or an intensity near 0.2 is a candidate to
  test. Judge grain at the same close view before and after.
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
`sd21-base-768` with 768 px tiles, 157 s; U2 used `sd21-base-512` with 512 px
tiles, 140 s.

**U4 `vpf94dc2`** on the Art Nouveau upscale: `sd21-base-512`, 12 tiles at
0.55, 36 steps, guidance 9, mishi pastel LoRA at 0.6, same sky and ground
prompts as the SD 1.5 pass, 69 s: a calm pastel lithograph, then the Spot fix.

Read the person's notes for this model first: `model_notes.<pipeline>` in get_agent_preferences, built from what they keep, favourite and reject (`technique.learn-from-kept-renders`). Start from them when the job matches.
