import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from rastack import graph


@contextmanager
def _sandbox():
    """A throwaway hub (two shelves) and history; the module's paths point at it while the test runs."""
    old = os.environ.get('RASTACK_HOME'), graph.THEORY, graph.GRAPH_FILE
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for shelf, name, text in (('kompleksitas-sosiofisika', 'pa.md', 'PA'), ('politik', 'support.md', 'Support')):
            (t / 'theory' / shelf).mkdir(parents=True)
            (t / 'theory' / shelf / name).write_text(text, encoding='utf-8')
        os.environ['RASTACK_HOME'] = str(t / 'home')
        graph.THEORY, graph.GRAPH_FILE = t / 'theory', t / 'theory' / '_graph.json'
        try:
            yield t
        finally:
            graph.THEORY, graph.GRAPH_FILE = old[1], old[2]
            if old[0] is None:
                os.environ.pop('RASTACK_HOME')
            else:
                os.environ['RASTACK_HOME'] = old[0]


def test_import_copies_ready_notes_with_their_graph_and_lists_the_rest():
    import zipfile
    with _sandbox() as t:
        src = t / 'given'
        (src / 'politik').mkdir(parents=True)
        (src / 'politik' / 'a.md').write_text('# A', encoding='utf-8')                            # in a shelf folder
        (src / 'b.md').write_text('---\nrak: sosiologi-komunikasi\n---\n# B', encoding='utf-8')     # rak in front matter
        (src / 'catatan.md').write_text('# no shelf: a source', encoding='utf-8')
        (src / 'paper.pdf').write_bytes(b'%PDF-1.4')
        (src / 'README.md').write_text('skipped', encoding='utf-8')
        entry = {'hash': graph.note_hash(src / 'politik' / 'a.md'), 'edges': [],
                 'nodes': [{'id': 'konsep:a', 'kind': 'konsep', 'label': 'A', 'desc': ''}]}
        (src / '_graph.json').write_text(json.dumps({'notes': {'politik/a.md': entry}}), encoding='utf-8')
        with zipfile.ZipFile(t / 'teori.zip', 'w') as z:
            for p in src.rglob('*'):
                z.write(p, p.relative_to(src))
        copied, conflicts, sources = graph.import_theory(t / 'teori.zip', t / 'inbox')
        assert sorted(copied) == ['politik/a.md', 'sosiologi-komunikasi/b.md'] and not conflicts
        assert sorted(p.name for p in sources) == ['catatan.md', 'paper.pdf']
        todo = graph.pending()[0]
        assert 'sosiologi-komunikasi/b.md' in todo and 'politik/a.md' not in todo     # a.md came with its graph entry
        (src / 'politik' / 'a.md').write_text('# A, changed', encoding='utf-8')
        assert graph.import_theory(src, t / 'inbox2')[:2] == ([], ['politik/a.md'])   # never overwritten
        import tarfile
        with tarfile.open(t / 'teori.tgz', 'w:gz') as f:
            f.add(src / 'catatan.md', 'politik/c.md')
        assert graph.import_theory(t / 'teori.tgz', t / 'inbox3')[0] == ['politik/c.md']   # through the laptop's tar
        (t / 'rusak.rar').write_bytes(b'not an archive')
        assert 'tidak bisa dibuka' in _refused(graph.import_theory, t / 'rusak.rar', t / 'inbox4')


def _refused(fn, *args):
    try:
        fn(*args)
    except SystemExit as e:
        return str(e)
    raise AssertionError('accepted')


PA = {'nodes': [{'id': 'konsep:pa', 'kind': 'konsep', 'label': 'Preferential attachment'},
                {'id': 'dampak:hubs', 'kind': 'dampak', 'label': 'Few hubs set the agenda'}],
      'edges': [{'src': 'konsep:pa', 'dst': 'dampak:hubs', 'rel': 'menghasilkan'}]}


def test_theory_extraction_cache_links_and_refusals():
    with _sandbox():
        assert graph.pending()[0] == ['kompleksitas-sosiofisika/pa.md', 'politik/support.md']
        graph.add_theory('kompleksitas-sosiofisika/pa.md', PA)
        assert graph.pending()[0] == ['politik/support.md']                   # cached by content
        support = {'nodes': [{'id': 'dampak:diffuse-risk', 'kind': 'dampak', 'label': 'Diffuse support at risk'}],
                   'edges': [{'src': 'dampak:hubs', 'dst': 'dampak:diffuse-risk', 'rel': 'memicu'}]}   # across shelves
        assert 'label' in _refused(graph.add_theory, 'politik/support.md',
                                   {'nodes': [{'id': 'konsep:pa2', 'kind': 'konsep', 'label': 'preferential attachment'}]})
        assert 'tidak ada' in _refused(graph.add_theory, 'politik/support.md',
                                       {'nodes': support['nodes'], 'edges': [dict(support['edges'][0], src='konsep:x')]})
        assert 'jenis' in _refused(graph.add_theory, 'politik/support.md',
                                   {'nodes': [{'id': 'aktor:x', 'kind': 'aktor', 'label': 'X'}]})
        graph.add_theory('politik/support.md', support)
        G = graph.load()
        nodes, steps = graph.path(G, 'konsep:pa', 'dampak:diffuse-risk')
        assert nodes == ['konsep:pa', 'dampak:hubs', 'dampak:diffuse-risk'] and steps[1][2]['rel'] == 'memicu'
        assert G.nodes['dampak:diffuse-risk']['shelf'] == 'politik'
        graph.add_theory('kompleksitas-sosiofisika/pa.md', PA)                # re-adding a note is allowed
        assert graph.load().number_of_edges() == 2


def test_run_extraction_needs_evidence_and_links_to_theory():
    with _sandbox() as t:
        graph.add_theory('kompleksitas-sosiofisika/pa.md', PA)
        run = t / 'run1'
        run.mkdir()
        analysis = {'period': '3-8 Nov', 'speed': 'cepat', 'freq': '6h', 'issues': {'Isu A': {
            'posts': 10, 'accounts': 5, 'shares': {'positive': 3, 'negative': 2},
            'topics': {'table': [{'topic': 0, 'label': 'Tersangka', 'keywords': 'k', 'posts': 7, 'summary': ''},
                                 {'topic': -1, 'label': 'Lainnya (di luar topik)', 'keywords': '', 'posts': 3}]},
            'peaks': [{'bin': '2026-11-06 06:00:00', 'active': 4, 'note': 'konferensi pers'}]}}}
        (run / 'analysis.json').write_text(json.dumps(analysis), encoding='utf-8')
        (run / 'evidence.json').write_text(json.dumps({'slides': {'s': {'facts': [{'id': 'F1'}], 'posts': [{'id': 'P1'}]}}}),
                                           encoding='utf-8')
        ex = {'nodes': [{'id': 'aktor:x', 'kind': 'aktor', 'label': 'Aktor X'},
                        {'id': 'narasi:penegakan-hukum', 'kind': 'narasi', 'label': 'Penegakan hukum'}],
              'edges': [{'src': 'aktor:x', 'dst': 'isu:isu-a', 'rel': 'mengumumkan', 'evidence': ['F1']},
                        {'src': 'narasi:penegakan-hukum', 'dst': 'konsep:pa', 'rel': 'contoh_dari', 'evidence': ['P1']}]}
        assert 'bukti' in _refused(graph.add_run, run, {'nodes': ex['nodes'],
                                                        'edges': [dict(ex['edges'][0], evidence=['F9'])]})
        assert 'label' in _refused(graph.add_run, run, {'nodes': [{'id': 'isu:lain', 'kind': 'isu', 'label': 'Isu A'}]})
        n1 = graph.add_run(run, ex)
        assert graph.add_run(run, ex) == n1                                      # re-adding replaces its edges
        G = graph.load()
        assert G.number_of_edges() == 1 + n1[1]                                  # theory edge + this run's edges
        assert G.nodes['isu:isu-a']['kind'] == 'isu' and any(k.startswith('puncak:') for k in G)
        assert any(d['kind'] == 'topik' and d['label'].startswith('Tersangka') for _, d in G.nodes(data=True))
        assert graph.path(G, 'narasi:penegakan-hukum', 'dampak:hubs')[0][1] == 'konsep:pa'   # history reaches theory
        hit = graph.search(G, 'Aktor X', n=1)[0]
        assert hit[0] == 'aktor:x'
