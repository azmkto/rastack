import contextlib
import io
import tempfile
import tomllib
from pathlib import Path

import yaml

from rastack import harness

NAMES = ['rastack-modeller', 'rastack-political-adjustment', 'rastack-social-analyst']


def test_agents_every_harness():
    """Every harness gets the three agents in a file it can parse, with name, description and prompt intact."""
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        for h, (folder, _) in harness.FOLDERS.items():
            assert harness.run(['--harness', h, '--project', tmp]) == 0
            files = sorted((Path(tmp) / folder).iterdir())
            assert [f.stem for f in files] == NAMES, (h, files)
            for f in files:
                fields, body = harness.read(harness.AGENTS / f'{f.stem}.md')
                text = f.read_text(encoding='utf-8')
                if h == 'codex':
                    got = tomllib.loads(text)
                    prompt = got['developer_instructions']
                else:
                    _, head, prompt = text.split('---\n', 2)
                    got = yaml.safe_load(head)
                    prompt = prompt.lstrip('\n')
                assert got['name'] == f.stem and got['description'] == fields['description'], (h, f)
                assert prompt == body, (h, f)
        assert harness.run(['--harness', 'codex', '--project', str(Path(tmp) / 'tidak-ada')]) == 2
