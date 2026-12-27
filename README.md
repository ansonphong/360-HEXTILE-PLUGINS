# 🌐 360 Hextile — agent marketplace

Agent tools for **360 artists**. Add the marketplace once. Install one plugin. Start working.

| | |
|:--|:--|
| **Marketplace** | `360-hextile` |
| **Plugin** | `360-hextile` (Claude / Codex id `360-hextile@360-hextile`) |
| **GitHub** | [ansonphong/360-HEXTILE-PLUGINS](https://github.com/ansonphong/360-HEXTILE-PLUGINS) |
| **On disk** | `D:\Projects\360-HEXTILE\360-HEXTILE-PLUGINS` |

This repository is both the marketplace and the plugin source. The one plugin lives in [`plugins/360-hextile/`](plugins/360-hextile/). It ships everything:

- the `hextile` MCP proxy for the running 360 Hextile app;
- the Workflow, Shader, Fractal and upres skills;
- the Hextile Pipe studio matte CLIs (knockout, cutout, recolor PNG/SVG, despeckle, trim);
- the Illustrator export script and the Photoshop design notes.

All three host catalogs point at that same directory in this repository. There are no submodules, cross-repository SHA pins or sync scripts.

The former repositories `ansonphong/360-hextile-agent` and `ansonphong/hextile-pipe` are retired, along with their `hextile-agent` marketplace and the separate `hextile-pipe` plugin. Their complete histories are preserved here as annotated tags:

- `provenance/360-hextile-agent/master`
- `provenance/hextile-pipe/master`
- `provenance/hextile-pipe/catalog-trim`

---

## Install

### Connect without the plugin (360 Hextile 1.4.0 and later)

360 Hextile 1.4.0 and later is its own MCP server. No plugin, Git or Python is needed.

Claude Code:

```bash
claude mcp add --scope user hextile "--" "C:\Program Files\360 Hextile\360Hextile-backend.exe" --mcp-stdio
```

Codex:

```bash
codex mcp add hextile "--" "C:\Program Files\360 Hextile\360Hextile-backend.exe" --mcp-stdio
```

Grok:

```bash
grok mcp add hextile "--" "C:\Program Files\360 Hextile\360Hextile-backend.exe" --mcp-stdio
```

Antigravity:

```bash
agy mcp add hextile "--" "C:\Program Files\360 Hextile\360Hextile-backend.exe" --mcp-stdio
```

From WSL the same executable is `/mnt/c/Program Files/360 Hextile/360Hextile-backend.exe`.

Find the command with your real install path in the app's plug menu, top right.

Keep one `hextile` registration. Remove this one before installing the plugin, or the other way round: `claude mcp remove hextile`.

### First steps after connecting

Open 360 Hextile, turn on **Enable MCP** under the plug button, top right, and start a new session in your agent. Then say "Hi, what can you do?" for a short welcome that fits what you have open, or just ask for what you want:

- "Make me a quiet flooded forest at dusk to look around in."
- "Look at the render I have open and fix the weakest place."
- "Add a slider to this Shader for how fast the clouds move."

The welcome and the starters below come with the app version that includes them; with an older app, just ask for what you want.

The server also offers ready-made starters (MCP prompts): `welcome`, `make-a-360`, `explore-styles`, `finish-a-render`, `make-a-series`, `build-a-shader` and `help-with-this`. In Claude Code, type `/` and look for `/hextile:welcome (MCP)` and the others. Not every agent shows MCP prompts; where yours does not, saying the same thing in your own words works just as well.

### Install the optional plugin

The plugin adds the Workflow, Shader, Fractal and upres skills and the Hextile Pipe studio matte tools. Its MCP entry starts `mcp/launch.py`, which hands over to the app's own server when the app has written `%APPDATA%\360-hextile\agent-launch.json`; for apps older than 1.4.0 it runs a frozen 0.6.31 copy.

Add **one** marketplace source, then install the plugin. Adding the marketplace does not install it.

Use the **GitHub** source. Do not also add the local disk path: two sources with the same name make `360-hextile` ambiguous.

<details open>
<summary><strong>Claude Code</strong></summary>

```text
/plugin marketplace add ansonphong/360-HEXTILE-PLUGINS
/plugin install 360-hextile@360-hextile
```

Then:

```text
/360-hextile:hextile-pipe doctor
```

Claude install id is **`360-hextile@360-hextile`**. Never `hextile@360-hextile`.

</details>

<details open>
<summary><strong>Grok</strong></summary>

```text
grok plugin marketplace add ansonphong/360-HEXTILE-PLUGINS
grok plugin install 360-hextile --trust
grok plugin enable 360-hextile
```

Reload (`r` in `/plugins`) or start a new session.

The Grok install name is **`360-hextile`**. Not `hextile`, `hextile-agent` or `hextile-pipe`. Not `360-hextile@ansonphong/360-HEXTILE-PLUGINS`: `@` on `grok plugin install` is a git ref, not a marketplace pin. Trusted MCP needs `--trust`.

Studio disk clone (only if you did **not** add the GitHub source):

```text
grok plugin marketplace add D:\Projects\360-HEXTILE\360-HEXTILE-PLUGINS
```

</details>

<details open>
<summary><strong>Antigravity</strong></summary>

```text
agy plugin install https://github.com/ansonphong/360-HEXTILE-PLUGINS/tree/master/plugins/360-hextile
```

Start a new `agy` session afterwards; the `hextile` MCP server and all skills are loaded. `agy` converts the Claude manifest on install, so there is no separate marketplace step. Re-run the same command to update.

</details>

<details open>
<summary><strong>Codex</strong></summary>

```text
codex plugin marketplace add ansonphong/360-HEXTILE-PLUGINS
codex plugin add 360-hextile@360-hextile
```

Use a current Codex CLI with `codex plugin` support. The plugin includes all skills and the bundled `hextile` stdio MCP proxy; no separate clone or installer is required. Git and Python 3.9 or newer are prerequisites, and `python3` must be available to the agent. Start a new Codex session after installation and check `/mcp` for `hextile`. Keep 360 Hextile open on the same computer at `127.0.0.1:8000`.

Local checkout: `codex plugin marketplace add D:\Projects\360-HEXTILE\360-HEXTILE-PLUGINS`.

</details>

### Upgrading from the old split installs

Earlier installs used a separate `hextile-pipe` plugin and/or the standalone `hextile-agent` marketplace (`360-hextile@hextile-agent`). Remove those, keep or re-add the `360-hextile` marketplace from this repository, and install `360-hextile`.

| Host | Steps |
|:-----|:------|
| Claude | `/plugin uninstall hextile-pipe@360-hextile`; `/plugin uninstall 360-hextile@hextile-agent`; `/plugin marketplace remove hextile-agent`; `/plugin marketplace update 360-hextile`; `/plugin install 360-hextile@360-hextile` (or `/plugin update`) |
| Grok | `grok plugin uninstall hextile-pipe`; remove any `hextile-agent` source; `grok plugin marketplace update`; `grok plugin update 360-hextile` (or install it) |
| Codex | `codex plugin remove hextile-pipe@360-hextile`; `codex plugin remove 360-hextile@hextile-agent`; `codex plugin marketplace remove hextile-agent`; `codex plugin marketplace upgrade 360-hextile`; `codex plugin add 360-hextile@360-hextile` |

Skip any step for something you never installed. Start a new host session afterwards.

---

## What's in the plugin

| Area | Skills (Claude: `/360-hextile:<skill>`) | Where |
|:-----|:----------------------------------------|:------|
| Workflow automation hub | `360-hextile` | `skills/360-hextile/`, MCP `mcp/` |
| Shader authoring | `shader` | `skills/shader/` |
| Fractal Workshop | `fractal` | `skills/fractal/` |
| GPU upres | `upres` | `skills/upres/` |
| Studio matte (Pipe) | `hextile-pipe` (hub + doctor), `hextile-knockout`, `hextile-cutout`, `hextile-recolor-png`, `hextile-recolor-svg`, `hextile-despeckle`, `hextile-trim` | `pipe/`, `skills/hextile-*/` |
| Adobe helpers | — (manual run) | `pipe/illustrator/`, `pipe/photoshop/` |

`360-hextile` talks to a local 360 Hextile instance through `local-endpoint.json` (default `127.0.0.1:8000`). Open the app first. If the app is down, tools return a clean error; the MCP process stays up. `get_guide` works without the app. Details: [plugin README](plugins/360-hextile/README.md), [Pipe README](plugins/360-hextile/pipe/README.md).

---

## All tools

### `hextile` MCP server — 248 tools

Every tool the bundled `hextile` MCP proxy lists, grouped by area. Each one forwards to the running 360 Hextile app on `127.0.0.1:8000`, except `get_guide`, which reads the bundled guides. Full argument schemas come from the host's `tools/list`.

<details>
<summary><strong>Workflows and renders</strong> (20)</summary>

| Tool | What it does |
|:--|:--|
| `list_workflows` | List workflow templates on all shelves (builtin / user / project). |
| `get_workflow` | Read one workflow template before overriding fields. |
| `get_capabilities` | Handshake: GET /api/workflows/capabilities (workflow_api_version + features). |
| `describe_image` | Describe one exact local image or equirectangular crop using APP's local vision. |
| `get_live_context` | Read-only studio snapshot (K1). |
| `apply_config_delta` | Apply a live delta to the exact current studio document while MCP is enabled. |
| `save_workflow` | Create-only persist of a .hextile.json document on the user or project shelf. |
| `delete_workflow` | Delete a user or project workflow. |
| `run_workflow` | Merge overrides into a workflow, validate, and queue a render. |
| `validate_config` | Terraform-plan: merge + validate without queueing (dry_run: true). |
| `get_status` | Poll render/job status by run_id from run_workflow. |
| `get_render_config` | Read the producing .hextile.json for a render (GET /api/renders/{id}/config). |
| `get_logs` | Fetch failed-run logs (GET /api/renders/{id}/logs). |
| `list_runs` | List library renders (monitor without a stored run_id). |
| `search_library_prompts` | Search saved global and tile prompts in render and sequence library rows. |
| `cancel_run` | Stop a running render (status → cancelled). |
| `retry_run` | Retry a crashed/failed render (POST /api/renders/{id}/retry). |
| `queue_render_pass` | Save a full config snapshot as a queued pass on an existing render. |
| `list_queued_passes` | Read a render's queued-pass summaries. |
| `remove_queued_pass` | Delete one queued pass from a render. |

</details>

<details>
<summary><strong>360-LoRA seeds</strong> (6)</summary>

| Tool | What it does |
|:--|:--|
| `generate_seed` | Submit one 360-LoRA seed job with a caller-supplied UUID. |
| `get_seed_job` | Read one exact 360-LoRA job (GET /api/360-lora/jobs/{job_id}). |
| `list_seed_history` | List stored 360-LoRA seed batches (GET /api/360-lora/history). |
| `get_seed_batch` | Read one stored 360-LoRA seed batch (GET /api/360-lora/history/{batch_id}). |
| `cancel_seed` | Cancel only the named 360-LoRA job (POST /api/360-lora/jobs/{job_id}/cancel). |
| `list_360_loras` | List installed/known 360-LoRAs. |

</details>

<details>
<summary><strong>Models</strong> (6)</summary>

| Tool | What it does |
|:--|:--|
| `list_installed_models` | List installed weights for a pipeline (GET /api/models/{pipeline_id}?installed_only=true). pipeline_id is required. |
| `get_model_readiness` | Read current model fit, availability, and install bundle from the app. |
| `get_model_download_queue` | Read the app's active and queued model downloads, including queue_entry_id for exact cancellation. |
| `install_model` | Queue one registry model, or its current default-catalog selected bundle. |
| `repair_model` | Ask the app to diagnose and queue repair for one registry model. |
| `cancel_model_download` | Request cancellation of only the observed queue admission. |

</details>

<details>
<summary><strong>Shader</strong> (63)</summary>

| Tool | What it does |
|:--|:--|
| `get_shader_parameters` | Read exposed controls on the mounted Shader without including source. |
| `shader_edit` | Edit one Shader package. Each edit is set, create, reshape or delete on one address. Optional origin names the shelf. Send seen for a unit a human has edited. |
| `find_shader_media` | Find an image, sequence or video for a Shader input; read-only, returns hits with source, why_not and copy_bytes for video files. |
| `register_sequence_folder` | Make a folder of finished pictures a sequence of the open Project, without a model or processing; writes one small file there and returns a ready source. |
| `shader_edit_input` | Attach, replace, locate, remove or change the settings, range or time of a Shader input; follow or cancel a video copy; saves itself and returns the next base. |
| `preflight_shader_sequence` | Check a saved Shader revision and exact rational native interval without queuing; may fill saved hashes, witness and key and return the ready `request`; may first save automatic input updates. |
| `inspect_shader_sequence_output` | Inspect one selected Shader destination with metadata only. |
| `render_shader_sequence` | Queue only the preflight answer's `request` unchanged, with its idempotency_key and confirmed revision. |
| `get_shader_sequence` | Read a source-free and path-free Shader sequence status by the caller-known ID, including soundtrack companions. |
| `control_shader_sequence` | Stop the observed run_id, resume an admitted native job, or Continue the exact inspected request and fingerprint. retry_companions rewrites only the soundtrack files from the frozen Audio. |
| `preflight_shader_sequence_export` | Check verified native masters and an explicitly chosen existing local destination folder. |
| `export_shader_sequence` | Publish only the exact preflighted folder intent using its transaction_fingerprint. |
| `open_shader_workspace` | Open one Shader workspace with shader_id and request_id only. Returns the lease, commit and revision. |
| `register_shader_update` | Register the package digest and save. Read merge. Watch compile. |
| `get_shader_update` | Read the recorded save for one request id: merge, compile, commit and revision. |
| `request_shader_doctor` | Request one GPU Doctor pass for the clean, currently previewed Shader in the mounted Workshop. |
| `get_shader_doctor` | Poll one exact Shader Doctor request receipt. |
| `shader_list_assets` | List bounded saved, draft and incomplete Shader metadata in the current library. |
| `shader_retry_migration` | Retry one flagged Shader with the native Try again operation using its shader_id and current project_context_witness. |
| `shader_get_asset_state` | Read a bounded current Shader identity and saved base under the active lease, including input rows with their state, actions and reason. |
| `shader_request_preview` | Request shader-export-preview/2 at the selected full dimensions and supersampling; studio_surface_id is optional. |
| `shader_capture_sequence_input` | Freeze camera pose and persistent toggles from the current completed Shader frame for offline sequences; no GPU work or private input bytes. |
| `shader_get_preview` | Read actual full-resolution dimensions, selected supersampling, exact sample and native progress by original request ID. |
| `shader_release_preview` | Cancel/release this original inspector, including a queued capture or resource freeze, without starting new work. |
| `shader_preflight_still_export` | Preflight one native PNG/JPG raster, PNG master, linear EXR, or Dome profile; no GPU start, studio_surface_id optional. |
| `shader_export_still` | Start the exact preflighted native still job once; studio_surface_id optional. |
| `shader_get_output_job` | Read a native still job by original UUID and Project witness without starting GPU work. |
| `shader_stop_output_job` | Signal Stop for an existing exact native still job only. |
| `shader_export_bundle` | Publish an accepted saved .hexshader Bundle with exact Looks and provenance at an optional absolute output_path or the host output default. |
| `shader_export_to_project` | Copy the exact accepted saved Shader, Looks, resources, credits and originals to the separately selected existing Project. |
| `shader_get_history` | Read bounded retained Shader revision or checkpoint metadata; a stale cursor requires restart. |
| `shader_get_presets` | Read bounded saved Look identities without source or pixel data. |
| `shader_save_preset` | Save the exact durable Shader values and authored state as a named Look; optional replacement binds the old Look envelope. |
| `shader_apply_preset` | Apply one exact compatible saved Look through the native writer; source formula changes require their separate policy. |
| `shader_rename_preset` | Rename one saved Look with its exact envelope hash. |
| `shader_delete_preset` | Remove one exact saved Look while retaining historical revision pins. |
| `shader_checkpoint` | Save, rename or remove one exact checkpoint name through the bound native history action. |
| `shader_restore_revision` | Restore one exact retained revision or checkpoint as the next revision; an uncertain result requires original request ID recovery. |
| `shader_copy_revision` | Save an independent copy of one exact retained revision or checkpoint, preserving credits, Looks and resources. |
| `shader_history_retention` | Preview or compact Shader history. Compact deletes unpinned revision folders and is not recoverable. |
| `shader_get_project_conventions` | Read bounded Project Shader convention profiles and digest. |
| `shader_stage_resource` | Retired. Changes nothing; answers with the `shader_edit_input` call to send instead. |
| `shader_set_resource` | Retired. Changes nothing; answers with the `shader_edit_input` call to send instead. |
| `shader_get_library_organization` | Read the active Project or My Library folder revision and bounded folder membership for exact moves and remove confirmation. |
| `shader_organize_library` | Create, rename, remove or move Shader folders/items, including one atomic move-many and native Undo. |
| `shader_set_tags` | Assign or remove one existing personal Tag for one exact Shader through the native tag registry. |
| `shader_set_project_conventions` | Replace Project convention profiles through the fixed native document writer with exact expected digest and Project witness. |
| `shader_rename_asset` | Rename one saved Shader with an exact base, owner and request ID. |
| `shader_change_id` | Change a My Library Shader's ID and folder name with an exact base and request ID. |
| `shader_delete_asset` | Delete one exact saved Shader. |
| `shader_get_operation` | Read one original Shader operation outcome by exact request ID and asset, creation, library, Project, or output scope without starting work. |
| `shader_get_credits` | Read paged saved Credits and Sources for the current Shader identity without including source. |
| `shader_propose_credits` | Freeze a credits-only pending review intent; recover uncertain outcomes by request ID. |
| `shader_research_sources` | Fetch only one supplied public HTTP(S) source URL and up to four supplied links locally with bounded text. |
| `shader_open_asset` | Open one saved Shader only while the current mounted draft is clean and settled. |
| `shader_save_as` | Save a copy of the current mounted RAM Shader through its native library writer, preserving Looks, credits and resources. |
| `shader_create_asset` | Create a saved Shader from hx_starter or paste exact supplied UTF-8 source as an inert original while MCP is connected. |
| `shader_fork_asset` | Fork the exact saved source Shader and retain its credits, Looks, resources and history pins. |
| `shader_duplicate_asset` | Duplicate one exact saved Shader into My Library or the active Project. |
| `shader_import_bundle` | Import an absolute .hexshader file through the native importer. |
| `shader_set_capture` | Set a live uint32 seed or the complete authored capture defaults on the exact mounted Shader. |
| `shader_control_clock` | Deliver play, pause or seek to the mounted v2 Shader Workshop. Seek takes time in seconds; this does not save. |
| `shader_step_frame` | Deliver one forward or backward frame step to the mounted v2 Shader Workshop; this does not save. |

</details>

<details>
<summary><strong>Shader Audio</strong> (9)</summary>

| Tool | What it does |
|:--|:--|
| `shader_get_audio` | Read a saved Shader's source-free Audio tracks, signals or a four-signal set suggestion, with the owner witness. |
| `shader_edit_audio` | Apply one closed Audio edit (attach, set, replace or remove a track; create, edit or remove a signal; create a set); it saves itself. |
| `audio_prepare_resource` | Import one local audio, MIDI, CSV or Audacity label file, or re-admit a retained resource. |
| `audio_prepare_analysis` | Start or join the whole-file analysis a spectrum preview reads. |
| `audio_prepare_signal` | Prepare one immutable signal curve; it starts the analysis itself. |
| `audio_get_preparation` | Read one preparation receipt by receipt or original request ID; pass wait_s 25 while pending. |
| `audio_release_preparation` | Release one preparation demand; shared work continues for other demands. |
| `audio_read_preview` | Read at most 128 waveform or data points, or one cached spectrum row, from a ready receipt. |
| `audio_read_signal` | Read a ready signal curve at one exact time or in a window of at most 128 samples. |

</details>

<details>
<summary><strong>Fractal</strong> (14)</summary>

| Tool | What it does |
|:--|:--|
| `get_fractal_context` | Read the mounted Fractal workshop. |
| `apply_fractal_edits` | Submit one closed Fractal authoring batch through the actual current native writer. |
| `control_fractal_timeline` | Play, pause, seek, step, or rewind the mounted Fractal session clock. |
| `open_fractal_scene` | Open one saved Fractal scene id on the mounted workshop. |
| `save_fractal_scene` | Save the acknowledged scene or Save As a caller-known create-only scene id. mode save requires the adopted scene_revision. mode save_as omits scene_revision. |
| `get_fractal_request` | Read one Fractal action by its caller-known client_request_id. |
| `capture_fractal_still` | Mint exactly the last acknowledged finished 360 Fractal preview through the mounted private writer. |
| `preflight_fractal_sequence` | Check one saved Fractal scene revision, rational frame rate, exact range, and native output without queueing. |
| `inspect_fractal_sequence_output` | Inspect one selected Fractal destination with metadata only. |
| `render_fractal_sequence` | Queue the exact saved Fractal sequence request already checked, using the same idempotency_key. |
| `get_fractal_sequence` | Read one known Fractal sequence id. |
| `control_fractal_sequence` | Stop the observed run_id, resume an admitted native job, or Continue the exact inspected request. cancel_export, retry_export, and open_folder require the observed … |
| `preflight_fractal_sequence_export` | Check verified native Fractal masters and an existing local folder for a separate publication. |
| `export_fractal_sequence` | Publish only the preflighted folder intent with its transaction_fingerprint. |

</details>

<details>
<summary><strong>Sequences and upres</strong> (20)</summary>

| Tool | What it does |
|:--|:--|
| `extract_sequence_video` | Extract video frames to a folder (POST /api/sequences/extract-video). |
| `create_video_sequence` | Import a video as a play-only Sequence (POST /api/sequences/create-video). |
| `make_sequence_working_copy` | Copy a video Sequence into an editable frame Sequence, max 10000 frames (POST /api/sequences/{id}/working-copy). |
| `get_sequence_working_copy` | Read a working copy job (GET /api/sequences/working-copy/{job_id}). |
| `cancel_sequence_working_copy` | Cancel a working copy job (POST /api/sequences/working-copy/{job_id}/cancel). |
| `create_sequence` | Create a seq_* from a folder of stills (POST /api/sequences/create). config is a full HextileConfig (clone get_workflow upres-still; never a partial). run_workflow … |
| `start_sequence` | Start GPU processing of an existing sequence (POST /api/sequences/{sequence_id}/start). |
| `get_sequence` | Poll bounded sequence status by sequence_id (GET /api/sequences/{id}?include_frames=false). |
| `list_sequences` | List sequences (monitor without a stored sequence_id). |
| `list_sequence_frames` | Read one bounded page of sequence frame states and output handles. |
| `inspect_sequence_upscale` | Inspect a saved sequence for native upscale eligibility. |
| `upscale_sequence` | Upscale a saved sequence with a caller-owned UUID. |
| `get_sequence_upscale_request` | Recover the original sequence upscale request by its UUID. |
| `resume_sequence` | Resume the exact accepted sequence run. |
| `retry_sequence_failed_frames` | Retry failed frames for the exact accepted sequence run. |
| `stop_sequence` | Stop a running sequence (POST /api/sequences/{id}/stop). |
| `rename_sequence` | Rename only a sequence's display metadata; preserve frozen recipes, paths and render ownership. |
| `set_sequence_lifecycle` | Archive, move to Trash or restore the named sequence via the native library operation. |
| `set_sequence_tags` | Replace the named sequence's tag selection with existing tag IDs. |
| `set_sequence_cover` | Set the Sequence library card picture from one frame or a time in seconds, or clear it back to the automatic picture. |
| `get_sequence_tags` | Read the named sequence's selected tags and recover an uncertain set_sequence_tags reply. |

</details>

<details>
<summary><strong>Batches</strong> (11)</summary>

| Tool | What it does |
|:--|:--|
| `preflight_batch` | Create a Batch preflight (POST /api/batch-workflows/preflight). |
| `get_batch_preflight` | Poll GET /api/batch-workflows/preflights/{id} until scanning ends (ready\|failed\|expired). |
| `start_batch` | Queue a Batch job from a ready preflight (POST /api/batch-workflows). |
| `list_batches` | List Batch jobs (GET /api/batch-workflows). |
| `get_batch` | Read one Batch job (GET /api/batch-workflows/{job_id}). |
| `get_batch_items` | Page Batch item attempts (GET /api/batch-workflows/{job_id}/items). |
| `pause_batch` | Durably request pause (POST /api/batch-workflows/{job_id}/pause). |
| `resume_batch` | Resume a paused Batch job (POST /api/batch-workflows/{job_id}/resume). |
| `cancel_batch` | Cancel a Batch job (POST /api/batch-workflows/{job_id}/cancel). |
| `retry_batch` | Retry failed/interrupted items (POST /api/batch-workflows/{job_id}/retry-failed). |
| `import_batch_outputs` | Import published Batch outputs into the Library (POST /api/batch-workflows/{job_id}/import). |

</details>

<details>
<summary><strong>Layers and spot clone</strong> (10)</summary>

| Tool | What it does |
|:--|:--|
| `get_layer_draft` | Inspect the exact saved render HEAD and v6 Layers draft before any generation or land. |
| `generate_layer` | Start one Generate Layer job. |
| `get_layer_generation` | Read one exact Generate Layer job by id until terminal. |
| `cancel_layer_generation` | Request cancellation of one exact Generate Layer job. |
| `rematte_layer` | Re-matte an exact retained RGB draft, or Keep rectangle with alpha.mode=opaque. |
| `land_generated_layer` | Land one ready job pair into an exact v6 draft; no commit. |
| `commit_layer_draft` | Explicitly bake the exact saved v6 draft onto current HEAD as a final op:layers node. |
| `preflight_spot_clone` | Read-only Spot Clone readiness for an exact saved render parent. |
| `clone_spot` | After explicit approval, clone one saved render from a witnessed parent and mask, or commit only an already prepared live Spot Clone through the private Copilot ticket. |
| `get_spot_clone` | Read the stored receipt for one exact Spot Clone node after an unknown reply. |

</details>

<details>
<summary><strong>Export</strong> (17)</summary>

| Tool | What it does |
|:--|:--|
| `get_unreal_export_catalog` | Read the Unreal export catalog (GET /api/renders/unreal-export/catalog). |
| `preflight_unreal_export` | Advisory Unreal-project preflight. |
| `export_to_unreal_project` | Export one render into a paired Unreal project via POST /api/renders/{id}/export. |
| `preflight_file_export` | Read-only check of an exact graph-node export into a selected folder. |
| `export_render_file` | Create-only ordinary render export. |
| `capture_reframe_shot` | Save one Quick Shot with the specified source node and camera pose. |
| `list_reframe_shots` | List saved shots for a render with a bounded page and continuation cursor. |
| `read_reframe_shot` | Read a saved shot's camera pose or bounded JPEG preview. |
| `look_at_library_items` | See 1-8 renders or sequences with their names and prompts, for naming. |
| `rename_library_items` | Rename up to 50 renders and sequences; returns previous names for undo. |
| `list_effects` | List every live effect with its values and ranges. |
| `get_render_effects` | Read a render's effect stack and what cannot be drawn. |
| `edit_render_effects` | Add, remove, reorder, switch off or adjust effects without changing pixels. |
| `commit_render_effects` | Bake the effects that are on into a new current version. |
| `look_at_render` | Look at a render as pictures: panorama, around sheet or close views, plus recent versions. |
| `try_edit` | Try a Spot or Tile fix as drafts and get before and after pictures. |
| `finish_edit` | Keep, discard or cancel a try_edit. |
| `set_render_version` | Make an earlier finished version current again. |
| `preview_template_masks` | See every tile's mask for proposed tile settings on one sheet, with edge and coverage numbers. |
| `delete_reframe_shot` | Delete one explicitly confirmed saved shot. |
| `apply_render_offset` | Apply a spherical rotation to an exact saved source node after approval. |
| `list_render_offsets` | Inspect a bounded page of committed render Offset nodes. |
| `apply_render_mirror` | Bake Spherical Mirror on an exact saved source node after approval. |
| `list_render_mirrors` | Inspect a bounded page of committed Spherical Mirror nodes. |
| `apply_render_depinch` | Bake De-Pinch on an exact saved source node after approval. |
| `list_render_depinches` | Inspect a bounded page of committed De-Pinch nodes. |
| `apply_render_mobius_warp` | Bake Möbius Warp on an exact saved source node after approval. |
| `list_render_mobius_warps` | Inspect a bounded page of committed Möbius Warp nodes. |
| `apply_render_kaleidoscope` | Bake radial or spherical Kaleidoscope on an exact saved source node after approval. |
| `list_render_kaleidoscopes` | Inspect a bounded page of committed Kaleidoscope nodes. |

</details>

<details>
<summary><strong>Local files</strong> (8)</summary>

| Tool | What it does |
|:--|:--|
| `get_local_access_status` | Read the MCP connection switch from GET /api/agent/mcp-status. |
| `local_file_stat` | Stat one absolute regular file through APP. |
| `local_file_read` | Read a bounded chunk of one absolute regular file. |
| `local_file_write_begin` | Start a staged create or replace. |
| `local_file_write_append` | Append one ordered chunk to a pending write. data_base64 is at most 64 KiB decoded. |
| `local_file_write_abort` | Abort staging for write_id. |
| `local_file_write_commit` | Publish staged bytes. create is create-only. |
| `local_file_write_status` | Read the caller-bound write receipt by original request_id. |

</details>

<details>
<summary><strong>Hotkeys</strong> (6)</summary>

| Tool | What it does |
|:--|:--|
| `list_hotkeys` | Read this app's device-local Hotkeys profile, revision, effective bindings and availability in pages of 20 actions. |
| `inspect_hotkey` | Inspect one Hotkey and optional candidate bindings for edit errors, conflicts and explained overlaps at the current revision. |
| `set_hotkey_bindings` | Replace one complete Hotkey alias list; an empty list unbinds it. |
| `remove_hotkey_binding` | Remove exactly one assigned Hotkey chord using the revision from a fresh read. |
| `restore_hotkey` | Restore one customized Hotkey to its factory bindings using the revision from a fresh read. |
| `reset_hotkeys` | Clear all Hotkey binding overrides, including inert unknown IDs. |

</details>

<details>
<summary><strong>Color Library</strong> (9)</summary>

| Tool | What it does |
|:--|:--|
| `list_palettes` | Read builtin, global or project palettes and the revision for later writes. |
| `generate_colors` | Generate harmony or in-between colors without saving. |
| `save_palettes` | Create or edit global/project palettes atomically at a revision. |
| `move_palettes` | Reorder palettes within a part or move a whole group. |
| `rename_palette_group` | Rename, merge or ungroup a palette group. |
| `copy_palettes` | Copy palettes from builtin/global/project to global/project. |
| `import_palettes` | Import JSON, ASE, GPL or hex palettes from text or a path. |
| `export_palettes` | Export JSON, ASE, GPL or hex palettes to text or a path. |
| `delete_palettes` | Destructively remove exact palette ids at a revision. |

</details>

<details>
<summary><strong>Keyframe curves</strong> (4)</summary>

| Tool | What it does |
|:--|:--|
| `list_keyframe_curves` | List built-in and My Library saved Curves with recovered and blocked flags. |
| `get_keyframe_curve` | Read one saved Curve by curve_id. |
| `save_keyframe_curve` | Upsert one Curve in My Library by id (Pro; read before resending after a lost reply). |
| `delete_keyframe_curve` | Delete one curve_id from My Library (Pro; built-in ids are read-only). |

</details>

<details>
<summary><strong>Reframe</strong> (8)</summary>

| Tool | What it does |
|:--|:--|
| `create_reframe_sequence` | Create a Reframe (editable cameras and keys) from one exact render version (retry with the same request_id). |
| `get_reframe_sequence` | Read cameras, keys, range, revision and source_token, paged by cursor. |
| `edit_reframe_sequence` | Apply typed camera and key edits at a known revision. |
| `look_at_reframe` | See a camera's moments as pictures plus the moves between keys. |
| `preflight_reframe_render` | Check a Reframe render without starting it. |
| `render_reframe` | Render exactly what was preflighted. |
| `get_reframe_render` | Read a Reframe render's progress and result. |
| `cancel_reframe_render` | Stop a Reframe render. |

</details>

<details>
<summary><strong>Convert</strong> (5)</summary>

| Tool | What it does |
|:--|:--|
| `inspect_sequence_convert` | See what a sequence can be converted to and what would be written. |
| `preview_sequence_convert` | See one picture of a conversion before starting it. |
| `convert_sequence` | Convert a sequence between 360, dome and cube cross into a new sequence. |
| `get_sequence_convert_requests` | Follow conversions, many at once. |
| `stop_sequence_convert` | Stop conversions that run or wait. |

</details>

<details>
<summary><strong>App, settings and diagnostics</strong> (18)</summary>

| Tool | What it does |
|:--|:--|
| `call_hextile_api` | Call the configured local Hextile native API with relative /api/... paths, or GET /openapi.json. |
| `get_config_schema` | Read owned workflow config model names, or one model's JSON schema. |
| `list_processors` | Read processor identity, display, type, channel, surface, and admission metadata. |
| `get_processor_schema` | Read one processor UI schema by pipeline_id. |
| `get_plugin_catalog` | Read plugin metadata, availability, dependencies, and operations. |
| `get_app_preferences` | Read safe app preferences plus effective_default_pipeline. |
| `update_app_preferences` | Patch one nonempty closed set of safe preferences through the native settings update. |
| `get_agent_preferences` | What agents have learned about this user (the agent-preferences file), not app settings. Returns {content, revision} and file_invalid when present. |
| `save_agent_preferences` | Replace the whole agent-preferences document with content and base_revision. On 409 preferences_changed, merge into the returned content and save once more. |
| `get_storage_summary` | Read disk free and total, default and fallback flags, and storage class identity. refresh defaults to false and keeps the native memoized scan. |
| `get_cache_buckets` | Read cache bucket identity, display name, size, file count, protection, and total size. |
| `clear_disposable_cache` | Clear disposable cache through the native clear routes. |
| `get_license_status` | Read the current license activation, tier, access state and source, features, and non-secret access flags. |
| `get_gpu_diagnostics` | Read the app's current GPU/VRAM status without changing GPU state. |
| `get_seed_memory_advice` | Read separate GPU status and APP memory-pressure advice for one listed 360-LoRA resolution. |
| `get_guide` | Read bundled agent documentation (schema, best practices, website index, recipes, shader cookbook). |
| `search_docs` | Search the public docs bundled with this APP version. Hits include URLs. |
| `read_doc` | Read one docs page or section. Long pages return an outline. |

</details>

### Hextile Pipe studio matte tools

Run any matte tool with `bash "$PLUGIN_ROOT/pipe/scripts/fp-run.sh" <tool> …`, or through its skill (Claude: `/360-hextile:<skill>`). Flags and examples: [Pipe README](plugins/360-hextile/pipe/README.md).

| Tool | Skill | What it does |
|:--|:--|:--|
| `knockout` | `hextile-knockout` | Knock out a black (or light) background: greyscale → alpha plus a solid fill, for art-on-black PNGs that need a transparent matte. |
| `cutout` | `hextile-cutout` | White-on-black cutout: solid fill (default white) with transparent, anti-aliased black. For glyphs and logos on black. |
| `recolor_png` | `hextile-recolor-png` | Force a PNG's opaque pixels to one solid color (default white) and keep alpha; `--min-alpha` skips the AA fringe. |
| `recolor_svg` | `hextile-recolor-svg` | Force SVG shape fills and strokes to one solid color (default white), for flat icon silhouettes. |
| `despeckle` | `hextile-despeckle` | Remove dust and freckles from black-background or transparent art with min-area components plus levels; scale-aware, multi-pass. |
| `trim` | `hextile-trim` | Crop a transparent PNG to its content box and/or add a margin (px or %). |
| `fp-doctor.sh` | `hextile-pipe` | Check the Pipe install (Python, Pillow, optional numpy, scripts). The `hextile-pipe` skill is also the hub that routes to the tools above. |

### Adobe helpers (run by hand)

| Tool | What it does |
|:--|:--|
| `pipe/illustrator/export-grouped-assets.jsx` | Illustrator ExtendScript: select page items (groups or ungrouped), then export them as AI / SVG / PNG from a dialog. Run with **File → Scripts → Other Script…**; see [Pipe README](plugins/360-hextile/pipe/README.md#illustrator). |
| `pipe/photoshop/export-selected-layers-design.md` | Design notes for exporting selected Photoshop layers (no script yet). |

### Agent skills

| Skill (Claude: `/360-hextile:<skill>`) | What it does |
|:--|:--|
| `360-hextile` | Workflow automation hub: compose, validate and run 360 Hextile workflows, seeds, sequences, batches and exports. |
| `shader` | Inspect the open Shader, or edit a package with shader_edit. Register saves. Only the human moves the lease. |
| `fractal` | Edit the mounted Fractal Workshop, control its timeline, Open or Save scenes, and render or export saved Fractal sequences. |
| `upres` | GPU upres a still, a folder of stills or a video through 360 Hextile Real-ESRGAN. |
| `hextile-pipe` and `hextile-*` | The Pipe matte skills listed above. |

---

## Layout

```text
360-HEXTILE-PLUGINS/
  .claude-plugin/marketplace.json    name: 360-hextile → ./plugins/360-hextile
  .agents/plugins/marketplace.json   name: 360-hextile → local ./plugins/360-hextile (Codex)
  .grok-plugin/marketplace.json      name: 360-hextile → local ./plugins/360-hextile
  plugins/360-hextile/               the one plugin (manifests, mcp/, skills/, pipe/, tests/)
```

All three marketplace JSON `"name"` fields stay **`360-hextile`**; Codex freezes upgrades if that name drifts.

---

## Release

Commit plugin changes here, bump `version` in `plugins/360-hextile/.claude-plugin/plugin.json` and `.codex-plugin/plugin.json` together (plus `SERVER_VERSION` in `mcp/hextile_mcp.py` and `PACKAGE_VERSION` in `codex/install.py`), and push `master`. Hosts do **not** auto-update:

| Host | Then |
|:-----|:-----|
| Claude | `/plugin marketplace update 360-hextile`, then `/plugin update 360-hextile@360-hextile` |
| Grok | `grok plugin marketplace update` then `grok plugin update 360-hextile` |
| Codex | `codex plugin marketplace upgrade 360-hextile` |
| Antigravity | `agy plugin install https://github.com/ansonphong/360-HEXTILE-PLUGINS/tree/master/plugins/360-hextile` |

---

## License

The plugin's licensing is described in [plugins/360-hextile/README.md](plugins/360-hextile/README.md#license): MIT, except the Pipe material (`pipe/`, `skills/hextile-*`), which remains private studio tooling.
