# spot
kind: tool
synopsis: Repaints one round place on a saved render, aimed by yaw, pitch and field of view; takes a render and one of its versions; gives a draft to keep or discard (1-4 variations); nothing changes until a keep.

## What it does

A Spot paints a circle of the sphere again with diffusion, at the direction and
field of view you give, and feathers the change out to nothing at its edge. Your
prompt says what belongs there. Nothing outside the circle is repainted, though one
recorded keep returned a smaller whole picture (see When it goes wrong). The
result is a draft beside the current version; the picture itself only changes when
you keep one.

The repaint is drawn at about 1024 px across (fact sheet, make-360 quote). That one
number is why field of view matters (see Controls).

## Use it when / not when

- A face, object, seam, pole or artefact that is wrong or unclear; a subject that
  should be added at one place.
- Not for a whole region's texture (a tile is the matching unit), not for moving a
  subject around the sphere, and not for copying a good detail elsewhere (Clone
  Spot does that without diffusion).

## Needs

- A diffusion model family. A render whose last step was an upscale remembers none
  and refuses with `Spot Edit needs a diffusion pipeline; refusing architecture
  'realesrgan'`; send `"pipeline": "sdxl"` (or the family the scene was made with)
  under a new `edit_id` (record 1.5, `t15-spot30`).
- A licence (402 otherwise) and a free graphics card.
- The current version id from your last look, as `expected_current`.

## Takes and gives

Takes: a render and one of its versions (the current one). Gives: a draft to keep or
discard. `try_edit` returns a `before` picture, one picture per variation, and per
variation its seed and draft `node_id`.

## Calls

- `look_at_render()` with `render_id` and 1-6 `views` (`"panorama"`, `"around"` or
  `{yaw, pitch, fov}`). Returns pictures, `Version looked at`, the `Panorama:` size
  and recent versions; drafts are marked `(draft)`. Saves nothing.
- `try_edit()` with `render_id`, `edit_id` (yours, `[A-Za-z0-9_-]`, up to 64),
  `target {"kind":"spot","yaw","pitch","fov"}`, `prompt`, `expected_current`, and
  optional `variations`, `strength`, `pipeline`, `seed`. The same call with only
  `render_id` and `edit_id` polls; it never starts twice. Reusing an `edit_id` with a
  different body is refused.
- `finish_edit()` with `render_id`, the same `edit_id`, `action` (`keep`, `discard`
  or `cancel`) and, when keeping from several, `variation` (1-4, counted from 1).
- `set_render_version()` to go back (Undo).

## Angles

`yaw` 0 is the front (centre of the panorama), positive to the right, 180 is the
seam. `pitch` positive looks down, negative up; 90 is straight down. Directional
prompt tiles count yaw from the seam instead (yaw + 180). `describe_image()` needs
the person's approval for local GPU use; where its crop yaw starts was not checked.

## Controls

- **fov** (5-170) sets both what is repainted and how much detail it can hold. The
  repaint is about 1024 px across, so the matching fov at panorama width W is
  2 x atan(3217 / W): about 115 at 2048, 76 at 4096, 53 at 6400, 43 at 8192. Wider
  than that, the repaint is thinner than its surroundings; narrower, it holds more
  detail than the picture around it but sees little of the scene. Aim a little wider
  than the thing itself, since the edge feathers away.
- What fov did in the trial (R, 6400 wide, same aim, same prompt asking for a chapel,
  strength 0.45, one variation each, eye check `trials/1.5/eye.md`): fov 30 only
  cleaned up windows and roofs; fov 60 half-followed the prompt; fov 100 placed the
  new building. A narrow Spot has no room to add an object at a gentle strength.
- **strength** 0-1. Left out, the render's own (often gentle). The tool's own
  guidance: 0.5-0.6 reshapes, 0.75-0.85 paints something new. If every variation
  looks like the before, the strength is the lever, not a repeat.
- **variations** 1-4. They run one after another, so four take about four times one.
- **prompt** is local: name what is in this place, plus the scene's light and haze
  so the new thing does not look pasted in.
- **Saying what is there works better than what is not.** "Perfectly clear empty dawn sky ... no
  clouds, no moon, no stars" painted moons; "plain smooth gradient of muted slate blue, soft even
  haze, blank uniform air" gave the empty sky (`4387a271`). In a glasshouse roof full of stray glows, asking for dark sky added
  more moons, while one named light worked (`b1eefe3d`, a full moon in cloud) and so did
  covering the place (`9ff71c00`, hanging ferns).
- **A tiny Spot on empty sky can still paint a thing.** Once, at fov 14 and 0.8, plain sky
  words turned a small white dot into a bigger moon (`2gwh2ard`, discarded). Two other ways for
  a speck on an even sky: a gentler Spot, or Clone Spot, which copies clean sky over it and
  invents nothing (it saves at once, so it needs the person's yes first).
- **Straight up through branches resisted.** Four variations at fov 70-75 and 0.75-0.8, asking
  for open sky, gave giant flowers and a small landscape in the sky; all were discarded and the
  slight tangle kept (`ywdd16tj`). On the same picture a gentler 0.65 at fov 55 mended a hard
  ledge in the water (`ebaa719f`), perhaps because the surroundings already showed what belonged.
- **A floor Spot can stop matching its neighbours.** At fov 75 and 0.75 the new ground
  came out bluer and smoother, with bigger stones than the rocks around it (`8d0e75a6`).
  Name the neighbours' colour and stone size, and judge the rim, not just the middle.

## Cost

Trial 1.5, SDXL, 6400x3200, one variation: 11.6-11.9 s warm; the first call of the
session took about 29 s and needed one poll. At 2048x1024: about 9.6 s. The record
does not name the graphics card or memory. The preview is the draft itself at
reduced size, so it is faithful in content but cannot show softness at full size.

## When it goes wrong

- **Size dropped after a keep.** In trial 1.5 the render's pass was 6400x3200 but
  its config output said 2048x1024; the kept Spot version came out 2048 x 1024
  (`t15-spot100`). In trial 1.4c, where the config output was 6400x3200, a kept Spot
  stayed 6400 x 3200 (`k1-boat-spot-1`). Why: Spot sizes its result from the
  version's recorded size, or from Output (`output_width` / `output_height`) when
  Output is larger. In trial 1.5 the pass's picture was 6400 wide but its record
  said 2048, Output's value, so the keep came out 2048. The app's "Same as
  Input" sets Output to the picture's own size. Before a Spot edit, compare
  Output with the `Panorama:` size. If Output is smaller and the person did not
  ask for a smaller picture, set Output to the picture's size first (what "Same
  as Input" does), so the picture keeps its size. Change Output to any other
  size only when the person asks for one. Read the
  `Panorama:` line after every keep and compare it with the version before.
- The new object lands off the aim point: in `t15-spot100` the building sat near the
  bottom of the changed area. Check the subject is whole and not clipped by the edge.
- `head_moved` on start: `expected_current` was not the current version (trial:
  `t15-wrong-exp`); nothing started and nothing was recorded (a later poll answered
  `not_found`). Look again and decide on the picture as it is now.
- `busy`: nothing started; wait and send the full call again (the short poll form
  answers `not_found`). `cancelled` when you did not cancel: the person pressed Stop,
  which ends the whole request, retries included, until the person says otherwise. `taken_by_user` on keep: the person kept, reworked or
  removed the draft; look again.

## One open edit per render

Starting an edit on a render discarded another agent edit that was ready on it,
without asking. In the trial, `t15-e1` was ready; starting `t15-e2` on
the same render turned it to `discarded`, and a later keep of `t15-e1` answered
`discarded` with no error and changed nothing (record 1.5, step 3). What happens while
another edit is still rendering was not recorded; the tool says a busy GPU answers
`busy`, so that start may simply be refused. So finish your
own edit by its `edit_id` (keep or discard) before starting the next one. If the
versions list shows drafts you did not make, another edit may be open; starting
yours could throw it away. Do not discard or override an edit you cannot identify as
yours; ask the person.

## Stopping and recovering

`finish_edit()` `cancel` stops a running edit and deletes its drafts; if the card is
still finishing, the reply says so and it frees shortly. After a lost reply, poll
with the same `render_id` and `edit_id`: a running edit reports progress, a finished
one returns its pictures. Never resend under a new id.

## Undo

A discard leaves the render as it was (trial: versions unchanged after each
discard). A keep makes the draft the current version; go back with
`set_render_version()` `{render_id, node_id: <version before>, expected_current:
<the kept version>}`. It is refused if the render moved on; look again. The kept
version stays in the list. A kept Spot is also the version a later workflow is fed:
its own file is `get_status()` `output_path` after the keep (trial 1.4c).

## A working habit

One experienced user repairs place by place: about four variations, judge them, keep
one. Spot is their tool for places that are still unclear after the tile work. This is a
habit worth knowing, not a rule.

## A detail sweep after a tile pass

A tile pass at middle strength keeps the layout but melts small built things: houses,
boats, windows and faces come out soft, bent or half-dissolved. The person rarely asks
for each one; they want the picture to hold up when they look around. So after a pass
that is otherwise good, look for these places and repair them one by one with Spot,
as much as the job's budget allows.

- Find them: `look_at_render` with `around`, then close views (fov 30-45) wherever
  something small and man-made, or a figure, sits. Melted roofs, windows that do not
  line up, doubled walls and shapes that turn into pattern are the signs. Skip what
  reads well at normal viewing size.
- Fix each: a Spot centred on it, fov just wide enough to frame the object with a
  little ground around it (30-45), strength 0.5-0.6 (reshape, keep placement), the
  object named first in the prompt and the run's same Style Prompts after it, 2
  variations. Keep the one that is crisp and still sits in its surroundings; discard
  if none beats the current version.
- Budget: a quick job checks the few things at eye level in front of the viewer; a
  careful job sweeps the whole horizon; a finished piece also checks the poles. Each
  spot costs about 20 s per variation. Say how many places you fixed and which you left.

Evidence: SD 2.1 512 + Mishi Pastel LoRA pass `vpf94dc2` (Art Nouveau valley) left
the hillside farmhouses distorted. One Spot at yaw -150, pitch 3, fov 40, strength 0.55,
prompt "two small whitewashed farmhouses with steep terracotta roofs and dark windows
on a terraced hillside" + the run's Art Nouveau Style Prompts, 2 variations, about 40 s.
Variation 2 (version 19b956beca89) was kept: clean roofs, chimneys and windows, no
visible edge. The person called it a good technique and asked that agents do this
sweep as part of their review.
