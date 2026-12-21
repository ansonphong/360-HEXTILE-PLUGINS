# technique.multipass
kind: technique
synopsis: Why one 360 picture takes several passes, how to chain them (one workflow with a passes list, or one run per pass by hand), the tested chains with render ids, and how to judge when to stop.

## What multipass is for

A 360 picture is built pass by pass, and each pass should do **one job**:

- a **seed** (`hextile.lora360`) starts the picture, or an upscale (`upscale`) makes room;
- a **restyle** pass brings in a new look;
- a **deepen** pass adds detail and structure;
- a **smooth** pass unifies surfaces;
- a **Spot** (`spot`) fixes one place;
- a **finish** (`post-process`) grades or adds texture.

Carry the **same Style Prompts in every pass** so the look holds; each model reads them differently, so per-model settings live in `hextile.edit.sdxl`, `hextile.edit.flux2klein`, `hextile.edit.sd35`, `hextile.edit.sd21`, `hextile.edit.sd15` and `hextile.edit.zimage`.

## Two ways to chain passes

**One workflow with a `passes` list.** `run_workflow` with `overrides.passes` (an array that replaces the workflow's list). Each entry keeps its own `hextile.template_overrides` and `diffusion.strength`, as proven by L5 `2mg14pna` (SD 1.5: 12 tiles at 0.55 with `blur_radius` 400, then 72 tiles at 0.30 with `overlap` 0.1 and `fov_margin` 20; 148 s in one run). `get_render_config` showed each pass's own settings applied; keys left out were filled from that template's saved values.

```json
"overrides": {
  "input": {"source": "file", "path": "<upscaled file>"},
  "passes": [
    {"name": "restyle",
     "hextile": {"template": "Dodecahedron", "template_id": "tpl_4BC9D3DN",
                 "template_overrides": {"blur_radius": 400}},
     "diffusion": {"strength": 0.55}},
    {"name": "unify",
     "hextile": {"template": "Goldberg_GP_2_1_72", "template_id": "tpl_B7JK77R8",
                 "template_overrides": {"overlap": 0.1, "fov_margin": 20}},
     "diffusion": {"strength": 0.30}}
  ]
}
```

**Passes by hand.** Run each pass as its own `run_workflow`, feeding the previous `output_path` as the next `input.path`, and call `look_at_render` between passes. This costs an extra workflow per pass but lets you judge each result and change the next pass before paying for it. Pick this when you are still discovering the right settings; use the `passes` list once the chain is known. `apply_config_delta` writes to the document open in the studio, so it is not the agent-safe route for two settings.

## Tested chains

Every model grid started with an x4 upscale, then one or more passes:

- **Upscale x4, then a pass.** SDXL grid input `h45mgv0n`; Klein `sdvjcrq5`; SD 3.5 `8rmnn2qt`; SD 2.1 `5rqhtt34`; SD 1.5 `9xp2xstx`.
- **Klein restyle then detail.** 12 tiles at 0.70 `ybckk5cq` gave a clean restyle (94 s); 72 tiles at 0.60 on top `jjnkmk7e` gave a large gain in crisp illustrated detail (190 s). This is the Klein restyle-then-detail recipe.
- **SDXL 72-tile finish.** 12 tiles at 0.70 with a papercut LoRA `za8dt2wa` (111 s) was the best SDXL result; 72 tiles at 0.35 on top `s2getarf` (293 s) barely changed it: a little crisper paper texture, one small figure cleaned. On SDXL a 72-tile finish at 0.35 is worth its 5 minutes only when fine detail matters.
- **SD 1.5 second pass at 72 tiles.** 12 tiles then 72 tiles at 0.30 in one run `2mg14pna` turned houses into ornament and added a scaly dome, with a faint crease in the sky. Keep SD 1.5 second passes at 12 tiles or as Spot work.
- **Tile pass then Spot sweep.** After a tile pass, look for distorted chunks and repaint each with a Spot at the same Style Prompts: on U4 `vpf94dc2` the houses were melted, and a Spot on them fixed the roofs, chimneys and windows. See `spot` ("A detail sweep after a tile pass").
- **Tile pass then Post Process finish.** A finished tile-pass render can be graded or given grain as a new render: F1 `gs6wg099`, F2 `0cmzwste`, F3 `33502w8m`, F4 `6rra7arv`. See `technique.finish-with-post-process`.

## How to judge between passes

- Compare the **same views** of the input and the output (panorama, around, and the close views you care about) with `look_at_render`.
- Keep the layout check separate from the surface check: did subjects move, and did the surface improve?
- **Stop when a pass changes little for its time.** S5 `s2getarf` is the measured example: 5 minutes for a barely visible change. Say so rather than stacking another pass.
- A second pass at a high tile count and low strength is a soft unifier, not a detail pass (Z-Image at 0.30 on 72 tiles `3edjs080`).
- Watch the poles and seam after every whole-sphere pass; a pass repaints them too (`technique.poles-and-seam`).

See also `technique.more-tiles-less-strength` and `hextile.edit.depinch`.
