from __future__ import annotations

import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.db import UserMemoryStore
from app.schemas import ConversationTurn, UserProfile


CITY = "The user lives in Lviv."
HOBBY = "The user plays guitar."
GOAL = "The user wants to learn drums."
OTHER_GOAL = "The user wants to build a bot."


def test_insert_initializes_a_profile_and_its_creation_date() -> None:
    writes = []
    store = object.__new__(UserMemoryStore)
    store._settings = SimpleNamespace(default_tone="friendly")
    store._collection = SimpleNamespace(update_one=lambda *args, **options: writes.append((args, options)))

    asyncio.run(store.ensure_user(123, "learner"))

    (selector, update), options = writes[0]
    assert selector == {"_id": 123}
    assert options == {"upsert": True}
    profile = update["$setOnInsert"]
    assert profile["joined"] == profile["created_at"].date().isoformat()
    assert profile["conversation_history"] == []
    assert update["$set"] == {"username": "learner"}


class _MemoryCollection:
    def __init__(self, profile: UserProfile) -> None:
        self.document = profile.model_dump(exclude={"user_id"})
        self.document["_id"] = profile.user_id
        self.reads: list[dict] = []
        self.updates: list[tuple[dict, dict]] = []

    def find_one(self, selector: dict) -> dict:
        self.reads.append(selector)
        assert selector == {"_id": self.document["_id"]}
        return deepcopy(self.document)

    def update_one(self, selector: dict, update: dict) -> SimpleNamespace:
        self.updates.append((deepcopy(selector), deepcopy(update)))
        assert selector.get("_id") == self.document["_id"]
        for field, expected in selector.items():
            candidates = expected["$in"] if isinstance(expected, dict) and "$in" in expected else [expected]
            if self.document.get(field) not in candidates:
                return SimpleNamespace(matched_count=0)

        assert set(update) <= {"$set", "$unset"}
        self.document.update(update.get("$set", {}))
        for field in update.get("$unset", {}):
            self.document.pop(field, None)
        return SimpleNamespace(matched_count=1)


@pytest.fixture
def saved_memory() -> tuple[UserMemoryStore, _MemoryCollection, UserProfile]:
    profile = UserProfile(
        user_id=123,
        joined="2026-12-10",
        facts=[CITY, HOBBY, CITY],
        current_city="Lviv",
        goals=[GOAL, OTHER_GOAL, GOAL],
        preferences={"tone": "friendly", "answer_style": "short"},
        conversation_history=[ConversationTurn(user_msg="I live in Lviv.", bot_response="How is Lviv?")],
        last_topics=["Lviv"],
        summary="The user lives in Lviv and plays guitar.",
        messages_count=7,
    )
    collection = _MemoryCollection(profile)
    store = object.__new__(UserMemoryStore)
    store._collection = collection
    return store, collection, profile


def test_deleting_current_city_removes_duplicates_and_excludes_old_context(saved_memory) -> None:
    store, collection, profile = saved_memory

    assert store._delete_saved_item_sync(profile.user_id, profile, "fact:0") is True

    assert len(collection.updates) == 1
    assert collection.document["facts"] == [HOBBY]
    assert collection.document["goals"] == profile.goals
    assert collection.document["preferences"] == profile.preferences
    assert "current_city" not in collection.document
    assert "summary" not in collection.document
    assert collection.document["last_topics"] == []
    assert collection.document["context_start_message_count"] == profile.messages_count
    updated = store._get_profile_sync(profile.user_id)
    assert updated.conversation_history == profile.conversation_history
    assert updated.recent_turns == []
    assert "Lviv" not in asyncio.run(store.get_user_context(profile.user_id))

    next_turn = ConversationTurn(user_msg="A new topic.", bot_response="Let's talk about it.")
    collection.document["messages_count"] += 1
    collection.document["conversation_history"].append(next_turn.model_dump())
    assert store._get_profile_sync(profile.user_id).recent_turns == [next_turn]


@pytest.mark.parametrize(
    ("target", "expected_facts", "expected_goals", "expected_preferences"),
    [
        ("fact:1", [CITY, CITY], [GOAL, OTHER_GOAL, GOAL], {"tone": "friendly", "answer_style": "short"}),
        ("goal:0", [CITY, HOBBY, CITY], [OTHER_GOAL], {"tone": "friendly", "answer_style": "short"}),
        ("preference:tone", [CITY, HOBBY, CITY], [GOAL, OTHER_GOAL, GOAL], {"answer_style": "short"}),
    ],
)
def test_other_deletions_preserve_the_current_city(
    saved_memory, target, expected_facts, expected_goals, expected_preferences,
) -> None:
    store, collection, profile = saved_memory

    assert store._delete_saved_item_sync(profile.user_id, profile, target) is True

    assert len(collection.updates) == 1
    assert collection.document["facts"] == expected_facts
    assert collection.document["goals"] == expected_goals
    assert collection.document["preferences"] == expected_preferences
    assert collection.document["current_city"] == profile.current_city
    assert store._get_profile_sync(profile.user_id).recent_turns == []


def test_deletion_supports_legacy_profiles_without_a_city_or_message_counter(saved_memory) -> None:
    store, collection, profile = saved_memory
    del collection.document["current_city"]
    del collection.document["messages_count"]
    legacy_profile = store._get_profile_sync(profile.user_id)

    assert store._delete_saved_item_sync(profile.user_id, legacy_profile, "fact:0") is True

    assert collection.document["facts"] == [HOBBY]
    assert collection.document["context_start_message_count"] == 0
    assert store._get_profile_sync(profile.user_id).recent_turns == []


@pytest.mark.parametrize(
    ("user_id", "target"),
    [
        (124, "fact:0"),
        (123, "fact:-1"),
        (123, "fact:00"),
        (123, "fact:٠"),
        (123, "fact:3"),
        (123, "fact:"),
        (123, "goal:+0"),
        (123, "preference:unknown"),
        (123, "other:0"),
    ],
)
def test_invalid_or_cross_user_targets_do_not_access_the_database(saved_memory, user_id: int, target: str) -> None:
    store, collection, profile = saved_memory

    assert store._delete_saved_item_sync(user_id, profile, target) is False

    assert collection.reads == []
    assert collection.updates == []


@pytest.mark.parametrize(
    ("target", "field", "changed_value"),
    [
        ("fact:0", "facts", [HOBBY, CITY]),
        ("fact:0", "messages_count", 8),
        ("fact:1", "current_city", "Kyiv"),
        ("goal:0", "goals", [OTHER_GOAL, GOAL]),
        ("preference:tone", "preferences", {"tone": "formal", "answer_style": "short"}),
    ],
)
def test_deletion_preserves_concurrent_changes(saved_memory, target: str, field: str, changed_value) -> None:
    store, collection, profile = saved_memory
    collection.document[field] = changed_value
    before = deepcopy(collection.document)

    assert store._delete_saved_item_sync(profile.user_id, profile, target) is False

    assert len(collection.updates) == 1
    assert collection.document == before
