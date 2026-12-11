import json
import tempfile
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from rastack import deck, edit


def _run(d):
    """A run folder with deck.json (topic space, percakapan, sna, conclusion) and its figures; builds deck_v1."""
    (d / 'figures').mkdir()
    for name in ('map', 'percakapan', 'sna'):
        Image.new('RGB', (600, 400), 'white').save(d / 'figures' / f'{name}.png')
    recap = [{'title': 'Lama', 'positive': 10, 'negative': 80, 'neutral': 10, 'text': 'Ringkasan lama.'}]
    spec = {'title': 'T', 'subtitle': 'Isu A', 'date': 'November 2026', 'slides': [
        {'type': 'topic_space', 'issue': 'Isu A', 'title': ['TOPIC SPACE', 'ISU A'],
         'images': {'map': 'figures/map.png'}, 'recap': recap},
        {'type': 'percakapan', 'issue': 'Isu A', 'title': ['PERCAKAPAN', 'ISU A'],
         'images': {'chart': 'figures/percakapan.png'}},
        {'type': 'sna', 'issue': 'Isu A', 'title': ['SOCIAL NETWORK', 'ISU A'], 'images': {'chart': 'figures/sna.png'},
         'text': 'Jaringan terpusat pada sedikit akun.', 'notes': 'Catatan presenter.'},
        {'type': 'conclusion', 'title': ['KESIMPULAN &', 'REKOMENDASI'], 'text': 'Kesimpulan.',
         'recommendations': ['Satu.', 'Dua.']}]}
    (d / 'deck.json').write_text(json.dumps(spec), encoding='utf-8')
    deck.run(['--run', str(d), '--no-pdf'])
    return spec


def _pages(prs):
    return [next((sh.text_frame.text for sh in s.shapes if sh.name == deck.PAGE), None) for s in prs.slides]


def test_builder_names_shapes_and_edit_keeps_hand_edits():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        spec = _run(d)
        assert [p.name for p in deck.versions(d)] == ['deck_v1.pptx']
        prs = Presentation(d / 'deck_v1.pptx')
        names = {sh.name for sh in prs.slides[1].shapes}
        assert {'rastack|topic_space:Isu A|map', 'rastack|topic_space:Isu A|recap',
                'rastack|topic_space:Isu A|title', deck.PAGE} <= names

        # the user edits by hand: moves the Percakapan chart, adds their own box, saves under another name
        pic = next(sh for sh in prs.slides[2].shapes if sh.name.endswith('|chart'))
        pic.left, pic.top = Inches(2), Inches(3)
        prs.slides[2].shapes.add_textbox(Inches(9), Inches(6), Inches(3), Inches(1)).text_frame.text = 'catatan tangan'
        prs.save(d / 'unggahan.pptx')

        # the topics were relabelled: new figure (other aspect) and a new recap in deck.json
        Image.new('RGB', (600, 300), 'red').save(d / 'figures' / 'percakapan.png')
        spec['slides'][0]['recap'] = [dict(spec['slides'][0]['recap'][0], title='Baru', text='Ringkasan baru.')]
        (d / 'deck.json').write_text(json.dumps(spec), encoding='utf-8')
        ops = [{'op': 'refresh', 'issue': 'Isu A'},
               {'op': 'replace', 'slide': 4, 'find': 'sedikit akun', 'replace': 'sedikit akun inti'},
               {'op': 'set', 'slide': 5, 'slot': 'closing', 'text': 'Kesimpulan baru.\nKalimat kedua.'},
               {'op': 'duplicate', 'slide': 3}, {'op': 'move', 'slide': 4, 'to': 6}]   # the copy goes last
        (d / 'ops.json').write_text(json.dumps(ops), encoding='utf-8')
        assert edit.run(['--run', str(d), '--base', str(d / 'unggahan.pptx'), '--ops', str(d / 'ops.json'),
                         '--no-pdf']) == 0

        assert [p.name for p in deck.versions(d)] == ['deck_v1.pptx', 'deck_v2.pptx']
        new = Presentation(d / 'deck_v2.pptx')
        assert len(new.slides) == 6 and _pages(new) == [None, '1', '2', '3', '4', '5']
        assert edit.listing(new)[5].split(' | ')[1] == 'percakapan:Isu A'
        perc = new.slides[2]
        chart = next(sh for sh in perc.shapes if sh.name.endswith('|chart'))
        assert (chart.left, chart.top) == (Inches(2), Inches(3))                  # the user's place kept
        assert chart.height == chart.width // 2                                   # new image, its aspect
        assert any(sh.has_text_frame and sh.text_frame.text == 'catatan tangan' for sh in perc.shapes)
        assert 'Ringkasan baru.' in edit._named(new.slides[1], 'recap').text_frame.text
        sna = new.slides[3]
        assert edit._named(sna, 'text').text_frame.text == 'Jaringan terpusat pada sedikit akun inti.'
        assert sna.notes_slide.notes_text_frame.text == 'Catatan presenter.'
        closing = edit._named(new.slides[4], 'closing').text_frame
        assert [p.text for p in closing.paragraphs] == ['Kesimpulan baru.', 'Kalimat kedua.']
        assert edit._named(new.slides[4], 'recommendations').text_frame.text      # its own panel, untouched

        (d / 'ops.json').write_text(json.dumps([{'op': 'delete', 'slide': 6}]), encoding='utf-8')
        edit.run(['--run', str(d), '--ops', str(d / 'ops.json'), '--no-pdf'])     # base: the latest, v2
        assert len(Presentation(d / 'deck_v3.pptx').slides) == 5 and len(deck.versions(d)) == 3


def test_bad_ops_save_nothing():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        _run(d)
        for ops in ([{'op': 'replace', 'slide': 2, 'find': 'tidak ada', 'replace': 'x'}],
                    [{'op': 'delete', 'slide': 9}], [{'op': 'set', 'slide': 2, 'slot': 'text', 'text': 'x'}],
                    [{'op': 'warna'}]):
            (d / 'ops.json').write_text(json.dumps(ops), encoding='utf-8')
            try:
                edit.run(['--run', str(d), '--ops', str(d / 'ops.json'), '--no-pdf'])
                raise AssertionError(f'{ops} diterima')
            except SystemExit as e:
                assert 'ditolak' in str(e)
        assert [p.name for p in deck.versions(d)] == ['deck_v1.pptx']
