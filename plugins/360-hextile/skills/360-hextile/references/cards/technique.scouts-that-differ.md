# technique.scouts-that-differ
kind: technique
synopsis: Several seeds of one prompt give several versions of one idea, not several ideas. How to tell which you need, and what to change in the words when you want scouts that really differ.

## What happens

A batch of scouts from one prompt changes the random start and nothing else. In two
real batches that gave much less variety than four pictures suggest:

- `9aef7d0f`, a redwood creek at dawn: four forests with the same arrangement, the
  same light and the same sense of scale. The creek bent differently.
- `67dccf5d`, a stormy coast: four rocky shores under the same sky, seen from the same
  height.

Each batch had a best one, and picking it was worthwhile. But the choice was between
versions. If the idea itself was wrong, all four were wrong.

## Two different needs

**The idea is settled.** The person has said what they want and you want the best take
of it. One prompt and a few seeds is right. What you compare is craft: the clearest
path for the eye, the best light, the fewest mistakes.

**The idea is open.** The person said "something beautiful with mountains" and you do
not yet know what they mean. Seeds will not find out. Write prompts that disagree.

## What to change

Change the things a viewer would name first when telling two pictures apart:

- **Arrangement**: enclosed by walls, or open to a far horizon; standing among things,
  or above them.
- **Light**: where it comes from, how hard it is, what time it feels like.
- **Scale**: what is close enough to touch, and how small it makes the viewer feel.

Swapping one adjective or one species of tree gives you another version, not another
idea. A simple check: if one short sentence describes all the scouts, they are versions.

Two later runs did this, eight scouts each, with new words per idea and three or four media
among them: a glasshouse became a moonlit aisle, a round palm house, a pond under a fallen
roof; a mountain pass became a bare saddle, a sea of cloud, a tarn in grass. Runs of the same two
scenes with one prompt and four seeds gave four layouts of one look. That is the right tool
once the look is settled, and a narrow one before.

## What goes wrong in scouts

- **The drawn ones can stop being a place.** "Botanical lithograph", "woodblock print" brought
  the sheet of paper along: margins, a caption, a flat row of arches (`1497f394`, `a7e785ac`).
  Frame, border and margins in the negative prompt are worth trying. If the space falls flat, take
  the space from a photographic scout and bring the medium in with a 12-tile pass
  (`technique.commit-to-a-style`). Do not give the medium up just because its scout was flat.
- **Night turns into day** when the prompt is full of green plants and only "moonlight" says
  night: three of eight did. Black in the palette and a dark storm sky held it (`92979c7c`).
- **A moon comes back twice**, also when you write "one small moon" (`ee9d9117`). Pick the
  scout with one, or repair it later with a Spot.
- **"Inside" is sometimes ignored**: two of eight showed the house from outside. Saying
  what is overhead and underfoot is worth trying; one set did, with no comparison to tell if it helped.

## Showing them

Say what each scout is betting on, not which is prettiest: "this one is about the
height, this one is about the light". The person can then answer with a reason, and
the reason is worth more than the pick. `hextile.lora360` covers making the scouts.
