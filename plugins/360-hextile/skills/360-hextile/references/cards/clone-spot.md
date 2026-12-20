# clone-spot
kind: tool
synopsis: Copies one place of a saved render onto another place through a soft mask, without repainting; takes a render and one of its versions; gives a new version in the same render at once, with no keep step; asks the person first.

## What it does

Clone Spot takes the picture as seen from a source direction and lays it down at a
destination direction, size and roll, cut by a mask with a soft edge. There is no
prompt and no diffusion: the pixels come from elsewhere on the same sphere. The
result is saved as a new version the moment the call returns. There is no draft,
no variations and nothing to keep.

## Use it when / not when

- A good detail exists in one place and is wanted in another: a matching patch of
  rock to cover a flaw, a repeat of a window, a piece of sky over a defect.
- Not to invent something new (Spot does that), and not where the source and the
  destination differ in light, scale or kind: the mask softens the edge but does not
  reconcile content. In the trial a rocky headland was cloned into the village; it
  landed exactly as aimed and still read as pasted, with houses cut off at its edge
  (eye check `trials/1.5/eye.md`).

## Needs

- **The person's agreement first.** The tool says "after explicit user approval",
  and it saves at once. Ask with the exact plan: from where, to where, how large.
- A preflight on the exact current version: `head` must equal the `parent_id` you
  will write on, and `parent_final` must be true.
- The parent must be an opaque 2:1 PNG up to 16384 px wide; a licence; the render
  not held by the Studio (`studio_owned`).

## Takes and gives

Takes: a render and one of its versions (the current one). Gives: a new version in
the same render, immediately. The reply is a receipt: `node_id`, `parent_id`,
`head_advanced`, `recipe_digest`, `mask_sha256`, `state: "complete"`.
`head_advanced` true means the new version is now current.

## Calls

- `preflight_spot_clone()` `{render_id, parent_id}`. Read-only. Returns `head`,
  `parent_final`, `panorama_width`, the mask kinds, template faces and render rasters
  each with a `fingerprint` (up to 128 each), and the pose bounds.
- `clone_spot()` `{"target": "saved", render_id, node_id, expected_head, parent_id,
  destination_id, source_pose, destination_pose, mask}`, plus
  `expected_mask_fingerprint` for template or raster masks.
  - `node_id`: 12 lowercase hex characters that you choose once and keep for this
    clone. `expected_head` must equal `parent_id`.
  - `source_pose`: `yaw`, `pitch` (optional `roll`). `destination_pose`: `yaw`,
    `pitch`, `roll` and `fov` (above 0, below 180). Yaw -180 to 180, pitch -90 to 90.
  - `destination_id`: a name for the placed copy (`[A-Za-z0-9_-]`).
- `get_spot_clone()` `{render_id, node_id}` reads a saved receipt.
- `look_at_render()` before and after; `set_render_version()` to undo.
- `target: "live"` is for the in-app Copilot only and is refused from outside.

Angles are the Spot convention: `yaw` 0 front, positive right, 180 the seam; `pitch`
positive looks down. The trial confirmed it for clone poses: destination yaw 60,
pitch 5 landed right of centre and just below the horizon, where those numbers
point (eye check).

## Controls

- **destination fov** sets how large the copy is. In the trial fov 45 gave a patch
  about 33 degrees wide in the panorama preview, with the default hexagon mask: the
  copy is narrower than the fov.
- **mask** is one closed selector:
  - `{"source": "shape"}` with `shape` (`triangle`, `square`, `pentagon`, `hexagon`,
    `kite`, `rhombus`, `circle`; the app's default is a hexagon), optional `sides`,
    `radius`, `roll`, `aspect`, `corner_radius`, `inpaint_blur`. A shape takes no
    fingerprint.
  - `{"source": "from_template", template_id, face_index}` or `{"source":
    "from_raster", raster_id, grow_px}`: each needs the preflight fingerprint for
    that exact face or raster.
  - `blend_clip` (0-1) and `blend_blur` (0-128) soften where copy meets picture. The
    trial's saved recipe shows the defaults the app filled in: `blend_clip` 0.1,
    `blend_blur` 32, `inpaint_blur` 64.

## Cost

Trial 1.5, at 2048x1024: preflight about 13 s (twice, same answer); the clone itself
4.3 s and complete on return. No polling, no job. The record does not name the
graphics card or memory.

## When it goes wrong

- `head_moved` or `parent_changed`: the render moved on since the preflight. Nothing
  is written. Preflight again on the new current version and ask again if the plan
  changes.
- `mask_changed`: a template or raster fingerprint no longer matches.
- `busy`, `still_saving`, `studio_owned`, `parent_not_final`: the render is not free
  to write; nothing was written.
- `node_id_collision`: that `node_id` already names something else on this render.
- The copy does not fit its new place (light, scale, kind): judge the after-look at
  close range, not only the panorama.

## Stopping and recovering

There is nothing to cancel: the call either saves or refuses. If the reply is lost,
the outcome is unknown, not failed. Read `get_spot_clone()` with the same `render_id`
and the same `node_id`. A receipt means it was saved; in the trial the read returned
a receipt identical to the call's own (record 1.5, step 32). A 404 means unknown, and
is not permission to send again under a new `node_id`, which could clone twice. Look
at the render before any other write.

## Undo

Undo is a version change: `set_render_version()` `{render_id, node_id: <parent_id>,
expected_current: <the clone's node_id>}`. It is refused if the render moved on
after the clone; look again rather than forcing it. In the trial this returned the
picture exactly: the panorama after undo was byte-identical to the one before the
clone, and the clone version stayed in the versions list, no longer current (record
1.5, step 33). If `head_advanced` was false, the clone was saved but did not become
current; look before deciding anything.
