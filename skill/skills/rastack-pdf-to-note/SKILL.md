---
name: rastack-pdf-to-note
description: Turns a paper, book, report, slide deck or note file a teammate gives rastack into theory notes for its knowledge hub, one note per concept, each filed on the shelf of the hub (~/.rastack/theory/) it belongs to. Handles PDF, DOCX, PPTX, XLSX/CSV, HTML, EPUB, MD/TXT and images. Captures every claim, definition, equation and derivation the concept rests on. Use when a teammate gives rastack a source and asks to add it to the theory hub ("tambahkan ke teori", "masukkan ke rak").
---

# rastack-pdf-to-note

Adapted from the team's `pdf-to-note` skill: same reading rules, but the notes go into rastack's own hub
(`HUB/<shelf>/`) in the hub's format, not into the vault. `RASTACK` is the folder holding `scripts/cli.py`
and `theory/`; run its commands from there. `HUB` is the theory hub on this laptop, `~/.rastack/theory/` (or
`$RASTACK_HOME/theory/`; `python scripts/cli.py status` prints it); `RASTACK/theory/` holds only the hub's README
and `_template.md`. If the laptop has no `python` command, run each `python scripts/cli.py ...`
as `uv run --no-project --python 3.11 scripts/cli.py ...`. Read `RASTACK/theory/README.md` and
`RASTACK/theory/_template.md` first.

## Input

The teammate names or uploads a file. Extract its text with the markitdown that rastack's setup installs and save the
dump outside the plugin (the plugin is shared; source texts are not):

    ~/.rastack/env/Scripts/markitdown.exe FILE -o ~/.rastack/sumber/<name>.md      (Windows)
    ~/.rastack/env/bin/markitdown FILE -o ~/.rastack/sumber/<name>.md              (macOS / Linux)

If a dump for the file is already there, read it first. If markitdown is missing, run `cli.py setup` (SKILL.md,
Persiapan). Images (.png, .jpg, .webp): view them with Read and transcribe only what is legible. `.md` / `.txt`: read
directly.

If the dump is empty or under ~200 words while the source is clearly longer (a scanned PDF, an image-only deck), there
is no text layer: say so and stop. Never reconstruct content from the file name or from memory.

## Equation and figure recovery: required when formalism is present

markitdown has no LaTeX detection: displayed equations arrive flattened, with subscripts, superscripts and Greek
letters mangled or dropped. If the text shows any sign of mathematics (stray Greek letters, "Equation (3)", isolated
operators, numbered expressions, garbled symbol runs), open the original file (for PDFs, render the pages to images)
and read the equations from it. Never transcribe an equation from the markitdown text alone. For each equation:

- reproduce it in full LaTeX, with every derivation step the source shows;
- state what each variable means in the real system being modelled;
- note its assumptions, boundary conditions, parameter ranges and units.

Same for figures and tables: read the original for anything the text refers to but does not contain.

## Extract: always, regardless of subject

Nothing is skipped for being small: every claim, finding and definition the concept rests on, every load-bearing
citation, the method in full (design, data, sample, procedure, robustness checks, stated limitations). For
argumentative or qualitative sources: every argument with its reasoning and evidence, where it agrees with or
disputes the work it cites, and its hedges and scope conditions, not flattened.

## Classify: which shelf

The shelves are the folders in `HUB` whose name does not start with `_` (today:
`kompleksitas-sosiofisika`, `sosiologi-komunikasi`, `politik`); `RASTACK/theory/README.md` says what each is for and which
agent reads it. Each note goes on exactly **one** shelf: the one whose agent would use the concept to read the data.
A source with concepts for several shelves becomes several notes, each on its own shelf. Never create a new shelf;
when no shelf fits, ask the teammate (through the orchestrator) before writing.

## Writing the notes

One concept per note, in `HUB/<shelf>/<short-slug>.md` (lowercase, hyphens, e.g. `framing.md`); if the
slug exists, read that note and extend it rather than writing a second one. Follow `_template.md` exactly, then add
the full extract:

```
---
judul: <name of the concept>
rak: <the shelf>
sumber: <APA 7th: Author, A. A. (Year). Title. Journal, volume(issue), pages. / Author, A. A. (Year). Title. Publisher.>
ditambahkan_oleh: <the teammate's name>
contoh: false
---

## Konsep
## Mekanisme
## Tanda di data rastack
## Cara membaca
## Batas

## Rincian dari sumber
<the extract above, following the source's own section structure: claims, equations in LaTeX with their
interpretation, method, limitations>
```

- The five template sections come first and stay short: the agents read every note on their shelf on every run.
  "Tanda di data rastack" names the rastack output that shows the concept at work (a chart, a number, a pattern in
  `analysis.json`) and what would show it is not at work.
- "Cara membaca" is plain formal Indonesian without the theory's or author's name, as it would sound on a slide.
- If a value of the front matter holds a colon followed by a space, wrap the value in double quotes.
- A real source only: author, year, title, venue. Never invent one.
- Clean the prose sections with `RASTACK/../clean-user-facing-text/SKILL.md` (equations, citations and quotes
  stay unchanged).

## Into the graph

Extract every note you wrote into rastack's knowledge graph (the agents find theory through it). Per note, write a
JSON file with the note's concepts and how they connect (format in `RASTACK/scripts/rastack/graph.py`):

- `konsep:` the concept itself; `mekanisme:` the process behind it; `sinyal:` each thing in rastack's outputs that
  shows it at work (from "Tanda di data rastack"); `dampak:` the outcome it leads to. Ids are lowercase slugs
  (`konsep:framing`); labels and descriptions short.
- Edges with a verb in lowercase_with_underscores: `bekerja_melalui`, `ditandai_oleh`, `menghasilkan`, `memperkuat`,
  `memicu`, `bertentangan_dengan`, `bagian_dari`, or another verb that says it better.
- Link to concepts already in the graph, on any shelf, where the source supports it: run
  `python scripts/cli.py graph search "<concept>"` first and reuse those ids; the script refuses a new id whose label
  an existing node already has.

Then run `python scripts/cli.py graph add-theory --note <shelf>/<file>.md --extract <file>.json` and fix what it
refuses. The same steps extract a note a teammate wrote by hand: `graph pending` lists those.

## After writing

Tell the teammate, in plain words, which notes went to which shelf and that the next run reads them. Nothing else
changes: no code, no index.
