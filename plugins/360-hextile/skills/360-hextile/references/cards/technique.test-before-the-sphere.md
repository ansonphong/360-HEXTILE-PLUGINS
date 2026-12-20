# technique.test-before-the-sphere
kind: technique
synopsis: Try an idea on one tile or Spot before spending a whole pass on it. What a small test can prove, what it cannot, and how to choose the place so the answer means something.

## The idea

A whole pass takes minutes and repaints everything. One tile or one Spot takes seconds,
and the picture does not change until a variation is kept. One test is open at a time on a
render: starting another drops the drafts of the one before, so settle it first when the
person may want to compare. When you are unsure whether a prompt,
model or strength will do what you want, a small test answers it. When you are already
sure, go straight to the pass.

## What real tests showed

- **Nothing happened, and that was the answer.** On `vtteamwy` a small face was tried
  gently. The variations were hard to tell from the input. A whole pass that way
  would have spent minutes to change nothing.
- **A lot happened, and it was wrong.** On `4cd23mvb` a large face was tried more
  strongly. The variations reshaped the place, differed a good deal from each other,
  and neither showed what the prompt asked for. The prompt needed work before any
  pass.
- **The fault was in the tool.** Before the TeleStyle restyle in `example.restyle`,
  an earlier run had painted a new scene into every tile. Trying one tile on its own
  showed why in seconds: the style picture's subject was being copied in, not just its
  brushwork. It was fixed and proved on single tiles before the full run.
- **The same Spot on two versions chose the starting point.** A first pass had rounded a
  mountain's rocks into pebbles. One Spot, with the same place, words, strength and seed,
  was tried on that pass and on the upscale before it. The upscale took the detail better,
  so the second pass started there (`2gwh2ard`). Under a minute of tests, both discarded. They
  were two renders here; on one render, make the older version current first, or the Spot is refused.

## Choosing the place

Test where the idea is most likely to fail, not where it will look best. For a pass
over open sky, test sky: small tiles with nothing in them are where objects get
invented. For texture, test the nearest ground. An easy place proves only that easy
places work.

Match the test to the pass. A tile of the template you mean to use sees as much of the
scene as the pass will. A wide Spot sees more, and can succeed where a small tile fails.
`try_edit` lets you choose the place, prompt, pipeline, strength and seed (a
tile with its own saved strength keeps it); the tile template
and the rest come from the render itself. A 12-tile render cannot rehearse a 72-tile pass: a
Spot of about that size comes closer.

## What a test cannot tell you

- Whether neighbouring tiles will agree. Seams, uneven colour and repeated subjects
  only exist between tiles.
- Whether the rest of the sphere will hold. Sky, ground and horizon fail differently.
- How a different setup will behave. If the model, prompt or Post Process effects of
  the pass differ from the test, the test was about something else.

So a good test earns the pass, and does not replace looking at it afterwards.

## When to skip it

If the pass is short, or the settings have just worked on a similar scene, the test
costs more attention than it saves. `tiles` and `spot` cover how drafts work.
