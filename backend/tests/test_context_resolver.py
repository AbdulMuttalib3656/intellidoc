"""
Tests for the conversational context resolver.

These specifically cover the pronoun/follow-up resolution scenario from the
product spec:
    User: Show details of Ravi Kumar.
    Assistant: <returns matching info, remembers "Ravi Kumar">
    User: What is his phone number?
    Assistant: <should understand "his" = Ravi Kumar>

Run with: pytest backend/tests/test_context_resolver.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import context_resolver as cr


def test_extract_subject_name_basic():
    assert cr.extract_subject_name("Show details of Ravi Kumar") == "Ravi Kumar"


def test_extract_subject_name_ignores_sentence_initial_capitalization():
    # "What" is capitalized only because it starts the sentence — must NOT
    # be mistaken for a proper noun. This was the original bug.
    assert cr.extract_subject_name("What is his phone number?") is None
    assert cr.extract_subject_name("What about her address?") is None
    assert cr.extract_subject_name("Show me the report") is None


def test_extract_subject_name_multi_word_anywhere():
    assert cr.extract_subject_name("Now find Anita Sharma's address") == "Anita Sharma"


def test_resolve_query_no_context_returns_unchanged():
    assert cr.resolve_query("What is his phone number?", {}) == "What is his phone number?"


def test_resolve_query_substitutes_pronoun():
    state = {"entity_name": "Ravi Kumar"}
    resolved = cr.resolve_query("What is his phone number?", state)
    assert "Ravi Kumar" in resolved
    assert "his" not in resolved.lower().split()


def test_resolve_query_handles_and_prefix_followups():
    state = {"entity_name": "Ravi Kumar"}
    resolved = cr.resolve_query("And his employee ID?", state)
    assert "Ravi Kumar" in resolved


def test_resolve_query_does_not_override_explicit_new_subject():
    state = {"entity_name": "Ravi Kumar"}
    resolved = cr.resolve_query("Now find Anita Sharma's address", state)
    assert resolved == "Now find Anita Sharma's address"
    assert "Ravi Kumar" not in resolved


def test_new_full_question_does_not_inherit_previous_subject():
    # regression: "Average salary by department" was rewritten to "... (Ravi Kumar)"
    state = {"entity_name": "Ravi Kumar"}
    assert cr.resolve_query("Average salary by department", state) == "Average salary by department"
    assert cr.resolve_query("How many people work in Pune?", state) == "How many people work in Pune?"
    assert "Ravi Kumar" in cr.resolve_query("phone number?", state)


def test_update_context_state_prefers_structured_record_name():
    state = cr.update_context_state({}, "Show details of Ravi Kumar", {"Name": "Ravi Kumar", "Phone": "123"})
    assert state["entity_name"] == "Ravi Kumar"
    assert state["last_record"]["Phone"] == "123"


def test_update_context_state_falls_back_to_message_text():
    state = cr.update_context_state({}, "Tell me about Anita Sharma", None)
    assert state["entity_name"] == "Anita Sharma"


def test_full_conversation_flow():
    """End-to-end simulation of the exact spec example."""
    state = {}

    # Turn 1
    msg1 = "Show details of Ravi Kumar"
    resolved1 = cr.resolve_query(msg1, state)
    assert resolved1 == msg1  # no prior context yet
    state = cr.update_context_state(state, msg1, {"Name": "Ravi Kumar", "Phone": "9876543210"})
    assert state["entity_name"] == "Ravi Kumar"

    # Turn 2 — the critical follow-up
    msg2 = "What is his phone number?"
    resolved2 = cr.resolve_query(msg2, state)
    assert "Ravi Kumar" in resolved2
