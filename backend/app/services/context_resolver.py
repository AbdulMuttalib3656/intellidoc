"""
Conversational context resolver.

Handles the "what is his phone number?" problem: we keep a small piece of
state on the ChatSession (`context_state`) recording the last entity that was
clearly the subject of conversation (e.g. a person's name from a matched
record). On each new user message, if it contains a pronoun or is otherwise
under-specified (no clear name/identifier of its own), we rewrite the query
to substitute in the last known subject before it ever reaches retrieval or
the LLM.

This is intentionally rule-based rather than another LLM call: it's fast,
free, deterministic, and auditable — important since misresolving "his" to
the wrong person would inject wrong context into a data-sensitive answer.
"""
import re

_PRONOUNS = {"he", "she", "him", "her", "his", "hers", "they", "them", "their", "it", "its"}

# Matches common follow-up shapes: "what is his phone number", "her address?",
# "and the employee id?", "what about his email"
_FOLLOWUP_PATTERNS = [
    re.compile(r"\b(he|she|him|her|his|hers|they|them|their|its|it)\b", re.IGNORECASE),
    re.compile(r"^(and|what about|also)\b", re.IGNORECASE),
]

# Common sentence-initial / question / instruction words. These are
# capitalized only because they happen to start the sentence, not because
# they're proper nouns — without this list, "What is his phone number?"
# would wrongly extract "What" as the subject and block pronoun resolution.
_STOPWORDS_INITIAL = {
    "what", "who", "where", "when", "why", "how", "is", "are", "was", "were",
    "show", "find", "give", "tell", "does", "did", "do", "can", "could",
    "please", "now", "also", "and", "the", "a", "an",
}

# Two or more consecutive capitalized words (e.g. "Ravi Kumar") — a strong,
# low-false-positive signal for a proper noun regardless of position.
_MULTI_WORD_NAME_PATTERN = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b")
# A single capitalized word — only trusted as a name if it's not the first
# word of the message (where capitalization is just sentence-initial casing)
# and not a common stopword.
_SINGLE_WORD_NAME_PATTERN = re.compile(r"^[A-Z][a-z]+$")


def message_needs_context(message: str) -> bool:
    """True if the message looks like a follow-up that depends on prior context."""
    stripped = message.strip()
    for pattern in _FOLLOWUP_PATTERNS:
        if pattern.search(stripped):
            return True
    return False


def extract_subject_name(message: str) -> str | None:
    """Best-effort extraction of a proper-noun subject from a message, e.g.
    'Show details of Ravi Kumar' -> 'Ravi Kumar'. Returns None if no
    name-like phrase is found.

    Multi-word capitalized sequences (e.g. "Ravi Kumar") are trusted at any
    position. A lone capitalized word is only trusted if it isn't the first
    word of the message and isn't a common question/instruction word —
    otherwise sentence-initial capitalization ("What is...", "Show me...")
    would be mistaken for a proper noun.
    """
    multi_word_matches = [
        m for m in _MULTI_WORD_NAME_PATTERN.findall(message)
        if m.split()[0].lower() not in _STOPWORDS_INITIAL
    ]
    if multi_word_matches:
        return max(multi_word_matches, key=len).strip()

    words = message.strip().split()
    for index, raw_word in enumerate(words):
        word = raw_word.strip(".,?!:;\"'")
        if index == 0:
            continue  # skip sentence-initial position entirely
        if not _SINGLE_WORD_NAME_PATTERN.match(word):
            continue
        if word.lower() in _STOPWORDS_INITIAL:
            continue
        return word

    return None


# "her" is possessive before a noun ("her email") and an object otherwise ("about her")
_POSSESSIVE = re.compile(r"\b(?:his|hers|their|its)\b|\bher\b(?=\s+\w)", re.IGNORECASE)
_OBJECT = re.compile(r"\b(he|she|him|her|they|them|it)\b", re.IGNORECASE)


_AGGREGATE_HINT = re.compile(
    r"\b(how many|count|total|sum|average|avg|mean|median|max|min|highest|lowest|by|per|each|all|every|list)\b", re.IGNORECASE
)


def _is_short_followup(message: str) -> bool:
    words = message.strip().rstrip("?.!").split()
    if _FOLLOWUP_PATTERNS[1].search(message.strip()):
        return True
    return len(words) <= 3 and not _AGGREGATE_HINT.search(message)


def resolve_query(message: str, context_state: dict) -> str:
    """Rewrite a follow-up so it names the last known subject.

    "What is his phone number?" + {"entity_name": "Ravi Kumar"}
        -> "What is Ravi Kumar's phone number?"
    Messages that name their own (different) subject are left alone.
    """
    last_entity = context_state.get("entity_name") if context_state else None
    if not last_entity:
        return message

    own_subject = extract_subject_name(message)
    if own_subject and own_subject.lower() != last_entity.lower():
        return message

    if message_needs_context(message) or not own_subject:
        rewritten = _POSSESSIVE.sub(f"{last_entity}'s", message)
        rewritten = _OBJECT.sub(last_entity, rewritten)
        # only bolt the subject onto short, subject-less follow-ups ("phone number?").
        # A full new question like "Average salary by department" is about everyone.
        if rewritten == message and not own_subject and _is_short_followup(message):
            rewritten = f"{message} ({last_entity})"
        return rewritten

    return message


def _name_from_record(row: dict) -> str | None:
    if not row:
        return None
    lowered = {str(k).strip().lower().replace("_", " "): v for k, v in row.items() if v}
    for key in ("name", "full name", "employee name", "customer name", "client name", "student name", "contact name"):
        if key in lowered:
            return str(lowered[key]).strip()
    first = lowered.get("first name")
    last = lowered.get("last name") or lowered.get("surname")
    if first:
        return f"{first} {last}".strip() if last else str(first).strip()
    for key, value in lowered.items():
        if key.endswith(" name") and isinstance(value, str) and len(value.split()) <= 4:
            return value.strip()
    return None


def update_context_state(context_state: dict, message: str, top_chunk_row_data: dict | None) -> dict:
    """Remember the subject of this turn: prefer a name from the matched
    record, fall back to a proper noun in the user's message."""
    new_state = dict(context_state or {})
    candidate = _name_from_record(top_chunk_row_data or {}) or extract_subject_name(message)
    if candidate:
        new_state["entity_name"] = candidate
        new_state["last_record"] = top_chunk_row_data or {}
    return new_state
