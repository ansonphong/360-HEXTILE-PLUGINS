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
invent things its neighbours disagree with. So the author's rule of thumb is: as
tile count goes up, strength comes down. Few tiles at higher strength build
structure. Many tiles at lower strength adjust detail.

## What the trials showed

One coastal scene, SDXL, 6400x3200, the whole scene in the global prompt, no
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

## What the author's kept renders show

From nine finished renders (`history/formulas.md`):

- Structure was built at 12 tiles. All nine used the 12-face Dodecahedron, seven of
  them for every diffusion step.
- `p948x4cn` (SDXL) is the clearest case of the rule: 12-tile faces at 0.75 first,
  then 12-tile faces at 0.33 to 0.5, then 42-tile faces mostly at 0.15 to 0.33 (six of eight; two at 0.5).
- FLUX.2 Klein passes sat at 0.42 (26 of 55) or 0.5 (28 of 55). SDXL ranged from
  0.15 to 0.75, mostly 0.5. Strength numbers do not carry across models.
- Not every render follows the rule. `zrb8qk7c` (Klein) ran 12 tiles at 0.5, then
  42 tiles also at 0.5. Treat the rule as a direction, not a law.

## FLUX.2 Klein: strength means something else

Klein turns strength into a position on its own 8-step schedule, and that schedule
stays noisy until its last step. Measured on the current engine: 0.42 starts from
about 85% noise, 0.5 from about 91%, and no strength starts lower than about 58%.
SDXL at 0.45 starts far lower. So a Klein strength is a much bigger change than the
same number on SDXL, and the numbers do not carry across.

What that did in recorded runs on the coastal scene:

- 12 tiles at 0.50 (`168rgn3c`, 35 s): smooth sky, strong structure. Each big tile
  still holds horizon, so it has something to hold on to.
- 72 tiles at 0.42, Post Process effects off (`qq6aapdr`, 170 s): tile-shaped flat
  patches in the sky, strongest looking straight up. The same patches appeared with a
  light-and-style-only prompt (`gpnsb2fw`), so the prompt is not the cause. A sky
  tile has nothing to hold on to at that noise level.
- 72 tiles at 0.2 (`tbrkfvrf`): sky nearly smooth, but no detail gained on the ground.

The author's own example of a finishing pass is 72 tiles with Klein at about 0.42. On
the current engine that setting is not clean on open sky. In his kept renders Klein
at 0.42 and 0.5 was used on 12-tile faces, which is where it is proven. For a
many-tile finishing pass on a scene with open sky or plain surfaces, SDXL is the
tested choice (four scenes at 72 tiles and 0.45, above). If you use Klein at many
tiles, look straight up and straight down before keeping the result.

## Reading a result

- Layout drifted, subjects moved or multiplied: too much strength for the job. If
  you wanted detail, the strength or the tile size is doing structure work.
- Layout held but nothing gained: too little strength, or tiles too small to add
  anything at this canvas size.
- Small objects in sky, road or floor: many tiles, a subject in the global prompt,
  and strength high enough to act on it.

Look at close views of plain areas, not only the panorama. Small ghosts hide there.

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
