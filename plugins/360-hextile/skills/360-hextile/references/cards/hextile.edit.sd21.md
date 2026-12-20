# hextile.edit.sd21
kind: tool
synopsis: Stable Diffusion 2.1 (768 px) as a style finishing pass: many tiles, 0.45 to 0.65, over a picture that is already in the style. Why the same pass gives patchy tiles on a photo-like picture, and how to avoid that.

## What it is good at

SD 2.1 is an old model and a weak one for inventing scenes or drawing clean objects. It
is very good at surface: brushwork, colour and flow. So it earns its place last, when the
composition is settled and the picture wants a richer hand. Its tiles are 768 px, which
suits many small tiles: 42, 72 or 92.

## Settings

`"pipeline": "sd21"`, `"diffusion": {"model": "sd21-base-768", "num_inference_steps": 36,
"guidance_scale": 9, "strength": ...}`, with a many-tile template (72 is `Goldberg_GP_2_1_72` /
`tpl_B7JK77R8`; 42 is `Chamfered_Dodecahedron` / `tpl_PS3QNB0N`; 92 is `Goldberg_GP_3_0` /
`tpl_0CQXTF6V`).

Over a picture already in the style, 72 tiles:

- **0.45**: same shapes, deeper colour, softer and smoother surfaces (`j22edgbp`).
- **0.65**: lines turn into flowing strokes, clouds and ground are repainted, the layout
  still holds (`wen972wd`). The person kept this one as a favourite.
- **0.55**, on three other worlds: ink (`2zc0dx9f`) gained fine needles and dry strokes, cut
  paper (`f06xg2ez`) gained layers and kept the original layout better than 12 tiles of Klein or
  SDXL did. The night photograph (`131xpngp`) held its light but grew grassy branches and a
  dark blue shape in the mist: the weakest of the three. Prefer it for made things, not photographs.

Guidance 16 instead of 9 gave the same ink picture with slightly harder lines (`mvpzpkn8`), so
it is a small seasoning, not the way to more style.

It reads about 77 tokens and drops the rest, so keep the Style Prompts short and the
directional prompts shorter. Negative prompts work strongly. Style words by medium and
handling do more than artist names.

## The trap: patchy tiles

The same model at 72 tiles was asked to turn a photo-like coast into thick impasto:

- 0.35 (`89z4jm9v`): hardly any paint.
- 0.50 (`028fj90d`): some tiles turned to thick paint and their neighbours stayed nearly
  photographic. Two sky tiles side by side looked like two different pictures.

Each tile starts from its own noise. At a middle strength, with the old look still in the
picture, some tiles tip over into the new style and some do not. More Style lock did not
cure it: at 0.6 (`ha9ec99r`) the paint mostly disappeared and painting tools appeared on the
rocks, with Suppress Subjects off (`wsdttewf`) or a plain target (`xps0vazc`) as well.

What does work is giving every tile the same starting point:

1. Put the style into the picture first: start the seed prompt with the style words, or
   run a 12-tile pass with SDXL or Klein strong enough to change the medium.
2. Then finish with SD 2.1 and the same Style Prompts, word for word.

## Look for

Compare neighbouring tiles in the plain areas, sky first: thickness of paint, sharpness,
colour. Then small objects (windows, boats, masts), which this model redraws loosely. If
they matter, stay near 0.45 or repair them with `spot`.

## Cost

6400x3200 or 8192x4096, 72 tiles, 36 steps: 196 to 313 s, about 14 GB of card memory on an RTX 4090.

## Not yet measured

42 or 92 tiles.

## Related

`technique.commit-to-a-style`, `tile-pass`, `hextile.edit.flux2klein`, `hextile.edit.sdxl`.
