# hextile.reframe
kind: tool
synopsis: Cuts a flat framed picture (a shot) from a saved 360 render at a chosen projection, fov, pan, tilt and roll; saves at once as a shot file; adds no version and leaves the render unchanged; no open viewer needed.

## What it does

`capture_reframe_shot` looks into one saved version of a render as a camera
would and saves what that camera sees as a flat picture, called a shot (the
APP calls it a Quick Shot). The sphere is not edited. No version is added, the
current version stays current, and the render file is not touched. No viewer
has to be open in the APP.

The call answers once, with the saved shot record or a refusal. There is no
job id, no progress and no cancel.

## Use it when / not when

- Use it for a flat still from the 360: a thumbnail, a poster crop, a view to
  show the person, or a way to check one direction at a known pose.
- Because it changes nothing in the render, it is a low-risk way to look.
- Not to change the 360 itself; the edit tools (Offset and the others) do that.
- Not for a full-size framed export file on its own; see Calls.

## Needs

The plugin `hextile.reframe` with its `capture-shot` operation; preference
`edit_reframe_enabled`. `get_plugin_catalog {}` shows `hextile.reframe#tool`
and whether capture is available, or why not. Saved shots stay listable,
readable and deletable when fresh capture is off.

## Takes and gives

Takes, all required except `jpeg_quality`: `render_id`, `source_node_id` (the
exact version to look into), `projection`, `width`, `height`, `fov`, `pan`,
`tilt`, `roll`, `encoding`. Gives the shot record: `id` (12 hex), `file`,
`created_at`, `source_node_id`, `projection`, `pan`, `tilt`, `roll`, `fov`,
`width`, `height`, `encoding`, `jpeg_quality`.

## Calls

- `capture_reframe_shot {"render_id": "knemy9sf", "source_node_id": "c3961a01110e", "projection": "gnomonic", "width": 1920, "height": 1080, "fov": 90, "pan": 0, "tilt": 0, "roll": 0, "encoding": "jpg"}`
  saved shot `13216e1b9e5a` in 1.3 s, with `jpeg_quality` null. The render
  got no new version.
- `list_reframe_shots {"render_id", "limit"?, "after_shot_id"?}` lists shots
  newest first, 50 by default (1 to 100). Continue with `next_after_shot_id`.
  A `stale_cursor` refusal means start again from the first page.
- `read_reframe_shot {"render_id", "shot_id", "variant"?}`: `metadata` (the
  default) gives the record; `preview` gives a JPEG at most 512 px on the long
  edge. The preview is for looking, not the full shot.
- `delete_reframe_shot {"render_id", "shot_id"}` removes one shot.
- A full framed file goes through `preflight_file_export` (`render_id`,
  `source_node_id`, which must be the render's head, `folder_path`, `output_name`
  with its extension, `projection`, `encoding`; writes nothing, returns
  `source_revision`, `output_fingerprint`, exact paths and blockers), then
  `export_render_file` with the same arguments plus that `source_revision` and
  `output_fingerprint`, and only with fresh approval from the person, as its tool
  description requires. Carry the shot's framing through both calls: `width`,
  `height`, `fov` (horizontal, degrees), `pan`, `tilt` and `roll`. It never overwrites. Use `rectilinear` there for a
  gnomonic shot, and `stereographic` as is. This export path was not tested.

## Controls

- `projection`: `gnomonic` is an ordinary flat camera view, where straight
  lines stay straight. `stereographic` is the other choice; not tested.
- `fov`: horizontal field of view in degrees, above 0 and up to 360. 90 shows
  about a quarter turn of the panorama across the frame.
- `pan`: turn left or right. `tilt`: look up or down. `roll`: spin the frame
  around the view direction. All in degrees. Only 0, 0, 0 was tested, so which
  sign goes which way is not tested.
- `width`, `height`: shot size in pixels, each 1 to 16384, and together no
  more than 16384 x 8192 pixels. The ratio sets the frame shape (1920x1080 is
  16:9).
- `encoding`: `jpg` or `png`. `jpeg_quality` 1 to 100 is optional.

## Cost

Capture took 1.3 s for a 1920x1080 JPEG from a 6400x3200 render. The preview
read took 0.1 s.

## When it goes wrong

- Size past the limits is refused with `invalid_arguments`.
- A missing render answers 404; a failed write to disk answers 507.
- What the tested shot looked like: gnomonic, fov 90, level pose on a harbour
  scene. It matched the front view of the 360 (sea and boats on the left, the
  cliff with red roofs at the right), upright, with no roll. The horizon bowed
  gently, the same as the front view of the panorama itself, because the sea
  horizon in that render sits a little above the middle line. That is the
  picture, not a tilted camera.
- Other projections, fovs, poses and PNG were not tested.

## Stopping and recovering

There is nothing to stop. If a capture reply is lost
(`reframe_shot_outcome_unknown`), do not capture again straight away. List the
shots for the render, then read the likely match and compare its source
version, pose, size and time with what you sent. Two identical shots taken
close together can be hard to tell apart; tell the person about that doubt
rather than guessing. A capture repeated by mistake only adds a second shot
file; it never changes the render.

## Undo

The render needs no undo: a shot never changes it. A shot you do not want can
be deleted, but only after the person says yes to that exact shot (give its id
or show its preview). Deleting a shot that is already gone still answers
success. If a delete reply is lost, read the same shot to see whether it is
gone before trying again.
