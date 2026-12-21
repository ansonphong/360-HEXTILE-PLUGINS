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

## Which 360 LoRA

Tested on an RTX 4090 (24 GB) with 4 scenes each (a Japanese village, a white town on sea
cliffs, an alien canyon with two moons, a floating island city), every seed in its own
style. Judged in the panorama and with the seam rolled to the middle. Each LoRA has a
character; pick by what the picture needs, then let later passes add what it lacks.

### 360 Redmond (SDXL), the default

`sdxl/View360.safetensors`, trigger `360`, 1600x800 (also 1280x640, 1024x512). 58-73 s for 2
from cold, about 20 s a picture warm.
- Strong at: taking a style and a subject together. Sumi-e with gold leaf, a mid-century
  travel picture, Russian constructivist and ukiyo-e all came through whole, with the scene.
  Seams were clean on every seed.
- Weak at: real camera geometry. It paints a flat, scroll-like world: the horizon is a band,
  the sky and ground close to the poles are often a dark painted band or a swirl, which
  closes into a hole or a knot in a headset (render `ch4vvdyk`). Check both poles after
  import.
- Strong style words can take over the subject: "ukiyo-e" turned a floating city into Fuji,
  pagodas and wave patterns.
- Words that name an object or a setting are painted: "folding screen" drew panel lines,
  "poster" drew a paper border and fake small print. Name the look, not the object
  ("flat screenprinted shapes", not "poster").

### 360 Panorama (SDXL)

`sdxl/civitai-360-panorama-sdxl/sanbaro_V2.safetensors`, trigger `equirectangular 360`,
1600x800 only. 23-78 s for 2.
- Strong at: true camera geometry. Terraces, buildings and ground read as real 3D space
  around the viewer, with a true horizon. Seams were clean.
- Weak at: style. It takes the palette and little else (oil, chalk on black paper and
  batik came back as photographs in those colours; a linocut gave a carved line web over the
  sky in one of two). It reinterprets subjects freely (a floating city became a mountaintop
  building).
- Use it as a geometry base: seed here, then carry the style in with Style Prompts on a
  later pass.

### Flux LoRA v3 (FLUX.1 Schnell)

`flux_schnell/equirectangular_flux_lora_v3_000003072.safetensors`, trigger
`equirectangular 360 degree panorama`, 1408x704 recommended (also 1024x512). From cold at 1408x704:
114 s for 1, 135-147 s for 2.
- Strong at: craft and subjects. The best-made scenes of all four: superb geometry, light,
  water and clouds, complex subjects placed well. Poles were clean in the one seed checked
  (render `ye81p94t`); check yours.
- Weak at: style; it drifts to photoreal (claymation and bioluminescent held, film stock,
  golden hour and airbrush mostly did not). It adds things not asked for (a person, a toy
  car) and takes setting words literally ("photographed in a studio" built a tabletop set).
- A line at the back seam is common at every size tried. Of 9 pictures, 6 had a clear line
  (all 4 at 1600x800, which is not a listed size, and 2 of 5 at 1408x704), 1 a faint sky colour
  step with scenery built mirror-symmetric around the seam, and 2 were seamless. Use
  1408x704, roll the seam to the middle and look; repair only a line you can see.
- Memory: heavy. Free system RAM fell from about 22 GB to 9-12 GB while loading; with other
  work running it reached 4 GB. It filled a 24 GB card while it ran (24.1 GB in use, from 5 GB
  idle). Once, after an SDXL Spot, the app kept SDXL in VRAM and a 2-picture Flux job took 780 s
  instead of about 124 s: make Flux seeds before edit passes.

### LatentLabs360 (SD 1.5)

`sd15/latentlabs360_v01.safetensors`, no trigger, 1024x512 (also 768x384). 22-50 s for 2.
- Strong at: bold graphic and abstract looks: Art Nouveau, op art and mosaic came through
  strongly, seams clean. The fastest and lightest here (not yet tried on a small GPU).
- Weak at: subjects. It dropped the village, the town and the floating city; small scenes
  become pattern. Some styles fail (a pointillist prompt gave a mottled, oversaturated
  picture with no dots).
- Use it for a pattern or texture world, or as a fast style seed for SD 1.5 passes.

### Qwen 360 LoRAs (ALPHA)

Qwen 360 Diffusion (`qwen_image/qwen-360-diffusion-2512-int8-bf16-v2.safetensors`) and Qwen
Panorama 360 (`qwen_image/fisheye_v3-qwen-image_000002500.safetensors`): both ALPHA and not
tested here. One earlier Qwen load ran system RAM low enough that it was stopped.

### Choosing

- A styled scene with a subject: Redmond. Look at the poles; repair what you see (see
  `technique.poles-and-seam`).
- Real space and geometry first, style later: Panorama, then the style in later passes.
- The best-made scene, photoreal or close to it: Flux v3. Look at the back seam.
- A graphic pattern world: LatentLabs.
- When a look should hold through the whole picture, reuse the seed's style words as Style
  Prompts in later passes and the Post Process effects finish.

## Takes and gives

Takes: a prompt. Gives: image files after a job. A workflow (upscale, tile pass) can take a
variation's `path` directly as its input file. Render edits (a Spot, De-Pinch) need a render:
import the variation with the app's own Import call,
`call_hextile_api {"method": "POST", "path": "/api/renders/promote-source", "body": {"batch_id": "<seed batch_id>", "image_id": "<variation id>"}}`,
which returns `render_id`. Look at both poles and the seam before choosing a repair. Each finished variation in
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

On an RTX 4090, n 2, the model loading first unless it was warm (then each picture is
quick): Redmond 58-73 s and Panorama 23-78 s at 1600x800 (31 s warm); Flux v3 135-147 s at
1408x704 (114 s for 1); LatentLabs 22-50 s at 1024x512. VRAM idle was 5 GB; Flux filled the 24 GB card.
A model left warm by an edit or tile pass shares the card: a 2-picture Flux job took 780 s
after an SDXL Spot, against 124 s. Make seeds first, edits after.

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
