def test_exporters_listed():
    from rastack.deck import find_exporters
    assert set(find_exporters()) <= {'powerpoint', 'libreoffice'}
