# technique.more-tiles-less-strength
kind: technique
synopsis: What tile count and strength each do in a tile pass, why they trade against each other (few tiles and higher strength build structure, many tiles and lower strength adjust detail), and how to set the template.

## The two controls

**Tile count** sets how much of the sphere each tile sees. At 12 tiles a tile is
large and usually holds land, horizon and sky together, so it has the context to
reshape the scene sensibly. At 42 or 72 tiles a tile is small. Many tiles hold only
sky, only ground or only one wall, and know nothing of the rest.

**Strength** sets how far each tile may move away from its input. Low strength keeps
what is there and refines its surface. High strength lets the model repaint.

The two multiply. A tile that sees little and is allowed to change a lot has room to
invent things its neighbours disagree with. So the rule of thumb is: as
tile count goes up, strength comes down. Few tiles at higher strength build
structure. Many tiles at lower strength adjust detail.

## What the trials showed

One coastal scene, SDXL (the Inpaint model), 6400x3200, the whole scene in the global prompt, no
directional prompts (record `trials/1.4`, eye check `eye-b`):

| run | tiles | strength | layout | detail gained | objects in the sky |
|---|---|---|---|---|---|
| `mea0hhfr` | 12 | 0.50 | mostly kept | some | none |
| `stfbvkhv` | 12 | 0.70 | loosely kept, re-authored | strong | none |
| `vtteamwy` | 72 | 0.30 | kept | little | about 7 |
| `51v1pgw3` | 72 | 0.45 | kept | some | about 13 |
| `k41c2vzc` | 72 | 0.50 | mostly kept | some | about 17 |

What to take from it:

- 12 tiles at 0.70 rebuilt the scene: new islands, villages and walls. That is
  structure work, and big tiles can carry it without painting into the sky.
- 72 tiles kept the layout better than 12 tiles at 0.50, even at 0.50. Small tiles
  change texture more than composition.
- At 72 tiles, ghost objects rose with strength. Small tiles plus high strength plus
  a subject-heavy prompt is the worst combination. The prompt side of this is in
  `technique.prompts-for-tile-passes`.
- Repeated subjects grew with strength at both tile counts (about 4 lighthouses at
  12 tiles and 0.50, about 6 at 0.70, where the input had 2).

Four more scenes at 72 tiles and 0.45, SDXL (forest `v5sk023e`, city `prwfwf6v`,
canyon `k7b1fhkm`, hall `tj7jyz9m`): layout kept in all four, real detail gain on
rock, bark and windows, no tile patches or seams. Some 1:1 softness on fine foliage.

Small strength changes at a high tile count do not reliably clean a pass. On the
city scene, same seed, 72 tiles: 0.45 (`prwfwf6v`) left a toy car on the road;
0.40 (`8kx1m8rs`) removed the car but left a smudge and a short stub; 0.40 with
guidance 5 (`yspf4q83`) brought the car back. Between 0.45 and 0.40 the ghosts moved
around rather than went away. Their cause was the prompt, so a small strength change
was not the lever that mattered.

The same kind of scene, two ways, from 1600x800 scouts: 12 tiles at 0.50 (`h51etafz`) gave
crisp ferns and one firm style, but leaves and stones grew too large and the place turned
sparse; 72 tiles at 0.38 (`hv3jprjg`) kept the scale and the crowding, and stayed softer and
hazier. In these two, few tiles redrew shapes and many tiles filled them. For a crowded scene, compare
the first pass with the upscale: if things have grown, going back to the upscale with many tiles
beats polishing the wrong shapes.

## What the person's kept renders show

From nine finished renders (`history/formulas.md`):

- Structure was built at 12 tiles. All nine used the 12-face Dodecahedron, seven of
  them for every diffusion step.
- `p948x4cn` (SDXL) is the clearest case of the rule: 12-tile faces at 0.75 first,
  then 12-tile faces at 0.33 to 0.5, then 42-tile faces mostly at 0.15 to 0.33 (six of eight; two at 0.5).
- FLUX.2 Klein passes sat at 0.42 (26 of 55) or 0.5 (28 of 55). Those are
  old-curve numbers, from before the app changed how Klein reads strength (below);
  on today's curve they are roughly 0.6 and 0.7. SDXL ranged from 0.15 to 0.75,
  mostly 0.5. Strength numbers do not carry across models.
- Not every render follows the rule. `zrb8qk7c` (Klein, old curve) ran 12 tiles at 0.5, then
  42 tiles also at 0.5. Treat the rule as a direction, not a law.

## FLUX.2 Klein: strength means something else

Klein's strength sets how much noise each tile starts from, and its mapping is not
SDXL's. Today the app starts a Klein tile from 1 − (1 − s)² noise: 0.25 starts at
about 44%, 0.35 at 58%, 0.45 at 70%, 0.6 at 84%, 0.7 at 91%, and 1.0 from pure
noise. So a Klein number is still a bigger change than the same number on SDXL, and
the numbers do not carry across, but low strengths now exist. The default is 0.7;
the app's Klein preset row runs 0.35 (finish), 0.5, 0.6, 0.7, 0.75, 0.8 and 1. The
per-model strength table and the measured-runs table live in the tool card
`tile-pass`.

Older Klein numbers mean something else. Before this change Klein read strength as
a step on a fixed 8-step ladder: 0.42 started from about 85% noise, 0.5 from about
91%, and nothing started below about 58%. An old 0.42 is roughly a new 0.6, an old
0.5 roughly a new 0.7, so kept renders and notes from that time need translating.

Why the noise level matters, from old-curve runs on the coastal scene:

- 12 tiles at 0.50 (`168rgn3c`, 35 s): smooth sky, strong structure. Each big tile
  still holds horizon, so it has something to hold on to.
- 72 tiles at 0.42, Post Process effects off (`qq6aapdr`, 170 s): tile-shaped flat
  patches in the sky, strongest looking straight up, plus ghost houses; 17.2% of sky
  pixels changed. The same patches appeared with a light-and-style-only prompt
  (`gpnsb2fw`), so the prompt added only the houses. A small sky tile has nothing to
  hold on to from that much noise.

New-curve runs, same scene, seed and prompt, 72 tiles:

- 0.25 (`m4wernar`): sky clean, 0.1% of sky pixels changed; ground softer than the
  input.
- 0.35 (`rdt0j2mf`): sky clean, 7.0% changed; ground softer than the input.
- 0.45 (`0rbwghxt`): sky nearly clean, 7.5% changed; ground about equal to the input.

- 0.5 (`eq7zanft`): faint arcs and a smudge straight up, 9.1% changed; ground only
  slightly richer. So the limit on this scene sat near 0.45.
- 0.6 (`wvt4z8qr`): ground clearly gained detail, but the sky trouble came back:
  tile-shaped arcs and a broken patch straight up, 19.8% changed.

And at 12 tiles, 0.7 (`rd85pj1c`): the richest ground of all these runs and one
coherent evening sky, with one small village left floating in a cloud. With subjects
moved into directional prompts, on a sister input (`vy42zb73`), the same 12 tiles and
0.7 left nothing floating and gave the strongest ground gain measured here. The same
move at 72 tiles and 0.4 (`k79ma05f`) kept the sky clean and added almost nothing.

On this one scene, the noise level that adds detail and the noise level that keeps
open sky clean did not overlap at 72 tiles. At 12 tiles they did. In the person's kept
renders too, Klein ran at old 0.42 and 0.5 on 12-tile faces. For a many-tile
finishing pass on a scene with open sky or plain surfaces, SDXL is the tested choice
(four scenes at 72 tiles and 0.45, above). Too low is also a fault: SDXL Base at 72
tiles and 0.30 (`5d3s3bj2`) came out softer than its input. Whichever model runs many tiles, the
views straight up and straight down are where tile trouble shows first.

## Reading a result

- Layout drifted, subjects moved or multiplied: too much strength for the job. If
  you wanted detail, the strength or the tile size is doing structure work.
- Layout held but nothing gained: too little strength, or tiles too small to add
  anything at this canvas size.
- Small objects in sky, road or floor: many tiles, a subject in the global prompt,
  and strength high enough to act on it.

Look at close views of plain areas, not only the panorama. Small ghosts hide there.

See also `technique.tile-blending`.

## Setting the template

The template is set by two fields under `hextile` that must agree:
`template` (the name) and `template_id`. Changing only the name is not enough: a
run that sent `template: "Dodecahedron"` alone kept the workflow's 72-tile id and
rendered 72 tiles (`k41c2vzc`). Send both. Check the tile count in the
`validate_config` estimate before running.

| tiles | `template` | `template_id` |
|---|---|---|
| 12 | `Dodecahedron` | `tpl_4BC9D3DN` |
| 32 | `Truncated_Icosahedron` | `tpl_6R7EYYYD` |
| 42 | `Chamfered_Dodecahedron` | `tpl_PS3QNB0N` |
| 72 | `Goldberg_GP_2_1_72` | `tpl_B7JK77R8` |

More tiles also means more time: on the trial scene 12 tiles took about 70 to 77 s
and 72 tiles about 233 to 340 s, at the same size and model.

## When this stops applying

A different model has its own strength range; judge by its own results. A loose or
graphic look may want fewer, stronger passes. The person's stated preference
outranks every pattern here.
