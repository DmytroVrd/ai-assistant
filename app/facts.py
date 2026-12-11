from __future__ import annotations

import re


_RESIDENCE_STATEMENT = re.compile(
    r"(?:"
    r"(?:the\s+)?user\s+(?:(?:currently\s+)?(?:lives|resides)|is\s+(?:currently\s+)?(?:based|living))\s+in"
    r"|i\s+(?:(?:currently\s+)?(?:live|reside)|am\s+(?:currently\s+)?(?:based|living))\s+in"
    r"|(?:(?:the\s+)?user['’]s|my)\s+current\s+city\s+is"
    r"|(?:(?:я|користувач(?:ка)?)\s+)?(?:зараз\s+|наразі\s+|нині\s+)?"
    r"(?:живу|живе|мешкаю|мешкає|проживаю|проживає)\s+[ву](?:\s+м\.)?"
    r")\s+(?P<place>.+)",
    re.IGNORECASE,
)
_PLACE_WORD = re.compile(r"[^\W\d_]+(?:['’‐‑-][^\W\d_]+)*|(?:[A-Z]\.)+[A-Z]?|(?:St|Ste|Mt)\.")
_PLACE_PARTICLES = {
    "al", "am", "da", "de", "del", "della", "do", "dos", "du", "la", "las", "le", "los",
    "of", "sur", "upon", "van", "von",
}


def city_fact(city: str) -> str:
    city_name = " ".join(city.split()).rstrip(".").rstrip()
    if not city_name:
        raise ValueError("A current city must contain a name.")
    return f"The user lives in {city_name}."


def _is_residence_fact(fact: str) -> bool:
    statement = _RESIDENCE_STATEMENT.fullmatch(fact.strip().removesuffix("."))
    if statement is None:
        return False

    # Legacy facts are free text. Only replace standalone statements with name-like locations.
    for place_part in statement["place"].split(","):
        words = place_part.split()
        if not words or not words[0][0].isupper() or not words[-1][0].isupper():
            return False
        if not all(_PLACE_WORD.fullmatch(word) and (word[0].isupper() or word in _PLACE_PARTICLES) for word in words):
            return False
    return True


def update_city_facts(facts: list[str], city: str) -> list[str]:
    canonical = city_fact(city)
    updated = [
        fact for fact in facts
        if fact.strip().casefold() != canonical.casefold() and not _is_residence_fact(fact)
    ]
    return [*updated, canonical]
