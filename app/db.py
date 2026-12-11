from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from .config import Settings
from .facts import city_fact, update_city_facts
from .schemas import ConversationTurn, ExtractedMemory, UserProfile

class MemoryUnavailableError(RuntimeError):
    pass


class UserMemoryStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = MongoClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=settings.mongodb_timeout_ms,
            connectTimeoutMS=settings.mongodb_timeout_ms,
            socketTimeoutMS=settings.mongodb_timeout_ms,
        )
        self._collection = self._client[settings.mongodb_db][settings.mongodb_users_collection]

    def close(self) -> None:
        self._client.close()

    async def ping(self) -> None:
        try:
            await asyncio.to_thread(self._client.admin.command, "ping")
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    async def ensure_user(self, user_id: int, username: str | None) -> None:
        try:
            await asyncio.to_thread(self._ensure_user_sync, user_id, username)
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    def _ensure_user_sync(self, user_id: int, username: str | None) -> None:
        created_at = datetime.now(timezone.utc)
        self._collection.update_one(
            {"_id": user_id},
            {
                "$setOnInsert": {
                    "_id": user_id,
                    "joined": created_at.date().isoformat(),
                    "created_at": created_at,
                    "goals": [],
                    "facts": [],
                    "preferences": {
                        "tone": self._settings.default_tone,
                    },
                    "conversation_history": [],
                    "last_topics": [],
                    "messages_count": 0,
                },
                "$set": {"username": username},
            },
            upsert=True,
        )

    async def get_profile(self, user_id: int) -> UserProfile:
        try:
            return await asyncio.to_thread(self._get_profile_sync, user_id)
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    def _get_profile_sync(self, user_id: int) -> UserProfile:
        document = self._collection.find_one({"_id": user_id})
        if not document:
            raise KeyError(f"User {user_id} not found in memory store.")

        document["user_id"] = document.pop("_id")
        return UserProfile.model_validate(document)

    async def get_user_context(self, user_id: int) -> str:
        profile = await self.get_profile(user_id)

        lines: list[str] = []
        if profile.goals:
            lines.append("Goals: " + "; ".join(profile.goals))
        if profile.facts:
            lines.append("Facts: " + "; ".join(profile.facts))
        if profile.preferences:
            prefs = ", ".join(f"{key}={value}" for key, value in profile.preferences.items())
            lines.append(f"Preferences: {prefs}")
        if profile.last_topics:
            lines.append("Recent topics: " + ", ".join(profile.last_topics))

        recent_history = profile.recent_turns
        if recent_history:
            history_lines = ["Recent conversation:"]
            for turn in recent_history:
                history_lines.append(f"User: {turn.user_msg}")
                history_lines.append(f"Assistant: {turn.bot_response}")
            lines.extend(history_lines)

        return "\n".join(lines)

    async def apply_memory(self, user_id: int, memory: ExtractedMemory) -> None:
        if not any([memory.facts, memory.current_city, memory.goals, memory.preferences, memory.topics]):
            return
        try:
            await asyncio.to_thread(self._apply_memory_sync, user_id, memory)
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    def _apply_memory_sync(self, user_id: int, memory: ExtractedMemory) -> None:
        update: dict[str, object] = {}
        if memory.facts and not memory.current_city:
            update.setdefault("$addToSet", {})["facts"] = {"$each": memory.facts}
        if memory.goals:
            update.setdefault("$addToSet", {})["goals"] = {"$each": memory.goals}
        if memory.topics:
            update.setdefault("$addToSet", {})["last_topics"] = {"$each": memory.topics}
        if memory.preferences:
            update.setdefault("$set", {}).update(
                {f"preferences.{key}": value for key, value in memory.preferences.items()}
            )

        if memory.current_city:
            self._update_city_sync(user_id, memory.current_city, memory.facts, update)
        elif update:
            result = self._collection.update_one({"_id": user_id}, update)
            if result.matched_count != 1:
                raise MemoryUnavailableError("User memory document disappeared before it could be updated.")

    def _update_city_sync(
        self, user_id: int, city: str, new_facts: list[str], update: dict[str, dict[str, object]],
    ) -> None:
        for _ in range(3):
            document = self._collection.find_one({"_id": user_id}, {"facts": 1, "current_city": 1})
            if document is None:
                break
            previous_city = document.get("current_city")
            previous_facts = document.get("facts", [])
            old_city_fact = city_fact(previous_city) if previous_city else None
            facts = [fact for fact in previous_facts if fact != old_city_fact]
            facts = list(dict.fromkeys(facts + new_facts))
            update.setdefault("$set", {}).update({"facts": update_city_facts(facts, city), "current_city": city})
            # Compare the snapshot so a concurrent write cannot lose another fact.
            expected_facts = previous_facts if "facts" in document else {"$exists": False}
            result = self._collection.update_one(
                {"_id": user_id, "facts": expected_facts, "current_city": previous_city}, update,
            )
            if result.matched_count == 1:
                return
        raise MemoryUnavailableError("Could not update the current city on a recent profile snapshot.")

    async def delete_saved_item(self, user_id: int, profile: UserProfile, target: str) -> bool:
        try:
            return await asyncio.to_thread(self._delete_saved_item_sync, user_id, profile, target)
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    def _delete_saved_item_sync(self, user_id: int, profile: UserProfile, target: str) -> bool:
        if profile.user_id != user_id:
            return False
        kind, _, key = target.partition(":")
        unset = {"summary": ""}
        selector: dict[str, object] = {
            "_id": user_id,
            "messages_count": profile.messages_count or {"$in": [0, None]},
        }
        updates: dict[str, object] = {"context_start_message_count": profile.messages_count, "last_topics": []}
        if kind == "preference" and key in profile.preferences:
            selector["preferences"] = profile.preferences
            updates["preferences"] = {name: value for name, value in profile.preferences.items() if name != key}
        elif kind in {"fact", "goal"} and key.isascii() and key.isdecimal() and len(key) <= 9:
            field = "facts" if kind == "fact" else "goals"
            values = profile.facts if kind == "fact" else profile.goals
            index = int(key)
            if str(index) != key or index >= len(values):
                return False
            selected = values[index]
            selector[field] = values
            updates[field] = [value for value in values if value != selected]
            if kind == "fact":
                selector["current_city"] = profile.current_city
                if profile.current_city and selected == city_fact(profile.current_city):
                    unset["current_city"] = ""
        else:
            return False

        # Remove the selected item and retire the old prompt window in the same write.
        result = self._collection.update_one(selector, {"$set": updates, "$unset": unset})
        return result.matched_count == 1

    async def list_memory_items(self, user_id: int) -> dict[str, list[str]]:
        profile = await self.get_profile(user_id)
        return {"facts": profile.facts, "goals": profile.goals}

    async def append_conversation(self, user_id: int, turn: ConversationTurn) -> None:
        try:
            await asyncio.to_thread(self._append_conversation_sync, user_id, turn)
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    def _append_conversation_sync(self, user_id: int, turn: ConversationTurn) -> None:
        result = self._collection.update_one(
            {"_id": user_id},
            {
                "$push": {
                    "conversation_history": {
                        "$each": [turn.model_dump(mode="json")],
                        "$slice": -self._settings.history_window,
                    }
                },
                "$inc": {"messages_count": 1},
            },
        )
        if result.matched_count != 1:
            raise MemoryUnavailableError("User memory document disappeared before history could be saved.")

    async def clear_history(self, user_id: int) -> None:
        try:
            await asyncio.to_thread(
                self._collection.update_one,
                {"_id": user_id},
                {
                    "$set": {"conversation_history": [], "last_topics": [], "messages_count": 0},
                    "$unset": {"context_start_message_count": ""},
                },
            )
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc

    async def reset_context(self, user_id: int) -> None:
        try:
            result = await asyncio.to_thread(
                self._collection.update_one,
                {"_id": user_id},
                [{"$set": {"context_start_message_count": {"$ifNull": ["$messages_count", 0]}, "last_topics": []}}],
            )
        except PyMongoError as exc:
            raise MemoryUnavailableError("MongoDB is unavailable.") from exc
        if result.matched_count != 1:
            raise MemoryUnavailableError("User memory document disappeared before context could be reset.")
