from types import SimpleNamespace

import pytest

from app.db import UserMemoryStore
from app.facts import city_fact, update_city_facts
from app.schemas import ExtractedMemory


@pytest.mark.parametrize(
    "legacy",
    [
        "The user lives in Lviv.",
        "User currently lives in Lviv",
        "The user is based in Lviv.",
        "The user is currently living in Lviv.",
        "The user resides in Rio de Janeiro.",
        "The user's current city is St. Louis, Missouri.",
        "I live in Washington, D.C.",
        "Я живу у Львові.",
        "Користувачка мешкає у м. Львові.",
    ],
)
def test_updates_standalone_legacy_residence(legacy: str) -> None:
    assert update_city_facts([legacy], "Kyiv") == ["The user lives in Kyiv."]


def test_updates_city_without_removing_unrelated_or_compound_facts() -> None:
    other_facts = [
        "The user plays football in Lviv.",
        "The user is from Lviv.",
        "The user is Ukrainian.",
        "The user visited Lviv.",
        "The user studies in Lviv.",
        "The user used to live in Lviv.",
        "The user plans to move to Kyiv.",
        "The user lives in Lviv and enjoys singing.",
        "The user lives in Lviv. Football is their favorite sport.",
        "The user lives in Lviv with a sibling.",
        "The user lives in Lviv, where they study.",
        "The user lives in Lviv (for part of the year).",
    ]
    facts = ["The user lives in Lviv.", *other_facts, "The user lives in Kyiv.", "User is based in Lviv."]

    updated = update_city_facts(facts, "Kyiv")

    assert updated == [*other_facts, "The user lives in Kyiv."]
    assert update_city_facts(updated, "Kyiv") == updated
    assert facts[0] == "The user lives in Lviv."


def test_city_fact_has_one_final_period() -> None:
    assert city_fact("  Washington, D.C.  ") == "The user lives in Washington, D.C."


def test_city_write_retries_without_losing_a_concurrent_fact() -> None:
    class Collection:
        document = {"facts": ["The user lives in Lviv.", "The user plays football."]}
        raced = False

        def find_one(self, selector, projection=None):
            assert selector == {"_id": 123}
            return self.document.copy()

        def update_one(self, selector, update):
            assert selector["_id"] == 123
            if "current_city" in update["$set"] and not self.raced:
                self.raced = True
                self.document["facts"] = self.document["facts"] + ["The user sings."]
                return SimpleNamespace(matched_count=0)
            if "facts" in selector:
                assert selector["facts"] == self.document["facts"]
            self.document.update(update["$set"])
            return SimpleNamespace(matched_count=1)

    store = object.__new__(UserMemoryStore)
    store._collection = Collection()
    store._apply_memory_sync(123, ExtractedMemory(current_city="Kyiv", facts=["The user reads."]))

    assert store._collection.document["current_city"] == "Kyiv"
    assert store._collection.document["facts"] == [
        "The user plays football.", "The user sings.", "The user reads.", "The user lives in Kyiv.",
    ]
