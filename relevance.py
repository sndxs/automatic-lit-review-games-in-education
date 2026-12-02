"""Cheap local pre-screen (title + abstract). The decisive relevance judgement
is made later, on the full text, by the reading step -- see reader.py."""

from __future__ import annotations

import unicodedata

import config


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _game_hits(text: str) -> int:
    return sum(text.count(t) for t in config.GAME_TERMS)


def _clean(text: str) -> str:
    text = normalize(text)
    for phrase in config.GAME_TERMS_NEGATIVE_PHRASES:
        text = text.replace(phrase, " ")
    return text


def is_relevant(title: str, abstract: str) -> bool:
    """A game term must be in the title or recur (>= 2 hits) in the abstract, and an
    education term must appear anywhere in title + abstract."""
    t, a = _clean(title), _clean(abstract)
    game_ok = _game_hits(t) >= 1 or _game_hits(a) >= 2
    edu_ok = any(term in t + " " + a for term in config.EDU_TERMS)
    return game_ok and edu_ok
