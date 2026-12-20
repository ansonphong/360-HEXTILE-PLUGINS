# hextile.edit.sdxl
kind: tool
synopsis: SDXL Base as a tile-pass model: the steady one. 12 tiles at 0.50 to 0.65 deepens a picture and keeps its layout, with Style Prompts, negative prompts, semantic blend and LoRAs all available; where it goes soft or rewrites.

## What it is good at

SDXL respects what is there. It rounds and enriches forms, follows directional prompts and
keeps mountains, rivers and horizon where they were. It is also the model family of most
360 LoRA seeds, so a seed and its first pass speak the same language.

Reach for it when the composition is right and should survive. Reach for FLUX.2 Klein
(`hextile.edit.flux2klein`) when the picture should be redrawn with a bolder line.

## Settings

`"pipeline": "sdxl"`, `"diffusion": {"model": "sdxl-base-1.0", "strength": ...}`. Use Base, not
`sdxl-inpaint-0.1`: on the same scene the Inpaint model came out muddy (`tile-pass`).

| Job | Tiles | Strength | What it did |
|---|---|---|---|
| Deepen, keep layout | 12 | 0.50 | clouds gained form, lines smoother, nothing moved |
| Deepen, any style | 12 | 0.60 | ink, cut paper and a night photograph: richer forms, same layout and style |
| Deepen harder | 12 | 0.65 | new cloud shapes and grid detail, same layout |
| Change the medium | 12 | 0.60 | photo-like coast became a flat gouache poster |
| Smooth | 72 | 0.30 | softer than the input |
| More rock detail | 72 | 0.45 | gained texture, but small buildings and figures were redrawn |

## Style controls

- Style Prompts lead the prompt and are heard in every direction. They are the control that
  matters.
- Style lock hardly showed here. On a picture already in its style, 0 and 0.5 looked nearly the
  same (`3trsqkzm`, `ejtm80js`); on a new style 0.25 added nothing and cost a house. Start
  at 0. The builtin `painters-pass` sets 0.25, so send `"lock_strength": 0` yourself.
- The negative prompt works. Name what keeps appearing ("text, people").

## Look for

A straight cut where a large flat shape (a sun, a moon) crosses from one tile to the next:
at 12 tiles the tiles are big and the cut is long. A soft Spot across it fixes that. In a
detailed scene count the lighthouses, windows and figures against the input. Small additions are
normal at 0.60: a few birds and a faint pagoda in the ink, lily pads where lanterns were mirrored.

## What was measured

Vaporwave scene from a 360 LoRA seed, 6400x3200, seed 7: `3trsqkzm` (12, 0.50, 64 s),
`gsrxd8k7` (12, 0.65, 67 s). Same size, 12 at 0.60: ink `61t3kdf3`, cut paper `g2kxc3pr`, night
photograph `pag8t0g7` (104 to 173 s; other work shared the card). Gouache coast, 8192x4096: `2zzt2jax` (12, 0.60, 107 s). Coast at 72 tiles: `5d3s3bj2`
(0.30, 267 s), `9d3z15v1` and `07y46cz1` (0.45, 343 s); in those the lighthouses lost
their lantern rooms and a second sun appeared in one.

## Related

`tile-pass`, `hextile.lora360`, `hextile.edit.flux2klein`, `hextile.edit.sd21`.
