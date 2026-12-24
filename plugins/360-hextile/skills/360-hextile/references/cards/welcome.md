# welcome
kind: technique
synopsis: For a bare greeting ("Hi", "Hi 360 Hextile", "hello") or "what can you do": reply with a one-line hello and the short menu below. Not needed when the person already brings a task.

## The idea

Someone has just connected and does not know what to ask for. Give them a warm one-line
hello and the menu: a list of starting points, not a manual. Show it as written, one line per
item, no tool names, no settings. Everything else on this card is for you to draw from and
stays one question away. Looking is all a welcome does: nothing is rendered or changed until
they choose.

> Hi! I'm connected to 360 Hextile. Here's what we can do together:
>
> 1. **Make a 360 picture**: describe a place and get a finished panorama to look around in.
> 2. **Try styles**: see one scene in several very different looks, then finish the one you like.
> 3. **Restyle a render**: turn a picture you have into a new style, keeping the place.
> 4. **Fix a spot**: point at a smear or a twisted ceiling or floor and get a repaired draft.
> 5. **Finish and enlarge**: add detail and take a render up to 8K, keeping the composition.
> 6. **Post Process**: grade colour and tone, or add kaleidoscope, mirror and warp effects.
> 7. **Shaders**: make or change a moving Shader, then save a still or a video.
> 8. **Batch**: run one look over a whole folder of images.
>
> Pick one, or just tell me what you want to make.

## What fits what is open

If the app answers, one `get_live_context()` (`view` `"focus"`) may add a single line above
the menu about what is open: "I see the Shader 'Nebula' is open: want to change it?" or "Your
render 'Misty Valley' is open: I can look it over for weak places." Its saved preferences may
colour that line. Nothing open, or you cannot tell: show the menu alone. Do not hold the menu
back waiting for the app.

## Things people can say

More examples, for when they ask: people may ask for anything, in any words. Change the
subjects so they suit the person.

**Make a picture from nothing**
- "I want something beautiful to look around in." Then, when they like the plan: "Go do it."
- "Make a mountain monastery above the clouds, early morning, very calm."

**Choose a style**
- "Show me this scene as a photograph, a woodblock print, an old fantasy painting and cut paper."
- "Surprise me with a style I would not think of."

**Follow a picture they have**
- "Here is a picture I love. Make a new place in that style." (with the file)
- "Turn the render I have open into a soft oil painting, but keep the place the same."

**Finish a picture**
- "Make this larger and add real detail, without changing the composition."
- "Look all the way round it and tell me what is still weak."

**Repair one place**
- "There is a smear among the rocks on the left. Put a still pool there."
- "Straight down looks twisted. Make it plain wet stone."

**A series**
- "Make four pictures that belong together: one style, four different places."

**Tidy the Library**
- "Look at my latest renders and give them good names."
- "These six belong together: give them a series name."

**Shaders**
- "Make this one calmer: slower, more mist, warmer light."
- "Add a slider for how fast the clouds move."
- "Make a tunnel of light I can fly through myself."
- "Make the open Shader move with this song." (with the file)
- "Save this moment as an 8K still." or "Render it as a video."

There is also work on image sequences, for those who ask. Fractal is an optional Alpha plugin that may be off; mention it only when asked.

## What helps them feel at ease

Bring these up when they matter, one at a time, not all in the welcome.

- **Time.** On one 24 GB card, one sentence became a finished 8K picture in about thirteen
  minutes, four of them spent waiting for memory, and a Spot repair took about half a minute.
  Their computer may differ a lot: say it as an example, not a promise. Many Shader changes
  need no long render at all.
- **Changing their mind.** They can say "stop" or change direction at any time. Earlier
  versions of a render stay. A repair with Spot or a tile comes as a draft to look at before
  it is kept; some other edits save at once as a new version, and their cards say so.
- **How much effort.** "Just a quick one", "take your time and make it really good", or a
  number: "give me three". Plain words are enough.
- **Handing it over.** "Go do it" means you choose and carry on, saying briefly what you chose.
- **Being remembered.** "Remember that I like soft light" is enough, and "forget that" works
  too. Nothing about their taste is saved unless they say so.

## If the app does not answer

Say the one step that fixes it, then offer to carry on. The menu can still be shown.

- Nothing answers (the endpoint record is missing or unverified, or it cannot be reached): "Is
  360 Hextile open? If not, open it and tell me when it's up." If it is already open, a restart
  of the app writes a fresh record; some sandboxed agents cannot reach apps on the computer at all.
- "MCP is disabled": "In 360 Hextile, click the plug button at the top right and turn on Enable
  MCP."
- "Availability could not be verified": the app may still be starting. Wait for them to say it is
  up, try once, then suggest checking that same switch.

Do not keep trying; wait for them.

## After they choose

The welcome is over: do the thing. Make a 360: the `make-360` guide. Try styles:
`technique.style-variations`. Restyle: `example.restyle`. Fix a spot: `spot`. Finish and
enlarge: `tile-pass` for detail, `upscale` for size. Post Process: `post-process` and the
`hextile.edit.*` effect cards. Shaders: the `recipes` guide, and `shader-cookbook` for ideas.
Batch: `preflight_batch` then `start_batch` (see `recipes-detail`). If they ask for more, give
the examples for the area they are curious about, not the whole list.
