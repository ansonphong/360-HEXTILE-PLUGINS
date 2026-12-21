# technique.poles-and-seam
kind: technique
synopsis: Why straight up, straight down and the left-right edge need their own look in a 360 picture, what goes wrong at each in Hextile, and which repair fits: usually a Spot, sometimes De-Pinch, often nothing.

## Why the panorama hides it

In the flat panorama the whole top row is one point overhead and the whole bottom row
is one point underfoot. A fault there is stretched into a soft band that looks like
nothing. In a headset or a dome it is a knot at the viewer's feet or a hole above
them. The left and right edges are the same line, so a break there is split in two.

Only a view that looks in those directions shows the truth. The around view has both.

## What has been seen

- **Straight down** is the usual trouble. On `6fvz672v`, after a tile pass, it was a
  twisted knot of melted rock. On four other scenes (`v5sk023e`, `prwfwf6v`,
  `k7b1fhkm`, `tj7jyz9m`) the stray objects were almost all on the ground near it.
- **Straight up** fails more quietly: small dark holes in the cloud on `6fvz672v`. The
  other four had no stray objects up there.
- **The seam** was sound on all four of those scenes. Look at it, but do not expect to
  have to fix it.

## Which repair

**A Spot** (`spot`) repaints what is there. On `6fvz672v` one Spot straight down, wide
enough to take in the whole knot, turned it into clean boulders. The prompt said what
is seen from directly above. A prompt about the whole scene asks for a horizon where
there is none.

**De-Pinch** (`hextile.edit.depinch`) moves pixels and paints nothing. It is for a
picture squeezed toward the pole, not for a muddled one. On `knemy9sf` it was used on
the sky, which was not squeezed, and it dragged the horizon down. Used on the ground
afterwards it left the knot as it was. If you cannot see a pinch, it will make one.

**Nothing** is often right. Soft cloud overhead or plain sand underfoot needs no
repair, and each repair is a chance to add something worse.

## Judging a pole before repairing

The 0–3 severity scale and the pole loop are in `hextile.edit.depinch`; look
straight up and down (yaw 0, pitch ±90, fov 90):

- 0 clean, 1 a faint ring or swirl you notice only looking for it (leave it),
  2 a clear swirl with a small knot, 3 a dark knot with streaks or a painted
  shape where everything meets.
- Use De-Pinch when a compressed cap needs to spread. Use radius at or below
  0.4 when the horizon must stay untouched. On LatentLabs A4 south alone,
  0.8 / 3 / 0.6 improved the swirl and the horizon looked level. Compare the
  pole and the horizon with the parent before keeping a result.
- For one painted dot that needs repair, a targeted Spot is a candidate. On
  C1 north, pitch -90, fov 90, strength 0.75, the original style words plus
  "even pale grey sky" removed the dot and left a soft haze in kept variation
  `e1918312cc75`. The narrower Spot trials left a dark centre. T3 `drp4hs8e`
  softened the dot when a whole-sphere pass was useful. Clone Spot remains
  untested and requires the person's yes.
- Radius is a share of the whole image height from that pole (0.5 = horizon,
  1 = far pole). Radius 1 moved the horizon in the earlier trial. Then check
  the other pole.

## When to do it

After the last pass that covers the whole sphere, because that pass will repaint the
poles too. Before grain or other Post Process effects, so the repair gets the same
finish as the rest.

If the person will only ever crop a flat picture from the horizon, the poles may not
matter at all. If it is for a dome, overhead matters most. Ask yourself where the
viewer will look.

See also `technique.tile-blending`.
