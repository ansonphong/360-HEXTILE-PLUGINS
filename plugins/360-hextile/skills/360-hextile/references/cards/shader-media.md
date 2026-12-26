# shader-media
kind: tool
synopsis: Use an image in a Shader input with find_shader_media and shader_edit_input: modes, HEAD or a step, showing an input in GLSL, offline and missing, every refusal. Ask how a picture is used; look before saying it is done.

## What it does

Two tools:

- `find_shader_media()` finds an image, sequence or video. Read-only. It takes
  `words`, `kind` (`image`, `sequence`, `video` or `all`) and `where` (`here`,
  `recent`, or an absolute folder or file path as the app sees it). Each hit has
  `source`, `name`, `project`, `kind`, `versions`, `frames`, `fps`, `width`,
  `height`, `shape`, `created_at`, `usable` and `why_not`. Pass a hit's `source`
  unchanged to `shader_edit_input()`. Follow `next_cursor` for more.
- `shader_edit_input()` attaches, replaces, locates, removes or changes the
  settings of a Shader input. It saves itself and returns the next `base`,
  `inputs` rows, reply sentences, `visible`, `how_to_show` and `jobs`. It takes a
  fresh UUID `request_id`, `shader` `{origin, shaderId}` and one form: `edits`
  (1 to 16) or `locate` `{input, path}`.

Paths are as the app sees them: `E:\Clips\x.png`, never `/mnt/e/...`. Replacing
the picture of an input the code already reads needs no code edit.

## Modes

- `copy`: saved in the Shader, never changes.
- `linked`: saved in the Shader and updated from its source. `automatic` true
  keeps it up to date by itself. A new image without a mode is linked with
  automatic on.
- `direct`: read from its source, nothing copied. If the source goes, the Shader
  cannot show it.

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
`hxSampleInputN(hx.uv)` for both a 360 image and a flat one (N is the input's
number). `hx.uv` has v=0 at the south; the helper flips Y itself, so `hx.mapUv`
shows it upside down. To look through a bent or turned direction use
`hxSampleInputN(hxDirToUv(direction))`. The app's built-in Warp Source does
exactly this. The reply's `how_to_show` carries this line ready to paste. The
code edit goes through `shader_edit()` as today.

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

An image change is refused when that input changed since you last read it
(`input_changed`) or you never read it (`seen_needed`): `now` shows it as it is.
Read it, decide again, send it again with a new `request_id`. A lost reply: send
the same `request_id` again.

## Videos and sequences

`find_shader_media` lists them, but `usable` is false with `why_not`
`clips_not_ready`. Say plainly that they are not available through this tool
yet.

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
- `clips_not_ready`: sequences and videos cannot be changed here yet.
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
