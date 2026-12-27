# Recipes: detail

Index with placeholders (`W`, `B`, `S`, `U`, `L`) and the common one-liners: `get_guide(name="recipes")`.

## More Shader one-liners

- Attach or change an image, video or sequence input → `find_shader_media` then `shader_edit_input` (a folder of pictures first: `register_sequence_folder`); modes, clips, range, time, GLSL and refusals: card `get_guide(name="shader-media")`; full steps below in "Shader images".
- Modulator, driver block, control channel or binding → current declarations are arrays edited by id: `create ["modulators","mod_<24 hex>"]` with value `{"id":"mod_<24 hex>","kind":"envelope","alias":"BLAST","name":"Blast","on":true,"control":"blast_press","mode":"oneshot","attack":0.02,"release":0.4,"attack_curve":{"shape":"linear","exponent":1},"release_curve":{"shape":"ease_out","exponent":2},"output_min":0,"output_max":1}` (`["modulators","wave1"]` is 400 `invalid_address`); drivers are one block at `["scene.json","channels","param/<id>","driver"]` (or a preset/timeline member) with `{source, mappings, expression}`; control channels at `["controls","channels","<id>"]` and bindings at `["controls","bindings","<id>"]` with `{"id":..,"control":..,"source":..,"scale":..,"activation":..}` (Recipes I and J). On a Shader with no `controls`, a channel alone is 400 `invalid_value`; send one batch in this order: `set ["controls","camera"]` null; `set ["controls","profile"]` `{"id":"x/1","revision":1,"name":"X"}`; `set ["controls","instructions"]` text; `create` the channel; `create` the binding; `create` the modulator. Retired `label`/`enabled`/`input` modulator fields and `channel` bindings are refused with `unsupported_version`.
- Change credits → `shader_get_credits {"shader":S,"project_context_witness":W}` (on screen; 403 off screen) for `provenance_hash`, then `shader_propose_credits` with `"apply":true` when the user asked for the change (saved at once, `state:"applied"`; `applied:false` means the user turned that off and it waits on the Credits card). Without `apply` it is a suggestion a person applies. `changes` is ONE operation, each key once:
  `{"text":{"author":"Shane","attribution":"Desert Sand by Shane, https://www.shadertoy.com/view/ld3BzM"},"lineage":{"row":{"author":"Shane","title":"Desert Sand","url":"https://www.shadertoy.com/view/ld3BzM","contribution":"Original scene","relationship":"original","license_status":"unknown","evidence":{"basis":"user_declared","note":"User supplied the URL"}}}}`.
  `text` values are plain strings (author, attribution, license), never JSON; old values are kept automatically. `lineage` takes one `row` (append) or `row`+`index` (change that row); send one proposal per extra source. `record` fingerprints the code and is not for credits; leave out `contributor`, `contribution`, `licenses_append` unless asked.
- Put another Shader on screen → `shader_open_asset {"project_context_witness":W,"request_id":U,"target":{"origin":"user","shaderId":"<id>"},"shader":S_current,"studio_surface_id":"<sid>"}`, then `shader_get_operation {"request_id":U,"project_context_witness":W,"scope":"asset","shader":S_current}` — the user is asked; never retry a dismissed request. Not needed to edit (off-screen Shaders need no `get_live_context` before `shader_edit`; only on-screen work does).
- Check the MCP build and render contract → `get_capabilities {}`.
- Read a Shader's parameter help, labels or GLSL when it is not on screen → `shader_get_asset_state {..,"include":["parameters","source"]}` (see the index).

## Shader library

- To change the ID and folder name → `shader_change_id {"shader":S,"project_context_witness":W,"request_id":U,"base":B,"new_shader_id":"new_id"}` for My Library. Check the returned `shader_id` and use it for later edits. Saved sequences can still refer to the former ID. A lost reply can be checked with `shader_get_operation` using `scope:"asset"`, the original Shader ref and the original request ID. An identical retry in the same Project recovers the original result.

- To duplicate → `shader_duplicate_asset {"request_id":U,"project_context_witness":W,"shader":S,"base":B,"destination_origin":"user","title":"Copy"}` — returns the new `shaderId`; the copy is not opened. Add `"folder_id":F` (or `null` for top level) to file it into a folder in the same call.
- To rename (Library title) → `shader_rename_asset {"shader":S,"project_context_witness":W,"request_id":U,"base":B,"title":"New"}` (`base` required here; owner fields filled) — `origin:"user"` only; current format 2 writes `meta.name` and keeps `meta.tags`; the id does not change. To edit only the package name use `shader_edit {"schema":2,...}` `set ["meta","name"]` (`["meta","title"]` is retired). Preset rename needs only `name`/`preset_id` plus `new_name` (and optional `expected_preset_hash`); Preset delete only `name`/`preset_id`; no base or confirmation scope.
- To delete → `shader_delete_asset {"shader":S,"project_context_witness":W,"request_id":U,"base":B,<saved-shelf fields, operation "delete">}` — `origin:"user"` only.
- To export a .hexshader, or copy a Shader into another Project → `shader_export_bundle` or `shader_export_to_project`, on screen or not; the export carries every current member (`scene.json`, presets, timelines, code, images, credits) and the clips as chosen: "Shader images", recipe 14.
- Create, paste and fork replies return a saved receipt with the new `base`; if the reply is lost, `shader_get_operation` with `scope:"creation"` and the request id finds it. Writes whose reply is lost recover via `scope:"asset"` (a restore replay with the same id is a 409 `request_conflict`).
- To make a new Shader → `shader_create_asset {"request_id":U,"project_context_witness":W,"action":"new","template_id":"hx_starter","space":"direction_360","title":"T"}`. Omit `title` for `Untitled Shader`. To create from GLSL, use `"action":"paste","source":"<GLSL>","title":"T"`. New Shaders are format 2 (`"hexshader":2`) with required `scene.json`.
- To Save As → `shader_save_as {"shader":S,"project_context_witness":W,"studio_surface_id":"<sid>","request_id":U,"title":"Copy"}` — on screen. It replies `pending` and the Workshop switches to the copy. `shader_get_operation` may say unknown or 404 even though the copy exists: confirm with `shader_list_assets`. To go back use `shader_open_asset` (asks the user).
- To fork a revision → `shader_fork_asset {"shader":S,"project_context_witness":W,"request_id":U,"action":"fork","expected_document_hash":".."}` (schema only).
- To copy a revision as a new Shader (random id) → `shader_copy_revision {"shader":S,"project_context_witness":W,"request_id":U,"base":B,"destination_origin":"user","target":{"document_ref":"rev:34","document_hash":".."},"library_intent":"saved","confirmation_scope":{"operation":"shader_copy_revision"}}`; `target` comes from `shader_get_history`. Copy and restore use the exact verified member inventory (including `upgrade` evidence or its absence).
- To preview history compaction → `shader_history_retention {..,"action":"preview","mode":"current"|"checkpoints"}`.
- To collapse history to one revision → preview `shader_history_retention {..,"action":"preview","mode":"current"}`, report `removed_revisions`/`removed_checkpoints`/`kept_for_renders`, and ask the user to run Keep only in History (agents cannot run mode current). Old format-2 history starts fresh after the one-shot update; old history stays in the verified backup.
- To import a .hexshader → `shader_import_bundle`: "Shader images", recipe 15. The new shaderId comes from the file name, not the title. Old-format files are refused `unsupported_version` (“This Shader was made with an older version.”) with zero writes.
- To move into a folder → `shader_get_library_organization {"project_context_witness":W,"origin":"user"}` for `revision`, then `shader_organize_library {"request_id":U,"project_context_witness":W,"origin":"user","library_session_id":"<UUID>","expected_revision":"<revision>","command":{"kind":"moveShader","shaderId":"<id>","folderId":"<folder>"}}`; `folderId:null` moves it back to the root.

## Migrate all my Shaders (format 2 manual recovery)

The one-shot Shader library update converts each Shader's current saved state, presets, resources and built-ins to format 2. Whole-library Start, Retry and Restore are human actions in the update prompt or Settings > Storage. No MCP tool starts, retries or restores the whole library; never claim to have run one. The per-Shader retry is the shared native Try again operation, exposed as `shader_retry_migration`.

**Whole-library update (1.3 → 1.4).** 1.4.0 converts the whole Shader library once. There is no old-format reader: until it has run, old Shaders, bundles, links and presets return `unsupported_version` ("This Shader was made with an older version.").
- **Signals.** While the library still needs its update, is updating or its update stopped, `shader_list_assets {"shelf":"user"}` (or `"project"`) and `shader_create_asset` return 409 `shader_library_needs_update` ("This Shader library needs updating. The user starts it in Settings > Storage."); opening or editing one of its Shaders returns `unsupported_version`; an unfiltered `shader_list_assets {}` silently omits those rows (only Built-ins), so recheck with `shelf:"user"` before saying the library is empty; `shader_retry_migration` returns `shader_not_flagged`. No MCP tool reads the update's progress, so ask the user what the update window says.
- **Tell the user** (never start, retry or restore it yourself): "Open 360 Hextile and press Start update in the Shader library update window (or Settings > Storage). It takes about 10-20 minutes for 500 Shaders, and Shader work is unavailable until it finishes." If it stopped, the same window offers Retry. Wait for the user to say it finished, then list again.
- **What it does.** It makes a verified backup first, converts, checks, then swaps the library folder. On any failure the library is left exactly as it was.
- **Held folder.** If another program has the library folder open (a code editor, File Explorer, a terminal sitting in the folder, a sync tool), the update waits at the last step and shows "Another program has your Shader library folder open"; it continues by itself once the folder is free. After 30 minutes it stops with "Another program is using your Shader library folder. Close any editor or File Explorer window that has it open, then press Retry." If files in the library changed while it waited, it stops with "Your Shader library changed while the update was waiting. Press Retry to update it again." The agent itself can be the blocker: move any shell working directory out of the library folder and close editors or file watchers you opened there, then tell the user to close editors, File Explorer windows and terminals on it and let the window continue or press Retry.
- **Backup.** My Library's backup is `<user_data>\.shaders-format-2-backup` (folder `library` plus `manifest.json`); a Project library keeps its own beside its `shaders` folder. When a Retry finds the library changed since its backup, it keeps the old one as `.shaders-format-2-backup-earlier-<YYYYMMDD-HHMMSS>` and makes a fresh one. An agent only reads these folders: never edit, move, rename or delete the backup or any `-earlier-` folder.
- **History.** Edit history from before the update is not converted; it remains only in the backup, read-only. Checkpoints and history made in 1.4 work normally (`shader_checkpoint`, `shader_get_history`, `shader_restore_revision`, `shader_copy_revision`).

**Flagged Shaders after the update.** Each Shader either converted or is flagged (`migration_status: "needs_update"` with a `reason`). Fix them one by one:

1. **Collect flagged ids.** Use the existing `shader_list_assets` pages. Call `shader_list_assets {}` once without a witness; keep the returned `project_context_witness` as `W`. Follow `next_cursor` (sending `{"cursor":"<next_cursor>","project_context_witness":W}`) until `next_cursor` is null; use `refresh:"all"` or `"id,id"` to reread. Every row with `migration_status: "needs_update"` is flagged and carries `id`, `name` and a short `reason` (flagged rows have no saved `base`). Keep the ids in order and deduplicate across pages.
2. **Retry each flagged Shader.** For each flagged row call `shader_retry_migration {"shader_id":"<row id>","project_context_witness":W}`. A `{"schema":2,"id":..,"name":..,"migration_status":"updated"}` reply means the shared native retry converted that id; record it as **converted**. A `{"schema":2,"id":..,"name":..,"migration_status":"needs_update","reason":..,"backup_location":"<absolute path>"}` reply means it is **still flagged**: the row and its reason stay, and `backup_location` is the saved input location in the verified backup. A lost or uncertain retry reply is reconciled by reading `shader_list_assets` again (the page carries the current row state), not by minting a new tool or whole-library action.
3. **Read the backup read-only for a still-flagged Shader.** Do not edit, move, rename, delete or checkpoint anything in the verified backup, and do not erase or rewrite old history. Read the saved old values and code from `backup_location` and the old package files beside it (`shader.json`, `scene.json` when present, `source.glsl`, `modules/*.glsl`, old preset data) using trusted local reads: `get_local_access_status` first, then `local_file_stat {"path":"<path>"}` for `{size, sha256, version}` and `local_file_read {"path":"<path>","expected_version":"<version>","offset":..,"max_bytes":..}` (UTF-8 or base64) until `eof`. If trusted local access is unavailable, use the host's own read-only filesystem tools; never write to the backup.
4. **Rebuild a current Shader with checked tools.** Choose the old values/code that map to current declarations and omit/leave to repair anything that cannot carry. Create a separate current Shader (do not touch the flagged row):
   `shader_create_asset {"request_id":U,"project_context_witness":W,"action":"new","template_id":"hx_starter","title":"<old name> (rebuilt)"}` (or `action:"paste"` with the old GLSL as source; recover a lost reply with `shader_get_operation` scope `"creation"` and the original `request_id`). Read the new Shader's `S`/`base` from `shader_get_asset_state`.
   Then edit with `shader_edit {"schema":2,"shader_id":"<new id>","request_id":"<unique>","lease":L,"edits":[...]}` in batches:
   - declarations as display-ordered arrays, creating each item with its complete current object including `id` (`parameters` with `name`, `type`, `default`, `min`/`max`/`step`, `widget`, `options:[{value,name}]`, colour `[r,g,b]`, ramp stops `{id,at,color}`; `modulators` with `name`/`on`/`control` or `signal_id`; `controls.channels`/`bindings` arrays with `name`/`control`; `reframe` array items `{id,name,projection,frame}`);
   - scene values and driver blocks at `["scene.json","channels","param/<id>","value"]` and `["scene.json","channels","param/<id>","driver"]`, with `source`/`mappings` (`{id,modulator|control,range|add}`) and typed `expression.refs` (`{modulator}`, `{control}`, `{value}`, `{curve}`, `{broken}`); old `values` become whole values, old `drivers` rows become typed mappings, old colours/ramp stops unwrap to current shapes;
   - exact fraction-string range/clock/clip times in `["scene.json","range"]`, `["clock","anchor","time"]`, and `["playback","fps"|"loop"]` for old timeline loop/fps; old `timeline.start`/`end` become the scene `range`;
   - complete GLSL at `["code"]` (every file, including modules) and `["meta","tags"]` / `["meta","name"]` as needed.
   Read every `shader_edit` reply (`results[].outcome`, `reason`, `compile`); fix refused/skipped rows with a new `request_id`. Preserve existing ids where the old values can map cleanly; list any old value whose parameter or declaration changed meaning, is missing, or cannot be represented as **left to repair** instead of silently dropping it.
5. **Recover a preset from the backup.** Keep the backup read-only. Build a current `presets/<preset id>.json` (`version:1`, `name`, `channels` of `{param/<id>:{value:...}}`; capture/output/motion only when they can be carried) and create it with `shader_edit {"schema":2,"shader_id":"<current id>","request_id":"<unique>","edits":[{"op":"create","address":["presets/<preset id>.json"],"value":{...}}]}`; alternatively set the values with `shader_edit` and save with `shader_save_preset {"shader":S,"project_context_witness":W,"request_id":U,"name":"<name>"}`. Verify with `shader_get_presets` (`id`, `name`, `member`, `preset_hash`) and `shader_apply_preset`; report any preset entry or value left to repair. Never edit the old preset/backup itself.
6. **Report.** List:
   - converted Shaders (the shared retry returned `migration_status:"updated"`);
   - rebuilt Shaders (old id/name → new current Shader id/name, plus any rebuilt presets);
   - still-flagged Shaders with their `id`, `name`, `reason` and `backup_location`;
   - values left to repair, with the old address/value or preset entry and the reason;
   - confirmation that the verified backup and old history were only read and remain unchanged.
7. **Commit and preserve.** Leave the flagged rows and verified backup in place for the human's whole-library Retry/Restore; if a later per-Shader retry converts the original id, report both assets and let the user choose what to keep. No agent tool deletes the old backup or frees its history.

## Playback (on screen, not saved)

- To play, pause or seek → `shader_control_clock {"shader":S,"project_context_witness":W,"request_id":U,"action":"play"|"pause"|"seek","time":2.5}` — the reply confirms the command was sent, not that playback started or the seek landed (Audio may still be buffering); read `get_live_context(view="shader")` to observe the clock. The playing view is the selected timeline when `animation.on` is true, otherwise the scene.
- To step one frame → `shader_step_frame {"shader":S,"project_context_witness":W,"request_id":U,"direction":1}` — `owner` is optional; omit it to step the Shader on screen.
- To read the frame preview → `shader_request_preview {..,"request_id":U,"base":B,"mode":"still","width":512,"height":256,"output":{..}}`, then poll `shader_get_preview` with the same `request_id` (a 512x256 frame took ~12 s), then `shader_release_preview`.
- To stop an export → `shader_stop_output_job` with the export `request_id` (U2), not the preflight id. It can return 404 `output_job_unknown` in the first seconds, and small stills finish before a stop lands; a stopped export reports 409 `dome_stopped` on the export call.

## Studio and render extras

- To change the open document's prompt → `apply_config_delta {"config_partial":{"prompt":{"global":".."}},"doc_generation":"<from get_live_context>"}`.
- To make a seed image → `list_360_loras`, `get_seed_memory_advice` (needs `lora_path`, `width`, `height`), `generate_seed`, `get_seed_job` (Recipe B).
- To upscale a still or folder → `run_workflow` builtin `upres-still` (Recipe E); folder or video: Recipe F; saved sequence: `inspect_sequence_upscale` then `upscale_sequence`.
- To describe an image → `describe_image {"source":"render_node","render_id":..,"node_id":..}`.
- To export a render file → `preflight_file_export {"render_id":..,"source_node_id":..,"folder_path":"<abs>","output_name":"x.png","projection":"equirectangular","encoding":"png"}`, then `export_render_file`. `output_name` includes the extension; `source_node_id` is the render row's `head`.
- To list Batch jobs → `list_batches {}` — 409 `batch_unavailable` until Batch is enabled in the APP.


- Read the frame preview → `shader_request_preview`, `shader_get_preview`, `shader_release_preview` (schema only). GPU Doctor → `request_shader_doctor {"request_id":U,"origin":"user","shader_id":"<id>","project_context_witness":W,"studio_surface_id":"<sid>"}` (flat, no `shader` object) then `get_shader_doctor`.

## Tile template settings

`hextile.template_overrides` is null or a partial set of six keys; a missing or null key keeps the template's saved value: `overlap` 0–0.45, `fov_margin` 0–60 degrees, `blur_radius` 0–1024 px, `blend_blur_radius` 0–1024 px, `overlap_opacity` 0–1, `blend_clip` 0–1. A root change does not reach passes: to change a pass, send the complete `passes` list with the `doc_generation` you read. When you change a pass's template, change `template` and `template_id` together and set its `template_overrides` to null.

1. Check a workflow with `validate_config` (or `run_workflow` with `dry_run:true`), then read `template_settings` per pass: `template`, `can_adjust`, `saved` and `in_effect`. For example `validate_config {"workflow_id":"painters-pass","origin":"builtin","overrides":{"hextile":{"template_overrides":{"overlap":0.3,"fov_margin":15}}}}`.
2. Apply live: read `get_live_context` for `doc_generation`, then `apply_config_delta {"config_partial":{"hextile":{"template_overrides":{"blur_radius":24,"blend_blur_radius":24}}},"doc_generation":"<from get_live_context>"}`. Reset with `"template_overrides": null`, or a null key for one setting.
3. Two passes with different settings: start from the `passes` list you read and keep every field, changing each pass's `hextile.template_overrides`; then send the whole list with `doc_generation` (arrays replace wholesale). An abbreviated example:

```json
{"config_partial": {"passes": [
  {"name": "Pass 1", "hextile": {"template": "Dodecahedron", "template_id": "tpl_4BC9D3DN", "template_overrides": {"overlap": 0.3, "fov_margin": 15}}},
  {"name": "Pass 2", "hextile": {"template": "Dodecahedron", "template_id": "tpl_4BC9D3DN", "template_overrides": {"blur_radius": 32, "blend_blur_radius": 32}}}
]}, "doc_generation": "<from get_live_context>"}
```

4. One tile: `try_edit` with a tile target carries a partial `template_overrides`, for example `{"kind":"tile","yaw":40,"pitch":0,"template_overrides":{"blur_radius":16}}`; keys left out keep the render's values in effect, a null key returns to the template's saved value, the result is echoed in `target`, and Spot targets refuse it.

## Queue a render pass

1. Use `list_runs {}` to find the saved render. Call `queue_render_pass` with the exact `render_id`, `scope` (`current_pass` runs only the active pass; `all_passes` runs every pass), the full `HextileConfig` object as `config`, and the active pass index. The APP validates the snapshot before storing it; nothing renders yet.
2. Call `list_queued_passes {"render_id":..}` to read summaries (id, scope, active pass index, creation time). Use `remove_queued_pass {"render_id":..,"queued_pass_id":..}` to delete one entry. A 404 means it is already gone.
3. A waiting pass is loaded with Load in the APP (it opens the render, applies the pass's settings and leaves the queue once they are saved), then rendered with Render. These are editor actions: no MCP tool loads or runs a queued pass, and composing one from a config write plus the native pass endpoint would race the open editor.

## Reframe capture, recovery, and file export

1. Use `get_plugin_catalog {}` to inspect `hextile.reframe#tool` and its capture availability or refusal reason. `get_live_context {}` can identify the active desktop tool. For explicit-pose capture and export an open viewer is optional. Spotlight, Track, applying a pose to the viewer, and revealing a shot in the OS remain desktop actions.
2. Call `capture_reframe_shot` with the exact `render_id`, `source_node_id`, `projection`, `width`, `height`, `fov`, `pan`, `tilt`, `roll`, and `encoding`. The FOV is horizontal in degrees. Use `gnomonic` or `stereographic`, and `png` or `jpg` with optional `jpeg_quality` from 1 to 100. The call returns a saved shot record or a native refusal in one response. Capture leaves the render graph and HEAD unchanged.
3. Use `list_reframe_shots {"render_id":..,"limit":50}` for the newest page. Use its `next_after_shot_id` as `after_shot_id` for the next page. Start a fresh first page after `stale_cursor`. Use `read_reframe_shot` with the same render and exact shot id for the saved pose, source and dimensions. Set `variant` to `preview` for a JPEG with a long edge of up to 512 pixels. Use explicit confirmation before `delete_reframe_shot`. Saved-shot access remains available when fresh capture is disabled.
4. For `reframe_shot_outcome_unknown` after capture, compare the saved records and their timestamps with the original render, source and pose. Use only fields present in the record. Concurrent identical shots can be ambiguous. Report that ambiguity before a new attempt. There is no capture job ID or cancellation call. For uncertain deletion, read the exact shot before any further write.
5. For a full framed file, pass the saved source and pose to `preflight_file_export` with `render_id`, `folder_path`, `output_name`, projection, encoding, width, height, horizontal `fov`, pan, tilt, and roll. Map `gnomonic` to `rectilinear`. Use `stereographic` for the other projection. The output name includes the extension, and the destination folder already exists. After approval, pass the same arguments plus `source_revision` and `output_fingerprint` from preflight to `export_render_file`. Verify the resulting file at the expected destination. If the response is lost, inspect the preflight destination before any retry.

Use `get_app_preferences {}` to read `edit_reframe_enabled`. With approval, change it through `update_app_preferences {"changes":{"edit_reframe_enabled":false}}` and reread `get_plugin_catalog {}` for effective availability.

## Reframe sequence

A Reframe is a moving flat camera over one finished render version or one 360 or dome sequence: one or more cameras with pan, tilt, roll, field of view and keys over a time range. It stays editable; each render of it makes a new flat sequence. The still-shot card is `get_guide(name="hextile.reframe")`; the camera-work card, styles and worked example are `get_guide(name="technique.reframe-film")`.

Chain: `get_live_context {"view":"focus"}` → `get_guide(name="technique.reframe-film")` → `look_at_render` / `look_at_reframe` → `create_reframe_sequence` → `edit_reframe_sequence` → `look_at_reframe` → `preflight_reframe_render` → `render_reframe` → `get_reframe_render`.

1. Orient with `get_live_context {"view":"focus"}`: it names the open render and the version on screen, whether this licence can key, plus `agent_preferences` (saved preferences such as a sequence style or length). For a render source, call `list_reframe_shots {"render_id":R,"limit":50}` before choosing subjects (continue with `next_after_shot_id`); read a shot's exact pose with `read_reframe_shot`. Saved shots are the places this person cares about, and their pan, tilt, roll, fov and projection become starting camera poses and keys. Then `look_at_render` on the source for the whole sphere (`panorama`, `around`) and close views; after a Reframe exists, `look_at_reframe` shows what its cameras do.
2. Create with `create_reframe_sequence {"request_id":U,"source":{"render_id":R,"node_id":"<finished version>"},"name":"Tour","cameras":[{"id":"cam1","name":"Main","projection":"gnomonic","pan":0,"tilt":0,"roll":0,"fov":90,"frame":{"width":1920,"height":1080}}],"fps":"30","range":{"start":"0","end":"30"}}`. `request_id` is a new UUIDv4. Up to 16 cameras; `keys` need Pro. The reply gives `sequence_id`, `revision`, `camera_ids`, `source`, `source_token` and whether keys are allowed (`can_key`); `get_reframe_sequence` also reads it later. After a lost reply, resend the same `request_id` with `"retry":true` to get the first answer.
3. Read before editing: `get_reframe_sequence {"sequence_id":..}` returns cameras, keys, range, revision, source and limits; long key lists come in whole time groups, so continue with `cursor` from `next_cursor` until `complete` is true. Edit with `edit_reframe_sequence {"sequence_id":..,"base_revision":<the revision you last read>,"request_id":U,"edits":[<1-64 typed edits naming camera and key ids>]}`; the reply gives the new revision. A stale revision is refused with the current revision and what moved: read again and rebuild the batch. After a lost reply, resend the same `request_id` with `"retry":true`.
4. Look with `look_at_reframe {"sequence_id":..,"camera_id":"cam1","times":["0","7",..]}` (up to 24 exact fraction times; `view` defaults to `camera`, or use `panorama`/`around` with `at`); continue with `cursor` from `next_cursor` for more moves. The reply has moment pictures and poses, the moves between keys in degrees, seconds and top-frame widths per second, plus `revision` and `source_token` for preflight. Check framing and every turn's speed, refine the keys, and look again; two rounds at most.
5. Preflight then render: `preflight_reframe_render {"sequence_id":..,"camera_id":"cam1","format":"mp4","revision":<from look>,"source_token":"<from look>","range":{"start":"0","end":"30"}}` (optional `width`, for example 640 for a small test sequence) checks frames, estimated bytes, soft moments and refusals and returns `preflight_id` and `can_start`; it refuses if the revision or source changed. `render_reframe {"preflight_id":"<preflight_id>","request_id":U}` renders exactly what was preflighted, and a preflight id can be rendered by that call until it expires, as long as the camera move and source are unchanged; if either changed, look again and preflight again. Read `get_reframe_render {"request_id":U}` until finished with `result_sequence_id` (`get_sequence` gives its file), or cancelled, interrupted or failed with why.
6. Lost replies and recovery: create and edit resend the same `request_id` with `"retry":true`; for `render_reframe`, resend the same `request_id` with `"retry":true` or read `get_reframe_render` by that same `request_id`. Never mint a new id for a lost reply. `look_at_reframe` and `preflight_reframe_render` save nothing and can be called again.
7. Cancel with `cancel_reframe_render {"request_id":U}`. If the sequence finished first, the reply says so and returns it. After a lost cancel reply, read `get_reframe_render` before trying again.
8. The Standard refusal: on Standard a fixed-camera Reframe can be created and rendered, but keys need Pro. Key edits answer HTTP 402 `license_required` ("Keyframes need Pro.") and change nothing. Tell the person before creating a moving camera and offer a fixed shot.
9. Styles and preferences: `get_guide(name="technique.reframe-film")` names Social reel, Slow tour, Reveal and Loop. With no style named, pick one from the request's words and shape and say which. Authority runs: the person's current words, then saved preferences, then the style's row, then the general advice. Save a stated preference with `save_agent_preferences` (whole document plus `base_revision`; on 409 `preferences_changed` merge into the returned content and save once more; after a lost reply call `get_agent_preferences` first). A saved preference such as "my reels are 20 s" is used next time.

## Convert sequences

Every control, cost and refusal is in `get_guide(name="hextile.edit.convert")`. No batch tool and no queue: the app runs them one at a time. You send them all and follow them together.

One sequence:

1. `convert_sequence {"sequence_id":S,"target":"fulldome","request_id":"temple-dome-1"}`. The reply is the request's row, usually `waiting` or `running`.
2. `get_sequence_convert_requests {"request_ids":["temple-dome-1"],"wait_s":25}` until `finished`; `result_sequence_id` is the new sequence.

Many sequences: one `convert_sequence` for each with its own `request_id`, without waiting between them. A refusal concerns only that one; keep its message and go on with the rest. Then follow them all in shared reads, as in step 6 below.

A folder of videos:

1. List the video files with your own file access. The app has no tool that lists a folder. If a name leaves you in doubt whether it belongs, say so.
2. `list_sequences {}` gives the full list; it has no search, so match in it yourself. An imported video has its file in `video_source.path` and, unless renamed, the file's name as `name`. Find the name first, then reuse the sequence if the path is the same file (compare without regard to case or slash direction). This keeps a second run over the same folder from adding everything twice.
3. `create_video_sequence {"path":"D:\\Videos\\temple.mp4"}` once for each of the rest. It plays the file in place and copies nothing. Without `source_format` a 2:1 video is read as 360, a square one as a dome and any other as flat, so pass `cubemap_cross` for a 4:3 cube cross and `fulldome_angular` for an Angular dome. After a lost reply, look in `list_sequences` before sending again.
4. Look at one picture: `preview_sequence_convert {"sequence_id":S,"target":"fulldome"}` for one video that stands for the rest. A wrong coverage or a tilt shows here, before hours of work. If the videos were made differently, look at one of each kind. For many or long videos, tell the person first what it will take: `inspect_sequence_convert` with `target` and `exact` gives one video's frames and size on disk.
5. `convert_sequence` for each video, with the settings you settled on and a `request_id` you can recognise, such as `dome-temple`. Do not wait between them. `reading_source` means that video is still being read: go on with the others, then send the same call again. Note every id with its file.
6. `get_sequence_convert_requests {"request_ids":[all of them],"wait_s":25}`, up to 200 ids in one read. It returns when one ends. Each row has its state, `frames_done` of `frame_count` and, while running, `seconds_left`. Repeat until none is `waiting`, `running`, `stopping` or `finishing`.
7. Report: how many were made, and each one that was refused or `failed` with the app's own `message` or `reason`. Do not retry a failure with a cause that has not changed.

If the app restarted halfway, read the same ids first and send again, with new ids, only those that say `interrupted`.

## Offset a saved render

1. Check `hextile.edit.offset#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_offset_enabled` with `get_app_preferences {}`. If an older APP omits the preference, update the APP before changing it. After the user approves a preference change, pass `{"changes":{"edit_offset_enabled":true}}` to `update_app_preferences`, then reread the catalog for effective availability.
2. Use `list_runs {}` to find the saved render and its `head`, or identify an exact graph node the user chose. The agent may choose this on a picture the user asked it to make or finish, and says what it did; otherwise ask first. Call `apply_render_offset {"render_id":"<render id>","parent_id":"<source node id>","yaw":30,"pitch":-5,"roll":0,"output_format":"png"}`. All angles are in degrees. Roll defaults to 0 and format defaults to PNG. The operation uses the saved source, creates an Offset graph node, and advances the render's head. The reply contains the render, parent and new node IDs plus the output dimensions. An open viewer is optional.
3. Use `list_render_offsets {"render_id":"<render id>","parent_id":"<source node id>"}` to read committed Offset nodes in reverse graph order. It returns IDs, creation time, angles and dimensions. The default page has up to 20 records, with a maximum of 50. Pass `next_after_node_id` as `after_node_id` with the same filters for the next page. Use `node_id` without a cursor for an exact read. A stale cursor requires a fresh first page. The native graph response is capped at 1 MiB.
4. If apply returns `offset_update_required`, update the APP to a version that exposes the bundled Offset operation. After an `offset_outcome_unknown` or lost reply, compare the committed nodes with the original parent, angles, and approximate request time. An absent match leaves the outcome unconfirmed, and concurrent identical requests can produce multiple candidates. Report uncertainty without replaying the write. The synchronous apply has no durable job ID, progress polling or cancellation endpoint. Use the desktop render history to undo a confirmed Offset.

## Apply Spherical Mirror to a saved render

1. Check `hextile.edit.mirror#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_mirror_enabled` with `get_app_preferences {}`. If an older APP omits the setting or returns `mirror_update_required` on apply, update the APP. With approval, change the preference through `update_app_preferences {"changes":{"edit_mirror_enabled":true}}` and reread the catalog.
2. Use `list_runs {}` to find the saved render and its `head`, or use the exact saved graph node the user chose. Only when the user asks for this look. Call `apply_render_mirror {"render_id":"<render id>","parent_id":"<source node id>","mode":"fold","axis_yaw":30,"axis_pitch":-5}`. Use `reflect` for reflection. Send the retained axis in degrees. The APP wraps yaw into `(-180, 180]` and accepts pitch from `-90` through `90`. Omit `output_format` for PNG or pass `"jpg"`. The bake creates a Mirror graph node and advances the render head. The reply gives the render, parent, and committed node IDs and output dimensions.
3. Call `list_render_mirrors {"render_id":"<render id>","parent_id":"<source node id>"}` for reverse graph order, including while the Mirror preference is off. The page defaults to 20 and accepts up to 50 records. Pass `next_after_node_id` as `after_node_id` with the same filters, or use `node_id` without a cursor for an exact read. Begin a fresh page after a stale cursor. The native graph response is capped at 1 MiB.
4. After `mirror_outcome_unknown` or a lost reply, compare the committed nodes with the original parent, mode, normalized axes, and approximate request time. A missing match leaves the outcome unconfirmed and identical concurrent bakes can produce multiple candidates. Report uncertainty without replaying the write. The synchronous bake has no durable job ID, progress polling or separate cancel endpoint for MCP. Use render history to undo a confirmed bake.

## Apply De-Pinch to a saved render

1. Check `hextile.edit.depinch#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_depinch_enabled` with `get_app_preferences {}`. Update the APP if it omits the preference or returns `depinch_update_required` on apply. With approval, change the preference through `update_app_preferences {"changes":{"edit_depinch_enabled":true}}` and reread the catalog.
2. Use `list_runs {}` to find the saved render and its `head`, or use the exact saved graph node the user chose. The agent may choose this on a picture the user asked it to make or finish, and says what it did; otherwise ask first. Call `apply_render_depinch {"render_id":"<render id>","parent_id":"<source node id>","pole":"south","strength":0.45,"curve":4.5,"radius":0.6}`. Strength runs from 0 through 1, curve is finite and at least 1, and radius is greater than 0 through 1. Pole defaults to north, radius to 1, and format to PNG. Pass `"output_format":"jpg"` for JPEG. The bake advances the render head and returns the render, parent and committed node IDs and output dimensions.
3. Call `list_render_depinches {"render_id":"<render id>","parent_id":"<source node id>"}` to read committed edits in reverse graph order, including while De-Pinch is disabled. The default page has 20 records and accepts up to 50. Pass `next_after_node_id` as `after_node_id` with the same filters, or pass the known `node_id` without a cursor for an exact read. Begin a fresh page after a stale cursor. The native graph response is capped at 1 MiB.
4. After `depinch_outcome_unknown` or a lost reply, compare committed nodes with the original parent, pole, strength, curve, radius and approximate request time. An absent match leaves the outcome unconfirmed. Identical concurrent bakes can produce multiple candidates. Report any uncertainty without replaying the write. The synchronous bake has no durable job ID, progress polling or separate cancellation. Use desktop render history to undo a confirmed bake.
5. For an image outside a saved render, use the APP's De-Pinch tool. Its image-promotion route accepts local paths and creates a new render whose ID is returned only after the write. The saved-render MCP workflow can reconcile a lost reply using the original render and source.

## Apply Möbius Warp to a saved render

1. Check `hextile.edit.mobiuswarp#tool` and its `bake` operation with `get_plugin_catalog {}`. Read `edit_mobius_warp_enabled` through `get_app_preferences {}`. Update the APP if it omits the preference or apply returns `mobius_warp_update_required`. With approval, enable it through `update_app_preferences {"changes":{"edit_mobius_warp_enabled":true}}` and reread the catalog.
2. Use `list_runs {}` to find the saved render and its `head`, or use the exact saved node the user chose. Only when the user asks for this look. Call `apply_render_mobius_warp {"render_id":"<render id>","parent_id":"<source node id>","yaw":30,"pitch":-5,"zoom":1.25,"twist":45,"twist_reach":0.6,"twist_curve":"smooth"}`. Set positive zoom. Yaw, pitch, roll and twist are in degrees. Roll, twist and twist core default to 0, and twist reach defaults to 0.5. Choose `smooth` (default), `linear`, `soft` or `sharp` for the curve. The bake clamps reach to 0 through 1 and core to 0 through reach. Output defaults to PNG. Pass `"output_format":"jpg"` for JPEG. The bake advances the render head and returns the render, parent and committed node IDs and output dimensions.
3. Call `list_render_mobius_warps {"render_id":"<render id>","parent_id":"<source node id>"}` to read committed edits in reverse graph order, including while Möbius Warp is disabled. The default page has 20 records and accepts up to 50. Pass `next_after_node_id` as `after_node_id` with the same filters, or pass the known `node_id` without a cursor for an exact read. The native graph response is capped at 1 MiB.
4. After `mobius_warp_outcome_unknown` or a lost reply, compare nodes under the original parent with the requested aim, zoom, roll and twist settings and approximate request time. An absent match leaves the outcome unconfirmed. Identical concurrent bakes can produce multiple candidates. Report uncertainty without replaying the write. The synchronous bake has no durable job ID for progress polling or cancellation through MCP. Use desktop render history to undo a confirmed bake.
5. Use the desktop Möbius Warp tool to promote a loose image. The native image route accepts local paths and returns the newly created render ID after the write. The saved-render MCP workflow can recover using the render and parent IDs from the original request.

## Apply Kaleidoscope to a saved render

1. Check `hextile.edit.kaleidoscope#tool` and `bake` in `get_plugin_catalog {}`. Check `edit_kaleidoscope_enabled` in `get_app_preferences {}`. If the APP omits the preference or reports `kaleidoscope_update_required`, update the APP. With approval, enable the tool through `update_app_preferences {"changes":{"edit_kaleidoscope_enabled":true}}` and reread the catalog.
2. Get the exact render and source node from `list_runs {}` or the node the user chose. Only when the user asks for this look. Call `apply_render_kaleidoscope {"render_id":"<render id>","parent_id":"<source node id>","mode":"radial","segments":12,"phase":24}`. Radial segments must be even from 4 through 48. For Spherical choose `2_2_n`, `2_3_3` (default), `2_3_4`, or `2_3_5`. `order_n` applies to `2_2_n` and accepts 2 through 24. Aim yaw, aim pitch, phase, and source angle use degrees. The bake advances the render head and returns the render, parent and committed node IDs and dimensions. PNG is the default, with `"output_format":"jpg"` also available.
3. Call `list_render_kaleidoscopes {"render_id":"<render id>","parent_id":"<source node id>"}` to inspect saved nodes, including while Kaleidoscope is disabled. The default page has 20 records and accepts up to 50. Continue with `next_after_node_id` as `after_node_id` using the same filters, or look up the known `node_id` without a cursor. The native graph response is capped at 1 MiB.
4. After `kaleidoscope_outcome_unknown` or a lost reply, compare candidates under the original parent using their shape mode, normalized parameters and approximate request time. An absent match leaves the outcome unconfirmed. Report ambiguity without replaying the write. The synchronous bake has no durable job ID for progress polling or cancellation through MCP. Use desktop render history to undo a confirmed bake.

## Fractal (open Fractal first)

Fractal is an optional Alpha plugin and may be off (`create_fractal_enabled: false` in `get_app_preferences`, or 403 `create_source_disabled`). Say so and ask before turning it on in Settings → Plugins or with `update_app_preferences`.

All writes copy the `witness` block from `get_fractal_context` unchanged and add a `client_request_id`. `get_fractal_context` replies `Fractal workshop is not mounted.` (503) until a Fractal scene is open; ask the user to open one (a ticket for a closed workshop is refused at once; see `recipes`).

- To see what is open → `get_fractal_context {}`.
- To change a value → `apply_fractal_edits {"client_request_id":"c1","witness":{..},"expected_draft_generation":N,"ops":[{"op":"set_base","target":"<id>","value":0.5}]}`.
- To play, pause or seek → `control_fractal_timeline {"client_request_id":"c2","witness":{..},"action":"seek","time":{"num":"3","den":"1"}}`.
- To save → `save_fractal_scene {"client_request_id":"c3","witness":{..},"mode":"save_as","target_scene_id":"scn_<8hex>"}`.
- To capture a still → `capture_fractal_still`, then `preflight_file_export` and `export_render_file`.
- To render a sequence → `preflight_fractal_sequence` then `render_fractal_sequence`.

## Library, settings, docs

- To list renders → `list_runs {}` returns 20 rows; pass `data.next_cursor` as `cursor` (and `limit` up to 100) for more; prompts → `search_library_prompts {"query":"neon"}`; sequences → `list_sequences {}`.
- To rename, favorite, duplicate or trash a render → `call_hextile_api {"method":"PATCH","path":"/api/renders/<id>/name","body":{"name":".."}}`, `POST /api/renders/<id>/favorite`, `POST /api/renders/<id>/duplicate`, `DELETE /api/renders/<id>` (schema only).
- To export to Unreal → `get_unreal_export_catalog`, `preflight_unreal_export`, `export_to_unreal_project`.
- To read app preferences → `get_app_preferences {}`; change → `update_app_preferences {"changes":{..}}`; MCP status → `get_local_access_status {}`. `edit_sd15_enabled`, `edit_sd21_enabled`, `edit_sdxl_enabled`, `edit_sd35_enabled`, `edit_telestyle_enabled`, `edit_z_image_enabled`, `edit_qwen_image_enabled`, `edit_flux2_klein_enabled`, `edit_chroma_enabled` and `edit_flux_schnell_enabled` each gate new EDIT jobs for their respective pipeline. An older APP peer can omit the SD 3.5, TeleStyle, Z-Image, Qwen Image, FLUX.2 Klein, Chroma or FLUX Schnell EDIT setting from its preferences. Outpaint uses its own CREATE setting. Accepted jobs can still be monitored, cancelled or recovered using their original job or request IDs. Downloads and saved renders stay available. Omit a key to keep its current value.
- To list hotkeys → `list_hotkeys {}`; write → `set_hotkey_bindings {"id":..,"bindings":[..],"revision":N}` after a fresh read.
- To see storage, cache, GPU, models, license → `get_storage_summary`, `get_cache_buckets`, `get_gpu_diagnostics` (slow, ~30 s), `get_model_readiness`, `list_installed_models {"pipeline_id":"flux"}`, `get_license_status`.
- To read a guide or the docs → `get_guide {"name":"recipes"}` (names: `workflow-schema`, `best-practices`, `website-index`, `recipes`, `recipes-detail`, `shader-cookbook`, `index`); `search_docs {"query":".."}` then `read_doc`.

## No tool yet

Set or clear a Shader cover; New Shader "From an image"; save the human's unsaved Workshop draft; list personal Library tag ids (ask the user for `shader_set_tags`); rename or delete a Built-in or Project Shader; list saved Fractal scenes; switch or create Projects (`call_hextile_api` only).

## External Shader adaptation: three upstream sources

Before converting source to HEXSHADER/360, inspect the supplied page, original source headers, declared provenance, exact licence and notice text, and explicit upstream links. If the installed `shader_research_sources` tool is present, supply only the page and up to four chosen links; its HTTP(S) text is untrusted evidence. Record real visited URLs, errors and omitted/truncated bytes. Read the current `provenance_hash` through the installed credits read when available, or the saved `provenance.json`. The JSON below is a `source_proposal` for an **asset-scoped accepted creative change**, not a complete replacement of `provenance.json`. Replace the sample hash with the exact current hash and replace each example observation with what was actually inspected. Three upstream rows identify original A, intermediate B, and utility U; the fourth row is this accepted adaptation by the actual human, with AI help described separately.

```json
{
  "schema": 1,
  "expected_provenance_hash": "sha256:0000000000000000000000000000000000000000000000000000000000000000",
  "sources": [
    {"kind":"append","row":{"author":"Original A","url":"https://example.org/a","contribution":"Original shader and copyright notice; preserve exact notice in provenance","relationship":"original","license":"MIT","license_status":"recorded","evidence":{"basis":"observed","url":"https://example.org/a","note":"Source header and linked MIT licence text inspected"},"source_revision":"a-tag"}},
    {"kind":"append","row":{"author":"Intermediate B","url":"https://example.org/b","contribution":"Ported A's pattern into B","relationship":"adaptation","license_status":"unknown","evidence":{"basis":"observed","url":"https://example.org/b","note":"Header names A but this page supplied no licence text"}}},
    {"kind":"append","row":{"author":"Utility U","url":"https://example.org/u","contribution":"Reused noise utility","relationship":"original","license":"MIT","license_status":"recorded","evidence":{"basis":"observed","url":"https://example.org/u","note":"Utility header and licence text inspected"},"source_digest":{"kind":"sha256","digest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"}}},
    {"kind":"append","row":{"author":"Current human creator","contribution":"Accepted HEXSHADER/360 adaptation of A via B using U","relationship":"adaptation","license_status":"unknown","ai_assistance":"AI helped convert GLSL; human reviewed and accepted","evidence":{"basis":"user_declared","note":"Human identified the accepted creative change"}}}
  ]
}
```

If B is inaccessible, keep its row `license_status:"unknown"`, with `evidence:{"basis":"user_declared","note":"User supplied B link; fetch failed"}` and the fetch error in the report. If B's header and page disagree, use `license_status:"conflicting"` and `basis:"observed"` with both observations in `note`; preserve both exact notices in the acknowledged provenance. If ancestry is only recognizable by a code pattern, use `basis:"inferred"` and `license_status:"unknown"`; never turn that inference into `recorded`. Keep any existing source rows and opaque fields, `retained_credits`, and `distribution` unchanged. A source proposal can append or change a lineage row only. Remove, reorder and current-credit correction use the native Credits & Sources path, which archives the old canonical row. Reuse the same adaptation row on later saves of the same adaptation, then read the saved credits and notices. A private export is not permission to distribute.

## Timelines and keys

- Timelines: `shader_edit` gesture edits send `{"op", "address", "value"}` alone in a batch. Create, rename, duplicate, delete, select (`["animation","selected"]`), turn on (`["animation","on"]`) or set length with `timeline_new`, `timeline_rename`, `timeline_duplicate`, `timeline_delete`, `timeline_select`, `timeline_on`, `timeline_length`, `timeline_return_length`, `timeline_import` (optional `parts`), `item_duplicate`.
- Keys at `["timelines/<id>.json"]` (`key_first` also `["timelines"]` for the playing view): `key_first`, `key_add`, `key_update`, `key_move`, `key_delete`, `key_ease`, `key_handles`, `key_stop`, `row_key`, `row_ease`, `row_handles`, `row_stop`, `row_distribute`, `keys_mute`, `return_keys`, `curve_read_insert`. Times are exact fraction strings; ids come from a read; the reply carries a `report` per gesture.
- Source, ownership, transfer and presets: `value_set`, `own_value`, `return_value`, `source_choose`, `hold_steady`, `return_driver`, `driver_edit`, `curves_paste`, `curves_import`, `detached_attach`, `transfer_send`, `timeline_audio`, `preset_apply`, `preset_save`, `look_make`, `look_save`.
- Saved curves: `curve_apply` applies one inline Curve to a lane's keys; `list_keyframe_curves`, `get_keyframe_curve`, `save_keyframe_curve`, `delete_keyframe_curve` manage the library. Steps and examples: Saved curves and Apply curve below.
- First animation, one batch (Shader without timelines; `key_first` creates, selects and turns on "Timeline 1"):
  `[{"op":"key_first","address":["timelines"],"value":{"channel":"param/zoom","time":"0","value":0.2,"ease":"ease-in-out"}}]`. Take the timeline id from its `report`, then
  `[{"op":"key_add","address":["timelines/<id>.json"],"value":{"channel":"param/zoom","time":"5/2","value":0.8}},{"op":"selected_range_set","address":["timelines/<id>.json"],"value":{"start":"0","end":"5/2"}}]`.
- Key rules: `channel` is one number (`param/zoom`, `param/tint/r`); key a whole colour or vector with `row_key` `{"row":"param/tint","time":"1","values":{"param/tint/r":1,"param/tint/g":0.5,"param/tint/b":0}}`. Ramp stops take no keys. A key's `ease` shapes the move to the next key: `hold`, `linear`, `ease-in`, `ease-out`, `ease-in-out`, `smooth` or `{"bezier":{"out":[x,y],"in":[x,y]}}`; only float and angle channels take one (angles stored in radians), int, bool and enum keys hold. `stop` (seconds) holds the value before that move and must end before the next key. `key_add` on an existing key's time updates it; without `value` it inserts the curve's own value. `key_move` onto another key refuses `key_collision`. Bézier handle numbers, presets, overshoot and clamping: Bézier eases below.
- A timeline reads the scene for everything it does not own, and one timeline plays at a time. `value_set` at `["timelines"]` edits what plays; where keys play it needs `time` and keys there, or it refuses. `source_choose` to anything but `keyframe` mutes the keys and keeps them, as `preset_apply` does for the keys it covers. `timeline_new` selects the new timeline and leaves `on` as it is; `timeline_import` changes neither. `timeline_length` and `scene_range_set` move no key.
- Crop or extend a timeline: `[{"op":"timeline_length","address":["timelines/<id>.json"],"value":{"start":"3","length":"6"}}]` keeps 3 to 9 s. `start` is optional and defaults to the current start. Keys outside stay stored, still shape the motion, and play again when the old `start` and `length` are set back. Add `"stretch":true` only when the user asks to fit the keys and Stops to the new span. Key times and ranges you read and write are stored times; the Workshop shows them counted from `start`, so 1 s on its ruler is time `"4"` here.
- Selected range (**Selection Range** in the app) on `["scene.json"]` or a timeline: `selected_range_set`, `selected_range_i`/`selected_range_o` (`fps`, `playhead`), `selected_range_clear`, `scene_range_set`; optional `owner` and `range` pins refuse with `value_out_of_domain` when stale.
- Reads: `shader_get_asset_state` returns `on`, `selected`, `timelines`, `timeline_count` and `key_count`; `include:["timelines"]` pages `timeline_content {entries, total, next_cursor}` and `cursor` reads the next page. `get_live_context(view="shader")` adds the counts and `timeline_content_read`. `get_capabilities.keyframes_enabled` reports the tier.
- Standard: key writes answer 402 `feature_not_licensed` and write nothing; reads and value or `selected_range` edits work. Refusal codes: `invalid_request`, `duplicate_id`, `not_authorable`, `unknown_timeline`, `unknown_key`, `unknown_address`, `not_keyable`, `value_out_of_domain`, `meaning_mismatch`, `policy_required`, `key_collision`, `budget_exceeded`, `cycle`.
- Render scope: `preflight_shader_sequence` and `render_shader_sequence` take `scope` `whole` (default without timing) or `selected` and optional `timeline_id`; omit timing fields. Preflight returns `scope`, `timeline_id` and `schedule`; `selected` with no selection refuses `invalid_timeline`.

### Bézier eases

A Bézier ease is stored on the key that starts the segment. It shapes the move to the next key (after that key's `stop` if it has one). Key ids come from a timeline read (`shader_get_asset_state {"include":["timelines"]}`).

- One key, copyable (Sine in on a `0.2` to `0.8` segment, `D = 0.6`): `shader_edit {"schema":2,"shader_id":"<shader id>","request_id":"<unique>","edits":[{"op":"key_ease","address":["timelines/<id>.json"],"value":{"channel":"param/zoom","key_id":"<key id>","ease":{"bezier":{"out":[0.12,0],"in":[0.39,-0.6]}}}}]}`. `key_ease` takes exactly `channel`, `key_id`, `ease`; the shape is `{"bezier":{"out":[x1,outValue],"in":[x2,inValue]}}`. A float or angle key takes one; int, bool and enum keys refuse `value_out_of_domain` (HTTP 402 `feature_not_licensed` on Standard). `key_add` / `key_first` take `ease` in the same shape. `key_update` changes only a key's `value` and keeps its ease, so the handle offsets stay as stored and the segment reshapes; read the keys and set `key_ease` again when the ease should follow the new value. Refusals: `invalid_request` (missing or extra fields), `unknown_timeline`, `unknown_address`, `not_keyable`, `unknown_key`, `value_out_of_domain` (a bad ease or a non-float key).
- Several keys, one batch: one `key_ease` edit per key, at most 64 edits per `shader_edit` request (a bigger list is refused and nothing is written). A batch saves whole or not at all. Copyable, two keys on `param/zoom` with values `0.2`, `0.8`, `0.2` (Sine in on the rise, `D = 0.6`; Sine out on the fall, `D = -0.6`): `shader_edit {"schema":2,"shader_id":"<shader id>","request_id":"<unique>","edits":[{"op":"key_ease","address":["timelines/<id>.json"],"value":{"channel":"param/zoom","key_id":"<k1>","ease":{"bezier":{"out":[0.12,0],"in":[0.39,-0.6]}}}},{"op":"key_ease","address":["timelines/<id>.json"],"value":{"channel":"param/zoom","key_id":"<k2>","ease":{"bezier":{"out":[0.61,-0.6],"in":[0.88,0]}}}}]}`. `row_ease` `{"row":"param/tint","time":"1","ease":{..}}` writes one identical ease to every member key at that row and time; the offsets are then the same numbers in each member's own units.
- Handle numbers (web-style, as in `cubic-bezier(x1, y1, x2, y2)`): for the segment from the left key (value `vL`) to the right key (value `vR`), with `D = vR - vL`, `out = [x1, y1*D]` and `in = [x2, (y2 - 1)*D]`. Read back: `x1 = out[0]`, `y1 = out[1]/D`, `x2 = in[0]`, `y2 = 1 + in[1]/D`. `y1` and `y2` are value positions: 0 is the left key's value, 1 the right key's; below 0 or above 1 overshoots. The same four numbers work for rising (`D > 0`) and falling (`D < 0`) segments; `out[1]` and `in[1]` are offsets in the parameter's units (radians on an angle lane), so their sign follows `D`. Examples: `cubic-bezier(0.4, 0, 0.2, 1)` from `0.2` to `0.8` (`D = 0.6`) gives `out = [0.4, 0]`, `in = [0.2, 0]`, and from `0.8` to `0.2` (`D = -0.6`) gives `out = [0.4, 0]`, `in = [0.2, 0]` again; `cubic-bezier(0.25, 1, 0.75, 0)` from `0` to `4` gives `out = [0.25, 4]`, `in = [0.75, -4]`, and from `4` to `0` gives `out = [0.25, -4]`, `in = [0.75, 4]`.
- Equal values (`D = 0`): the web form cannot express a bump. `out[1]` and `in[1]` are offsets in the parameter's own units, written directly; `y1` and `y2` are not used, and offsets of `0` hold the value flat. Example: keys at `1` and `1` (`param/gain` from `1` to `1`, `D = 0`) with `out = [0.25, 0.4]`, `in = [0.75, 0.4]` rise about `0.3` above `1` and come back.
- Handle limits: `x1` and `x2` are handle times as fractions of the travel; each is normally in 0..1, and the door admits a longer handle that still keeps time monotone: `x1 >= 0`, `x2 <= 1`, and either `x1 <= x2` or `(x1 - x2)^2 <= x1*(1 - x2)` (e.g. `x1 = 1.1`, `x2 = 0.25` passes). Any finite `y1`, `y2` is admitted; a pair outside the test refuses `value_out_of_domain`.
- Ease presets: the 15 named shapes, as shown numbers `x1, y1, x2, y2` (the same numbers the app stores once). Store them with the mapping above: `out = [x1, y1*D]`, `in = [x2, (y2 - 1)*D]`. On a rising `0` to `1` segment (`D = 1`) that is `out = [x1, y1]`, `in = [x2, y2 - 1]`; on a falling `1` to `0` segment the offsets negate.

| Preset | x1 | y1 | x2 | y2 | Preset | x1 | y1 | x2 | y2 | Preset | x1 | y1 | x2 | y2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sine in | 0.12 | 0 | 0.39 | 0 | Sine out | 0.61 | 1 | 0.88 | 1 | Sine in-out | 0.37 | 0 | 0.63 | 1 |
| Quad in | 0.11 | 0 | 0.5 | 0 | Quad out | 0.5 | 1 | 0.89 | 1 | Quad in-out | 0.45 | 0 | 0.55 | 1 |
| Cubic in | 0.32 | 0 | 0.67 | 0 | Cubic out | 0.33 | 1 | 0.68 | 1 | Cubic in-out | 0.65 | 0 | 0.35 | 1 |
| Expo in | 0.7 | 0 | 0.84 | 0 | Expo out | 0.16 | 1 | 0.3 | 1 | Expo in-out | 0.87 | 0 | 0.13 | 1 |
| Back in | 0.36 | 0 | 0.66 | -0.56 | Back out | 0.34 | 1.56 | 0.64 | 1 | Back in-out | 0.68 | -0.6 | 0.32 | 1.6 |

- Back and anticipate: a handle placed at `y < 0` sits below the left key's value and one at `y > 1` above the right key's value (so `y1` sets the out handle, `y2` the in handle). On a rising segment, Back in (`y2 = -0.56`, the in handle's value below the left key's value) dips below the left key's value before arriving; Back out (`y1 = 1.56`, the out handle's value above the right key's value) rises past the right key and settles back; Back in-out does both (`y1 = -0.6`, `y2 = 1.6`). Stored on a rising `0` to `1` segment (`D = 1`): Back in is `out = [0.36, 0]`, `in = [0.66, -1.56]`; Back out is `out = [0.34, 1.56]`, `in = [0.64, 0]`; Back in-out is `out = [0.68, -0.6]`, `in = [0.32, 0.6]`. Anticipate is the same idea by hand: pull the out handle's value back against the move, e.g. `out = [0.3, -0.15]`, `in = [0.7, 0]` on a rising `0` to `1` segment dips slightly below `0` first. On a falling segment the stored offsets flip sign by themselves, because they multiply `D < 0`: Back out's `out = [0.34, -1.56]` overshoots below the lower right key.
- Overshoot and clamping: overshoot is allowed and stored as written; keys and handles are never refused or changed for it, and any finite `y1`, `y2` is admitted (only the `x1`, `x2` time test can refuse `value_out_of_domain`). With the parameter's `clamp` off, playback plays the curve as drawn. With `clamp` on (the default) playback flattens at the declared `min` and `max`: the value holds at the limit while the curve is beyond it. Stored keys and handles never change with clamping. A formula's `{ "curve": address }` reads the raw curve before the clamp. A parameter with neither `min` nor `max` has nothing to clamp to. Example: gain `0`..`1` with keys `0` and `1` and Back out plays past `1` and holds at `1` while `clamp` is on; with `clamp` off it shows the overshoot.

- Handle types: `key_handles` sets a float or angle key's handles to `auto`, `aligned`, `free` or `flat`; `row_handles` does the same for every member key at a row and time (`{"row":"param/tint","time":"1","handles":"aligned"}`). Copyable: `shader_edit {"schema":2,"shader_id":"<shader id>","request_id":"<unique>","edits":[{"op":"key_handles","address":["timelines/<id>.json"],"value":{"channel":"param/zoom","key_id":"<key id>","handles":"aligned"}}]}`. Pick by goal: `auto` for motion smooth through the key (slope worked out from neighbours, no overshoot; AE Auto Bezier, Blender Auto Clamped, Unreal Auto); `aligned` for hand-shaped handles with no kink (both sides exact Béziers, the arriving handle takes the leaving handle's slope; AE Continuous Bezier, Blender Aligned, Unreal User, Maya Unified); `free` for a sharp corner (both sides exact Béziers, motion unchanged, handles independent; AE Bezier, Blender Free, Unreal/Maya Break); `flat` to settle into and out of a key (aligned with slope 0 at the key; AE Easy Ease, Maya/Unreal Flat). The first key, the last key and a key with a Stop take only `auto` and `free`; `aligned` and `flat` refuse `invalid_request` (also on a Hold side). Int, bool and enum keys refuse `value_out_of_domain`; Standard gets 402 `feature_not_licensed`. Timeline reads report each float key's derived `handles` (`"auto"`, `"aligned"`, `"free"` or `null`). `key_move` and a `key_stop` change keep the slopes of the Bézier handles touching the key.

### Saved curves and Apply curve

A saved Curve is `{kind:"360hextile.curve", schema:1, id, name, keys:[{time, value, ease, stop?}]}` on a unit span: 2 to 256 keys with `time` exact and strictly increasing from `"0"` to `"1"`, `value` in `[-1, 2]` (0 is From, 1 is To, outside is overshoot), the last key `linear` with no `stop`. `id` is `[A-Za-z0-9_-]{1,64}` (built-ins start with `builtin:`); `name` is 1 to 128 UTF-8 bytes. A curve is **closed** when its first and last values are equal.

- Library (built-ins are read-only; My Library upserts by id, last write wins). `list_keyframe_curves {}` returns `{curves:[{id, name, scope, key_count, closed}], recovered, blocked}`: `recovered` names the kept file after a broken `curves.json` was set aside this session, and `blocked` is true when My Library cannot be read (built-ins still work; writes refuse 409 `curves_blocked`). `get_keyframe_curve {"curve_id":"builtin:elastic"}` returns the bare Curve or 404 `curve_not_found`. `save_keyframe_curve` takes one argument object:

  ```json
  {"curve": {"kind": "360hextile.curve", "schema": 1, "id": "pump", "name": "Pump",
    "keys": [{"time": "0", "value": 0, "ease": "ease-out"},
             {"time": "1/4", "value": 1, "ease": "ease-in-out"},
             {"time": "1", "value": 0, "ease": "linear"}]}}
  ```

  It answers `{"status":"ok"}` (400 `invalid_curve`, 409 `builtin_read_only`, `curves_cap` or `curves_blocked`). `delete_keyframe_curve {"curve_id":"pump"}` answers `{"status":"ok"}` whether or not it existed. Save and delete answer HTTP 402 `feature_not_licensed` on Standard. After a lost save reply, read the curve with `get_keyframe_curve` before resending: a blind resend can undo a later change.
- Apply a curve (Pro): `curve_apply` copies the curve into ordinary keys and never links the Shader back to the library, so change the tempo or length and apply again. One `curve_apply` gesture per lane (one per row member in one batch for a row):

  ```json
  {"schema": 2, "shader_id": "aurora", "request_id": "req-curve-apply",
   "edits": [{"op": "curve_apply", "address": ["timelines/tl_pulse.json"],
     "value": {"channel": "param/zoom",
       "curve": {"kind": "360hextile.curve", "schema": 1, "id": "pulse", "name": "Pulse",
         "keys": [{"time": "0", "value": 0, "ease": "ease-out"},
                  {"time": "1/2", "value": 1, "ease": "ease-in"},
                  {"time": "1", "value": 0, "ease": "linear"}]},
       "at": "0", "length": "1/2", "repeats": 4, "mirror": "none",
       "from": 0.2, "to": 0.8, "policy": "replace_span"}}]}
  ```

  `curve_apply` takes exactly `channel` (one keyable float address), `curve` (inline Curve), `at` (exact seconds where the run starts), `length` (exact seconds per repeat, above 0), `repeats` (1 or more), `mirror` (`none`, `time`, `value` or `pingpong`), `from` and `to` (the real values at curve value 0 and 1), and `policy` (`replace_span`, `merge`, or `null` only on a lane with no keys; otherwise `policy_required`). It writes keys only: the lane's value, driver and mute state stay as they were. `replace_span` removes existing keys in the closed span `[at, at + repeats×length]`; `merge` replaces only keys at a generated time. The reply's `report` row carries `timeline`, `channel`, `policy`, `count`, `key_ids`, `removed` and `changed`; a replay with the same `request_id` returns the recorded result. Refusals: `invalid_request` (malformed curve; an open curve repeated above once without `pingpong`; `time` or `pingpong` on a Hold or Stop; a time the exact form cannot hold), `unknown_address`, `not_keyable` (non-float or non-keyable lane), `value_out_of_domain`, `policy_required`, `key_collision` (a kept Stop reaching into the run or a new Stop reaching a kept key) and `budget_exceeded` (over 2,048 keys in one lane, counted before expanding). The report names the curve; read the keys with `shader_get_asset_state {"shader":{"origin":"user","shaderId":"aurora"},"include":["timelines"]}`.
- Beats to seconds: beats never reach the door; convert first to one exact fraction, `length = beats×60/BPM`. At 120 BPM one beat is `"1/2"` (in the example above `length:"1/2"` with `repeats:4` spans 2 s): an eighth note is `"1/4"`, two beats `"1"`, a 4-beat bar `"2"`. At 128 BPM one beat is `"15/32"`; at 90 BPM one beat is `"2/3"`.
- Pumping loop: the closed `pump` curve saved above (0 at both ends, attack in the first quarter, slower decay) applied at 120 BPM with one beat per repeat and eight repeats gives 17 keys from 0 to 4 s:

  ```json
  {"schema": 2, "shader_id": "aurora", "request_id": "req-curve-pump",
   "edits": [{"op": "curve_apply", "address": ["timelines/tl_pulse.json"],
     "value": {"channel": "param/glow",
       "curve": {"kind": "360hextile.curve", "schema": 1, "id": "pump", "name": "Pump",
         "keys": [{"time": "0", "value": 0, "ease": "ease-out"},
                  {"time": "1/4", "value": 1, "ease": "ease-in-out"},
                  {"time": "1", "value": 0, "ease": "linear"}]},
       "at": "0", "length": "1/2", "repeats": 8, "mirror": "none",
       "from": 0, "to": 1, "policy": "replace_span"}}]}
  ```

  Use `policy:"merge"` to keep the lane's keys at other times; `replace_span` clears the span it covers.
- Mirrored rise and fall: an open curve repeats only with `mirror:"pingpong"`, which runs each odd repeat reversed, with `ease-in` and `ease-out` swapped and Bézier handles mirrored in time. This rise applied with `length:"1"`, `repeats:2`, `from:0`, `to:1` gives three keys: 0→0, 1→1, 2→0. `mirror:"value"` keeps the timing and flips values upside down (`1 − y`, Bézier value offsets negated); `mirror:"time"` reverses every repeat:

  ```json
  {"schema": 2, "shader_id": "aurora", "request_id": "req-curve-mirror",
   "edits": [{"op": "curve_apply", "address": ["timelines/tl_pulse.json"],
     "value": {"channel": "param/zoom",
       "curve": {"kind": "360hextile.curve", "schema": 1, "id": "rise", "name": "Rise",
         "keys": [{"time": "0", "value": 0, "ease": "ease-in-out"},
                  {"time": "1", "value": 1, "ease": "linear"}]},
       "at": "0", "length": "1", "repeats": 2, "mirror": "pingpong",
       "from": 0, "to": 1, "policy": "replace_span"}}]}
  ```

- Save and reuse: read a built-in with `get_keyframe_curve {"curve_id":"builtin:elastic"}`, or save your own with `save_keyframe_curve` (upsert by id: change keys and save again to update the same curve). Apply either by pasting the Curve object returned by `get_keyframe_curve` into `curve_apply`'s `curve` field — `curve_apply` never takes a curve id. `delete_keyframe_curve` changes no Shader.

## Shader scalar expression and timeline

Format-2 edits use `shader_edit {"schema":2,...}` with canonical member paths and exact fraction times: scene values at `["scene.json","channels","param/<id>","value"]`, driver blocks at `["scene.json","channels","param/<id>","driver"]` (`source`, `mappings` `{id,modulator|control,range|add}`, `expression` `{formula, refs:{token:{modulator|control|value|curve|broken}}}`, refs keys exactly matching formula tokens), range/selection at `["scene.json","range"]` / `["scene.json","selected_range"]` (`{start,end}` fraction strings), clock at `["clock","bpm"|"speed"]` and `["clock","anchor","time"]`, playback at `["playback","fps"]` `[n,d]` and `["playback","loop"]`. Each accepted batch autosaves; read each outcome before rendering. Playback (`shader_control_clock`, `shader_step_frame`) does not save; changing clock, playback or range is a saved edit. Timeline and key edits use the gesture ops in Timelines and keys above; old-format and retired addresses refuse `unsupported_version`.

## Shader images

Three tools: `find_shader_media` (read-only search), `register_sequence_folder` (a folder of finished pictures becomes a sequence; it writes one small file in that folder) and `shader_edit_input` (saves itself). Card: `get_guide(name="shader-media")`. Paths are as the app sees them (`E:\Clips\x.png`, never `/mnt/e/...`); times are seconds, never 0 to 1. How a picture is used (where it sits, how strong, blended or not) is the person's choice: ask before choosing it. After the edit look (`shader_request_preview`) before saying it is done; for a clip look at two different times.

- Orient → `get_live_context {"view":"shader"}` for the Shader on screen, or `shader_get_asset_state {"shader":S}` for any Shader: its `inputs` rows carry `input`, `kind`, `name`, `mode`, `automatic`, `source`, `taken`, `size`, `settings` (projection, filter, edges, resolution, proxy), `state` (`current`, `behind`, `offline`, `missing`), `reads` (`yes`, `no`, `unknown`), `actions` and `reason`; a video or sequence row also carries `clip`, `range` and `time` in frames and seconds (null when the clip is away), with `time.controlled_by` (`play`, `hold`, `slider`, `keys`, `driver`), `time.param` and `time.value {min, max}`; with `state` it adds `proxy {choice, state, progress, width, height, bytes}`. No open workspace is needed.
- Find → `find_shader_media {"words":"Milky Way","kind":"image","where":"here"}`. `kind` is `image`, `sequence`, `video` or `all`; `where` is `here` (this Project, then the recent ones when no name matches), `recent` (recent Projects), or an absolute folder or file path as the app sees it; `words` may be empty. Follow `next_cursor` until null. Each hit carries `source`, `name`, `project`, `kind`, `versions`, `frames`, `fps`, `width`, `height`, `shape`, `created_at`, `usable` and `why_not`; a video file also has `bytes` and `copy_bytes` (tell the person the size before copying a big one, or use mode `direct`, which copies nothing). Send a hit's `source` unchanged.
- Attach or replace → `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"use","input":"new:milkyway","source":<hit source>,"mode":"linked"}]}` (`"input":"input1"` for an existing input). `mode` is `copy`, `linked` or `direct`; a new image or video with no mode is linked with automatic on. A sequence is always linked: no `mode`, no `automatic` (`no_modes`). The reply returns saved `{changed, revision, commit, digest}`, the next `base` (null when something else was saved meanwhile: read the Shader before another edit; read it too before you edit Reframe cameras), `inputs` rows, reply lines, `visible`, `how_to_show` and `jobs`. Replacing the picture of an input the code already reads needs no code edit. A video in `copy` or `linked` is copied first: the first reply has `jobs`; ask `shader_edit_input {"request_id":U,"shader":S,"copy":"status"}` with the same `request_id` until `copy.state` is `"saved"`; `copy: "cancel"` stops it.
- Show → a new input shows nothing until the GLSL reads it. `how_to_show` carries the line ready to paste: `vec4 color = hxSampleInputN(hx.uv);` for a 360 image, a flat image, a video or a sequence (N is the input's number). `hx.uv` has v=0 at the south; the helper flips Y itself, so `hx.mapUv` shows it upside down. To look through a bent or turned direction: `hxSampleInputN(hxDirToUv(direction))` (the app's built-in Warp Source does this). Two clips mixed: `mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), amount)`; how they are mixed is the person's choice: ask. Edit the code with `shader_edit` as usual: read `shader_get_asset_state {"shader":S,"include":["source"]}`, then send the whole `["code"]` map with top-level `lease`:
  `shader_edit {"schema":2,"shader_id":"<id>","request_id":"<unique>","lease":L,"edits":[{"op":"set","address":["code"],"value":{"source.glsl":"<full file reading hxSampleInput1(hx.uv)>"}}]}`.
- Look → `shader_request_preview {"shader":S,"project_context_witness":W,"request_id":U,"base":B,"mode":"still","width":512,"height":256,"output":{"projection":"equirectangular","pan":0,"tilt":0,"roll":0}}` (no open Workshop needed), then `shader_get_preview` with the same `request_id` until `state` is `"ready"` (a few seconds), once more with `"image":true` to see it, then `shader_release_preview`. For a clip look at two different times: `mode:"sequence"` with `sequence_sample` `{start_time, end_time, frame_rate, frame_count, index}` draws the sample at that `index` with each clip on its exact picture; call it twice with two different `index` values.
- Range and time → `{"op":"range","input":"input1","in":{"frame":100},"out":{"frame":400}}`; each end is `{"seconds": number}` or `{"frame": whole number}`, or null for the clip's own end; send `in`, `out` or both. A frame is the picture's position in the clip: first is 0 and both ends are included; the reply gives both frames and seconds. A new clip keeps the old range when it fits; when it ends before the old range starts, all of it plays. For "all of it" send `range` `in` null and `out` null. "Start it at 10 seconds" is `{"op":"range","input":"input1","in":{"seconds":10}}`: the first picture shown is the one 10 s into the clip, and a loop returns there; to begin later in the Shader's time, set the time with keys; if it is unclear which the person means, ask. Time: `{"op":"time","input":"input1","mode":"play","speed":0.5,"end":"loop"}` (`speed` below 0 plays backwards, 0 is refused; `end` is `hold` to keep the last picture) or `{"op":"time","input":"input1","mode":"hold","at":{"seconds":2}}`. Time from a parameter: `{"op":"time","input":"input1","mode":"param","param":"new:clip time"}` (an existing float parameter id, or `new:<name>`; its value is time in seconds from `in`, not 0 to 1; `end` loop or hold; `driver: true` makes a new parameter for a driver with no keys; `keys: "keep"` links a keyed parameter for a driver and keeps its keys; `now` is the Shader time in seconds a new parameter starts at). A new parameter gets a slider that spans the clip, and with a playing timeline two linear keys that repeat what played; a new parameter needs control of the code. Keys win over a driver. An existing parameter is only linked: its value, keys, drivers and range stay untouched. Linking with a new parameter is one undo; deleting the parameter returns the input to Play.
- Proxies → a lighter file for playing and scrubbing, made by itself while the Shader is open from a long sequence of pictures or a very large video; the clip works meanwhile. It is at full resolution unless the artist picks half or a size: `{"op":"settings","input":"input1","proxy":"half"}` or `"proxy":1080` (longer side in pixels, 2 or more). `shader_get_asset_state` reports `proxy {choice, state, progress, width, height, bytes}`. Final renders use the original when it is there.
- Folders of pictures → `register_sequence_folder {"folder_path":"E:\\Shots\\walk","name":"Walk","frame_rate":{"num":24,"den":1}}`; ask the person for the frame rate when they did not give it. It makes the folder a sequence of the open Project with no model and no processing, writes one small file in that folder (tell the person), and returns a ready `source` to use unchanged in a `use` edit.
- Modes and switches → `copy`: saved in the Shader, never changes. `linked`: saved in the Shader and updated from its source; `automatic` true keeps it up to date by itself. `direct`: read from its source, nothing copied; if the source goes, the Shader cannot show it. Stop it updating: `{"op":"automatic","input":"input1","on":false}`. Turn off the link: `{"op":"unlink","input":"input1"}` (it becomes a copy). Update it now: `{"op":"update","input":"input1"}`. Back to a link or another mode: `{"op":"mode","input":"input1","mode":"linked","automatic":true}`.
- States → `current`; `behind` (a newer version is ready); `offline` (the original is not found; the picture, clip or proxy kept in the Shader plays); `missing` (the original is not found and nothing is kept, nothing to show). In a Shader from someone else, an input whose original this computer never knew is `current` and plays what came along.
- Seen and lost replies → a change is refused when that input changed since you last read it (`input_changed`) or you never read it (`seen_needed`): `now` shows it as it is. Read it, decide again, send it again with a new `request_id`. A lost reply: send the same `request_id` again.
- Refusals → `code`, `message`, `next_step` and `now`; one line each in the card `shader-media`: `input_changed`, `seen_needed`, `slot_missing`, `invalid_edit`, `invalid_source`, `not_linked`, `shape_differs`, `lease_required`, `read_only`, `clip_unreadable`, `parameter_missing`, `parameter_unfit`, `keys_hide_driver`, `code_control_needed`, `copied_frames`, `not_a_clip`, `outside_clip`, `outside_range`, `range_order`, `no_modes`, `no_space`, `copy_unknown`, `request_conflict`, `already_done`, `project_question`, `project_needs_opening`, `another_project`, `file_differs`, `source_needed`, `use_windows_path`, `texture_size`, `memory`. Sharing: `export_blocked`, `proxy_failed`, `source_changed`, `interrupted`, `destination_exists`, `destination_busy`, `invalid_output_path`, `project_target_unavailable`, `missing_destination_project`, `output_saved_base_changed`, `bundle_unavailable`, `invalid_bundle_path`, `unsupported_version`, `operation_unknown`.

Copyable calls (a fresh UUIDv4 each time; `S` is `{"origin":"user","shaderId":"<id>"}`):

```json
{"request_id":"7e720fa5-192b-47da-a705-ab3b5ddc979e","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"use","input":"new:milkyway","source":{"kind":"render","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Milky Way","render_id":"r_milky","step":"head"},"mode":"linked"}]}
{"request_id":"1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"use","input":"input1","source":{"kind":"render","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Milky Way","render_id":"r_milky","step":"node-1234abcd"}}]}
{"request_id":"2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"use","input":"input1","source":{"kind":"render","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Copper Dunes","render_id":"r_dunes","step":"head"}}]}
{"request_id":"0b5e4f0a-8f6b-4c7a-9a51-3a4d5c6e7f80","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"automatic","input":"input1","on":false}]}
{"request_id":"3c4d5e6f-7a8b-4c9d-8e0f-2a3b4c5d6e7f","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"unlink","input":"input1"}]}
{"request_id":"4d5e6f7a-8b9c-4d0e-9f1a-3b4c5d6e7f80","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"update","input":"input1"}]}
{"request_id":"5e6f7a8b-9c0d-4e1f-8a2b-4c5d6e7f8091","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"mode","input":"input1","mode":"linked","automatic":true}]}
{"request_id":"6f1d2c3b-4a59-4e6f-8b7a-9c0d1e2f3a4b","shader":{"origin":"user","shaderId":"aurora"},"locate":{"input":"input1","path":"D:\\media\\sky.png"}}
{"request_id":"7a8b9c0d-1e2f-4a3b-8c4d-5e6f7a8b9c0d","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"use","input":"new:flow","source":{"kind":"file","home":"file","name":"ink-flow.mp4","file":{"path":"E:\\Clips\\ink-flow.mp4"}},"mode":"direct"}]}
{"request_id":"8b9c0d1e-2f3a-4b4c-9d5e-6f7a8b9c0d1e","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"use","input":"new:ink","source":{"kind":"sequence","home":{"project":"11111111-1111-4111-8111-111111111111"},"name":"Ink Flow","sequence_id":"dunes"}},{"op":"range","input":"new:ink","in":{"frame":100},"out":{"frame":400}},{"op":"time","input":"new:ink","mode":"play","end":"loop"}]}
{"request_id":"9c0d1e2f-3a4b-4c5d-8e6f-7a8b9c0d1e2f","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"range","input":"input1","in":{"seconds":10}},{"op":"time","input":"input1","mode":"play","speed":0.5,"end":"hold"}]}
{"request_id":"1e2f3a4b-5c6d-4e7f-8a9b-0c1d2e3f4a5b","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"time","input":"input1","mode":"play","speed":-0.5,"end":"loop"}]}
{"request_id":"2f3a4b5c-6d7e-4f8a-9b0c-1d2e3f4a5b6c","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"time","input":"input1","mode":"param","param":"new:clip time","driver":true}]}
{"request_id":"3a4b5c6d-7e8f-4a9b-8c1d-2e3f4a5b6c7d","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"time","input":"input1","mode":"param","param":"clip_time","end":"hold"}]}
{"request_id":"4b5c6d7e-8f9a-4b0c-9d2e-3f4a5b6c7d8e","shader":{"origin":"user","shaderId":"aurora"},"edits":[{"op":"settings","input":"input1","proxy":"half"}]}
{"request_id":"0d1e2f3a-4b5c-4d6e-9f7a-8b9c0d1e2f3a","shader":{"origin":"user","shaderId":"aurora"},"copy":"status"}
```

### 1. Use my Milky Way render in this Shader

1. Find: `find_shader_media {"words":"Milky Way","kind":"image","where":"here"}` (`where` `"recent"` or an absolute folder as the app sees it when the render is elsewhere). Take the hit's `source` unchanged.
2. Attach: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"use","input":"new:milkyway","source":<hit source>,"mode":"linked"}]}`. A new input with no mode is linked with automatic on. The reply's `inputs` lists every input in slot order; the new one is the row with `new` true (`input` is its id, such as `input1`). `how_to_show` is not null when the code does not read it yet.
3. Show and look (only when `how_to_show` is not null): paste `how_to_show.example` (`vec4 color = hxSampleInput1(hx.uv);`) into the GLSL with `shader_edit` as above, then `shader_request_preview` → `shader_get_preview` (same `request_id`) → `shader_release_preview`.

### 2. Use the Source version instead of HEAD

1. Find: `find_shader_media {"words":"Milky Way","kind":"image","where":"here"}`. A Render hit's `source` has `"step":"head"`, which follows the newest version; its `versions` lists the versions (the newest is `{"step":"head"}` and each pinned version has its own id).
2. Pin it: copy the hit's `source` and set `step` to the version's id, then `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"use","input":"input1","source":{<hit source with "step":"<version id>">}}]}`.
3. No code edit when the code already reads `input1`; look with `shader_request_preview`.

### 3. Swap it for Copper Dunes from my Dome Show Project

1. Find in that Project: `find_shader_media {"words":"Copper Dunes","kind":"image","where":"recent"}` and take the hit whose `project` is that Project. Not there: ask the person for the Project's folder and pass it as `where`. Take the hit's `source` unchanged.
2. Replace: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"use","input":"input1","source":<hit source>}]}`. Replacing the picture of an input the code already reads needs no code edit.
3. Look: `shader_request_preview`.

### 4. Stop it updating, or turn off the link

Send one `shader_edit_input {"request_id":U,"shader":S,"edits":[...]}`:

- Stop it updating → `{"op":"automatic","input":"input1","on":false}`.
- Turn off the link → `{"op":"unlink","input":"input1"}` (it becomes a copy, saved in the Shader).
- Update it now → `{"op":"update","input":"input1"}`.
- Back to a link or another mode → `{"op":"mode","input":"input1","mode":"linked","automatic":true}`.

### 5. Put this video in the Shader

1. Find: `find_shader_media {"words":"ink-flow.mp4","kind":"video","where":"E:\\Clips\\ink-flow.mp4"}` (an absolute file or folder path as the app sees it; `"recent"` or `"here"` also work). The video hit has `copy_bytes`. Tell the person the size before copying a big one, or use `"mode":"direct"`, which copies nothing. Take the hit's `source` unchanged.
2. Attach: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"use","input":"new:flow","source":<hit source>}]}`. No `mode` is the app's default: a linked copy with automatic on. Send `"mode":"direct"` (used at once, copies nothing) only when the person wants no copy. In `copy` or `linked` the file is copied first: the first reply is not saved yet and has `jobs`; ask `shader_edit_input {"request_id":U,"shader":S,"copy":"status"}` with the same `request_id` until `copy.state` is `"saved"` (`"copy":"cancel"` stops it). A refusal `no_space` suggests mode `direct`.
3. Show: when the reply's `how_to_show` is not null (the code does not read the clip yet), paste `how_to_show.example` (`vec4 color = hxSampleInput1(hx.uv);`) into the GLSL with `shader_edit` as above.
4. Look at two times: `shader_request_preview` with `mode:"sequence"` and `sequence_sample` `{"start_time":{"num":"0","den":"1"},"end_time":{"num":"1","den":"1"},"frame_rate":{"num":30,"den":1},"frame_count":30,"index":0}`, then again with `index:29`. Each sample draws the clip on its exact picture; read each with `shader_get_preview`, then `shader_release_preview`.

### 6. Use frames 100 to 400 of my Ink Flow sequence and loop it

1. Find: `find_shader_media {"words":"Ink Flow","kind":"sequence","where":"here"}`. Take the hit's `source` unchanged.
2. Attach and set range and time in one call: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"use","input":"new:ink","source":<hit source>},{"op":"range","input":"new:ink","in":{"frame":100},"out":{"frame":400}},{"op":"time","input":"new:ink","mode":"play","end":"loop"}]}`. A sequence is always linked: no `mode` or `automatic` (they answer `no_modes`). A frame is the picture's position in the clip: first is 0 and both ends are included. The reply's `range` and `clip` give frames and seconds; `time` gives the settings.
3. Show and look: as in recipe 5; look at two different times.
4. Use this folder of JPGs instead: ask the person for the frame rate when they did not give it, then `register_sequence_folder {"folder_path":"E:\\Shots\\walk","name":"Walk","frame_rate":{"num":24,"den":1}}`. It makes the folder a sequence of the open Project with no model and no processing, writes one small file in that folder (tell the person), and returns a ready `source`. Use that `source` in the `use` edit, then the same `range` and `time`.

### 7. Start it at 10 seconds

1. Read the input (`shader_get_asset_state {"shader":S}`). Its row carries `clip`, `range` and `time` in frames and seconds.
2. Start at 10 seconds: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"range","input":"input1","in":{"seconds":10}}]}`. Seconds are seconds, never 0 to 1; each end is `{"seconds": number}` or `{"frame": whole number}`, and null goes back to the clip's own end. `out` left out uses the clip's end. The first picture shown is the one 10 seconds into the clip, and a loop returns there. To begin later in the Shader's time, set the time with keys (recipe 9). If it is unclear which one the person means, ask.
3. Play forward slower or faster or backwards: `{"op":"time","input":"input1","mode":"play","speed":0.5,"end":"loop"}` or `{"op":"time","input":"input1","mode":"play","speed":-0.5,"end":"loop"}` (speed below 0 plays backwards; 0 is refused; `end` `hold` keeps the last picture, or the first when speed is negative).

### 8. Play it backwards at half speed

1. `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"time","input":"input1","mode":"play","speed":-0.5,"end":"loop"}]}`. Speed below 0 plays backwards; 0 is refused; `end` `hold` stops on the first picture.
2. Look at two different times (recipe 5, step 4) before saying it is done.

### 9. Scrub the video with the bass

1. Link a new parameter for a driver: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"time","input":"input1","mode":"param","param":"new:clip time","driver":true,"end":"hold"}]}`. `hold` keeps the last picture on a value at or past the clip's end; `loop` would start over. The reply names the parameter (`clip_time`); its value is time in seconds from `in`, and it has no keys (keys win over a driver). A new parameter needs control of the code. How hard the bass moves the clip is the person's choice: ask.
2. If the Shader has no bass signal yet, follow "Shader Audio" steps 2 to 5 above for a low band `{"kind":"band","profile_id":"hann2048-hop512/1","low_hz":20,"high_hz":250}` with `output_min` 0 and `output_max` 1; the reply `receipt.modulator_ids` lists the modulator id.
3. Drive the parameter with the "Drive a parameter" driver block in recipes, here `shader_edit {"schema":2,"shader_id":"<id>","request_id":"<unique>","edits":[{"op":"set","address":["scene.json","channels","param/clip_time","driver"],"value":{"source":{"mapping":"m_clip_time"},"mappings":[{"id":"m_clip_time","modulator":"<modulator_id>","range":[0,<seconds of the clip>]}]}}]}`. The mapping's range in seconds turns the 0..1 bass level into time. A hit is often shorter than one frame, so a render can miss its top. When the hardest hit must show the end of the clip, look at the frames right after a hit; if they stop short, let the range go up to a fifth past the clip's seconds (`end` `hold` keeps the last picture). Read `time.controlled_by` (`driver`) in `shader_get_asset_state`.
4. Look at two different times before saying it is done.

### 10. Key the video time so it slows to a stop at 10 seconds

1. Link a new parameter: `shader_edit_input {"request_id":U,"shader":S,"edits":[{"op":"time","input":"input1","mode":"param","param":"new:clip time"}]}`. The reply names it (`clip_time`) and its two keys when a timeline plays; its value is seconds from `in`.
2. Key it: `shader_edit {"schema":2,"shader_id":"<id>","request_id":"<unique>","edits":[{"op":"key_first","address":["timelines"],"value":{"channel":"param/clip_time","time":"0","value":0,"ease":"linear"}}]}`, then a second `shader_edit` with a new request_id and `"edits":[{"op":"key_add","address":["timelines/<id>.json"],"value":{"channel":"param/clip_time","time":"6","value":6,"ease":"ease-out"}},{"op":"key_add","address":["timelines/<id>.json"],"value":{"channel":"param/clip_time","time":"10","value":8,"ease":"linear"}}]}`. Take the timeline id from the first call's `report`; with a timeline already there, use its id instead of `key_first`. A key's `time` is the Shader's clock and its `value` is the second of the clip on screen. "Stops at 10 seconds" is the Shader's clock: the last key's `time` is `10`, and it holds after that. Without a jump in speed, a clip slowing down over D seconds with `ease-out` covers D/2 seconds of itself: normal until 6, stopped at 10, is keys 0→0, 6→6 and 10→8. How long it slows down is the person's choice: ask unless they said it. When step 1's reply says the parameter has two keyframes, one is at the end of the timeline's range: if that is after 10 s, set it to the stop value too, or the clip moves again. `key_add` at the range end time (`shader_get_asset_state` with `include:["timelines"]`) with value 8 replaces that key. Look at a moment after 10 s.
3. Read `time.controlled_by` (`keys`): keys win over a driver. Look at two different times.

### 11. Blend my two clips with a slider

1. Attach both clips with `find_shader_media` and `shader_edit_input` (`{"op":"use","input":"input1",...}` and `input2`), and show them in GLSL with `hxSampleInput1(hx.uv)` and `hxSampleInput2(hx.uv)`.
2. Add a float slider and the mix in one `shader_edit`: read the code with `shader_get_asset_state {"shader":S,"include":["source"]}`, then `shader_edit {"schema":2,"shader_id":"<id>","request_id":"<unique>","lease":L,"edits":[{"op":"create","address":["parameters","blend"],"value":{"id":"blend","type":"float","default":0.5,"min":0,"max":1,"step":0.01,"name":"Blend","widget":"slider"}},{"op":"set","address":["code"],"value":{"source.glsl":"<full file with mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), hxParam_blend)>"}}]}`.
3. HOW they are blended (order, strength, blend, position) is the person's choice: ask unless they said it. Look before saying it is done.

### 12. Render it to a finished sequence

1. Preflight: `preflight_shader_sequence {"shader":{"origin":"user","shaderId":"aurora"},"name":"walk","width":1024,"height":512,"seed":0,"frame_rate":{"num":24,"den":1},"frame_count":48,"start_time":{"num":"0","den":"1"},"end_time":{"num":"2","den":"1"},"output":{"projection":"equirectangular","pan":0,"tilt":0,"roll":0},"folder_export":{"destination_folder":"E:\\Out\\walk","format":"PNG","quality_if_jpg":null}}` — shape, `folder_export` and timing or `scope` (the four saved hashes, the witness and the idempotency key may be left out; preflight fills them from the saved Shader). It may first save automatic input updates: pass `inputs_updated` and `inputs_failed` to the person.
2. Render: send the answer's `request` unchanged to `render_shader_sequence`. Do not rebuild it or send a new key.
3. Follow: `get_shader_sequence {"sequence_id":<the preflight sequence_id>,"wait_s":25}` until `status` is `completed` (or `failed`, `cancelled`, `stopped`). Use the same `sequence_id` and `request_hash` to recover a lost reply.

### 13. Why does it say offline?

1. Read: `shader_get_asset_state {"shader":S}`. Each input row carries `state`, `reason` and `actions`. `offline`: the original is not found, and the picture, clip or proxy kept in the Shader plays. `missing`: the original is not found and nothing is kept, so there is nothing to show. Other states: `current`, `behind` (a newer version is ready). A clip that is away has `clip: null` and `seconds: null`; a clip that cannot be read answers `clip_unreadable`.
2. The folder or file moved: ask the person where it is, then send `shader_edit_input {"request_id":U,"shader":S,"locate":{"input":"input1","path":"E:\\<path the person gave>"}}` on its own. It repairs the place for every Shader. Never guess a folder.
3. If the source is gone for good: keep the saved picture as a copy with `{"op":"unlink","input":"input1"}` (linked inputs), or `use` another hit.

### 14. Export this Shader with its clips, small

1. Find it: `shader_list_assets {"search":"<name>"}` gives `S`, `W` and the row's `base` (`B`). The Shader need not be on screen.
2. Choose what goes along. Images and copied videos always do. `clips` is for videos and sequences that are only linked: `originals` (exact, can be large), `proxy` (one small video per clip; plays at once, renders softer) or `link` (Link only: nothing goes along; the other person must have the clip and locate it). "Small" or "with the proxy" is `proxy`. The person did not say: first `shader_export_bundle {"shader":S,"project_context_witness":W,"base":B,"request_id":U,"sizes_only":true}`. It writes nothing and answers `choices`, a row `{id, can, bytes, problems}` for each (`bytes` null: the proxy must be made first, so its size is not known yet, or that choice cannot be made: `can` false). Tell the person the sizes and ask. `choices` empty: no clip is only linked, so export without `clips`.
3. Export: `shader_export_bundle {"shader":S,"project_context_witness":W,"base":B,"request_id":U,"clips":"proxy","output_path":"E:\\Share\\aurora.hexshader"}`. The folder must exist; without `output_path` the file goes to the app's output folder. An existing file is never replaced: `destination_exists` means choose another name.
4. `state` `running`: send the reply's `next_step` (`shader_get_operation {"request_id":U,"project_context_witness":W,"scope":"output","shader":S}`) every few seconds until `state` is `saved`. `progress` `{step, done, total}` counts pictures while a proxy is made (`proxy`), then bytes (`file`). To stop it, send the same call with `"cancel":true`; no half-made file stays.
5. `export_blocked` names the clip that cannot go along that way, and `choices` are the ones that can, with their `bytes`: ask the person which one, then send again with a new `request_id`. Without `choices`, locate or replace that input first (recipe 13).
6. Say where the file is (`output_path`), its size (`bytes`) and what went along (`clips`; null: no clip was only linked).

Into another Project: `shader_export_to_project {"shader":S,"project_context_witness":W,"base":B,"request_id":U,"clips":"proxy","destination_project":"E:\\Projects\\Dome Show"}` (the Project's absolute folder). The rest is the same, but an earlier copy of this Shader in that Project is replaced (`replaced` is then true): ask first.

### 15. Import this Shader and render it

1. Import: `shader_import_bundle {"request_id":U,"project_context_witness":W,"input_path":"E:\\Share\\aurora.hexshader","collision_intent":"fork"}` (`W` from `shader_list_assets {}`), with or without a Project open. `state` `running`: send the reply's `next_step` (scope `creation`, no `shader`) every few seconds until `saved`. After a lost reply send the same `request_id`; a new one makes a second copy.
2. `receipt.shader` is the new Shader in My Library: use it as `S`. Read `shader_get_asset_state {"shader":S}`. A link whose original is found here works again. Otherwise what came along plays, and `missing` means nothing came along: ask the person where the clip is and `locate` it (recipe 13).
3. Look at it with `shader_request_preview` (recipe 5, step 4), then render as in recipe 12. `inputs_from_proxy` in the check names each clip that renders from its proxy, which can be softer: tell the person before a long render.

## Shader Audio

Audio turns a sound, MIDI, CSV or label file into signals that drive a saved Shader. Use the tools only when the running APP's `get_capabilities` has `audio_signals` with `contract` `audio-signals/1` and `available:true` and the host's `tools/list` shows them; a source checkout does not activate an installed host. `audio_signals` also lists `operations.tools`, `edit_commands`, `bounds`, `read_budgets`, `resources` and `supported_track_limit`.

1. **Owner.** `shader_get_audio {"shader":S,"project_context_witness":W,"selector":"tracks"}` returns `schema:2`, `owner` (`O`), `provenance` (`saved` or `mounted`) and `base`. Pass `O` unchanged to every preparation and edit. After each edit read `shader_get_audio` again for the next `O`; `stale_owner` means it moved. Pages hold 1 to 50 rows: follow `next_cursor` until null; 409 `page_changed` or 422 `invalid_cursor` means read again without `cursor`. Track rows carry `kind` (`sound`, `midi`, `curve`, `labels`), `name`, `resource_id`, exact fraction-string `timeline_start`, and for sound only `in_sample`, `out_sample`, `monitor_gain`, `muted`; sound resources carry `name`, `channel_count`, `sample_rate`, `sample_count`; data resources carry fraction-string `duration` and their count. Rows are source-free: no paths, media, curves or leases.
2. **Import.** `audio_prepare_resource {"request_id":U,"owner":O,"source":{"kind":"local_file","path":"<abs>"}}`, or `{"kind":"retained","resource_id":"audio_<24 hex>"}` to reuse a resource the Shader already holds. Audio is `.wav`, `.flac` or `.mp3`. Data files are MIDI `.mid` (notes only), CSV time/value curves `.csv` and Audacity labels `.txt`. Data times are seconds only (MIDI tempo becomes exact seconds; the Shader BPM never applies). Exact size and duration bounds are in `audio_signals.resources`. Read the receipt with `audio_get_preparation {"receipt":"<receipt_id or original request_id>","wait_s":25}`; states are `pending`, `ready`, `error` and `cancelled`, and `pending` is never a ready zero.
3. **Attach.** `shader_edit_audio {"request_id":U,"owner":O,"command":{"command":"attach_track","receipt_id":"<ready resource receipt_id>","timeline_start":"0"}}`. An audio track may add `in_sample` and `out_sample` together; a data track takes placement only. The reply `receipt` names `track_id`. At most `supported_track_limit` (4) audio tracks: one more refuses `supported_track_limit`; data tracks are not counted. `set_track` moves a track (`timeline_start` exact fraction string; audio tracks may also send `in_sample`, `out_sample`, `monitor_gain` 0..1 and `muted` together). Monitor gain and mute change listening only, never analysis or visuals. `replace_track` swaps in a ready resource of the same kind with reviewed timing; a kind change refuses. `remove_track` needs the exact `dependent_ids` from `shader_get_audio`. Audio declarations live in `shader.json` `soundtrack` and clips in `scene.json` `audio`; `shader_edit` never edits them directly.
4. **Prepare a signal.** `audio_prepare_signal {"request_id":U,"owner":O,"demand_id":U2,"signal_spec":{..}}`. The spec is `id` (a new `signal_<24 hex>`), `track_id`, `measurement`, `gain` 0..100, `attack` and `release` 0..60 s, optional `normalization` (normally omit it: rms/band default to `track`, which maps the whole file's 5th/99th percentiles to 0..1, and every other kind to `fixed_full_scale`; `fixed_full_scale` keeps raw level; `rolling` maps over a centered `window_s` window, 0.5..30 s, default 4; track/rolling are rms/band only) and optional `offset_ms`. Measurements: audio `{"kind":"rms","profile_id":"hann2048-hop512/1"}` or `{"kind":"band","profile_id":"hann2048-hop512/1","low_hz":40,"high_hz":120}`; MIDI `{"kind":"midi_notes","filter":"all"|"note"|"range",..,"value":"trigger"|"gate"|"velocity"}` (`pitch`, or `pitch_low`/`pitch_high`); CSV `{"kind":"curve","column":1,"interpolation":"linear"|"step","input_min":0,"input_max":1}`; labels `{"kind":"labels","mode":"trigger"|"hold","text":null}`. Preparation starts the file analysis itself: wait on `audio_get_preparation` with `wait_s:25` and read `progress`; there is no separate analyze step. A MIDI trigger fires on note events; it is not beat detection. The ready receipt's `result.curve_handle` reads values: `audio_read_signal {"owner":O,"curve_handle":"..","selector":{"kind":"window","start":{"num":"0","den":"1"},"end":{"num":"4","den":"1"},"max_samples":128}}` (or `{"kind":"time","time":..}`). Read the values before the next edit: a `curve_handle` belongs to the revision it was prepared at, and after an edit it answers `stale_owner` until the signal is prepared again.
5. **Create.** `create_signal` `{"receipt_id":"<ready signal receipt_id>","alias":"kick","name":"Kick","output_min":0,"output_max":1}` adds the signal and its sampled modulator; the reply `receipt` lists `signal_ids`, `modulator_ids` and `aliases`. For a Spectrum signal add `spectrum_history_ms` (`1000|2000|4000|8000` or null). For a set (audio tracks only; a data track takes one `create_signal`), `shader_get_audio {..,"selector":"set_suggestion","track_id":".."}` proposes four signals with aliases `<L>`, `<L>1`, `<L>2`, `<L>3` (L is the track's lane letter, A for the first) checked against every alias in the Shader. Prepare each `proposals[].signal_spec` under its own `request_id` and `demand_id`, then send one `{"command":"create_set","specs":[{"receipt_id":..,"alias":..,"name":..,"output_min":..,"output_max":..}, ×4]}` in proposal order. The set is created whole or not at all: `alias_collision` returns refreshed names in `details`; review them and send again with a new `request_id`.
6. **Map.** Use the existing Shader tools: write the complete driver block at `["scene.json","channels","param/<id>","driver"]` with `{"source":{"mapping":"m_<id>"},"mappings":[{"id":"m_<id>","modulator":"<modulator_id>","range":[..,..]}]}` (Recipe J; typed `expression.refs` for a formula), or name the alias in the GLSL as `uniform float <alias>`. Old `kind/source/signature` driver rows and `["drivers",...]` addresses are retired. An alias the code still names cannot be removed (`alias_in_code`); drop it from the code first.
7. **Adjust.** `edit_signal {"signal_id":..,"offset_ms":-40}` commits at once: −1000..1000 ms, negative makes the visual lead the sound, visual only, no re-analysis. To change the measurement, prepare the new spec and swap it with its shaping in one atomic `edit_signal` `{"signal_id":..,"receipt_id":..,"modulator_id":..,"name":..,"output_min":..,"output_max":..}` (optional `spectrum_history_ms` for Spectrum). `remove_signal` needs the exact `dependent_ids`. The preview-only delay between sound and picture is `update_app_preferences {"changes":{"audio_monitor_latency_ms":40}}` (0..500); it never changes a render.
8. **Look.** `audio_read_preview` reads a ready receipt without decoding again: `waveform` (`start_sample`, `end_sample`, `max_points` ≤128), `data` (`start`, `end`, `max_points` ≤128) or `spectrum` (`center_sample`, one 1025-bin row). Spectrum needs `audio_prepare_analysis {"request_id":U,"owner":O,"resource_id":..,"profile_id":"hann2048-hop512/1","demand_id":U2}` ready first. `audio_release_preparation {"receipt":..}` drops your demand; shared work continues for other demands.
9. **Saving.** A saved or off-screen Shader autosaves each accepted edit: `state:"saved"`, `save` and the next `base`. A mounted unsaved draft answers `state:"applied"` with no `save` or `base`; it stays unsaved. While a person works the Audio panel, the Workshop borrows the code lease and hands it back after about 8 s idle; an agent edit meanwhile refuses `stale_lease`. Follow its `next_step`: the Audio-borrow refusal says wait, then retry with the same `request_id`; other `stale_lease` refusals say read the current lease.
10. **Render.** Use the usual `preflight_shader_sequence` and `render_shader_sequence`. Preflight refuses until every enabled signal is ready (`audio_curve_not_ready`: wait on `audio_get_preparation`, then preflight again). Admission freezes the Audio, so later edits do not change that render. `get_shader_sequence {"sequence_id":..,"wait_s":25}` keeps frames and soundtrack apart: `companions` has `state` (`pending`, `partial`, `ready`, `error`), `error`, `revision`, `closure_sha256`, `destination`, `files` (`soundtrack-<track_id>.wav` and `timing.json`, with `published`, `sha256`, `size`), `attempt_id`, `frames_complete`, `retry_allowed` and `publishing`. Complete frames are not full delivery until `companions.state` is `ready`. The wait ends once companions stop publishing. With `retry_allowed:true`, `control_shader_sequence {"sequence_id":..,"action":"retry_companions","closure_sha256":..,"receipt_revision":<companions.revision>,"attempt_id":..,"destination":..}` rewrites only the soundtrack files from the frozen Audio; it never renders or rewrites frames. Read `companions` from `get_shader_sequence`, not `shader_get_output_job`. Current sequence status/cancellation/request lookup otherwise stay on the original IDs: `get_shader_sequence` for status, `control_shader_sequence` `stop` with observed `run_id`, `resume`, `continue` with inspected request + fingerprint, export attempts and MP4 `encode_id`; preflight `sequence_id` + `request_hash` on a lost reply, never a new key.

Recovery: every refusal carries `code`, `message` and `next_step`; `invalid_arguments` names the missing and unknown keys. A lost write reply is `audio_outcome_unknown`: read `audio_get_preparation` with the original `request_id`, or `shader_get_operation {"shader":S,"project_context_witness":W,"scope":"asset","request_id":U}` for an edit, or resend the identical payload with the same `request_id`. Never resend under a new id. `request_expired` means check the current state, then use a new id.

Not available: live or device capture, a mixer, beat detection, MIDI CC or pitch bend, and live capture of video. A rendered Shader sequence with Audio can be encoded to an MP4 with its soundtrack (see MP4 video with Loops); a Reframe sequence can be encoded the same way. In-app Automation has only `shader_get_audio`; `shader_edit_audio` and `shader_restore_revision` are external-host only, as is importing and preparing files. An agent's `shader_restore_revision` is refused with "Credits require human review." when the target revision's credits differ from the current ones.

## Saved Shader native sequence

### Selected-folder Shader PNG/JPG/EXR

After confirmed native Apply and Save, read the fresh source hashes/revision and
Project witness. Require `get_capabilities.native_render.contract:"native-render/1"`
and a native-replayable source. Replace every sample identity below with that
same acknowledged saved source and choose a folder on the APP machine that already exists (a missing folder is named in the refusal).
This example is24FPS over[0,2),48frames, final2048×1024, JPG90 and1.25spatial
supersampling. Use the byte-identical intent for preflight and submit.

For playable camera controls, first use `shader_capture_sequence_input` with the
discovered saved base and mounted surface. Wait for its original
`shader_get_operation(scope="asset")` ticket to apply, then include that request
ID as `input_capture_id` in both requests below. Captures expire after five
minutes before admission. The native recipe retains camera pose and persistent
toggles, neutralizes movement and preserves time animation. Unsupported event
history still refuses. Continue uses its stored snapshot without recapturing;
an uncertain submission must be recovered by its original sequence ID/key.

```json
{"shader_ref":{"origin":"project","id":"aurora"},"project_context_witness":"project-witness","working_revision":2,"document_hash":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","source_hash":"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","resource_manifest_hash":null,"selected_resource_frames":[],"idempotency_key":"aurora-direct-001","name":"Aurora direct","frame_rate":{"num":24,"den":1},"frame_count":48,"start_time":{"num":"0","den":"1"},"end_time":{"num":"2","den":"1"},"width":2048,"height":1024,"seed":7,"supersampling":1.25,"output":{"projection":"equirectangular","pan":0,"tilt":0,"roll":0},"folder_export":{"destination_folder":"D:\\Renders\\Aurora","format":"JPG","quality_if_jpg":90}}
```

Fields: `shader_ref` is `{"origin":"user","id":"<shaderId>"}` (the same `origin` and id as `S`); `working_revision`, `document_hash` and `source_hash` are the Shader's `base` fields: send them flat or as one nested `base` object (from `shader_get_asset_state` or the last write reply); `resource_manifest_hash` is null unless the Shader has image inputs. `frame_count` = fps × seconds (24 fps for 1 s = 24, with `end_time` `{"num":"1","den":"1"}`); `idempotency_key` is any new unique string. PNG frames: `"folder_export":{"destination_folder":"<existing abs folder>","format":"PNG","quality_if_jpg":null}`.

`preflight_shader_sequence` returns the known ID/request hash before admission;
`render_shader_sequence` uses that exact body/key. Poll `get_shader_sequence` for
actual owner/run/revision/checking/replay/rendering/writing and saved completion.
No intermediate PNG image sequence or automatic final copy is requested by this
direct flow. For PNG or EXR use that format and null JPG quality. Temporal/input/
resource or supersampling refusals remain native; never silently downgrade.

Still and sequence preflight report the native CPU source policy result and
the available route and codec choices for the requested output on the current
host. Driver compilation happens during rendering. A source-policy refusal
can name the logical Shader file and line. Correct the source and preflight
the new saved revision. If a route is unqualified, read the reason before
deciding whether to select another route and preflight again.

Read `shader_get_output_job` with the original still export request ID and
profile, or use `get_shader_sequence` with the preflight sequence ID and match
the request hash. Report the current state, last confirmed phase, verified
output count or its unknown state, and the next action. A managed sequence
can finish rendering while its folder export fails. A diagnostic ID points
to the local backend log. Use the original handle after a lost reply, poll
the same handle while active, and stop polling a stopped attempt.

For existing output, `inspect_shader_sequence_output({request:<same intent>})`
reports new/unfinished/completed/unavailable/conflict without checking pixels.
Only a matching unfinished result can Continue with the exact request plus its
inspection fingerprint. Keep the accepted continuation receipt after a lost
reply and reconcile that original run; previous terminal status alone cannot
prove the new Continue was rejected. Stop uses the current observed run ID.

### Reframe: camera, still, fixed-camera sequence

A Reframe output is a saved camera declaration on the Shader plus scene pose values and an output size. Use
`shader_get_asset_state {"shader":S}` and read `reframe_cameras` (ordered rows: id, name, resolved pan,
tilt, roll, fov, projection, frame) for the ids.

1. **Create a camera.** Format-2 cameras are declaration array items `["reframe","<camera id>"]` with `{id, name, projection, frame}`; pose numbers are scene entries at `["scene.json","channels","reframe/<camera id>/pan"|"tilt"|"roll"|"fov","value"]`. One `shader_edit {"schema":2,..}` request per camera action, pinned with `expected_working_digest` = `base.document_hash` from `shader_get_asset_state` or the last write reply:
   `{"schema":2,"shader_id":..,"request_id":..,"expected_working_digest":"sha256:..","edits":[{"op":"create","address":["reframe","cam1"],"value":{"id":"cam1","name":"Portrait","projection":"gnomonic","frame":{"width":1080,"height":1920}}},{"op":"set","address":["scene.json","channels","reframe/cam1/pan","value"],"value":0},{"op":"set","address":["scene.json","channels","reframe/cam1/tilt","value"],"value":0},{"op":"set","address":["scene.json","channels","reframe/cam1/roll","value"],"value":0},{"op":"set","address":["scene.json","channels","reframe/cam1/fov","value"],"value":90}]}`.
   Change a declaration field with `set ["reframe","cam1","name"|"frame"]`; change a pose number with `set ["scene.json","channels","reframe/cam1/pan"|"tilt"|"roll"|"fov","value"]`; reorder with a `move` on `["reframe","cam1"]` carrying `born`, `placement`, `before` (null for end) and the anchor's `before_born`/`before_placement` when `before` is an id; delete with `delete ["reframe","cam1"]`. At most 16 cameras. A camera batch saves whole or not at all: without the digest it is refused locally, `working_digest_changed` means another edit landed first, and `camera_edit_refused` means a row no longer fits; read again and rebuild the batch.
2. **9:16 still.** `shader_preflight_still_export` with `"profile":"shader-raster-still/1"` and `"output":{"projection":"reframe","camera_id":"cam1","width":1080,"height":1920,"fit":"keep_fov","encoding":"png","output_path":"<abs>.png"}`, then `shader_export_still` exactly as for a 360 still. Pose fields (`pan`, `tilt`, `roll`, `fov`) are refused: the pose comes from the camera. The reply's `reframe` block is the frozen pose, output FOV, source and `softness`; softness is set when the source was capped and the frames will be softer, so tell the user. `fit` is `keep_fov` (default), `match_width` or `match_height`.
   **Render method.** Add `"preserve_360":false` inside `output` (on the preflight and the render, identical) for Direct: it renders only the camera frame, is sharp at any FOV, is much faster at narrow FOV, and supersampling smooths the frame. Omit the field for Preserve 360° (the earlier method): it renders the full 360° panorama and crops the frame, so it matches the 360 render, including effects sized to the panorama. `true` is accepted and means omitted. `softness` is reported only for Preserve; the Direct block has no `source` or `softness`. A trails, feedback or other history Shader needs Preserve: send no `preserve_360`, because `false` is refused with `history_direct_reframe_unsupported`. Direct needs `native_render.shader_reframe_render` from `get_capabilities`; a peer without it refuses the request before it is sent.
3. **Fixed-camera sequence.** `preflight_shader_sequence` then `render_shader_sequence` with one identical body whose `output` is `{"projection":"reframe","camera_id":"cam1","width":1080,"height":1920,"fit":"keep_fov"}`, the same `width`/`height` on the request, and an optional `video` MP4 intent (direct PNG/JPG destination, even size). `get_shader_sequence {"sequence_id":..,"wait_s":25}` reports the frozen camera block in `accepted_settings.output`.
4. **Poll, cancel, recover.** Poll as for any sequence. Stop with `control_shader_sequence {"sequence_id":..,"action":"stop","run_id":"<render_observation.run_id>"}`; resume needs no `run_id`. A lost render reply is recovered by reading `get_shader_sequence` with the preflight `sequence_id` and comparing the request hash, never by reposting under a new key. A camera edit or delete after admission does not change the running job: it renders the frozen block. Continue and recovery keep the frozen render method; continuing with the other method reports a settings mismatch. Scoped render requests pass `scope` `whole` or `selected` and optional `timeline_id`; omit explicit `start_time`, `end_time`, `frame_rate` and `frame_count` when the scope resolves them.

### MP4 video with Loops

MP4 is one extra closed `video` object on the same direct request; `FolderExport`
keeps its JPG/PNG/EXR image format because the frames are still real images.
Use `folder_export` JPG with `quality_if_jpg` 100 (PNG is supported; EXR is
refused) and a destination the user owns. A deferred render (`publication_mode:
"deferred"`, no `folder_export`) makes its MP4 at export time instead: add the
same `video` object to `preflight_shader_sequence_export` and
`export_shader_sequence` (see Deferred export below).

```json
{"shader_ref":{"origin":"project","id":"aurora"},"project_context_witness":"project-witness","working_revision":2,"document_hash":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","source_hash":"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","idempotency_key":"aurora-mp4-001","name":"Aurora MP4","frame_rate":{"num":24,"den":1},"frame_count":48,"start_time":{"num":"0","den":"1"},"end_time":{"num":"2","den":"1"},"width":2048,"height":1024,"seed":7,"output":{"projection":"equirectangular","pan":0,"tilt":0,"roll":0},"folder_export":{"destination_folder":"D:\\Renders\\Aurora","format":"JPG","quality_if_jpg":100},"video":{"format":"MP4","codec":null,"encoder":"auto","rate_control":"quality","quality":{"preset":"high"},"loops":4,"keep_frames":false,"include_soundtrack":null,"advanced":{"depth":"8bit","speed":"balanced","keyframe_interval_s":1,"audio_kbps":256,"soundtrack_limiter":true}}}
```

`video` fields: `format` is always `"MP4"`. `codec` is `"h264"`, `"hevc"` or
null (auto: H.264, or HEVC when the frame size or 10-bit needs it). `encoder`
is `auto`, `gpu` or `cpu`. `rate_control` is `quality` (default: `quality.preset`
`standard`/`high`/`max`, and an optional `quality.value` CRF/CQ 10–40) or
`bitrate` (`bitrate.target_mbps` 1–400, default 50, and `bitrate.max_mbps` up to
800 and at least the target). Send only the branch that matches `rate_control`.
`advanced`: `depth` `8bit`/`10bit` (10-bit is HEVC only), `speed`
`fast`/`balanced`/`slow`, `keyframe_interval_s` 0.5–10, `audio_kbps`
192/256/320, and `soundtrack_limiter` (default true). `keep_frames` keeps the
intermediate JPG/PNG frames after the MP4 is verified; otherwise all frames
except the first (poster) are removed. `include_soundtrack` null is auto: Auto
includes soundtrack only when an audio-kind track overlaps the requested render
range after placement and trimming. If all tracks drop, preflight and inspect
report soundtrack `none` and the MP4 is silent. `false` always makes a silent MP4.

Preflight returns the resolved `video` block: the chosen `encoder`/`codec`,
per-size `options` for `h264`/`hevc` × `gpu`/`cpu` × `8bit`/`10bit` with a
closed `reason` on every unusable leaf, the `soundtrack` state with its track
count, `loops`, and the size/disk estimate (`frames_bytes`,
`video_bytes_estimate`, `video_bytes_bound`, `estimate_kind` `bitrate` or
`heuristic`, `peak_bytes`, `final_bytes`). Disable choices from `options`; a
`video_encoder_unavailable`, `video_size_unsupported` or
`video_depth_unsupported` refusal explains itself. `get_capabilities` is
unchanged: availability depends on the frame size, so the preflight block is
the discovery point.

`loops` (1–100, default 1) plays the rendered frames and their soundtrack L
times in the one MP4; the frames render once. L ≥ 2 needs an exact loop
length: a whole number of 48 kHz samples per loop and, with an authored
interval, `end − start` equal to `frame_count × den / num` exactly. Otherwise
preflight, inspect and admission refuse `video_loop_inexact` with
`loop_fit: {shorter?, longer?}` in the refusal detail — each entry is
`{frame_count, duration: {num, den}, seconds}` using exact rational time. Set
the render length to one of those lengths and preflight again, or use loops 1.
A loop over 10 minutes refuses `video_params_invalid`. Each loop is encoded,
so encode time and the estimate scale with L.

Every audio-kind track that overlaps the render range after placement and
trimming is mixed at unity — including tracks muted while listening; mute and
monitor gain never change the MP4. A track that falls wholly outside the range
is dropped and listed in `soundtrack_tracks.dropped`. Companion `alimiter` keeps the sum below −1 dBFS, and `offset_ms` in a
signal edit is already part of the rendered frames, so it never moves the
audio. After the frames and companions are published the app encodes, verifies
and publishes the MP4 itself; every frame is kept until verification finishes.

Poll `get_shader_sequence` with `wait_s:25`; `video_output` reports `status`
(`pending`, `queued`, `encoding`, `verifying`, `completed`, `failed`,
`cancelled`, `interrupted`), `encode_id`, `frames_encoded`/`total_frames`
(`total_frames = loops × frame count`), `loops`, `codec`, `encoder`,
`rate_control`, `depth`, `file`, `soundtrack`, `soundtrack_tracks`
`{mixed, dropped}`, `frames_removal` and a closed `reason`. `cancel_allowed` is
true only while the attempt is queued, encoding or verifying and publishing has
not started. A stopped or failed render keeps `video_output: pending` for a
later Resume; a completed sequence whose pending MP4 has no live owner is idle
and retryable. `control_shader_sequence {"sequence_id":..,"action":"cancel_encode","encode_id":"<video_output.encode_id>"}`
stops the attempt and keeps the frames; `retry_encode` with the same observed
`encode_id` starts a fresh attempt from the frozen video intent (auto may fall
back to CPU). If the control reply is lost, GET the known `sequence_id` and
compare `encode_id`; never blindly repost. `video_publish_in_progress` means the
file is already being published. A failed soundtrack states
`soundtrack_incomplete` or a `soundtrack_digest_mismatch` /
`soundtrack_sync_mismatch`: run `retry_companions`, then `retry_encode`.
A `video_encode_failed` reason (the frames are complete but the encoder failed)
keeps the frames: read `video_output.encode_id`, then
`control_shader_sequence {"sequence_id":..,"action":"retry_encode","encode_id":"<video_output.encode_id>"}`.
Auto may fall back to CPU on the new attempt.

Reframe sequences can export MP4 the same way as other projections: a direct
PNG/JPG destination and an even output size; the MP4 is the Reframe output size.

No MCP tool streams MP4 bytes: the file is local and reported by name; check it
with `local_file_stat`. `extract_sequence_video` already turns a video back into
frames.

### Explicit deferred Shader masters and publication

After the expression or timeline edit, read merge and compile, then read the saved revision. An uncertain edit must be reconciled by its original request ID and confirmed saved revision. Read `shader_get_asset_state` for the **new saved** `shader`, `project_context_witness`, and `base` (`working_revision`, `document_hash`, `source_hash`). Use those actual returned values in place of the sample identities below. The same exact JSON request goes to `preflight_shader_sequence` and `render_shader_sequence`; keep the caller-chosen `idempotency_key` unchanged. The example is 24 FPS over [0,2) seconds, so `frame_count` is 48. This deferred example has no `folder_export` (publication is a separate step below); do not infer a destination or live Dome pose.

```json
{"shader_ref":{"origin":"project","id":"aurora"},"project_context_witness":"project-witness","working_revision":2,"document_hash":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","source_hash":"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","idempotency_key":"aurora-native-001","name":"Aurora native","frame_rate":{"num":24,"den":1},"frame_count":48,"start_time":{"num":"0","den":"1"},"end_time":{"num":"2","den":"1"},"width":2048,"height":1024,"seed":7,"output":{"projection":"equirectangular","pan":0,"tilt":0,"roll":0},"publication_mode":"deferred"}
```

Preflight returns `sequence_id`, `status` (`ready` or `existing`), `request_hash` and, for an existing record, `recipe_hash`. Only after that receipt, send the same request to `render_shader_sequence`; it returns the same ID/hash with queued or existing status. Poll `get_shader_sequence({"sequence_id":"<preflight ID>"})` for native progress and its reported terminal outcome. Restart counts remain last reported until explicit verification. If the render reply is lost, GET that **known** ID and compare `request_hash`; a 404 is outcome unknown, not permission to mint a key or blindly repost. The GET projection omits source, formula and private paths, including on older automatic records. An explicitly chosen native square Dome instead uses `width=height=diameter` and `output={"projection":"fulldome","diameter":2048,"fov_deg":180,"pan":0,"tilt":0,"roll":0}`; `fulldome_angular` is the other native projection, and FOV is 10–360 degrees. APP checks operational Standard or Pro access to queue; Lite/unlicensed work refuses. Generic `create_sequence`/`start_sequence` remain folder upres.

Once GET reports `status:"completed"` and `published_cursor==frame_count`, use the exact existing destination_folder task path. The caller supplies the folder path to the local MCP tool; no UI picker or retained private path is exposed by GET. Send the following intent to `preflight_shader_sequence_export` (replace the sample sequence ID and folder with the chosen values). For JPG, use `"format":"JPG","quality_if_jpg":90`; PNG keeps quality null. Deferred PNG masters cannot export EXR; use direct `render_shader_sequence` with `folder_export.format:"EXR"` to render EXR frames.

```json
{"sequence_id":"seq_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","destination_folder":"C:\\Chosen\\Frames","format":"PNG"}
```

Keep the returned `attempt_id` and `transaction_fingerprint`. Submit `export_shader_sequence` with the **same** `sequence_id`, `destination_folder`, and `format`, plus `"transaction_fingerprint":"<preflight fingerprint>"`. Poll `get_shader_sequence({"sequence_id":"<preflight ID>"})`, matching `attempt_id` and fingerprint in `folder_export` or `publication_attempts`. If export acknowledgement is lost, GET that known ID/attempt before another action; absence is unknown, never a reason to blindly repost. To stop native work use `control_shader_sequence({"sequence_id":"<preflight ID>","action":"stop","run_id":"<get_shader_sequence render_observation.run_id>"})`; resume uses `action:"resume"` and current Standard/Pro access. To cancel or retry folder publication use `action:"cancel_export"` or `action:"retry_export"` with the exact current `attempt_id`. GET after uncertain control replies. Native equirectangular and square Dome masters keep their frozen timing/projection; deferred folder PNG/JPG encoding does not change them.

**Deferred export to MP4.** Add the same closed `video` object as a direct render to both the preflight and the export (PNG or JPG only; EXR plus video refuses `video_intermediate_unsupported`, and the output size must be even). The export publishes the frames, then encodes them into `<destination_folder>/<sequence name>.mp4` at the record's output size (the Reframe output size for Reframe). Preflight also returns the `video` plan (codec, encoder, size estimate), `video_file` and `width`/`height`, and refuses `folder_collision` when a foreign file already has that MP4 name. A different `video` intent is a different `transaction_fingerprint`. Poll `get_shader_sequence` and read `folder_export.video_output` (status, `encode_id`, `frames_encoded`/`total_frames`, `file`, `frames_removal`); cancel or retry the encode with `cancel_encode`/`retry_encode` and that `encode_id`. `keep_frames:false` removes the exported frames (frame 0 stays) only after the MP4 is verified. The soundtrack comes from the export's own soundtrack companions in that folder.

```json
{"sequence_id":"seq_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","destination_folder":"C:\\Chosen\\Frames","format":"JPG","quality_if_jpg":100,"video":{"format":"MP4","keep_frames":false}}
```

## Shader package layout

The current format-2 package folder holds `shader.json` (declarations and host settings), required `scene.json` (range, selected_range?, channels, audio?, detached?), optional `presets/<id>.json` and `timelines/<id>.json` (each `"version": 1`), `source.glsl`, `modules/**/*.glsl`, `provenance.json`, `resources/`, `originals/`, `audio/` and an optional cover. Ids are stable file names. A helper such as `modules/lib/noise.glsl` is included from `source.glsl` with `#include "modules/lib/noise.glsl"`; use the full declared path (`"lib/noise.glsl"` fails: "Include target is not an exact declared module"). Keep unused helpers. `shader_edit` requires `"schema": 2` and cannot write `provenance.json`. Old-format packages, links, bundles and presets refuse `unsupported_version` with “This Shader was made with an older version.”; migration keeps old revisions and checkpoints in the verified backup. Git commit, checkout or export never replaces a save. Human detail: https://360hextile.com/docs/create/shader.

## A — Prompt-only scout from a builtin

```
get_workflow(origin=builtin, id=quick-scout)
validate_config(workflow_id=quick-scout, origin=builtin, overrides={
  "prompt": {"global": "<user look>"},
  "input": {"path": "<existing equirect file>", "source": "file"}
})
run_workflow(same)
get_status(run_id)
```

`quick-scout` ships with empty `input.path` — a live run needs a file (or a seed from B).

## B — 360-LoRA seed then run

```
list_360_loras          # pick path + base_model (and trigger_word if listed)
generate_seed(request_id=<fresh UUID>, prompt, lora_path, base_model, n=4)
get_seed_job(job_id)    # poll until terminal; retain this exact ID
# choose completed_variations entry with original index=0, if present
run_workflow(workflow_id=quick-scout, overrides={
  "input": {"path": "<variation path>", "source": "file"},
  "prompt": {"global": "<look>"}
})
```

If the submit acknowledgement is uncertain, GET the same UUID. A provisional 404 permits replay of the identical body and UUID, never a new ID. `partial`, `cancelled`, `failed`, and `interrupted` may retain completed entries; report the status and any missing requested index honestly. `cancel_seed(job_id)` affects only that seed job. `list_seed_history` and `get_seed_batch` remain for stored batches.

## C — Save a user variant

```
get_workflow(builtin, quick-scout) → document
# apply overrides locally
validate_config(document=modified)
save_workflow(origin=user, id=my-scout, document=modified)
run_workflow(workflow_id=my-scout, origin=user)
```

If `save_workflow` returns 409, pick a new id or `delete_workflow` first (only if the user asked).

## D — Monitor without run_id

```
list_runs(lifecycle_status=active)
# each row: render_id, status, progress, output_path
get_status(run_id=render_id)
```

Terminal statuses: `completed`, `failed`, `cancelled`, `crashed`. Stop uses `cancelled`, not `stopped`.

## Recipe E — Upres still

```
get_capabilities
validate_config(workflow_id=upres-still, origin=builtin, overrides={
  "input": {"path": "<absolute image path>", "source": "file"},
  "upscale": {"scale_factor": 2 or 4}
})
run_workflow(same)
get_status(run_id)
```

Builtin default is 4×. Omit `upscale` unless the user asked for 2×. Request `cancel_run` only when replacement is authorized, then observe the original job and GPU-holder drain before a second heavy job; a cancellation acknowledgement is not settlement.

## Recipe F — Upres folder or video

`run_workflow` cannot create a `seq_*`. Do not loop `run_workflow` over frames.

Tools: `extract_sequence_video`, `create_sequence`, `start_sequence`, `get_sequence`, `list_sequences`, `stop_sequence`.

```
extract_sequence_video({video_path})   # video only; use returned folder_path
get_workflow(origin=builtin, id=upres-still)
# If pipeline is top-level, that object is the document.
# If nested document.pipeline exists, use that nested object.
# Patch input.mode=sequence, input.path=<folder>, input.source=file,
# optional upscale.scale_factor 2 or 4.
# Never POST a partial {pipeline, input, upscale} stub — 422.
create_sequence({folder_path, config: patched document})
start_sequence
get_sequence   # poll while queued or processing
```

`create_sequence.config` is a full `HextileConfig` cloned from `upres-still`. Stop and report `paused` and `incomplete` (`incomplete` is resumable in the app; v1 has no resume MCP tool). Terminal: `completed`, `completed_with_errors`, `failed`, `cancelled`. Request cancellation with `stop_sequence`; the top-level sequence can report `cancelled` before the active frame drains. Observe frame/holder settlement before starting replacement GPU work. Use `list_sequences` if the id is lost.

## Video Sequences

`create_video_sequence` imports a video as a play-only Sequence. It plays the file in place. Nothing is extracted or copied, and the file is never deleted. `list_sequences` and `get_sequence` show `video_source` (path, duration_s, width, height, has_audio, source_format, online) and `storage.layout` "video". `source_format` may be `equirectangular`, `fulldome`, `fulldome_angular`, `cubemap_cross` (exactly 4:3) or `flat`; left out, the app goes by the shape: 2:1 is a 360, square a dome, anything else flat.

Frame-only tools refuse a video Sequence: `upscale_sequence`, export, `start_sequence`, `resume_sequence`, `retry_sequence_failed_frames`. `list_sequence_frames` returns no frames for it.

For an editable frame Sequence, call `make_sequence_working_copy`. One copy holds at most 10,000 frames. For a longer video pass `start_frame` and `end_frame` (end exclusive). With no range it copies the whole video, or refuses and tells you to pass a range. Poll `get_sequence_working_copy` until `completed`, then use the returned `sequence_id`. `cancel_sequence_working_copy` stops a running copy.

Not applicable, on purpose:
- Playback control: it is UI-only state with no backend operation.
- Original-request recovery for a working copy: the job is in memory and its only input is the range, which `get_sequence_working_copy` echoes.
- Relink: it is a human file-picker action. Call `create_video_sequence` on the new path instead.

## Recipe G — Generate Layer into an exact saved render

No viewer is required. Ask for approval for each mutating call. Find the exact saved render in `list_runs`; its `head` is the parent for `get_layer_draft`. Here `r-123` and the 12-hex HEAD are samples. Use the actual IDs returned by each call.

```text
list_runs                         # choose exact render_id and its head
get_layer_draft(render_id="r-123", parent_id="aaaaaaaaaaaa")
# Require head == parent_id, studio_owned == false. If a draft exists, carry its
# exact draft_id and mutation_rev; otherwise omit both for pointer-first creation.
generate_layer(target="saved", render_id="r-123",
  request_id="11111111111111111111111111111111",
  expected_head="aaaaaaaaaaaa", parent_id="aaaaaaaaaaaa", mode="generate",
  controls={"pipeline":"sdxl","prompt":{"global":"a red enamel pin","negative":""},
    "diffusion":{"model":"sdxl-base","quantization":"none","seed":1,
      "scheduler":"euler","guidance_scale":7.5,"num_inference_steps":20},
    "output":{"width":1024,"height":1024},"alpha":{"mode":"opaque"},
    "layer_gen":{"scene":{"enabled":false}}})
get_layer_generation(render_id="r-123", job_id="11111111111111111111111111111111")
# Poll until ready. Keep the returned draft_id and composition_id.
land_generated_layer(target="saved", render_id="r-123", layer_id="pl_enamel1",
  job_id="11111111111111111111111111111111", expected_head="aaaaaaaaaaaa",
  draft_id=<returned draft_id>, composition_id=<returned composition_id>,
  expected_mutation_rev=1,
  pose={"yaw":20,"pitch":-10,"roll":0,"fov":40,"projection":"auto"})
commit_layer_draft(target="saved", render_id="r-123", parent_id="aaaaaaaaaaaa",
  draft_id=<same draft_id>, composition_id=<same composition_id>,
  expected_mutation_rev=<land receipt mutation_rev>)
```

`ready` does not insert a layer. Land does not commit. To stop the exact job, call `cancel_layer_generation(render_id="r-123", job_id=<job id>)` and poll until released; omitted `execution_target` means saved. `rematte_layer` also defaults to saved, and its separate `target` identifies the witnessed recovery take. If any acknowledgement is lost, reconcile the exact request/job/layer/draft IDs with `get_layer_generation` and `get_layer_draft`; inspect graph HEAD for an uncertain commit. Never send a fresh request or layer ID as an automatic retry. A missing RAM job after restart remains unknown. A rematte reply loss is non-replayable because APP chooses its new job ID; inspect local job activity before asking for another approved action. Max 64 layers per draft and eight takes per Re-gen layer. External `target=live` or `execution_target=live` is forbidden; an approved internal Copilot child may control only its matching armed live job.

## Recipe H — Spot Clone on an exact saved render

No viewer is required. Choose a final parent and explicit source/destination poses for the native clone write. The IDs below are examples, not defaults.

```text
preflight_spot_clone(render_id="r-123", parent_id="aaaaaaaaaaaa")
# Require head == parent_id and parent_final. Choose a listed template/raster
# fingerprint, or use a deterministic shape with no fingerprint.
clone_spot(target="saved", render_id="r-123", node_id="bbbbbbbbbbbb",
  expected_head="aaaaaaaaaaaa", parent_id="aaaaaaaaaaaa",
  destination_id="spot-copy-1",
  source_pose={"yaw":10,"pitch":0},
  destination_pose={"yaw":30,"pitch":10,"roll":0,"fov":45},
  mask={"source":"shape","shape":"hexagon"})
get_spot_clone(render_id="r-123", node_id="bbbbbbbbbbbb")
```

For `from_template`, use the listed `template_id` and `face_index`; for `from_raster`, use a listed render-local `raster_id`. Both require `expected_mask_fingerprint` equal to that preflight entry's fingerprint. A changed mask or HEAD refuses the write. On a lost POST reply, read the exact node receipt and recipe digest; 404 remains unknown, not permission for a new id. Stop cannot undo a graph node that already committed. External MCP cannot use `target=live`; Copilot may commit only an already prepared, matching Spot Clone operation after its own approval.

## Recipe I — Playable Shaders: fly source

Use the installed `shader` skill. The format-2 package is `shader.json` plus required `scene.json` and `source.glsl` (with optional preset/timeline members). Observe the running APP, then put the fly declarations in `shader.json` (`parameters` `fold` and `hue`, `space` `direction_360`, and `controls.camera` set to the resolved fly camera) and their scene values at `param/fold` and `param/hue` in `scene.json`. A preset id is not a definition. Use the resolved bytes already in the document or supplied by the user.

This source matches the shipped fly-fractal example. Keep `space` `direction_360` and scene values `param/fold` `{ "value": 1 }` and `param/hue` `{ "value": 0 }`.

```glsl
float sceneDist(vec3 point) {
    vec3 q = mod(point + 2.0, 4.0) - 2.0;
    float scale = 1.0;
    for (int i = 0; i < 4; i++) {
        q = abs(q) - vec3(0.35 * hxParam_fold);
        q = q * 1.6;
        scale = scale * 1.6;
    }
    return (length(q) - 0.6) / scale;
}

vec4 hxMain(in HxFrag hx) {
    // The scene ray comes from the generated camera helpers, not from hx.rayOrigin.
    vec3 ro = hxCameraPosition;
    vec3 rd = hxCameraDirection(hx.direction);
    float t = 0.0;
    float steps = 0.0;
    for (int i = 0; i < 64; i++) {
        float d = sceneDist(ro + rd * t);
        if (d < 0.002 || t > 30.0) { break; }
        t = t + d;
        steps = steps + 1.0;
    }
    float hit = 1.0 - step(30.0, t);
    vec3 tint = 0.5 + 0.5 * cos(6.2831853 * (vec3(0.0, 0.33, 0.67) + hxParam_hue + t * 0.05));
    vec3 color = mix(vec3(0.02, 0.03, 0.06), tint * (1.0 - steps / 64.0), hit);
    return vec4(color, 1.0);
}
```

The fly camera's channels, bindings and camera fields stay together on `controls`. Unreal fly (`hextile.unreal-fly/1`) uses RMB look, W/S travel, A/D strafe, Q/E rise/fall and Shift boost. Arrow fly (`hextile.arrow-fly/1`) keeps the same channels but uses Arrows and PageUp/PageDown with `activation` `interact`. The GLSL stays unchanged.

Generated signatures: `vec3 hxCameraPosition`, `mat3 hxCameraRotation`, `vec3 hxCameraDirection(vec3 canonicalDirection)`. A null camera supplies `const vec3(0.0)` and `const mat3(1.0)`. The helper returns `normalize(hxCameraRotation * canonicalDirection)`. Wire `ro=hxCameraPosition` and `rd=hxCameraDirection(hx.direction)` into your own ray marcher once. `hx.direction`, `hx.rayOrigin` and `hx.rayDirection` remain canonical. Camera angles and sensitivity are radians, +Y is up and +Z is forward.

## Recipe J — Playable Shaders: one-prompt Enter BLAST, camera null

“Make it when I press ENTER then we get a blast event” means one format-2 package: `shader.json` declarations and controls, required `scene.json` values and driver blocks, and the GLSL. Parameters are destinations, channels are inputs, and an envelope supplies the shaping. Edit with `shader_edit {"schema":2,...}`. No event callback or new MCP tool is needed.

Write this source (the shipped camera-null example):

```glsl
vec4 hxMain(in HxFrag hx) {
    vec3 d = hx.direction;
    // Slice is driven by the X accumulator; Glow is driven by the BLAST envelope.
    float bands = 0.5 + 0.5 * sin(8.0 * (d.x + 0.5 * d.y + 0.25 * d.z) + 6.2831853 * hxParam_slice);
    // BLAST is read raw here too, so the ring also widens during the blast.
    float ring = exp(-(6.0 - 3.0 * BLAST) * abs(d.y));
    vec3 base = mix(vec3(0.05, 0.08, 0.20), vec3(0.20, 0.50, 0.90), bands);
    vec3 color = base + vec3(1.0, 0.55, 0.2) * hxParam_glow * ring;
    return vec4(color, 1.0);
}
```

Put this `shader.json` on the package. Format 2 uses `"hexshader": 2`, display-ordered declaration arrays with `id` (`parameters`, `modulators`, `controls.channels`, `controls.bindings`), `name` instead of `label`/`title`, `widget` instead of parameter `control`, `on` instead of `enabled`, and `control` on an envelope and binding. An address is a list of strings naming one unit, never a dotted path: `["parameters","glow"]`, `["controls","channels","blast_press"]`, `["modulators","mod_0123456789abcdef01234567"]`, and the driver blocks at `["scene.json","channels","param/slice","driver"]` and `["scene.json","channels","param/glow","driver"]`. Do not replace a parent object. `controls.camera` is null. The ids below are the sample ids; preserve existing ids on a revision.

```json
{
  "hexshader": 2,
  "meta": {
    "name": "Enter blast",
    "tags": []
  },
  "space": "direction_360",
  "parameters": [
    {
      "id": "slice",
      "type": "float",
      "name": "Slice",
      "default": 0,
      "min": 0,
      "max": 1,
      "step": 0.01,
      "widget": "slider"
    },
    {
      "id": "glow",
      "type": "float",
      "name": "Glow",
      "default": 0,
      "min": 0,
      "max": 2,
      "step": 0.01,
      "widget": "slider"
    }
  ],
  "controls": {
    "mouse": true,
    "profile": {
      "id": "hextile.example-enter-blast/1",
      "revision": 1,
      "name": "Enter blast example"
    },
    "instructions": "No camera moves here. Press Enter: Blast rises in 20 ms and fades over 400 ms, driving Glow from 0 to 2. Each right mouse click adds 0.1 to X, and X drives Slice. If Enter belongs to a built-in shortcut, use Bind key to pick another key.",
    "channels": [
      {
        "id": "x",
        "alias": "X",
        "name": "X",
        "mode": "accumulator",
        "unit": "unitless",
        "min": 0,
        "max": 1,
        "default": 0
      },
      {
        "id": "blast_press",
        "alias": "BLAST_PRESS",
        "name": "Blast press",
        "mode": "gate",
        "unit": "unitless",
        "min": 0,
        "max": 1,
        "default": 0
      }
    ],
    "bindings": [
      {
        "id": "x_right_button",
        "control": "x",
        "source": {
          "kind": "button",
          "button": 2
        },
        "scale": 0.1,
        "activation": "interact"
      },
      {
        "id": "blast_enter",
        "control": "blast_press",
        "source": {
          "kind": "key",
          "code": "Enter",
          "modifiers": []
        },
        "scale": 1,
        "activation": "interact"
      }
    ],
    "camera": null
  },
  "modulators": [
    {
      "id": "mod_0123456789abcdef01234567",
      "kind": "envelope",
      "alias": "BLAST",
      "name": "Blast",
      "on": true,
      "control": "blast_press",
      "mode": "oneshot",
      "attack": 0.02,
      "release": 0.4,
      "attack_curve": {
        "shape": "linear",
        "exponent": 1
      },
      "release_curve": {
        "shape": "ease_out",
        "exponent": 2
      },
      "output_min": 0,
      "output_max": 1
    }
  ],
  "animation": {
    "on": true,
    "selected": null
  }
}
```

Put this `scene.json` beside it (whole values at parameter addresses, driver blocks at the one-number addresses):

```json
{
  "version": 1,
  "range": {
    "start": "0",
    "end": "60"
  },
  "channels": {
    "param/slice": {
      "value": 0,
      "source": {
        "mapping": "m_slice"
      },
      "mappings": [
        {
          "id": "m_slice",
          "control": "x",
          "range": [0, 1]
        }
      ]
    },
    "param/glow": {
      "value": 0,
      "source": {
        "mapping": "m_glow"
      },
      "mappings": [
        {
          "id": "m_glow",
          "modulator": "mod_0123456789abcdef01234567",
          "range": [0, 2]
        }
      ]
    }
  }
}
```

Enter binds `blast_press` (a gate whose default is 0) to the `BLAST` envelope (`kind` `envelope`, `mode` `oneshot`, `control` `blast_press`). That modulator drives `glow` from 0 to 2 through mapping `m_glow`, and the GLSL reads `hxParam_glow`. The right mouse button adds 0.1 to channel `x`, and control mapping `m_slice` drives `slice` from 0 to 1. The source also reads raw `BLAST`.

**Held alternative:** keep the same ids and set `mode` to `held`, `attack` to 0.2 and `release` to 0.6. **Burst:** `mode` `oneshot` completes attack then release even after key-up. Attack 0 is an instant burst.

Attack and release are seconds from 0 to 60. Curves are `linear`, `ease_in`, `ease_out` or `ease_in_out`. This example uses a 0.02 linear attack and a 0.4 ease-out release with exponent 2. Envelopes use interaction time. They do not follow scene pause or the clock BPM.

**Beat pulse (no key, follows the clock):** `shader_edit {"schema":2,...}` `create ["modulators","mod_<24 hex>"]` with `{"id":"mod_<24 hex>","kind":"beat","alias":"PULSE","name":"Pulse","on":true,"period":1,"length":0.08,"attack":0.005,"release":0.3,"attack_curve":{"shape":"linear","exponent":1},"release_curve":{"shape":"ease_out","exponent":2},"output_min":0,"output_max":1}`. `period` is in beats; `length` (0.001 to 60), `attack` and `release` are seconds. Every `period` beats a gate opens for `length`, then release runs. It needs `clock` and no `controls`; on a Shader with no clock, send `set ["clock","bpm"]`, `["clock","speed"]` and `["clock","anchor"]` (`{"beats":0,"seconds":0,"time":"0"}`) first in the same batch. It renders in sequences. Change one field with `set ["modulators","<id>","length"]`. Shader only.

An envelope `control` must name an existing gate whose default is 0. A modulator or channel alias the code still names cannot be renamed or removed; such an edit comes back skipped. Change the code in the same batch to drop the name.

Report an Enter shortcut conflict and propose an explicit remap. Control authoring never arms Interact, presses keys, changes live pose or writes Project presets. Read merge. Watch compile. Compilation is not physical input or visual proof.
# Inspect an exact full-quality Shader Sequence frame

Discover `native_render.shader_preview` and require `shader-export-preview/2`.
Use the saved Shader's own `shader`, `base` and witness and a fresh caller
UUID for this explicit request. For an Angular Dome frame near the end of a
10–11 second interval at 30000/1001 FPS, add these settings to that owner envelope:

```json
{
  "mode": "sequence",
  "width": 4096,
  "height": 4096,
  "output": {
    "projection": "fulldome_angular", "diameter": 4096,
    "fov_deg": 180, "pan": 0, "tilt": 0, "roll": 0,
    "supersampling": 1.5
  },
  "sequence_sample": {
    "start_time": {"num": "10", "den": "1"},
    "end_time": {"num": "11", "den": "1"},
    "frame_rate": {"num": 30000, "den": 1001},
    "frame_count": 30, "index": 29
  }
}
```

Call `shader_request_preview` once. Reconcile its original operation via
`shader_get_operation`; poll `shader_get_preview` under the same UUID. This is
frame 30 of 30 at exact time 329029/30000 s, strictly before End. Metadata must
confirm 4096² delivered pixels, 1.5× SS, Angular Dome and that exact sample;
queued settings or success alone do not prove those pixels. Supported stateful
Shaders replay the native frozen samples. A native refusal stays a refusal.

Opt into `image:true` only for a labeled reduced display attachment (512 px/side,
1 MiB maximum). Inspect source-pixel quality in the APP inspector at 100%; the
attachment does not prove it. Release/cancel with `shader_release_preview` using
the original UUID and original Shader/Project witness. Unknown replies retain the
original identity; never create a replacement ID automatically. Preview cleanup
does not cancel an accepted export job. Still uses `mode:"still"` and omits
`sequence_sample`, freezing the actual completed native frame.


Shader raster stills accept checked custom 2:1 dimensions or square Dome diameters; listed resolution presets are conveniences, not the allowed set. Read `native_render.stills["shader-raster-still/1"].dimensions` and the Shader Dome range. Supersampling accepts finite scales of at least 1, subject to format, device and working-set admission; never infer a 2× ceiling from presets. Omit the field to preserve a retained legacy request. Both Dome laws retain their explicit Preserve 360 choice. EXR supersampling remains gated by its separately advertised float-processing contract.
