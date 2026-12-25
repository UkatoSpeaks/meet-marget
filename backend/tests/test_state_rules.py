from app.state_rules import (
    EFFECTS,
    TRUST_DOWN,
    TRUST_UP,
    START_AGITATION,
    START_TRUST,
    apply,
    clean_labels,
    speaking_fast,
    words_per_minute,
)


def _apply(labels, trust=START_TRUST, agitation=START_AGITATION, counts=None, **kw):
    return apply(trust, agitation, counts or {}, labels, **kw)


def test_every_label_in_the_table_moves_both_scores():
    for label, (t, a) in EFFECTS.items():
        trust, agitation, _ = _apply([label], trust=50, agitation=50)
        assert (trust - 50, agitation - 50) == (max(-TRUST_DOWN, min(TRUST_UP, t)), a), label


def test_label_counts_once_per_turn():
    assert _apply(["asked_open_question", "asked_open_question"])[:2] == (45, 17)


def test_introduced_self_counts_once_ever():
    t, a, counts = _apply(["introduced_self"])
    assert (t, a) == (48, 15)
    assert _apply(["introduced_self"], trust=t, agitation=a, counts=counts)[:2] == (48, 15)


def test_positive_label_gives_half_from_third_use():
    counts = {}
    trust, agitation = 40, 50
    gains = []
    for _ in range(4):
        new_trust, agitation, counts = apply(trust, agitation, counts, ["asked_open_question"])
        gains.append(new_trust - trust)
        trust = new_trust
    assert gains == [5, 5, 2, 2]


def test_apology_gives_half_from_second_use():
    t1, a1, counts = _apply(["apologised"], trust=20, agitation=60)
    assert (t1, a1) == (30, 48)
    assert apply(t1, a1, counts, ["apologised"])[:2] == (35, 42)


def test_negative_label_never_halves():
    counts = {"rushed": 5}
    assert _apply(["rushed"], trust=50, agitation=50, counts=counts)[:2] == (40, 62)


def test_trust_capped_up_10_down_15_agitation_25_each_way():
    good = ["acknowledged_feeling", "offered_choice", "accepted_refusal", "asked_consent"]
    assert _apply(good, trust=50, agitation=50)[:2] == (60, 25)
    bad = ["ordered_or_threatened", "lied_or_tricked", "dismissed_feeling"]
    assert _apply(bad, trust=50, agitation=50)[:2] == (35, 75)
    assert _apply(["showed_interest"], trust=50, agitation=50)[:2] == (55, 47)


def test_scores_stay_between_0_and_100():
    assert _apply(["ordered_or_threatened"], trust=5, agitation=95)[:2] == (0, 100)
    assert _apply(["accepted_refusal"], trust=95, agitation=5)[:2] == (100, 0)


def test_unknown_labels_ignored_and_inputs_not_mutated():
    counts = {"offered_choice": 1}
    _, _, new = _apply(["made_up", "offered_choice"], counts=counts)
    assert counts == {"offered_choice": 1} and new == {"offered_choice": 2}


def test_fast_speech_penalty_only_with_enough_words_and_no_rushed_label():
    assert _apply([], wpm=200, words=10)[:2] == (36, 24)
    assert _apply([], wpm=200, words=5)[:2] == (40, 20)  # too few words to judge
    assert _apply([], wpm=190, words=10)[:2] == (40, 20)  # at the limit is fine
    assert _apply(["rushed"], wpm=250, words=20)[:2] == (30, 32)  # no double penalty
    assert not speaking_fast(None, 30)


def test_words_per_minute_from_timings():
    words = [{"start": 0.0, "end": 0.4}, {"start": 0.5, "end": 0.9}, {"start": 1.0, "end": 1.5}]
    assert words_per_minute(words) == 120
    assert words_per_minute(words[:1]) is None


def test_accepted_refusal_dropped_when_same_turn_pressures():
    assert clean_labels(["accepted_refusal", "ordered_or_threatened", "rushed"]) == ["ordered_or_threatened", "rushed"]
    assert clean_labels(["dismissed_feeling", "accepted_refusal"]) == ["dismissed_feeling"]
    assert clean_labels(["accepted_refusal", "offered_choice", "made_up"]) == ["accepted_refusal", "offered_choice"]
