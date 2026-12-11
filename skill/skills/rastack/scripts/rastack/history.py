"""Run history (T14): one SQLite file per laptop, ~/.rastack/history.db (or $RASTACK_HOME/history.db), outside the
plugin so updates keep it; never raw posts. Tables (the graph's history nodes and edges live in the same file,
see graph.py):

    runs         one row per run folder: when, folder, report period, bin, speed, issues, latest deck version
    series       per run and issue: posts, active accounts, accounts per class and their shares, net sentiment m,
                 the three largest topics: the week-on-week numbers
    corrections  `cli.py record`: per text box the user changed, the agent that wrote it, Claude's text and theirs
    profile      the user's answers to the first gate (PROFILE fields), the latest set; shown and confirmed each run

    cli.py history [--issue LABEL] [--n 20] [--excel FILE]  -> recent runs, or an issue's week-on-week rows;
                                                               --excel writes every table to one workbook
    cli.py record --run RUN_DIR [--final FILE]   -> compares the final deck (default: the latest version) with deck_v1
    cli.py profile [--set FILE.json]             -> the saved profile (empty on a first run), or save new answers

A run folder analysed again replaces its own rows. The agents read the last corrections to their own parts
(evidence.json 'koreksi'); the previous run of the same issue becomes a fact on its sentiment slide.
"""
import os
from pathlib import Path

import pandas as pd

AGENTS = ('modeller', 'social', 'political')      # who wrote a part last: the latest agent in this order with a trace
N_CORRECTIONS = 10                                # per agent, in evidence.json
TEXT_SLOTS = ('text', 'closing', 'closing2', 'recommendations', 'recap')         # boxes whose text the agents write (recap: the topic summaries)


TABLES = ('runs', 'series', 'corrections', 'profile')
PROFILE = {                     # the first gate: what rastack asks a new user, and what every agent reads as the brief
    'nama': 'who the user is',
    'peran_latar': "their role and background, and how familiar they are with the method",
    'audiens_tujuan': 'who the deck is for and what decision or meeting it serves',
    'pengetahuan_awal': 'their current read of the issue, angles to test, things to avoid',
    'sasaran_rekomendasi': 'whose actions the recommendations may address (client actors, the team, both)',
}


def db():
    p = Path(os.environ.get('RASTACK_HOME', Path.home() / '.rastack')) / 'history.db'
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def now():
    return pd.Timestamp.now().isoformat(timespec='seconds')


def connect():
    import sqlite3
    return sqlite3.connect(db())


def read(table):
    """A history table as strings ('' for empty), or an empty frame when it does not exist yet."""
    from contextlib import closing
    with closing(connect()) as con:
        if not con.execute('SELECT 1 FROM sqlite_master WHERE type="table" AND name=?', (table,)).fetchone():
            return pd.DataFrame()
        return pd.read_sql(f'SELECT * FROM "{table}"', con).fillna('').astype(str)


def write(table, frame):
    from contextlib import closing
    with closing(connect()) as con, con:
        frame.astype(str).to_sql(table, con, if_exists='replace', index=False)


def replace_run(table, run, rows):
    """Write `rows` (records) for `run` into a table, dropping that run's earlier rows; rows keep the order runs
    were recorded in."""
    old = read(table)
    if not old.empty:
        old = old[old['run'] != run]
    write(table, pd.concat([old, pd.DataFrame(rows, dtype=str)], ignore_index=True))


def run_id(run_dir):
    return str(Path(run_dir).resolve())


def top_topics(table, k=3):
    from .topics import OTHER, display_label
    t = pd.DataFrame(table)
    t = t.assign(shown=t.apply(display_label, axis=1))
    return '; '.join(t[t['shown'] != OTHER].groupby('shown', sort=False)['posts'].sum()
                     .sort_values(ascending=False).index[:k])


def series_row(run, when, period, label, v):
    s = v['shares']
    n = sum(s.values()) or 1
    return {'run': run, 'waktu': when, 'periode': period, 'isu': label, 'unggahan': v['posts'], 'akun': v['accounts'],
            **{f'akun_{c}': s.get(c, 0) for c in ('positive', 'neutral', 'negative')},
            **{f'persen_{c}': round(100 * s.get(c, 0) / n, 1) for c in ('positive', 'neutral', 'negative')},
            'net_sentiment_m': round((s.get('positive', 0) - s.get('negative', 0)) / n, 3),
            'topik_teratas': top_topics(v['topics']['table']) if v.get('topics') else ''}


def record_run(run_dir, result):
    """After analyze: the run and its numbers per issue."""
    run, when = run_id(run_dir), now()
    issues = {k: v for k, v in result['issues'].items() if v.get('posts')}
    replace_run('runs', run, [{'run': run, 'waktu': when, 'periode': result['period'], 'bin': result['freq'],
                                   'speed': result['speed'], 'isu': '; '.join(issues), 'deck_terakhir': ''}])
    replace_run('series', run, [series_row(run, when, result['period'], k, v) for k, v in issues.items()])


def update_topics(run_dir, issue, table):
    """After cli.py label: the run's top topics of `issue` under their new names."""
    s = read('series')
    if s.empty:
        return
    hit = (s['run'] == run_id(run_dir)) & (s['isu'] == issue)
    if hit.any():
        s.loc[hit, 'topik_teratas'] = top_topics(table)
        write('series', s)


def set_latest(run_dir, deck_path):
    """After cli.py deck / edit: the run's latest deck version (no row is made for a run analyze never recorded)."""
    r = read('runs')
    hit = r['run'] == run_id(run_dir) if not r.empty else None
    if hit is not None and hit.any():
        r.loc[hit, 'deck_terakhir'] = Path(deck_path).name
        write('runs', r)


def previous(run_dir, issue):
    """The series row of the latest other run of the same issue label recorded before this one, or None."""
    s = read('series')
    if s.empty:
        return None
    mine = s.index[(s['run'] == run_id(run_dir)) & (s['isu'] == issue)]
    earlier = s[(s['run'] != run_id(run_dir)) & (s['isu'] == issue)]
    if len(mine):
        earlier = earlier[earlier.index < mine[0]]           # rows are appended as runs are recorded
    return earlier.iloc[-1].drop('run').to_dict() if not earlier.empty else None


def corrections(n=N_CORRECTIONS):
    """{agent: its last n corrections as records (slide, box, Claude's text, final text)}."""
    c = read('corrections')
    if c.empty:
        return {}
    cols = ['slide', 'kotak', 'teks_claude', 'teks_final']
    return {a: g.sort_values('waktu').tail(n)[cols].to_dict('records') for a, g in c.groupby('agen')}


# ---------- record: what the user changed in Claude's text ----------
def owner(part, trace):
    """The agent who wrote a part last (closing slides are the political agent's, the recap the modeller's)."""
    agents = {tr.get('agent') for tr in trace if tr.get('part') == part}
    return next((a for a in reversed(AGENTS) if a in agents), None)


def boxes(prs):
    """{(shape name, k): text} of the agents' text boxes and {(slide key, k): notes}; k counts repeats of a name."""
    from .deck import parse_name
    texts, notes, seen = {}, {}, {}
    for slide in prs.slides:
        key = None
        for sh in slide.shapes:
            k = parse_name(sh.name)
            if not k:
                continue
            key = k[0]
            if k[1] in TEXT_SLOTS and sh.has_text_frame:
                i = seen[sh.name] = seen.get(sh.name, -1) + 1
                texts[(sh.name, i)] = sh.text_frame.text.strip()
        if key and slide.has_notes_slide:
            i = seen[('notes', key)] = seen.get(('notes', key), -1) + 1
            notes[(key, i)] = slide.notes_slide.notes_text_frame.text.strip()
    return texts, notes


def diff(first, final, trace):
    """Correction rows for every agent text box or speaker note whose text differs between the two decks. Boxes
    and slides the user deleted are not corrections."""
    from .deck import parse_name
    (t0, n0), (t1, n1) = boxes(first), boxes(final)
    rows = []
    for (name, i), before in t0.items():
        after = t1.get((name, i))
        if after is None or after == before:
            continue
        key, slot = parse_name(name)
        agent = ({'recap': 'modeller'}.get(slot) or ('political' if slot in ('closing', 'closing2', 'recommendations') else None) or owner(key, trace))
        rows.append({'slide': key, 'kotak': slot, 'agen': agent or '', 'teks_claude': before, 'teks_final': after})
    for (key, i), before in n0.items():
        after = n1.get((key, i))
        if after is not None and after != before:
            rows.append({'slide': key, 'kotak': 'notes', 'agen': owner(key, trace) or '', 'teks_claude': before,
                         'teks_final': after})
    return rows


def record(argv):
    import argparse
    import json

    from pptx import Presentation

    from .deck import versions
    ap = argparse.ArgumentParser(prog='cli.py record')
    ap.add_argument('--run', required=True)
    ap.add_argument('--final', help='the final deck the user sent back (default: the latest deck_vN.pptx)')
    a = ap.parse_args(argv)
    run_dir = Path(a.run)
    vs = versions(run_dir)
    if not vs:
        raise SystemExit(f'Belum ada deck_vN.pptx di {run_dir}; tidak ada yang dibandingkan')
    final = Path(a.final) if a.final else vs[-1]
    try:
        final_prs = Presentation(final)
    except Exception as e:                                      # the user's upload, not a rastack fault
        raise SystemExit(f'FILE TIDAK DIKENALI: {final.name}: tidak bisa dibuka sebagai .pptx ({type(e).__name__})')
    nar = run_dir / 'narrative.json'
    trace = json.loads(nar.read_text(encoding='utf-8')).get('trace', []) if nar.exists() else []
    rows = diff(Presentation(vs[0]), final_prs, trace)
    run, when = run_id(run_dir), now()
    replace_run('corrections', run, [{'run': run, 'waktu': when, **r} for r in rows])
    per = pd.Series([r['agen'] or '-' for r in rows]).value_counts().to_dict() if rows else {}
    print(f'{len(rows)} kotak teks diubah dari {vs[0].name} ke {final.name}'
          + (f': {per}' if per else '') + f'. Disimpan di {db()}')
    return 0


def get_profile():
    """The saved profile as a dict, or {} on a first run."""
    p = read('profile')
    return {} if p.empty else p.iloc[-1].drop('waktu', errors='ignore').to_dict()


def profile(argv):
    import argparse
    import json
    ap = argparse.ArgumentParser(prog='cli.py profile')
    ap.add_argument('--set', help='JSON with the PROFILE fields: the user\'s answers')
    a = ap.parse_args(argv)
    if a.set:
        answers = json.loads(Path(a.set).read_text(encoding='utf-8'))
        missing = [k for k in PROFILE if not str(answers.get(k, '')).strip()]
        if missing:
            raise SystemExit(f'Profil belum lengkap: {missing} (' + '; '.join(PROFILE[k] for k in missing) + ')')
        write('profile', pd.DataFrame([{**{k: answers[k] for k in PROFILE}, 'waktu': now()}]))
        print('Profil disimpan.')
        return 0
    p = get_profile()
    print(json.dumps(p, indent=1, ensure_ascii=False) if p else
          'Belum ada profil: ini run pertama. Tanyakan: ' + '; '.join(f'{k} ({v})' for k, v in PROFILE.items()))
    return 0


def show(argv):
    import argparse
    ap = argparse.ArgumentParser(prog='cli.py history')
    ap.add_argument('--issue')
    ap.add_argument('--n', type=int, default=20)
    ap.add_argument('--excel', help='write every history table to this .xlsx (for the user to open)')
    a = ap.parse_args(argv)
    if a.excel:
        with pd.ExcelWriter(a.excel) as xl:
            for t in TABLES:
                read(t).to_excel(xl, sheet_name=t, index=False)
        print(f'Riwayat: {a.excel}')
        return 0
    if not a.issue:
        r = read('runs')
        if r.empty:
            print(f'Belum ada riwayat di {db()}')
            return 0
        for _, x in r.sort_values('waktu').tail(a.n).iterrows():
            print(f'{x["waktu"][:16]} | {x["isu"]} | {x["periode"]} | {x["speed"]}, bin {x["bin"]} | '
                  f'{x["deck_terakhir"] or "belum ada deck"} | {x["run"]}')
        return 0
    s = read('series')
    s = s[s['isu'] == a.issue] if not s.empty else s
    if s.empty:
        print(f'Belum ada riwayat untuk isu "{a.issue}"')
        return 0
    cols = ['waktu', 'periode', 'akun', 'persen_positive', 'persen_negative', 'net_sentiment_m', 'topik_teratas']
    print(s.sort_values('waktu').tail(a.n)[cols].to_string(index=False))
    return 0
