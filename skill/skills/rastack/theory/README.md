# Theoretical grounding: the team's knowledge hub

The narrative in every rastack deck is grounded in the notes of the hub on this laptop, `~/.rastack/theory/` (or
`$RASTACK_HOME/theory/`), and only in them. rastack ships no notes: this folder holds only this README and
`_template.md`, and the shelves below are folders in the hub. The first run asks the user for theory (papers in any
format, a folder of ready notes, or an archive such as zip or rar) and brings it in with `cli.py graph import PATH`.
The agents find the notes through rastack's knowledge graph (the hub's `_graph.json`, built from the notes by
Claude): add or edit a note and it is extracted before the next run (`cli.py graph pending` lists notes waiting); no
code changes are needed. With an empty hub rastack still runs, and the narrative rests on the data only.

| Shelf | Read by | Used for |
|---|---|---|
| `kompleksitas-sosiofisika/` | modeller | the first reading of the numbers: peaks, cascades, heavy tails, regimes, network structure, forecasts |
| `sosiologi-komunikasi/` | social analyst | framing, agenda setting, public opinion, psycholinguistic reading of the conversation |
| `politik/` | political adjustment | the political lens, the Analysis slides, the conclusion and the recommendations |

Rules the agents follow:

1. An agent uses only the theories on its own shelf. A theory that is not in the hub is not used.
2. A note's ideas shape the reading; they are not quoted or cited on the slides. Which notes were used is listed in
   the `jejak_narasi` sheet of `hasil_analisis.xlsx`.
3. Every note needs a real source (author, year, title, venue). Notes without one are skipped.

## Adding a note

From a paper: give the file to rastack and ask to add it to the hub; the bundled `skills/rastack-pdf-to-note` writes
the notes onto the right shelves of the hub. A folder or archive of ready notes: `cli.py graph import PATH` copies
each note in a folder named after a shelf (or with `rak:` in its front matter) onto that shelf, with its graph entry
when a `_graph.json` comes with it, and never overwrites a note the hub already has. By hand: copy `_template.md`
into the right shelf of the hub, give it a short file name (`framing.md`, `preferential-attachment.md`), and
fill in every field. One concept per note keeps them easy to pick.

Files whose name starts with `_` are ignored.