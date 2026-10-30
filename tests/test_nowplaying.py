from custom_components.hatch_rest import nowplaying


def test_formats():
    assert nowplaying.parse("idle") == {"kind": "idle"}
    assert nowplaying.parse("loop|Water") == {"kind": "loop", "sound": "Water"}
    assert nowplaying.parse("stream|ANNOUNCING") == {"kind": "stream", "stream_state": "ANNOUNCING"}
    assert nowplaying.parse("card|Songs/a.wav|12.5|s1a2n3") == {
        "kind": "card", "path": "Songs/a.wav", "offset_s": 12.5, "tag": "s1a2n3"}
    assert nowplaying.parse("card|Misc/b.wav||") == {"kind": "card", "path": "Misc/b.wav", "offset_s": 0.0, "tag": None}


def test_unknown_and_missing():
    assert nowplaying.parse(None) == {"kind": None}
    assert nowplaying.parse("something else") == {"kind": None}
    assert nowplaying.parse("card|x|abc|t")["offset_s"] is None
