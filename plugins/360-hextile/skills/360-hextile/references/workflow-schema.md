# Workflow schema (agent)

Enabling MCP fully trusts the connected agent; `get_local_access_status` reports the connection state. APP binds its actual current document writer without Follow, session selection or separate source/formula/capture grants. Include options select bounded content, and task paths select destinations. Native witnesses, validation, ownership, revision conflicts and original-request reconciliation still apply. Shader package edits use shader_edit or register_shader_update. Read merge. Watch compile. Only the human moves the lease. Compilation alone is not a saved package. The MCP host retains its own filesystem, execution and desktop permissions.

App preferences, storage, cache, and license are not Workflow fields. Read `get_guide` `best-practices` before `get_app_preferences`, `update_app_preferences`, `get_storage_summary`, `get_cache_buckets`, `clear_disposable_cache`, or `get_license_status`.

A **Workflow** is a full `.hextile.json` document. There is no second format.

Validated by APP `HextileConfig`. The MCP never merges or validates as authority.

## Required / important fields

| Field | Role |
|-------|------|
| `schema_version` | Usually `prompt-data-model-v2` |
| `pipeline` | Model family id, e.g. `sd21`, `sdxl`, `flux_schnell`, `realesrgan` |
| `hextile` | Template + tile sizes (`template` like `Dodecahedron`); optional `template_overrides` (Template settings below) |
| `input` | `source` is **`file` or `render` only**. `path` must be non-empty for a **live** run |
| `diffusion` | `model`, `seed` (`-1` random), `strength`, `guidance_scale`, `num_inference_steps` |
| `prompt` | At least `prompt.global`. `prompt.styles` is the Style Prompt (below). Tile / directional prompts optional |
| `output` | Width/height, `file_format`, optional `path` |
| `passes` | Optional multipass list (max 10). Arrays **replace wholesale** on merge |
| `upscale` | Optional. `scale_factor` is `2` or `4` |
| `tiles`, `sequence`, `coverage`, `post_process` | Optional |

Retired render-time `input.source` values (`pattern`, `360_lora`, `solid_color`, `marble`, `blockade`) coerce to `file`. Do not write them.

## Style Prompt

The text of every enabled `prompt.styles` entry goes at the start of the prompt, after the style words of enabled LoRAs. Two to four short entries work well (`technique.commit-to-a-style`):

```json
{"prompt": {"global": "a lantern-lit harbor", "styles": [{"text": "concept art"}, {"text": "pointillism", "enabled": false}]}}
```

This renders `concept art, a lantern-lit harbor`. A pass can carry its own `prompt.styles`, which replaces the root list for that pass: to restyle a saved workflow, check each enabled pass for one. A tile with `include_style: false` stays out on purpose. An enabled LoRA entry adds its `style_prompt` unless its `inject_style` is `false`, even when `lora.enabled` is off. Semantic blend (`prompt.blend.semantic`, on by default) hears the Style Prompt too. `prompt.blend.anchor.lock_strength` (Style lock, default 0) pulls tiles toward one shared meaning at the cost of their directional prompts; leave it at 0 unless directions drift apart.

## Template settings

`hextile.template_overrides` is null or a partial set of six keys; null or a missing key keeps the template's saved value:

- `overlap` 0–0.45: higher grows each tile into its neighbours for wider seams.
- `fov_margin` 0–60 degrees: more context around each face, less detail per pixel.
- `blur_radius` 0–1024 px: inpaint mask blur (softer repainted edges).
- `blend_blur_radius` 0–1024 px: blend mask blur (wider crossfade where tiles join).
- `overlap_opacity` 0–1: neighbour darkening in the overlap zone (no effect at overlap 0).
- `blend_clip` 0–1: blend silhouette cutoff (0 full blur footprint, 1 solid core only).

A pass has its own `hextile.template_overrides`; a root change does not reach passes, so to change a pass send the complete `passes` list with the `doc_generation` you read. When you change a pass's template, change `template` and `template_id` together and set its `template_overrides` to null. `validate_config` / dry run returns `template_settings` per pass: `{template, can_adjust, saved, in_effect}` (`can_adjust` says whether the template accepts them). `try_edit` tile targets take a partial `template_overrides`; keys left out keep the render's values in effect, a null key returns to the template's saved value, the result is echoed in `target`, and Spot targets refuse it. `preview_template_masks` draws every tile's mask for a template and proposed `template_overrides` on one PNG sheet with per-tile `edge_max` (above 0.05 the mask reaches the tile frame) and `coverage`; read-only, no GPU.

## Warnings

`validate_config` and `run_workflow` return `warnings`. Read them before a live run:

- `<path> is not a setting the app knows`: the value was kept but probably does nothing. Fix the spelling; `get_config_schema` lists the real names. Batch refuses such a recipe instead.
- `Removed <paths>`: the app's own runtime keys (starting with `_`), old setting names, or app-saved values that nothing reads. They had no effect; use the current name if you meant to set one.

## Live run vs dry_run

- `validate_config` / `dry_run: true` — empty `input.path` is OK.
- `run_workflow` live — after merge, `input.path` must be a real file, or one saved version of a render as `/api/renders/<render_id>/nodes/<node_id>/image?full_only=true`. A bare render id is refused, also with `source=render`. With that address, do not use the `same_as_input` output folder: there is no folder beside it.

## Estimate and progress

`validate_config` / dry_run returns `estimate`: `{seconds, passes:[{index, tiles, seconds}], describe_seconds, load_seconds, timed}` for all enabled passes with no prompt writing. `seconds` is null when any part has no history yet (`timed: false`); a failing estimate returns `estimate: null` and validation still succeeds.

`get_status` returns the render's run fields: `estimated_time_remaining` (seconds or null; null means not known yet), `avg_time_per_tile`, `render_stage` (`load`, `tiles`, `saving`, or null), `pass_plan` (`[{index, name, tiles}]`), `done_faces` (tile numbers finished in the current pass), and `op` (`{id, outcome}`). `op.outcome` is the outcome of the last run, because an added pass ends with the render still `completed` whether that pass worked, stopped or failed; `op` can be null, then use `status`. `cancel_run` stops a running render.

## Persist

`POST /api/workflows/{user|project}` create-only. Builtin is immutable. Existing id → 409.

## Builtin starting points

`quick-scout` (fast 2K / `sd21`), `progressive-build`, `structure-first`, `bloom-from-noise`, `grand-remaster`, `painters-pass`.

## Native render requests

Native Shader/Fractal rendering uses the named native tools, separate from a
Workflow document. Require `get_capabilities.native_render.contract` equal to
`native-render/1`; missing support requires upgrade rather than dropped fields.
The capability projection gives actual native bounds and supported combinations.
`native_render.render_routes` lists `native`, `webgl-raw-float`,
`webgl-display-native-encode`, `webgl-browser-encode-desktop`, and
`webgl-browser-encode-backend`. The API default is native. The Render Shader
dialog can prefer Viewer - App codec for fresh PNG/JPG settings when advertised
as available. An omitted `render_route`
on `shader_preflight_still_export`, `shader_export_still`,
`preflight_shader_sequence`, `render_shader_sequence`, and
`shader_request_preview` stays native. A route is available only while that
discovery row says `available:true`. A qualification fixture does not make it
available. No mounted capable Workshop refuses with `no_capable_client` (a closed workshop is refused at once: see `recipes`, "A ticket for a closed workshop"); a
desktop writer without the desktop app refuses with `desktop_only`. The agent
does not produce frames. APP delivers `shader_render_produce` on the existing
mounted channel, and the Workshop claims that grant. Status keeps `route`,
`producer_state`, and `published_cursor` inside the existing projection.
Cancel and recovery stay on the original request, sequence, run, and attempt IDs.
`available` reports the mounted runtime/writer; it does not activate a pipeline.
For explicitly enabled local testing, discovery reports `available:true` and
`qualification:"testing"`, with no qualified envelopes. This permits testing
through the same UI/MCP native operations; it is not a quality or production
approval. The source-owned `WEBGL_TESTING_ENABLED` switch in
`plugins/shader/backend/webgl_admission.py` controls this access; requests cannot
enable it. It also requires existing source developer mode (`HEXTILE_DEV_MODE=1`);
packaged processes cannot use it. Setting it false restores the existing reviewed production envelopes.
Device, format, memory, history, currentness and ownership checks still apply,
and the requested route is never silently changed.
Viewer - High precision (`webgl-raw-float`) still output can be tested. Its Sequence
raw-spool consumer is not implemented: testing preflight refuses with
`raw_float_sequence_unsupported` before job creation; use the other Viewer
routes for Sequence tests. Do not claim that testing access completes that handoff.
`qualification:"closed"` / `admission:"route_unqualified"` means production
requests are refused unchanged. Keep the selected route and request bytes; never
retry as native or lower quality. Check each format's `geometry_limits` and
`history_limits`: direct Dome history is unsupported; WebGL history requires
1× SS, at most 2048×1024 equirectangular or 1024² Preserve 360°.
Custom dimensions and finite SS ≥1 remain subject to actual format/device and
working-set admission, not the preset list. EXR retains its own float limits.
Sequence status preserves the closed `render_route` including browser codec
quality when supplied, alongside the bounded producer/publication cursor.
Publication-only Continue reuses verified saved frames; rendering Continue starts
at the first unpublished frame using the original frozen recipe. Inspect/Continue,
status and observed-run Stop remain the same native operations. Recover unknown
outcomes with the original UUID/key/sequence/run/attempt and original request;
missing status is unknown, never permission to mint a new request.
An old sequence may refuse Continue with `shader_source_format_retired` when its
frozen source uses the retired format, or `shader_source_unavailable` when the
frozen source cannot be read. Read, list and delete still work; start a new
render instead of retrying Continue with altered source.

### Shader format-2 render requests and status

Current Shaders are format 2 (`hexshader: 2`): `shader.json` declarations and
host settings, required `scene.json` values/drivers, optional
`presets/<id>.json` and `timelines/<id>.json`, code and asset closure. Shader
MCP reads and writes carry `schema: 2`. Saved capture rate is `capture.fps`
`[numerator, denominator]`; `shader_set_capture` action `defaults` requires
`"schema":2` and the complete `capture_defaults` with `fps` (there is no
`frame_rate`); action `live_seed` takes `seed` only. Old-format files, links,
bundles, presets and retired payload shapes/addresses refuse with
`unsupported_version` and “This Shader was made with an older version.” (or
“Update 360 Hextile to use the Shader format-2 MCP contract.” for an old APP
reply) with zero writes.

### Timelines and keyframes

A Shader may hold up to 16 timeline files (`timelines/<id>.json`). The scene
plays unless `animation.on` is true and `animation.selected` names a readable
timeline. Timeline and key writes are timeline gesture edits on `shader_edit`:
pass `"schema": 2`, a fresh `request_id` and a batch of gesture edits alone,
each `{"op": "<name>", "address": [...], "value": {...}}`. A gesture batch
never mixes with `set`, `create`, `reshape`, `delete` or `move`. The reply
carries a `report` row per gesture and a replay with the same `request_id`
writes nothing twice.

Timeline ops: `timeline_new`, `timeline_duplicate`, `timeline_rename`,
`timeline_delete`, `timeline_select` (`["animation","selected"]`),
`timeline_on` (`["animation","on"]`), `timeline_length` (`length`, optional
`start` and `stretch`; keys keep their times unless `stretch` is true),
`timeline_return_length`, `timeline_import` (with optional `parts`), and
`item_duplicate`. Key ops, addressed to `["timelines/<id>.json"]` (`key_first`
also accepts `["timelines"]` for the playing view): `key_first`, `key_add`,
`key_update`, `key_move`, `key_delete`, `key_ease`, `key_handles`, `key_stop`,
`row_key`, `row_ease`, `row_handles`, `row_stop`, `row_distribute`, `keys_mute`, `return_keys` and
`curve_read_insert`. Source and driver ops: `value_set`, `own_value`,
`return_value`, `source_choose` (`keyframe`, `fixed`, `expression` or
`{"mapping": id}`), `hold_steady`, `return_driver`, `driver_edit`,
`curves_paste`, `curves_import`, `detached_attach`, `transfer_send`,
`timeline_audio`, `curve_apply` (one inline saved Curve into a lane's keys;
the library tools are `list_keyframe_curves`, `get_keyframe_curve`,
`save_keyframe_curve`, `delete_keyframe_curve`). Preset and
Look ops: `preset_apply`, `preset_save`, `look_make`, `look_save`. Selection
ops on `["scene.json"]` or a timeline: `selected_range_set`, `selected_range_i`
(`fps`, `playhead`), `selected_range_o`, `selected_range_clear` and
`scene_range_set`; selection and transfer gestures accept optional `owner` and
(selection only) `range` `{start, end}` pins, and a stale pin refuses
`value_out_of_domain`. Stored times are exact fraction strings. Worked batch,
easing ids and key rules: `get_guide(name="recipes-detail")`, Timelines and keys.

Reads: `shader_get_asset_state` returns `on`, `selected`, `timelines` rows
(`id`, `name`, `readable`, `key_count`; unreadable rows carry `reason`),
`timeline_count` and `key_count` when the Shader has timelines, within the
1 MiB timeline state read bound (256 KiB for an include without timelines).
`include: ["timelines"]` adds
`timeline_content {entries, total, next_cursor}` (up to 1,000 rows and 192 KiB
per page); pass `next_cursor` as `cursor` for the next page. `invalid_cursor`
means the cursor was altered; `page_changed` means the Shader changed, so read
again without `cursor`. `get_live_context(view="shader")` adds the same counts
and `timeline_content_read`, the pointer to that paged read (`over_bound: true`
when inline content exceeds 32 KiB). `get_capabilities` and `get_license_status`
report `keyframes_enabled`.

Render scope: `preflight_shader_sequence` and `render_shader_sequence` take
`scope` `"whole"` (the default when timing is omitted) or `"selected"`, and
optional `timeline_id` (absent uses the playing timeline, or the scene when
none plays). Omit `start_time`, `end_time`, `frame_rate` and `frame_count` when
`scope` resolves them; explicit scope together with explicit timing is refused
with `invalid_timeline`. Preflight returns the resolved `scope`, `timeline_id`
and `schedule`, and the resolved schedule is frozen with the request.
`scope: "selected"` with no selection refuses with `invalid_timeline`. Status,
stop and output stay on `get_shader_sequence` and `control_shader_sequence`.

Refusals, one cause each and nothing written: `invalid_request`,
`duplicate_id`, `not_authorable` (the door is closed), `unknown_timeline`
(an unknown timeline id), `unknown_key`, `unknown_address`, `not_keyable`,
`value_out_of_domain`, `meaning_mismatch`, `policy_required` (Replace or Add
not chosen for a keyed destination), `key_collision`, `budget_exceeded` and
`cycle` (the formula cycle refusal). Engine refusals (`too_large`, `needs_read`,
`lost_to_human`, `request_expired`, `resync`, `busy`) follow the co-edit rules.
On Standard a key write answers HTTP 402 `feature_not_licensed` and writes
nothing; reads never refuse for the tier. The Pro answer is Hextile Pro:
`get_capabilities.keyframes_enabled` is false on Standard, and Pro enables
timeline and key writing.

Render status, cancellation and request lookup stay on the original identities:
preview uses `shader_request_preview` → `shader_get_preview` →
`shader_release_preview` with the original UUID (a `cancel_pending` release
keeps cleanup pending); stills use `shader_preflight_still_export` →
`shader_export_still` → `shader_get_output_job` / `shader_stop_output_job` with
the export `request_id` and profile, separate from still preflight and from
preview; sequences use `get_shader_sequence` for status and
`control_shader_sequence` for `stop` (observed `run_id`), `resume`, `continue`
(exact inspected request plus `inspection_fingerprint`), `start_over`,
export attempts (`attempt_id`), MP4 encode (`encode_id`) and
`retry_companions` (rewrites only soundtrack files). Preview and applied input
capture stay distinct (`shader_capture_sequence_input` is separate). Lost
Shader writes resolve by the original request ID: `get_shader_update` for
`shader_edit`/`register_shader_update`; `shader_get_operation` with scope
`asset`, `creation`, `library`, `project` or `output`; sequence and output
lookups use the known preflight `sequence_id` + `request_hash`, attempt ID or
output request ID. Never mint a new key after an uncertain reply.


Full-quality Shader inspection advertises `native_render.shader_preview.profile`
`shader-export-preview/2`. `shader_request_preview` adds required `mode:"still"|
"sequence"`, `width`, `height` to its saved mounted-owner request; `output` retains
projection/framing and optional finite `supersampling` ≥1, subject to format/device/working-set admission. Sequence requires
`sequence_sample:{start_time,end_time,frame_rate,frame_count,index}` with reduced
rational string endpoints, exact integer FPS, zero-based index and exclusive End.
Geometry/quality/history use native export limits. This is a transient inspector,
not an export job or Workflow. Native status/cancellation and uncertainty use the
original request UUID. Default `shader_get_preview` returns actual full-size
metadata and progress; `image:true` is a labeled reduced display attachment capped
at 512 px per side/1 MiB. It never replaces the native full-resolution raster.
`shader_release_preview` also cancels the original queued capture or native
freeze. `released:false,status:"cancel_pending",cleanup:"pending"` keeps the
original owner until cleanup is confirmed; it is not permission to start anew.

When advertised under `native_render.shader_preview.timing` and `.estimate`,
completed preview metadata also carries optional `timing` (`shader-render-timing/1`)
and `estimate` (`shader-render-estimate/1`). Timing separates native `startup_ms`,
selected `frame_work_ms`, prior `history_replay_ms` and `history_frame_count`.
The processing duration is the sum of these three times; animation `time` remains
the sampled timeline position. Sequence estimates use setup once plus exact frame
count times selected-frame work. History replay is not multiplied. They are
approximate, based on one preview, and exclude process launch, preview transfer,
file encoding and destination writing. Frame complexity can change over time.
Still previews have timing but no sequence estimate. Missing/null evidence means
unavailable; never assume zero or launch a benchmark to obtain it.

The local inspector can rescale this native linear model for End-only count
changes while source, inputs, output/SS, Start and FPS still match and the measured
sample remains inside the interval. Other changes require a matching new preview;
Auto off still requires Refresh. The estimate never changes image currentness.
Direct Shader sequence status may expose `render_estimate` with
`basis:"saved_frames"`, `includes_output:true`, bounded sample count and approximate
`remaining_ms`. It uses current-run saved-frame throughput including encoding and
writing; `total_ms` describes the current run, not cumulative resumed attempts.
Startup, replay, pause, interruption and insufficient evidence yield unavailable.
New runs reset measurement history; cancellation and original-request recovery
continue through existing native controls. No new mutation or GPU job is added.

Shader sequence input includes the saved identity/hashes/Project witness, exact
rational interval/FPS/count, dimensions, seed, output and optional hundredth
`supersampling` ≥1 with no preset-derived ceiling. Direct output carries
`folder_export:{destination_folder,format:"PNG"|"JPG"|"EXR",quality_if_jpg}`; JPG requires
quality1–100 and PNG and EXR use null. Explicit `publication_mode:"deferred"`
omits that folder and retains separate native-master publication tools. Fractal
remains deferred, with saved scene/revision, native quality preset and optional
`destination_intent`; it has no sequence supersampling field.

Inspection takes `{request}` for Shader and `{request,destination}` for Fractal.
The existing control tool's `continue` action adds `inspection_fingerprint` and
the same immutable request. The fingerprint is an optimistic check, never source
or write authority. Keep original request/job/run/attempt IDs on uncertain replies.

Shader RGB policy requires `native_render.shader_raster_policy.profile` equal to
`shader-raster-policy/1`. New supported PNG requests should explicitly send
`raster_policy:{"profile":"shader-raster-policy/1","processing":"auto","png_compress_level":0}`;
compression On selects 6. Both levels decode identically within a processing path.
Use `processing:"cpu"` for the maintained compatibility path. JPG and native RGB
Preview accept only profile/processing (no PNG level). Put policy at the top
level of a direct Sequence request, or inside `output` for Preview and raster
Still/Dome preflight. Policy is excluded from deferred Sequence, PNG master,
linear EXR and Fractal. Omission retains legacy CPU/PNG6 identities and recovery;
never add policy when replaying an original request that omitted it.

WebGL display jobs may separately report bounded `display_processing` work: `cpu`, `gpu`, or `gpu_cpu_repair`, with the issued kernel hash, readback bytes and calculated owned memory. This evidence does not qualify a route or prove file publication; retain the native `raster_execution` and publication receipts independently. Legacy peers may omit it.

Bounded status retains admitted `raster_policy`, arithmetic `raster_profiles`
and effective `raster_execution` where applicable. Preview/Still execution is
pending (`null`) until available; completed new-policy output needs a checked
receipt. Sequence accepted settings carry policy/profiles and storage encoding
carries the selected PNG level. Static support does not mean every job used the GPU.
Discovery advertises `gpu_qualified` and `production_activated` from the live
gates. Use `qualified_subpaths` as the activation authority: a staged still
candidate does not enable GPU stills while `still` is absent. Existing
`preview` and `direct_sequence` support remains equirectangular PNG/RGB only.
When `still` is advertised, native PNG still processing supports 2:1
equirectangular output, square `fulldome` and `fulldome_angular`, and both
Dome laws with `preserve_360:true`. Explicit still subpaths distinguish those
five domains. Native still resolve requires the continuous effective ratio
`ceil(height * supersampling) / height <= 2`; higher valid SS preserves the
requested quality through the CPU stream. Dimensions and SS are not reduced.
Preserve-360 retains the canonical 2:1 physical panorama on GPU only when its
texture, mapped band, postpass, resources and helper memory fit the observed
device limits and available memory. Unknown capacity, an oversized source or
nonresident request chooses the CPU mapper before source evaluation. Native
mapping uses the same pose, longitude wrap, latitude clamp and sanitized
associated-alpha bilinear rule as the CPU mapper; source pixels are evaluated
once. Dome/Preserve Preview and Sequence, JPG, history and EXR remain CPU paths.
Runtime identity and the completed execution receipt still decide what actually
ran; eligible geometry and static policy support alone cannot prove GPU work.
While native selection is pending, Preview, direct Sequence and still output
publish no execution (`raster_execution` null). The immediate 5-key CPU receipt
is `forced_cpu` for an explicit CPU request and `gpu_unqualified` for an excluded
automatic job, including a late still resident-capacity refusal. That refusal
emits its receipt before CPU source rendering and does not submit another job.
The closed 8-key receipt appears after the resident stream runs or falls
back. Its `actual_processing` is `retained_native`,
`retained_native_with_cpu_repair`, or `cpu` with reason `dense_cpu_fallback`
or `cpu_fallback`. A native pair may set both flags true only for an admitted
qualified job. A CPU outcome keeps both flags false. An `actual_processing`
of `gpu` or any extra key is not evidence. The retained-source postpass maximum is 1/255 RGB; it does not measure
projection agreement or establish successful saved-image publication.
Compression does not change RGB Preview identity; processing does. Progress,
Stop, Continue and unknown-outcome recovery keep the same original native IDs.

For Shader still preflight, `shader-raster-still/1` output chooses projection,
`encoding:"png"|"jpg"`, exact `output_path` and native geometry. Equirectangular
widths1024/2048/4096 have half-height; Dome uses native diameter/FOV/pose. Raster
JPEG quality is fixed95. Raster stills accept checked custom 2:1 sizes or square Dome diameters and optional finite supersampling ≥1. Read model-derived dimensions and admission constraints from discovery; presets are conveniences. EXR uses its separately advertised float-processing limits.
`shader-linear-rgba-exr/1` uses width/height and optional native Dome projection/
pose; it remains scene-linear float/alpha. `png-master/1` keeps its existing
supported sizes/supersampling/import behavior. Still preflight's optional boolean
`allow_unpreviewed_revision` is an explicit native confirmation, never a fabricated
preview or a bypass of the mounted capture producer's readiness/currentness.

Native status is a bounded snapshot: committed saved count may exceed contiguous
cursor; checking/replay is separate work; timing is observed, not a proxy ETA.
Last-reported restart counts are unverified until accepted Continue checks them.
Stop carries the observed run ID and settles only after its owner drains.

### Preserve the 360° appearance in Shader dome output

Discover `native_render.shader_dome_preservation` before sending this option.
For either Shader dome projection, set `preserve_360:true` and
`preserve_360_profile:"shader-dome-from-360/1"` on the output object. The same
setting applies to native preview, raster/linear EXR stills, and sequences.
Equirectangular output has no preservation field. Missing means the historical
direct dome path; explicit false selects that path. Continue and recovery use
their original frozen mode/profile, never a new default or request ID.

Preservation first renders a complete canonical 2:1 panorama (logical 2D×D for
dome diameter D), then maps its completed scene-linear pixels to the dome.
Bilinear filtering wraps longitude, clamps latitude and interpolates associated
alpha. PNG/JPG keep opaque display output; EXR keeps associated scene-linear
HDR and transparent black outside the disk. Computation and render time
increase. Stateless preview/sequences use their selected supersampling; native
stills keep 1×. Stateful rendering keeps existing source-size/replay limits
and 1× supersampling (accumulation/separate feedback: D=1024, ≤240 frames).
Unsupported capacity is refused; no silent downscale or direct fallback occurs.
Use the existing status, cancellation and original-request recovery tools.

## Library Duplicate

`shader_duplicate_asset` copies one exact saved Shader into My Library or the writable active Project. Built-ins are not a destination. A saved receipt reports `placement` as `placed` or `unavailable` and the copy as `shader` with `origin` and `shaderId`, plus the revision and hashes. `shader.origin` is the acknowledged shelf, and the receipt has no title field. Workshop keeps the copy name (`meta.name`) in its own confirmation; a missing or unavailable placement confirms that name and shelf without opening or selecting the copy. Replay and status use the original request ID and return the same created identity, including a known refusal; they do not create a second copy. Optional `folder_id` files the copy in one step: a My Library folder id (from `shader_get_library_organization`) or `null` for the top level. An unknown folder is refused with `folder_not_found` and nothing is created; the receipt's `folder_id` names where the copy actually landed (`null` if the folder vanished meanwhile). Without `folder_id` placement is unchanged.

## Shader package

Mounted Shader parameter controls are live session values, not Workflow fields and not proof of a saved package. `get_shader_parameters` returns one `schema: 2` page of declarations in display order: each row has `id`, declaration metadata (current `name`, type, range, `options` as `{value, name}` when enum), current `value`, canonical `address` (`["scene.json","channels","param/<id>","value"]`) and applicable `human`/`born` generations; the page carries `range`, `selected_range`, `range_owner`, `commit`, `revision`, total `count`, `max_parameters` (1,024) and `next_cursor`. Pass optional `limit` 1–64 or continue with the returned cursor. A wide enum spans pages under the same id with `option_offset` and total `option_count`; combine value/name option slices by id. A changed revision or surface returns `page_changed`; restart from the first page. Structural edits use `shader_edit`.

`shader.json` is not a `.hextile.json` Workflow. Current Shaders are format 2 (`"hexshader": 2`): `meta` is `{name, tags}`; declaration families are display-ordered arrays with `id` (`parameters`, `inputs`, `modulators`, `reframe`, `controls.channels`, `controls.bindings`, `passes.buffers`, `soundtrack` lists); host blocks are `clock`, `playback` (`{fps:[n,d], loop}`, absent = loop on at 60 fps), `capture` (`fps:[n,d]`), `output`, `view`, `passes`, `controls`, `soundtrack`, `upgrade` (converter-only, read-only) and `animation: {on, selected}`. Required member `scene.json` is `{version: 1, range: {start, end}, selected_range?, channels: {address: entry}, audio?, detached?}`; optional `presets/<id>.json` and `timelines/<id>.json` each carry `version: 1`. Entries use canonical addresses (`param/<id>`, `param/<id>/<component>`, `param/<stop>/at|r|g|b`, `reframe/<camera id>/<field>`): `value` only at a parameter address, and one driver block (`source`, `mappings`, `expression`) at a one-number address; timelines also hold `keys`/`muted`. Stored times are reduced fraction strings, rates are `[n,d]` pairs, colours are `[r,g,b]` arrays, ramp stops are `{id,at,color}`, mappings are `{id, modulator|control, range|add}`, and formula refs are typed (`modulator`, `control`, `value`, `curve`, `broken`). No `values`, `drivers`, `order`, `timeline` or inline `presets`; old files, links, bundles and presets refuse `unsupported_version` (“This Shader was made with an older version.”) with zero writes. Scene, timeline and preset member versions are checked; damaged member reasons stay visible and raw bytes are preserved for repair. `source.glsl` and `modules/**/*.glsl` hold the code. No GLSL bodies belong in durable JSON. Include unused helpers. `shader.json` is at most 2 MiB. GLSL is at most 64 KiB in total, with at most 31 modules plus the entry, include depth at most 16, and a path of at most 256 bytes. `shader_edit` saves each accepted batch; Register saves only in the file-workspace flow. Read merge. Watch compile. See the installed `shader` skill and https://360hextile.com/docs/create/shader.

Reads: `shader_get_asset_state` returns `schema: 2` with `saved_values`, `unaccepted_values` and `mounted_values` maps keyed by canonical channel address (for example `param/style`), `units` (`{address: [<member>, ...], human, born, placement}`), `range`, `selected_range`, `range_owner` (`scene.json` or `timelines/<id>.json`), declarations in display order for `include:["parameters"]`, `source`, compact `inputs` (slot id, member, filter), `reframe_cameras` in order and `input_sources`. `shader_get_presets` rows are `{id, name, member, preset_hash, revision, manifest_hash, frozen_document_revision, frozen_document_hash}`; `shader_get_history` keeps its schema-1 revision/checkpoint pages (current history starts fresh after the one-shot update; old history stays in the verified backup). Shader Audio reads and edits use `schema: 2`: `shader_get_audio` track rows carry `kind` (`sound`, `midi`, `curve`, `labels`), `name`, `muted`, `monitor_gain`/trims for sound only and exact fraction-string `timeline_start`; sound resources carry `name` and `channel_count`; `shader_edit_audio` commands use `name` (not `label`), `muted` (not `monitor_mute`) and `spectrum_history_ms` (`1000|2000|4000|8000` or null) on `create_signal` or a shaping `edit_signal`. Audio declarations live in `shader.json` `soundtrack` and clips in `scene.json` `audio`; `shader_edit` never edits them directly.

### Shader migration

`shader_list_assets` returns flagged Shaders on normal pages with `id`, `name`,
`migration_status: "needs_update"` and a short `reason` (their `base` is
null/absent). Flagged rows block open, edit and render.
`shader_retry_migration` takes `shader_id` and the current
`project_context_witness` from `shader_list_assets` and runs the same checked
native operation as Try again; it returns `{schema: 2, id, name,
migration_status: "updated"}` or `{schema: 2, id, name, migration_status:
"needs_update", reason, backup_location}`. Whole-library Start, Retry and
Restore are human actions in the update prompt or Settings > Storage; no MCP
tool performs them. For a Shader still flagged, read its saved old values and
code at `backup_location` without modifying the verified backup or old history,
rebuild a current Shader or preset with checked tools, and report converted,
rebuilt and still-flagged Shaders and values left to repair. Full steps:
`get_guide(name="recipes-detail")`, "Migrate all my Shaders".
Until the user has run the whole-library update, user/project listing and
`shader_create_asset` return 409 `shader_library_needs_update` and opening its
Shaders returns `unsupported_version`. The backup
(`<user_data>\.shaders-format-2-backup`, plus any
`.shaders-format-2-backup-earlier-<YYYYMMDD-HHMMSS>`) and the pre-update edit
history inside it are read-only for agents.

## Saved Sequence upscale

When `get_capabilities` advertises `sequence_upscale.scope_witness_version: 1`, `inspect_sequence_upscale` checks a saved source and returns an opaque scope witness. `upscale_sequence` submits that witness, a caller-owned UUID, scale 2 or 4 and optional name to the native operation. The source stays intact. A lost submission reply is resolved with `get_sequence_upscale_request` and the same UUID; do not generate another request. Use bounded `get_sequence` and `list_sequence_frames` reads and the accepted run ID for Stop, Resume and retry. No per-frame workflow loop or private source manifest is needed.

The original-request receipt retains the opaque scope witness, source ID, requested name and scale for scope-based requests, so the same body can be recovered after a restart. A `reserved` or `interrupted` receipt without a run ID is a reservation awaiting repair. Replay `upscale_sequence` with the same UUID and the same source, scope witness, scale and name; do not navigate to the child until that replay returns its recovered run. This repairs ownership without automatically starting GPU work.


Scene-linear EXR supersampling uses the same strict CPU float resolve for native and WebGL raw-float source data. It clips alpha and associates RGB once in float32, accumulates area weights in float64, and writes FLOAT/ZIP without sRGB, background, unpremultiplication or 8-bit conversion. Both Dome laws retain transparent physical/logical rims and Preserve 360 reprojection. Omitted/1× keeps the existing path. Read the advertised format, resource and working-set constraints; history retains its 1× rule. GPU float resolve is not enabled by this contract.


## Shader package edits

Before editing, use the installed Shader skill and its `references/authoring.md`.

`open_shader_workspace` takes `shader_id` and `request_id` only and returns `schema: 2`, the lease, commit and revision, and workspace path(s) whose text members are `shader.json`, `scene.json`, `provenance.json`, `source.glsl`, modules, `presets/<id>.json` and `timelines/<id>.json`; read saved files from the sibling `revisions/<NNNNNN>/`. `shader_edit` requires `"schema": 2` and sends `set`, `create`, `reshape`, `delete` or `move` on one canonical address, plus `seen` and `lease` when the edit needs them, and saves each accepted batch. Address forms: member roots `scene.json`, `presets/<id>.json`, `timelines/<id>.json` (each one step); declaration item ids (`["parameters","zoom"]`, `["modulators","mod_<24 hex>"]`, `["reframe","<camera id>"]`, `["controls","channels","<id>"]`, `["controls","bindings","<id>"]`, `["inputs","input1"]`); channel addresses as one step (`param/<id>`, `param/<id>/<component>`, `param/<id>/<stop>/at|r|g|b`, `reframe/<camera id>/pan|tilt|roll|fov`); and channel units `[<member>,"channels",<channel>,"value"|"driver"]`. Range and selection are `["scene.json","range"]` / `["scene.json","selected_range"]` with `{start, end}` exact fraction strings; declaration fields use `name` (not `label`), `widget` (not `control`), and no `order`/`option_labels`. Write a driver block at `[...,"driver"]`: `source` is `"fixed"`, `"expression"` or `{"mapping": id}`; `mappings` are `[{id, modulator|control, range:[at0,at1]|add:depth}]` sorted by id; `expression` is `{formula, refs}` with each ref exactly one of `{modulator}`, `{control}`, `{value}`, `{curve}`, `{broken}`. Retired payload shapes/addresses refuse `unsupported_version` with “This Shader was made with an older version.” and save nothing; an old APP reply says to update 360 Hextile. A `move` names the item by id and carries `born`, `placement`, `before` (null for the end, or a sibling id) and, when `before` is an id, `before_born` and `before_placement`; its item/anchor witnesses are separate from compatible field edits; a stale or conflicting move refuses the batch. `seen` carries observed unit generations; `expected_working_digest` (`base.document_hash`) is required for `reframe` or `scene.json` `reframe/...` channel edits. `upgrade` is read-only (422). A batch of timeline gesture edits (`op`, `address`, `value`) uses the ops in Timelines and keyframes above; direct timeline member edits keep canonical member addresses. `register_shader_update` is only for the file-workspace flow and takes `schema: 2`, the package digest, lease and seen; `get_shader_update` reads a recorded `shader_edit` or register result. Read merge. Watch compile. Prepare failure is `prepare: failed` plus diagnostics. A repair uses a new request id. The same request id returns the recorded result. Current presets are member files addressed by id: `shader_get_presets` returns rows `{id, name, member: "presets/<id>.json", preset_hash, revision, ...}`; `shader_save_preset` requires `name`; `shader_apply_preset` takes `name` or `preset_id` and optional `expected_preset_hash`; `shader_rename_preset` takes `new_name`; `shader_delete_preset` takes `name`/`preset_id`; all recover by original request ID with `shader_get_operation` scope `"asset"` and never use retired `envelope_hash`/`title` fields.

For Playable Shaders, read recipes and best-practices. `conventions/1` and `modulation/2` name the fly camera and the envelope recipe. Read `available` and `executable_capabilities`, and observe `execution_ready` independently of the saved package. Camera helpers are `vec3 hxCameraPosition`, `mat3 hxCameraRotation`, `vec3 hxCameraDirection(vec3 canonicalDirection)`. A null camera is identity. Fly GLSL uses `ro=hxCameraPosition` and `rd=hxCameraDirection(hx.direction)`. Portable conventions/1 sources remain keyboard/mouse. MIDI/OSC/gamepad adapters stay unsupported unless APP reports them. Control authoring never arms Interact, presses keys, changes live pose or writes Project presets. `frame-accumulation/1` is executable only when listed in `executable_capabilities`. Do not add a pass graph, a history file, or a new tool.

Saved Shader sequences still use `preflight_shader_sequence`, `render_shader_sequence` and `get_shader_sequence` on the saved revision. A lost render reply is recovered by that same id.

Reframe output is `output {projection:"reframe", camera_id, width, height, fit}` on those tools and on `shader_preflight_still_export` / `shader_request_preview`, with the pose taken from the saved camera (ids in `shader_get_asset_state` `reframe_cameras`; cameras are declaration array items at `["reframe","<id>"]` with `{name, projection, frame}`, and their pose numbers are scene entries at `["scene.json","channels","reframe/<id>/pan|tilt|roll|fov","value"]`; reorder with a `move` on `["reframe","<id>"]`, at most 16; a `reframe` or Reframe channel batch needs `expected_working_digest`). Pose fields are refused on render outputs; preflight and `get_shader_sequence` report the frozen `reframe` block (pose, output FOV, source, `softness`).

### Reframe render method

Discover `native_render.shader_reframe_render` before sending `preserve_360` on a Reframe output: `{field:"preserve_360", canonical:{direct:false, preserve:"omitted"}, default_for_new_ui:"direct", absent:"legacy_preserve_360", direct_profile:"shader-reframe-direct/1", preserve_profile:"shader-reframe/1", history:"preserve_only"}`. `preserve_360:false` selects Direct, which renders only the camera frame. Omitting the field selects Preserve 360°, which renders the full panorama and crops it; `true` is accepted and treated as omitted. An agent that omits the field gets Preserve 360°. A history Shader with `false` is refused with `history_direct_reframe_unsupported`, so omit it for those. The frozen block is `shader-reframe/1` for Preserve (has `source` and `softness`) and `shader-reframe-direct/1` for Direct (no `source`, no `softness`; the sequence summary has `source:null`, `softness:null`, `preserve_360:false`). `softness` applies to Preserve only. Continue, attach and recovery keep the frozen method; continuing with the other method reports a settings mismatch. The MCP client refuses a Direct request against an APP that does not publish the key ("Native render contract unavailable on this APP peer"). The Camera view Render row in the Workshop is a viewer display preference with no MCP tool; agents render through export.
 Reframe sequences can export MP4 with the same `video` object (direct PNG/JPG destination, even size).

MP4 is the closed `video` object on those same three tools. A deferred render makes its MP4 at export: `preflight_shader_sequence_export` and `export_shader_sequence` take the same optional `video` (PNG/JPG only, even size, part of the transaction fingerprint); preflight adds the `video` plan, `video_file` and output `width`/`height` and refuses `folder_collision` for a foreign file at that MP4 name, and `get_shader_sequence` reports the encode as `folder_export.video_output` (encode controls as below). The intent holds `format:"MP4"`, `codec` null/`h264`/`hevc`, `encoder` `auto`/`gpu`/`cpu`, `rate_control` `quality` (with `quality.preset` and optional `quality.value` 10–40) or `bitrate` (target 1–400 and max up to 800 Mbps, at least the target), `loops` 1–100, `keep_frames`, `include_soundtrack` (null = auto: soundtrack only when an audio-kind track overlaps the render range after placement and trimming; if all tracks drop, preflight and inspect report soundtrack `none` and the MP4 is silent) and the closed `advanced` block (depth, speed, keyframe interval 0.5–10, audio 192/256/320, soundtrack limiter). Only the branch matching `rate_control` is sent, and MP4 needs a direct JPG/PNG `folder_export` (no EXR, no deferred render). Preflight returns the resolved `video` block: encoder, codec, per-size `options` with closed reasons, `soundtrack` with the track count, and the estimate with `estimate_kind`. For MP4, `get_capabilities` is unchanged because encoder availability depends on frame size. Reframe is gated separately: read `native_render.shader_reframe_output` (profile `shader-reframe/1`) from `get_capabilities`; a peer that omits it refuses Reframe output before any request is sent.

`get_shader_sequence` projects a closed `video_output` (status, `encode_id`, `frames_encoded`/`total_frames` = loops × frame count, `loops`, codec, encoder, rate control, depth, file name, soundtrack, `soundtrack_tracks {mixed, dropped}`, `frames_removal`, `reason`) and `cancel_allowed` (true only while queued/encoding/verifying before the publish starts). With a video intent, `wait_s` keeps waiting while the encode is queued, encoding or verifying, and while a completed sequence's `pending` MP4 still has a live render/companions owner; it returns at once for a stopped or failed render (keeping the intent for Resume) and for an idle completed + pending (Retry encode stays available). `loops` repeats frames and soundtrack in one file and needs an exact loop length: a `video_loop_inexact` refusal from preflight, inspect or admission carries `loop_fit {shorter?, longer?}` with `frame_count`, exact `duration {num, den}` and `seconds`; set the render length to one of them or use loops 1. `control_shader_sequence` gains `cancel_encode` and `retry_encode`, each requiring the observed `encode_id`; cancel keeps the frames. A lost encode-control reply is reconciled by GETting the known `sequence_id` and comparing `encode_id`, never by reposting. Soundtrack failures (`soundtrack_incomplete`, `soundtrack_digest_mismatch`, `soundtrack_sync_mismatch`) are repaired with `retry_companions`, then `retry_encode`; `video_encode_failed` (frames complete, encoder failed) is repaired with `retry_encode` alone.

Shader sequence recovery requires
`native_render.sequences.shader.recovery.profile:"shader-sequence-recovery/1"`.
Inspect the destination first. `counts_verified:false` means saved counts are last
reported; native Resume verifies journal-backed files before reuse. Setting
`differences` are bounded public values. `saved_settings` contains a
`saved_sequence:{sequence_id,recipe_hash}` selector and reusable render controls;
it omits the private destination, witness, request key, live capture and name.
Retain the original chosen folder locally and supply the current Project witness,
a caller-owned name and request key when constructing the exact request. Reapply
the returned folder encoding to that same chosen destination.

Use saved render settings selects the checked frozen source/resources and opaque
inputs without replacing or saving authoring. For a preview, keep the current
mounted owner/base/edit identity and send the `saved_sequence` selector with
`mode:"sequence"`, explicit output geometry, supersampling and exact
`sequence_sample`. The APP obtains the original seed/capture from the owned
recipe. Dirty authoring remains untouched and needs no new live-frame capture.
Observe/release that native inspector by its original request ID. Continue uses
the same frozen selector, exact render controls and fresh inspection fingerprint.
A changed selector, recipe or output refuses; IDs alone never grant authority.

Start over means rendering from frame zero with the displayed request. Confirm
the chosen destination and affected owned output with the user before sending
`control_shader_sequence(action="start_over",sequence_id=<old>,request=...,
inspection_fingerprint=...,confirmed=true)`. Only owned direct generated output
supports replacement; legacy output advertises
`sequence_replacement_legacy_unsupported`. Native replacement archives the old
owned generation recoverably and preserves unrelated files; the response contains
a new `sequence_id` and `replaced_sequence_id`. Do not use a folder-deletion tool.
On a lost reply, recover by replaying the identical original Start-over
POST/body/key/fingerprint against the original ID, then observe the returned new
ID. After restart, `sequence_replacement_pending` exposes a bounded `replacement`
reference (old/new IDs, request hash and phase) and `recover_start_over:true`. Use
`control_shader_sequence(action="recover_start_over",sequence_id=<old>,
new_sequence_id=<observed new>,destination_folder=<same chosen folder>,
project_context_witness=<current>,confirmed=true)` to resume that exact retained
transaction. The native owner loads the original request locally; its private
request body never enters MCP results. Never mint a new key or inspect a new body to
restart an unfinished replacement. The short archive transaction settles
atomically or remains recoverable, so it has no mid-move cancellation; after new
render admission, use normal native status and Stop with its observed `run_id`.

### Shader code lease

The lease is `{holder, generation}`. `holder` is `human` or `agent`. Only the human moves the lease, with Take control or Hand back. No MCP tool moves the lease. A `stale_lease` result means the lease moved. While the human holds the code, a code edit is refused; ask the human to hand it back, then edit again.

Send `seen` as `{address, human}` for every unit a human has edited, using canonical format-2 addresses (member paths and channel addresses each stay one step); retired addresses refuse `unsupported_version`. A `lost_to_human` row kept their value and returns the new number. Resend a lost unit with `shader_edit` and that pair only if you still mean it. Stop cancels work. It does not move the lease.
