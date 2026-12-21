# hextile.lora360
kind: tool
synopsis: Makes a fresh 360 seed from nothing but words, using an installed 360 LoRA; takes a prompt; gives image files after a job (2:1 panoramas, 1-8 variations); one prompt only, no Style Prompt; a request for a picture is the approval to run it.

## What it does

A text-to-image model with a LoRA trained on equirectangular panoramas paints a
whole 2:1 sphere in one go. Nothing exists before it, so there is nothing to keep:
the composition, horizon, light and palette all come from the prompt and the seed
number. The result is a set of plain image files, not a render. They have no
versions and no undo; a workflow can take one of them as its input file.

A seed takes **one prompt**. There is no Style Prompt, no directional or tile
prompts and no passes: medium, palette and subject all live in the one string. Put the
style words first, the same words the later passes will carry as Style Prompts.

## Use it when / not when

- Use it to scout compositions cheaply: several variations of one idea, side by side.
- Use it when there is no picture yet and the scene should be born as a sphere.
- Not for changing a picture that exists; that is a workflow or an edit.
- Not as the final size: the seed is small (see Controls) and usually goes on to an
  upscale or a tiled pass.

## Needs

- An installed 360 LoRA. `list_360_loras` lists the 360 LoRAs this app knows on this
  machine right now, downloaded or not: each entry's `path`, `base_model`, `trigger_word`,
  `recommended_resolution` and `resolution_presets`. Never assume a LoRA from
  memory; the set differs per install.
- The LoRA file itself (`has_weights: true`; the list also shows LoRAs that are not
  downloaded yet, 360 Redmond included) and the base model it names (`base_model` is one of
  `sdxl`, `sd15`, `flux_schnell`, `qwen_image`). `has_weights` says nothing about the base
  model. SDXL, SD 1.5 and Flux seeds need one exact base model: `sdxl-base-1.0`,
  `sd15-base` or `flux1-schnell` (Qwen, ALPHA, can fall back to its own download without
  `qwen-image-bf16`). Check that row is installed with
  `list_installed_models {"pipeline_id": "<base_model>"}`; another model of the same family
  does not count. The memory advice checks it only when `cpu_offload` is set.
- GPU memory. `get_seed_memory_advice` with `lora_path`, `width`, `height` (a
  listed preset) returns the GPU status and the app's own `risk` (`normal`,
  `caution`, `high`, `unknown`) separately. It is advice, not a guarantee.
- System memory too. The Qwen 360 LoRA at 2048 x 1024 took free RAM from 25 GB to nothing
  while loading, on a 24 GB card, and was stopped. SDXL is the light choice.
- Each entry carries `release_channel`. `alpha` (both Qwen 360 LoRAs today) means offered
  but not recommended yet: do not pick it by default; use it only when the person asks, and
  only where far more than 25 GB of RAM is free. 360 Redmond (`360-redmond`, listed first)
  is the default.
- No separate approval: the person's request for a picture is the approval to make
  a seed, so the chosen options are stated, not re-confirmed.
- Refusals name the cause: a licence gate (402), the seed source switched off in
  settings (403 `create_source_disabled`), no usable GPU (503), a preset the LoRA
  does not list (422).

## Takes and gives

Takes: a prompt. Gives: image files after a job. Each finished variation in
`get_seed_job` is `{index, id, path, seed}`: an absolute PNG path and the seed
that made it. Indexes can have gaps when a variation fails.

## Calls

- `list_360_loras {}`
- `get_seed_memory_advice {"lora_path", "width", "height", "cpu_offload"?}`
- `generate_seed {"request_id": <fresh UUID>, "prompt", "lora_path", "base_model", "n"?, "width"?, "height"?, ...}`
  returns `{job_id, batch_id, status: "accepted"}`; `job_id` equals the UUID sent.
- `get_seed_job {"job_id"}` returns `status`, `phase` (`loading`, `denoising`,
  `finalization`), `variation`, `step`/`total_steps`, `completed_variations`,
  `variation_errors`, `error`.
- `cancel_seed {"job_id"}` stops that one seed job only; it never stops a render.

## Controls

- `n`, 1-8 (default 4): how many variations, each on the next seed number.
- `width`/`height`: always 2:1. The app default is 1600x800; a LoRA lists its own
  presets, and the memory check refuses anything above 2048x1024 or not listed. The
  seed size sets the size an upscale can reach (that upscale multiplies the input).
  At 2048x1024 each SDXL picture filled a 24 GB card for about 10 s while it was decoded
  (27 s a picture); 1600x800 stayed well inside. On a smaller card the
  lower size is the safer first try, if the LoRA lists it and the memory check agrees.
- `trigger_word`: some LoRAs are trained to respond to a word. It can be passed in
  the field or written at the start of the prompt.
- `num_inference_steps` (default 25), `guidance_scale` (default 7.5): the usual
  diffusion trade of time against finish, and of prompt obedience against
  naturalness. The tool describes steps as 1-100; the app accepts more.
- `seed` (-1 random), `negative_prompt`.
- `seamless_x` (on by default): pads the image circularly left-right so the two
  edges meet at the back without a line.
- `cpu_offload` (installed SDXL / SD 1.5 only) and `allow_low_vram`: explicit
  memory trades, set only when the person explicitly asks for one; the memory
  advice never turns them on by itself.

## Cost

Observed once: SDXL with the 360 Redmond LoRA, 1600x800, n 2, 25 steps, guidance
7.5, on an RTX 4090 with about 14 GB free. Created to completed in 84.5 s. Roughly
the first 45 s was model loading; after that each variation took about 20 s. Two
images came back, seeds 852473562 and 852473563.

## When it goes wrong

- `status` other than `completed`: `partial`, `failed`, `cancelled` and
  `interrupted` are also terminal and may still hold finished variations. Only
  `completed` means every requested index arrived; name any missing index.
- An `error` object carries `code`, `message` and `retryable_low_vram`.
- Content: in the one case above the prompt asked for "a lighthouse" and the seed
  painted two lighthouse towers on the headland; count-words are loose.

## Stopping and recovering

`cancel_seed` answers "Cancellation requested"; the job then reads `cancelling`
and later `cancelled`. A finished job refuses cancel (409). A `cancelled` you did
not ask for means the person pressed Stop: the whole request ends there, retries
included, until the person says otherwise. If the reply to
`generate_seed` is lost, read `get_seed_job` with the same UUID. A 404 while the
submission is still uncertain is provisional: send the identical body with the
same UUID again, or report it as unknown. A new UUID would start a second job.

## Undo

Nothing to undo: the files are new and nothing else changed. Unwanted variations
are simply not used.
