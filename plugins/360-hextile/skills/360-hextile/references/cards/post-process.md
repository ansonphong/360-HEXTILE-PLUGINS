# post-process
kind: tool
synopsis: Grain, texture and other non-live effects on a 360 still (also grading) through run_workflow with builtin post-process-still; gives a new render. For live colour grading of a render see the effects card; the input is untouched.

## First: is it a live effect?

Colour effects that `list_effects` shows (gradient map included) go on the render's own stack (`effects`
card): changed at any time, no new render, baked only by Commit. Use this card
for effects the stack cannot hold, which need Commit as their own step (here:
a run that writes a new picture), or when a separate graded render is wanted.
The run reads the file you give it, without that render's live effects; to keep
them, commit or export first.

## What it does

`run_workflow` with the builtin template
`post-process-still` (pipeline `edit`, mode `whole_image`) reads one image,
applies a list of effects over the whole picture at once and writes the result
as a NEW render with its own `run_id`. There are no tiles and no diffusion:
nothing is repainted; the default effect changes only colour and tone (other
effects, such as the film grain seen in kept renders, add texture; not tested
here). The input file or render is not touched.

By default the template applies one gentle effect, `brightness_contrast`, with
`brightness` 0.02, `contrast` 1.05 and `intensity` 1. Its own description:
"Gently brighten a still and add contrast across the whole image, without
tile processing."

## Use it when / not when

- Use it when the person asked for a look (brighter, more contrast, a colour
  grade) or has saved a preference for one.
- It is not a default finishing move. Do not grade a picture just because it
  is done; a grade the person did not ask for changes their image.
- Not to fix content, composition or seams; grading moves colour and tone, and
  some effects (such as film grain) add texture, but nothing is repainted.

## Needs

A readable input image file. The diffusion model is set to `passthrough`, so
no model is loaded. Runs share the render queue: in the trial the run waited
behind another render before it started.

## Takes and gives

Takes: `workflow_id` `post-process-still`, `origin` `builtin`, and `overrides`
with at least `input.path` (the template's path is empty, and a live run
refuses an empty path). Only `input.source` `file` was tested. Gives:
`{run_id, status: "queued", warnings}`, then a new render with its own output
file.

## Calls

- `run_workflow {"workflow_id": "post-process-still", "origin": "builtin", "overrides": {"input": {"source": "file", "path": "D:\\360-Hextile-Data\\output\\renders\\knemy9sf\\graph\\c3961a01110e.png"}}}`
  returned run `bvpc4z2c`, which completed in 6.9 s once it left the queue.
- `validate_config` with the same arguments, or `run_workflow` with
  `dry_run: true`, merges and checks without rendering and returns the merged
  `config` and `warnings`.
- `get_status {"run_id", "wait_s": 25}` until it ends; on `completed` it gives
  `output_path`, `output_width`, `output_height`.
- `cancel_run {"run_id"}` stops a queued or running grade.

## Controls

- `post_process.hooks`: the list of effects. Overrides merge into the template
  piece by piece, but a list is replaced whole: sending `hooks` replaces every
  effect, so send the full list you want, the default effect included if you
  want to keep it.
- `brightness_contrast` sliders: `brightness` -1 to 1 (0 is no change),
  `contrast` 0 to 2 (1 is no change), `intensity` 0 to 1 (how much of the
  effect is mixed in).
- Only the default effect at its default values was tested. Other values and
  other effects were not tested.
- Output size: the template declares 2048x1024 and is labelled 2K, yet the
  trial output was 6400x3200, the input's own size. The whole-image path writes
  the input's size; whether an `output` size override changes that was not
  tested. Tested on a 6400x3200 picture, not 8K.

## Cost

6.9 s for a 6400x3200 input after the queue cleared, with the default effect.

## When it goes wrong

- The trial run's reply carried the warning "Model 'passthrough' is not a edit model.
  Defaulted to the edit pipeline default." The run still completed and wrote
  its output, so in the trial the warning was harmless. Mention it if the
  person sees it.
- Check the real size with `output_width` and `output_height` rather than the
  template's declared size.
- How the graded picture looked was not recorded; with brightness +0.02 and
  contrast 1.05 the change is meant to be slight. Compare the output with the
  input before telling the person it looks better.

## Stopping and recovering

`cancel_run` stops it; read `get_status` until it says `cancelled` before
starting more GPU work. `run_workflow` has no request id, so after a lost
reply do not submit again, which would start a second render. Look for the run
first with `list_runs`.

## Undo

A grade is a new render, so undo is simply using the input, which is
unchanged. Keep the input path or render id and version next to the new
`run_id` so you can return to it.

See `effects`, `technique.finish-with-post-process` for the measured finishes and `GET /api/post-process/hooks` as the live source for current effect IDs, parameters, defaults, ranges and events.
