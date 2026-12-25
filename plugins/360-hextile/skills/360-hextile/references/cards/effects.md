# effects
kind: tool
synopsis: Live colour effects on one render (list_effects, get_render_effects, edit_render_effects, commit_render_effects): stack, change, commit into a new version, export. The node's file stays as it is until Commit.

## What it does

Each render has a stack of effects drawn over its current picture. Changing the
stack repaints no file: **live effects change nothing in the file until
Commit.** The window shows the stack on the sphere, and exports, Download,
Unreal and gallery uploads carry the effects that are on. The node's own file
(`output_path`, "Copy path") does not.

**`list_effects` is the truth for what is live.** It returns every effect's id,
version, parameters (type, default, min, max, options). Today:
`hextile.colour/` `brightness_contrast`, `levels`, `white_balance`, `vibrance`,
`hsl_adjustment`, `channel_mixer`, `split_toning`, `tone_map`, `lut`,
`gradient_map`.

Any other effect (grain, bloom, blur, sharpen, noise and the rest of the older
processors) cannot go in the stack. It needs Commit as its own step: see
`technique.finish-with-post-process`.

## Rules

- Order matters: rows run first to last. `move` changes the order.
- At most 16 effects in one stack.
- Eye off (`set_off`) keeps a row and its values; it is not drawn, exported or
  committed.
- A LUT effect with no LUT chosen changes nothing and blocks nothing.
- A row listed in `unavailable` cannot be drawn; Commit and export refuse and
  name it. Turn it off or remove it.
- A value equal to the default is not saved, so it is missing from the row.

## Gradient map

It reads the picture only (`source`: `luminance`, `r`, `g`, `b` or `a`). A map
driven by a depth map is the older processed "Gradient Map", which needs its own
Commit. `gradient` is the whole ramp: 1 to 16 stops, each `id`
(`[a-z][a-z0-9_]*`, unique), `at` (0 to 1, strictly rising), `color` `[r,g,b]`
(0 to 1) and optional `alpha` (0 to 1). A hard edge is two stops a hair apart.
`blend_mode` starts as `soft_light`; `normal` shows the ramp's own colours.

```json
{"render_id": "<render>", "ops": [
  {"op": "set_value", "address": "fx/<gradient map id>/gradient", "value": [
    {"id": "deep", "at": 0.0, "color": [0.04, 0.10, 0.16]},
    {"id": "sea", "at": 0.5, "color": [0.10, 0.45, 0.50]},
    {"id": "foam", "at": 0.501, "color": [0.91, 0.84, 0.72], "alpha": 0.8}
  ]}
]}
```

## Worked example

Four effects, look, change one value, commit, export. `<render>` is a render id
from `list_runs`.

1. `list_effects {}` (or one: `{"effect":"hextile.colour/levels"}`). Exporting at
   the end? The folder must already exist and no tool creates it: run
   `preflight_file_export` (step 7, current node id) now, so a bad folder shows
   before the work.
2. `look_at_render {"render_id":"<render>","views":["panorama"]}`. Keep the
   **node id** from `Version looked at:`.
3. Add four (they apply in this order):

```json
{"render_id": "<render>", "ops": [
  {"op": "add", "effect": "hextile.colour/levels",
   "params": {"in_black": {"value": 0.04}, "in_white": {"value": 0.96}}},
  {"op": "add", "effect": "hextile.colour/white_balance",
   "params": {"temperature": {"value": 7200}}},
  {"op": "add", "effect": "hextile.colour/vibrance",
   "params": {"vibrance": {"value": 0.25}}},
  {"op": "add", "effect": "hextile.colour/split_toning",
   "params": {"shadow_hue": {"value": 210}, "shadow_saturation": {"value": 0.1},
              "intensity": {"value": 0.3}}}
]}
```

   (`edit_render_effects`.) Each row's `id` (`fx_` and 20 hex characters) is in
   the reply at `effects.stack[i].id`. Keep them.
4. `look_at_render` again. The line `Effects drawn: ...` confirms the pictures
   carry them; `Effects not drawn` means they show the plain node (card busy:
   look again later).
5. Change one value, using the white balance row's id. In this app above 6500
   is warmer, below is bluer:

```json
{"render_id": "<render>", "ops": [
  {"op": "set_value", "address": "fx/<white balance id>/temperature", "value": 6900}
]}
```

6. `commit_render_effects {"render_id":"<render>","node_id":"<node id from step 2>","effects_counter":<n>,"effects_boot":"<boot>"}`,
   with the counter and boot from the **last** reply (step 5). The reply's
   `node.id` is the new current version and the four rows are gone from the stack.
7. After the commit, `preflight_file_export {"render_id":"<render>","source_node_id":"<node.id>","folder_path":"<existing folder>","output_name":"graded.png","projection":"equirectangular","encoding":"png"}`.
   With `blockers` empty, get the person's yes, then `export_render_file` with
   the same arguments plus its `source_revision` and `output_fingerprint`.

Commit is not needed to export: an export of the current version carries the
effects that are on.

A warm faded-film look (the example above has cool shadows): `levels` `out_black`
0.12, `out_white` 0.95; `vibrance` -0.25; `white_balance` `temperature` 7600;
`split_toning` `shadow_hue` 20, `highlight_hue` 42.

## Commit and going back

Commit draws the effects that are on into a new current version of the same
render, on the graphics card. Rows that are off, and LUT rows without a LUT,
stay in the stack. The older version is kept. To get the recorded effects back
as editable rows:
`{"op":"load_from_node","node_id":"<committed node>","effects_counter":<n>,"effects_boot":"<boot>"}`
as the only op. It opens the version they were baked from and **replaces** the
rows that are on; add `"check":true` first to see which.

## With other tools

Tools that work on pixels (Spot, tile passes, upscale) read the node without
effects; the stack stays on the render and draws over the result. A workflow run
on the node's file gets no effects either, and running a workflow never applies
a saved stack to the new render. To feed graded pixels onward, commit or export
first.

## Lost replies and refusals

- `outcome_unknown` from an edit: read the stack. If the change is missing, send
  the returned `ops` unchanged; their ids stop anything being added twice.
  Calling again with your original ops adds a second copy.
- After a lost Commit, read the stack: baked rows gone means it landed.
- `effects_changed_meanwhile`: someone changed the stack. Read it, then decide.
- `gpu_busy`: try again when the running job ends.
- `effect_refused`: nothing was saved; `path` names the bad field.
