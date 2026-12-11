"""Add rastack's three agents (agents/*.md) to another harness, in that harness's own subagent format.

    cli.py agents --harness codex --global            # ~/.codex/agents/rastack-*.toml
    cli.py agents --harness gemini --project <folder>  # <folder>/.gemini/agents/rastack-*.md

Formats as the harnesses documented them in Dec 2026: Codex = TOML with name, description, developer_instructions;
Claude Code, Cursor, Gemini CLI and Antigravity = Markdown with YAML frontmatter, the body being the prompt.
Standard library only: it runs before rastack's environment exists.
"""
import argparse
import json
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[2] / 'agents'

# harness: (folder inside a project, folder inside the home directory)
FOLDERS = {
    'claude': ('.claude/agents', '.claude/agents'),
    'cursor': ('.cursor/agents', '.cursor/agents'),
    'codex': ('.codex/agents', '.codex/agents'),
    'gemini': ('.gemini/agents', '.gemini/agents'),
    'antigravity': ('.agents/agents', '.gemini/config/agents'),
}

# Extra frontmatter lines per Markdown harness (Claude Code keeps the agent's own tools line). Cursor and Gemini CLI
# give a subagent every tool when none are listed.
EXTRA = {
    'cursor': [],
    # Gemini CLI stops a subagent after 30 turns / 10 minutes by default: too short for the modeller on lengkap
    'gemini': ['max_turns: 100', 'timeout_mins: 60'],
    # ponytail: only the tool names Antigravity's docs confirm (a wrong name hangs the agent), so no search or web
    # tool; grep runs through run_command. Add those names once Antigravity documents them.
    'antigravity': ['tools: [read_file, edit_file, write_file, run_command]', 'mainAgent: false'],
}


def read(path):
    """A Claude Code agent file -> (frontmatter fields, body)."""
    _, head, body = path.read_text(encoding='utf-8').split('---\n', 2)
    return dict(line.split(': ', 1) for line in head.strip().splitlines()), body.lstrip('\n')


def render(harness, fields, body):
    """One agent in the harness's format -> (file name, text)."""
    name = fields['name']
    desc = json.dumps(fields['description'], ensure_ascii=False)     # a JSON string is a valid YAML and TOML string
    if harness == 'codex':
        assert "'''" not in body, f'{name}: the body cannot hold a TOML literal string'
        return f'{name}.toml', (f'name = "{name}"\ndescription = {desc}\n'
                                f"developer_instructions = '''\n{body}'''\n")
    extra = [f'tools: {fields["tools"]}'] if harness == 'claude' else EXTRA[harness]
    head = ['---', f'name: {name}', f'description: {desc}', *extra, '---', '']
    return f'{name}.md', '\n'.join(head) + body


def run(argv):
    p = argparse.ArgumentParser(prog='cli.py agents', description=__doc__.splitlines()[0])
    p.add_argument('--harness', required=True, choices=FOLDERS)
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument('--global', dest='home', action='store_true', help="every project of this laptop's user")
    where.add_argument('--project', type=Path, help='one project folder only')
    a = p.parse_args(argv)
    if a.project and not a.project.is_dir():
        print(f'Folder proyek tidak ada: {a.project}')
        return 2
    in_project, in_home = FOLDERS[a.harness]
    out = Path.home() / in_home if a.home else a.project / in_project
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted(AGENTS.glob('*.md')):
        name, text = render(a.harness, *read(path))
        (out / name).write_text(text, encoding='utf-8')
        print(out / name)
    print(f'AGEN TERPASANG untuk {a.harness}; dipakai mulai sesi berikutnya.')
    return 0
