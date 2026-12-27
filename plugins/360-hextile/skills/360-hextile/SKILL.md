---
name: 360-hextile
description: "Drive 360 Hextile workflows from an AI coding agent. Use when the person greets 360 Hextile (\"Hi 360 Hextile\", \"hello Hextile\") or asks what it can do, or when generating 360° panoramas, listing or saving workflow templates, overriding prompts, dry-run validation, 360-LoRA seeds, polling or listing renders, naming or renaming renders and sequences, Batch jobs over many local images, or reading bundled automation guides."
---

# 360 Hextile — Agent Skill

## How to work fast

- No task yet ("Hi", "Hi 360 Hextile", "what can you do"): reply with the hello and menu from `get_guide(name="welcome")` (an older app does not have it: greet them and offer two or three ideas yourself). With a task, however loose, just do it.
- Older app: when the `shader_edit` tool description does not mention `schema:2`, the app is older than 1.4.0. Ignore the Shader edit addresses on this card and use the ones in `get_guide(name="recipes")`, which always matches the connected app.
- Orient with `get_live_context(view="focus")` (what's open: workspace, target, document, plus the user's saved agent preferences — follow them unless the user now says otherwise), then one read for the surface: `get_live_context(view="shader")` for the Shader Workshop, `get_live_context` for the Studio, `get_fractal_context` for Fractal.
- Edit a Shader by `shader_id` with `shader_edit` (one call can batch several edits), no open step, no Save; it saves itself.
- 403 `No document is open` or `connected:false`: never poll it; ask the user to open a document, then try once.
- Lost reply: resend the same request with the same `request_id` for tools that supply one. Color Library writes have no request id: list first and never auto-retry a create without listing.

## Top recipes

Full one-line index with arguments: `get_guide(name="recipes")`; long examples: `get_guide(name="recipes-detail")`. Shader specifics: the `shader` skill's Top 20.

1. What Shader is open → `get_live_context(view="shader")`.
2. Change a Shader parameter, value, clock or playback → `shader_edit {"schema":2,"shader_id":..,"request_id":..,"edits":[{"op":"set","address":["scene.json","channels","param/<id>","value"],"value":0.7}]}` (format-2 addresses in the recipes guide; old-format addresses return `unsupported_version`).
3. Edit Shader code, add or remove a slider → `shader_edit` `["code"]` with every file and the lease (`shader` skill).
4. Rename, duplicate or delete a Shader → `shader_rename_asset` / `shader_duplicate_asset` / `shader_delete_asset` (My Library only).
5. Play, pause or seek the Shader → `shader_control_clock` (on screen).
6. Render a Shader still → `shader_preflight_still_export` then `shader_export_still` (on screen).
7. Render a Shader sequence → `preflight_shader_sequence` then `render_shader_sequence` with its answer's `request` unchanged, poll `get_shader_sequence`.
8. Generate a 360 from a prompt → `validate_config` then `run_workflow` and `get_status`.
9. Make a seed image → `list_360_loras`, `get_seed_memory_advice`, `generate_seed`, `get_seed_job`.
10. Upscale a still → `run_workflow` builtin `upres-still`; folder or video → `upres` skill.
11. Change the open Studio document's prompt → `apply_config_delta` with `doc_generation` from `get_live_context`.
12. Change a Fractal value or play its timeline → `get_fractal_context` then `apply_fractal_edits` / `control_fractal_timeline` (`fractal` skill; open Fractal first).
13. Find renders or prompts → `list_runs`, `search_library_prompts`, `list_sequences`.
14. Export a render file → `preflight_file_export` then `export_render_file`.
15. Settings, GPU, models, license → `get_app_preferences`, `get_gpu_diagnostics`, `get_model_readiness`, `get_license_status`.
16. Reframe a 360 render into a sequence, or adjust a camera move and re-render → recipes in `get_guide(name="recipes")`, full chain in `recipes-detail` "Reframe sequence"; camera work and styles in the card `get_guide(name="technique.reframe-film")`.
17. Convert a sequence, many, or a folder of videos between 360, dome and cube cross → `convert_sequence` once for each, then `get_sequence_convert_requests`; card `get_guide(name="hextile.edit.convert")`, a folder in `recipes-detail` "Convert sequences".
18. Name or auto-rename renders and sequences, single or as a series → `look_at_library_items`, choose the names, `rename_library_items`; card `get_guide(name="technique.auto-rename")`.

Drive **360 Hextile** (desktop app) while it is running on this machine. Tools talk to `http://127.0.0.1:8000` through the `hextile` MCP server. **The server owns config authority** — merge, `HextileConfig` validation, and queueing happen in the app, not in this plugin.

Install id: **`360-hextile@360-hextile`**. Marketplace `360-hextile`. Skill `360-hextile`. MCP token `hextile`. Do not install `hextile@360-hextile`.

See `references/agent-lexicon.md` for locked words, the complementarity card, and `REFUSE_*` strings.

For Shader work, invoke the installed **`shader`** skill (`/360-hextile:shader` on Claude) using this host's observed syntax. It owns the format-2 package: `shader.json` declarations and host settings, required `scene.json` values/drivers, optional `presets/<id>.json` and `timelines/<id>.json`, `source.glsl`, `modules/**/*.glsl`, `provenance.json`, resources, originals and an optional cover. Edit My Library Shaders (and Built-ins in dev mode) with `shader_edit` (always `"schema":2`, canonical member paths and exact fraction times); it saves each accepted batch. Project Shaders are read-only to agents; edit a My Library copy. Read each outcome. Watch compile. Send `seen` for a unit a human has edited. Only the human moves the lease, with Take control or Hand back. Read `get_guide` `best-practices`, `recipes`, `workflow-schema` and `website-index`, and the human page https://360hextile.com/docs/create/shader. A docs page does not prove the running APP or an installed host. Git CLI actions need a separate user instruction; MCP supplies no Git tool. For Playable Shaders, one Enter-blast request creates the parameter, GLSL term, gate channel, key binding, BLAST envelope and driver across `shader.json` and `scene.json`. Control authoring never arms Interact, presses keys, changes live pose or writes Project presets. Timeline and key writes are timeline gesture edits on `shader_edit`; Standard answers HTTP 402 `feature_not_licensed` and writes nothing, while Pro enables timeline and key writing. `preflight_shader_sequence` and `render_shader_sequence` take `scope` (`whole` or `selected`) and optional `timeline_id`, omitting timing when scope resolves it; see workflow-schema (detail:true), Timelines and keyframes. Old-format files, links, bundles, presets and retired addresses return `unsupported_version` (“This Shader was made with an older version.”). Whole-library Start, Retry and Restore are human actions; get flagged rows from `shader_list_assets` pages and use `shader_retry_migration` per id, then the read-only rebuild recipe for rows still flagged. This hub remains the general Workflow automation entry.

For Fractal Workshop, invoke the installed **`fractal`** skill. It owns fresh context, actual current renderer ownership, closed edits, session transport, Save and Save As, and native sequence or folder publication. Shader and Fractal keep their native validation and saved receipts.

Enabling MCP fully trusts the connected agent. APP automatically binds its actual current document writer; source, Apply, capture and task paths need no separate consent or session selection. Include-source/formula/image options select bounded content. Native validation, ownership, CAS, resource limits and exact receipts remain authoritative. Disconnect blocks fresh or unadmitted work; an admitted export finishes to its frozen destination and remains recoverable by its original request/job ID. Stop separately requests cancellation. The MCP host’s own filesystem and execution rules still apply. `get_local_access_status` reports only the MCP connection state.

- Studio chat does not start an ordinary Render run (`REFUSE_RENDER_COPILOT`). Press RENDER or use discovered `run_workflow`; available in-app Automation can run it after exact approval. Generate Layer uses a separate guarded Layers GPU job.
- Connected MCP live-apply (`apply_config_delta`) targets the actual current document. Independent Copilot conversation modes remain separate.
- MCP cannot `goto` or arm/operate an open Layers session (`REFUSE_NAV_MCP`, `REFUSE_LAYERS_MCP`).
  The seven Generate Layer tools below are the narrow saved-render exception; live target requires an approved in-app Copilot turn.
- MCP cannot arm Spot Clone, choose its source/destination in the viewer, or force a commit. The three Spot Clone tools below can act on an explicit saved render; `target=live` requires an approved internal Copilot turn with an already prepared operation.

Before composing fields or teaching the user, call `get_guide` (`workflow-schema`, `best-practices`, `recipes`, `website-index`). Fetch website URLs from `website-index` when you need product-domain depth.

## Prerequisites

1. **360 Hextile is running** (backend on `127.0.0.1:8000`).
2. **python3 ≥ 3.9** on PATH (MCP proxy). On Windows, Claude `.mcp.json` `command` should be `python` or `py -3`, not `python3`. Codex installer already writes `sys.executable`.
3. App build with **`POST /api/workflows/run`** (workflow automation P0+).

If a tool returns that the app is not running, tell the user verbatim:

> Launch 360 Hextile, then retry

Do not invent endpoints, do not hang, do not shell-sleep-poll forever without `get_status` / `list_runs`.

## Safety — overrides, never authority

- Send **`workflow_id` + `overrides`** (and optional `output`). Prefer **not** composing a full raw config as authority.
- The app deep-merges and validates. A bad override is a structured **422** — read it, fix the override, retry.
- **List / array merge: REPLACE wholesale.** Overriding `passes[]`, `lora.models[]`, or any array **replaces** the template list; it does **not** append. To “add a LoRA”, include the full desired array (template entries you want to keep + your addition).
- Live runs need a non-empty **`input.path`** after merge (empty path is only OK on dry_run).
- `input.source` is `file` or `render` only.
- Get the user's approval for the exact options before `generate_seed`; a request to make a picture is that approval.
- A lost local file write is recovered with `local_file_write_status` and the original `request_id`. Never mint a new ID or auto-retry `outcome_unknown`.
- Use only the tools you have. Do not invent `start_wizard`, `compile_config`, `upscale_image` or other unlisted tools.

## App-down / upgrade recovery

| Symptom | Meaning | What to tell the user |
|---------|---------|------------------------|
| Error contains “isn't running” / “Launch 360 Hextile” | Backend not up | Launch 360 Hextile, then retry |
| “Upgrade 360 Hextile (needs workflows/run)” | App too old | Update the app to a build with workflow run |
| HTTP 422 with validation detail | Bad overrides / missing input | Fix overrides; re-validate |
| HTTP 402 | License gate | Open Help > License… and follow the access result |
| HTTP 409 on save | Id already exists | New id, or delete only if the user asked |
| “This Shader was made with an older version.” / `unsupported_version` | Old-format Shader or retired address/shape | Use the current format-2 schema and member paths; nothing was saved. An old APP reply asks to update 360 Hextile |
| `shader_library_needs_update` | The Shader library is not updated to 1.4 yet, is updating, or its update stopped; only the user starts, retries or restores it | Tell the user: "Open 360 Hextile and press Start update in the Shader library update window (or Settings > Storage). It takes about 10-20 minutes for 500 Shaders." Never keep a shell, editor or watcher inside the library folder (it makes the update wait). Details: recipes-detail "Migrate all my Shaders" |
| Flagged Shader (`migration_status: "needs_update"`) | Per-Shader conversion was refused; whole-library controls are human actions | Retry that id with `shader_retry_migration` and the current witness; if still flagged, use the read-only rebuild recipe |

The MCP process **stays up** when the app is down. Retry tools after launch — do not restart the agent session unless the user asks.

## What a Workflow is

A **Workflow is a full `.hextile.json` config document** (pipeline / hextile / input / diffusion / prompt / post / …), stored on shelves:

| origin   | Meaning                          |
|----------|----------------------------------|
| `builtin`| Shipped templates (e.g. `quick-scout`) — **immutable** |
| `user`   | User library                     |
| `project`| Project-scoped (needs an active project) |

There is **no** separate workflow-envelope format — only `.hextile.json`. Prefer shelf `workflow_id` + overrides over inventing a full raw document.

## Tools

| Tool | When to use | Mutates? |
|------|-------------|----------|
| `list_palettes` | List builtin, global (My Library), or project palettes; keep the revision and check total against the returned count (limit up to 500) | no |
| `generate_colors` | Generate harmony or evenly spaced mix colors without saving; use save_palettes to keep them | no |
| `save_palettes` | Create or edit 1–500 palettes atomically in global/project with the last revision; send full colors when changing colors | **yes** |
| `move_palettes` | Reorder palettes in one part or exactly one whole group before another group | **yes** |
| `rename_palette_group` | Rename, merge, or ungroup an entire palette group | **yes** |
| `copy_palettes` | Duplicate from builtin/global/project to global/project using destination revision | **yes** |
| `import_palettes` | Import JSON, ASE, GPL or hex by absolute path or text into global/project | **yes** |
| `export_palettes` | Export JSON, ASE, GPL or hex as text or to an absolute path (ASE needs path) | **yes** |
| `delete_palettes` | Destructively remove exact palette ids with current revision | **yes** |
| `list_keyframe_curves` | List built-in and My Library saved Curves ({id, name, scope, key_count, closed}) with recovered/blocked flags | no |
| `get_keyframe_curve` | Read one saved Curve by curve_id (built-in or My Library) | no |
| `save_keyframe_curve` | Upsert one Curve in My Library by id; read it before resending after a lost reply | **yes** |
| `delete_keyframe_curve` | Delete one curve_id from My Library (built-in ids are read-only) | **yes** |
| `call_hextile_api` | Call the configured local native API with GET/POST/PATCH/PUT/DELETE at `/api/...`, or GET `/openapi.json`; optional query/body JSON. Named tools remain preferred. | **yes** |
| `get_capabilities` | Handshake before a session | no |
| `get_config_schema` | Read one workflow config model's JSON schema, or the name index when `model` is omitted. PromptSettings uses the wire field `global`. Not the current file, not `/api/config`, and not `validate_config` | no |
| `list_processors` | Read processor identity and admission metadata. Does not load or unload | no |
| `get_processor_schema` | Read one processor UI schema by `pipeline_id`. Does not validate or unload | no |
| `get_plugin_catalog` | Read plugin metadata, availability, dependencies, and operations. Does not start CREATE or animation and returns no private filesystem paths | no |
| `get_app_preferences` | Read safe app preferences and effective_default_pipeline. Omits output folder, creator profile, EULA, credentials, and filesystem paths | no |
| `update_app_preferences` | Patch one nonempty partial of those safe fields. Null does not clear a field. Privacy toggles change only when explicitly selected. Unknown acknowledgement: reread and do not replay. mcp_enabled false uses the native disconnect | **yes** |
| `get_agent_preferences` | What agents have learned about this user (agent-preferences file), not app settings. Returns {content, revision} and file_invalid when present; no path. Also arrives with `get_live_context(view="focus")` | no |
| `save_agent_preferences` | Replace the whole agent-preferences document with content + base_revision. Save only what the user said or agreed to; on 409 preferences_changed merge into the returned content and save once more; after a lost reply reread first | **yes** |
| `get_storage_summary` | Read disk free and total, default and fallback flags, and class identity. refresh defaults to false. No roots or paths | no |
| `get_cache_buckets` | Read cache bucket identity, display name, size, file count, protection, and total size. No cache directories | no |
| `clear_disposable_cache` | Clear disposable cache through the native clear routes. Protected buckets and live owners stay refused. Listed errors are not success and must not be replayed | **yes** |
| `get_license_status` | Read current activation, tier, access state and source, features, and non-secret access flags. No tier argument and no machine id or license key hint | no |
| `get_live_context` | Studio snapshot (current owner, doc_generation and live export); `view="focus"` gives a compact what's open (workspace, target, document, agent preferences) | no |
| `apply_config_delta` | Live delta on the current open file. Never queues | **yes** |
| `get_guide` | Schema, practices, recipes, website index, tool cards; no name lists guides and cards | no |
| `search_docs` | Search the public docs bundled with this APP version. Hits include URLs; then `read_doc` | no |
| `read_doc` | Read one docs page or section. Long pages return an outline. APP closed: `get_guide(name="website-index")` and https://360hextile.com/llms.txt | no |
| `list_workflows` | Discover templates | no |
| `get_workflow` | Read one template before override or clone | no |
| `describe_image` | Describe an exact local file or render graph node, optionally at a 2:1 panorama crop pose; local vision/GPU keeps native admission and returns text only | **yes** |
| `save_workflow` | Persist a **new** id on user/project | **yes** |
| `delete_workflow` | Remove a user/project workflow | **yes** |
| `validate_config` | Dry-run merge+validate (terraform plan) | no |
| `list_installed_models` | Installed weights — dry-run is Pydantic only | no |
| `get_model_readiness` | Read current model fit, missing components, and install bundles | no |
| `get_model_download_queue` | Read active/queued downloads and exact queue-entry tokens | no |
| `install_model` | Queue one registry model or a fingerprint-bound selected bundle | **yes** |
| `repair_model` | Request server-diagnosed repair of one registry model | **yes** |
| `cancel_model_download` | Request stop of one observed queue admission | **yes** |
| `run_workflow` | Queue a render after overrides | **yes** |
| `get_status` | Poll `run_id` progress / output paths | no |
| `get_gpu_diagnostics` | Read app-owned GPU/VRAM snapshot, its sample age, and known/unknown holders | no |
| `get_seed_memory_advice` | Read separate GPU status and selected 360-LoRA resolution pressure advice | no |
| `get_render_config` | Read producing .hextile.json for a render | no |
| `get_logs` | Fetch failed-run logs | no |
| `list_runs` | Find jobs if you lost `run_id` | no |
| `search_library_prompts` | Search saved render/sequence prompt text; page exact IDs and snippets with `cursor` | no |
| `cancel_run` | Request cancellation of a Render run | **yes** |
| `retry_run` | Retry a crashed/failed run; `vram_recovery=true` explicitly permits guarded idle-holder eviction for that exact render | **yes** |
| `queue_render_pass` | Save a full config snapshot as a queued pass on an existing render (current or all passes); starts nothing | **yes** |
| `list_queued_passes` | Read a render's queued-pass summaries in queue order | no |
| `remove_queued_pass` | Delete one queued pass from a render; no render or file changes | **yes** |
| `list_360_loras` | Discover `path` + `base_model` for seeds | no |
| `generate_seed` | Submit a 360-LoRA job with a caller-supplied UUID | **yes** |
| `get_seed_job` | Read exact seed job progress, original-index results, and errors | no |
| `list_seed_history` | List stored seed batches | no |
| `get_seed_batch` | Read one stored seed batch | no |
| `cancel_seed` | Cancel the named 360-LoRA job, not a render | **yes** |
| `extract_sequence_video` | Extract video frames to a folder (video sequence door) | **yes** |
| `create_video_sequence` | Import a video file as a play-only Sequence that plays the file in place; nothing is extracted or copied | **yes** |
| `make_sequence_working_copy` | Copy a video Sequence (or a frame range, at most 10000 frames) into an editable frame Sequence; returns a job_id | **yes** |
| `get_sequence_working_copy` | Read the working copy job; when completed it returns the new sequence_id | no |
| `cancel_sequence_working_copy` | Cancel a running working copy job | **yes** |
| `create_sequence` | Create a `seq_*` from a folder + full config (not `run_workflow`) | **yes** |
| `start_sequence` | Queue GPU for an existing sequence | **yes** |
| `get_sequence` | Poll `sequence_id` progress / output (not `get_status`) | no |
| `list_sequences` | Find sequences if you lost `sequence_id` | no |
| `list_sequence_frames` | Read one bounded page of sequence frame states and output handles | no |
| `inspect_sequence_upscale` | Inspect a saved sequence for native upscale eligibility | no |
| `upscale_sequence` | Upscale a saved sequence with a caller-owned UUID; recover with `get_sequence_upscale_request` | **yes** |
| `get_sequence_upscale_request` | Recover the original sequence upscale request by its UUID | no |
| `resume_sequence` | Resume the exact accepted sequence run | **yes** |
| `retry_sequence_failed_frames` | Retry failed frames for the exact accepted sequence run | **yes** |
| `rename_sequence` | Rename display metadata only; preserve the saved recipe, files and native render owner | **yes** |
| `set_sequence_lifecycle` | Archive, move to Trash or restore through the native library operation; keeps files | **yes** |
| `set_sequence_tags` | Replace existing tag IDs, including the favorite tag when retained | **yes** |
| `set_sequence_cover` | Set the library card picture from one frame or a time in seconds, or clear it; reply has `cover_rev` | **yes** |
| `get_sequence_tags` | Read selected tags or reconcile an uncertain tag change | no |
| `stop_sequence` | Request active-frame cancellation and cancel queued/pending frames; observe frame/holder drain before another heavy job | **yes** |
| `preflight_batch` | Strict Batch preflight over a frozen workflow + folder/files | **yes** |
| `get_batch_preflight` | Poll preflight until ready/failed/expired; get spec_hash | no |
| `start_batch` | Queue a Batch job from a ready preflight (not run_workflow) | **yes** |
| `list_batches` | List Batch jobs (not list_runs) | no |
| `get_batch` | Poll one Batch job (never pass job_id to get_status) | no |
| `get_batch_items` | Page Batch item attempts | no |
| `pause_batch` | Pause after the current item publishes | **yes** |
| `resume_batch` | Resume a paused Batch job (same frozen recipe) | **yes** |
| `cancel_batch` | Terminal cancel; keep published files (not cancel_run) | **yes** |
| `retry_batch` | Retry failed/interrupted items on the same job | **yes** |
| `import_batch_outputs` | Import published outputs into the Library (no GPU) | **yes** |
| `get_unreal_export_catalog` | Read the Unreal export catalog (empty is valid) | no |
| `preflight_unreal_export` | Advisory Unreal-project preflight (same body as the Export modal) | no |
| `export_to_unreal_project` | Export HDR (+ optional masters) into a paired Unreal project. Requires APP Unreal-project sink and actual M1 state. 300s, one attempt | **yes** |
| `preflight_file_export` | Check exact source revision and proposed ordinary file destinations before export | no |
| `export_render_file` | Export an ordinary render file after native preflight; create-only, 300s, one attempt | **yes** |
| `capture_reframe_shot` | Save a Quick Shot for an explicit render, source node, and camera pose | **yes** |
| `list_reframe_shots` | List saved Quick Shots newest first with a bounded page and continuation cursor | no |
| `read_reframe_shot` | Read one shot's saved pose or bounded JPEG preview | no |
| `look_at_library_items` | See 1-8 renders or sequences: a picture, current name and prompt of each, for naming | no |
| `rename_library_items` | Give up to 50 renders and sequences new display names; returns previous names for undo | **yes** |
| `list_effects` | Every live effect a render's stack can hold, with its values and ranges | no |
| `get_render_effects` | Read a render's effect stack, what cannot be drawn and why | no |
| `edit_render_effects` | Add, remove, reorder, switch off or adjust effects; the open window follows and no pixels change | **yes** |
| `commit_render_effects` | Bake the effects that are on into a new current version | **yes** |
| `look_at_render` | See a render: panorama, around sheet or close views, plus recent versions | no |
| `try_edit` | Try a Spot or Tile fix as drafts; returns before and after pictures | no |
| `finish_edit` | Keep one draft as the current version, discard, or cancel a running edit | no |
| `set_render_version` | Make an earlier version current again (undo a kept edit) | no |
| `preview_template_masks` | See every tile's mask for proposed template_overrides on one sheet, with edge_max and coverage per tile; check before committing tile settings | no |
| `create_reframe_sequence` | Create a Reframe (editable cameras and keys) from one exact render version; same request_id with retry returns the first answer | **yes** |
| `get_reframe_sequence` | Read a Reframe: cameras, keys, range, revision, source_token and limits; continue with cursor | no |
| `edit_reframe_sequence` | Apply 1-64 typed camera and key edits at a known revision; stale revisions are refused with the current one | **yes** |
| `look_at_reframe` | See a camera's moments as pictures plus the moves between keys; panorama and around views; continue with cursor | no |
| `preflight_reframe_render` | Check a Reframe render (frames, size on disk, soft moments) without starting it; returns preflight_id | no |
| `render_reframe` | Render exactly what was preflighted; same request_id with retry returns the first answer | **yes** |
| `get_reframe_render` | Read a Reframe render's progress, finished sequence, or why it stopped | no |
| `cancel_reframe_render` | Stop a Reframe render; a sequence that finished first is returned | **yes** |
| `inspect_sequence_convert` | See what a sequence can be converted to, the controls and what would be written | no |
| `preview_sequence_convert` | See one picture of a conversion before starting it; `show` also sends the settings to the open page | no |
| `convert_sequence` | Convert a sequence (360, dome, cube cross, flat as source) into a new one; the same request_id is never made twice | **yes** |
| `get_sequence_convert_requests` | Follow conversions: many ids, one sequence, or all that run or wait | no |
| `stop_sequence_convert` | Stop conversions that run or wait | **yes** |
| `delete_reframe_shot` | Delete one explicitly confirmed Quick Shot by render and shot id | **yes** |
| `apply_render_offset` | Apply a spherical rotation to an exact saved source node. The agent may choose this on a picture the user asked it to make or finish, and says what it did; otherwise ask first. | **yes** |
| `list_render_offsets` | Inspect a bounded page of committed Offset nodes and reconcile an uncertain write | no |
| `apply_render_mirror` | Bake Spherical Mirror on an exact saved source node. Only when the user asks for this look. | **yes** |
| `list_render_mirrors` | Inspect committed Spherical Mirror nodes and reconcile an uncertain bake | no |
| `apply_render_depinch` | Bake De-Pinch on an exact saved source node. The agent may choose this on a picture the user asked it to make or finish, and says what it did; otherwise ask first. | **yes** |
| `list_render_depinches` | Inspect committed De-Pinch nodes and reconcile an uncertain bake | no |
| `apply_render_mobius_warp` | Bake Möbius Warp on an exact saved source node. Only when the user asks for this look. | **yes** |
| `list_render_mobius_warps` | Inspect committed Möbius Warp nodes and reconcile an uncertain bake | no |
| `apply_render_kaleidoscope` | Bake radial or spherical Kaleidoscope on an exact saved source node. Only when the user asks for this look. | **yes** |
| `list_render_kaleidoscopes` | Inspect committed Kaleidoscope nodes and reconcile an uncertain bake | no |
| `get_layer_draft` | Inspect exact saved HEAD, draft, revision, active layer source pairs and take fingerprints | no |
| `generate_layer` | Start one Generate Layer job on a saved render with stable request_id; no automatic land/commit | **yes** |
| `get_layer_generation` | Poll an exact layer job, including ready or released terminal state | no |
| `cancel_layer_generation` | Request cancellation of one exact layer job; optional `execution_target` defaults to saved; poll until released | **yes** |
| `rematte_layer` | Re-matte or Keep rectangle from a retained RGB token; optional `execution_target` defaults to saved, while `target` selects the recovery take; uncertain acknowledgement is non-replayable | **yes** |
| `land_generated_layer` | Land one exact ready pair into the witnessed v6 draft; no graph commit | **yes** |
| `commit_layer_draft` | Explicitly bake the witnessed draft onto HEAD as a final Layers node | **yes** |
| `preflight_spot_clone` | Inspect exact saved parent/HEAD and available shape, template, or render-local raster fingerprints | no |
| `clone_spot` | Explicit saved clone with stable node id and mask witness; live only through approved prepared Copilot operation | **yes** |
| `get_spot_clone` | Read one exact graph node/digest receipt after an uncertain clone result | no |
| `list_hotkeys` | Read this app's device-local Hotkey profile, revision, and effective bindings | no |
| `inspect_hotkey` | Inspect one Hotkey and optional candidate bindings | no |
| `set_hotkey_bindings` | Replace one complete Hotkey alias list after a fresh read | **yes** |
| `remove_hotkey_binding` | Remove one assigned Hotkey chord | **yes** |
| `restore_hotkey` | Restore one Hotkey to its factory bindings | **yes** |
| `reset_hotkeys` | Clear Hotkey binding overrides; the single-key switch stays | **yes** |
| `get_shader_parameters` | Read displayed declarations in order with values, names, canonical channel addresses, unit generations, ranges, commit and revision | no |
| `shader_edit` | Edit one format-2 Shader package (requires schema 2). Each edit is set, create, reshape, delete or move on one canonical address. Optional origin names the shelf. Send seen for a unit a human has edited. The same request_id returns the recorded result | **yes** |
| `find_shader_media` | Find an image, sequence or video for a Shader input (read-only); returns hits with source, usability, why_not and copy_bytes for video files, or next_cursor | no |
| `register_sequence_folder` | Make a folder of finished pictures a sequence of the open Project, without a model or processing; writes one small file in that folder; returns a ready source for `shader_edit_input` | **yes** |
| `shader_edit_input` | Attach, replace, locate, remove or change the settings, range or time of a Shader input; follow or cancel a video copy; saves itself and returns the next base, inputs rows and reply | **yes** |
| `preflight_shader_sequence` | Check a saved Shader revision, exact rational interval and explicit native output; returns a deterministic sequence ID and the ready `request` for `render_shader_sequence`; may first save automatic input updates | **yes** |
| `inspect_shader_sequence_output` | Inspect one chosen destination using native metadata; retain its identity and fingerprint before explicit Continue | no |
| `render_shader_sequence` | Submit the preflight answer's `request` unchanged once; retain the preflight ID/hash and original key | **yes** |
| `get_shader_sequence` | Read native ownership, run/revision, phases, saved count, cursor, timing and accepted settings; restart counts are last reported until checked | no |
| `control_shader_sequence` | Continue an inspected request, Stop the observed run, resume an admitted job, or control the exact publication attempt; reconcile unknown replies | **yes** |
| `preflight_shader_sequence_export` | Check verified masters and an explicitly chosen existing local folder, PNG, JPG, or EXR, plus an optional `video` MP4 of the exported frames; retain the fingerprint and attempt ID | no |
| `export_shader_sequence` | Publish only that exact preflighted folder intent, then encode its MP4 when `video` was given (status in `folder_export.video_output`); GET the known ID/attempt after an uncertain reply | **yes** |
| `open_shader_workspace` | File-workspace flow (to only read code or parameter help, use `shader_get_asset_state` with `include:["source","parameters"]`). Send shader_id and request_id only. Returns schema 2, the lease, commit, revision and `workspace_path` (`<dir>/workspace`) holding `shader.json`, `scene.json`, presets, timelines and code text; read saved files from the sibling `<dir>/revisions/<NNNNNN>/`, the current saved copy | **yes** |
| `register_shader_update` | File-workspace flow only: register the package digest and save. Never after `shader_edit`. Send schema 2, the lease and seen | **yes** |
| `get_shader_update` | Read the recorded save for one request_id: merge, compile, commit and revision (also resolves lost `shader_edit` and `register_shader_update`) | no |
| `request_shader_doctor` | Start one on-demand GPU Doctor pass for the clean, previewed Builtin, My Library or Project Shader with its actual private captured frame; keep the UUID for polling | **yes** |
| `get_shader_doctor` | Poll the exact Doctor request UUID and witness for bounded diagnostics without source, pixels or overlay mask | no |
| `get_fractal_context` | Read the mounted Fractal workshop: SHA scene revision, registry targets, retained orphans, capabilities, and numeric base/effective values. Not a grant | no |
| `apply_fractal_edits` | One closed batch of at most 32 authoring ops, including exact remove_driver `{op,target}`, with the actual private writer and fresh document witness | **yes** |
| `control_fractal_timeline` | Play, pause, seek, step, or rewind the mounted session clock. Not a saved timeline write | **yes** |
| `open_fractal_scene` | Open one saved scene id. Reopen does not enable interaction | **yes** |
| `save_fractal_scene` | Save the adopted revision, or Save As a caller-known create-only id. Do not post again after ok false or a lost reply | **yes** |
| `get_fractal_request` | Read one caller-known Fractal action. 410 is unknown, not refusal | no |
| `capture_fractal_still` | Capture the exact finished native 360 preview into one known Render/node; export that source separately and retain unknown mint outcomes | **yes** |
| `preflight_fractal_sequence` | Check a saved revision, rational rate, exact range, and 2:1 or Dome geometry before any queue | no |
| `inspect_fractal_sequence_output` | Inspect one chosen destination and retained native Fractal intent without checking frame bytes | no |
| `render_fractal_sequence` | Queue that same deferred native request. A lost reply does not mint a new id | **yes** |
| `get_fractal_sequence` | Read one known sequence id, including after a lost render or export reply | no |
| `control_fractal_sequence` | Stop or resume native work, or cancel, retry, or open the current export attempt | **yes** |
| `preflight_fractal_sequence_export` | Check a separate folder publication and keep its transaction_fingerprint | no |
| `export_fractal_sequence` | Publish only that preflighted folder intent | **yes** |
| `get_local_access_status` | Read MCP connection state; works with MCP OFF and no Studio | no |
| `local_file_stat` | Stat one absolute regular file (`size`, `sha256`, opaque `version`) | no |
| `local_file_read` | Read a bounded chunk (`data` ≤ 32 KiB decoded; complete JSON ≤ 65536 bytes) | no |
| `local_file_write_begin` | Start staged create (`expected_sha256` null) or replace with the current 64-hex SHA-256 | **yes** |
| `local_file_write_append` | Append one ordered Base64 chunk (≤ 64 KiB decoded); identical index/data is idempotent | **yes** |
| `local_file_write_abort` | Abort staging; does not publish the target | **yes** |
| `local_file_write_commit` | Publish staged bytes; create-only, or optimistic expected-SHA check then atomic same-directory publication | **yes** |
| `local_file_write_status` | Reconcile the original `request_id` after a lost reply, revoke, or MCP OFF | no |

### Config, processor, and plugin discovery

`get_config_schema` reads owned workflow config model names, or one model's JSON schema when `model` is set. PromptSettings exposes the wire field `global`. The index is names only. This is not the current config file, not host settings at `/api/config`, and it does not validate or admit work. `validate_config` remains the semantic check.

`list_processors` and `get_processor_schema` read processor metadata and one native UI schema. They do not load, unload, or validate a pipeline.

`get_plugin_catalog` reads plugin metadata, availability, dependencies, and operations. Disabled and unsupported rows stay disabled and unsupported. It does not start CREATE or animation and does not register jobs.

### App preferences, storage, cache, and license

`get_app_preferences` reads the safe preference fields and `effective_default_pipeline`. It omits the output folder, creator profile, EULA, credentials, and filesystem paths.

`update_app_preferences(changes)` sends one nonempty partial object of those safe fields. Null does not clear a field. `error_reporting_enabled` and `telemetry_enabled` change only when the user explicitly selects them. If the acknowledgement is unknown, reread those preferences and do not replay the change. `mcp_enabled` false uses the native switch and its revoke. A disconnected client cannot turn MCP back on.

`get_agent_preferences` and `save_agent_preferences` read and replace the user's agent preferences file (what agents learned about this user; not app settings). Save at once on always, never or from now on and confirm in one line; ask one light optional question when a choice repeats and save only on yes (dont_ask on no). Send the whole document with `base_revision`; on 409 `preferences_changed`, merge your change into the returned content and save once more. There is no `request_id`: after a lost reply, call `get_agent_preferences` to see whether your change landed.

`get_storage_summary` reads disk free and total, default and fallback flags, and class identity. `refresh` defaults to false and keeps the memoized scan. It returns no configured roots or paths.

`get_cache_buckets` reads bucket identity, display name, size, file count, protection, and total size. It omits cache directories.

`clear_disposable_cache` uses the native clear routes. Omit `bucket` to clear every disposable bucket. Protected buckets and live owners stay refused. A completed response that lists errors is the acknowledgement and is not success; do not replay it. If the acknowledgement is unknown, rereading bucket status cannot prove that clear; do not replay it.

`get_license_status` reads the current activation, tier, access state and source, features, and non-secret access flags. It takes no tier argument and omits machine id, machine name, and license key hint.

Online Gallery account and publishing workflows are outside this plugin's MCP interface.

### Trusted local files

Call `get_local_access_status` first. `local_file_stat`, `local_file_read`, and write begin/append/abort/commit require effective trust at APP. `get_local_access_status` and `local_file_write_status` remain usable when MCP is disabled so a caller can inspect authority and the original receipt.

1. `local_file_stat(path)` → `{size, sha256, version}` for an absolute regular file. No symlink following.
2. `local_file_read(path, expected_version, offset, max_bytes, encoding?)` → `{offset, next_offset, eof, encoding, data, version}`. `encoding` is `utf-8` or `base64`. APP may return base64 rather than omit bytes.
3. Create: `local_file_write_begin(request_id, path, mode="create", expected_sha256=null, total_bytes)` then ordered `local_file_write_append(write_id, index, data_base64)`, then `local_file_write_commit(write_id)`. Create-only never overwrites.
4. Replace: begin with `mode="replace"` and the current 64-hex `expected_sha256`. Commit does optimistic expected-SHA stale checking, then atomic same-directory publication, serialized among APP file-service writers. A stale target observed at check is `stale_cas` / conflict, not a partial publish. An outside process can edit after the check and before publication; this is not atomic expected-hash CAS against arbitrary outside editors.
5. `local_file_write_abort(write_id)` abandons staging.
6. Lost commit, revoke, or MCP OFF: `local_file_write_status(request_id)` with the original canonical UUIDv4. Status is `pending`, `committed`, `aborted`, `revoked`, `conflict`, or `outcome_unknown`. Do not mint a new ID or auto-retry `outcome_unknown`.

The proxy forwards only to APP loopback and supplies `X-Hextile-Mcp-Session`. Do not send session, path, or content as private header arguments.

### Selection guide

For saved Shader animation, after `shader_edit` read each outcome and compile,
then reread the saved identity/hashes and Project witness. Format-2 edits use
canonical member paths (`scene.json`, `presets/<id>.json`, `timelines/<id>.json`),
channel addresses (`param/<id>`, `reframe/<id>/<field>`), typed formula refs,
exact fraction times, move witnesses (`born`, `placement`, `before_born`,
`before_placement`) and canonical preset hashes. Timeline and key writes are
timeline gesture edits on `shader_edit`; Standard answers HTTP 402
`feature_not_licensed` and writes nothing, while Pro enables timeline and key
writing. `preflight_shader_sequence` and `render_shader_sequence` take `scope`
(`whole` or `selected`) and optional `timeline_id`, omitting timing when scope
resolves it; see workflow-schema (detail:true), Timelines and keyframes. Require
`get_capabilities.native_render.contract:"native-render/1"`. Preflight and submit
the same exact request/key using `preflight_shader_sequence` →
`render_shader_sequence`, then poll `get_shader_sequence`. Direct PNG/JPG/EXR carries
the explicit `folder_export` destination, format and JPG quality; optional
hundredth supersampling1.00–2.00 keeps final dimensions. Explicit deferred masters
and their separate export tools remain available. Inspect a chosen folder with
`inspect_shader_sequence_output`; matching unfinished work uses
`control_shader_sequence(action="continue")` with the complete original request
and inspection fingerprint. Stop carries the observed run ID; export controls
also carry the observed attempt ID/revision. A stale409 requires fresh status.
After an uncertain reply, reconcile the original known ID/key/hash/run, never a
new mutation. A known-ID404 remains unknown. Report committed saved count and
contiguous cursor separately; checking/replay and last-reported restart counts
are not newly rendered frames. Generic `create_sequence`/`start_sequence` remain
folder upres. See the direct and explicit-deferred examples in `get_guide(name="recipes-detail")`; the output folder must already exist.

1. **Handshake** → `get_capabilities` then `get_live_context` before compose.
2. **Learn** → `get_guide` (`best-practices` then `workflow-schema`).
3. **Discover** → `list_workflows` → pick `origin` + `id`.
4. **Inspect** → `get_workflow` if you need defaults before overriding.
5. **Plan** → `validate_config` with the same overrides you intend to run.
6. **Need a source image from a prompt?** → `list_360_loras`, choose a listed preset, then `get_seed_memory_advice` before approved `generate_seed` with a fresh UUID; poll `get_seed_job` (below).
7. **Run** → `run_workflow` → keep `run_id` → `get_status` until terminal (`completed` / `failed` / `cancelled` / `crashed`). Use `list_runs` if the id is lost.
8. **Save a variant** → `save_workflow` (`user`/`project`, **new** id). Create-only; 409 means pick another id.
9. **Abort** → `cancel_run`.
10. **Many local images, one frozen recipe** → `preflight_batch` → `get_batch_preflight` → `start_batch` (not `run_workflow`, not a Sequence). Poll `get_batch`. Abort with `cancel_batch`.

### GPU diagnosis and retry

Call `get_gpu_diagnostics` for the app's selected device and current status. The NVML card/process sample may be cached: read `accounting.nvml_sampled_at_unix_ms` and `nvml_sample_age_ms`; null means no valid NVML sample. Device use, per-process attribution, Torch/CuPy pools, and registered holder footprints overlap, so do not add them together or claim a workload will fit. WDDM can leave this-app attribution null; a holder's `busy_state=unknown` is not idle. Use a workload-specific estimator where available and keep its result advisory.

`retry_run(run_id)` is an ordinary retry. If the user explicitly requests idle-holder recovery for that failed render, explain that `retry_run(run_id, vram_recovery=true)` may evict idle in-app GPU holders for that exact render, then obtain the host's mutation approval for those exact arguments. Tool arguments such as `approved:true` are never approval. Do not offer process killing or unload-all as a diagnosis action.

### Model readiness and queue actions

Read `get_model_readiness` and `get_model_download_queue` first. Disclose the exact `pipeline_id` / `model_id`, selected bundle members, and current queue state before asking the host for its existing mutation confirmation. `get_model_readiness.overrides` is for exploring fit only; refresh the default catalog without overrides before a bundle install. Fit compares estimated workload needs with total card capacity; use `get_gpu_diagnostics` to explain current free pressure separately.

For `install_model(bundle=true)`, use the selected primary's current default-catalog `selection_fingerprint` as `expected_selection_fingerprint`. The app checks it again at admission and rejects drift with 409. `bundle=false` queues only the named registry identity. `repair_model` names one registry identity; the app diagnoses files itself. Do not pass paths, URLs, or an `approved` flag. For `cancel_model_download`, use the `queue_entry_id` from the exact queued/active row as `expected_queue_entry_id`. A successful cancel response requests a stop; keep reading the queue until it settles. If an action acknowledgement is unknown, read the queue before any repeat. If the app lacks the fingerprint or queue-entry token, do not make the guarded action.

### Generate Layer on a saved render

Get approval for each mutation and keep the exact render, HEAD, draft, composition and revision from `get_layer_draft`. Use `generate_layer(target=saved, mode=generate, request_id=<32 lowercase hex>, ...)`, then poll `get_layer_generation` by that same id until `ready`. Ready is only an artifact; call `land_generated_layer(target=saved, layer_id=<stable pl_ id>, ...)` to insert one atom, then explicitly call `commit_layer_draft(target=saved, ...)` with the fresh revision if a graph node is wanted. Generation does not land, and land does not commit. An open studio-owned draft refuses saved mutation; MCP does not arm or retarget the viewer.

For Re-gen or variation, inspect the active layer's exact bare `asset`, `recipeSource` and `takes_fingerprint`; Re-gen preserves pose and permits at most eight takes. The draft permits at most 64 layers. `rematte_layer` uses the retained `rgb_draft.token` and a server-minted job id; a lost reply is unknown and must not be replayed. If start, land, or commit loses its reply, reconcile by the original request/job/layer/draft ids and exact saved state before any newly approved attempt. A missing RAM job after restart remains unknown, not a reason to invent a new id. `cancel_layer_generation` requests stop; poll for terminal `released` before claiming the GPU job ended. Both job controls default to saved; `execution_target=live` is only for an approved internal Copilot child on the matching armed job, never external MCP. Re-matte's separate `target` remains the witnessed take to replace. External MCP live requests return 403.

### Spot Clone on a saved render

Read `preflight_spot_clone(render_id,parent_id)` and require its exact HEAD and final parent before asking for approval to write. Choose an explicit destination label and source/destination poses; the agent never selects them in the viewer. A shape mask has no fingerprint; a template or raster selector must carry the matching SHA-256 from preflight. `clone_spot(target=saved,...)` uses one stable 12-lowercase-hex `node_id`, no force or path/pixel upload. Read `get_spot_clone` by that same id after a lost response. A missing receipt remains unknown; never mint a new id or claim the graph write was cancelled. Stop prevents new calls but cannot undo an accepted graph node; use normal graph history/Undo for a completed node. External `target=live` is forbidden.

### Device-local Hotkeys

`list_hotkeys` reads the current profile, revision, effective bindings and availability;
`inspect_hotkey` explains one action and optional candidate bindings, conflicts and overlaps.
The app must be open; a mounted render document is not required.
Bindings use `meta_key` for the Meta modifier and `slash` for the slash key.

Start `list_hotkeys` with `{}`. Each page contains at most 20 actions plus `total`
and `next_cursor`; pass that cursor unchanged on the next call until it is null.
Pages share one profile revision. If continuation returns `stale_revision`,
discard the partial listing and restart without a cursor.

Read before every edit and approve the exact action, bindings and returned `revision`.
`set_hotkey_bindings` replaces the complete alias list (`[]` unbinds),
`remove_hotkey_binding` removes one assigned chord, `restore_hotkey` restores one
customized row, and `reset_hotkeys` clears all overrides including inert unknown IDs.
Reset leaves the separate single-key switch unchanged. Conflicts never silently
reassign another action. A stale revision requires a fresh read and new approval.
Only an explicit reset can replace a future-format profile.

If a write returns `hotkeys_outcome_unknown`, its effect is uncertain. Never replay
it automatically: re-read the profile, inspect the actual bindings, and obtain a
new approval only if another mutation is still needed.

## Upres

GPU upres of a still, a folder, or a video → skill `upres` (`/360-hextile:upres` on Claude). Do not invent `upscale_image`. Do not send GPU upres through `hextile-pipe`.

Stills use `run_workflow` with builtin `upres-still`. Folders and video use that skill's sequence door (`run_workflow` cannot create a `seq_*`). Recipes E (still) and F (folder/video) live in `get_guide` `recipes`.

## Seed → run (two-step)

`InputSource` is `file` | `render` only. Generative producers are **not** render-time sources.

1. `list_360_loras` → pick `path`, `base_model`, and an exact listed `resolution_presets` width/height (`sdxl` | `sd15` | `flux_schnell` | `qwen_image`).
2. `get_seed_memory_advice(lora_path, width, height, cpu_offload?)` → read its separate GPU snapshot and APP risk estimate. High/unknown risk never auto-selects CPU offload or low-VRAM override; the APP revalidates at admission.
3. Obtain host mutation approval for the exact options; allocate a UUID, then `generate_seed(request_id, prompt, lora_path, base_model, n?, width?, height?, resolution_preset?, cpu_offload?, allow_low_vram?)` → short acknowledgement with `job_id`. A supplied preset is the listed `widthxheight` string matching the supplied dimensions; omit options to retain APP defaults.
4. Poll `get_seed_job(job_id)` until terminal. Read `completed_variations` by each entry's original `index` (which may have gaps); choose the requested index and its absolute path. A missing index is unavailable, even if another variation succeeded.
5. `run_workflow` with overrides:

```json
{
  "input": {
    "path": "/absolute/path/from/completed_variations[index=i]",
    "source": "file"
  }
}
```

Never write retired source types (`pattern`, `360_lora`, …) into render-time `input.source`.

`generate_seed` submits to **`POST /api/360-lora/jobs`**. Keep the UUID and exact request body until the job is resolved. If its acknowledgement is uncertain, call `get_seed_job` with that UUID. A 404 while submission is outstanding is provisional: replay the same UUID and body or report unknown; never mint another ID automatically. `get_seed_job` exposes progress, original-index paths and seeds, and typed terminal errors. `completed`, `partial`, `cancelled`, `failed`, and `interrupted` are terminal; only `completed` means every requested variation succeeded. Historical `list_seed_history` / `get_seed_batch` read stored batches.

`cancel_seed(job_id)` targets only that exact seed job. Undo of a live apply is studio `loadConfig`, not this tool. A finished render does not itself acknowledge a live edit; use the exact native edit receipt.

## Suggested happy path

```
get_capabilities
→ get_live_context
→ get_guide(name="best-practices")
→ list_workflows
→ get_workflow(origin="builtin", id="quick-scout")
→ validate_config(workflow_id="quick-scout", overrides={...})  # quick-scout needs overrides.input.path (an existing image) or a generate_seed result
→ run_workflow(workflow_id="quick-scout", overrides={...})
→ get_status(run_id=...)  # poll until terminal
```

Prompt-only world (when a 360-LoRA is available):

```
list_360_loras → generate_seed(request_id=<UUID>, ...) → get_seed_job(job_id)
→ pick completed_variations entry with index=0 when available
→ run_workflow(..., overrides={ input: { path, source: "file" }, prompt: {...} })
→ get_status
```

## curl fallback (no MCP)

If the MCP server cannot start (no python3), agents may use HTTP directly:

```bash
# Catalog
curl -s http://127.0.0.1:8000/api/workflows
curl -s http://127.0.0.1:8000/api/workflows/capabilities

# One template
curl -s http://127.0.0.1:8000/api/workflows/builtin/quick-scout

# Validate (dry_run)
curl -s -X POST http://127.0.0.1:8000/api/workflows/run \
  -H 'Content-Type: application/json' \
  -d '{"workflow_id":"quick-scout","origin":"builtin","dry_run":true,"overrides":{}}'

# Run
curl -s -X POST http://127.0.0.1:8000/api/workflows/run \
  -H 'Content-Type: application/json' \
  -d '{"workflow_id":"quick-scout","origin":"builtin","dry_run":false,"overrides":{"input":{"path":"/abs/seed.png","source":"file"}}}'

# Status / list / cancel
curl -s http://127.0.0.1:8000/api/renders/<run_id>
curl -s 'http://127.0.0.1:8000/api/renders/?lifecycle_status=active'
curl -s -X POST http://127.0.0.1:8000/api/renders/<run_id>/stop

# Persist (user shelf, create-only)
curl -s -X POST http://127.0.0.1:8000/api/workflows/user \
  -H 'Content-Type: application/json' \
  -d '{"id":"my-scout","document":{}}'

# Seed (360-LoRA)
curl -s http://127.0.0.1:8000/api/360-lora/loras
curl -s -X POST http://127.0.0.1:8000/api/360-lora/jobs \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"00000000-0000-4000-8000-000000000001","prompt":"...","lora_path":"...","base_model":"sdxl","num_variations":4}'
curl -s http://127.0.0.1:8000/api/360-lora/jobs/00000000-0000-4000-8000-000000000001
```

## Not in this plugin

`start_wizard`, `compile_config`, `upscale_image`, `list_worlds`, `list_presets`, run-ledger resume, in-place workflow UPDATE, Pattern generate, and whole-library Shader migration Start/Retry/Restore (human actions in the update prompt or Settings > Storage; only per-Shader `shader_retry_migration` is an MCP tool). Do not invent those tools. Batch is the eleven `*_batch*` tools above — not `run_workflow` per file, not a Sequence, not `/api/batch-convert`. Never put a Batch job id into `get_status` / `cancel_run`.

## Min app version

Requires 360 Hextile with **workflow automation P0** (`POST /api/workflows/run` + dry_run). Plugin package version: see `.claude-plugin/plugin.json`.
