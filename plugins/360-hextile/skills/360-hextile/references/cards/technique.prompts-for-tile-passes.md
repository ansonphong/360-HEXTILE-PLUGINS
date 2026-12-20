# technique.prompts-for-tile-passes
kind: technique
synopsis: Why a scene description in the global prompt paints small ghost subjects into sky, road or floor tiles, how to keep the global prompt truly global, and how directional prompts put subjects where they belong.

## The mechanism

In a tile pass every tile is repainted on its own, and every tile hears the global
prompt. A tile does not know where it sits in the scene. A tile that sees only
cloud, open road or bare floor still gets "lighthouse, fishing boats, parked
scooters, brass lamps", and the model obliges at the scale of that tile. That is
where miniature lighthouses in clouds, toy-size cars on a road and lamps lying on a
marble floor come from.

Two things make it worse:

- **More, smaller tiles.** A large tile usually holds some land or horizon, so a
  named subject lands somewhere sensible. A small tile is often all sky or all
  ground, with nowhere sensible to put it.
- **Higher strength.** The more a tile may change, the more room it has to invent.

Measured on one coastal scene, SDXL, the whole scene in the global prompt and no
directional prompts (objects counted in reduced views, so these are lower bounds):

| tiles | strength | objects in the sky |
|---|---|---|
| 12 | 0.50 | none |
| 12 | 0.70 | none |
| 72 | 0.30 | about 7 |
| 72 | 0.45 | about 13 |
| 72 | 0.50 | about 17 |

At 12 tiles the subjects still multiplied, but on the ground: about 4 lighthouses
at 0.50 and about 6 at 0.70, where the input had 2.

## What belongs in the global prompt during a tile pass

The test: is it true in every direction? Light, time of day, weather, medium, style,
mood and palette usually are. A lighthouse, a car, a creek or a lamp exists in one
place. It belongs in a directional prompt aimed at where it is, or nowhere: at
low to moderate strength a pass usually keeps what the input already shows without
being told (at 72 tiles and 0.30 the trial scene kept its cliff, village and boats).

A seed prompt does a different job. It describes the whole scene once, for one
image. So the words that made a good seed are usually the wrong global prompt for the
tile passes that follow. Reusing them is the easy mistake. The style words are the
exception: carry those over unchanged. Each tile is painted separately, so the style
phrase they all hear is what makes them agree, and a pass that says "photograph" over
a "painterly" seed pulls the look apart. Subjects leave the global prompt; style stays,
best as Style Prompts, which lead every tile's text (`technique.commit-to-a-style`).

This is a risk to weigh, not a rule. A 12-tile structure pass at high strength,
meant to rebuild the scene, may want its subjects named, because its tiles are big
enough to place them. A 72-tile finishing pass at low strength almost never does:
its tiles are small, and its job is texture, not content.

## Directional prompts

A directional prompt is a short prompt tied to a direction on the sphere. Each
tile hears the ones near it, weighted by how close they are. They go in
`overrides.tiles` of `run_workflow` (a sibling of `overrides.prompt`; the array
replaces the workflow's own list whole), one entry each:
`{"id": "h0", "yaw": 0, "pitch": 0, "prompt": "small fishing village on a rocky sea cliff, lighthouse"}`.

- `pitch` is -90 straight up and 90 straight down, as everywhere in Hextile.
- `yaw` here counts from the seam, not from the front: a place seen at yaw 40 in
  `look_at_render` is a directional prompt at yaw -140 (see the Angles section of
  `make-360`).
- A sky entry at pitch -90 and a ground entry at pitch 90 give those tiles something
  true to paint ("open sky, scattered clouds", "rocky cliff top, grass, stone path")
  instead of leaving them only the global prompt.

What the engine does with them by default: on SDXL, SD 1.5, SD 2.1, SD 3.5, Flux
Schnell and FLUX.2 Klein the directional prompts are blended as weighted meanings
(`prompt.blend.semantic`, on by default), so a 10% weight really counts as 10%.
On every model, a horizon prompt spreads sideways along the horizon but reaches only
about 23 degrees above or below it, and a sky tile with no sky entry near it gets the
global prompt alone. Z-Image, Qwen and Chroma have no weighted blend: there the
directional text that reaches a tile is pasted in whole, so keep those prompts
plain and close to what is really there.

A directional prompt helps only where it matches the picture: aimed at the wrong
place, it paints its subject there. So its aim and words come from what is actually
there, seen with `look_at_render` (panorama and around views) or put into words by
`describe_image` (which needs the person's approval for GPU use; where its crop yaw
starts is not stated by the tool).

The one fully proven layout so far, tested as a whole rather than as a required
count: a global prompt of light and style only ("golden hour, warm low sun, long
shadows, painterly"), plus six directional prompts: sky, four horizon directions 90
degrees apart, ground. At 72 tiles,
strength 0.50, 8192x4096, the sky came out clean at full size and the lighthouse
stayed on its cliff.

## What the trials showed

- 72 tiles, 0.50, whole scene in the global prompt, old engine: about 17 objects in
  the sky (ghost lighthouses, towers, houses in cloud).
- Same scene with directional prompts on the old text-only blend: one ghost
  lighthouse about 37 degrees up. Narrowing the blend or raising the cutoff did not
  move it. Turning the weighted blend on removed it.
- Same scene, light-and-style global plus six directional prompts, current
  defaults: clean sky, subjects where they belong.
- The honest limit: four other scenes (forest, neon street, canyon, library hall),
  SDXL, 72 tiles, 0.45, current defaults, the whole scene description as the only
  global prompt and no directional prompts. The skies and ceilings were clean, but
  the ground got 9 small ghosts: a toy-size car on an open road, cables lying on the
  pavement, a trickle of water on "dry" sand, a lamp lying on the marble floor, a
  fern in a pit. Most sat near the bottom pole. The engine defaults protect the sky;
  they do not protect the ground from a subject-heavy global prompt.
- Settings did not fix those ground ghosts. On the street scene, same seed: lower
  guidance left the toy car (`nw17sg0a`), strength 0.40 removed it (`8kx1m8rs`),
  0.40 with guidance 5 brought it back (`yspf4q83`). It comes and goes by chance.
- The prompt layout did. Light and style in the global prompt, subjects in four
  horizon prompts: street clean (`j2krm4qe`), canyon down to two small marks
  (`58akk3xv`).
- Unnamed plain surfaces got invented on. The hall with no floor entry drew new sketch-like
  shapes across the marble (`w9brww5g`), worse than the first ghosts. Adding a
  ceiling entry and a floor entry ("polished patterned marble floor") gave a clean
  floor (`yf2rj5d8`). A floor left to a style-only global prompt gets invented on.
- Automatic captions per direction were no shortcut: looking straight up or down
  they made subjects up ("a stack of books", "a hand holding food"), which a sky or
  ground entry would then paint in. Entries written from looking at the pictures
  avoided that.

A pass over a wide mountain view with "distant hazy ridges" only in the global prompt and no
directional prompts painted two ghost ridges and a spare moon into the sky (`cxst0vmt`,
72 tiles at 0.38). Every tile hears the global prompt, also the ones that see only sky.

## Signs to look for after a pass

Small repeated copies of a named subject in smooth areas: sky, open water, road,
sand, floor, and especially around the bottom pole (look straight down). More copies
of the main subject than the input had. Something the prompt names but the scene
contradicts, like water on a "dry" riverbed. They are often small enough to miss in
the panorama, so look at close views of the plain areas.

## Cheap responses, and what each costs

- **Move the word out of the global prompt** (into a directional prompt where the
  thing really is, or drop it) and render again. Fixes the cause; costs a whole pass.
- **Lower the strength.** Fewer ghosts, but also less detail gained. At 72 tiles
  even 0.30 left about 7 objects with the subject still in the global prompt.
- **Repair with a Spot** (`try_edit` with `target {"kind": "spot", "yaw", "pitch",
  "fov"}`, a plain prompt such as
  "wet asphalt road" or "smooth marble floor"). Cheap and local, good for one to three
  ghosts; tedious beyond that, and it leaves the cause in place for the next pass.
