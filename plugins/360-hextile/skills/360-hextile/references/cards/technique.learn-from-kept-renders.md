# technique.learn-from-kept-renders
kind: technique
synopsis: How to read a person's kept renders (saved config and render graph) for the habits behind them: seed size, upscale, tile-by-tile structure work, light finishing, Spot repair, post effects last. Evidence of taste, not a formula.

## Why look at kept renders at all

A render someone kept and finished tells you more about their taste than any
prompt they type. It holds the models they trust, how hard they push each pass,
how many tiles they work at, and what they fix by hand. Reading it before you
start lets your work look like theirs instead of like a default.

The evidence behind this card is one study of nine finished renders by one
experienced user. Counts below come from that study. Another person's history
may look quite different; read theirs.

## What to read

- `get_render_config {"render_id"}` returns the saved config of the render's
  current version. It is one snapshot, and it is not always what the last pass
  ran with: in five of the nine renders the saved strength, seed, LoRA weight,
  styles or prompt differed from the last pass. Treat it as a hint.
- `call_hextile_api` with `GET /api/renders/<id>/graph` returns the render graph
  (used in the study; no named tool documents this route).
  Each node is one step (seed or import, upscale, transform, tile or spot pass,
  post-process, resize); in the study, the config fields seen on each node were
  the ones it actually ran with. Follow the chain from the head back to the
  first node: that spine is how the picture was made. Nodes off the spine are experiments that were not kept; they show what
  was tried and rejected, which is also taste.
- `look_at_render` shows the result and lists its versions, so you can see what
  each step changed.
- `list_runs` finds renders when you only know roughly what you are after.

On each pass node, note the model, strength, steps, template and tile count, the
LoRAs and their weights, the global, style and per-tile prompts, and whether it
was one face or a whole pass.

## What the study found, and why it tends to work

- **A small seed, then a large upscale.** Eight of nine began from a 360 LoRA
  seed at 1600x800, then ran Real-ESRGAN, usually 8x (historical: the upscale
  tool today offers 2x or 4x, and the result is input size x scale), before any
  repainting. A
  small seed is fast to scout and gets the whole-sphere composition right. The
  upscale gives the later passes a large canvas to add real detail into. If the
  person starts from their own image, there is no seed step to copy.
- **Structure built one face at a time.** Eight of nine refined the sphere face
  by face on the 12-face Dodecahedron, usually covering all twelve. That user's
  own account: several variations per tile (about four), judge them, keep one,
  move round the sphere. Twelve large faces each see enough of the scene to
  reshape it sensibly, and choosing per face lets a weak face be redone without
  touching good ones. Many faces carried their own short tile prompt describing
  what that face shows. Comparing variations per region carries the idea over;
  which one to keep is a taste call, and agents' picks between sound pictures
  proved unreliable (`make-360`, Judging), so the person's eye decides it.
- **Moderate strength, not a repaint.** FLUX.2 Klein passes sat almost only at
  0.42 or 0.5 (historical, old curve; roughly 0.6 and 0.7 today). SDXL ranged more widely, mostly around 0.5. These keep the
  composition and add detail. That user's rule of thumb: as tile count goes up,
  strength comes down; a finishing pass at a high tile count (42, 72 or 92) sits
  near 0.42 with Klein (old curve; roughly 0.6 today). Small tiles see too little of the scene, so high
  strength makes them invent things that disagree with their neighbours.
- **Spot for what is still unclear.** Four of nine added free Spot passes after
  the face work, aimed at places that looked random or muddled. Spot is local,
  so it repairs without disturbing a finished whole.
- **Effects last, chosen on purpose.** Four of nine ended with a post-process:
  film grain three times, a colour LUT once, split toning once. Effects went last
  because a diffusion pass after them can repaint over them; the gradient map
  below was put before diffusion on purpose. That user picks each effect for the
  look it gives, not by habit, so an effect is a taste choice for the person, not
  a finishing default. That user also described a gradient map before diffusion and again after it for wild
  colour; that was not in these nine graphs.
- **Small things that recur.** Differential diffusion was on everywhere.
  ControlNet, IP-Adapter and TeleStyle were off everywhere. Depinch at a pole
  appeared in four renders and a yaw offset in two, both to clean up or frame
  the sphere. Final sizes were 8192x4096 or larger.

## When these stop applying

- The person says otherwise. A stated preference outranks every pattern here,
  even one seen nine times out of nine.
- A different model. Klein and SDXL have different strength ranges; a model not
  in the history has no evidence here at all.
- A different look. These renders aim at a polished, detailed finish. A loose
  painterly or graphic image may want fewer, stronger passes.
- A different starting point. An imported image skips the seed; a video or a
  sequence works differently.

Favourites are evidence about one person's taste, gathered over time. They are
conventions, not a recipe. Say what you borrowed and why, so the person can
correct it, and let each new kept render update what you believe.

## Notes per model from what the person keeps and rejects

Treat a keep or rejection as evidence about that image. If the person
identifies the setting and use case they want remembered, record that context
and the render ID. Apply it as a starting point when the next request matches.
A render the person keeps, favourites or rejects is a deliberate verdict on a
model and its settings, and so is a remark like "nice settings" or "too much".

- When: the person keeps, favourites or rejects a render you made, or says what
  they think of one. Rely on what they did or said, not on what you think of the picture.
- Where: `save_agent_preferences`, key `model_notes.<pipeline>` (for example
  `model_notes.sd35`), value one line recording the job, the setting and the
  render id with context: "0.66 strength at guidance 10 as a finish (drp4hs8e)".
  Note `kept YYYY-MM-DD`, `favourited YYYY-MM-DD`, `rejected YYYY-MM-DD` or
  `said YYYY-MM-DD`.
- Keep it small: merged per model, keeping distinct use cases apart (a finish and a
  restyle are separate notes). A newer verdict replaces an older one only for the same
  setting and use case; the whole file must stay under 4 KB.
- Read when relevant: before a pass, read the notes for that model
  (`get_agent_preferences`, or the preferences that arrive with
  `get_live_context(view="focus")`). A note records the job, the setting and the
  render id with context; it is a starting point when the next job matches, not
  an override.

A note stays the person's. A pattern moves from notes into a card only through a
reviewed edit to that card, with the render ids as evidence, never straight from
one person's file.

## Boundaries

Reading a render changes nothing. Never edit, overwrite or delete the person's
kept renders to learn from them or to test an idea. Work on a copy or a new
render, and leave the originals exactly as they were.
