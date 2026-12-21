# tile-pass
kind: tool
synopsis: Repaints a whole saved 360 image through a tile template (12, 42, 72 ... tiles) with a diffusion model at a chosen strength; gives a new render; few tiles and more strength build structure, many tiles and less refine detail.

## What it does

A tile pass cuts the sphere into the faces of a tile template, repaints each face
with a diffusion model, and blends them back into one panorama. Every tile hears the
global prompt plus the directional prompts near it. Strength decides how far each
tile may move from its input. It runs through the shared workflow calls; the builtin
`painters-pass` is one ready-made tile pass (SDXL, 72 tiles, strength 0.28, Post
Process effects on as shipped).

## Use it when / not when

- The whole picture needs the same treatment: more structure, more detail, a cleaner
  surface everywhere.
- Not when one place is wrong. A Spot (`spot`) or one tile draft (`tiles`) repaints
  only that place, costs seconds instead of minutes, and leaves the rest alone.
- Not to enlarge (that is `upscale`, which adds no detail) and not for a faithful
  change of medium: TeleStyle (`hextile.edit.telestyle`) kept the layout far better
  than an SDXL or Klein tile pass in the one restyle trial (`eye-d`).

## Calls

- `run_workflow {"workflow_id", "origin", "overrides"}`; overrides deep-merge, arrays
  replace whole. The input is `input {"path": <file>, "source": "file"}`; the
  trials fed the `output_path` that `get_status` gave for the earlier render.
- `validate_config` with the same arguments merges and checks without rendering. Its
  `estimate.passes[].tiles` (seen in trial replies; the tool description does not
  document it) showed the tile count the app really used, and
  `warnings` names any setting it does not know.
- `get_status {"run_id", "wait_s": 25}` until terminal; `pass_plan`, `done_faces` and
  `avg_time_per_tile` show progress. `cancel_run` stops it; `list_runs` finds a lost
  `run_id` (there is no request id, so a resend starts a second render).
- `look_at_render` with `panorama` and `around`, then close views, to judge it.

## The choices that matter

**Template.** `hextile.template` (a name) and `hextile.template_id` must change
together. The name alone is ignored: a run sent `template: "Dodecahedron"` without
the id and rendered the workflow's 72 tiles (`k41c2vzc`). 12 tiles is `Dodecahedron`
/ `tpl_4BC9D3DN`; 72 is `Goldberg_GP_2_1_72` / `tpl_B7JK77R8`. Other pairs appear in
a workflow's own `hextile` block (`get_workflow`) and in
`technique.more-tiles-less-strength`, which also explains why tile
count and strength trade against each other.

**Strength, per model.** The key is `diffusion.strength` in `overrides` (for example
`"diffusion": {"strength": 0.45}`). The same number does different things:

- SDXL: roughly linear. Trials ran 0.30 to 0.70.
- FLUX.2 Klein (8 steps): the app maps strength s to starting noise 1 - (1 - s)^2,
  so 0.25 -> 0.44, 0.35 -> 0.58, 0.45 -> 0.70, 0.6 -> 0.84, 0.7 -> 0.91, 1.0 -> 1.0.
  Its default is 0.7; the app's preset row for Klein runs from 0.35 ("finish") to 1.
  Older Klein notes and runs (0.42 meaning about 85 % noise) predate this curve: an
  old 0.42 reads roughly as a new 0.6, an old 0.5 roughly as a new 0.7.
- Z-Image Turbo, at its usual 9 steps: 0.2 -> 0.30 noise, 0.3 -> 0.50, 0.35 and
  0.4 -> 0.64, 0.45 and 0.5 -> 0.75, 0.6 -> 0.83, 0.7 -> 0.90. Nearby strengths can
  land on the same step, so moving between them may change nothing.

**Prompts.** Every tile hears the global prompt, so a subject named there can be
painted where it does not belong: a village prompt at 72 tiles painted ghost houses
into clouds. On four other scenes the current defaults kept skies clean but left
small ghosts on the ground. The tested layout keeps light and style in the global
prompt and puts subjects in directional prompts (`overrides.tiles`, an array that
replaces the workflow's list; `yaw` here counts from the seam, look yaw + 180 wrapped, e.g. 40 → -140). The
overrides of the proven run (sky trial P1, `xtvay543`, SDXL, 8192x4096, clean sky):

```
{"input": {"path": <file>, "source": "file"},
 "diffusion": {"strength": 0.5, "seed": 424242},
 "hextile": {"template": "Goldberg_GP_2_1_72", "template_id": "tpl_B7JK77R8"},
 "prompt": {"global": "golden hour, warm low sun, long shadows, painterly"},
 "tiles": [
  {"id": "sky", "yaw": 0, "pitch": -90, "prompt": "open sky, scattered clouds, warm golden light"},
  {"id": "h0", "yaw": 0, "pitch": 0, "prompt": "small fishing village on a rocky sea cliff, stone houses with red roofs, lighthouse"},
  {"id": "h90", "yaw": 90, "pitch": 0, "prompt": "rocky sea cliff, calm sea, harbor with fishing boats"},
  {"id": "h180", "yaw": 180, "pitch": 0, "prompt": "open sea, distant horizon, golden haze"},
  {"id": "h-90", "yaw": -90, "pitch": 0, "prompt": "rocky coastline, stone houses with red roofs"},
  {"id": "ground", "yaw": 0, "pitch": 90, "prompt": "rocky cliff top, grass, stone path"}]}
```

P1 left `post_process` as the workflow ships it (see Post Process). The why is in
`technique.prompts-for-tile-passes`.

**Model.** Set `pipeline` and `diffusion.model` together. For SDXL use
`sdxl-base-1.0`, which the builtin workflows ship. The earlier SDXL trials here ran
`sdxl-inpaint-0.1` (24 steps, guidance 7.5). On one scene at 12 tiles and 0.50, same
seed and prompts, Base (`1q35a19a`) kept far more detail than Inpaint (`g3y38kq1`),
which came out muddy. Differential diffusion already blends the tile edges, so the
inpaint model is not needed for that. Also sent in the trials: `flux2_klein` with `flux2-klein-4b`
(8 steps, guidance 1) and `z_image` with `z-image-turbo-gguf` (9 steps, guidance 0). For
Z-Image also set `diffusion.scheduler` `flow_euler`: the SDXL workflows carry `euler`, which
it refuses.

**Seed.** Fixing `diffusion.seed` makes a strength or prompt comparison fair. On one
seed, a small ghost came and went with small strength and guidance changes, so one
run says little.

**Post Process.** The `post_process` effects run after diffusion in the same pass and
change the picture's colour and tone. `painters-pass` ships them on, so send
`"post_process": {"enabled": false}` unless the person asked for that look or saved a
preference for it. Most trials here switched them off to judge the diffusion alone.
See `post-process`.

## What was measured

One coastal scene, 6400x3200, fx off, unless noted:

| run | model | tiles | strength | sky | detail on the ground |
|---|---|---|---|---|---|
| `mea0hhfr` | SDXL | 12 | 0.50 | clean | some; extra lighthouses |
| `stfbvkhv` | SDXL | 12 | 0.70 | clean | strong; scene re-authored |
| `51v1pgw3` | SDXL | 72 | 0.45 | about 13 ghosts (village prompt) | some |
| `168rgn3c` | Klein | 12 | 0.50 (old curve) | smooth | strong structure |
| `qq6aapdr` | Klein | 72 | 0.42 (old curve) | flat patches, ghost houses; 17.2 % of sky changed | gained |
| `m4wernar` | Klein | 72 | 0.25 | clean; 0.1 % changed | softer than input |
| `rdt0j2mf` | Klein | 72 | 0.35 | clean; 7.0 % changed | softer than input |
| `0rbwghxt` | Klein | 72 | 0.45 | nearly clean; 7.5 % changed | about equal to input |
| `eq7zanft` | Klein | 72 | 0.5 | faint tile arcs, a smudge straight up; 9.1 % changed | slightly more than input |
| `wvt4z8qr` | Klein | 72 | 0.6 | tile-shaped arcs, a broken patch straight up; 19.8 % changed | gained |
| `rd85pj1c` | Klein | 12 | 0.7 | smooth; one small floating village; 13.6 % changed | strongest of the Klein runs |
| `p3ey2vdj` | Z-Image | 72 | 0.45 | clean | coherent; pink cast |
| `7f3ax3j1` | Z-Image | 72 | 0.45 (city) | clean | softer; pink haze |

A second coastal input, 8192x4096, one seed, with subjects in directional prompts:

| run | model | tiles | strength | sky | detail on the ground |
|---|---|---|---|---|---|
| `1q35a19a` | SDXL Base | 12 | 0.50 | clean | strong |
| `5d3s3bj2` | SDXL Base | 72 | 0.30 | clean | 30 % softer than input |
| `vy42zb73` | Klein | 12 | 0.7 | smooth, nothing floating; a light band on the sea | strongest (+42 %) |
| `k79ma05f` | Klein | 72 | 0.4 | clean | about equal to input (+4 %) |
| `9d3z15v1` | SDXL Base | 72 | 0.45 | clean; one with a second sun (`07y46cz1`) | gained texture; small buildings redrawn |
| `khamjb0a` | Z-Image | 12 | 0.6 | clean, no pink cast | rich (+17 %); houses redrawn, a statue on the lighthouse |

The SDXL rows in the first table are the Inpaint model. The Klein runs at 0.25 to 0.7 are the new curve,
same seed and prompt as `qq6aapdr`. At 72 tiles, 0.45 and below kept the sky clean but
added little; 0.5 already marked the sky and 0.6 broke it. At 12 tiles, 0.7 added the
most and the sky held together. Four more SDXL scenes
at 72 tiles and 0.45, 8192x4096 (forest, city, canyon, hall) kept their layout,
gained detail on rock and windows and showed no tile patches or wrap seam. They also
came out brighter with lifted blacks (about +11 to +14 levels in all four), a milky
look an artist may not want.

## Not yet measured

- SDXL Base at 72 tiles above 0.45.
- Tile seams at full size for 12-tile runs; the eye checks were at reduced size.

## How to tell it worked

- Sky straight up is where tile-shaped flat patches, soft circles and small invented
  objects showed; the ground straight down is where SDXL ghosts gathered near the pole.
- Count the main subjects against the input; more lighthouses or houses means the
  strength or the prompt is doing structure work.
- Compare a close view of the ground with the same view of the input. Layout held
  and nothing gained is a real outcome (Klein below 0.45), not a success.
- The back view, where the edges meet, for a seam; colour and brightness across the
  whole frame.

## Cost

Trial machine, 6400x3200: SDXL 12 tiles about 70 to 77 s, 72 tiles about 233 to 340 s
(the app's per-tile average read 3.1 to 3.6 s; the longest run's wall time is nearer
4.7 s a tile, and the gap was not broken down); at 8192x4096 about 5 s a tile. Klein 12 tiles 35 s. Klein 72
tiles on an RTX 4090: 2.1 to 2.7 s a tile, about 140 to 190 s a run, longer with a
model switch. SDXL Base 72 tiles at 8192x4096 took 267 s. Z-Image: 12 tiles about 120 s with
the model load, 72 tiles about 6.2 s a tile, about 11.3 GB of card memory.

Never set a low-memory override the person did not ask for. If the person's own work
is using the graphics card, wait for it.

## Undo

A tile pass writes a new render with its own `run_id`; `get_status` names its input as
`parent`. The input render or file is not touched. Going back means choosing the
earlier render, so keep its id and version beside the new one.

## Related

`hextile.edit.flux2klein`, `hextile.edit.sdxl`, `hextile.edit.sd21`, `hextile.edit.sd35`, `hextile.edit.sd15`, `hextile.edit.zimage` (settings per model),
`spot`, `tiles`, `upscale`, `post-process`, `hextile.edit.telestyle`,
`technique.more-tiles-less-strength`, `technique.prompts-for-tile-passes`.

See also `technique.tile-blending`.
