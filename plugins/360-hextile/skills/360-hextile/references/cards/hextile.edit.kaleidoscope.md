# hextile.edit.kaleidoscope
kind: tool
synopsis: Turns a saved 360 render into a repeating kaleidoscope pattern (radial slices or a spherical symmetry); scene becomes unrecognisable; use only when asked; saves at once as a new current version; undo with set_render_version.

## What it does

`apply_render_kaleidoscope` bakes the Kaleidoscope tool on one saved version.
It takes one slice of the picture and repeats it, mirrored, around the sphere.
`radial` (the default) makes pie slices around an aim direction. `spherical`
uses a symmetry of the whole sphere chosen by `preset`. The result is a
pattern, not a scene. Size stays the same (6400x3200 in and out in the trial).

The result is saved straight away as a new version whose parent is the version
you named, and it becomes current. The parent file is not changed. There is no
job, no progress and no cancel.

## Use it when / not when

- Use it only when the person asks for a kaleidoscope or pattern look. It is a
  style choice, not a repair. The tool description says "Only when the user asks for this look".
- Not as a default or a "let's see" try: with all settings left at default on
  the trial picture, the scene was destroyed (see below).
- Which slice of the picture is repeated decides everything. The defaults
  picked mostly bare rock on the trial picture. `source_angle` and `phase`
  are the other angle settings; what they change was not tested.

## Needs

The plugin `hextile.edit.kaleidoscope` enabled (preference
`edit_kaleidoscope_enabled`, on by default). `get_plugin_catalog {}` shows its
`bake` operation and any blocker. When it is off, the apply is refused with
`plugin_operation_unavailable`; the list call still works. A licence is needed.

## Takes and gives

Takes: `render_id` and `parent_id` (required); every other setting has a
default. Gives: `{render_id, parent_id, node_id, width, height}`; `node_id` is
the new current version.

## Calls

- `apply_render_kaleidoscope {"render_id": "knemy9sf", "parent_id": "c3961a01110e"}`
  (everything else default) returned node `00d8b2eec335`, 6400x3200, in 33.5 s.
- `list_render_kaleidoscopes {"render_id", "parent_id"?, "node_id"?, "limit"?, "after_node_id"?}`
  lists saved versions newest first with every setting, defaults filled in.
- `look_at_render {"render_id", "views": ["panorama", "around"]}` shows the
  picture and the `Versions:` list, with `(current)` on the active one.
- `set_render_version` is the undo.

## Controls

- `mode`: `radial` (default) or `spherical`.
- `segments`: radial only; even number 4 to 48; default 12.
- `aim_yaw`, `aim_pitch`: degrees, default 0, 0. In the trial the radial
  pattern was centred on the aim (front) and on the point opposite it (back).
- `phase`, `source_angle`: degrees, default 0. Not tested.
- `preset`: spherical only; `2_2_n`, `2_3_3` (default), `2_3_4`, `2_3_5`.
  `order_n`: `2_2_n` only, 2 to 24, default 6. Spherical mode was not tested.
- `output_format`: `png` (default) or `jpg`.

## Cost

33.5 s for a 6400x3200 render, the slowest of the five transforms in the
trial. The undo took 0.1 s.

## When it goes wrong

What the defaults (radial, 12 segments, aim 0, 0) did to the trial picture, a
rocky harbour at dusk with a cliff, lighthouses, sea and a pink sky:

- The sky, the sea horizon, the cliff and the lighthouses all disappeared.
  Almost the whole sphere became mirrored grey-brown rock texture.
- Straight ahead: a round rosette of grey-blue water ringed by repeated white
  boat shapes. Straight behind: a smaller rosette of red and white rings made
  from the red boats and roofs. Up and down: symmetric rock patterns.
- No break was visible at the seam; the back rosette ran across it cleanly.
- On this scene the default result is pointless as a picture of the place. It
  is a pattern, and a muddy one. Expect to choose the slice and segment count
  with the user and to look after each try.

## Stopping and recovering

The apply is one call with no job and no cancel. If the reply is lost, do not
apply again. Call `list_render_kaleidoscopes` with the same `render_id` and
`parent_id`; a row there may be the saved version. Only a row whose settings match what you
sent and that is newer than your attempt is likely yours: an earlier apply on
the same parent can look alike. `look_at_render` shows which
version is current. An empty page after a lost reply does not prove the write
failed; report the doubt to the user rather than repeating the write.

## Undo

Before applying, note the current version (from `look_at_render`). To undo, call
`set_render_version` with that version as `node_id` and the new version as
`expected_current`. In the trial (`node_id` `c3961a01110e`, `expected_current`
`00d8b2eec335`) it answered "Version c3961a01110e is now current." in 0.1 s, and
the original file's hash was unchanged after all undos. A kaleidoscope cannot be
reversed by another transform; only going back to the earlier version restores
the scene. The undone version stays in the list as history. If the render
changed since you looked, the undo is refused with "Not changed": the person may
have added work on top, or switched to a sibling or an earlier version. Look at
which version is current now, and get the person's agreement before replacing
their selection, since your undo would set aside whatever they chose.