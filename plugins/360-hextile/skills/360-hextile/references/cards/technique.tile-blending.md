# technique.tile-blending
kind: technique
synopsis: How the six tile-template blending settings change a picture, how to spot a true blending fault on the tile outline, how to preview every tile's mask before committing, what each change costs, and how to try one on a single tile.

## What the six settings do

These are the saved values on a tile template, or send them as `hextile.template_overrides` (a partial set of keys, or null):

| setting | range | what it does to the picture |
|---|---|---|
| `overlap` | 0–0.45 | grows each tile into its neighbours, for wider seams |
| `fov_margin` | 0–60 degrees | more context around each face, less detail per pixel |
| `blur_radius` | 0–1024 px | inpaint mask blur; softer repainted edges |
| `blend_blur_radius` | 0–1024 px | blend mask blur; wider crossfade where tiles join |
| `overlap_opacity` | 0–1 | darkens the neighbour in the overlap zone; no effect at overlap 0 |
| `blend_clip` | 0–1 | blend silhouette cutoff; 0 is the full blur footprint, 1 the solid core only |

## A blending fault, and what only looks like one

A real blending fault sits on the tile outline and ignores the picture: a straight or arc-shaped cut, a jagged pixel step, a dark oval at the pole, or a shape doubled across the cut. It should stay when the prompt changes (expected from where it sits; the prompt was not varied in the test below).

Things that are not on the tile outline and are not fixed here:

- Too much strength for the tile count: structure drifts or multiplies everywhere. See `technique.more-tiles-less-strength`.
- Missing or weak directional prompts: stray objects in sky or on the ground. See `technique.prompts-for-tile-passes`.
- Post Process run per tile: colour and tone differ tile to tile.
- A Spot that does not match its neighbours: its rim looks different from the surrounding ground or sky; the paint itself is not at fault.

## What the test showed

One render sweep: SDXL base 1.0, 12 tiles (a copy of Dodecahedron), one pass, 1024 px tiles, 4096x2048, strength 0.5, 16 steps, seed 7, a fresh render each run. The template's saved values were overlap 0.05, fov_margin 19.5, blur_radius 296, blend_blur_radius 90, overlap_opacity 0, blend_clip 0.09.

- **The saved values were already right** (`5jgk8cy1`, saved values): clean, no steps or arcs at the tile outline, smooth sky at the pole. At strength 0.5 on 12 tiles there was nothing to fix.
- **Doubling the blurs did not help; it made new marks** (`bd653151`, blur_radius 592 and blend_blur_radius 180): no step, but new faint arcs and a light band in the flat pole sky, visible at normal contrast, and ghosted half-transparent shapes in the overlaps. Worse than the saved run. Likely cause: a blur that wide reaches the edge of the rendered tile, so the tile frame shows as an arc.
- **More overlap was the safest knob** (`jdqsr06w`, overlap 0.15): as clean as the saved run, sky slightly smoother, detail unchanged (fine-detail score 1.52 vs 1.55), and the pole sky the smoothest of all. One sample only.
- **fov_margin is not a blending knob** (`v8qpwpxf`, fov_margin 29.5): it repainted a different picture (23% of pixels moved more than 20 levels) and came out softest of all (score 1.40), with smeared detail at the bottom pole and odd folded shapes. No outline marks.
- **blend_clip only touches the overlaps** (`1v2yrss3`, blend_clip 0.40): tile centres were identical to the saved run; at 0.40 a faint dark band began at a tile edge in the pole sky, a weak form of the sure fault. Lower is the softer direction.
- **Flat areas show blending faults first** (`gt94mctb`, overlap 0, blur_radius 0, blend_blur_radius 0): the sure fault was a hard jagged vertical step through clouds, a straight diagonal cut, doubled tentacles and a hard-edged dark oval in the pole sky. Busy paper texture hid everything except that hard fault. Check skies and poles first.

## A second sweep: SD 1.5, a strong style pass

SD 1.5 base, 12 tiles (Dodecahedron, saved blur_radius 148, blend_blur_radius 45, overlap 0.05), 512 px tiles, strength 0.55, 40 steps, guidance 10, an Art Nouveau restyle of a 4096x2048 upscale, sky and ground tile prompts, one setting changed per run against `fe2ty0vc` (saved values). Judged at the same sky view (yaw 60, pitch -45).

- **blur_radius 20** (`g4pvenyz`): a hard straight cut through the sky along a tile edge, and a new flying figure painted in it. A narrow inpaint mask is the sure way to get a visible tile edge on a strong pass.
- **blur_radius 400** (`b7aee7yq`): the cleanest of all. One continuous sky, no cuts, calmer clouds, and the village came back on the shore. Here (strength 0.55, a restyle) a wide inpaint blur was right. On SDXL at 0.5, doubling both blurs made arcs (`bd653151`), so check `edge_max` on the sheet before going this wide.
- **blend_blur_radius 0 / 200** (`vsy1b2g9` / `c8em2d80`) and **blend_clip 0.35** (`d0wd829f`): almost the same picture as saved values. At overlap 0.05 the blend settings have little band to work on; they matter once overlap is raised.
- **overlap_opacity 0.6** (`k5p5kcs0`): no dark band at overlap 0.05, but the sky came out repainted differently (more flowing lines). Treat it as a content change, not a seam fix, at low overlap.

The same change (`blur_radius` 400, nothing else) on three more models, 12 tiles, against each model's own saved-values run:

- **SD 3.5 Medium**, 0.66, guidance 10 (`5pzb6dc9` vs `drp4hs8e`): almost the same picture; SD 3.5 at a finishing strength does not need it. 191 s against 157 s.
- **SD 2.1 512 + a pastel style LoRA**, 0.55 (`jq9m0jyq` vs `vpf94dc2`): the melted hillside farmhouses became a whole, well-formed red-roofed village; the wider inpaint mask gives each tile enough context to draw buildings. 48 s against 69 s.
- **Z-Image Turbo**, 0.45 (`9gvtbhse` vs `zrmm8p2s`): the invented woman in kimono and the ghost faces in the clouds were gone, the rest unchanged. A wider inpaint mask made Z-Image invent less.

Rule of thumb from the two sweeps: on a strong restyle (0.55 and up), soften the inpaint mask (`blur_radius`) first; on a light pass (0.5 and under), the saved values usually hold and `overlap` is the safer knob. Blend settings come after overlap, not before.

## What it costs

- Softness or doubled detail is the real cost: ghosted shapes in overlaps from doubled blur (`bd653151`), softer detail from a larger fov_margin (`v8qpwpxf`). Hard edges also read as false crispness (`gt94mctb`, score 1.70, against 1.55 saved).
- Time changed little in this sweep: 40.6–64.3 s for 12 tiles, 3.1–3.75 s per tile. Each setting was rendered once, so the spread is one sample each and partly first-run overhead; only the more-overlap run (`jdqsr06w`, 64.3 s) was clearly slowest, while its per-tile diffusion time was 3.09 s against 3.75 s for the saved run, so the extra time sat outside diffusion. Memory was not measured.
- `overlap_opacity` was not changed in the SDXL test; on SD 1.5 at overlap 0.05 (`k5p5kcs0`) it drew no dark band but changed the content. It should matter most where overlap is wider.

## Look before you commit

`preview_template_masks(template, template_overrides?, kind?)` draws every tile's mask on one sheet in about a second, with no GPU and nothing saved. Call it once without `template_overrides` (the saved masks) and once with what you propose, and compare. `kind: "inpaint"` shows where each tile repaints; `kind: "blend"` shows how tiles are joined. White is the tile's own territory, black is left alone.

Read `edge_max` per tile, the brightest value on the tile's outermost pixels. Near 0 means the mask fades out inside the frame. Above 0.05 the mask is cut off by the tile frame, and that cut can show in the picture as a hard straight line or arc (the likely cause of the arcs in `bd653151` above); those tiles are outlined red and listed in `touching_edge`. A sheet is not a render: it shows the shape, not whether the picture will look right.

What to change, as judgement rather than a rule:

- Mask reaches the edge: lower `blur_radius` or `blend_blur_radius`, lower `overlap`, or raise `fov_margin` so the frame has room around the face (costs detail per pixel, and repaints a different picture).
- Seams show in flat skies and poles: more `overlap` was the safest knob in the test; then check the sheet still clears the edge. On Goldberg_GP_2_1_72 the saved inpaint masks touch no edge, while overlap 0.3 alone makes 56 of 72 tiles touch it, so wider overlap usually needs more `fov_margin` too.
- Match the job: a strong restyle or a big change of content wants softer, wider masks so tiles melt together; a light detail pass at low strength can stay harder and narrower to keep each tile's detail sharp.
- `coverage` (mean mask value) rises with overlap and blur; tiles of one template that differ a lot in coverage repaint unevenly.

## Trying it cheaply

Read the saved values first: `validate_config()` (dry run) returns `template_settings` per pass as `{template, can_adjust, saved, in_effect}`. `can_adjust` says whether the template accepts them. In the test above the saved values were already right, so check before changing anything. If a template cannot be adjusted, the app refuses with a message naming the template.

Try one tile before a pass: `try_edit()` with a tile target takes a partial `template_overrides`; keys left out keep the render's values in effect, a null key returns to the template's saved value, and the result is echoed in `target`. Spot targets refuse it. One tile can show a hard step or softness on that face, but it cannot show a seam between two repainted neighbours; two passes compared at the same spot can (see `technique.test-before-the-sphere`).

To reset, send `"template_overrides": null` (restores the template's saved settings) or set a single key to null. A pass has its own `template_overrides`; a root change does not reach passes, so to change a pass send the complete `passes` list with the `doc_generation` you read. When changing a pass's template, change `template` and `template_id` together and set `template_overrides` to null.

## Evidence

All six runs: SDXL base 1.0, template `DT_Check_Dodeca` (a copy of Dodecahedron, 12 tiles), strength 0.5, one pass, one render each, same input and prompts (seed 7, 16 steps, 1024 px tiles, output 4096x2048). Run ids: `5jgk8cy1` saved values; `gt94mctb` overlap 0, blur_radius 0, blend_blur_radius 0 (sure fault); `bd653151` blur_radius 592, blend_blur_radius 180 (worse); `jdqsr06w` overlap 0.15 (safe, slowest); `v8qpwpxf` fov_margin 29.5 (different picture, softer); `1v2yrss3` blend_clip 0.40 (faint dark band at a tile edge).

Not measured here: strength-caused marks (the Klein `eq7zanft` / `wvt4z8qr` cases; this sweep ran SDXL at strength 0.5), overlap_opacity above overlap 0.05, peak memory, and the wrap seam as its own fault (no break at the join in any run).
