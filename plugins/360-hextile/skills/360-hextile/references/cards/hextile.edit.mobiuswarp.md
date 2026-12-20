# hextile.edit.mobiuswarp
kind: tool
synopsis: Warps a saved 360 render around an aim point (zoom in or out, optional roll and twist) so one area grows and the opposite shrinks; use only when asked; saves at once as a new current version; undo with set_render_version.

## What it does

`apply_render_mobius_warp` bakes the Möbius Warp tool on one saved version. It
is a sphere-to-sphere warp: you aim at a point (`yaw`, `pitch`) and give a
`zoom`. Above 1, the area around the aim grows and pushes outward, and the
point opposite the aim is squeezed. Optional `twist` swirls the picture
around the aim. Nothing is repainted; existing pixels move. Size stays the
same (6400x3200 in and out in the trial).

The result is saved straight away as a new version whose parent is the version
you named, and it becomes current. The parent file is not changed. There is no
job, no progress and no cancel.

## Use it when / not when

- Use it only when the person asks for this look: a warped, zoomed or swirled
  sphere. It is a style choice, not a repair. The tool description says
  "Only when the user asks for this look".
- Not to "zoom in" like a camera: the whole sphere is still shown, so what
  grows on one side is paid for by squeezing the other side.
- A gentle zoom keeps the scene readable; strong zoom or twist was not tested.

## Needs

The plugin `hextile.edit.mobiuswarp` enabled (preference
`edit_mobius_warp_enabled`, on by default; note the id has no underscore and
the preference has one). `get_plugin_catalog {}` shows its `bake` operation
and any blocker. When it is off, the apply is refused with
`plugin_operation_unavailable`; the list call still works. A licence is needed.

## Takes and gives

Takes: `render_id`, `parent_id` (the exact version to work from), `yaw`,
`pitch`, `zoom` (all required). Gives: `{render_id, parent_id, node_id, width,
height}`; `node_id` is the new current version.

## Calls

- `apply_render_mobius_warp {"render_id": "knemy9sf", "parent_id": "c3961a01110e", "yaw": 0, "pitch": 0, "zoom": 1.25}`
  returned node `729792d8a845`, 6400x3200, in 27.2 s.
- `list_render_mobius_warps {"render_id", "parent_id"?, "node_id"?, "limit"?, "after_node_id"?}`
  lists saved versions newest first with every setting, defaults filled in.
- `look_at_render {"render_id", "views": ["panorama", "around"]}` shows the
  picture and the `Versions:` list, with `(current)` on the active one.
- `set_render_version` is the undo.

## Controls

- `yaw`, `pitch`: the aim, in degrees. The trial aimed at the front (0, 0).
- `zoom`: above 0. 1.25 was the only value tested. Below 1 was not tested.
- `roll`: degrees, default 0. Not tested.
- `twist`: degrees, default 0. `twist_reach` default 0.5 (the APP clamps it to
  0 to 1), `twist_core` default 0 (clamped to 0 up to reach), `twist_curve`
  `smooth` (default), `linear`, `soft` or `sharp`. None of the twist settings
  was tested.
- `output_format`: `png` (default) or `jpg`.

## Cost

27.2 s for a 6400x3200 render. The undo took 0.1 s.

## When it goes wrong

What yaw 0, pitch 0, zoom 1.25 did to the trial picture (a rocky harbour at
dusk with a cliff, two lighthouses and a white village):

- The change was gentle. Things near the front grew a little and slid outward:
  in the panorama the small village moved left and grew slightly, and the
  lighthouse cliff moved further right, toward the back. The village behind
  the viewer looked a little smaller.
- The horizon stayed near its old height but curved a little more in the side
  views. The sky straight up and the swirled rock straight down looked much as
  before. No seam or break was visible.
- At this setting most viewers would not notice the change without a side by
  side. If the person wants a visible effect, more zoom or some twist is
  needed, and those were not tested.

## Stopping and recovering

The apply is one call with no job and no cancel. If the reply is lost, do not
apply again. Call `list_render_mobius_warps` with the same `render_id` and
`parent_id`; a row there may be the saved version. Only a row whose settings match what you
sent and that is newer than your attempt is likely yours: an earlier apply on
the same parent can look alike. `look_at_render` shows which
version is current. An empty page after a lost reply does not prove the write
failed; report the doubt to the user rather than repeating the write.

## Undo

Before applying, note the current version (from `look_at_render`). To undo, call
`set_render_version` with that version as `node_id` and the new version as
`expected_current`. In the trial (`node_id` `c3961a01110e`, `expected_current`
`729792d8a845`) it answered "Version c3961a01110e is now current." in 0.1 s, and
the original file's hash was unchanged after all undos. Warping back with the
opposite settings would resample twice; going back to the earlier version
returns the untouched original. The undone version stays in the list as history.
If the render changed since you looked, the undo is refused with "Not changed":
the person may have added work on top, or switched to a sibling or an earlier
version. Look at which version is current now, and get the person's agreement
before replacing their selection, since your undo would set aside whatever they
chose.