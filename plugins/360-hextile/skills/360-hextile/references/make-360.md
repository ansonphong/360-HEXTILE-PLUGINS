# Make a 360 and make it good

You look and decide. The app does the exact work. Four tools do the fixing:
`look_at_render`, `try_edit`, `finish_edit`, `set_render_version`. Renders and upscales
use the tools in `get_guide(name="recipes")` (Studio workflows).

## The loop

1. **Understand.** Name the subject, the one light source, the palette and the mood
   before writing a prompt.
2. **Write one look, many places.**
   - Style Prompt (`prompt.styles`): medium and palette. "oil painting, teal and amber".
   - Global prompt: era, mood, scale, horizon, weather.
   - Directional or local prompts: only what is *there*. "mossy temple steps", never
     "mossy temple steps, oil painting, golden light". Style words in local prompts
     make the directions drift apart.
   - One sun. Views towards it are backlit, views away are front-lit. "Sun behind the
     subject" in every direction paints several suns.
   - Neighbouring directions share something where they meet (the same stones, the
     same water).
   - A strong Style Prompt through a multi-pass build repaints the whole scene at
     every pass. If the scout already has the look, leave the Style Prompt off for
     the build, or expect a looser, more abstract result.
3. **Scout small.** Run 2–4 small, cheap renders with different seeds or wording.
   Look at each `panorama`. Pick the strongest composition. Do not polish a weak one.
   Seed scouts (`generate_seed`) are image files, not renders: open the files to judge
   them. After a build, compare versions with `look_at_render` and `node_id`; if a
   later pass lost what the scout had, go back with `set_render_version`.
4. **Look properly.** `look_at_render` with `["panorama","around"]`, then close views
   of the seam (yaw 180), straight up (pitch -90), straight down (pitch 90) and the focal point. Write the
   weaknesses down, biggest area first. Repair what is broken (poles, seam, smeared
   walls) before adding anything new.
5. **Fix the worst thing with the smallest tool.**

   | Problem | Tool |
   |---|---|
   | Wrong content or mood everywhere | Change prompts, render again |
   | Wrong content in one direction | Directional prompt, render again |
   | One weak region | `try_edit` with `kind: "tile"` |
   | A face, object, seam, pole or artefact | `try_edit` with `kind: "spot"` |
   | Subject in the wrong place around the sphere | `apply_render_offset` |
   | Pinched pole | `apply_render_depinch`, or a Spot on the pole |
   | Repeat a good detail elsewhere | `clone_spot` |
   | Soft but correct | Upscale (`upres-still`) |

   Starting from the user's reference image: `describe_image` gives you words for it;
   keep its content words, move its style words to the Style Prompt. Everything else
   the app can do (mirror, kaleidoscope, layers, colours) is in `recipes`; use it when
   the user asks for it, then look again.

6. **Judge.** `try_edit` returns the place before and each variation after, at the same
   view. Keep one only if it fixes the problem, still matches the style, light and
   edges around it, and breaks nothing new. Check the subject is whole (not clipped by
   the Spot's edge) and has the mood you asked for. If none is good, discard and run
   again with the Spot moved or made wider. After a keep, look once at a wider view. If the original was better, go
   back with `set_render_version` and try a different prompt, not the same one again.
7. **Finish.** Upscale to 8K, look around once more, fix focal details with narrow
   Spots, then stop when nothing left is worth another edit. Report what you did.

## The route that works

Proven on a real scene (misty temple courtyard, SDXL):

1. `generate_seed` four scouts at 2048×1024 (`{"request_id":<fresh UUID>,"prompt":…,
   "lora_path":…,"base_model":"sdxl","n":4,"width":2048,"height":1024}`, model names
   from `list_360_loras`, then poll `get_seed_job`; the upscale is 4×, so this size is what reaches 8K). Open the files,
   pick one. Four scouts take about four minutes.
2. `run_workflow` `{"workflow_id":"upres-still","origin":"builtin","overrides":{…}}` with the scout as `input.path` and
   `overrides.output` `{"width":8192,"height":4096}`. About half a minute. This keeps
   the scout exactly and gives a clean, coherent base. The `output` size is required:
   without it the render stays at the scout's size. Check the `Panorama:` line of the
   next look says 8192 x 4096 before fixing anything.
3. Detail pass for a sharp, natural scene (landscape, rock, forest, ruins): `run_workflow`
   `painters-pass` with `overrides` `{"input":{"path":<output_path from get_status of
   step 2>,"source":"file"},"output":{"width":8192,"height":4096},
   "post_process":{"enabled":false},"diffusion":{"strength":0.38},
   "prompt":{"global":<the scene, plus texture words>}}`. About four minutes. It adds
   real texture, fills empty ground and cleans the poles. It makes a new render id; fix
   that one from here on. Skip it for fog, mist or a painterly look (it smears them) and
   look at the result before going on: if it lost what the scout had, stay on step 2's render.
4. `look_at_render` `["panorama","around"]`, then close views. List what is soft or missing.
5. One `try_edit` Spot per weakness, `strength` about 0.8 to add something, 2–3
   variations, `"pipeline":"sdxl"` (an upscaled render remembers no model family, so
   say which one paints). Keep the variation that belongs to its surroundings. Give the
   scene one or two mid-size focal things, not one small object. Small creatures and
   busy detail come out cartoonish at 0.8: ask for something plain at about 0.6.

6. Poles and subject, every scene. The bottom pole usually comes out streaked: one wide
   Spot `{"kind":"spot","yaw":0,"pitch":90,"fov":150}`, strength 0.75, prompt "<the
   ground> seen from directly above". Then give the scene one subject the eye lands on
   (a lighthouse, an animal, a hut): Spot `fov` 45–55 near the horizon, strength 0.85,
   three variations, keep the one whose scale and light fit.
   If the up view is streaked, give the top pole the same wide Spot (`pitch` -90).
   Name the scene's haze and light in a subject's prompt so it does not look pasted in.

What this route gives is a composed 8K draft with some soft areas, not full 8K detail
everywhere. Say so when you report, and name the soft areas you saw.

Interiors and hard architecture (columns, shelves, vaults) bend on this route. Tell the
user so before starting one. `progressive-build` repaints harder than the detail pass;
use it only when the scout's structure is wrong, and go back with `set_render_version`
if a pass lost what the scout had.

## A Spot fix in three calls

```
look_at_render {"render_id":R,"views":[{"yaw":40,"pitch":-5,"fov":70}]}
try_edit       {"render_id":R,"edit_id":"fix-face-1","target":{"kind":"spot","yaw":40,"pitch":-5,"fov":45},
                "prompt":"a weathered stone face, eyes closed","variations":3,"expected_current":V}
finish_edit    {"render_id":R,"edit_id":"fix-face-1","action":"keep","variation":2}
```

- `expected_current` is required to start: the version the look showed (`V`); if the render moved on since,
  `try_edit` starts nothing and answers `head_moved`.
- If `try_edit` answers `rendering`, call it again with only `render_id` and `edit_id`.
  It never starts twice. A cold model or several variations take a few calls:
  two variations usually need one more call, three need two. The pictures come back in
  order: before, then variation 1, 2, 3.
- `busy` means the graphics card is in use and nothing started. Wait, then send the
  full `try_edit` again (the short form answers `not_found`); do not start something
  else. If the app stops answering, wait for it and call again with the same `edit_id`.
- `cancelled` when you did not cancel means the person pressed Stop. Ask before trying
  that edit again.
- `head_moved` or `taken_by_user` means the person changed the render. Discard your
  edit, look again, then decide.
- The person directs. When they say what they want changed, do that first, show the
  result, and say in one line what you kept and why.
- Nothing changes until you `keep`. A kept edit is undone with
  `set_render_version {"render_id":R,"node_id":<earlier version>,"expected_current":<current>}`.
  Version ids come back with every look.
- One open edit per render. Finish it (keep or discard) before starting the next.

## Angles

`yaw` 0 is the front, positive to the right, 180 is the seam. `pitch` is the app's Spot
convention: positive looks down, negative looks up (-90 is straight up). These are the
numbers `look_at_render`, `try_edit` and the app's Spot tool use.

Directional prompt tiles and `describe_image` `crop` count yaw from the seam instead:
use `yaw + 180` there (wrapped into -180..180) and the same `pitch`. A place you saw
at yaw 40 is a directional prompt at yaw -140.

## Field of view sets detail

A Spot repaints the middle of its `fov` and feathers out to nothing at the edge, so
aim it at the thing and make `fov` about a third wider than the thing.

`strength` is how much may change (0 to 1). Left out, it uses the render's own, which
is usually gentle (about 0.25): good for cleaning up, too weak to add or replace
something. Use 0.5–0.6 to reshape what is there and 0.75–0.85 to paint something new.
If every variation looks like the original, raise `strength`; do not repeat the call.

A Spot is painted at about 1024 px across. A wide Spot on a large panorama is softer
than its surroundings; a narrow one loses the scene around it.

| Panorama | Spot `fov` that matches its detail |
|---|---|
| 2K | about 115° |
| 4K | about 76° |
| 8K | about 43° |

Fix composition before upscaling and focal details after.

## Asking for variations

Ask for 2–4 when the fix is uncertain (faces, hands, text-like detail, a seam). Ask
for 1 when the change is simple. Variations run one after another, so four take four
times as long.
