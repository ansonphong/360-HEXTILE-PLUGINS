# hextile.edit.offset
kind: tool
synopsis: Turns a saved 360 render on the sphere (yaw, pitch, roll in degrees) so a different part faces front; the seam wraps; saves at once as a new current version; nothing is overwritten; undo with set_render_version.

## What it does

`apply_render_offset` rotates the whole sphere of one saved version. Nothing is
repainted and nothing is lost; the picture is turned so another direction
becomes the front and the left/right edge of the panorama (the seam) lands
somewhere else. Size stays the same (6400x3200 in and out in the trial).

The result is saved straight away as a new version whose parent is the version
you named, and it becomes current. The parent file is not changed. There is no
job, no progress and no cancel.

Which way it moves: in the trial, `yaw` 90 moved the scene a quarter of the
panorama width to the right, wrapping across the seam. The lighthouse went from
about 81% across the panorama to about 6%, and what had been the left view
(yaw -90: the small village and the low sun) became the front view. So a thing
at yaw a ends up at yaw a + 90. A second `yaw` 90 on top put the original
front at the back.

## Use it when / not when

- Use it to bring the subject to the front, or to move the seam off something
  important. An agent may reach for it on its own judgment because it only
  reorients, on a picture the person asked it to make or finish, and then
  says what it did. On any other picture, ask first.
- Use it before a tool that works around a fixed direction (front, a pole) so
  the area to fix sits where that tool looks.
- Not to fix a tilted horizon unless you know the tilt angle: only yaw was
  tested; `pitch` and `roll` were left at 0.

## Needs

The plugin `hextile.edit.offset` enabled (preference `edit_offset_enabled`, on
by default). `get_plugin_catalog {}` shows its `bake` operation. When it is off
the APP refuses the apply with `plugin_operation_unavailable`; the list call
still works. A licence is needed.

## Takes and gives

Takes: `render_id`, `parent_id` (the exact version to work from), `yaw` and
`pitch` (both required, degrees, finite), `roll` (default 0). Gives:
`{render_id, parent_id, node_id, width, height}`; `node_id` is the new
current version.

## Calls

- `apply_render_offset {"render_id": "knemy9sf", "parent_id": "c3961a01110e", "yaw": 90, "pitch": 0}`
  returned node `534375bbe206`, 6400x3200, in 5.8 s. The same call on top of
  that (`parent_id` `534375bbe206`) returned `6c6d26e3da9c` in 4.4 s.
- `list_render_offsets {"render_id", "parent_id"?, "node_id"?, "limit"?, "after_node_id"?}`
  lists saved Offset versions newest first with `yaw`, `pitch`, `roll`.
- `look_at_render {"render_id", "views": ["panorama", "around"]}` shows the
  picture and the `Versions:` list, with `(current)` on the active one.
- `set_render_version` is the undo.

## Controls

- `yaw`: turn left/right in degrees. Positive moved the scene right in the
  panorama in the trial.
- `pitch`: tip up/down in degrees. Required; only 0 was tested.
- `roll`: spin around the front direction; default 0; not tested.
- `output_format`: `png` (default) or `jpg`.

## Cost

5.8 s and 4.4 s for a 6400x3200 render. The undo took 0.3 s; the list call
took less than 0.1 s.

## When it goes wrong

- The seam: after yaw 90 the old seam sat in the left view, running through
  the cliff and lighthouse; no line or break was visible there at the size of
  the look pictures.
- Repeating: two 90° calls gave a clean 180° turn by eye, horizon still level,
  poles unchanged. The PNG grew smaller each time (23.2 MB, then 22.0, then
  20.8 MB), which suggests each call resamples the picture and softens it a
  little. No softening was visible at look size. Whether one 180° call is
  sharper than two 90° calls was not tested; when you know the final angle,
  one call from the original is the safer choice.
- Yaw that is not a multiple of 90 was not tested.

## Stopping and recovering

The apply is one call with no job and no cancel. If the reply is lost, do not
apply again: a second call would turn the picture a second time. Call
`list_render_offsets` with the same `render_id` and `parent_id`; a row there may
be the saved version. Only a row whose settings match what you
sent and that is newer than your attempt is likely yours: an earlier apply on
the same parent can look alike. `look_at_render` shows which version is current. An empty
page after a lost reply does not prove the write failed; report the doubt to
the user rather than repeating the write.

## Undo

Before applying, note the current version (from `look_at_render`). To undo, call
`set_render_version` with that version as `node_id` and the version that is
current now as `expected_current`. In the trial, after two offsets, one call
(`node_id` `c3961a01110e`, `expected_current` `6c6d26e3da9c`) answered "Version
c3961a01110e is now current." and the original file's hash was unchanged after
all undos. You can also undo by turning back with the opposite yaw, but that
resamples again; `set_render_version` returns the untouched original. If the
render changed since you looked, the undo is refused with "Not changed": the
person may have added work on top, or switched to a sibling or an earlier
version. Look at which version is current now, and get the person's agreement
before replacing their selection, since your undo would set aside whatever they
chose.