"""rastack command line.

Every command goes through uv, so it works on a laptop with no Python installed:

    uv run --no-project --python 3.11 scripts/cli.py setup

`setup` builds a private environment in ~/.rastack/env (override with RASTACK_HOME).
Every other command re-runs itself inside that environment, so the caller never has
to activate anything. This file imports only the standard library until it is
inside the environment.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = Path(os.environ.get('RASTACK_HOME', Path.home() / '.rastack'))
ENV = HOME / 'env'
PY = ENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
REQ = ROOT / 'requirements.txt'
STAMP = ENV / '.installed-requirements'      # copy of the requirements.txt last installed
PYTHON = '3.11'
KEY_PACKAGES = ['pandas', 'numpy', 'scikit-learn', 'python-pptx', 'bertopic',
                'model2vec', 'networkx', 'wordcloud', 'markitdown']


def say(msg):
    print(msg, flush=True)


def in_env():
    return PY.exists() and Path(sys.prefix).resolve() == ENV.resolve()


def setup():
    """Create ~/.rastack/env and install the pinned packages; does nothing when already current."""
    uv = shutil.which('uv')
    if not uv:
        say('SETUP GAGAL: program "uv" belum terpasang. Minta izin pengguna lalu pasang uv '
            '(lihat SKILL.md bagian Persiapan), kemudian jalankan setup lagi.')
        return 1
    HOME.mkdir(parents=True, exist_ok=True)
    if not PY.exists():
        say(f'Membuat lingkungan Python {PYTHON} di {ENV} ...')
        subprocess.run([uv, 'venv', str(ENV), '--python', PYTHON], check=True)
    want = REQ.read_text(encoding='utf-8')
    if not STAMP.exists() or STAMP.read_text(encoding='utf-8') != want:
        say('Memasang paket (sekali saja, beberapa menit) ...')
        subprocess.run([uv, 'pip', 'install', '-r', str(REQ), '--python', str(PY)], check=True)
        STAMP.write_text(want, encoding='utf-8')
    return subprocess.run([str(PY), str(Path(__file__).resolve()), 'status']).returncode


def status():
    """Plain-language report of what this laptop has."""
    from importlib.metadata import PackageNotFoundError, version

    from rastack.deck import find_exporters
    say(f'Python {sys.version.split()[0]} di {ENV}')
    missing = []
    for p in KEY_PACKAGES:
        try:
            say(f'  {p:<14} {version(p)}')
        except PackageNotFoundError:
            missing.append(p)
    exporters = find_exporters()
    say(f'PowerPoint: {"ada" if "powerpoint" in exporters else "tidak ada"} | '
        f'LibreOffice: {"ada" if "libreoffice" in exporters else "tidak ada"}')
    if not exporters:
        say('  PDF tidak bisa dibuat otomatis; pengguna akan menerima .pptx saja.')
    from collections import Counter

    from rastack.narrative import SHELVES, THEORY, shelf_notes
    shelves = sorted({s for v in SHELVES.values() for s in v})
    for s in shelves:                               # so notes written by hand or by pdf-to-note have their shelf
        (THEORY / s).mkdir(parents=True, exist_ok=True)
    per = Counter(k.split('/')[0] for k in shelf_notes())
    say(f'Hub teori {THEORY}: ' + ', '.join(f'{s} {per[s]}' for s in shelves))
    if not per:
        say('  HUB TEORI KOSONG: tanyakan teori ke pengguna (SKILL.md, Persiapan). Tanpa teori, narasi hanya dari data.')
    if missing:
        say(f'PAKET HILANG: {", ".join(missing)}. Jalankan setup lagi.')
        return 1
    say('SIAP')
    return 0


def selftest():
    """Run every test_* function in tests/test_*.py; print one line per test."""
    failed = 0
    for path in sorted((ROOT / 'tests').glob('test_*.py')):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name in sorted(n for n in dir(mod) if n.startswith('test_')):
            try:
                getattr(mod, name)()
                say(f'PASS {path.stem}.{name}')
            except (Exception, SystemExit):              # a refusal inside a test is a failure, not the end
                failed += 1
                say(f'FAIL {path.stem}.{name}\n{traceback.format_exc()}')
    say('selftest: semua lulus' if not failed else f'selftest: {failed} gagal')
    return 1 if failed else 0


def analyze(*argv):
    from rastack.analyze import run
    return run(list(argv))


def inspect(*argv):
    from rastack.analyze import inspect
    return inspect(list(argv))


def sample(*argv):
    from rastack.analyze import sample
    return sample(list(argv))


def label(*argv):
    from rastack.analyze import label
    return label(list(argv))


def evidence(*argv):
    from rastack.narrative import evidence
    return evidence(list(argv))


def narrate(*argv):
    from rastack.narrative import narrate
    return narrate(list(argv))


def history(*argv):
    from rastack.history import show
    return show(list(argv))


def record(*argv):
    from rastack.history import record
    return record(list(argv))


def profile(*argv):
    from rastack.history import profile
    return profile(list(argv))


def graph(*argv):
    from rastack.graph import run
    return run(list(argv))


def clean(*argv):
    from rastack.narrative import clean
    return clean(list(argv))


def deck(*argv):
    from rastack.deck import run
    return run(list(argv))


def edit(*argv):
    from rastack.edit import run
    return run(list(argv))


def agents(*argv):
    sys.path.insert(0, str(HERE))
    from rastack.harness import run
    return run(list(argv))


COMMANDS = {'status': status, 'selftest': selftest, 'inspect': inspect, 'sample': sample, 'analyze': analyze, 'label': label, 'deck': deck,
            'evidence': evidence, 'narrate': narrate, 'edit': edit, 'clean': clean,
            'history': history, 'record': record, 'graph': graph,
            'profile': profile}


def main(argv):
    for stream in (sys.stdout, sys.stderr):        # Windows consoles default to cp1252; labels and posts are not
        stream.reconfigure(encoding='utf-8', errors='replace')
    cmd = argv[0] if argv else 'status'
    if cmd == 'setup':
        return setup()
    if cmd == 'agents':                            # standard library only, so it works before setup
        return agents(*argv[1:])
    if cmd not in COMMANDS:
        say(f'Perintah tidak dikenal: {cmd}. Pilihan: setup, agents, {", ".join(COMMANDS)}')
        return 2
    if not in_env():
        if not PY.exists():
            say('Lingkungan belum siap. Jalankan dulu: uv run --no-project --python 3.11 scripts/cli.py setup')
            return 1
        return subprocess.run([str(PY), str(Path(__file__).resolve()), *argv]).returncode
    sys.path.insert(0, str(HERE))
    try:
        return COMMANDS[cmd](*argv[1:])
    except Exception:          # a fault in rastack; problems in the user's input exit earlier with a plain message
        log = HOME / 'galat.txt'
        log.write_text(traceback.format_exc(), encoding='utf-8')
        say(f'GALAT: langkah "{cmd}" gagal karena kesalahan di rastack, bukan di data pengguna. Rincian: {log}')
        return 3


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
