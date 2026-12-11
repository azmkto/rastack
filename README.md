# **RASTACK**

## **Introduction**
Hi, I am azmkto, and I am an analyst at a political think tank with a physics background that is responsible for analyzing public opinion and opinion formation in digital space. This repo was a dedicated plugin skill to help everyone that works in the same field as mine.

Rastack (Revan Analytical Stack) is a Claude Code plugin, also usable in Codex, Cursor, Antigravity and Gemini CLI, dedicated to analyzing social media data to study **public opinion** and **opinion formation** in digital space with its output as an editable slide deck and report-ready document.

This repo, so far, is a sentiment-based analysis only. I haven't included emotion and/or anything else, since there are still a lot to come in my development plan. Therefore, the skills consist of these analyses:
1. Account-based sentiment analysis (or you can choose post-based instead!),
2. Topic modelling (primarily using BERTopic ([[BERTopic Neural Topic Modeling with a Class-Based TF-IDF Procedure|Grootendorst, M. (2022)]]) or used the harness model for embedding, clustering, and fitting),
3. Network analytics, which you can adjust based on what you need. For now, it just consists of:
	- Account network
	- Topic-account network
4. Word cloud, you know what it means right? and,
5. most importantly, YOU CAN GET ANALYSIS TOO!

The repo also consists of three main agents to do the work, which are:
1. Modeller: Responsible for running the skill and analyzing the data. It is responsible to the first layer of analysis too. To show what the result means.
2. Social analyst: Responsible for interpreting the modeller's result and contextualizing it with social science theory. We could say that this agent responsible as the second-layer analyst and contextualize the data.
3. Political Bureau: The bureau is just a name. Actually, it's just one agent ahahaha. The agent responsible for making sure that the analysis aligns with the ideology and the needs of the user. It's optional. You can ask to never include Political Bureau as the final-layer.

## **What is in this folder**

| Path                                                                        | What it is                                                                                                                                     |
| --------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `skill/`                                                                    | **The plugin** (everything here ships to whoever installs it)                                                                                  |
| `skill/.claude-plugin/plugin.json`                                          | plugin manifest (name, version, description, the paths of the three agent files)                                                               |
| `skill/skills/rastack/`                                                     | the main skill: `SKILL.md` (the orchestrator's instructions), the Python pipeline (`scripts/`), its tests and the theory hub's README and note template (`theory/`)|
| `skill/skills/rastack/agents/`                                              | the three agents: `rastack-modeller`, `rastack-social-analyst`, `rastack-political-adjustment` (Claude Code format; `cli.py agents` converts them for other harnesses) |
| `skill/skills/clean-user-facing-text/`, `skill/skills/rastack-pdf-to-note/` | bundled helper skills (see `skill/skills/README.md`)                                                                                           |
| `.claude-plugin/marketplace.json`                                           | makes this folder a plugin marketplace with one plugin, `rastack`, taken from `./skill`                                                        |
| `dev/`                                                                      | work in progress: the full pipeline with the forecast and the simulation, experiments, sample data. Not shipped, ignored by git (`.gitignore`) |

## **Installation Guide**
### **Requirements**

- Claude Code with plugin support (terminal CLI, desktop app or IDE extension), or another harness that reads Agent
  Skills: Codex, Cursor, Antigravity or Gemini CLI.
- [uv](https://docs.astral.sh/uv/). On its first run rastack uses uv to build its own Python 3.11 environment in
  `~/.rastack/env`. If uv is missing, Claude asks before installing it.
- For the PDF: Microsoft PowerPoint (Windows) or LibreOffice. Without either you get the `.pptx` only.

### **Install**

#### **From GitHub (once the repository is published)**

```
claude plugin marketplace add azmkto/rastack
claude plugin install rastack@rastack
```

To pin a release, add the tag: `azmkto/rastack#v1.0.0`.

#### **Codex, Cursor, Antigravity, Gemini CLI**

rastack is three Agent Skills (`SKILL.md` folders), and these harnesses read that format too. Install all three with
the [skills CLI](https://github.com/vercel-labs/skills) (needs Node.js). `-g` installs for every project; `-a` names
the harness (`codex`, `cursor`, `antigravity` or `gemini-cli`):

```
npx skills add https://github.com/azmkto/rastack/tree/main/skill/skills/rastack -g -a codex
npx skills add https://github.com/azmkto/rastack/tree/main/skill/skills/rastack-pdf-to-note -g -a codex
npx skills add https://github.com/azmkto/rastack/tree/main/skill/skills/clean-user-facing-text -g -a codex
```

Keep the three together: rastack reads the other two from the folder beside it. Without Node.js, copy the three
folders from `skill/skills/` into the harness's skills folder yourself: `~/.agents/skills/` for Codex, Cursor and
Gemini CLI, `~/.gemini/config/skills/` for Antigravity (its path has changed between versions; its Customizations
panel lists the skills it found).

On the first run rastack asks whether to add its three agents to your harness (`cli.py agents`). Until they are
added, and in a harness without subagents, the main agent plays the three roles itself, one after another. That
works, but the three readings are less independent, and a long run fills more of one context window.

Codex runs commands in a sandbox: approve the first-run setup when it asks, since setup downloads packages and
writes `~/.rastack`.

### Scope

`claude plugin install` installs for you across all your projects by default (`--scope user`). Use
`--scope project` to share it through a project's settings, or `--scope local` for one project on your machine only.

### Check the install

Run `claude plugin list`, or type `/` in a session and look for `/rastack:rastack`.

## First run

1. Open Claude Code (or your harness) in a working folder that holds the exports. Keep client data out of the plugin's
   folder.
2. Give it the `.xlsx` exports and ask for an analysis or a deck, or start with `/rastack:rastack` (Claude Code).
3. The first time, rastack runs its setup: it builds `~/.rastack/env` and installs the Python packages. This takes a
   few minutes, once per laptop. Claude then asks the questions it needs: who the deck is for, the template, the
   speed (*cepat* or *lengkap*), the issues, the bin width and report period, whether to keep News, and so on.
4. rastack ships no theory notes, so right after setup, before those questions, it asks for yours: papers or books
   in any format, a folder of ready notes, or an archive (zip, rar, 7z, ...). It turns them into notes on its three
   shelves and keeps them in `~/.rastack/theory/`, so they survive plugin updates. Without theory it still runs,
   and the narrative rests on the data only; it offers again before each run until you add some.

Run history and your corrections are kept in `~/.rastack/history.db`, and the theory hub in `~/.rastack/theory/`, on
your laptop. They are never uploaded.

## Update and uninstall

Local and third-party marketplaces do not update themselves. To update:

```
claude plugin marketplace update rastack
claude plugin update rastack@rastack
```

New code loads in your next session, or after `/reload-plugins`.

In other harnesses, run the three `npx skills add` commands again, then ask rastack to add its agents again.

To uninstall:

```
claude plugin uninstall rastack@rastack
claude plugin marketplace remove rastack
```

`~/.rastack` (the Python environment and `history.db`) stays. Delete it by hand to reset rastack completely.

## For maintainers

- **Validate before every release:** `claude plugin validate ./rastack/skill` and `claude plugin validate ./rastack`.
- **Self-test** (from this folder; the first command is needed once):

  ```
  uv run --no-project --python 3.11 skill/skills/rastack/scripts/cli.py setup
  uv run --no-project --python 3.11 skill/skills/rastack/scripts/cli.py selftest
  ```

- **Agents:** edit only `skill/skills/rastack/agents/*.md`. `cli.py agents` converts them for other harnesses, and
  `plugin.json` lists each agent file by name, so a new agent goes there too.
- **Version:** bump `version` in `skill/.claude-plugin/plugin.json` with every release. While a version is set, users
  only receive an update when it changes.
- **Python packages:** edit `skill/skills/rastack/requirements.in`, then rebuild the lock file from
  `skill/skills/rastack/`:

  ```
  uv pip compile requirements.in -o requirements.txt --python-version 3.11 --universal
  ```

- **Developing:** work on the forecast and the simulation in `dev/`. When a part is finished, port it into `skill/`,
  with its tests, its `SKILL.md` and agent instructions, and its packages. `dev/` is the complete pipeline as it was
  on 27 Nov 2026; it is not kept in sync with `skill/`.
- **Privacy:** never put raw exports or client data inside `skill/`. Everything in it is copied to every person who
  installs the plugin.

## License

MIT, © 2026 Revanka Mulya (`LICENSE`; the same text ships inside the plugin as `skill/LICENSE`). The bundled
`clean-user-facing-text` skill keeps its own MIT licence (see `skill/skills/README.md`).
