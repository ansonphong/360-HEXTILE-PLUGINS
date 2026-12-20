# hextile.edit.mirror
kind: tool
synopsis: Makes a saved 360 render symmetric; in fold mode keeps the half facing an axis and replaces the other half with its reflection; a strong look, use only when asked; saves at once as a new current version; undo with set_render_version.

## What it does

`apply_render_mirror` bakes Spherical Mirror on one saved version. You give an
axis (`axis_yaw`, `axis_pitch`). With `mode` `fold`, the only mode tested, the
half of the sphere around that axis is kept and the opposite half is replaced by
its mirror image: a symmetric, ink-blot world, with half of the original picture
thrown away. `reflect` is also accepted; what it does was not tested.
Size stays the same (6400x3200 in and out in the trial).

The result is saved straight away as a new version whose parent is the version
you named, and it becomes current. The parent file is not changed. There is no
job, no progress and no cancel.

## Use it when / not when

- Use it only when the person asks for a mirrored or symmetric look. It is a
  style choice, not a repair. The tool description says "Only when the user asks for this look".
- Not to clean up or improve a scene: it duplicates and deletes content.
- Pick the axis so the subject sits in the kept half, away from the mirror
  line. Anything on the mirror line is doubled into a twin.

## Needs

The plugin `hextile.edit.mirror` enabled (preference `edit_mirror_enabled`, on
by default). `get_plugin_catalog {}` shows its `bake` operation and any
blocker. When it is off, the apply is refused with
`plugin_operation_unavailable`; the list call still works. A licence is needed.

## Takes and gives

Takes: `render_id`, `parent_id` (the exact version to work from), `mode`,
`axis_yaw`, `axis_pitch` (all required). Gives: `{render_id, parent_id,
node_id, width, height}`; `node_id` is the new current version.

## Calls

- `apply_render_mirror {"render_id": "knemy9sf", "parent_id": "c3961a01110e", "mode": "fold", "axis_yaw": 0, "axis_pitch": 0}`
  returned node `f28491cc26aa`, 6400x3200, in 27.4 s.
- `list_render_mirrors {"render_id", "parent_id"?, "node_id"?, "limit"?, "after_node_id"?}`
  lists saved Mirror versions newest first with `mode` and the axis, even
  while Mirror is switched off.
- `look_at_render {"render_id", "views": ["panorama", "around"]}` shows the
  picture and the `Versions:` list, with `(current)` on the active one.
- `set_render_version` is the undo.

## Controls

- `mode`: `fold` or `reflect`. Only `fold` was tested; how `reflect` differs
  is not tested.
- `axis_yaw`: degrees, wrapped by the APP to (-180, 180].
- `axis_pitch`: degrees, -90 to 90. A pitch away from 0 tilts the mirror; not
  tested.
- `output_format`: `png` (default) or `jpg`.

There are no defaults for mode or axis; the trial used `fold`, 0, 0.

## Cost

27.4 s for a 6400x3200 render. The undo took 0.1 s.

## When it goes wrong

What `fold` with axis 0, 0 did to the trial picture (a rocky harbour at dusk
with a cliff, two lighthouses and a white village):

- The front half was kept and the back half became its mirror image. The front
  and back views were mirror copies of each other.
- The mirror lines ran through the left and right views and both poles. The
  cliff became a symmetric block with a central cleft where its two copies met,
  and the village became twin halves around a doubled tower. Rocks below
  formed ink-blot patterns.
- Both lighthouses stood in the back half, so they vanished: the cliff top was
  bare grass. Check that nothing the user cares about sits in the half that is
  thrown away.
- The horizon stayed level and no break was visible at the seam.
- As a look it worked only as an obvious symmetric effect; it is clearly not
  a subtle change.

## Stopping and recovering

The apply is one call with no job and no cancel. If the reply is lost, do not
apply again. Call `list_render_mirrors` with the same `render_id` and
`parent_id`; a row there may be the saved version. Only a row whose settings match what you
sent and that is newer than your attempt is likely yours: an earlier apply on
the same parent can look alike. `look_at_render` shows which
version is current. An empty page after a lost reply does not prove the write
failed; report the doubt to the user before another bake.

## Undo

Before applying, note the current version (from `look_at_render`). To undo, call
`set_render_version` with that version as `node_id` and the new version as
`expected_current`. In the trial (`node_id` `c3961a01110e`, `expected_current`
`f28491cc26aa`) it answered "Version c3961a01110e is now current." in 0.1 s, and
the original file's hash was unchanged after all undos. After a `fold`,
mirroring again cannot bring back the thrown-away half; only going back to the
earlier version can. The undone version stays in the list as history. If the
render changed since you looked, the undo is refused with "Not changed": the
person may have added work on top, or switched to a sibling or an earlier
version. Look at which version is current now, and get the person's agreement
before replacing their selection, since your undo would set aside whatever they
chose.