# shader-media
kind: tool
synopsis: Use images, videos and sequences in a Shader input: find_shader_media, register_sequence_folder and shader_edit_input for modes, clips, range, time, proxies, GLSL and refusals. Ask how it is used; look before saying it is done.

## What it does

Three tools:

- `find_shader_media()` searches images, sequences and videos. Read-only. Takes
  `words`, `kind` (`image`, `sequence`, `video`, `all`) and `where` (`here`,
  `recent`, or an absolute folder or file path as the app sees it). Each hit
  has `source`, `name`, `project`, `kind`, `versions`, `frames`, `fps`, `width`,
  `height`, `shape`, `created_at`, `usable`, `why_not`; a video file also has
  `bytes` and `copy_bytes`. Pass a hit's `source` unchanged to
  `shader_edit_input()`. Follow `next_cursor`. A plain folder of pictures
  answers `next_step`: the call that makes it one sequence.
- `register_sequence_folder()` makes a folder of finished pictures a sequence of
  the open Project, with no model and no processing. Pass `folder_path`, and
  `name`, `frame_rate` `{num, den}`, `files` when given. Ask for the frame rate
  if missing. It writes one small file in that folder and changes no image: say
  so. It returns a ready `source` for `shader_edit_input()`.
- `shader_edit_input()` attaches, replaces, locates, removes or changes the
  settings, range or time of an input. It saves itself and returns the next
  `base`, `inputs` rows, reply sentences, `visible`, `how_to_show`, `jobs`. It
  takes a fresh UUID `request_id`, `shader` `{origin, shaderId}` and one form:
  `edits` (1 to 16), `locate` `{input, path}`, or `copy` `status`/`cancel` with
  the copying edit's `request_id`.

Paths are as the app sees them: `E:\Clips\x.png`, never `/mnt/e/...`. Replacing
the picture of an input the code already reads needs no code edit.

## Modes

- `copy`: saved in the Shader, never changes.
- `linked`: saved in the Shader, updated from its source. `automatic` true
  updates it by itself. A new image or video without a mode is linked with
  automatic on.
- `direct`: read from its source, nothing copied; if the source goes, the Shader
  cannot show it.
- A sequence is always linked: no `mode`, no `automatic`. Sending either answers
  `no_modes`.

```json
{"op":"automatic","input":"input1","on":false}
{"op":"unlink","input":"input1"}
{"op":"update","input":"input1"}
{"op":"mode","input":"input1","mode":"linked","automatic":true}
```

## Videos and copies

A video in `copy` or `linked` is copied into the Shader. Nothing is saved at
first and the reply has `jobs` (`state`, `bytes`, `done`, `name`, `error`). Ask
with the same `request_id` and `copy: "status"` until `copy.state` is `"saved"`;
`copy: "cancel"` stops it. `direct` copies nothing. A sequence is never copied.

```json
{"request_id":"7e720fa5-192b-47da-a705-ab3b5ddc979e","shader":{"origin":"user","shaderId":"aurora"},"copy":"status"}
```

## Range and time

A clip row carries `clip`, `range` and `time`, in frames and seconds. A frame is
the picture's position in the clip: the first is 0 and both ends are included.
`clip` is `{frames, seconds}` or null when the clip is away (seconds are null
too). A new or replaced clip starts at its own start and end, plays forward at 1
and loops. It keeps the old range when it fits; when it ends before the old
range starts, all of it plays. For "all of it" send `range` `in` null and `out`
null.

`range` sets which pictures play. Each end is `{"seconds": number}` or
`{"frame": whole number}`; null goes back to the clip's own end. "Start it at 10
seconds" is `{"op":"range","input":"input1","in":{"seconds":10}}`: the first
picture shown is the one 10 seconds into the clip, and a loop returns there. To
begin later in the Shader's time, set the time with keys. If it is unclear which
one the person means, ask.

```json
{"op":"range","input":"input1","in":{"frame":100},"out":{"frame":400}}
{"op":"range","input":"input1","in":{"seconds":10}}
```

`time` plays, holds, or comes from a parameter. `mode: "play"` takes `speed`
other than 0 (below 0 plays backwards; 0 is refused) and `end` `"loop"` or
`"hold"` (the last picture; the first when speed is negative). `mode: "hold"`
takes `at`, one picture. `mode: "param"` takes `param`: a float parameter id,
or `new:<name>` to make one. Its value is time in seconds from `in` (not 0 to
1). `end` is `"loop"` or `"hold"`. A new parameter gets a slider that spans the
clip; with a playing timeline it gets two keys that repeat what played;
`driver: true` makes one for a driver, with no keys. Keys win over a driver. An
existing parameter is only linked: its value, keys, drivers and range stay
untouched. Linking with a new parameter is one undo; deleting the parameter
returns the input to Play. `keys: "keep"` links a keyed parameter for a driver
and keeps its keys; `now` is the Shader time in seconds a new parameter starts
at.

```json
{"op":"time","input":"input1","mode":"play","speed":0.5,"end":"loop"}
{"op":"time","input":"input1","mode":"hold","at":{"seconds":2}}
{"op":"time","input":"input1","mode":"play","speed":-0.5,"end":"loop"}
{"op":"time","input":"input1","mode":"param","param":"new:clip time","driver":true}
{"op":"time","input":"input1","mode":"param","param":"clip_time","end":"hold"}
```

A parameter can take its value from a slider, keys, a Modulator (a bass hit
scrubs it), or an expression; the code can read it too. Recipes for backwards
play, bass, keys and blending two clips: `get_guide(name="recipes")`.

## Proxies

A proxy is a lighter file for playing and scrubbing, made by itself while the
Shader is open from a long sequence of pictures or a very large video. The clip
works meanwhile. It is at full resolution unless the artist picks half or a
size. `shader_get_asset_state` reports `proxy: {choice, state, progress, width,
height, bytes}`. Final renders always use the original.

```json
{"op":"settings","input":"input1","proxy":"half"}
{"op":"settings","input":"input1","proxy":1080}
```

## A folder of pictures

To use a folder of JPGs or PNGs that is not a sequence yet, call
`register_sequence_folder()` first: it returns a ready `source` for a `use`
edit unchanged. It asks for the frame rate if missing, and writes one small
file `.hextile/sequence.json` in the folder. Say so. Ask the person for the
frame rate when they did not give one.

## HEAD or a step

A Render source has a step: `"head"` follows the newest version, or a step id
pins one. A hit's `versions` holds `head` and `steps`, each with `id` and
`name`, newest first, up to 20, the Source always among them. Copy the hit's
`source` and set `step` to that id.

```json
{"op":"use","input":"input1","source":{"kind":"render","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Milky Way","render_id":"r_milky","step":"<version id>"}}
```

## Showing an input in GLSL

A new input shows nothing until the GLSL reads it: `hxSampleInputN(hx.uv)` for
an image, video or sequence (N is the input's number). `hx.uv` has v=0 at the
south; the helper flips Y itself, so `hx.mapUv` shows it upside down. To look
through a bent or turned direction use `hxSampleInputN(hxDirToUv(direction))`.
The reply's `how_to_show` carries the line ready to paste. The code edit goes
through `shader_edit()` as today.

Two clips mixed: `mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), amount)`.
How they are mixed (order, strength, blend, position) is the person's choice:
ask. A short example is in `get_guide(name="shader-cookbook")`, "Using clips in
a shader".

## Looking at a clip

Look before saying it is done; for a clip look at two different times. Use
shader_request_preview with mode `"sequence"` and `sequence_sample`
`{start_time, end_time, frame_rate, frame_count, index}`: the sample at that
`index` is drawn with each clip on its exact picture. Call it twice with two
different `index` values.

## States

`shader_get_asset_state` gives `state`, `reason`, `actions` per input: `current`
(matches its source), `behind` (a newer version is ready), `offline` (linked,
original not found, saved picture still shown), `missing` (direct, original not
found, nothing to show). A clip row's `time.controlled_by` says what sets its
time: `play`, `hold`, `slider`, `keys` or `driver`.

## Offline because the folder or file moved

Ask the person where it is, then send `shader_edit_input()` with `locate`
`{"input":"input1","path":"E:\\..."}` on its own. It repairs the place for every
Shader. Never guess a folder.

## Seen and lost replies

A change is refused when that input changed since you read it (`input_changed`)
or you never read it (`seen_needed`): `now` shows it as it is. Read it, decide
again, send it again with a new `request_id`. A lost reply: send the same
`request_id` again.

## Usual mistakes

- Giving a time or a range as 0 to 1 instead of seconds. Times are seconds, never 0 to 1.
- Sending `/mnt/e/...` where the app wants `E:\...`.
- Saying done without looking at the result; for a clip, without looking at two
  different times of it.
- Saying done without a code edit when the code does not read the input yet.

## Refusals

- `input_changed`: changed since you read it. Read it, decide, resend with a new
  `request_id`.
- `seen_needed`: you never read that input. Read it first.
- `slot_missing`: that input does not exist. Read the inputs, pick one.
- `invalid_edit`: the edit is malformed. Send a valid closed edit.
- `invalid_source`: not a hit's source object. Send a hit's `source` unchanged.
- `not_linked`: not linked. Only a linked input can do this; choose `linked`.
- `shape_differs`: the picture has another shape. Resend `use` with
  `projection` `equirectangular` or `flat`.
- `lease_required`: the person holds the code and removing this input needs it.
  Ask them to hand the code back, then resend.
- `read_only`: cannot be edited here. Use `shader_save_as` first.
- `clip_unreadable`: the clip cannot be read. Tell the person, or find another.
- `not_a_clip`: range, time and proxy are only for a video or a sequence.
- `outside_clip`: time or picture outside the clip. Send one inside it.
- `outside_range`: held picture outside the range. Pick one inside it, or set
  the range first.
- `range_order`: the range ends before it starts. Send `in` and `out` together,
  `in` first.
- `parameter_missing`: no such parameter. Name one, or send `new:<name>`.
- `parameter_unfit`: not a float parameter. Name a float, or send `new:<name>`.
- `keys_hide_driver`: keyframes would hide the driver. Ask the person; mute the
  keys or make a new parameter, or resend with `keys: "keep"`.
- `code_control_needed`: a new parameter needs control of the code. Ask for it,
  or link a parameter that is there.
- `copied_frames`: these pictures were copied by an older version. Choose the
  sequence again with `use`, then send the time edit.
- `no_modes`: a sequence is always linked. Send no `mode` and no `automatic`.
- `no_space`: not enough disk space. Free space, or use `direct`.
- `copy_unknown`: no copy with that `request_id`. Read the inputs; send the
  edits again to copy.
- `request_conflict`: that `request_id` had a different body. Reuse the first
  body, or a new `request_id`.
- `project_question`: the Project moved or is a copy. Ask the question in
  `next_step`; answer in the Add image window, then resend.
- `another_project`, `file_differs`: `locate` got another Project or picture.
  Ask again, or use `use`.
- `source_needed`: no source to locate. Send a `use` edit.
- `use_windows_path`: wrong path form. `next_step` has the call with the right
  one.
- `texture_size`, `memory`: picture too large. Resend `use` with `resolution`
  `8k` or `4k`.
- `already_done`: that call was carried out before. Read the inputs.
- `project_needs_opening`: that Project was never opened. Ask the person to open
  it once, then try again.

## How a picture is used

How a picture is used (where it sits, how strong, blended or not) is the
person's choice. Ask before choosing it. After the edit look
(`shader_request_preview`) before saying it is done.

Full steps: `get_guide(name="recipes-detail")`, "Shader images".
