# hextile.edit.depinch
kind: tool
synopsis: Stretches the pinched area at one pole of a saved render (north or south) and saves the result at once as a new current version; nothing is overwritten; undo with set_render_version.

## What it does

`apply_render_depinch` bakes the De-Pinch tool on one saved version of a render.
It works on one pole: `north` (straight up) or `south` (straight down). It
spreads the picture near that pole so a swirl or knot where all the edges meet
is pulled open. It does not repaint or invent anything; it moves existing
pixels. The size stays the same (6400x3200 in, 6400x3200 out in the trial).

The result is saved straight away as a new version whose parent is the version
you named, and it becomes the current version. The parent file is not changed.
There is no job, no progress and no cancel.

## Use it when / not when

- Use it when the user sees a pinched, swirled or smeared point straight up or
  straight down. An agent may reach for it on its own judgment because it
  repairs rather than restyles, on a picture the person asked it to make or
  finish, and then says what it did. On any other picture, ask first.
- Not on a pole that already looks fine. In the trial the sky straight up had
  no visible pinch, and De-Pinch north did harm (see When it goes wrong).
- Not on a loose image file: the desktop De-Pinch tool promotes a file into a
  new render; the MCP apply needs a saved render.

## Needs

The plugin `hextile.edit.depinch` enabled (preference `edit_depinch_enabled`,
on by default). `get_plugin_catalog {}` shows its `bake` operation and any
blocker. When it is off, the apply is refused with
`plugin_operation_unavailable`; the list call still works. A licence is needed
(`license_required` otherwise).

## Takes and gives

Takes: `render_id` and `parent_id`, the exact version to work from (use the
current one unless you mean to branch). Gives: `{render_id, parent_id,
node_id, width, height}`. `node_id` is the new current version.

## Calls

- `apply_render_depinch {"render_id": "knemy9sf", "parent_id": "c3961a01110e", "pole": "north", "strength": 0.45, "curve": 4.5}`
  returned node `8016e7b83c3f`, 6400x3200, in 10.1 s.
- `list_render_depinches {"render_id", "parent_id"?, "node_id"?, "limit"?, "after_node_id"?}`
  lists saved De-Pinch versions newest first with every saved setting.
- `look_at_render {"render_id", "views": ["panorama", "around"]}` shows the
  picture and the `Versions:` list, with `(current)` on the active one.
- `set_render_version {"render_id", "node_id": <earlier>, "expected_current": <current>}` is the undo.

## Controls

- `pole`: `north` or `south`; default `north`.
- `strength`: 0 to 1, required. The trial used 0.45 (the recipe's example).
- `curve`: 1 or more, required. The trial used 4.5. How it shapes the falloff
  was not tested beyond that one value.
- `radius`: above 0 up to 1; default 1. The trial used the default. The recipe
  example uses 0.6. A smaller radius was not tested; see below for what radius
  1 did.
- `output_format`: `png` (default) or `jpg`. A sibling `.jpg` was also written
  for each trial version.

## Cost

10.1 s for north, 9.5 s for south on a 6400x3200 render. The list call and the
undo each took about 0.1 s or less.

## When it goes wrong

The trial picture: a rocky harbour at dusk with a cliff, two lighthouses, a
white village with red roofs and boats. Straight down there was already a
swirled knot of rock. Straight up was smooth cloud with no visible pinch.

- North, strength 0.45, curve 4.5, radius 1: the whole scene was dragged
  down. The horizon fell from about 45% down the panorama to about 67%. In the
  front and left views the horizon became a low, strongly curved dome, and
  straight down the village and coast were squeezed into a little-planet ring.
  The sky straight up looked much as before. On this picture it was damage, not
  a repair.
- South, same values, applied on top of the north result: the horizon went
  back to about where it started and the views looked close to the original.
  The swirled knot straight down was still there. South alone on the original
  was not tested, so whether it fixes that knot is not known.
- So with radius 1 the change reaches the horizon: De-Pinch can trade a
  cleaner pole for a moved or bent horizon. The `around` views show that trade;
  whether it is worth keeping is a judgment on this picture, and undo is one call.

## Stopping and recovering

The apply is one call with no job and no cancel. If the reply is lost, do not
apply again. Call `list_render_depinches` with the same `render_id` and
`parent_id`; a row there may be the saved version. Only a row whose settings match what you
sent and that is newer than your attempt is likely yours: an earlier apply on
the same parent can look alike. `look_at_render` shows which
version is current. An empty page after a lost reply does not prove the write
failed; report the doubt to the user rather than repeating the write.

## Undo

Before applying, note the current version (from `look_at_render`). To undo, call
`set_render_version` with that version as `node_id` and the new version as
`expected_current`. In the trial, after north then south, one call (`node_id`
`c3961a01110e`, `expected_current` `c312f61990a4`) answered "Version
c3961a01110e is now current." in 0.1 s, and the original file's hash was
unchanged after all undos. The undone versions stay in the list as history. If
the render changed since you looked, the undo is refused with "Not changed": the
person may have added work on top, or switched to a sibling or an earlier
version. Look at which version is current now, and get the person's agreement
before replacing their selection, since your undo would set aside whatever they
chose.