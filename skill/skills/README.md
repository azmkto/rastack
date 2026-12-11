# Bundled skills

Skills rastack carries so every teammate who installs it has them. The orchestrator and the agents read these
SKILL.md files and follow them; no separate install is needed.

| Folder | What it does in rastack | Origin |
|---|---|---|
| `clean-user-facing-text/` | cleans every narrative text before the deck is built (`cli.py clean`, then a rewrite of the texts it flags) and the text of chat edits and theory notes | copied unchanged from watermarks-remover 0.7.0 (github.com/guillaumemeyer/watermarks-remover, commit 1181fd4, 2 Oct 2026), MIT licence in its folder |
| `rastack-pdf-to-note/` | turns a paper a teammate gives into notes on the right shelf of `theory/` | adapted from the team's `pdf-to-note` skill (BDSI Repo, `.claude/skills/pdf-to-note`) |

To update the copied skill, copy the folder again from a newer watermarks-remover and keep its LICENSE.
