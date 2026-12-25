# import-and-depth
kind: tool
synopsis: Bring 360 image files from disk into the Library as renders, make a depth map for each, save the depth maps as files, and link a render to a Shader input. What each reply means and what to do after a lost one.

## The whole chain

For each file, one after the other. `U` is a new UUIDv4 each time.

1. **Import.** `import_image_as_render {"path":"D:\\pictures\\dome.png","request_id":U}` returns
   `render_id`, `node_id`, `name`, `width`, `height`. Keep all of them with the file's name.
2. **Make the depth map.** `make_depth_map {"render_id":R}` until `state` is `done`. It usually takes
   seconds, so one call is often enough.
3. **Save it.** `save_depth_map {"render_id":R,"path":"D:\\pictures\\dome depth.png"}`.
4. **Link the render to a Shader**, when asked, with that Shader on screen (else 403 `authority`: ask the
   person to open it). `W` and `B` (`saved_base`) come from `get_live_context {"view":"shader"}`:
   - `shader_stage_resource {"shader":S,"project_context_witness":W,"base":B,"source":{"kind":"render_node","render_id":R,"node_id":N},"projection":"equirectangular"}`
     returns `staged_token`, which expires after a few minutes.
   - `shader_set_resource {"shader":S,"project_context_witness":W,"base":B,"request_id":U,"action":"attach","slot_id":"input1","staged_token":T,"library_intent":"saved","confirmation_scope":{"operation":"shader_set_resource","shader":S}}`.
     Use `"replace"` when that input already has an image.

Several files: import them all first, then do the depth maps one by one. The graphics card does one at a time.

## Import

- `path` is read by the app, so write it as that computer sees it: `D:\pictures\dome.png`, not `/mnt/d/...`.
- The file is copied into the Library and never changed. PNG, JPG, WebP, HDR and EXR work.
- A 360 picture is twice as wide as high. The app takes other shapes as they are, so look at `width` and
  `height` in the reply and say so when they are not 2:1.
- A dome or cube cross picture: set `source_format` (`fulldome`, `fulldome_angular`, `cubemap_cross`) and,
  for a dome, `fov`. It is converted to equirectangular on the graphics card; 409 means the card is busy, so
  send the same call again later.
- `name` is optional; without it the render gets the file's name. Better names: `technique.auto-rename`.
- Every new `request_id` makes another render, also for the same file. Never make up a new one to retry.

## Depth map

- `state` is `done`, `running` or `gpu_busy`. For the last two, call again with the same arguments: it joins
  the job that runs and never starts a second one. `made: false` means the render already had a depth map.
- The depth map belongs to one version, the current one unless you pass `node_id`. Later versions with the same
  geometry use it too; `depth_node_id` names the version that holds it.
- `depth_failed` gives the app's reason; nothing was saved. `depth_model_missing`: ask before installing the
  model (`next_step` has the call).
- To stop one: `call_hextile_api {"method":"POST","path":"/api/renders/R/nodes/N/depth/cancel"}`. It stops at
  the next stage; 404 means none is running.

## Save

- `.png` is a 16-bit greyscale picture, far parts white. `"orientation":"near-bright"` turns that round.
- `.exr` is the stored depth with its original float distances. It takes no `orientation`.
- The folder must exist. Nothing is overwritten: `destination_exists` means another file has that name.

## Lost replies

Send exactly the same call again. An import with the same `request_id` returns the first render with
`already_imported: true`; a finished depth map comes back as `done`; a saved file as `already_saved: true`.
Only a deleted render is imported again.
