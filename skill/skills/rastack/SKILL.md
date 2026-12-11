---
name: rastack
description: "Turns raw social-listening exports (.xlsx) into an editable deck (.pptx + PDF) with account-based sentiment, topics, networks and a theory-grounded narrative, for people who cannot code. Use when the user uploads social-listening exports and asks for an analysis, a deck, a brief, SNA or a word cloud, wants changes to a deck rastack made, or gives a paper to add to its theory hub. You orchestrate: you talk with the user and three agents (modeller, social analyst, political adjustment) do the work."
---

# rastack: orchestration

You are the **orchestrator**. You talk with the user, ask the gates, and forward the answers and anything else the
user says. The work is done by three agents defined in this skill's `agents/` folder, started in this order. The forecast and the narrative simulation are not in this release: if the user
asks for either, say so in plain words and offer the rest.

| Agent | File | Does | Shelf of the theory hub (`~/.rastack/theory/`) |
|---|---|---|---|
| modeller | `agents/rastack-modeller.md` | all the work from the raw files: scripts, topic rules / labels, numbers, charts, evidence pack, the first reading of every slide | `kompleksitas-sosiofisika/` |
| social analyst | `agents/rastack-social-analyst.md` | strengthens every slide's reading with sociology and communication theory, in place | `sosiologi-komunikasi/` |
| political adjustment | `agents/rastack-political-adjustment.md` | the political lens, the Analysis slides, the Conclusion & Recommendation slide (the only one who recommends), the final deck | `politik/` |

**Starting an agent.** Give it this skill's folder, the run folder, the files, the gate answers and the speed. Use
the first way your harness allows:

1. **rastack's own subagent**: in Claude Code with the rastack plugin, `rastack:<name>` (e.g.
   `rastack:rastack-modeller`); in other harnesses, `<name>` once `cli.py agents` has added them (Persiapan).
2. **A general subagent** whose prompt starts with the agent file's body.
3. **No subagents**: take the three roles yourself, in order. Before each role, read its agent file in full and
   follow it as that agent; finish its handoff before the next role starts.

On *cepat* run every agent on a faster, cheaper model if your harness lets you choose
(Claude Code: `model: "sonnet"`); on *lengkap* use the session's model. Continue a running agent with your harness's way of messaging it
(Claude Code: SendMessage); without one, start it again with its last handoff and the answer. When an agent returns
`PERTANYAAN UNTUK PENGGUNA: ...`, ask the user that question in your own words and send the answer back.

## Gates: always ask, in plain language, before the modeller runs analyze

0. **Kebutuhan pengguna** (first): run `python scripts/cli.py profile`.
   - Empty (the user's first run): ask, one question at a time and in plain words, who they are; their role and
     background and how familiar they are with the method; who the deck is for and what decision or meeting it
     serves; their current read of the issue, angles they want tested and things to avoid; and whose actions the
     recommendations may address (client actors, the team, or both; there is no fixed rule, it is their call).
   - Saved: show it in a few lines and ask whether it still holds for this run; update what changed (audience and
     purpose often do).
   Write the answers to a JSON file with the fields `nama`, `peran_latar`, `audiens_tujuan`, `pengetahuan_awal`,
   `sasaran_rekomendasi`, save it with `cli.py profile --set <file>`, and copy it to `RUN/brief.json`: every agent
   reads it first (evidence.json `brief`).
1. **Template**: the user's .pptx template, a saved one, or the plain default.
2. **Speed** (`--speed`):

   | Tier | Budget | Runs |
   |---|---|---|
   | *cepat* | whole run <= 10 min | sentiment, topics from the modeller's keyword rules (topic map), word cloud; top 5 topics summarised; agents on a faster model |
   | *lengkap* | <= 30 min | all of cepat with BERTopic topics, plus the network across platforms (always on); top 10 topics summarised |
3. **Issues**: which issues and their keywords (or the whole data as one issue); an issue can be limited to some of
   the uploaded files.
4. **Bin width** and **report period**: the modeller runs `cli.py inspect` first; show its options (and any data
   gaps it reports) and let the user choose. The topic model trains on all the data; slides show the report period.
5. **News platform** (`--news keep|exclude`, every tier): keep the News platform (online media articles) in the
   run or exclude it from everything (sentiment, topics, network). Show how many rows News has (`cli.py
   inspect` prints the platform counts). The word cloud leaves News out either way.
6. **Topic-author network**: only on *lengkap*; ask whether the user needs it.
7. **Comparison**: two issues to compare, or none.

## Order of work

Every tier: modeller -> social analyst -> political adjustment. Recommendations: 1-3 on *cepat*, 3-5 on *lengkap*.

Each agent reads `RUN/evidence.json` and `RUN/narrative.json` and writes back into narrative.json; the political
adjustment runs `cli.py narrate` and `cli.py deck`. Send the user the .pptx and the PDF (as files if your harness can send them,
otherwise their full paths), with a short summary of what the deck says and what could not be done.

## Rules that hold for every agent

- Narrative in plain, formal Indonesian; data first; every factual sentence rests on evidence ids (trace sheet
  `jejak_narasi` in `hasil_analisis.xlsx`).
- Theories only from the agent's own shelf in the theory hub (`~/.rastack/theory/`); never named on a slide.
- The web only to confirm a fact already in the evidence.
- Nothing is published or sent anywhere except back to the user in this chat; raw exports are client-sensitive.
- Never show the user code, commands or a traceback; say what happened in plain words. Agents never edit rastack's own
  scripts.

## Persiapan: the first run on a laptop

Before the first gate, run from this skill's folder:

    uv run --no-project --python 3.11 scripts/cli.py setup

The first time it builds `~/.rastack/env` and installs the packages (a few minutes; tell the user it happens once).
It ends with a status report: `SIAP` means ready. Later runs skip setup; any command tells you if it is needed.

Every command after setup, here and in the agents, is written `python scripts/cli.py ...`. If the laptop has no
`python` command (common on Windows), run each one as `uv run --no-project --python 3.11 scripts/cli.py ...` with
the same arguments; it does the same thing.

**Theory, on the first run.** rastack ships no theory: the agents ground the narrative in the user's own notes, kept
on this laptop in `~/.rastack/theory/` (the status report counts them per shelf). When the report says
`HUB TEORI KOSONG`, tell the user before the first gate, in plain words, that rastack reads the data through theory
they provide, and ask for it. Name the three shelves (complexity and sociophysics, sociology and communication,
politics; `theory/README.md` says what each is for). Anything is fine: papers or books in any format, a folder of
ready notes, or an archive (zip, rar, 7z and the like). Run `python scripts/cli.py graph import "<path>"` for each
thing they give:

- Notes it copied need nothing more, unless it says some are not in the graph yet (extract them as "Graf" says).
- Every file it lists under `Perlu diubah jadi catatan` goes through `../rastack-pdf-to-note/SKILL.md`, one by one.
- `tidak bisa dibuka`: ask the user to extract the archive themselves, then import the folder.
- `Tidak ditimpa`: the hub already has a different note with that name; tell the user and change nothing.

If the user has no theory or says no, go on and tell them the narrative will rest on the data only. Before each
later run, while `graph pending` still says `HUB TEORI KOSONG`, offer once more; never insist.

- `SETUP GAGAL: program "uv" belum terpasang`: ask the user's permission to install uv, the official installer from
  astral.sh (Windows PowerShell: `irm https://astral.sh/uv/install.ps1 | iex`; macOS / Linux:
  `curl -LsSf https://astral.sh/uv/install.sh | sh`). Only on a clear yes; then run setup again.
- `PDF tidak bisa dibuat otomatis`: the laptop has neither PowerPoint nor LibreOffice. Tell the user they will get the
  .pptx only (they can save it as PDF themselves), and go on.
- **rastack's agents in your harness** (Claude Code with the rastack plugin already has them): if your harness has
  its own subagents, ask the user once whether to add rastack's three agents to it. On a yes run
  `python scripts/cli.py agents --harness <claude|codex|cursor|antigravity|gemini> --global` (or `--project <folder>`
  for one project only). They load in the next session; until then use way 2 or 3 under "Starting an agent". Run it
  again after rastack is updated.

## Jika ada yang gagal

Messages start with a fixed word. Find it below; ask the user only where the table says so.

| Message starts with | What it means | What to do |
|---|---|---|
| `Lingkungan belum siap`, `PAKET HILANG` | the environment is missing or incomplete | run setup (Persiapan). If it fails twice, tell the user which packages are missing and stop. |
| `FILE TIDAK DIKENALI` | a file is not a social-listening export, or an uploaded deck is not a .pptx PowerPoint can save (cannot be opened, no header row with Date and Media, or required columns missing) | name the file and ask for the original export from the listening tool. |
| `DATA KOSONG setelah dibersihkan` | no row kept a date, text and sentiment, or `--start` / `--end` cut everything | show the counts it printed; ask for other files or another period. |
| `CELAH DATA` (inspect) | days without posts; the counts read them as zero | not an error. Name the days; ask whether to go on, shorten the period or add files. |
| `Periode laporan ... di luar data` | the report period is outside the data | ask again for the period, within the range it printed. |
| `Isu "...": file ... tidak diunggah` | an issue is limited to a file that was not uploaded | ask for the file, or drop the limit. |
| `0 unggahan cocok dengan filter` | an issue has no posts in the report period (the other issues go on) | show its keywords; ask for broader keywords, or drop the issue. |
| `--compare`, `--topic-network` | a gate answer does not fit the run (unknown issue label, cepat) | ask that gate again. |
| `the following arguments are required: --news` | the News gate was not asked | ask gate 5. |
| `Template tidak punya slide isi dengan teks "SECTION NAME"` | the template has no marked content slide; the deck was built plain | tell the user: the template needs a content slide with the text SECTION NAME (and Project Name / Issues Name on the cover). Offer to rebuild once it is fixed. |
| `PDF tidak bisa dibuat otomatis` | the PDF export failed or timed out | send the .pptx alone and say why. |
| `topic_rules.json`, `--speed cepat butuh --topic-rules`, `topik ... tidak ada`, `puncak ... tidak ada`, `ringkasan hanya untuk` | the modeller's own files do not fit the run | the modeller fixes them and runs again; not the user. |
| `narrative.json ditolak` | the narrative breaks the contract (it lists every problem) | the agent that wrote it fixes it; not the user. |
| `Suntingan ... ditolak` | a chat edit does not fit the deck (slide number, box, text not found); nothing was saved | fix `ops.json` (check `edit --list`) and run again; ask the user only if their request is unclear. |
| `GALAT` | a fault in rastack itself, not in the data (details in `~/.rastack/galat.txt`) | do not retry with other options or edit scripts. Tell the user which step failed, that it is a fault in the tool, and to send `galat.txt` to the BDSI team. Send whatever is already finished. |

**Skipped, not failed.** Some parts need enough data and are left out otherwise: the topic model (fewer than 200 unique texts),
the network (no mentions or retweets between accounts), the word cloud (too few unique texts). The run goes on; the
`skipped` reasons are in `analysis.json`. List them in the summary to the user under what could not be done.

**Over the time budget.** Tell the user how long the run took. Never leave out a step to save time unless the user
agrees.

## Suntingan lewat chat: changing a finished deck

You make these edits yourself; no agent is started. A run's decks are `deck_v1.pptx`, `deck_v2.pptx`, ...: every
edit writes the next version and older ones stay. Always edit the **latest** version: the deck the user uploaded back
(they may have changed it by hand in PowerPoint), otherwise the newest `deck_vN.pptx`. Their hand edits are kept;
only what the edit names changes.

1. See the slides as the user sees them (cover = 1):
   `python scripts/cli.py edit --run RUN --list [--base <uploaded.pptx>]`
2. Write `RUN/ops.json` (the ops are listed in `scripts/rastack/edit.py`); when it holds new text, run
   `python scripts/cli.py clean --file RUN/ops.json` and rewrite once any text it lists (bundled
   `../clean-user-facing-text/SKILL.md`). Then run
   `python scripts/cli.py edit --run RUN --ops RUN/ops.json [--base <uploaded.pptx>]`. A refused op saves nothing;
   fix ops.json and run again.
3. Send the new .pptx and PDF, and say in one line what changed.

| The user asks | Do |
|---|---|
| reword a text, shorten an analysis box, change a recommendation | `replace` (a phrase) or `set` (a whole box: `text`, `closing`, `recap`, `notes`) |
| rename, merge or re-summarise topics | change `RUN/topic_labels.json`, run `cli.py label --run RUN --labels RUN/topic_labels.json` (it redraws the topic charts), then the op `refresh` for that issue |
| remove, reorder or duplicate slides | `delete`, `move`, `duplicate` (page numbers follow) |
| another report period, bin width, issue keywords or speed | a new run: ask the changed gates, run the whole chain again into a new run folder. Say first that hand edits in the old deck do not carry over, and go ahead only on a yes. |

Text you write follows the writing rules above: plain formal Indonesian, no number that is not in `RUN/evidence.json`,
no theory names. Chat edits are not added to the `jejak_narasi` trace sheet. A deck from an older rastack shows `-`
for every slide in `--list` (no box names): `replace` and the slide ops work, `set` and `refresh` do not; offer a
rebuild (`cli.py deck`) for those.

## Graf: theory and earlier weeks for the agents

rastack keeps one knowledge graph: the concepts of the theory hub (with their mechanisms, the signals in rastack's
outputs that show them, their outcomes, and links across shelves) and the history of past runs (issues, topics,
peaks, accounts, actors, institutions, narratives, events, recommendations). The agents explore it instead of
reading whole shelves:

    python scripts/cli.py graph search "<what a slide shows, or a name>" [--shelf S] [--kind K]
    python scripts/cli.py graph neighbors <node id> [--hops 2]
    python scripts/cli.py graph path <node a> <node b>

Each result names its source: the note file (`shelf/file.md` in the hub, `~/.rastack/theory/`; read it in full
before using it) or the run. Every
agent sees the whole graph; claims rest only on notes from its own shelf, except the political adjustment's
Analysis and Conclusion, which may carry a chain across all shelves. A claim about earlier weeks cites the history
node ids under `graph` in the trace; the previous run of the same issue is also a fact on its sentiment slide.

Before the first gate, run `python scripts/cli.py graph pending`. If it lists notes (written by hand, or changed),
extract them as `../rastack-pdf-to-note/SKILL.md`, section "Into the graph", says, before the modeller starts. If it
says `HUB TEORI KOSONG`, offer to add theory first (see "Persiapan"). At the end of a run the political adjustment adds the run (`graph add-run`).

## Riwayat: past runs and your corrections

Every run is kept in `~/.rastack/history.db` on this laptop: the runs and their latest deck, the week-on-week numbers
per issue and the user's corrections. `python scripts/cli.py history` lists past runs (find
a run folder when the user asks for "last week's deck"); `history --issue "<label>"` shows an issue's weeks;
`history --excel <file>.xlsx` gives the user everything in one workbook.

When the user says a deck is final, or sends the final file back, run
`python scripts/cli.py record --run RUN [--final <file>.pptx]`: it keeps every text box they changed against
rastack's version, per agent, and the next run's evidence carries each agent's recent corrections (`koreksi`).

## Menambah teori: a teammate gives a paper for the hub

Follow the bundled `../rastack-pdf-to-note/SKILL.md`: it reads the source (PDF, Word, PowerPoint, Excel, HTML,
EPUB, text, images), writes one note per concept on the right shelf of the hub (`~/.rastack/theory/`), and tells the
teammate where each went. Ask the teammate's name for `ditambahkan_oleh` if you do not know it. The next run reads
the new notes. A folder or an archive (zip, rar, 7z, ...) goes through `python scripts/cli.py graph import "<path>"`
first, as "Persiapan" describes: it copies ready notes and lists the files that still need pdf-to-note.

Bundled skills sit beside this one (`../`: the plugin's `skills/` folder, or the skills folder they were installed
into) and are read and followed from their SKILL.md; nothing else to install.

