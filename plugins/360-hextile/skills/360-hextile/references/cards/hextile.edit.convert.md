# hextile.edit.convert
kind: tool
synopsis: Converts a sequence between 360, dome and cube cross, or lays a flat one on a 360 or dome; always makes a new sequence, keeps the sound in an MP4, never changes the source; undo by moving the new one to Trash.

## What it does

`convert_sequence` reads every frame of a sequence, video or frames, and writes
a new sequence in another shape. Nothing is generated: it is the same picture,
bent. A dome made from a 360 leaves out what lies outside its circle. A 360 made
from a dome or a flat picture has empty space, filled with `background`.

## Use it when / not when

- To play a 360 in a dome, open a dome film as a 360, make a cube cross for
  another program, or put a flat film on a dome.
- Not for a moving camera (that is a Reframe), a still render, a part of a
  sequence, a new size in the same shape, or changing only a dome's type or
  coverage. A flat picture cannot become a cube cross.

## Needs

Convert turned on in Plugins and a licence. If it is off, only the person can
turn it on. Reading and stopping still work while it is off.

## Calls

- One: `convert_sequence {"sequence_id": S, "target": "fulldome", "request_id": "temple-dome-1"}`.
  That is enough; everything else starts as in the app's own window.
- First, when unsure: `inspect_sequence_convert {"sequence_id": S}` lists the
  targets; with `target`, the controls and what would be written. Before a big
  job add `"exact": true` for the frame count and size on disk. Look once with
  `preview_sequence_convert {"sequence_id": S, "target": "fulldome"}`.
- Many: send one `convert_sequence` for each, without waiting between them. No
  batch tool and no queue: the app runs them one at a time.
- Follow: `get_sequence_convert_requests {"request_ids": [..], "wait_s": 25}`,
  up to 200 ids in one read. It returns when one ends or the time is up.
- A folder: list the files yourself, reuse the videos already in Sequences,
  add the rest once each with `create_video_sequence`, then the same as many.
  `get_guide(name="recipes-detail")`, "Convert sequences", has it in full.

`request_id` is a name you make up: 8 to 100 letters, digits, `_` or `-`. One
per conversion, for the open project. The same id with the same settings is
never made twice. The same id with other settings is refused.

## Controls

`target` is `equirectangular` (360), `fulldome` or `cubemap_cross`. Send only
the settings your pair has; the rest keep their start.

- From a dome: `coverage` (how many degrees the source dome covers), `yaw`,
  `pitch`, `roll`, `background`.
- To a dome: `dome_type` (`fulldome` is Domemaster, `fulldome_angular` is
  Angular), `coverage`, `tilt`, `yaw`, `roll`. Positive `tilt` leans the dome
  toward the front.
- Between 360 and cube cross: `yaw`, `pitch`, `roll`. Positive `yaw` brings
  what was on the right to the front.
- From a flat picture: `fov` (5 to 170, how wide the picture is seen), `pitch`,
  `yaw`, `roll`, `background`; to a dome also `dome_type` and `coverage`. The
  app's page calls these Rotate X, Y and Z: X is `pitch` (positive looks down),
  Y is `yaw` (positive turns right), Z is `roll`. On a dome it starts at
  `pitch` -45, which is 45 degrees up from the rim.

`coverage` is 90 to 270 and starts at 180 unless the sequence has its own saved.
For a dome that is not 180, send it: a wrong value stretches the whole result.
`shown` on the inspect and preview tools carries a page's current view as
starting values; `convert_sequence` does not take it, so put the coverage in
`settings`.

`source_format` says how to read the source. The app reads the format shown on
the page only for the open sequence. A frame folder that is a cube cross or a
dome may be saved as something else, so pass `cubemap_cross`, `fulldome` or
`fulldome_angular` for it.

`output`: `size` (360 width, dome diameter, or one cube face), `format` (MP4,
PNG, JPG; EXR only from EXR), `quality` (MP4: Standard, High, Max; JPG: 1 to
100), `video` (codec and bitrate, MP4 only), `name`. The size starts at the
preset nearest the detail in the source; a larger one adds no detail. `quality`
is how well the MP4 picture is kept, not its size. For a cube cross `size` is
one face: the picture is 4 faces wide and 3 high.
For H.265 or a fixed bitrate send `video` and no `quality`:
`{"codec": "hevc", "rate_control": "bitrate", "bitrate": {"target_mbps": 80}}`
(`codec` is `h264` or `hevc`). `"advanced": {"depth": "10bit"}` needs `hevc`.

The finished file: for an MP4, `video_source.path` in `get_sequence`. For
frames, `output_directory` in
`call_hextile_api {"method": "GET", "path": "/api/sequences/<id>", "query": {"include_frames": "false"}}`.
A video without sound gives an MP4 with a silent track, so `has_audio` is true.

A Shader MP4 is converted as it plays, loops and sound included.

## Cost

One machine, 360 to a 2048 dome, 150 frames: 12.5 s from 4K (13 frames a
second), 45.6 s from 8K (3.4 a second). Larger output takes longer.

The app reads a video through once before the first picture or conversion: 1.3 s
for a 5 s 4K clip, 4.3 s for 8K, minutes for a long film. Later uses are quick.
A preview at the start took about 1 s; near the end of the 5 s clip 10 s (4K) or
39 s (8K). So look early in the film unless the end matters.

`frames_done` 0 for a while at the start is normal: the app first works out
where every pixel goes, 5 to 9 s at 8K to 16K, and then makes the first frame.

## When it goes wrong

A refusal has `code`, `message` and usually `next`. Tell the person the message.

- `plugin_disabled`: ask the person to turn Convert on in Plugins.
- `source_missing`: wrong id, or its file is gone. `source_ineligible`: not
  finished, in Trash, a Reframe, or on a drive that is away. `source_busy`: it
  is being changed; wait. `source_changed`: send again.
- `source_unreadable`, `source_loop`: the file or its loop cannot be read.
- `source_transfer_unsupported`: HDR video. Convert does not take it; it needs
  a normal SDR copy made elsewhere. Adding the video to Sequences does not
  say so; `inspect_sequence_convert` does.
- `cubemap_shape`: a cube cross must be exactly 4:3. `unknown_source_format`:
  the `source_format` you sent is not one of the five: `equirectangular`,
  `fulldome`, `fulldome_angular`, `cubemap_cross`, `flat`.
- `dome_coverage_unsupported`: the dome covers less than 90 or more than 270.
- `rate_out_of_range`: only 1 to 120 frames a second.
- `pair_unavailable`, `unknown_target`, `unknown_setting`, `invalid_setting`,
  `invalid_output`, `invalid_request`: something you sent does not fit.
  Inspect with the same `target` shows what does.
- `size_invalid`, `format_unsupported`, `video_size_unsupported`,
  `video_encoder_unavailable`, `video_depth_unsupported`,
  `video_params_invalid`, `video_unavailable`: choose another size, format or
  video setting. Leaving `video` out is the safe choice.
- `too_many_frames`: PNG, JPG and EXR stop at 10,000 frames. MP4 does not.
- `disk_full`: free space or make it smaller. `time_outside`: `at_s` is past
  the end.
- `reading_source`: a long video is still being read. `gpu_busy`,
  `project_switching`: the app is occupied. Send the same call again.
- `pair_unavailable` with "already": the sequence has that shape; nothing to do.
- `not_open`, `watch_off`: only for `show`; the picture still comes back. Watch
  is a button in the app's header, beside "Claude is setting up Convert" (or your
  name). It appears after a preview or convert call and stays about 90 seconds;
  inspecting and reading do not bring it up. Tell the person to press it, then
  send the preview again. If they missed it, the same preview brings it back.
  `sent` true means the settings went to the page, not that it has drawn them.
- `request_conflict`: the id was used with other settings. Use a new one.
- `unknown_request`: you sent `retry` for an id the app never accepted. Send
  it without `retry`.

Limits worth knowing: sent together, conversions run in the order the app
accepts them, so a long film may fall behind a short one. HDR is known only from
the file's own label; an unlabelled HDR film converts with wrong colours. Black
outside a dome's circle is always black, whatever `background` is.

## Stopping and recovering

- Stop: `stop_sequence_convert {"request_ids": [..]}`. A stopped MP4 leaves
  nothing. Stopped frames stay as a shorter sequence; before the first is done
  nothing is kept. It can say `stopping`
  for a while. A request still answering `reading_source` has not been accepted
  and cannot be stopped yet.
- A row shows `result_sequence_id` only once that sequence exists. With `detail`
  the id is there from the start, and `result_exists` says whether it is made.
- Lost the ids: `get_sequence_convert_requests {}` gives all that run or wait;
  with `sequence_id`, everything sent for that sequence, ended ones too.
- Stop all: read without ids, then stop every id you got. That includes
  conversions the person started, so make sure that is what they want.
- A lost reply (`convert_outcome_unknown`): send exactly the same call with the
  same id. It keeps its id, whether or not the first one arrived.
- After the app restarted: read your old ids first (lost: by `sequence_id`; the
  read without ids no longer lists what was cut off). Finished ones are done.
  Send again, with a new id, only those that say `interrupted`. One that says
  `unknown` was never accepted, or belongs to another project: `project` in
  the reply names the open one.
- `failed` rows carry `code` and `reason`. Correct the cause, then a new id.

## Undo and changing a conversion

Undo: `set_sequence_lifecycle {"sequence_id": <new one>, "status": "trashed"}`.
The source was never changed.

Change one: `get_sequence` on the result returns `made_by`, with the source and
its settings. Send those again with your changes and a new `request_id`; it
makes another sequence. In `made_by.settings`, `source_format`, `target`,
`output` and `frame_rate` go at the top level of the call, the rest in
`settings`. For another `quality`, leave out the saved `output.video`; for
frames instead of MP4, leave out `video` and `quality`.
