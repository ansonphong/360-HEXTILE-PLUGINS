# Recipes

One line per task. Long examples (Recipes A–J, sequence JSON, library, Fractal): `get_guide(name="recipes-detail")`.

## How to work fast

- Shader on screen (or "this Shader"): orient with one read, `get_live_context {"view":"shader"}`. A Shader named by title: skip it and start with `shader_list_assets`. On screen: (`shaderId`, `writable`, witness, `studio_surface_id`, `lease`, `revision`, `saved_base`).
- Act by id: `shader_edit {"shader_id":..}` edits a Shader with no window and no open step, and saves itself; no `get_live_context` first for an off-screen Shader. One call per edit; put related entries (min with max, create with code) in one `edits` list.
- 403 `No document is open` or `connected:false`: do not poll. Ask the user to open a document or the Workshop, then try once.
- A ticket for a closed workshop is refused at once (`studio_closed`), naming the workshop to open; open it, then retry. Workshops sit at `/render`, `/sequence`, `/shader`, `/fractal` and `/project`; old addresses (`/renders`, `/create/shader`, `/renders/fractals`) redirect there. Requests that open something still navigate, and by-id Shader edits and starting renders need no open workshop.
- Lost reply: send the same request with the same `request_id`; it returns the recorded result; `request_expired` (409) means the record is gone, so check state, then use a new id. Use a new id for a new or repaired edit.

## Placeholders

- `W` = `project_context_witness`. `B` = `base` (`{"kind":"saved","working_revision":N,"document_hash":..,"source_hash":..}`). Every write reply returns the next `base`: chain with it, no re-reads. Presets, checkpoint and restore may omit `base`. `S` = `{"origin":"user","shaderId":"<id>"}`. `U` = a fresh UUIDv4.
- `L` = the lease `{"holder":"agent","generation":0}`. On screen, copy `lease` from `get_live_context {"view":"shader"}`. A Shader not on screen takes `L` as written: do not call `open_shader_workspace` for it; read the lease there only after a 409 `stale_lease`. It goes at the top level of `shader_edit`, never inside an edit:
  `{"shader_id":"S","request_id":"U","lease":{"holder":"agent","generation":0},"edits":[{"op":"set","address":["code"],"value":{"source.glsl":"<full file>"}}]}`
- `shader_edit` and `shader_get_asset_state` work on any My Library Shader by id without opening it; `get_live_context` only describes the Shader on screen. `W` is project-wide: one witness works for every Shader.
- On-screen Shader: `W` and `B` (= `saved_base`) come from `get_live_context {"view":"shader"}`. Any other Shader (or `get_live_context` shows a different one): `shader_list_assets {"search":"<name>"}` gives `W`, `S`, `base`; send the row's `base` as-is (not `saved_base`).
- Every `shader_*` write except `shader_edit` takes a UUIDv4 `request_id`. `shader_edit` takes any unique string.
- Library `library_intent` and `confirmation_scope` are filled for you on Presets, history tools and rename; send them only for delete (`"library_intent":"saved","confirmation_scope":{"operation":"delete","shader":S}`).
- "On screen" = mounted in the Workshop, else 403 `authority`.

## Who can be edited

- My Library (`origin:"user"`): everything below. Built-in: editable only when `writable:true` (APP dev mode). Project: read-only. Otherwise `read_only` → `shader_duplicate_asset` (or `shader_save_as` on screen), then edit the copy.

## Saving

- Change a My Library Shader's ID and folder name → `shader_change_id {"shader":S,"base":B,"project_context_witness":W,"request_id":U,"new_shader_id":"new_id"}`. If the reply is lost, use `shader_get_operation` with `scope:"asset"`, the original Shader ref and the original request ID.

`shader_edit` autosaves each accepted batch to the working copy and returns `commit` and `revision`. Read `edit_counts` and each `results[].outcome`. For a skipped operation or one that lost to a newer human edit, read `results[].reason` before making any correction. A lost reply uses the original request ID. A corrected edit uses a new request ID.

## Find what's open

- Which Shader is open → `get_live_context {"view":"shader"}`.
- Did this saved source reach the Workshop → `get_live_context {"view":"shader"}`. Match `preview.studio_surface_id`, `working_revision`, `document_hash` and `source_hash` to the mounted saved base. `presented` confirms a visible frame. For `failed`, read the source-mapped diagnostics. `showing_previous:true` marks an earlier frame.
- Preview `failed` with a diagnostic saying the Shader crashed the GPU driver → that exact source killed the viewer's GPU context and stays paused. Fix the source with `shader_edit` (a new source hash previews normally) or ask the user to press COMPILE once; do not loop retries.
- Create a named blank Shader → `shader_create_asset {"request_id":U,"project_context_witness":W,"action":"new","template_id":"hx_starter","title":"My Shader"}`. The title is optional. Recover a lost reply with `shader_get_operation {"request_id":U,"project_context_witness":W,"scope":"creation"}`.
- Find by name → `shader_list_assets {"search":"beam"}` (searches titles, not ids); returns `W`, `S`, `base`.
- Another Shader's title, tags, saved values → `shader_get_asset_state {"shader":S,"project_context_witness":W}`.
- On-screen parameters → `get_shader_parameters {"limit":32}`. Follow `next_cursor` with `{"cursor":"<next_cursor>"}` until null. The reply gives `count` and `max_parameters` (1,024). A wide enum continues with the same parameter id and the next slice of its options.
- Read GLSL and parameter help/labels/options, any Shader (off-screen Built-ins too) → `shader_get_asset_state {"shader":S,"project_context_witness":W,"include":["source","parameters"]}` — one call.
- Package files on disk (`shader.json`, `source.glsl`, `modules/*.glsl`) → `open_shader_workspace` (file flow only; the sibling `revisions/<NNNNNN>/` of `workspace_path` is the saved copy).

## Shader parameters

All: `shader_edit {"shader_id":"<id>","request_id":"<unique>","edits":[<entry>]}`. Ids from `get_shader_parameters`.

- Label / help / group / widget / clamp / default → `{"op":"set","address":["parameters","<id>","label"|"help"|"group"|"control"|"clamp"|"default"],"value":..}`.
- Min / max / step → `["parameters","<id>","min"|"max"|"step"]` — send min and max together.
- Rename dropdown options → `["parameters","<id>","option_labels"]` value `{"0":"A","1":"B"}` (all labels).
- Star / unstar a parameter (shown with an accent outline and the Workshop "starred only" filter) → `{"op":"set","address":["parameters","<id>","starred"],"value":true}`; unstar with `{"op":"delete","address":["parameters","<id>","starred"]}` (never `false`); `get_shader_parameters` reports `starred:true`.
- Current value → `{"op":"set","address":["values","<id>"],"value":0.7}`; reorder → `["order","parameters"]` with all ids.
- Add a slider → with `lease`: `{"op":"create","address":["parameters","glow"],"value":{"type":"float","default":0.4,"min":0,"max":1,"step":0.01,"label":"Glow"}}` plus a `["code"]` entry using `hxParam_glow`. A new float with valid `min < max` defaults to `control: "slider"`. Set `"control":"number"` to keep a numeric field.
- Remove a parameter → with `lease`: `delete` `["parameters","<id>"]` plus a `["code"]` entry without `hxParam_<id>`, in one call.
- Change type or options → with `lease`: `reshape` `["parameters","<id>"]` value `{"type":"enum","options":[0,1,2],"default":0}`.
- Tags / title → `["meta","tags"|"title"]`; clock → `["clock","bpm"|"speed"]`; size → `["output","width"|"height"]`; `["view","fov"]`; `["capture","seed"]`.
- Loop or timeline on a Shader with no timeline yet: send all three in one call (a lone `loop` is `skipped`): `["timeline","start"]` `[0,1]`, `["timeline","end"]` `[4,1]`, `["timeline","loop"]` `true`. Times are `[numerator, denominator]` seconds: `[4,1]` = 4 s, `[1,2]` = 0.5 s. After that one field works. Optional saved FPS: `["timeline","fps"]` `[30000,1001]` (reduced, 1 to 120; absent = 60). Read it for a sequence's `frame_rate`.
- Modulators (`mod_<24 hex>`), drivers, channels, image inputs, credits: recipes-detail. No `controls` yet: one ordered batch, recipes-detail.

## Shader code

- Edit the GLSL → read every file with `shader_get_asset_state {"shader":S,"project_context_witness":W,"include":["source"]}` (one call), then `shader_edit` with top-level `lease` and `{"op":"set","address":["code"],"value":{"source.glsl":"<full>","modules/x.glsl":"<full>"}}` — the value holds every file; an incomplete map is `skipped`. Read merge. Watch compile.
- Helper module → add `"modules/lib/noise.glsl"` to the map; `#include "modules/lib/noise.glsl"` in `source.glsl` (full declared path).
- Compile error → `prepare_failed` with `file:line:col`, nothing saved; fix, new request id.

## Presets and history

- Set a value and save it as a Preset, in one call → `shader_edit {"shader_id":"<id>","request_id":"<unique>","edits":[{"op":"set","address":["values","travel_speed"],"value":0.4},{"op":"create","address":["presets","warm"],"value":{"name":"Warm","values":{"travel_speed":0.4}}}]}` (Preset id: lowercase, no spaces). Parameter ids are usually the label in snake_case ("Travel speed" → `travel_speed`); a wrong id returns 400 `unknown_id` and saves nothing. Set → Preset → set → apply is 4 calls: `shader_list_assets` (for `S`, `W`), this edit, the next value edit, `shader_apply_preset {"shader":S,"name":"Warm"}`.
- Save a Preset → `shader_save_preset {"shader":S,"project_context_witness":W,"request_id":U,"title":"Warm"}` (on screen add `studio_surface_id`). It creates a revision.
- Apply a Preset → `shader_apply_preset {"shader":S,"name":"Warm"}`; the reply includes a minted `request_id` and the `project_context_witness` used. Recover with `shader_get_operation {shader, scope:"asset", request_id, project_context_witness}` using the reply's values; never resend the short form. `shader_get_presets` rows (`id`, `envelope_hash`) also work as `preset_id`/`id`, hash optional. Rename / delete still require `project_context_witness` and `request_id`; rename needs `name` (or `preset_id`) plus `title`.
- History → `shader_get_history {"shader":S,"project_context_witness":W,"kind":"revisions","newest":true,"limit":5}`; its thumbnail image → `shader_get_history {"shader":S,"project_context_witness":W,"thumbnail_of":"rev:N"}`.
- Previous version → `shader_restore_revision {"shader":S,"project_context_witness":W,"request_id":U,"steps_back":1}` steps back one restore point (one agent session, or one sealed point). Undoing a single edit means sending the inverse shader_edit. `shader_copy_revision` makes a new Shader; or a `target` `{"document_ref":"rev:34","document_hash":".."}` from history. Writes a new revision.

## Audio (Shader)

Steps, data tracks and recovery: recipes-detail "Shader Audio". `O` = the `owner` object a `shader_get_audio` reply returns; pass it unchanged. Timeline times are `{"num":"<int>","den":"<int>"}` seconds.

- Check Audio → `get_capabilities {}`: `audio_signals.contract` is `audio-signals/1` with `available:true` (else read `reason`); it lists the Audio tools, `edit_commands`, bounds and `supported_track_limit` (4 audio tracks; MIDI, CSV and label tracks are not counted).
- Read tracks or signals → `shader_get_audio {"shader":S,"project_context_witness":W,"selector":"tracks"|"signals","limit":20}`; follow `next_cursor`. 409 `page_changed` or 422 `invalid_cursor` → read again without `cursor`.
- Import a file → `audio_prepare_resource {"request_id":U,"owner":O,"source":{"kind":"local_file","path":"<abs .wav/.flac/.mp3/.mid/.csv/.txt>"}}`, then `audio_get_preparation {"receipt":"<receipt_id>","wait_s":25}` until `state` is `ready`. The path resolves in the APP.
- Attach it → `shader_edit_audio {"request_id":U,"owner":O,"command":{"command":"attach_track","receipt_id":"<ready resource receipt_id>","timeline_start":{"num":"0","den":"1"}}}`; the reply's `receipt.track_id` is the new track. It saves itself.
- One signal → `audio_prepare_signal {"request_id":U,"owner":O,"demand_id":U2,"signal_spec":{"id":"signal_<24 hex>","track_id":"<track_id>","measurement":{"kind":"rms","profile_id":"hann2048-hop512/1"},"gain":1,"attack":0.01,"release":0.2}}` (omit `normalization`: rms/band default to `track`, which stretches the whole file to 0..1, other kinds to `fixed_full_scale`; pass `rolling` with `window_s` to adapt over a window, or `fixed_full_scale` only for raw level); it starts the analysis itself, so wait on `audio_get_preparation` with `wait_s:25` and read `progress`. Then `shader_edit_audio` command `{"command":"create_signal","receipt_id":"<ready signal receipt_id>","alias":"kick","label":"Kick","output_min":0,"output_max":1}`.
- Four-signal set (audio tracks only; a data track takes one `create_signal`) → `shader_get_audio {..,"selector":"set_suggestion","track_id":"<track_id>"}`, prepare each of the four `proposals[].signal_spec`, then `shader_edit_audio` command `{"command":"create_set","specs":[{"receipt_id":..,"alias":..,"label":..,"output_min":..,"output_max":..}, ×4]}` in proposal order. `alias_collision` → read its `details`, then send again with a new `request_id`.
- Audio visualizer: prepare a Spectrum signal, create_signal, read `<alias>Count`/`<alias>(i)` in GLSL; call `<alias>History(x, age)` for waterfalls (History turns on when the shader uses it). Names, bands and History come from `shader_get_audio` `interface`; History length is `spectrum_history` on `create_signal` or a receipt-less `edit_signal` with `modulator_id`, `label`, `output_min`, `output_max`; GLSL: `get_guide(name="shader-cookbook", detail:true)`, "Using the spectrum in a shader".
- Drive a parameter → `shader_edit` `create ["drivers","<param>"]` with a `{"kind":"modulator","source":"<modulator_id>",..}` row (Recipe J shape), or name the alias in GLSL as `uniform float <alias>`.
- Nudge timing → `edit_signal {"signal_id":..,"offset_ms":-40}` (−1000..1000; negative leads the sound; visual only, no re-analysis). Swap the curve and its shaping in one atomic `edit_signal` with `receipt_id`, `modulator_id`, `label`, `output_min`, `output_max`.
- Monitor delay → `update_app_preferences {"changes":{"audio_monitor_latency_ms":40}}` (0..500; preview only, never renders).
- Render with Audio → the usual `preflight_shader_sequence` then `render_shader_sequence`; `get_shader_sequence {"sequence_id":..,"wait_s":25}` reports `companions` (soundtrack WAV and `timing.json`). Not `ready` with `retry_allowed:true` → `control_shader_sequence {"sequence_id":..,"action":"retry_companions","closure_sha256":..,"receipt_revision":<companions.revision>,"attempt_id":..,"destination":..}`.
- Refused → read `code` and `next_step`. Lost reply (`audio_outcome_unknown`) → read the outcome with the original `request_id` (`audio_get_preparation`, or `shader_get_operation` `scope:"asset"` for an edit), or resend the same payload with the same `request_id`; never a new id.

## Render and export

- Still → `shader_preflight_still_export {"shader":S,"project_context_witness":W,"studio_surface_id":"<sid>","request_id":U1,"base":B,"profile":"shader-raster-still/1","output":{"projection":"equirectangular","encoding":"png","width":8192,"height":4096,"supersampling":2,"output_path":"<abs>.png"}}`, then `shader_export_still {"shader":S,"project_context_witness":W,"studio_surface_id":"<sid>","base":B,"request_id":U2,"preflight_request_id":U1,"profile":"shader-raster-still/1"}` (no `output`; it comes from the preflight). On screen. Sizes are 2:1: 2K = 2048x1024, 4K = 4096x2048, 8K = 8192x4096. The folder must exist (it is not created for you; a missing one is named in the refusal). The reply usually says `completed`; only if it says running, read `shader_get_output_job {"shader":S,"project_context_witness":W,"profile":"shader-raster-still/1","request_id":U2,"wait_s":25}`.
- Frame sequence → `preflight_shader_sequence` then `render_shader_sequence` with one identical body (example in recipes-detail), read `get_shader_sequence` with `wait_s:25` while active. Needs `native-render/1` and `seed`; the folder must exist.
- MP4 video → same calls with `folder_export` JPG 100 plus `video {"format":"MP4",..}` (codec, encoder, rate control, loops, advanced; example in recipes-detail). Preflight returns the resolved `video` block — encoder, codec, per-size `options` and the size/disk estimate with `estimate_kind` — so read it before choosing. Poll `get_shader_sequence`; wait while `video_output` is queued/encoding/verifying, read `cancel_allowed`, and cancel or retry the encode with its observed `encode_id`. `loops` repeats frames and soundtrack and needs an exact loop length: a `video_loop_inexact` refusal carries `loop_fit` (frame count, exact duration, seconds) — set the render length to one of them or use loops 1. A deferred render makes its MP4 at export: add the same `video` to `preflight_shader_sequence_export` and `export_shader_sequence` (PNG/JPG), then read `folder_export.video_output` from `get_shader_sequence`. Auto soundtrack happens only when an audio-kind track overlaps the render range after placement and trimming; otherwise the MP4 is silent. `video_encode_failed` (frames complete, encoder failed) → `control_shader_sequence {"sequence_id":..,"action":"retry_encode","encode_id":"<video_output.encode_id>"}`.
- Reframe still or sequence → first read `shader_get_asset_state {"shader":S}` for `reframe_cameras`; create one with `shader_edit` `create ["reframe","<id>"]` plus `set ["order","reframe"]` and `expected_working_digest` (`base.document_hash` from that read or the last write reply; a camera batch without it is refused, and `working_digest_changed` means read again and rebuild). Then use the still or sequence calls above with `output {"projection":"reframe","camera_id":"<id>","width":1080,"height":1920,"fit":"keep_fov"}` (still adds `encoding` and `output_path`); no pose fields. Add `"preserve_360":false` to that `output` for Direct (renders only the camera frame; fast and sharp; the app default). Omit it for Preserve 360° (renders the full panorama, then crops; matches the 360 render). A history Shader must omit it: `false` is refused with `history_direct_reframe_unsupported`. The Preserve reply's `reframe` block gives `softness`; Direct has none. Continue and recovery keep the frozen method. Reframe sequences can export MP4 like other projections (direct PNG/JPG destination, even size). Poll, stop and recover by the original request as for any sequence (example in recipes-detail).
- Shader export status → read `shader_get_output_job` with the original export request ID and profile, or `get_shader_sequence` with the preflight sequence ID and compare the request hash. Pass `wait_s:25` while active instead of calling again. Use the reported phase, verified output and next action. Preflight reports qualified routes and codec options for the chosen output. A missing reply or record leaves the outcome unknown.
- Stop → `control_shader_sequence {"sequence_id":"seq_..","action":"stop","run_id":"<render_observation.run_id from get_shader_sequence>"}`; resume needs no `run_id`. More: recipes-detail.
- Library card picture → `set_sequence_cover {"sequence_id":..,"frame":12}` (frame Sequence) or `{"time_s":1.5}` (video Sequence); `{"clear":true}` resets to the automatic picture. Reply has `cover_rev`.

## Color Library

- Orient → `list_palettes {"scope":"global","limit":100}` (also `project` or read-only `builtin`); keep its `revision` for writable scopes (builtin has null), compare `total` with returned `palettes` and raise limit to at most 500 when needed. Every write uses the last list/write revision for its destination; on 409 `stale_revision`, list again and redo the intended edit.
- Create from named colours → convert each name to a #RRGGBB hex value yourself, then `save_palettes {"scope":"global","revision":R,"palettes":[{"name":"Sunset","colors":["#FF6B35","#F7C59F"]}]}`; omit `id` to create.
- Edit colours or name → `save_palettes {"scope":"global","revision":R,"palettes":[{"id":"<id>","colors":["#FF6B35","#F7C59F"]},{"id":"<other id>","name":"New name"}]}`; colors is the complete ordered replacement list (1–64), not a partial patch, so insert, remove, reorder or recolor by editing the full list; changing the count without `positions` clears them.
- Positions and alpha → `{"id":"<id>","positions":[0,0.3,1]}` sets one non-decreasing 0..1 stop per color, `"positions":null` clears them (even spacing); alpha is a color's 8th-digit pair (`#FF6B3580` ≈ 50%), and a 6-digit hex is opaque, so clear alpha by resending that color with 6 digits.
- Insert an in-between colour → `generate_colors {"mode":"mix","from":"#FF0000","to":"#0000FF","steps":1}` returns only in-between colors; insert them into the existing palette's complete `colors` array, then `save_palettes` with its id, full colors, and R.
- Harmony → `generate_colors {"mode":"harmony","base":"#FF6B35","rule":"analogous","count":5}` (optional `spacing`, ranges in the tool description; triad and square take none) returns `colors` and `base_index`; save the resulting colors with `save_palettes` and the current R.
- Regroup or rename one palette → `save_palettes` with `{"id":"<id>","group":"Warm"}` or `{"id":"<id>","name":"Dawn"}`; use `"group":null` to ungroup one palette.
- Rename, merge, ungroup a whole group → `rename_palette_group {"scope":"global","revision":R,"group":"Warm","to":"Sunset"}`; existing `to` merges, null ungroups, and reply `changed` counts affected palettes.
- Reorder palettes or whole groups → `move_palettes {"scope":"global","revision":R,"ids":["<id>"],"before":"<id>"}`; ids stay in one part, except ids exactly covering one whole named group move that group before another group's first id; null moves to the end. `invalid_move` means list and choose a valid part/boundary.
- Duplicate or copy between scopes → `copy_palettes {"from":"builtin","to":"global","ids":["<id>"],"revision":R}`; the revision is for `to`, reply `id_map` gives new ids. To move between scopes, copy to destination, verify, then `delete_palettes` from source with its own fresh revision (builtin cannot be deleted).
- Delete → `delete_palettes {"scope":"global","revision":R,"ids":["<id>"]}` is destructive; check exact ids first.
- Import and export → `import_palettes {"scope":"global","revision":R,"path":"<absolute .ase/.gpl/.json/.hex>"}` or use `text` instead of path (optionally `format` and `group`); `export_palettes {"scope":"global","ids":["<id>"],"format":"ase","path":"<absolute .ase>"}` writes a file, while JSON/GPL/hex may omit path for `text`. ASE requires a path; `overwrite` defaults false. Check import `notices` and export `bytes`/`count`.
- Use in a Shader ramp → read the palette with `list_palettes {"scope":"global","ids":["<id>"]}` and a ramp parameter id with `get_shader_parameters`; call `shader_edit {"shader_id":"<shader id>","request_id":"<unique>","edits":[{"op":"set","address":["values","<ramp parameter id>"],"value":[{"id":"stop_0","at":0,"srgb":[1,0,0]},{"id":"stop_1","at":1,"srgb":[0,0,1]}]}]}`. Use 1–8 stops (pick at most 8 colors) with distinct ids (`[a-z][a-z0-9_]*`); `at` is each palette position or evenly spaced 0..1 and must strictly increase (nudge equal positions apart); `srgb` is each hex channel /255 and drops alpha.
- Use in Post FX Gradient Map → read `get_live_context` and preserve the whole `post_process.hooks` array; in its `hook_id:"gradient_map"` entry set `gradient.stops` to 2–16 `{t,color,alpha}` stops, with `t` from palette positions (or evenly spaced), `color` as #RRGGBB and `alpha` as the AA pair /255 (1 when absent); call `apply_config_delta {"config_partial":{"post_process":{"hooks":[<the whole updated hooks array>]}},"doc_generation":"<from get_live_context>"}` (arrays replace wholesale).
- Refusals and lost replies → read `detail.code` (`stale_revision` → list and redo, `invalid_move` → correct the order, `no_project` → open a Project, 503 → report store issue). After any lost write reply, list first: if the change is present it landed; a resend is refused whenever the file changed since. Never auto-retry a create without listing.

## Queued render passes

- Queue a pass → `queue_render_pass {"render_id":..,"scope":"current_pass","config":{..},"active_pass_index":0}`. Use `scope` `current_pass` or `all_passes`; `config` is the full HextileConfig snapshot. This stores a waiting pass and starts no GPU work; the user loads it into the editor with Load in the APP, then renders it with Render.
- Read the queue → `list_queued_passes {"render_id":..}`. Remove one → `remove_queued_pass {"render_id":..,"queued_pass_id":..}`.

## Reframe Quick Shots

- Find Reframe availability → `get_plugin_catalog {}` for `hextile.reframe#tool`. Use `get_live_context {}` for the active desktop tool and `get_app_preferences {}` for `edit_reframe_enabled`.
- Save a shot → `capture_reframe_shot {"render_id":..,"source_node_id":..,"projection":"gnomonic","width":1920,"height":1080,"fov":90,"pan":0,"tilt":0,"roll":0,"encoding":"png"}`. Use `stereographic` for that projection. The record stores the horizontal FOV and source node. It adds no graph node.
- Recover or inspect → `list_reframe_shots {"render_id":..,"limit":50}`, then `read_reframe_shot {"render_id":..,"shot_id":..}` or add `"variant":"preview"`. After a lost reply, check the list and report any ambiguity before retrying.
- Delete a confirmed shot → `delete_reframe_shot {"render_id":..,"shot_id":..}`.
- Export a full framed file → `preflight_file_export` then `export_render_file`. Use `rectilinear` for a gnomonic shot or `stereographic` as-is. Pass the preflight revision and fingerprint and verify the destination.

## Offset

- Check availability with `get_plugin_catalog {}` for `hextile.edit.offset#tool`, operation `bake`. Read `edit_offset_enabled` with `get_app_preferences {}` and change it through `update_app_preferences` when requested.
- After approval, apply a spherical rotation to a saved render with `apply_render_offset {"render_id":..,"parent_id":..,"yaw":30,"pitch":0,"roll":0,"output_format":"png"}`. Use the exact source graph node and specify angles in degrees.
- Inspect committed nodes with `list_render_offsets {"render_id":..,"parent_id":..}`. If the apply result is unknown, use the original render and parent. Add the returned `node_id` when available. Report an ambiguous or unconfirmed result and do not replay the write.

## Spherical Mirror

- Check `hextile.edit.mirror#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_mirror_enabled` through `get_app_preferences {}`.
- After approval, call `apply_render_mirror {"render_id":..,"parent_id":..,"mode":"fold","axis_yaw":30,"axis_pitch":-5}` with the exact saved source and retained axis. Use `"mode":"reflect"` for reflection. The APP defaults to PNG.
- Inspect saved edits with `list_render_mirrors {"render_id":..,"parent_id":..}`. After an uncertain bake, compare the saved mode, normalized axis, and time with the original request before taking any further action.

## De-Pinch

- Check `hextile.edit.depinch#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_depinch_enabled` with `get_app_preferences {}`.
- After approval, call `apply_render_depinch {"render_id":..,"parent_id":..,"pole":"south","strength":0.45,"curve":4.5,"radius":0.6}` on the exact source node. North pole, radius 1 and PNG are the defaults.
- Inspect saves with `list_render_depinches {"render_id":..,"parent_id":..}`. After a lost reply, compare the parent, pole, strength, curve, radius and time with the original request. Report any ambiguity without replaying the bake.

## Möbius Warp

- Check `hextile.edit.mobiuswarp#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_mobius_warp_enabled` with `get_app_preferences {}`.
- After approval, call `apply_render_mobius_warp {"render_id":..,"parent_id":..,"yaw":30,"pitch":-5,"zoom":1.25,"twist":45,"twist_reach":0.6,"twist_curve":"smooth"}` on the exact source node. Angles are in degrees and output defaults to PNG.
- Inspect commits with `list_render_mobius_warps {"render_id":..,"parent_id":..}`. After a lost reply, compare the saved parameters and creation time against the original request. Report ambiguity without replaying the bake.

## Kaleidoscope

- Check `hextile.edit.kaleidoscope#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_kaleidoscope_enabled` with `get_app_preferences {}`.
- After approval, use `apply_render_kaleidoscope {"render_id":..,"parent_id":..,"mode":"radial","segments":12}` for radial slices, or use `"mode":"spherical"` with a spherical preset such as `"2_3_5"`.
- After a lost reply, call `list_render_kaleidoscopes {"render_id":..,"parent_id":..}` with the original source. Compare mode, parameters and creation time before reporting the outcome. Never replay an uncertain bake.

## Studio workflows

- List / read → `list_workflows {}`; `get_workflow {"origin":"builtin","id":"quick-scout"}`.
- Validate → `validate_config {"workflow_id":"quick-scout","origin":"builtin","overrides":{"prompt":{"global":"a neon city"},"input":{"path":"<abs seed image>","source":"file"}}}`. quick-scout without an input image validates `ok:true` but warns `run_workflow` would refuse; give it an input image or a seed (`generate_seed`).
- Run → `run_workflow {..same..}`, then `get_status {"run_id":..,"wait_s":25}`.
- Seed image → `list_360_loras`, `generate_seed`, `get_seed_job`.
- Import a video as a play-only Sequence → `create_video_sequence {"path":..,"name"?,"source_format"?}`.
- Editable frames from a video Sequence → `make_sequence_working_copy {"sequence_id":..,"start_frame"?,"end_frame"?}`; no range means the whole video, or a refusal naming the 10000-frame limit.
- Working copy status → `get_sequence_working_copy {"job_id":"wc_.."}` until `completed`, then use its `sequence_id`.
- Stop a working copy → `cancel_sequence_working_copy {"job_id":"wc_.."}`.
- Upscale, layers, Fractal, library, settings, docs: recipes-detail.
