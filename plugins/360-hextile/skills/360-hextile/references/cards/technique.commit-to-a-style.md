# technique.commit-to-a-style
kind: technique
synopsis: Every picture commits to one definite style, photoreal included, written as several short Style Prompts that lead the prompt and stay word for word the same in every pass. What to choose when nobody says, and what Style lock really does.

## Why commit

A sphere is painted in many separate tiles. Each tile fills whatever the words leave
open with its own guess, and the guesses average out to a grey middle: half photo, half
painting. A definite style closes that gap. It is what makes the sky, the cliff and the
ground look as if one hand made them.

Photoreal is a style too, and needs the same commitment: which camera, which light,
which film. "Realistic, beautiful, highly detailed" commits to nothing.

## Several Style Prompts, one look

Put the style in `prompt.styles`, two to four short entries that agree, each settling a
different question:

- **Medium**: what it is made of. "1950s gouache travel poster", "large-format photograph".
- **Handling**: how the marks or lens behave. "flat shapes with crisp edges", "deep focus, fine grain".
- **Palette**: named colours. "limited palette of teal, coral and cream".
- **Finish or mood**, if it adds something: "matte paper texture", "quiet and still".

```json
{"prompt": {"global": "golden hour, long shadows",
  "styles": [{"text": "1950s gouache travel poster"}, {"text": "flat shapes with crisp edges"},
             {"text": "limited palette of teal, coral and cream"}]}}
```

Entries that fight ("photograph" with "thick impasto") put you back at the average. So
does a global prompt that names another medium.

## Where the words go

The engine puts the style words of enabled LoRAs and then the Style Prompts at the very
start of the prompt, before the global and directional text. Early words count most, and
SDXL and SD 1.5 / 2.1 cut everything past about 77 tokens (some 50 to 60 words), so a
short style and short prompts keep both the style and the subject inside.

- The global prompt holds what else is true everywhere: light, weather, time of day.
- Directional prompts name only what is there. They already hear the style.
- Carry the same entries, word for word, through every pass. Reworded, the look drifts.
- A 360 LoRA seed (`generate_seed`) has no Style Prompt: start its one prompt with the
  same words, so the passes that follow agree with it.

## Semantic blend and Style lock

`prompt.blend.semantic` (on by default) mixes directional prompts as weighted meanings,
and the Style Prompts are part of every one of them. It works on SDXL, SD 1.5, SD 2.1,
SD 3.5, Flux Schnell and FLUX.2 Klein. Z-Image, Qwen and Chroma hear the style as
plain leading text.

`prompt.blend.anchor.lock_strength` (Style lock, 0 to 1) pulls every tile away from its
own directional prompt toward one shared meaning. It is not a style volume knob:

- **0** is the place to start: the Style Prompts are heard in full. The builtin
  `painters-pass` ships 0.25, so send 0 yourself.
- Raising it has not helped yet. On pictures already in their style, 0.5 looked the same as
  0. Pushing oil paint onto a photo-like coast with SD 2.1, 0.6 took the paint away, with the Style
  Prompts in the target or a plain one (`ha9ec99r`, `xps0vazc`). At 1
  SDXL, SD 1.5 and SD 2.1 say the same thing in every tile; Flux Schnell and SD 3.5 are pulled
  only in part.
- With the lock above 0 and a style as its target, `anchor.suppress_subjects` (on by default)
  also pushes people and faces away, on models with a negative prompt and guidance above 1. Turn it off for a scene
  with people. Klein has no Style lock.

The controls work best as a set: Style Prompts say how everything looks, the global prompt
says what is true everywhere, six or so directional prompts say what is where, and the blend
joins them so neighbouring tiles agree. `technique.prompts-for-tile-passes` covers the aiming.

## Put the style into the picture first

This matters more than any setting. Where the seed was born in the style, every later pass
held together in all directions: ink, cut paper, vaporwave, a night photograph, on SDXL, Klein
and SD 2.1. Where a many-tile pass had to bring in a new style, some tiles took it and their
neighbours did not. So start the seed with the style words, or change the medium with
a strong 12-tile pass, and only then refine with many tiles.

"Make it in this style" is then: turn their words into Style Prompts, put them into the
picture (a new seed, or 12 tiles on the picture they have), look, and finish with the same
words. The two can come from different places: when a drawn seed falls flat, a photographic
one may hold the space better, and a 12-tile pass around 0.6 can turn it into paint or print
(`61t3kdf3`, `g5rzpzw5`). To strengthen a style, make the words more definite before raising the strength.

## When the person names no style

Choose one that suits the scene, say it in a line, and go (`technique.style-variations`
has several different ways to find one). Make it a choice someone
could love or dislike; that is how you learn their taste. Vary it between pictures, and
let scouts differ in style when the style is the open question. Range widely, for example:

- large-format landscape photograph, deep focus, cool dawn light
- 35 mm night photograph, wet streets, sodium and cyan
- Hudson River School oil painting, luminous haze
- gouache travel poster, flat shapes, three colours
- Japanese woodblock print, bold outlines, indigo and vermilion
- ink and watercolour sketch, bare paper in the lights
- papercraft diorama, layered card, soft studio light
- 1970s science fiction paperback cover, airbrushed gradients

These are starting points, not a menu: invent better ones for the scene. Notice which
they keep, lean that way next time, and still offer a surprise. Offer to save a liked
style as a preference; save it only on a yes. Within one picture or series, never vary.

## What the trial showed

One coastal scene, SDXL Base, 12 tiles, strength 0.60, seed 7, the three Style Prompts
above, six directional prompts, 8192x4096:

- `v8pgf787`, an older engine that dropped the styles: a soft photo-painting mix, none
  of the poster's shapes or palette.
- `2zzt2jax`, styles heard, Style lock 0: flat painted shapes, teal water, coral roofs
  and clouds in every direction including straight up and down. The person loved it.
- `43rye6dv`, the same with Style lock 0.25: no more style than at 0. A house on the
  cliff disappeared and a spare moon appeared.

That was one scene, one style, one model. The bold pass also rewrote details
(a palm on top of a tower, a bird in the sky), which is strength at work, not style.
