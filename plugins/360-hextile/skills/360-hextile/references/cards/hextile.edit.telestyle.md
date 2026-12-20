# hextile.edit.telestyle
kind: tool
synopsis: Repaints every tile of an existing panorama in a soft painterly look with an image-edit model, guided by a style picture; layout kept; takes an image file; gives a new render; style picture has weak pull.

## What it does

The `telestyle` pipeline runs Qwen-Image-Edit with the TeleStyle add-on over every
face of a tile template. Each tile of the input is repainted and the layout is
kept: objects stay where they were. A style picture is given once and reused for
every tile. The model hears a fixed instruction ("restyle Picture 1 in the art
style of Picture 2 ... keep the composition"); the render's prompt and Style
Prompts are not part of it.

The recorded working run `bk30mqa1` (12-tile Dodecahedron, a lighthouse cliff
village by the sea) came out as one coherent soft impressionist oil-painting
version of the input: lighthouse, village, harbour, sea and sky all where they
were, no mini scenes, no fog bands.

## Use it when / not when

- Use it when the user wants a finished panorama turned into a painting of
  itself, with the composition untouched.
- Not when the user wants a faithful copy of a reference style. On the installed
  base model the style picture has little pull (see Controls). Promise "a soft
  painterly version", not "in the style of this picture".
- Compared on the same scene and the same request (impressionist oil painting),
  a picture judge ranked this run first. An SDXL tile pass at 0.60 (`gp3pqt83`,
  78 s) stayed a soft digital render and invented lighthouses and villages. A
  FLUX.2 Klein tile pass at 0.50 (`tvszdcwq`, 79 s) gave crisp illustration and
  painted islands in the sky. Both of those ran with a style prompt only, without
  the per-direction prompts in `technique.prompts-for-tile-passes`.

## Needs

The Qwen-Image-Edit model (default quantization GGUF Q4, about 13 GB by the app's
own label), the TeleStyle add-on, and the Lightning 4-step add-on. If Lightning
is missing the run falls back to standard mode by itself. All measurements here
were on a 24 GB card.

## Takes and gives

Takes: an image file (`input.source` `file`) and a style picture
(`diffusion.telestyle.image_path`). Gives: a new render after a run, with its own
`run_id`. The input file is not touched.

## Calls

The working run used the builtin `painters-pass` workflow with these overrides
(paths shortened):

```
run_workflow {"workflow_id": "painters-pass", "origin": "builtin", "overrides": {
  "pipeline": "telestyle",
  "input": {"path": "D:\\...\\cb8b1036266e.png", "source": "file"},
  "output": {"width": 6400, "height": 3200},
  "post_process": {"enabled": false},
  "diffusion": {
    "telestyle": {"image_path": "D:\\...\\7aaea7ed6c31.png", "strength": 0.8, "preserve_color": false},
    "use_lightning": true, "num_inference_steps": 4},
  "hextile": {"template": "Dodecahedron", "template_id": "tpl_4BC9D3DN"}}}
```

That call also carried a global prompt and four Style Prompts; TeleStyle does not
read them. With Lightning on, `num_inference_steps` is not read either. Follow the
run with `get_status {"run_id", "wait_s": 25}` and look at it with
`look_at_render`.

## Controls

- `diffusion.telestyle.strength` is not a denoise strength, and no knob blends
  content against style. With Lightning on it sets the step count:
  round(strength x 4). 0.8 gives 3 steps; 1.0 gives the 4 steps the Lightning
  add-on was made for. With Lightning off, steps come from `num_inference_steps`
  and strength only matters as guidance (1 + 6 x strength) when `guidance_scale`
  is not set. The app's slider label "0=original, 1=full style" is misleading.
- `diffusion.telestyle.image_path`, the style picture. Offline single-tile tests
  with an ink crosshatch, a brushstroke texture and a whole impressionist
  panorama gave nearly the same generic soft oil-paint look. A scene picture is
  safe: its content is not copied into the tiles. A tight texture crop is the
  cleanest choice.
- `diffusion.use_lightning`: on is the only tested path. The closest offline
  check, one tile on the bare base model with no add-ons at 20 steps, held the
  content but came out only mildly painterly and washed, in 45 s.
- `preserve_color`: keeps the input's colours and takes only brightness from the
  result. The app marks it experimental; the working run had it off.
- `seed`, `min_edge` (tile working size, default 1024) and `quantization` exist;
  none was varied in the record.

## Cost

`bk30mqa1`: 284.8 s total for 12 tiles, about 14 s per tile (the first tile about
60 s with warm-up), 68 s model load. Only 12 tiles were tested. Switching back to
SDXL straight after worked: `ae02tnk6`, an SDXL painters pass, finished 12/12 in
83.9 s with a normal picture.

## When it goes wrong

- Tiles disagree on colour. In `bk30mqa1` the foreground was ochre on one side
  and cool grey on the other, the sea bright blue at the edges and grey between,
  and an orange cloud stopped at a hard edge. Look for this before calling it done.
- A soft, smudgy view straight down (nadir).
- The look does not resemble the style picture: expected on this base model, not
  a fault of the call. Changing the picture changes little.
- A tile replaced by a miniature of the style picture's scene was an older defect,
  fixed before `bk30mqa1`; if it shows again, report it rather than retrying.

## Stopping and recovering

`cancel_run {"run_id"}`, then read `get_status` until it says `cancelled` before
other heavy GPU work. A lost reply is found with `list_runs`, not by submitting
again, which would start a second render.

## Undo

The result is a new render; the input file is unchanged, so going back means
using the input.
