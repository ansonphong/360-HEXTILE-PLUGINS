# example.restyle
kind: example
synopsis: One lighthouse village turned into a soft oil painting three ways. TeleStyle kept the layout; the SDXL and Klein passes were handsome but changed the place. What the faithful one still got wrong.

## What was being made

An existing panorama, a cliff village with lighthouses, asked for as a soft
impressionist oil painting. The place had to stay the same place. The same input was
restyled three ways and the results compared side by side.

## What happened

- `hextile.edit.telestyle` (`bk30mqa1`): the cliff, the towers, the boats and the
  horizon all stayed put, and the sky and rock took on brushwork. This was the only
  one of the three that was still the same village.
- `tile-pass` with SDXL (`gp3pqt83`): soft and pleasant, but it invented lighthouses
  and houses that were never there.
- `tile-pass` with FLUX.2 Klein (`tvszdcwq`): the crispest picture, closer to
  illustration than oil, with small islands painted into the sky.

## Why TeleStyle fitted this request

A tile pass repaints from a description. To change the medium much it needs room to
move, and with that room it also moves the subject. TeleStyle is given the picture
itself to restyle, so the layout is what it holds on to.

If the person had asked for a new scene in the spirit of this one, the answer would
have been different, and the Klein picture might have won.

## What was looked at, and what was wrong

The panorama looked finished. The around view showed that neighbouring tiles had not
agreed on colour: ochre ground beside grey, blue sea beside grey, and a soft edge
through the sky where a painted part met a plain one. Straight down was smudged.

The style picture supplied as a guide had little visible pull. The written
description did most of the work.

So the honest report was: the layout is kept, the paint is real, and the colour is
uneven. That gives the person a choice between accepting it, trying again, or
repairing places with `spot`.
