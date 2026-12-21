# style-loras
kind: tool
synopsis: Adds a style LoRA (an add-on trained on one look) to a pass; Routing picks one matching the prompt and style; list_installed_models reads the library, diffusion.lora sets it, install_model downloads.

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
  - `list_installed_models {"pipeline_id": "<sdxl|sd15|sd21|sd35|z_image|flux2_klein>", "category": "lora"}`:
    the installed library LoRAs, each with `id`, `trigger_word`, `strength`, `tags`,
    `description` and `license_id`. Leave out `category` and the rows carry preview data
    (over 1 MB for SDXL). Rows with
    `equirect_verified: true` or the tag `360` are 360 LoRAs (seeds, `hextile.lora360`), not
    style LoRAs: leave them out of a style pass.
  - The whole library for a model, installed or not:
    `list_installed_models {"pipeline_id": "<model>", "category": "lora", "include_not_installed": true}`;
    each row has `is_installed`, `tags`, `description`, `trigger_word`, `size_gb` and the author's
    `strength`. With `category: "lora"` the rows are trimmed to these fields (about 15 KB for SDXL).
  - Files the person added by hand appear in neither. Read them with
    `call_hextile_api {"method": "GET", "path": "/api/lora/", "query": {"pipeline": "<model>"}}`:
    each has a `path` relative to that model's LoRA folder.
  - Never pick a LoRA from memory; the set differs per install.
- Its trigger word, when it has one, in the prompt (Style Prompts are a good home).

## Routing: pick a LoRA from the prompt

When a pass runs on a model with style LoRAs, look for one that serves the picture, unasked.
The person wrote "dense jungle environment" on SDXL: the library's Dense Jungle Environment
LoRA (tags `env, jungle, landscape`) belongs on that pass.

1. Read the preference first: `preferences.style_lora_routing` in the agent preferences
   content (the focus reply carries it; `get_agent_preferences` too).
   - missing or `auto`: add an installed match yourself and say so in one line.
   - `ask`: name the matches and wait for a yes; add nothing.
   - `off`: do not look.
   Save it when the person says so ("don't add LoRAs by yourself" is `ask`, "never suggest
   LoRAs" is `off`), with `save_agent_preferences` (send the whole content with this key
   added and the revision you read, so other preferences stay), and confirm in one line.
   Skip routing when the pass already has an enabled LoRA or the person named one: their
   choice stands.
2. Read the library for the pass's model only (the call under Needs). A LoRA loads only on
   its own model family.
3. Match the subject words and the chosen style against each row's name, tags and
   description. Near words count: "rainforest temple" fits a jungle LoRA.
4. Leave out: 360 LoRAs (tag `360` or `equirect_verified`; they make seeds), speed LoRAs
   (LCM, Hyper, TCD) unless speed was asked for, and every Z-Image LoRA (Z-Image runs
   as GGUF here, and GGUF refuses LoRAs; say so in one line when the person expected one).
5. One LoRA, two at most, all serving the same style: a subject LoRA (jungle) can pair with a
   medium LoRA (watercolor) when the person chose that medium. No match that fits the style
   is a fine answer; never add a look the Style Prompts do not ask for.
6. Apply: the LoRA in `diffusion.lora` at the row's `strength` (0.8 when empty). A subject
   LoRA (jungle, clouds, landscape) on many small tiles paints its subject into every tile:
   start it near 0.5 there (`d5hvswb3` swamped at 0.8, `jxe2bjn7` held at 0.5). Its trigger
   word goes in the Style Prompts (`prompt.styles`, entries `{"text": "..."}`), the same words
   on every later pass of the picture (`technique.commit-to-a-style`). The entry's own `trigger_word`
   is not added to the prompt by the app; only its `style_prompt` is, so the Style Prompts
   must carry the trigger.
7. Report in one line: "Added Dense Jungle Environment at 0.5; its trigger words are in the
   Style Prompts." Several close matches: name the top two or three, one reason each.
8. Not installed: name it, its size, and ask before `install_model`; wait for the answer
   before the pass. A download (`install_model` or `repair_model`) always needs the person's
   yes, whatever the preference says.
9. Judge the result with the usual loop (render, look, judge, change one setting). If the
   LoRA swamps the subject, lower it by 0.15 at a time. Record what worked in the model
   card's evidence with the render id.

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

- `strength`: how hard the look pushes. Library rows carry the author's `strength`
  (often 0.8, some 1.0). Start there or a little lower. Measured ranges per model live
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
