# tiles
kind: tool
synopsis: Repaints one face of a render's tile template, chosen by direction; takes a render and one of its versions (with a tile template); gives a draft to keep or discard (1-4 variations); a rough test of a pass, not the pass itself.

## What it does

A tile draft repaints one face of the template the render was made with, the same
shape a tile pass would repaint there, with your prompt for that place. You aim with
a direction; the app picks the face whose centre is nearest to it. The rest of the
sphere is not repainted (but see Size after a keep), and the picture itself changes
only when you keep a draft.

It uses the same draft machinery as a Spot (`try_edit()` and `finish_edit()`); the
difference is the shape and size of what is repainted, which the template decides,
not you.

## Use it when / not when

- One weak region that should be repainted the way a pass would, without running the
  whole sphere.
- A cheap look at what a pass might do to one face before committing to the pass.
- Not for a small object, a face or an artefact at an exact place: a Spot aims and
  sizes freely. Not for the whole sphere: that is a pass.

## Needs

- A tile template on the render. An upscaled seed has one: trial render R, made by
  the builtin upscale from a seed, carried that workflow's 20-face `Hextile_20_2K`
  template in its config, and a tile draft on it worked (record 1.5, step 4).
- A diffusion model family. On a render whose last step was an upscale, the draft
  is refused until you send `"pipeline": "sdxl"` (or the scene's family) under a new
  `edit_id` (trial: `t15-tile-R` refused, `t15-tile-Rb` ran).
- A licence, a free graphics card, and `expected_current` from your last look.

## Takes and gives

Takes: a render and one of its versions (the current one). Gives: a draft to keep or
discard. The reply has a `before` picture and one picture per variation, each a
fov 100 view centred on the chosen face, plus each variation's seed and draft
`node_id`; the echoed target names the `face_index` and the face's direction.

## Calls

- `look_at_render()` to see the place and read the current version.
- `try_edit()` with `render_id`, `edit_id`, `target {"kind":"tile","yaw","pitch"}`,
  `prompt`, `expected_current`, and optional `variations`, `strength`, `pipeline`,
  `seed`. A tile target takes no `fov`. The same call with only `render_id` and
  `edit_id` polls.
- `finish_edit()` with `render_id`, the same `edit_id`, `action` (`keep`, `discard`
  or `cancel`) and, when keeping from several, `variation` (1-4, counted from 1).
- `set_render_version()` to go back after a keep.
- `get_render_config()` shows the template, strength and model the draft inherits.

Angles: `yaw` 0 front, positive right, 180 the seam; `pitch` positive looks down.

## Controls

- **Direction** picks the face, nothing more. The face's own size, roll and fov come
  from the template, so the repainted area is as large as one tile of that template:
  on R's 20-face template the change filled about half of the fov 100 preview; on a
  72-face template a face is far smaller.
- **strength** 0-1, left out means the render's own. On D1 (72 faces, its own 0.3)
  two variations changed almost nothing: one tiny object on the horizon and no trace
  of the prompt (eye check, `t15-tile-D1`). On R (20 faces, its own 0.45) the face
  was clearly reshaped (`t15-tile-Rb`). How tile size and strength trade against
  each other is in `technique.more-tiles-less-strength`.
- **prompt**: a tile hears the render's global prompt and its own authored prompts
  too, so what you write is added to that context. What belongs in each is in
  `technique.prompts-for-tile-passes`.
- **variations** 1-4, run one after another.

## How close it is to a pass

A tile draft takes a model family (`pipeline`) and a `strength`, and nothing else
from the pass you may be planning. Everything else comes from the render's own
config: its prompts, the face's own authored settings (style, directional and
semantic prompts, diffusion settings, Post Process effects, mask) and its steps. A
pass with another model, another Style Prompt, other steps or other Post Process
effects would paint differently. So a good draft says the idea works at that place;
it does not prove the pass. The record does not say which SDXL model painted
when `pipeline` was given on the upscaled render.

## Cost

Trial 1.5, SDXL, two variations: about 9.6 s on R at 2048x1024; about 40 s on D1 at
6400x3200, with one poll. The record does not name the graphics card or memory.

## When it goes wrong

- Nothing seems to change: the strength is gentle for the tile size (D1 case above).
- The face is reshaped but the prompt is not met, or it reads as an artefact: on R,
  variation 1 turned a building into a long dark slab and variation 2 into a broken
  roof with white shards; neither was a chapel, and the repainted face looked softer
  and flatter than the rocks around it. Two variations of the same call can differ a
  lot, so one variation says little.
- `head_moved`, `busy`, `cancelled` and `taken_by_user` mean what they mean for any
  draft: nothing started, wait, the person pressed Stop (the whole request ends, retries
  included), the person changed it.
- Size after a keep: the repaint is local, yet one recorded keep (record 1.5, a Spot)
  returned the whole picture at the render's config output size, 2048 wide instead
  of 6400; the cause is not yet found. Read the `Panorama:` line after a keep.

## One open edit per render

Starting an edit on a render discarded another agent edit that was ready on it,
without asking (trial: `t15-e2` discarded the ready `t15-e1`; a later
keep of `t15-e1` answered `discarded` and changed nothing). While another edit is
still rendering, the outcome was not recorded; a busy GPU answers `busy`. Finish each draft by its
own `edit_id` before the next. Drafts in the versions list that you did not make may
belong to another edit; do not throw away an edit you cannot identify as yours.

## Stopping and recovering

`finish_edit()` `cancel` stops it and deletes its drafts. After a lost reply, poll with
the same `render_id` and `edit_id`; never resend under a new id.

## Undo

A discard leaves the render as it was (trial: versions unchanged after each
discard). A kept draft is undone with `set_render_version()` to the version that was
current before, with the kept one as `expected_current`.

## A working habit

One experienced user works tile by tile: about four variations per tile, judge them, keep one,
move on; Spot then handles places that are still unclear. A convention worth
knowing, not a rule.

See also `technique.tile-blending`.
