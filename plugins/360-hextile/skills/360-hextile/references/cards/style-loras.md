# style-loras
kind: tool
synopsis: Adds a style LoRA (a small add-on trained on one look) to a render pass; find installed ones per model with list_installed_models, set them in diffusion.lora; download or repair through install_model and repair_model.

## What it does

A style LoRA nudges a model toward one look: a medium (watercolor, linocut, charcoal), a
genre (ukiyo-e, 1980s fantasy oil) or a quality (more detail, film grain, more contrast).
It rides on one pass: the pass's model loads it at a strength, and every tile of that pass
is painted through it. It is not a 360 LoRA: those make seeds (`hextile.lora360`); a style
LoRA works on a picture that already exists, like any other pass setting.

Words still lead. Style Prompts set the look (`technique.commit-to-a-style`); a LoRA
deepens a look the words already ask for. A LoRA whose look the prompt never names tends
to fight the prompt.

## Use it when / not when

- Use it when the Style Prompts alone came out generic: a LoRA trained on that medium gives
  the hand, texture and palette words cannot.
- Use it on the model that has the look: each LoRA belongs to one model family and only
  loads there (an SDXL LoRA never loads on SD 1.5).
- Not to fix a composition; a LoRA changes surface, not layout.
- Speed LoRAs (LCM, Hyper, TCD) change how many steps a model needs, not its look. Leave
  them off unless the person asks for speed, and then lower steps to what they expect.

## Needs

- The LoRA installed for the pass's model. Read what this machine has:
  - `list_installed_models {"pipeline_id": "<sdxl|sd15|sd21|sd35|z_image|flux2_klein>"}`:
    rows with `category: "lora"` are the installed library LoRAs, each with `id`,
    `trigger_word`, `recommended_lora_strength`, `description` and `license_id`. Rows with
    `equirect_verified: true` or the tag `360` are 360 LoRAs (seeds, `hextile.lora360`), not
    style LoRAs: leave them out of a style pass.
  - The whole library for a model, installed or not:
    `call_hextile_api {"method": "GET", "path": "/api/models/<model>", "query": {"category": "lora"}}`;
    each row has `is_installed`.
  - Files the person added by hand appear in neither. Read them with
    `call_hextile_api {"method": "GET", "path": "/api/lora/", "query": {"pipeline": "<model>"}}`:
    each has a `path` relative to that model's LoRA folder.
  - Never pick a LoRA from memory; the set differs per install.
- Its trigger word, when it has one, in the prompt (Style Prompts are a good home).

## Calls

Set on the pass, inside `diffusion`:

```json
"lora": {
  "enabled": true,
  "models": [{"model_path": "<library id or relative path>", "strength": 0.8, "enabled": true}],
  "settings": {"combine_mode": "additive"}
}
```

`model_path` takes the library `id`, a path relative to that model's LoRA folder, or a
folder holding one `.safetensors`. In practice one LoRA, at most two.
`combine_mode` `normalized` scales several LoRAs so their strengths add up to one (the
strengths must add up to more than zero); `additive` (the default) stacks them as given.

Check a config with `validate_config` before running it.

## Download and repair

All three need the host's approval; a download also needs the person's yes.

- A library LoRA that is not installed:
  `install_model {"pipeline_id": "sdxl", "model_id": "<id from the library list>", "bundle": false}`.
- Watch it with `get_model_download_queue`. To stop it, pass the queue row's entry id:
  `cancel_model_download {"pipeline_id", "model_id", "expected_queue_entry_id"}`; it may keep
  draining for a moment, so read the queue again.
- A library LoRA whose files are missing or broken:
  `repair_model {"pipeline_id", "model_id"}` queues those files again. It only knows library
  ids: a path or an unknown id is refused (422 or 404), so a file the person added by hand
  has no repair; and a LoRA whose files are fine
  but still fails to load has nothing to repair; report that instead.
- A refusal names its cause; act on it, do not repeat the same call.
- "Model queue action outcome unknown" means the reply was lost: read the queue before
  any repeat.

## Controls

- `strength`: how hard the look pushes. Library rows carry `recommended_lora_strength`
  (often 1.0, some 0.8). Start there or a little lower. Measured ranges per model live
  in each model's card.
- Two LoRAs: one for the look, one for a quality (detail, contrast, film grain) works
  better than two looks fighting.

## When it goes wrong

- "LoRA reference not found": wrong model family, or a typo in `model_path`. Re-read the list for that model.
- "Ambiguous LoRA directory": the folder holds several files; give the file path.
- The look did not show: the strength is too low, the trigger word is missing, or the pass
  strength is too low to repaint the surface. Raise one of them at a time.
- The look took over and broke the picture (melted shapes, a repeated texture, tile
  outlines): lower the LoRA strength before lowering the pass strength.

## Related

The model cards (`hextile.edit.sdxl`, `hextile.edit.sd21`, `hextile.edit.flux2klein`,
`hextile.edit.sd35`, `hextile.edit.sd15`, `hextile.edit.zimage`) list which LoRAs were tested
on each, at what strength, and what they did.
