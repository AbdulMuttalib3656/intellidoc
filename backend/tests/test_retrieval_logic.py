import uuid
from collections import Counter

from app.services.retrieval import correct_terms, gate_semantic, identifier_terms, name_like_terms


def _ids(n):
    return [uuid.uuid4() for _ in range(n)]


def test_years_are_not_treated_as_identifiers():
    assert identifier_terms("Who joined in 2018?") == []
    assert identifier_terms("ticket 20184") == ["20184"]


def test_only_capitalised_words_are_spell_corrected():
    vocab = Counter({"singh": 5, "night": 50, "tanvi": 3, "light": 0})
    query = "who won light of Tanvi Signh"
    terms = ["light", "tanvi", "signh"]
    assert name_like_terms(query) == {"tanvi", "signh"}
    assert correct_terms(terms, vocab, only=name_like_terms(query)) == ["light", "tanvi", "singh"]
    # without the restriction "light" -> "night" would happen
    assert correct_terms(["lihgt"], Counter({"light": 1}))[0] == "light"


def test_known_words_and_numbers_are_left_alone():
    vocab = Counter({"kumar": 3})
    assert correct_terms(["kumar", "e1023", "abc"], vocab) == ["kumar", "e1023", "abc"]


def test_semantic_gate_keeps_clear_winner_below_floor():
    ids = _ids(6)
    hits = list(zip(ids, [0.30, 0.17, 0.16, 0.15, 0.14, 0.13], strict=False))
    kept, clear = gate_semantic(hits, min_sim=0.35)
    assert clear is True
    assert [c for c, _ in kept] == [ids[0]]


def test_semantic_gate_drops_flat_low_scores():
    hits = list(zip(_ids(6), [0.30, 0.29, 0.28, 0.28, 0.27, 0.26], strict=False))
    kept, clear = gate_semantic(hits, min_sim=0.35)
    assert kept == [] and clear is False


def test_semantic_gate_keeps_everything_above_floor():
    hits = list(zip(_ids(3), [0.6, 0.55, 0.4], strict=False))
    kept, _ = gate_semantic(hits, min_sim=0.35)
    assert len(kept) == 3
