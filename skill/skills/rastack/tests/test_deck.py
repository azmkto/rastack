import tempfile
from pathlib import Path

from PIL import Image
from pptx import Presentation

from rastack import deck


def _run_dir(d):
    (d / 'figures').mkdir()
    for k in deck.LAYOUTS['sentiment']:
        Image.new('RGB', (600, 280), 'white').save(d / 'figures' / f'{k}.png')   # 30 x 14, like the overview
    return {'title': 'Big Data Analytics', 'subtitle': 'Isu A', 'date': 'November 2026',
            'slides': [{'type': 'sentiment', 'title': ['SENTIMEN', 'ISU A'],
                        'images': {k: f'figures/{k}.png' for k in deck.LAYOUTS['sentiment']}}]}


def test_plain_deck_editable_and_unbranded():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        spec = _run_dir(d)
        out = deck.build(spec, d, d / 'deck.pptx')
        prs = Presentation(out)
        assert len(prs.slides) == 2
        text = ' '.join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
        assert 'SENTIMEN ISU A' in text and 'November 2026' in text and 'GREAT' not in text
        pics = [sh for sh in prs.slides[1].shapes if sh.shape_type == 13]
        assert len(pics) == 1 and pics[0].width >= 0.95 * prs.slide_width           # the overview spans the slide


def _template(path, logo):
    from pptx.util import Inches
    prs = Presentation()
    for texts in (['Project Name', 'Issues Name', 'Oktober 2026'], ['SECTION NAME', 'MONTH YEAR', 'X']):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        for i, t in enumerate(texts):
            top = Inches(0.1) if t != 'X' else prs.slide_height - Inches(0.5)
            s.shapes.add_textbox(Inches(1 + 3 * i), top, Inches(2.5), Inches(0.4)).text_frame.text = t
        s.shapes.add_picture(str(logo), 0, 0, Inches(0.5), Inches(0.5))
    prs.save(path)


def test_template_filled_and_template_slides_removed():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        spec = _run_dir(d)
        spec['slides'].append(dict(spec['slides'][0], title=['SENTIMEN', 'ISU B']))
        _template(d / 't.pptx', d / 'figures' / 'overview.png')
        prs = Presentation(deck.build(spec, d, d / 'deck.pptx', template=d / 't.pptx'))
        assert len(prs.slides) == 3                                   # cover + 2 content, template slide gone
        texts = [{sh.text_frame.text for sh in s.shapes if sh.has_text_frame} for s in prs.slides]
        assert {'Big Data Analytics', 'Isu A', 'November 2026'} <= texts[0]
        assert {'SENTIMEN ISU A', 'NOVEMBER 2026', '1'} <= texts[1] and 'SENTIMEN ISU B' in texts[2]
        for s in list(prs.slides)[1:]:                                # logo + overview, images resolvable
            pics = [sh for sh in s.shapes if sh.shape_type == 13]
            assert len(pics) == 2 and all(p.image.blob for p in pics)


def test_template_without_tokens_falls_back_to_plain():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        spec = _run_dir(d)
        Presentation().save(d / 'empty.pptx')
        prs = Presentation(deck.build(spec, d, d / 'deck.pptx', template=d / 'empty.pptx'))
        assert len(prs.slides) == 2 and prs.slide_width == deck.PLAIN['width']


def test_pdf_fallback_without_exporters():
    with tempfile.TemporaryDirectory() as t:
        pdf, msg = deck.export_pdf(Path(t) / 'x.pptx', exporters=[])
        assert pdf is None and 'Save As' in msg


def test_chart_annotations_become_text_boxes_at_their_place():
    """User, 20 Nov: labels stay in the picture, except the topic trend's peak notes (lift=True), which the deck
    puts back as editable text boxes where the text was."""
    import json
    import tempfile
    from pathlib import Path

    import matplotlib.pyplot as plt
    from pptx import Presentation
    from pptx.util import Inches

    from rastack import charts, deck
    with tempfile.TemporaryDirectory() as d:
        png = Path(d) / 'c.png'
        fig, ax = plt.subplots(figsize=(4, 2))
        ax.barh([0, 1], [3, 5])
        ax.set_title('Judul tetap di gambar')
        ax.text(3, 0, '3 (38%)', ha='left', va='center', fontsize=10, fontweight='bold')
        ax.annotate('puncak\nkedua', xy=(5, 1), xytext=(1, 1), ha='center', fontsize=8,
                    arrowprops={'arrowstyle': '-'})
        charts._save_figure(fig, png, 100)
        assert not charts.labels_path(png).exists()                   # by default every label stays in the picture
        charts._save_figure(fig, png, 100, lift=True)                 # the topic trend's peak notes only
        spec = json.loads(charts.labels_path(png).read_text(encoding='utf-8'))
        assert [x['text'] for x in spec['labels']] == ['3 (38%)', 'puncak\nkedua']      # not the title
        assert all(0 <= v <= 1 for x in spec['labels'] for v in x['box']) and spec['labels'][0]['bold']
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        g = deck.place_image(slide, png, (Inches(1), Inches(1), Inches(8), Inches(4)))
        assert g.shape_type == 6                                     # picture + text boxes, grouped
        pic, *boxes, line = list(g.shapes)
        assert pic.shape_type == 13 and [b.text_frame.text for b in boxes] == ['3 (38%)', 'puncak\nkedua']
        assert len(spec['lines']) == 1 and line.shape_type == 9         # the leader line: an editable connector
        (fx, _), (tx, _) = spec['lines'][0]['from'], spec['lines'][0]['to']
        assert fx < tx and abs(line.end_x - (pic.left + tx * pic.width)) <= 2   # from the note to the point (x=5)
        x0, y0, x1, y1 = spec['labels'][0]['box']
        assert abs(boxes[0].left - (pic.left + x0 * pic.width)) <= 2                 # ha='left': same left edge
        assert abs(boxes[0].top + boxes[0].height / 2 - (pic.top + (y0 + y1) / 2 * pic.height)) <= 2   # same middle
        plt.subplots(figsize=(2, 2))[0].savefig(Path(d) / 'plain.png')
        assert deck.place_image(slide, Path(d) / 'plain.png', (0, 0, Inches(2), Inches(2))).shape_type == 13
