# upscale
kind: tool
synopsis: Enlarges a 360 image without repainting it (Real-ESRGAN, 2x or 4x); takes an image file or a render and one of its versions; gives a new render after a run; adds no detail; size follows the input.

## What it does

The builtin workflow `upres-still` runs a Real-ESRGAN model (`pipeline`
`realesrgan`) over the sphere in tiles. It is not diffusion: there is no prompt and
no strength. Composition, colours and every object stay exactly where they were;
edges get crisper and the pixel count grows. It cannot add what the input lacks, so
a soft or smeared area stays soft at the larger size.

## Use it when / not when

- Use it when the picture is right but too small, before close-up repairs or a
  detail pass that needs a large canvas.
- Not to fix composition, wrong objects or a weak scene: those change nothing here.
- Not for a saved sequence, folder or video; those have their own upscale tools.

## Needs

An operational licence (a licence gate refuses with 402). Real-ESRGAN ships inside the
app, so there is nothing to install and `list_installed_models` returns an empty list
for `realesrgan`; that is normal, not a missing model. No diffusion model is loaded. The run log of the case below reported
about 2 GB for the upscaler, which runs outside torch's own memory accounting.

## Takes and gives

Takes: an image file, or a render and one of its versions (`input.source` is
`file` or `render`). A seed's `path` from `get_seed_job` is an image file. For a
render, the exact file of its current version is the `output_path` that
`get_status` (or a `list_runs` row) gives; a kept Spot is current, so its file is
that `output_path` after the keep. The trials fed that path with `source` `file`.
For an older version, no tool returns its file path: `look_at_render` lists
versions by id, parent and op only, and the transforms return just a `node_id`.
In the trials the version files sat in `...\renders\<render_id>\graph\`, named by
node id; do not assume `.png` (a transform with `output_format` `jpg` saves a
JPEG), so resolve the chosen version's actual file there and pass that absolute
path with `source` `file`. `source` `render` takes a render id as `input.path`;
which version it reads was not recorded.
Gives: a new render after a run, with its own `run_id`. The input is copied in as
that render's source version and the upscale is a pass on top of it. The render
remembers where it came from (`parent` in `get_status`). The input file or render is
not touched.

## Calls

- `run_workflow {"workflow_id": "upres-still", "origin": "builtin", "overrides": {"input": {"path": <absolute file>, "source": "file"}}}`
  returns `{run_id, status: "queued", warnings}`. Overrides merge onto the template;
  a live run needs a real `input.path`. There is no confirm argument.
- `validate_config` with the same arguments (or `run_workflow` with `dry_run:
  true`) merges and checks without rendering and returns `warnings` and an
  `estimate` (`seconds` is null until the machine has timing history).
- `get_status {"run_id", "wait_s": 25}` until terminal; on `completed` it carries
  `output_path`, `output_width`, `output_height`, `duration_seconds`.
- `look_at_render {"render_id", "views": [...]}`: its `Panorama:` line states the
  real pixel size, and it lists the render's versions.
- `cancel_run {"run_id"}`; `list_runs` finds a render whose `run_id` was lost.

## Controls

- `upscale.scale_factor`: 2 or 4. The builtin is 4.
- Output size: in the one live case, `overrides.output {"width": 8192, "height":
  4096}` was accepted and stored in the config, yet the file came out **6400x3200**,
  exactly 4x the 1600x800 input. So the input size times the scale factor decides
  the result; the `output` override did not stretch it. For an 8192x4096 result
  at 4x the input has to be 2048x1024.
- Nothing else in the template is a creative control.

## Cost

Observed once: input 1600x800 (an SDXL seed), 4x, RTX 4090. Queued to completed in
10.1 s, 20 tiles. GPU memory in use was 15.38 GB at render start and 16.88 GB at
completion (other work held about 9.8 GB before the run). There is no preview; the
result is the result.

## When it goes wrong

- Smaller than asked: check `output_width`/`output_height` or the `Panorama:` line
  rather than trusting the requested size.
- A warning seen in the one case, at both the check and the run ("Model
  'realesrgan-x4plus' is not a realesrgan model. Defaulted to the realesrgan
  pipeline default."), did not stop the run, and the 4x model was used.
- What the case above looked like (a rocky harbour with cliffs and a lighthouse,
  seen at reduced size in the `panorama` and `around` views): the horizon stayed
  level and the back view, where the edges meet, showed no line. The whole picture
  read soft and painterly: rocks as smeared strokes, boats without crisp edges.
  Straight down, the foreground rock swirled into a pinched knot at the nadir. The
  sky straight up was smooth cloud with no visible pinch. The upscale does not
  repaint, so these came in with the input and were enlarged, not removed.

## Stopping and recovering

`cancel_run` works on queued, running, paused or parked renders; the status then
becomes `cancelled`. An acknowledgement is not settlement: read `get_status` until
it says `cancelled` before starting other heavy GPU work. `run_workflow` has no
request id, so a lost reply is found with `list_runs` (each row has `render_id`,
`status`, `progress`, `output_path`), not by submitting again, which would start a
second render.

## Undo

The upscale is a new render, so going back means using the previous render or the
original file, which are unchanged. Switching versions inside the new render only
moves between its own source copy and its pass; it does not reach back to the
render or job the input came from. Keep the previous render id and version (or the
input file path) beside the new `run_id` when chaining.
