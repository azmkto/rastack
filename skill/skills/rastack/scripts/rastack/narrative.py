"""The narrative layer (T11): what the agents read and what they write back.

    cli.py evidence --run RUN_DIR                       -> RUN_DIR/evidence.json (needs deck.json: run cli.py deck first)
    cli.py narrate  --run RUN_DIR --narrative N.json    -> merges N.json into deck.json, writes the jejak_narasi sheet

evidence.json, one block per slide (key 'type' or 'type:issue', as in deck.json): its title, chart paths, the numbers
behind it as facts with ids (F...), and posts with ids (P...). Every factual sentence in the narrative cites ids.

narrative.json (written by the three agents in turn; see agents/*.md):
    {"speed": "cepat" | "lengkap",
     "slides": {"<slide key>": {"text": "<analysis box, where the slide has one>", "notes": "<speaker notes>"}},
     "analysis": [{"issue": "<label>", "title": "<headline>", "text": "<paragraph>"}],         # political adjustment
     "conclusion": {"text": "<paragraph>", "recommendations": ["<one concrete action>", ...]},  # political adjustment
     "trace": [{"part": "<slide key> | analysis:<n> | conclusion", "agent": "modeller" | "social" | "political",
                "evidence": ["F3", "P12"], "theory": ["kompleksitas-sosiofisika/Emergence of scaling in random networks.md"],
                "graph": ["aktor:...", "narasi:..."]}]}            # graph: history nodes behind claims about earlier weeks

narrate refuses: evidence ids written in the prose (they belong in the trace), unknown slide keys, evidence ids not in evidence.json, graph node ids not in the graph, theory notes that do not exist or are not on
the agent's shelf (the political adjustment may cite every shelf in the analysis and conclusion), and
analysis / conclusion / recommendations without a political trace entry (analysis items as analysis:1, analysis:2, ... in their order), an
empty conclusion, and a recommendation count outside RECOMMENDATIONS for the run's speed."""
import json
import os
import re
from pathlib import Path

# The theory hub lives on the laptop, not in the plugin: a plugin update installs into a new folder, and the notes
# are the user's own (rastack ships none). The plugin's theory/ keeps only README.md and _template.md.
THEORY = Path(os.environ.get('RASTACK_HOME', Path.home() / '.rastack')) / 'theory'
SHELVES = {'modeller': ['kompleksitas-sosiofisika'], 'social': ['sosiologi-komunikasi'], 'political': ['politik']}
N_POSTS = 5
CLOSING = ('analysis', 'conclusion')
EVIDENCE_ID = re.compile(r'\b[FP]\d{1,4}\b')             # F12, P3: evidence ids
RECOMMENDATIONS = {'cepat': (1, 3), 'lengkap': (3, 5)}     # how many recommendations the conclusion carries


def slide_key(sl):
    return f'{sl["type"]}:{sl["issue"]}' if sl.get('issue') else sl['type']


def shelf_notes():
    """{'shelf/file.md': front-matter title} of every note in the hub (files starting with '_' ignored)."""
    out = {}
    for p in sorted(THEORY.glob('*/*.md')):
        if p.name.startswith('_'):
            continue
        title = next((ln.split(':', 1)[1].strip() for ln in p.read_text(encoding='utf-8').splitlines()
                      if ln.startswith('judul:')), p.stem)
        out[f'{p.parent.name}/{p.name}'] = title
    return out


class Ids:
    """Numbered evidence ids: facts F1, F2, ... and posts P1, P2, ..., unique across the run."""

    def __init__(self):
        self.n = {'F': 0, 'P': 0}

    def __call__(self, kind, **item):
        self.n[kind] += 1
        return {'id': f'{kind}{self.n[kind]}', **item}


def _facts_posts(sl, v, analysis, ids):
    """The facts and posts behind one slide, from analysis.json."""
    t, F, P = sl['type'], [], []

    def fact(name, value):
        F.append(ids('F', name=name, value=value))

    if t == 'comparison':
        c = analysis['comparison']
        fact('akun per isu', c['accounts'])
        fact('indeks net sentiment per hari (100 m, akun)', c['net_index'])
        return F, P
    if t == 'sentiment':
        fact('periode laporan', analysis['period'])
        if v.get('previous'):                  # history: the latest earlier run of the same issue label
            fact('run sebelumnya, isu yang sama (riwayat)', v['previous'])
        fact('unggahan / akun', {'unggahan': v['posts'], 'akun': v['accounts']})
        fact('akun per kelas sentimen', v['shares'])
        fact('akun per platform', v['platforms'])
        fact('kelas sentimen per platform (akun)', v['per_media'])
    elif t == 'topic_trend':
        for pk in v['peaks']:
            fact(f'puncak {pk["bin"]}', {'akun aktif': pk['active'], 'catatan': pk['note'], 'topik': pk.get('topics')})
            P += [ids('P', text=x, source=f'puncak {pk["bin"]}') for x in pk['examples'][:2]]
    elif t in ('topic_space', 'percakapan'):
        for r in v['topics']['table']:
            fact(f'topik {r["topic"]}', {k: r.get(k) for k in ('label', 'keywords', 'posts', 'posts_positive',
                                                               'posts_negative', 'accounts', 'm', 'sentiment')})
            if t == 'topic_space':
                P += [ids('P', text=r[k], source=f'topik {r["topic"]}') for k in ('example_1', 'example_2') if r.get(k)]
    elif t == 'sna':                    # topics per community, behaviour, flow (user, 20 Nov); the shape: sna_stats
        cf = v['sna'].get('communities')
        if cf:
            from .network import named_communities
            from .topics import names
            fact('topik per komunitas (warna di grafik; porsi unggahan anggota, nada bersih)',
                 named_communities(cf, names(v['topics']['table'])))
            fact('perilaku akun', cf['perilaku'])
            fact('aliran informasi', cf['aliran'])
        for a in v['sna']['accounts'][:N_POSTS]:
            fact(f'akun {a["account"]}', {k: a[k] for k in a if k not in ('own_posts', 'taken_up_in')})
            P += [ids('P', text=x, source=f'unggahan {a["account"]}') for x in a['own_posts'][:1]]
            P += [ids('P', text=x, source=f'mengangkat {a["account"]}') for x in a['taken_up_in'][:1]]
    elif t == 'sna_stats':
        fact('ringkasan jaringan', v['sna']['summary'])
        fact('statistik sentralitas', v['sna'].get('stats'))
        fact('akun teratas per ukuran', [{k: a[k] for k in a if k not in ('own_posts', 'taken_up_in')}
                                         for a in v['sna']['accounts']])
    elif t in ('topic_bipartite', 'topic_projection'):
        tn = v['topic_network']
        fact('jaringan topik-akun', {k: x for k, x in tn.items() if k not in ('draft', 'bipartite', 'camps')})
        fact('akun per topik' if t == 'topic_bipartite' else 'anggota kubu',
             tn.get('bipartite') if t == 'topic_bipartite' else tn.get('camps'))
    elif t == 'wordcloud':
        fact('kata khas per sentimen', v['wordcloud'].get('terms'))
    return F, P


def evidence(argv):
    import argparse
    ap = argparse.ArgumentParser(prog='cli.py evidence')
    ap.add_argument('--run', required=True)
    a = ap.parse_args(argv)
    run = Path(a.run)
    analysis = json.loads((run / 'analysis.json').read_text(encoding='utf-8'))
    spec = json.loads((run / 'deck.json').read_text(encoding='utf-8'))
    ids, blocks = Ids(), {}
    from . import history
    for label, v in analysis['issues'].items():
        v['previous'] = history.previous(run, label)
    for sl in spec['slides']:
        v = analysis['issues'].get(sl.get('issue'), {})
        F, P = _facts_posts(sl, v, analysis, ids)
        blocks[slide_key(sl)] = {'type': sl['type'], 'issue': sl.get('issue'), 'title': ' '.join(sl['title']),
                                 'charts': {k: str(run / p) for k, p in sl.get('images', {}).items()},
                                 'has_text_box': sl['type'] in TEXT_SLIDES, 'draft': sl.get('text', ''),
                                 'facts': F, 'posts': P}
    out = {'run': str(run), 'speed': analysis.get('speed'), 'period': analysis['period'],
           'issues': list(analysis['issues']), 'theory': shelf_notes(), 'slides': blocks,
           'koreksi': history.corrections(),      # per agent: its last corrections by the user (cli.py record)
           'brief': json.loads((run / 'brief.json').read_text(encoding='utf-8'))    # the user's needs (first gate)
           if (run / 'brief.json').exists() else {}}
    (run / 'evidence.json').write_text(json.dumps(strict(out), indent=1, ensure_ascii=False, default=str,
                                                  allow_nan=False), encoding='utf-8')
    print(f'evidence.json: {len(blocks)} slide, {ids.n["F"]} fakta, {ids.n["P"]} unggahan; '
          f'{len(out["theory"])} catatan teori di hub')
    return 0


TEXT_SLIDES = {'sna', 'sna_stats', 'topic_bipartite', 'topic_projection'}   # slides with an analysis box


def strict(x):
    """NaN / inf -> None, recursively, so evidence.json is strict JSON."""
    if isinstance(x, dict):
        return {k: strict(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [strict(v) for v in x]
    if isinstance(x, float) and x != x or x in (float('inf'), float('-inf')):
        return None
    return x


def check(nar, ev, complete=False):
    """Every rule of the contract; returns the list of problems (empty = valid). complete: also require notes on
    every slide and the analysis box on every slide that has one (narrate's final merge)."""
    errs, keys = [], set(ev['slides'])
    if complete:
        for k, b in ev['slides'].items():
            n = nar.get('slides', {}).get(k, {})
            if not n.get('notes'):
                errs.append(f'slide "{k}": catatan (notes) kosong')
            if b.get('has_text_box') and not n.get('text'):
                errs.append(f'slide "{k}": kotak analisis (text) kosong')
    known = {f['id'] for b in ev['slides'].values() for f in b['facts'] + b['posts']}
    notes = set(ev['theory'])
    for k in nar.get('slides', {}):
        if k not in keys:
            errs.append(f'slide "{k}" tidak ada; pilihan: {sorted(keys)}')
    for name, box, key in prose_parts(nar):            # ids belong in the trace, never in what the audience reads
        ids = EVIDENCE_ID.findall(str(box[key]))
        if ids:
            errs.append(f'{name}: id bukti {sorted(set(ids))} tertulis di teks; id bukti hanya di trace')
    graph_ids = None                                    # loaded only when a trace cites the graph
    for tr in nar.get('trace', []):
        agent = tr.get('agent')
        if agent not in SHELVES:
            errs.append(f'agen tidak dikenal di trace: {agent}')
            continue
        allowed = SHELVES[agent]
        if agent == 'political' and tr['part'] in closing_parts(nar):   # the finaliser cites chains across shelves
            allowed = [s for v in SHELVES.values() for s in v]
        for e in tr.get('evidence', []):
            if e not in known:
                errs.append(f'{tr["part"]}: bukti {e} tidak ada di evidence.json')
        if tr.get('graph'):
            if graph_ids is None:
                from .graph import load
                graph_ids = set(load())
            errs += [f'{tr["part"]}: node graf {g} tidak ada' for g in tr['graph'] if g not in graph_ids]
        for n in tr.get('theory', []):
            if n not in notes:
                errs.append(f'{tr["part"]}: catatan teori {n} tidak ada di hub')
            elif n.split('/')[0] not in allowed:
                errs.append(f'{tr["part"]}: {agent} memakai {n}, di luar raknya ({allowed})')
        if tr['part'] not in keys and tr['part'] not in closing_parts(nar):
            errs.append(f'trace: bagian "{tr["part"]}" tidak dikenal; bagian penutup: {closing_parts(nar)}')
    political = {tr['part'] for tr in nar.get('trace', []) if tr.get('agent') == 'political'}
    for part in closing_parts(nar):
        if part not in political:
            errs.append(f'{part} hanya boleh ditulis political adjustment (tidak ada di trace-nya)')
    c = nar.get('conclusion')
    if c is not None:
        lo, hi = RECOMMENDATIONS.get(nar.get('speed'), RECOMMENDATIONS['lengkap'])
        if not str(c.get('text', '')).strip():
            errs.append('conclusion: teks kesimpulan kosong')
        if not lo <= len(c.get('recommendations', [])) <= hi:
            errs.append(f'conclusion: {len(c.get("recommendations", []))} rekomendasi; untuk {nar.get("speed")} '
                        f'harus {lo}-{hi}')
    return errs


def closing_parts(nar):
    """The trace part names of the closing slides this narrative has: analysis:1.., conclusion."""
    return [f'analysis:{i}' for i in range(1, len(nar.get('analysis', [])) + 1)] + (
        ['conclusion'] if nar.get('conclusion') is not None else [])


def narrate(argv):
    import argparse
    ap = argparse.ArgumentParser(prog='cli.py narrate')
    ap.add_argument('--run', required=True)
    ap.add_argument('--narrative', required=True)
    a = ap.parse_args(argv)
    run = Path(a.run)
    nar = json.loads(Path(a.narrative).read_text(encoding='utf-8'))
    ev = json.loads((run / 'evidence.json').read_text(encoding='utf-8'))
    errs = check(nar, ev, complete=True)
    if errs:
        print('narrative.json ditolak:\n- ' + '\n- '.join(errs))
        return 1
    spec_path = run / 'deck.json'
    spec = json.loads(spec_path.read_text(encoding='utf-8'))
    spec['slides'] = [sl for sl in spec['slides'] if sl['type'] not in CLOSING]       # re-narrating replaces them
    for sl in spec['slides']:
        n = nar.get('slides', {}).get(slide_key(sl), {})
        if n.get('text') and sl['type'] in TEXT_SLIDES:
            sl['text'] = n['text']
        if n.get('notes'):
            sl['notes'] = n['notes']
    month = spec.get('date', '').upper()
    for item in nar.get('analysis', []):
        spec['slides'].append({'type': 'analysis', 'issue': item.get('issue'), 'title': ['ANALYSIS', month],
                               'heading': item['title'], 'text': item['text']})
    if nar.get('conclusion'):
        c = nar['conclusion']
        spec['slides'].append({'type': 'conclusion', 'title': ['KESIMPULAN &', 'REKOMENDASI'], 'text': c['text'],
                               'recommendations': c.get('recommendations', [])})
    spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding='utf-8')
    write_trace(run, nar, ev)
    print(f'deck.json: narasi untuk {len(nar.get("slides", {}))} slide, {len(nar.get("analysis", []))} analisis, '
          f'{"dengan" if nar.get("conclusion") else "tanpa"} kesimpulan. Jalankan cli.py deck untuk membangun ulang.')
    return 0


def write_trace(run, nar, ev):
    """The jejak_narasi sheet: which evidence and which hub notes each part of the narrative rests on."""
    from openpyxl import load_workbook
    path = run / 'hasil_analisis.xlsx'
    book = load_workbook(path)
    if 'jejak_narasi' in book.sheetnames:
        book.remove(book['jejak_narasi'])
    ws = book.create_sheet('jejak_narasi')
    ws.append(['bagian', 'agen', 'bukti', 'catatan teori', 'judul catatan', 'node graf (riwayat)'])
    for tr in nar.get('trace', []):
        ws.append([tr['part'], tr['agent'], ', '.join(tr.get('evidence', [])), ', '.join(tr.get('theory', [])),
                   '; '.join(ev['theory'].get(n, '') for n in tr.get('theory', [])), ', '.join(tr.get('graph', []))])
    book.save(path)


# ---------- cleaning (bundled skills/clean-user-facing-text) ----------
CLEANER = Path(__file__).resolve().parents[3] / 'clean-user-facing-text' / 'scripts'   # the plugin's skills/


def prose_parts(doc):
    """(name, container, key) of every prose string in a narrative.json (dict) or an ops.json (list of edits)."""
    if isinstance(doc, list):
        for i, op in enumerate(doc, 1):
            for f in ('replace', 'text'):
                if isinstance(op.get(f), str) and op[f].strip():
                    yield f'suntingan {i}.{f}', op, f
        return
    for k, s in doc.get('slides', {}).items():
        for f in ('text', 'notes'):
            if s.get(f):
                yield f'{k}.{f}', s, f
    for i, a in enumerate(doc.get('analysis', []), 1):
        for f in ('title', 'text'):
            if a.get(f):
                yield f'analysis:{i}.{f}', a, f
    c = doc.get('conclusion') or {}
    if c.get('text'):
        yield 'conclusion.text', c, 'text'
    for i in range(len(c.get('recommendations', []))):
        yield f'conclusion.rekomendasi:{i + 1}', c['recommendations'], i


def clean(argv):
    """`cli.py clean --file N.json`: the bundled clean-user-facing-text skill's deterministic Unicode pass on every
    prose string (in place), and its stylometry tier per string. Strings scored 'high' are listed: rewrite each once by
    the skill's rules (every number and claim kept), then run clean again."""
    import argparse
    import sys
    ap = argparse.ArgumentParser(prog='cli.py clean')
    ap.add_argument('--file', required=True, help='narrative.json or ops.json')
    a = ap.parse_args(argv)
    sys.path.insert(0, str(CLEANER))
    from score_stylometry import score_text_stylometry
    from text_unicode import clean_text
    path = Path(a.file)
    doc = json.loads(path.read_text(encoding='utf-8'))
    stripped, high, n = 0, [], 0
    for name, box, key in prose_parts(doc):
        n += 1
        text = clean_text(box[key], normalize_spaces=False)[0]
        if text != box[key]:
            stripped += 1
            box[key] = text
        if score_text_stylometry(text).density_tier == 'high':
            high.append(name)
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding='utf-8')
    print(f'{n} teks diperiksa; {stripped} dibersihkan dari karakter tersembunyi; '
          + (f'{len(high)} perlu ditulis ulang sekali: {", ".join(high)}' if high else 'tidak ada yang perlu ditulis ulang'))
    return 0
