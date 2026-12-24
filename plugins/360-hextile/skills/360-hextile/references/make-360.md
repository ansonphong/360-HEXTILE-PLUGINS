# Make a 360 and make it good

How a picture is usually made and why, the hard rules, and ways to think; not a
procedure. Tool facts (arguments, sizes, timings, limits) live in the cards: `get_guide()`
lists every guide and card; `get_guide(name="<id>")` reads one, such as `hextile.reframe`.

## How a picture is usually made

1. **A small seed, or an image brought in.** A 360 LoRA paints the whole sphere from
   one prompt (`hextile.lora360`), so composition and light are settled while cheap.
2. **Upscale** (`upscale`): the result is the input size x 2 or 4 (a 1600x800 seed at 4x
   is 6400x3200). It adds no detail; it gives passes a large canvas and makes a saved render.
3. **De-Pinch if a pole looks pinched** (`hextile.edit.depinch`, one named pole per call,
   north or south); it needs a saved render, so it follows the upscale. Offset
   (`hextile.edit.offset`) turns a misplaced subject or seam.
4. **Tile passes** (`tile-pass`; test one tile first with `tiles`) add real detail. Few
   tiles and more strength build structure; many tiles and less strength refine detail
   (`technique.more-tiles-less-strength`, `technique.prompts-for-tile-passes`).
5. **Repairs** (`spot`, or one tile with `tiles`) for what is still unclear: local, though
   one recorded keep returned a smaller whole picture (cause unknown); check the size after.
6. **Post Process and output.** Grade (`post-process`) only when the look asked for
   needs it; effects go last because a later pass would paint over them. For live colour on the
   render itself (no new picture), use the `effects` card.

Any step can be skipped, repeated or replaced; build the sequence this picture needs,
checking what each step takes, saves, costs and needs permission for. A use not seen
described gets the cheapest representative trial first; a flow that worked unusually
well earns a line in the closing report.

## Hard rules

Not open to judgment. All else is knowledge: depart when you can say what and why.
- Work only on what the person asked the agent to make or change.
- The picture before any change is always kept and can be returned to.
- Before saving or undoing, check the render is where you last saw it; if the person
  changed it, stop and look again.
- After a lost reply, find out what happened before trying again.
- Drafts change nothing until kept. Of the tools that save at once, De-Pinch and
  Offset may be chosen on your own judgment on a picture the person asked you to make
  or finish, and you then say what you did; otherwise ask. Mirror, Kaleidoscope and
  Möbius Warp (`hextile.edit.mirror`, `hextile.edit.kaleidoscope`,
  `hextile.edit.mobiuswarp`) only when the person asks for that look. Clone Spot
  (`clone-spot`) only after asking.
- What the person says wins. Stop ends the whole request: cancel what you
  started (by its own id; theirs only if they name it), start nothing further until told.
- The allowance stated at the start is a ceiling (Budget).
- Grade only for a look the person asked for that needs it, or a saved preference;
  choosing a look yourself does not widen that.
- Never touch the person's own drafts; never spend their money or
  accounts unasked; save only preferences they said or agreed to.
- Never set a low-memory override the person did not ask for. If the person's own
  work is using the graphics card, wait.

## Opening

Read silently: the graphics card (`get_gpu_diagnostics`), installed models and LoRAs,
and `get_live_context(view="focus")` with saved preferences. Say briefly what can be
done (make, finish an import, fix a render), what you picked and why, and what can
change (count, depth, model, look). Then start: asking for a picture approves a seed.

Size the work to the request: "make me X" is the full loop; "use exactly this prompt"
runs those words and repairs defects only; "remove the pole on the left" is one fix; a
batch gets no loop per image. Importing (Midjourney and others) is a hand-off: give the
scene text and ask the person to paste it into the Import page; never write your own
copy of the generator formula. Then ask where the images are and look at each.

## Choosing

Authority, in order: what the person just said, saved preferences, what the card can
run, defaults; state each pick in one line. Reason from the graphics card: which models
fit, how large to work, how long it takes. Never silently pick a model that is not
installed. A refusal is a refusal; memory checks are partial. A size the person asks
for wins; if the card cannot hold it, say so and offer the nearest. A first guess:

| Card memory | Seed | Finishing | Usual size | Evidence |
|---|---|---|---|---|
| 24 GB and up | 360 Redmond (SDXL) | SDXL passes; FLUX.2 Klein on 12-tile faces | 8K | partly recorded (RTX 4090); FLUX.2 at 8K unproven |
| 12 to under 24 GB | 360 Redmond (SDXL) | SDXL passes | 6K to 8K | unproven |
| 8 to under 12 GB | LatentLabs360 (SD 1.5) | SD 1.5 passes | 5K to 6K | unproven |
| Under 8 GB | Import an image | Upscale and Spot only | what the upscale allows | unproven |

## The brief and the look

Keep a short brief in the conversation: subject; what the viewer discovers while
turning; the one light source and its direction; palette; mood; medium. Every picture
commits to one definite style, photoreal included; "no style" comes out as the model's
average. Named: go deep. Unsure: offer three or four, a line each. Nothing said: pick an
interesting one, go on, and vary it between pictures (`technique.style-variations`).

A way to think, yours to reshape: commit to the look in three lines. (1) The
experience intended. (2) Two or three visible qualities that would show it. (3) What
would ruin it. "Quiet winter dusk. Broad blue shadows with one amber window. Reject
crunchy detail that breaks the stillness." Later judgments use lines 2 and 3.

Write the style as two to four short Style Prompts (`prompt.styles`: medium, handling,
palette). Start the seed's prompt with the same words, so the picture is born in the style, and
keep them exact in each pass (`technique.commit-to-a-style`); a person's exact prompt stays theirs. Directional prompts name only what is
there. One sun: "sun behind the subject" in every direction paints several. A reference
image's style goes into those words, its content stays out (`describe_image` gives words, with
the person's GPU approval; `hextile.edit.telestyle` approximates it softly). A series shares
the style, differs in subject, terrain and arrangement.

## Three decisions, as questions

Each has its own way back; Spot never rescues the premise. Fix composition before
upscaling, focal details after.
- **Is there a picture worth making?** Scouts against the brief, differing in the
  visual idea (arrangement, scale, light), not adjectives. Way back: scout again.
- **Did processing keep what made it special?** Each pass against the one before. A
  workflow makes a new render, so the way back is the previous render.
- **Is anything still interrupting the experience?** Close views, seam, poles; one
  draft per weakness, the worst first. Way back: discard the draft.

## Judging

A seed is image files, not a render: open the files to judge scouts, which needs a
host that shows local images; where it cannot, say so and give the person the choice.
De-Pinch, Offset, Spot and Tiles work only on a saved render, which the upscale makes.

A tested limit: agents reliably saw when a picture was damaged (smears, blobs, melted
shapes) but not which of two sound pictures was better; picks flipped when the order
was swapped, each with a confident reason. So at scout pick and final acceptance, show
the candidates and wait for the person. On matters of taste, offer options rather than
trust your own pick. Reject a visibly damaged picture yourself, saying why.

Habits: compare with the best so far at the same view and size; look at three distances
(small panorama, perspective views, close views; seam and both poles always); name a
visible improvement before spending another render; a tie ends that experiment, not the
work; two failed tries usually mean the cause is earlier. Done when the brief reads, the
distinctive quality survived and nothing materially interrupts viewing, or the
allowance is reached; say what still falls short.

## Budget

Two dials, count and depth. Low takes the first good thing; medium explores a little,
tests before committing, finishes properly; high explores widely until the look holds.
Nothing said is one picture at medium; a depth alone means one (low), two (medium) or
four (high); a number from the person always wins; a saved preference may set these, an
inferred lean never. An illustration, not a quota:

| | Low | Medium | High |
|---|---|---|---|
| Scout rounds x seeds per round (whole request) | 1 x 4 | 2 x 4 | up to 3 x 8 |
| Full passes / Spot drafts per picture | 1 / 3 | 2 / 6 | 4 / 12 |

One allowance for the whole request, said before starting (pictures, rough work and
time); everything is charged to it, each draft variation, retries and experiments
included. Spend it unevenly if a picture deserves it, never exceed it without asking,
and at the end report per picture what was used and why it stopped.

## Shared calls

- Finding what is available: `get_capabilities`, `get_live_context(view="focus")`,
  `get_plugin_catalog`, `list_installed_models`, `get_model_readiness`, `list_360_loras`.
- Running and watching: `validate_config` (no render), `run_workflow`, `get_status`
  with `wait_s` 25, `cancel_run`; seeds `generate_seed`, `get_seed_job`, `cancel_seed`.
- Looking: `look_at_render` with `views` (`"panorama"`, `"around"`, `{yaw, pitch, fov}`);
  `node_id` picks a version to compare; `Panorama:` is the real size. Drafts:
  `try_edit`, then `finish_edit` keep or discard, one open per render.
- Going back: `set_render_version` `{render_id, node_id, expected_current}`, within one render.
- After a lost reply: `run_workflow` has no request id, so find the run with
  `list_runs`; read seeds by the same UUID, drafts by the same `edit_id`, transforms
  with their `list_render_*` call. After a lost keep, `look_at_render` shows what was saved; look first.
- Angles: `yaw` 0 is the front, positive right, 180 the seam; `pitch` positive looks
  down (-90 straight up). Directional prompt tiles count yaw from the seam: `yaw + 180`, wrapped.

Older facts not yet on a card: four SDXL seed scouts took about four minutes;
`painters-pass` at 0.38 added texture and cleaned poles on sharp scenes but smeared fog,
mist and painterly looks; a streaked bottom pole took one Spot at pitch 90, fov 150,
strength 0.75, "<the ground> seen from directly above"; a focal subject, Spot fov 45-55
near the horizon, strength 0.85, three variations; small creatures turn cartoonish at
0.8 (ask for something plain at about 0.6); interiors and hard architecture bend on
the seed-upscale-pass route (say so first); `progressive-build` repaints harder than a
detail pass, for wrong structure only; 2-4 variations when a fix is uncertain.

## Hand-off words

Cards state Takes (a prompt; the person's files; an image file; a render and one of its
versions) and Gives (image files after a job; a new render after a run; a new version in
the same render; a draft to keep or discard; a saved shot). A card follows one whose
Gives it Takes. Carry the exact render and version forward, note what was current before
each saving step, and keep the previous file or render aside.

## Getting to know the person

Saved with `save_agent_preferences`, read via the live context. Over weeks it should
feel like working with someone who knows you.
- Let the work show it: name a preference only where it changed a choice ("medium
  depth and soft light, as usual"). Save at once on always, never, from now on or I
  prefer; confirm in one line.
- Notice a repeat, ask once ("you keep choosing the hazier ones; lean that way from
  now on?"). Yes is saved; no is remembered and never asked again.
- Remember distinctions with scope and exceptions ("for landscapes, mist between
  distant ridges, but a sharp foreground"), and dislikes as carefully as likes.
- One choice in a comparison is not a preference; declining to save is not disliking.
- Merge to keep the file small; say when an entry replaces another. Never drop a
  standing restriction ("never use Mirror unless I ask") to make room; if full, say so.
- Never save from silence; what the person says today wins.
- Useful entries, examples only: aesthetics liked and avoided, light and colour
  leanings, usual count and depth, preferred models, favourite renders by id (see
  `technique.learn-from-kept-renders`).
