from bandlizer.tagging import filter_instrument_scores


def test_filters_non_instruments_and_ranks():
    scores = {
        "Music": 0.99,
        "Musical instrument": 0.90,
        "Singing": 0.75,
        "Synthesizer": 0.62,
        "Electric guitar": 0.41,
        "Violin, fiddle": 0.25,
        "Piano": 0.05,  # below threshold
    }
    tags = filter_instrument_scores(scores, threshold=0.12, max_tags=4)
    assert tags == ["Synthesizer", "Electric Guitar", "Violin"]


def test_suppresses_generic_parent_when_specific_present():
    scores = {
        "Guitar": 0.80,
        "Acoustic guitar": 0.55,
        "Keyboard (musical)": 0.70,
        "Piano": 0.45,
        "Brass instrument": 0.30,  # no specific brass -> keep
    }
    tags = filter_instrument_scores(scores, threshold=0.12, max_tags=4)
    assert "Guitar" not in tags
    assert "Keys" not in tags
    assert tags == ["Acoustic Guitar", "Piano", "Brass"]
