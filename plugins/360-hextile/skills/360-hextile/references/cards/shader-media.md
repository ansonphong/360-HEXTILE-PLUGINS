# shader-media
kind: tool
synopsis: Use images, videos and sequences in a Shader input: find_shader_media, register_sequence_folder and shader_edit_input for modes, clips, range and time, GLSL and refusals. Ask how it is used; look before saying it is done.

## What it does

Three tools:

- `find_shader_media()` finds an image, sequence or video. Read-only. It takes
  `words`, `kind` (`image`, `sequence`, `video` or `all`) and `where` (`here`,
  `recent`, or an absolute folder or file path as the app sees it). Each hit has
  `source`, `name`, `project`, `kind`, `versions`, `frames`, `fps`, `width`,
  `height`, `shape`, `created_at`, `usable` and `why_not`. A video file also has
  `bytes` and `copy_bytes`: tell the person the size before copying a big one,
  or use mode `direct`, which copies nothing. Pass a hit's `source` unchanged to
  `shader_edit_input()`. Follow `next_cursor` for more. A plain folder of
  pictures answers with `next_step`: the call that makes it one sequence.
- `register_sequence_folder()` makes a folder of finished pictures a sequence of
  the open Project, with no model and no processing. Pass `folder_path`, and
  `name`, `frame_rate` `{num, den}` and `files` when the person gave them. Ask
  for the frame rate when the person did not give it. It writes one small file
  in that folder and changes no image: say so to the person. It returns a ready
  `source` for `shader_edit_input()`.
- `shader_edit_input()` attaches, replaces, locates, removes or changes the
  settings, range or time of a Shader input. It saves itself and returns the
  next `base`, `inputs` rows, reply sentences, `visible`, `how_to_show` and
  `jobs`. It takes a fresh UUID `request_id`, `shader` `{origin, shaderId}` and
  one form: `edits` (1 to 16), `locate` `{input, path}`, or `copy` `status` or
  `cancel` with the `request_id` of the edit that copies a video.

Paths are as the app sees them: `E:\Clips\x.png`, never `/mnt/e/...`. Replacing
the picture of an input the code already reads needs no code edit.

## Modes

- `copy`: saved in the Shader, never changes.
- `linked`: saved in the Shader and updated from its source. `automatic` true
  keeps it up to date by itself. A new image or video without a mode is linked
  with automatic on.
- `direct`: read from its source, nothing copied. If the source goes, the Shader
  cannot show it.
- A sequence is always linked: no `mode`, no `automatic`. Sending either answers
  `no_modes`.

```json
{"op":"automatic","input":"input1","on":false}
{"op":"unlink","input":"input1"}
{"op":"update","input":"input1"}
{"op":"mode","input":"input1","mode":"linked","automatic":true}
```

- Stop it updating: `{"op":"automatic","input":"input1","on":false}`.
- Turn off the link: `{"op":"unlink","input":"input1"}` (it becomes a copy).
- Update it now: `{"op":"update","input":"input1"}`.
- Back to a link or another mode: `{"op":"mode","input":"input1","mode":"linked"}`
  (with optional `automatic`).

## Videos and copies

A video in mode `copy` or `linked` is copied into the Shader. That takes time:
nothing is saved at first and the reply has `jobs` (its `state`, `bytes`,
`done`, `name`, `error`). Ask with the same `request_id` and `copy: "status"`
until `copy.state` is `"saved"`; `copy: "cancel"` stops a copy. Mode `direct`
copies nothing. A sequence is never copied.

```json
{"request_id":"7e720fa5-192b-47da-a705-ab3b5ddc979e","shader":{"origin":"user","shaderId":"aurora"},"copy":"status"}
```

## Range and time

A video or sequence row carries `clip`, `range` and `time`, in frames and in
seconds. A frame is the picture's position in the clip: the first is 0 and both
ends are included. `clip` is `{frames, seconds}` or null when the clip is away;
a `seconds` value is null there too. A new or replaced clip starts at its own
start and end, plays forward at 1 and loops.

`range` sets which pictures play. Each end is `{"seconds": number}` or
`{"frame": whole number}`; null goes back to the clip's own end. Send `in`,
`out` or both.

```json
{"op":"range","input":"input1","in":{"frame":100},"out":{"frame":400}}
{"op":"range","input":"input1","in":{"seconds":10}}
```

`time` plays or holds. `mode: "play"` takes `speed` above 0 and `end`: `"loop"`
or `"hold"` (the last picture). `mode: "hold"` takes `at`, one picture. Playing
backwards (speed below 0) and time from a parameter are not there yet: they
answer `needs_step_3`. Times are seconds, never 0 to 1.

```json
{"op":"time","input":"input1","mode":"play","speed":0.5,"end":"loop"}
{"op":"time","input":"input1","mode":"hold","at":{"seconds":2}}
```

## A folder of pictures

To use a folder of JPGs or PNGs that is not a sequence yet, call
`register_sequence_folder()` first: it returns a ready `source`, which goes
into a `use` edit unchanged. It asks the person for the frame rate when they did
not give one, and writes one small file `.hextile/sequence.json` in the folder.
Say so to the person.

## HEAD or a step

A Render source has a step: `"head"` follows the newest version, or a step id
pins one version. A Render hit's `versions` holds `head` (the newest version's id) and `steps`, each
with `id` and `name`, newest first, up to 20, the Source always among them. To
use one version, copy the hit's `source` and set `step` to that id.

```json
{"op":"use","input":"input1","source":{"kind":"render","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Milky Way","render_id":"r_milky","step":"<version id>"}}
```

## Showing an input in GLSL

A new input shows nothing until the GLSL reads it. The call is
`hxSampleInputN(hx.uv)` for a 360 image, a flat image, a video or a sequence (N
is the input's number). `hx.uv` has v=0 at the south; the helper flips Y itself,
so `hx.mapUv` shows it upside down. To look through a bent or turned direction
use `hxSampleInputN(hxDirToUv(direction))`. The app's built-in Warp Source does
exactly this. The reply's `how_to_show` carries this line ready to paste. The
code edit goes through `shader_edit()` as today.

Two clips mixed: `mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), amount)`.
How they are mixed (order, strength, blend, position) is the person's choice:
ask. A short example is in `get_guide(name="shader-cookbook")`, "Using clips in
a shader".

## Looking at a clip

Look before saying it is done, and for a clip look at two different times. Use
shader_request_preview with mode `"sequence"` and `sequence_sample`
`{start_time, end_time, frame_rate, frame_count, index}`: the sample at that
`index` is drawn with each clip on its exact picture. Call it twice with two
different `index` values.

## States

`shader_get_asset_state` gives `state`, `reason` and `actions` per input:

- `current`: the picture matches its source.
- `behind`: a newer version is ready.
- `offline`: linked, the original is not found, and the saved picture is still
  shown.
- `missing`: direct, the original is not found, and there is nothing to show.

## Offline because the folder or file moved

Ask the person where it is, then send `shader_edit_input()` with `locate`
`{"input":"input1","path":"E:\\..."}` on its own. It repairs the place for every
Shader. Never guess a folder.

## Seen and lost replies

A change is refused when that input changed since you last read it
(`input_changed`) or you never read it (`seen_needed`): `now` shows it as it is.
Read it, decide again, send it again with a new `request_id`. A lost reply: send
the same `request_id` again.

## Usual mistakes

- Giving a time or a range as 0 to 1 instead of seconds. Times are seconds.
- Sending `/mnt/e/...` where the app wants `E:\...`.
- Saying done without looking at the result; for a clip, without looking at two
  different times of it.
- Saying done without a code edit when the code does not read the input yet.

## Refusals

One line each: the code, what it means, what to do.

- `input_changed`: that input changed since you last read it. Read it, decide
  again, send it again with a new `request_id`.
- `seen_needed`: you never read that input. Read it first, then send it again.
- `slot_missing`: that input does not exist. Read the Shader's inputs, then pick
  one.
- `invalid_edit`: the edit is malformed. Send a valid closed edit.
- `invalid_source`: the source is not a hit's source object. Send a hit's
  `source` from `find_shader_media()` unchanged.
- `not_linked`: that input is not linked. Only a linked input can do this;
  choose `mode` `linked` first.
- `shape_differs`: the picture has a different shape than the input. Send the
  `use` edit again with the `projection` you want: `equirectangular` or `flat`.
- `lease_required`: the person holds the code, and removing an input the code
  reads needs it. Ask them to hand the code back in the Workshop, then send the
  same call again.
- `read_only`: this Shader cannot be edited here. Use `shader_save_as` first.
- `clip_unreadable`: the video or sequence cannot be read. Tell the person what
  the message says, or find another clip.
- `needs_step_3`: playing backwards or setting a clip's time from a parameter is
  not there yet. Tell the person.
- `not_a_clip`: range and time are only for a video or a sequence.
- `outside_clip`: a time or picture is outside the clip. Send one inside it.
- `outside_range`: a held picture is outside the range. Send a picture inside
  the range, or a range edit first.
- `range_order`: the range would end before it starts. Send `in` and `out`
  together, with `in` first.
- `no_modes`: a sequence is always linked and has no modes. Send the edit
  without `mode` and `automatic`.
- `no_space`: there is not enough disk space for the copy. Ask the person to
  free space, or use mode `direct`, which copies nothing.
- `copy_unknown`: no copy with that `request_id` is known. Read the inputs; to
  copy, send the edits again.
- `request_conflict`: that `request_id` was already used with a different body.
  Reuse the first payload with it, or send a new `request_id`.
- `project_question`: the Project this picture comes from moved, or more than one
  folder has its id. Ask the person the question in `next_step`; they can answer
  it in the Add image window. Then send the same call again.
- `another_project`, `file_differs`: the folder or file given to `locate` is not
  the same Project or picture. Ask again, or use `use` to take the other picture.
- `source_needed`: that input has no known source to locate. Send a `use` edit.
- `use_windows_path`: the path is not in the app's form. `next_step` has the call
  with the right one.
- `texture_size`, `memory`: the picture is too large. Send `use` again with a
  smaller `resolution` (`8k` or `4k`).
- `already_done`: that call was carried out before. Read the inputs.
- `project_needs_opening`: that Project was not opened yet. Ask the person to
  open it once in 360 Hextile, then try again.

## How a picture is used

How a picture is used (where it sits, how strong, blended or not) is the
person's choice. Ask before choosing it. After the edit look
(`shader_request_preview`) before saying it is done.

Full steps for common requests: `get_guide(name="recipes-detail")`, "Shader
images".
