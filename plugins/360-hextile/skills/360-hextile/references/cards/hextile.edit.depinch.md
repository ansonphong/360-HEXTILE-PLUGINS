# hextile.edit.depinch
kind: tool
synopsis: Stretches the pinched area at one pole of a saved render (north or south) and saves the result at once as a new current version; nothing is overwritten; undo with set_render_version.

## What it does

`apply_render_depinch` bakes the De-Pinch tool on one saved version of a render.
It works on one pole: `north` (straight up) or `south` (straight down). Use
De-Pinch when a compressed cap needs to spread. It does not repaint or invent
anything; it moves existing pixels. It only ever spreads pole rows outward: it
magnifies whatever is painted at the pole and can never shrink it. The size
stays the same (6400x3200 in, 6400x3200 out in the trial).

The result is saved straight away as a new version whose parent is the version
you named, and it becomes the current version. The parent file is not changed.
There is no job, no progress and no cancel.

## Use it when / not when

- Use it when the user sees a pinched, swirled or smeared point straight up or
  straight down. An agent may reach for it on its own judgment because it
  repairs rather than restyles, on a picture the person asked it to make or
  finish, and then says what it did. On any other picture, ask first.
- Not on a pole that already looks fine. In the trial the sky straight up had
  no visible pinch, and De-Pinch north did harm (see When it goes wrong). Judge
  the pole on the 0–3 scale below first; a severity 1 pole is often best left
  alone.
- Not on a loose image file: the MCP apply needs a saved render. For an
  existing seed variation, use `POST /api/renders/promote-source` with
  `batch_id` and `image_id` to get a saved render for Spot or De-Pinch. For a
  workflow that takes a file, use the variation's `path`. Upscale when you need
  more pixels. The tested upscale's `Hextile_20_2K` rejects tile `try_edit`
  template overrides.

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
- `strength`: 0 to 1, required. The trial used 0.45 (the recipe's example);
  at radius 0.4 that dose barely changed a swirl or a painted dot. On
  LatentLabs A4 south alone, 0.8 / 3 / 0.6 improved the swirl and the horizon
  looked level. The two doses changed all three settings.
- `curve`: 1 or more, required. The early trial used 4.5; the measured dose
  that worked on a sev-2 swirl used 3.
- `radius`: above 0 up to 1; default 1. It is a share of the **whole image
  height** from that pole: 0.5 is the horizon, 1 reaches the far pole. Use
  radius at or below 0.4 when the horizon must stay untouched. Radius 1 moved
  the horizon in the earlier trial. A level-looking horizon in one run does not
  establish that its position stayed fixed: compare the pole and the horizon
  with the parent before keeping a result.
- `output_format`: `png` (default) or `jpg`. A sibling `.jpg` was also written
  for each trial version.

## Judging the pole: the 0–3 scale

Look straight up and straight down at `{yaw 0, pitch -90}` and `{yaw 0,
pitch 90}`, `fov 90`, before choosing any dose:

- **0 clean**: no fault. Flux D3b north, night sky; C3 render `ye81p94t` had
  both poles clean.
- **1 faint**: a faint ring or swirl you notice only looking for it (Flux south
  clouds; LatentLabs A4 north rings on `9xp2xstx`; Redmond D1 south). Leave it.
- **2 clear swirl**: a clear swirl with a small knot at the centre (LatentLabs
  A4 south on `9xp2xstx`). Redmond C1 south (`ch4vvdyk`) has a painted dot in
  the swirl: it grew slightly under De-Pinch.
- **3 dark knot**: a dark knot with streaks, or a painted shape where
  everything meets (Redmond C1 north dark dot + radial shards, `ch4vvdyk` /
  `8rmnn2qt`; Redmond D1 north black star).
- **Stretched, not pinched**: long streaks pointing at the pole with no knot
  (B1 render `aash2x8b` south: a water disc with masts and reflections running
  radially into a point). Radial streaks converge because longitude is never
  touched, so De-Pinch does not remove them.

## What it can and cannot do (measured)

- **Severity 2 swirl, good dose:** on LatentLabs A4 south alone (`9xp2xstx`,
  sev 2), strength 0.45 / curve 4.5 / radius 0.4 (`befb9f1d8895`) almost no
  change. Strength 0.8 / curve 3 / radius 0.6 (`40d0eb7b52a3`, branched from
  the same parent) opened the swirl into broad smooth shapes, thinned the knot,
  and the horizon looked level in the panorama. Sev 2 → 1; kept. Compare the
  pole and the horizon with the parent before keeping a result.
- **Painted dot remained:** Redmond C1 north (`8rmnn2qt`, sev 3). Strength
  0.45 / curve 4.5 / radius 0.4 (`9278e511c609`): the horizon was unchanged in
  `around`, streaks were pushed outward, and the dark dot stayed (slightly
  larger). Sev 3 → 2. De-Pinch moves pixels and cannot remove a painted dot.
- **Radial streaks, no help:** B1 `aash2x8b` south, strength 0.5 / curve 2.5 /
  radius 0.3 (`17d6a5a44094`): disc grew, radial streaks unchanged, buildings
  at pitch 40 bent into a little-planet curve. Undone with `set_render_version`.
- **Painted dot repair:** For one painted dot that needs repair, a targeted
  Spot is a candidate. On C1 north, pitch -90, fov 90, strength 0.75, the
  original style words plus "even pale grey sky" removed the dot and left a
  soft haze in kept variation `e1918312cc75`. The narrower Spot trials left a
  dark centre. T3 `drp4hs8e` softened the dot when a whole-sphere pass was
  useful. Clone Spot remains untested and requires the person's yes.
- **A 12-tile pass dissolved it:** T3 `drp4hs8e` (SD 3.5, 0.66, guidance 10,
  on the same upscale) turned the north black dot into a smudge (sev 3 → 1);
  the south dot stayed as a graphic eye and reads as design.

## The pole loop

1. Judge both poles on the 0–3 scale. Severity 1: leave it.
2. Use De-Pinch when a compressed cap needs to spread (a painted dot or swirl is
   paint, not compression: Spot it instead), using radius at or below 0.4 when the
   horizon must stay untouched. On LatentLabs A4 south alone, 0.8 / curve 3 /
   radius 0.6 improved the swirl and the horizon looked level.
3. Compare the pole **and** the `around` row for horizon height with the
   parent. If the horizon moved, undo with `set_render_version`.
4. Severity 3 or a painted knot/dot: For one painted dot that needs repair, a
   targeted Spot is a candidate (see above). Clone Spot remains untested and
   requires the person's yes.
5. Then do the other pole.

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