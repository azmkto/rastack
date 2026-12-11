import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from PIL import Image
from pptx import Presentation

from rastack import deck, history


@contextmanager
def _home():
    old = os.environ.get('RASTACK_HOME')
    with tempfile.TemporaryDirectory() as t:
        os.environ['RASTACK_HOME'] = t
        try:
            yield Path(t)
        finally:
            if old is None:
                os.environ.pop('RASTACK_HOME')
            else:
                os.environ['RASTACK_HOME'] = old


def _result(period, pos, neg):
    table = [{'topic': 0, 'label': 'Tersangka', 'keywords': 'k', 'posts': 9},
             {'topic': 1, 'label': '', 'keywords': 'demo, mahasiswa, aparat, x', 'posts': 5},
             {'topic': -1, 'label': 'Lainnya (di luar topik)', 'keywords': '', 'posts': 50}]
    return {'period': period, 'freq': '6h', 'speed': 'cepat',
            'issues': {'Isu A': {'posts': 100, 'accounts': pos + neg, 'shares': {'positive': pos, 'neutral': 0,
                                                                                 'negative': neg},
                                 'topics': {'table': table}},
                       'Kosong': {'posts': 0}}}


def test_runs_series_and_previous():
    with _home() as h, tempfile.TemporaryDirectory() as t:
        r1, r2 = Path(t) / 'r1', Path(t) / 'r2'
        history.record_run(r1, _result('1-7 Nov', 60, 40))
        history.record_run(r2, _result('8-14 Nov', 30, 70))
        history.record_run(r2, _result('8-14 Nov', 30, 70))                 # analysed again: replaces its rows
        s = history.read('series')
        assert len(s) == 2 and list(s['topik_teratas']) == ['Tersangka; demo, mahasiswa, aparat'] * 2
        assert s.iloc[1]['net_sentiment_m'] == '-0.4' and s.iloc[1]['persen_negative'] == '70.0'
        prev = history.previous(r2, 'Isu A')
        assert prev['periode'] == '1-7 Nov' and prev['akun'] == '100'
        assert history.previous(r1, 'Isu A') is None                          # nothing before the first run
        assert history.read('scoreboard').empty                             # forecast scoreboard: not in this release
        history.set_latest(r2, r2 / 'deck_v3.pptx')
        history.set_latest(Path(t) / 'never', 'deck_v1.pptx')                 # unknown run: no row made
        runs = history.read('runs')
        assert len(runs) == 2 and runs.set_index('periode').loc['8-14 Nov', 'deck_terakhir'] == 'deck_v3.pptx'
        history.update_topics(r2, 'Isu A', [{'topic': 0, 'label': 'Makar', 'keywords': 'k', 'posts': 1}])
        assert history.read('series').iloc[1]['topik_teratas'] == 'Makar'
        assert (h / 'history.db').exists()


def test_record_keeps_what_the_user_changed_per_agent():
    with _home(), tempfile.TemporaryDirectory() as t:
        d = Path(t)
        (d / 'figures').mkdir()
        Image.new('RGB', (600, 400), 'white').save(d / 'figures' / 'sna.png')
        spec = {'title': 'T', 'date': 'November 2026', 'slides': [
            {'type': 'sna', 'issue': 'Isu A', 'title': ['SNA', 'ISU A'], 'images': {'chart': 'figures/sna.png'},
             'text': 'Teks analisis.', 'notes': 'Catatan.'},
            {'type': 'conclusion', 'title': ['KESIMPULAN'], 'text': 'Kesimpulan.', 'recommendations': ['Satu.']}]}
        (d / 'deck.json').write_text(json.dumps(spec), encoding='utf-8')
        (d / 'narrative.json').write_text(json.dumps({'trace': [{'part': 'sna:Isu A', 'agent': 'modeller'},
                                                                {'part': 'sna:Isu A', 'agent': 'social'}]}),
                                          encoding='utf-8')
        deck.run(['--run', str(d), '--no-pdf'])
        prs = Presentation(d / 'deck_v1.pptx')
        for sh in prs.slides[1].shapes:
            if sh.name.endswith('|text'):
                sh.text_frame.paragraphs[0].runs[0].text = 'Teks yang diperbaiki.'
        prs.slides[1].notes_slide.notes_text_frame.text = 'Catatan baru.'
        prs.save(d / 'final.pptx')
        assert history.record(['--run', str(d), '--final', str(d / 'final.pptx')]) == 0
        c = history.read('corrections')
        assert sorted(zip(c['kotak'], c['agen'])) == [('notes', 'social'), ('text', 'social')]
        assert c.set_index('kotak').loc['text', 'teks_final'] == 'Teks yang diperbaiki.'
        assert history.corrections()['social'][0]['teks_claude'] in ('Teks analisis.', 'Catatan.')


def test_profile_first_run_then_saved_and_complete_only():
    with _home(), tempfile.TemporaryDirectory() as t:
        assert history.get_profile() == {}                                    # first run: nothing saved
        f = Path(t) / 'p.json'
        answers = {k: f'jawaban {k}' for k in history.PROFILE}
        f.write_text(json.dumps(dict(answers, sasaran_rekomendasi='')), encoding='utf-8')
        try:
            history.profile(['--set', str(f)])
            raise AssertionError('incomplete profile accepted')
        except SystemExit as e:
            assert 'sasaran_rekomendasi' in str(e)
        f.write_text(json.dumps(answers), encoding='utf-8')
        assert history.profile(['--set', str(f)]) == 0
        assert history.get_profile() == answers
        f.write_text(json.dumps(dict(answers, audiens_tujuan='rapat pimpinan')), encoding='utf-8')
        history.profile(['--set', str(f)])                                   # updated for a later run
        assert history.get_profile()['audiens_tujuan'] == 'rapat pimpinan' and len(history.read('profile')) == 1
