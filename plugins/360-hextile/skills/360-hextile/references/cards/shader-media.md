# shader-media
kind: tool
synopsis: Use images, videos and sequences in a Shader input (find_shader_media, register_sequence_folder, shader_edit_input): modes, clips, range, time, proxies, GLSL. Share a Shader with its clips: export, import. Every refusal.

## What it does

- `find_shader_media()` takes `words`, `kind` (`image`, `sequence`, `video`,
  `all`) and `where` (`here`, `recent`, or an absolute folder or file path as the
  app sees it). Each hit has `source`, `name`, `project`, `kind`, `versions`, `frames`, `fps`, `width`,
  `height`, `shape`, `created_at`, `usable`, `why_not`; a video file also has
  `bytes` and `copy_bytes`. Pass a hit's `source` unchanged to
  `shader_edit_input()`. Follow `next_cursor`. A plain folder of pictures
  answers `next_step`: the call that makes it one sequence.
- `register_sequence_folder()` makes a folder of finished JPGs or PNGs a sequence
  of the open Project. Pass `folder_path`, and `name`, `frame_rate` `{num, den}`,
  `files` when given. Ask for the frame rate if missing. It writes one small file
  (`.hextile/sequence.json`) in that folder and changes no image: say so. It
  returns a ready `source` for a `use` edit.
- `shader_edit_input()` attaches, replaces, locates, removes or changes an input.
  It saves itself and returns the next `base`, `inputs` rows, reply sentences,
  `visible`, `how_to_show`, `jobs`. It takes a fresh UUID `request_id`, `shader` `{origin, shaderId}` and one form:
  `edits` (1 to 16), `locate` `{input, path}`, or `copy` `status`/`cancel` with
  the copying edit's `request_id`.

Replacing the picture of an input the code already reads needs no code edit.

## Modes

- `copy`: saved in the Shader, never changes.
- `linked`: saved in the Shader, updated from its source. `automatic` true
  updates it by itself. A new image or video without a mode is linked with
  automatic on.
- `direct`: read from its source, nothing copied; if the source goes, the Shader
  cannot show it.
- A sequence is always linked: no `mode`, no `automatic`.

```json
{"op":"automatic","input":"input1","on":false}
{"op":"unlink","input":"input1"}
{"op":"update","input":"input1"}
{"op":"mode","input":"input1","mode":"linked","automatic":true}
```

## Videos and copies

A video in `copy` or `linked` is copied into the Shader: nothing is saved at
first and the reply has `jobs`. Ask with the same `request_id` and
`copy: "status"` until `copy.state` is `"saved"`; `copy: "cancel"` stops it.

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
begin later in the Shader's time, use keys. If it is unclear which one the person
means, ask.

```json
{"op":"range","input":"input1","in":{"frame":100},"out":{"frame":400}}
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
{"op":"time","input":"input1","mode":"hold","at":{"seconds":2}}
{"op":"time","input":"input1","mode":"play","speed":-0.5,"end":"loop"}
{"op":"time","input":"input1","mode":"param","param":"new:clip time","driver":true}
{"op":"time","input":"input1","mode":"param","param":"clip_time","end":"hold"}
```

A slider, keys, a Modulator (a bass hit scrubs it) or an expression can set the
parameter. Recipes for bass, keys and blending: `get_guide(name="recipes")`.

## Proxies

A proxy is a lighter file for playing and scrubbing, made by itself while the
Shader is open from a long sequence of pictures or a very large video. The clip
works meanwhile. It is at full resolution unless the artist picks half or a
size. `shader_get_asset_state` reports `proxy: {choice, state, progress, width,
height, bytes}`. Final renders use the original when it is there.

```json
{"op":"settings","input":"input1","proxy":"half"}
{"op":"settings","input":"input1","proxy":1080}
```

## HEAD or a step

A Render source has a step: `"head"` follows the newest version, or a step id
pins one. A hit's `versions` holds `head` and `steps`, each with `id` and
`name`. Copy the hit's `source` and set `step` to that id.

```json
{"op":"use","input":"input1","source":{"kind":"render","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Milky Way","render_id":"r_milky","step":"<version id>"}}
```

## Showing an input in GLSL

A new input shows nothing until the GLSL reads it: `hxSampleInputN(hx.uv)` for
an image, video or sequence (N is the input's number). `hx.uv` has v=0 at the
south; the helper flips Y itself, so `hx.mapUv` shows it upside down. To look
through a bent or turned direction use `hxSampleInputN(hxDirToUv(direction))`.
The reply's `how_to_show` carries the line to paste with `shader_edit()`.

Two clips mixed: `mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), amount)`;
example: `get_guide(name="shader-cookbook")`. How a picture is used (position,
strength, blend, order) is the person's choice: ask.

## Looking at a clip

Look before saying it is done; for a clip look at two different times:
`shader_request_preview` with mode `"sequence"` and `sequence_sample`
`{start_time, end_time, frame_rate, frame_count, index}`, twice, with two
different `index` values.

## States, and what plays

`shader_get_asset_state` gives `state`, `reason`, `actions` per input: `current`,
`behind` (a newer version is ready), `offline` (the original is not found; the
picture, clip or proxy kept in the Shader plays), `missing` (not found and
nothing kept: nothing to show). In a Shader from someone else, an input whose
original this computer never knew is `current` and plays what came along.

A clip that is only linked plays its original when found, else what came along. If
that is a proxy, preview and render use it, softer, and their checks name it in
`inputs_from_proxy`: tell the person. `time.controlled_by` says what sets a
clip's time: `play`, `hold`, `slider`, `keys` or `driver`.

Offline because the folder or file moved: ask the person where it is, then send
`locate` `{"input":"input1","path":"E:\\..."}` on its own. It repairs the place
for every Shader. Never guess a folder.

## Sharing: export and import

`shader_export_bundle` writes a `.hexshader` file; `shader_export_to_project`
puts a copy in another Project and replaces an earlier copy of this Shader there:
ask first. Images and copied videos always go along. `clips` is for videos and
sequences that are only linked (Direct, or a sequence):

- `originals`: exact, can be large. The default.
- `proxy`: one small video per clip; plays at once, renders softer.
- `link`: Link only, smallest; `missing` there until the person locates the clip.

The person chooses. If they did not say, first send the call with
`"sizes_only":true`: it writes nothing; `choices` has the `bytes` of each (null:
proxy not made); tell them the sizes and ask. No `choices`: export.

```json
{"tool":"shader_export_bundle","arguments":{"shader":{"origin":"user","shaderId":"aurora"},"project_context_witness":"<W>","base":<base>,"request_id":"7e720fa5-192b-47da-a705-ab3b5ddc979e","clips":"proxy","output_path":"E:\\Share\\aurora.hexshader"}}
{"tool":"shader_import_bundle","arguments":{"request_id":"1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d","project_context_witness":"<W>","input_path":"E:\\Share\\aurora.hexshader","collision_intent":"fork"}}
```

`<W>` and `<base>` come from `shader_list_assets`. `state` `running`: send the
reply's `next_step`, a `shader_get_operation` call, every few seconds until
`saved`; add `"cancel":true` to stop it. An import makes a new Shader in My
Library, Project open or not: `receipt.shader`. Links to originals found here
work again.

## Usual mistakes

- Fractions: times and ranges are seconds, never 0 to 1.
- Sending `/mnt/e/...` where the app wants `E:\...`.
- Saying done without looking, or before the code reads the input.
- Saying shared while `running`, or without the size.

## Refusals

Follow `next_step` when there is one. After a lost reply send the same
`request_id`; after a refusal a new one.

- `input_changed`, `seen_needed`: it changed, or you never read it. `now` shows
  it: decide again, resend.
- `slot_missing`: no such input. Read the inputs, pick one.
- `invalid_edit`, `invalid_source`: send a valid edit, a hit's `source` unchanged.
- `not_linked`: only a linked input can do this; choose `linked`.
- `shape_differs`: resend `use` with `projection` `equirectangular` or `flat`.
- `lease_required`, `code_control_needed`: the person holds the code. Ask them to
  hand it back, or link a parameter that is there.
- `read_only`: use `shader_save_as` first.
- `clip_unreadable`: tell the person, or find another.
- `not_a_clip`: range, time and proxy are only for a video or a sequence.
- `outside_clip`, `outside_range`: send a time or picture inside it.
- `range_order`: send `in` and `out` together.
- `parameter_missing`, `parameter_unfit`: name a float parameter, or `new:<name>`.
- `keys_hide_driver`: ask; mute the keys, a new parameter, or `keys: "keep"`.
- `copied_frames`: `use` the sequence again, then send the time edit.
- `no_modes`: a sequence takes no `mode` and no `automatic`.
- `no_space`: free space; use `direct`, or a smaller `clips` choice.
- `copy_unknown`, `already_done`: read the inputs; resend only what is missing.
- `request_conflict`: that `request_id` had another body. Use a new one.
- `project_question`: ask the question in `next_step`, then resend.
- `project_needs_opening`: ask the person to open that Project once.
- `another_project`, `file_differs`: `locate` got another one. Ask, or `use`.
- `source_needed`: send a `use` edit.
- `use_windows_path`: `next_step` has the call with the right path.
- `texture_size`, `memory`: resend `use` with `resolution` `8k` or `4k`.

Sharing:

- `export_blocked`: the message names what cannot go along. Ask which of `choices`
  to take; without `choices`, locate or replace that input.
- `proxy_failed`: ask for another of `choices`.
- `source_changed`: export or import again.
- `interrupted`: the app closed. Send it again, same `request_id`.
- `destination_exists`, `destination_busy`: choose another file name.
- `invalid_output_path`, `project_target_unavailable`,
  `missing_destination_project`: ask for a folder that exists.
- `output_saved_base_changed`, `working_digest_changed`: read `base` again.
- `bundle_unavailable`, `invalid_bundle_path`: ask where it is.
- `unsupported_version`: made with an older version; not importable.
- `operation_unknown`: check `request_id`, `scope`, `shader`.
- Any other on import (`not_zip`, `member_damaged`): damaged file. Ask for a
  new export.

Full steps: `get_guide(name="recipes-detail")`, "Shader images".
