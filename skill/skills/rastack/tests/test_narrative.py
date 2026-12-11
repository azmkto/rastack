from rastack import narrative

EV = {'slides': {'sna:Isu': {'facts': [{'id': 'F1'}], 'posts': [{'id': 'P1'}]}},
      'theory': {'kompleksitas-sosiofisika/pa.md': 'PA', 'sosiologi-komunikasi/framing.md': 'Framing',
                 'politik/support.md': 'Support'}}


def _nar(**kw):
    base = {'speed': 'lengkap', 'slides': {'sna:Isu': {'text': 'x', 'notes': 'y'}},
            'trace': [{'part': 'sna:Isu', 'agent': 'modeller', 'evidence': ['F1', 'P1'],
                       'theory': ['kompleksitas-sosiofisika/pa.md']}]}
    return base | kw


def test_valid_narrative_passes():
    assert narrative.check(_nar(), EV) == []


def test_agent_outside_its_shelf_is_refused_on_every_speed():
    tr = [{'part': 'sna:Isu', 'agent': 'modeller', 'theory': ['sosiologi-komunikasi/framing.md']}]
    assert narrative.check(_nar(trace=tr), EV)                       # the social analyst's shelf
    assert narrative.check(_nar(trace=tr, speed='cepat'), EV)        # cepat too: the social analyst runs there
    tr = [{'part': 'sna:Isu', 'agent': 'social', 'theory': ['politik/support.md']}]
    assert narrative.check(_nar(trace=tr), EV)


def test_unknown_evidence_slide_and_note_are_refused():
    errs = narrative.check(_nar(slides={'nope': {}}, trace=[{'part': 'sna:Isu', 'agent': 'modeller',
                                                             'evidence': ['F9'], 'theory': ['politik/none.md']}]), EV)
    assert len(errs) == 3


def test_only_the_political_agent_closes():
    concl = {'text': 'x', 'recommendations': ['a', 'b', 'c']}
    analysis = [{'issue': 'Isu', 'title': 't', 'text': 'x'}, {'issue': 'Isu', 'title': 'u', 'text': 'y'}]
    assert narrative.check(_nar(conclusion=concl), EV)
    tr = _nar()['trace'] + [{'part': 'conclusion', 'agent': 'political', 'theory': ['politik/support.md']}]
    assert narrative.check(_nar(conclusion=concl, trace=tr), EV) == []
    errs = narrative.check(_nar(conclusion=concl, analysis=analysis,
                                trace=tr + [{'part': 'analysis:1', 'agent': 'political'}]), EV)
    assert errs == ['analysis:2 hanya boleh ditulis political adjustment (tidak ada di trace-nya)']


def test_recommendation_count_follows_speed():
    tr = _nar()['trace'] + [{'part': 'conclusion', 'agent': 'political'}]
    five = {'text': 'x', 'recommendations': list('abcde')}
    assert narrative.check(_nar(conclusion=five, trace=tr), EV) == []
    assert narrative.check(_nar(conclusion=five, trace=tr, speed='cepat'), EV)        # cepat: at most 3
    assert narrative.check(_nar(conclusion={'text': '', 'recommendations': list('abc')}, trace=tr), EV)


def test_complete_requires_notes_and_text_boxes():
    ev = {'slides': EV['slides'] | {'sentiment:Isu': {'facts': [], 'posts': []}}, 'theory': EV['theory']}
    ev['slides']['sna:Isu'] = ev['slides']['sna:Isu'] | {'has_text_box': True}
    assert narrative.check(_nar(), ev) == []
    errs = narrative.check(_nar(slides={'sna:Isu': {'notes': 'y'}}), ev, complete=True)
    assert len(errs) == 2                       # sentiment has no notes, sna has no analysis box


def test_strict_json():
    assert narrative.strict({'a': [float('nan'), 1.0], 'b': float('inf')}) == {'a': [None, 1.0], 'b': None}


def test_clean_strips_hidden_characters_from_every_prose_part():
    import json
    import tempfile
    from pathlib import Path
    zw = '​'
    nar = {'slides': {'sna:Isu': {'text': f'Teks{zw} analisis.', 'notes': 'Catatan.'}},
           'analysis': [{'title': f'Judul{zw}', 'text': 'Paragraf.'}],
           'conclusion': {'text': 'Kesimpulan.', 'recommendations': [f'Satu{zw}.', 'Dua.']}}
    assert len(list(narrative.prose_parts(nar))) == 7
    assert len(list(narrative.prose_parts([{'op': 'replace', 'replace': 'x'}, {'op': 'delete', 'slide': 2}]))) == 1
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / 'n.json'
        p.write_text(json.dumps(nar), encoding='utf-8')
        assert narrative.clean(['--file', str(p)]) == 0
        out = json.loads(p.read_text(encoding='utf-8'))
    assert zw not in json.dumps(out, ensure_ascii=False)
    assert out['slides']['sna:Isu']['text'] == 'Teks analisis.' and out['conclusion']['recommendations'][0] == 'Satu.'


def test_political_cites_every_shelf_only_in_the_closing_slides():
    concl = {'text': 'x', 'recommendations': ['a', 'b', 'c']}
    cross = ['kompleksitas-sosiofisika/pa.md', 'sosiologi-komunikasi/framing.md', 'politik/support.md']
    tr = _nar()['trace'] + [{'part': 'conclusion', 'agent': 'political', 'theory': cross}]
    assert narrative.check(_nar(conclusion=concl, trace=tr), EV) == []
    tr = _nar()['trace'] + [{'part': 'conclusion', 'agent': 'political'},
                            {'part': 'sna:Isu', 'agent': 'political', 'theory': ['sosiologi-komunikasi/framing.md']}]
    assert narrative.check(_nar(conclusion=concl, trace=tr), EV)        # a data slide: its own shelf only


def test_evidence_ids_in_the_prose_are_refused():
    errs = narrative.check(_nar(slides={'sna:Isu': {'text': 'Twitter mendominasi (F1, P1).', 'notes': 'y'}}), EV)
    assert errs == ["sna:Isu.text: id bukti ['F1', 'P1'] tertulis di teks; id bukti hanya di trace"]
