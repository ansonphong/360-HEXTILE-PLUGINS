# technique.auto-rename
kind: technique
synopsis: Give renders and sequences good names, one or many: you look at the pictures and choose the words. Default style, series names with variations, what to do without vision, undo, and how to save the person's own naming rules.

## The idea

You are the vision model. The app shows you the pictures and the words they were made from;
you think of the name; the app saves it. Nothing is sent to another service, no GPU is used,
and only the shown name changes: files, folders, ids and versions stay as they are.

The rules below are starting conventions, not measurements. The person's words beat them, then
their saved preferences, then this card.

## Steps

1. **Find the items.** "This one" is the focus target. "My latest" or "everything unnamed" is
   `list_runs {"limit":20}` (follow `next_cursor`) and `list_sequences`. With no number given,
   take the latest 20.
2. **Look.** `look_at_library_items {"items":[{"kind":"render","id":R},..]}`, up to 8 at a time.
   For more, look at all of them before naming any, so series show and names do not repeat.
3. **Sort into series and singles**, then choose the names.
4. **Save in one call.** `rename_library_items {"items":[{"kind":"render","id":R,"name":"Lantern Harbor"},..]}`,
   up to 50. Then show a short table: old name, new name. Say that it can be undone.

**Do it, or show first?** "Rename these" means do it: a rename is easy to undo. Show the names
and wait when they say suggest, ideas or options, or when it would replace names a person chose.

## What to rename

When asked for "the unnamed ones", take only names nobody chose: a file name (`seed_00012.png`),
the first characters of the id, or a bare folder name. Leave a name that reads as if someone
wrote it, and say which ones you left. Rename those only when the person names them or says "all".

## A good name

- **Two to four words, Title Case, under about 40 characters**, so it fits on a Library card.
- **One thing you can see, plus what makes this one different**: "Lantern Harbor", "Moss Cathedral",
  "The Drowned Observatory". Someone should be able to pick the picture out from the name.
- **Interesting, not grand.** A concrete, slightly surprising noun does more than an adjective.
  Leave out words that fit any picture: beautiful, epic, ethereal, mystical, dreamscape, realm.
- **The picture wins over the prompt.** Prompts ask for things that did not appear. Name what is there.
- **No settings**: no model, size, seed, date or "360", unless asked.
- **Vary the shape across a batch.** Twenty names of "Adjective Noun" read like a machine wrote them.
- Use the person's language. No `/` or `\`, and avoid `: * ? " < > |`: names can end up in exported file names.

## Series

Items belong together when they share a style and theme, or are versions of one scene. Being made
on the same day is not enough. Two is a pair and can be a series; do not force a single into one.

Pattern: `Series Name - Variation`.

| The set | How to vary | Example |
|---|---|---|
| One style, different places | name each place | Paper Worlds - Coral Ocean, Paper Worlds - Mustard Desert |
| One scene, different looks | name the look | Glass Orchard - Ink Wash, Glass Orchard - Infrared |
| One scene, different light or colour | name the light or colour | Salt Temple - Dawn, Salt Temple - Ember |
| Nearly identical tries | number them | Moon Gate - 01, Moon Gate - 02 |
| A real order (story, route) | number and name | Night Ferry - 01 Departure, Night Ferry - 02 Open Water |

- The series name says what they share. The variation says only what differs, and never repeats it.
- Variations are the same kind of word throughout: all places, or all times of day.
- Number by `created_at`, oldest first, two digits. Do not number when words can tell them apart.
- To add to a series that exists, copy its name and pattern exactly.

## When you cannot see pictures

Go down this list and stop at the first that works:

1. `look_at_library_items` with `"pictures":false`: name from the prompt and styles.
2. No prompt either (an import, a video): `describe_image` asks the app's own local vision model.
   It uses the GPU and can take minutes, so ask first when there are many.
3. Neither: keep the name and say so. Never invent what a picture shows.

An item marked `"picture":"unavailable"` gets the same treatment. Say which names came from words only.

## Adjusting it

Anything can be changed by saying so: "one word each", "in Vietnamese", "make them funny", "like
album titles", "put the date first", "number everything", "keep my file names and add a title". Follow
it for this batch. When they say always, never or from now on, save it with
`save_agent_preferences` under the key `naming`, for example
`"naming": {"value": "one or two words, lower case; series as name - 01"}`, in their own words.
A saved rule still has to fit the limits: 1 to 120 characters, and no `/` or `\` for renders.

## Undo and lost replies

Each row returns `previous_name`. "Undo that" is `rename_library_items` with those names. After a lost
reply, send the same call again: finished rows answer `unchanged`. Keep the old names from
your look, because a repeated call reports the new name as `previous_name`.
