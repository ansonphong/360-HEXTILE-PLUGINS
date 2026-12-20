# technique.style-variations
kind: technique
synopsis: Version 1 of a growing collection: seven different ways into a style, each with a tried example, so pictures do not all land in the same painterly place. How to word each, what failed, and how to tell that you are repeating yourself.

## What this is

A first set of routes, not a menu and not the limit of what works. `technique.commit-to-a-style`
says why a picture needs one definite look. This card is about finding one that is not the
look you always find. Models have favourite places (soft fantasy painting, golden haze, teal
and orange), and polite words like "beautiful, detailed" lead straight there. Start from a
different kind of question and you leave from a different door.

## Seven doors

All examples were used as the opening words of a 360 LoRA seed (SDXL, View360).

| Start from | Example that was tried | What came out |
|---|---|---|
| **Medium and tradition** | "traditional Chinese ink wash painting, flowing black ink on white paper, black, grey and bare white palette" | misty peaks, empty paper, one hand throughout |
| **Printing process** | "two-colour risograph print, coarse halftone dots, slight misregistration, fluorescent orange and deep blue on cream paper" | orange trees and river, blue rock, grainy ink |
| **Material the world is made of** | "layered cut-paper diorama, visible paper edges, soft studio light and shadow, cream, coral and forest green palette" | a tabletop world with real paper shadows |
| **Two things crossed** | "Japanese woodblock print of an alien planet, bold carved outlines, flat wood-grain colour, lime, magenta and black" | lime lakes, black peaks, the strangest of the set |
| **Lens and film** | "infrared film photograph, glowing white foliage, black sky, heavy grain, silver and charcoal tones" | white trees, dark river, a real photograph's calm |
| **Unfinished drawing** | "architect's pencil and watercolour study, loose construction lines, bare paper left showing, pale sepia and one blue" | thin line, pale wash, open paper |
| **An era's popular art** | "1980s fantasy paperback oil painting, jewel tones with dramatic rim light, amethyst, rose and emerald palette" | a glowing crystal cave |

Also tried and strong: "stained glass window art, thick black lead lines, glowing flat glass
panes, ruby, sapphire and gold palette"; "Studio anime background painting in gouache, clean
shapes, soft brushed clouds"; "retro vaporwave airbrush illustration, smooth neon gradients,
crisp glowing grid lines, hot pink, violet and golden yellow palette".

Four of the examples (risograph, woodblock, infrared, pencil) share one scene and one seed
and look like four different artists. The words did that, not the seed.

## One taken all the way

"I want something beautiful to look around in", then "go do it". Four roughs went through four
doors: a landscape photograph, a woodblock print, a fantasy paperback painting, cut paper. Each
had its own place too, so the choice was between four worlds and not four versions of one. The
painting won because it had depth in every direction. The person called the result amazing,
"a great style and method" (`ywdd16tj`, 8192 wide, SDXL).

What held it together, as it was done:

- The same three style texts opened the rough, the pass and the repair: "1980s fantasy
  paperback oil painting", "rich visible brushwork", "amethyst, rose and emerald palette".
- Every other text spoke only of the place. The global prompt carried the light ("blue dusk, soft
  moonlit mist, rose sky glow"). Six directional prompts were written from looking at the rough:
  what is really at each yaw, plus straight up and straight down.
- One pass of 12 tiles at 0.60, Style lock 0, Post Process off. Big trees, a moon and lily pads
  are large shapes, which is what a 12-tile pass is good at; fine scree and dense glasshouse
  leaves suffered from it in other trials.

It is one picture. Take the way of working from it rather than the purple forest.

## One style, several worlds

Asked for "a series of beautiful alien worlds, with various terrain and colours, following this
style", with a cut-paper picture, an agent first put the picture into words: "layered cut-paper
diorama", "folded card shapes with visible paper edges", "soft studio light and shadow". Those
words never changed. The palette and the place changed completely: violet mushroom lake, mustard
desert, coral ocean, ice and lime volcanoes. All sixteen roughs looked like one artist's series,
and the two finished worlds still did (`rxc2nkkp`, `7f5kf561`). Naming the *things* as paper too
("folded card glaciers", "paper lava rivers") went with that; it was not
tried without.

So a reference picture can travel as words, without a style tool. Words carry the
kind of picture, not one artist's exact hand, and no tool here promises that either: the style
picture in `hextile.edit.telestyle` has only a weak pull. Say so if a faithful match is asked for.

## What the good ones share

- They name **what it is made of**, **how the marks behave** and **a few colours by name**.
  Any order, any number from two to four; a style that needs no palette can skip it.
- The negative prompt shuts the nearest wrong door: "photograph" for a painting,
  "painting, illustration" for a photograph, "colour" for ink. Klein and Flux Schnell
  never use one; Z-Image Turbo only when guidance is above 0.
- The style words say nothing about the place, and the place words say nothing about style,
  with one exception, next.

## When a material will not take

"A world knitted from thick wool, visible stitches", followed by "a river valley, rocky hills,
a few trees", gave an ordinary photograph of a valley. The plain nouns won. The same style
followed by "knitted wool hills, yarn trees, a blue yarn river, felt clouds" gave a knitted
world. So for a world made of something, make the **things** out of it, in the seed and in
the directional prompts.

It is not a cure for everything. "Light painting in darkness, trees made of light trails" gave
a normal night photograph both times; "long-exposure" pulled it there.

## Words that get painted

A style word that names an object can turn into the object. "Dry calligraphic brushstrokes"
was fine on SDXL and SD 2.1, and FLUX.2 Klein wrote large characters across the water.
"Palette knife strokes" once put painting tools on the rocks with SD 2.1. If it happens, describe
the mark instead: "dry broken black strokes".

## Are you repeating yourself?

Look at your last few pictures. Same light, same two colours, same softness? Then change the
door, not the adjective. Useful pushes: take away a colour, make it flat, make it unfinished,
make it from something humble, move it fifty years. Let scouts use different doors when the
style is open (`technique.scouts-that-differ`), and once the person picks, stay there: every
pass of that picture carries the same words.

## Honest limits

The first set: one seed model, one or two pictures per style, judged by eye. The person liked the variety and
the consistency of the first set. Later passes were tested on ink, paper, vaporwave, a fantasy
painting and night and dawn photographs only (see the model cards). Add to this collection what you and the person discover.
