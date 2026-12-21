# hextile.edit.zimage
kind: tool
synopsis: Z-Image Turbo as a tile-pass model: 9 steps, guidance 0, scheduler flow_euler. 12 tiles at 0.45 knows styles deeply and stays clean; 72 tiles at 0.30 is a soft unifier, not a detail pass. GGUF loaders reject style LoRAs regardless of VRAM.

## What it is good at

Z-Image already knows many styles deeply from its prompt words: on a ukiyo-e prompt it painted
Great-Wave crests, textile pattern and carved hills without a LoRA. It works best with few tiles
at a middle strength, where it restyles cleanly and keeps the layout. At many tiles and low
strength it softens the picture into a gentler wash rather than adding detail.

Reach for Z-Image when the style is well known and the person wants a clean restyle at 12 tiles.
Style LoRAs do not run on the tested 24 GB setup (see Style LoRAs).

Pick another model when many tiles should add crisp detail: for Z-Image on this input, 72 tiles
at 0.30 softened the surface. For measured crisp illustrated detail, Klein's 12 at 0.70 followed
by 72 at 0.60 is the worked example. SDXL's tested 72 at 0.35 gave a slight polish. For loud line
work use SD 1.5 (`hextile.edit.sd15`); for painterly surface finish SD 2.1 (`hextile.edit.sd21`);
for crisp hard-edged finish SD 3.5 (`hextile.edit.sd35`). Offer a no-LoRA Z-Image pass or another
model on the tested setup.

## Settings

`"pipeline": "z_image"`, `"diffusion": {"model": "z-image-turbo-gguf",
"num_inference_steps": 9, "guidance_scale": 0, "scheduler": "flow_euler",
"strength": ...}`. Q4 is the default GGUF. Always set `diffusion.scheduler`
`flow_euler`: the SDXL workflows carry `euler`, which Z-Image refuses.

Strength is mapped through the app's noise curve at 9 steps: 0.2 -> 0.30 noise, 0.3 -> 0.50, 0.35
and 0.4 -> 0.64, 0.45 and 0.5 -> 0.75, 0.6 -> 0.83, 0.7 -> 0.90. Nearby strengths can land on the
same step, so moving between them may change nothing.

Templates: 12 tiles is `Dodecahedron` / `tpl_4BC9D3DN`; 72 is `Goldberg_GP_2_1_72` /
`tpl_B7JK77R8`. Change `template` and `template_id` together (`tile-pass`).

## Strength by tiles

All measured renders: 9 steps, guidance 0, flow_euler, seed 4242, Post Process off, no LoRA.

| Render | Tiles | Strength | Guidance | What it did |
|---|---|---|---|---|
| `zrmm8p2s` | 12 | 0.45 | 0 | clean ukiyo-e restyle, layout and style rich, no pink cast; invented a woman in kimono; 114 s |
| `9gvtbhse` | 12 | 0.45 | 0 | same with `blur_radius` 400: invented woman and cloud ghost faces gone; time not recorded |
| `3edjs080` | 72 | 0.30 | 0 | layout kept, woodblock edges softened to a gentler gouache wash, faint tile blur, pagoda half-dissolved at yaw 90; 284 s |

Earlier runs: 72 tiles at 0.45 showed a pink cast; a 12-tile run at 0.6 was clean (no render id
recorded). On this seed, 12 tiles at 0.45 and 72 tiles at 0.30 showed no pink cast, so the cast is
not a Z-Image trait on every input.

## Recipes

- **Clean style restyle:** 12 tiles at 0.45, 9 steps, guidance 0, flow_euler, no LoRA
  (`zrmm8p2s`). Choose it when the style is well known and the layout should stay.
- **Restyle without invented figures:** the same pass with `blur_radius` 400 (`9gvtbhse`). Choose
  it when an invented person or ghost face appears; `blur_radius: 400` helped Z-Image's invented
  figure and cloud faces at 0.45.
- **Soft unifier:** 72 tiles at 0.30 (`3edjs080`). Choose it when a gentler gouache wash is
  wanted; it is not a detail pass.

## Prompts

- Z-Image hears style words strongly: "ukiyo-e woodblock print", "flat colour, bold outlines",
  "indigo, cream and vermilion palette" produced carved waves, patterned textile and pine without
  a LoRA.
- Directional prompts work: the grid used global "calm evening", sky "plain dark evening sky"
  and ground "curling waves".
- It invents subjects when a style suggests them: the ukiyo-e prompt at 12 tiles 0.45 added a
  woman in kimono (bijin-ga) at the front. A wider inpaint mask (`blur_radius: 400`) removed the
  invented woman and ghost faces in the clouds on this pass. A Spot is another route.
- For Z-Image on this input, 72 tiles at 0.30 softened the surface.

## Look for

At 12 tiles 0.45 the ukiyo-e pass (`zrmm8p2s`) kept the layout and painted a rich surface:
Great-Wave crests, textile pattern, carved hills, no pink cast, with an invented woman in kimono
at the front. The 72-tile 0.30 pass (`3edjs080`) kept the layout but softened the woodblock
edges into a gentler gouache wash; side views showed faint tile blur and a pagoda half-dissolved
into cloud at yaw 90. It is a soft unifier, not a detail pass. The wider-mask run (`9gvtbhse`)
removed the invented woman and cloud ghost faces on this pass.

## Style LoRAs

Nineteen Z-Image style LoRAs are installed in the library (80s airbrush, analog, children's
drawings, cinematic film still, ukiyo-e x2, pen art, watercolor x3, voidpainter ink, classic
painting, thick oil, film grain, lineart anime, pixel art, 3D render, detail slider, realism).

The tested Q4 and Q8 GGUF loaders reject style LoRAs regardless of VRAM. The
compatible bf16 path failed on the tested 24 GB card without CPU offload, with a
29.5 GB estimate. A working setup needs a LoRA-compatible loader and sufficient
memory. Offer a no-LoRA Z-Image pass or another model on the tested setup.

- With `z-image-turbo-gguf` (Q4) the app returned HTTP 422 `lora_incompatible`,
  "LoRA cannot bind to the gguf_q4 loader"; Q8 refused the same way ("cannot
  bind to the gguf_q8 loader").
- The bf16 model `z-image-turbo-bf16` accepts a LoRA but needs 29.5 GB by the
  app's estimate, against 17.9 GB free of 24.0 GB on a 24 GB card, without
  `cpu_offload`; the load failed with VRAM exhausted (`m32ff2b8`). One earlier
  bf16 attempt (`1qpfsjf7`) also failed a model-switch VRAM check after freeing
  SD 2.1. The data contains no successful offload run.

`style-loras` covers the general LoRA setting.

## Failure signs and the cheapest fix

- **Style LoRA request:** explain the limit above and offer a no-LoRA Z-Image
  pass or another model. Do not retry the same GGUF call; it will refuse again
  with `lora_incompatible`.
- **A pink cast:** seen in an earlier 72-tile run at 0.45, not on this seed at
  12 tiles 0.45 or 72 tiles 0.30. Lower the strength on many tiles, or use 12
  tiles at 0.45; test on the person's own input.
- **An invented figure or ghost faces:** `blur_radius: 400` helped the invented figure and
  cloud faces at 0.45 on the ukiyo-e seed (`9gvtbhse`); a Spot is another route (`spot`). See
  `technique.tile-blending`.
- **Windows, roofs or buildings redrawn, or a statue on a lighthouse:** 12 tiles at 0.6 in an
  earlier run redrew houses and added a statue; 12 tiles at 0.45 was cleaner. A Spot fixes one place.
- **The picture looks soft or washed out after many tiles:** 0.30 at 72 tiles
  is a soft unifier, not a detail pass; use 12 tiles at 0.45.
- **Refusal on the scheduler:** set `diffusion.scheduler` `flow_euler`.
- **Post Process effects white balance went the wrong way:** in this app a
  temperature below 6500 shifts toward blue, so `white_balance` temperature 5800
  cooled the picture (R -14, B +10) when it was meant to warm toward aged
  paper. To warm, go above 6500. Send `"post_process": {"enabled": false}` to
  judge diffusion alone.

## Cost

On the RTX 4090: 12 tiles about 120 s with the model load (`zrmm8p2s`: 114 s);
72 tiles 284 s (`3edjs080`), and earlier runs about 6.2 s a tile. Card memory
was about 11.3 GB in an earlier run. The `blur_radius` 400 run's time was not
recorded.

For a smaller card, the 12-tile pass is the lighter route; the model fits in
about 11.3 GB, but cards smaller than 24 GB were not measured. The bf16 path
needs a LoRA-compatible loader and sufficient memory; offer a no-LoRA pass or
another model on this setup.

## Not yet measured

- Any Z-Image style LoRA actually rendering: none could run on the 24 GB card.
- The `blur_radius` 400 pass time.
- Strengths between 0.30 and 0.45 on 72 tiles, and 0.6 on this seed.
- Memory and speed on cards smaller than 24 GB.
- Tile seams at full size.
- A Spot pass on Z-Image itself; `Spot` is the general next tool.
- Post Process effects besides F4 on Z-Image.
- A warm aged-paper finish (F4 `6rra7arv` cooled at 5800); temperature above 6500 is untested.

## Combines with

- **Upscale then pass:** the grid worked on the upscaled 4x Redmond ukiyo-e seed
  (`5rqhtt34`, 6400x3200). The tested 4× upscale supplied the larger input
  canvas; the diffusion pass then changed the surface or structure.
- **Tile pass then Post Process effects:** F4 `6rra7arv` on `zrmm8p2s`:
  `white_balance` temperature 5800 + `film_grain` 0.10 size 2, 11 s. It was
  meant to warm toward aged paper but cooled instead (R -14, B +10); in this
  app temperature below 6500 shifts toward blue, so to warm, go above 6500.
  `post-process` lists the effects and ranges; Post Process effects are set as
  `post_process.hooks` in `post-process-still` overrides or a pass's own
  `post_process`.
- **Tile pass then Spot detail sweep:** `spot`; the invented woman or a
  half-dissolved pagoda is a candidate, but no Z-Image Spot has been recorded
  yet.
- **Dynamic Templates:** `blur_radius: 400` on the Z2 settings removed the
  invented figure and cloud faces (`9gvtbhse`). See `technique.tile-blending`.
- **Other models in chains:** `technique.multipass` is the card for chains
  (for example SDXL or Klein for detailed structure, then Post Process
  effects).
- **By hand:** run the tile pass through `run_workflow` with the 12-tile
  Dodecahedron template and overrides; then run `post-process-still` with the
  hooks on the `post_render` event, whole image. A second pass takes the first
  pass's `output_path` as its input.

## Worked example

**Z2 `zrmm8p2s`** on the upscaled 4x Redmond ukiyo-e seed (`5rqhtt34`,
6400x3200): pipeline z_image, model z-image-turbo-gguf (Q4), 9 steps, guidance
0, scheduler flow_euler, 12 tiles (Dodecahedron), strength 0.45, no LoRA, same
seed and styles as the SD 2.1 U1 pass ("ukiyo-e woodblock print", "flat colour,
bold outlines", "indigo, cream and vermilion palette", global "calm evening"),
114 s. Look:
Z-Image already knows ukiyo-e deeply without a LoRA: Great-Wave crests, textile
pattern, carved hills, no pink cast. It invented a subject: a woman in kimono
(bijin-ga) at the front.

Read the person's notes for this model first: `model_notes.<pipeline>` in get_agent_preferences, built from what they keep, favourite and reject (`technique.learn-from-kept-renders`). Start from them when the job matches.
