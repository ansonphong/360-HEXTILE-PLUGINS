# technique.reframe-film
kind: technique
synopsis: Turn a finished 360 render into a short reframe sequence with elegant pans and zooms: survey the sphere, pick three or four subjects, build smooth camera keys, check the moves, and render; with four styles and the order of authority.

A moving flat camera over one finished 360 render version. The editable item
(cameras and keys) is a **Reframe**; each render of it makes a new flat
**sequence**. Read
`get_guide(name="hextile.reframe")` for framing one still pose; pan, tilt and
field of view are the camera's turn, tilt and zoom.

## The request

> "Look around this image and make a 30-second reframe video of the major
> places of interest, with elegant pans and zooms and nice framing."

## Worked example

| Step | Call | What comes back, and what the agent decides |
|---|---|---|
| 1 | `get_live_context(view="focus")` | The open render and the version on screen. `look_at_render` and Create name that version; after Create, calls name the Reframe and its revision. Whether this licence can key comes with this step |
| 2 | `get_guide(name="technique.reframe-film")` | This camera-work card |
| 3 | `list_reframe_shots` (none saved here), then `look_at_render`, views `panorama` and `around` | The whole sphere, labelled by direction. Candidates: temple, sun, twin towers, golden ring, pyramid |
| 4 | `look_at_render`, four close views, `aspect [16, 9]`, `width` 1920 | Each subject in the finished shape. Yaw, pitch and field of view are pan, tilt and zoom, so a good view **is** a camera pose. The sun is dropped: nothing to settle on |
| 5 | `create_reframe_sequence` | From that exact version, with one 1920 × 1080 camera, 30 fps and a 30-second range. Returns the Reframe's `sequence_id`, camera id and revision 1. Whether this licence can key came with step 1 |
| 6 | `edit_reframe_sequence`, one batch | Every pose smooth: wide on the temple, pushing in until 7 s; towers; ring at yaw 182, across the seam; pyramid at 278, not −82; then a slow push to the end. Close views keep moving in gently and never freeze |
| 7 | `look_at_reframe` | Every close view is too tight: the tops are cut off. The move list says the first turn is 99° in 3.5 s, about 0.8 frame-widths a second, twice the others |
| 8 | `edit_reframe_sequence`, then `look_at_reframe` | All four are framed wider and tilted up; the first turn gets 5.5 s. Every turn now peaks near 0.4. Two rounds at most |
| 9 | `preflight_reframe_render`, `render_reframe`, with `width` 640 set in preflight | A small normal sequence, only if the agent can watch video. Trashed afterwards |
| 10 | `look_at_reframe` if anything changed, `preflight_reframe_render` (MP4, whole range), then `render_reframe` | `get_reframe_render` until done: 900 frames at the camera's own 1920 × 1080 |
| 11 | Reply | The new sequence, its file, the Reframe to adjust by hand, and what is still weak |

If a close view in step 4 is soft or broken, the agent **asks** before repairing
it with the existing Spot or Tiles edits, because that changes the user's
render. After an approved repair it waits until the new version is finished,
looks again, and uses that version from there on. On Standard it says before
step 5 that a moving camera is Pro (no keyframes; a fixed camera still renders),
and offers a fixed shot.

## Starting advice

- Three or four subjects in 30 seconds when they lie all round the sphere, up to
  six when they are close together. Fewer, shown well, beats everything.
- Travel one way round and keep yaw counting that way (278, not −82). Open wide
  to say where we are; end on the strongest view.
- Keep a turn between subjects under about half a frame-width a second at its
  fastest. A continuous pan (tour, loop) is much slower: 6 to 12 degrees a
  second at a wide field of view, about 0.1 to 0.2 frame-widths a second. If a
  place is too far to reach in time, Cut to it.
- Something worth seeing stays in frame. Count the subjects first. One subject
  in an empty scene (a lighthouse in fog): never turn the whole way round, more
  than half of that sequence shows nothing; stay within about 120 degrees of the
  subject or push in, and keep it in frame for at least half its length. A full
  turn is for a scene with something to see in every direction.
- Keep poses smooth: ease into and out of every move, with no sharp corners in
  pan, tilt or field of view.
- On a still, settle into a slow push or drift of 2 to 3 seconds: a full Stop
  looks frozen.
- Yaw, pitch and FOV arrive together. Roll stays 0 unless asked. Cut only on
  purpose.
- Zoom for a reason, and not past the sharpest FOV the reply gives.
- Past about 100° use a stereographic camera. Projection belongs to a camera and
  is not keyed.
- Leave room around the subject and ahead of the movement. Keep the poles out of
  frame.
- For a render source, call `list_reframe_shots` before choosing subjects. If
  there are saved shots, start from them: they are the places this person cares
  about.
- A vertical sequence is framed again, never cropped from the wide one.

## Footage and domes

- A footage or dome source is `create_reframe_sequence` `source {sequence_id, dome?}`: a finished, available 360 or dome sequence, whatever made it: saved frames (generated, upscaled, Shader, Fractal, a video's working copy, another pipeline's result) or a 360 or dome video. A flat sequence, such as a Reframe's own result, and a Reframe itself are refused `source_ineligible`; a sequence made from itself is refused `source_loop`. Add `dome {type, coverage, tilt}` only for a dome source; a Shader dome's block must equal what the Shader declares, and a dome with pan or roll is refused `dome_pose_unsupported`. Footage defaults to the whole footage from 0 at its own rate; a range past the end is refused `range_outside` (never clamped).
- Footage plays its range once and never loops; a Loop style still needs a pan that returns to its start. A settle on footage means the camera rests while the picture plays on.
- `look_at_reframe` `panorama` and `around` show the source picture at `at` (for footage, the picture at that time; default the first moment), domes included.
- `preflight_reframe_render` accepts `format: exr` only when the source's frames are EXR (else refused `format_unsupported`), and EXR keeps linear values above 1.
- `source_token` covers the footage file (its identity, size and time) and the dome block; a source replaced after preflight is refused at render (`source_changed`), so look and preflight again.
- An MP4 from footage carries the footage's own sound, cut to the range and in step with frame 0; footage without sound gives a silent track. PNG, JPG and EXR frames carry no sound.

## Styles

The card names a few styles, each with its shape, length, pace and how it moves,
so "make a reel" or "a slow tour" picks a style rather than a guess. The
numbers were set from the December 2026 trial (three 360s, twelve rendered sequences). A
length the person names wins over the row for every style; the row's length is
for when they name none:

| Style | Shape and length | Pace | Moves |
|---|---|---|---|
| Social reel | 9:16, 15–30 s (30 s unless told) | About four subjects of 5–8 s each, the strongest view within the first second; near and far in one frame (flowers under the peak) | Quick eased turns or Cuts between shots, a small push in each, subject kept in the centre band of the frame |
| Slow tour | 16:9, 30–60 s (45 s for a whole room; 30 s covers about half a turn) | One continuous move, few keys | A slow pan of 5–8 degrees a second, wide field of view, gentle ease, no Cuts; end on the strongest view |
| Reveal | Any shape, 10–20 s (15 s unless told) | One subject | Start turned away on something worth seeing, travel about half the length, arrive, then a slow push of at most 4–5 s. Asked for longer, lengthen the travel through things to see, never the wait: no more than 3 s of empty frame, no frozen hold |
| Loop | Any shape, 20–30 s (30 s unless told); a still | Even | One full turn at a steady 12 degrees a second (18 at most), only where there is something to see all the way round. The camera path closes: the last pose matches the first up to whole turns of yaw, and the motion matches across the end. Loop seam check: the agent looks at the last and first frames together |

A shot's length includes its turn.

## Authority, style choice and preferences

Order of authority: what the person says now, then their saved preferences, then
the style's row, then the general advice above (so a reel opens on its strongest
view). The worked example above is a slow tour shortened to 30 seconds.

An agent with no style named picks one from the request's words and the shape
asked for, and says which it picked. A preference saved with
`save_agent_preferences` (for example "my reels are 20 s") is used next time.
