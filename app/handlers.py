from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging

from aiogram import Router
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import BotCommandScopeChat, Message

from .db import MemoryUnavailableError, UserMemoryStore, is_name_related_query
from .formatting import telegram_html_from_markdown
from .intents import is_memory_request
from .llm import GeminiClient
from .messages import text
from .schemas import ConversationTurn, ExtractedMemory, UserProfile


logger = logging.getLogger(__name__)

class PendingMemoryWrites:
    def __init__(self) -> None:
        self._latest: dict[int, asyncio.Task[None]] = {}
        self._closed = False

    def submit(self, user_id: int, write: Callable[[], Awaitable[None]]) -> None:
        if self._closed:
            return
        previous = self._latest.get(user_id)

        async def run() -> None:
            try:
                if previous is not None:
                    await previous
                await write()
            except Exception:
                logger.exception("Automatic memory write failed for user %s.", user_id)
            finally:
                if self._latest.get(user_id) is asyncio.current_task():
                    del self._latest[user_id]

        self._latest[user_id] = asyncio.create_task(run())

    async def wait_for_user(self, user_id: int) -> None:
        pending = self._latest.get(user_id)
        if pending is not None:
            await asyncio.shield(pending)

    async def close(self) -> None:
        self._closed = True
        await asyncio.gather(*self._latest.values())


def _command_payload(message: Message) -> str:
    return (message.text or "").split(maxsplit=1)[1].strip() if " " in (message.text or "") else ""


def _get_user_identity(message: Message) -> tuple[int, str | None] | None:
    if not message.from_user:
        return None
    return message.from_user.id, message.from_user.username


def _saved_items(profile: UserProfile) -> dict[str, str]:
    return {
        **{f"fact:{index}": fact for index, fact in enumerate(profile.facts)},
        **{f"goal:{index}": goal for index, goal in enumerate(profile.goals)},
        **{f"preference:{key}": f"{key}: {value}" for key, value in profile.preferences.items()},
    }


async def _extract_memory_with_fallback(user_message: str, llm_client: GeminiClient) -> ExtractedMemory:
    try:
        return await llm_client.extract_memory(user_message)
    except Exception:
        logger.exception("Gemini extraction failed for /remember; using the explicit text.")
        return ExtractedMemory()


def _format_removed_items(removed: dict[str, list[str]]) -> str:
    pieces: list[str] = []
    if removed["facts"]:
        pieces.append("facts: " + "; ".join(removed["facts"]))
    if removed["goals"]:
        pieces.append("goals: " + "; ".join(removed["goals"]))
    return "\n".join(pieces)


def _render_memory_list(items: list[str], empty_key: str, section_key: str) -> list[str]:
    if items:
        lines = [text(section_key)]
        lines.extend(f"  {index}. {item}" for index, item in enumerate(items, start=1))
        return lines
    return [text(empty_key)]


async def _perform_forget(
    message: Message,
    memory_store: UserMemoryStore,
    memory_writes: PendingMemoryWrites,
    query: str,
) -> None:
    identity = _get_user_identity(message)
    if not identity:
        await message.answer(text("identity_error"))
        return

    user_id, username = identity
    await memory_writes.wait_for_user(user_id)
    try:
        await memory_store.ensure_user(user_id, username)
        removed = await memory_store.forget_fact(user_id, query)
    except MemoryUnavailableError:
        await message.answer(text("forget_offline"))
        return

    if removed["facts"] or removed["goals"]:
        details = _format_removed_items(removed)
        if details:
            await message.answer(text("forget_done_with_details", details=details))
        else:
            await message.answer(text("forget_done"))
        return

    if is_name_related_query(query):
        await message.answer(text("forget_name_missing"))
    else:
        await message.answer(text("forget_no_match"))


def build_router(
    memory_store: UserMemoryStore,
    llm_client: GeminiClient,
    memory_writes: PendingMemoryWrites,
) -> Router:
    router = Router(name="assistant")

    @router.message(Command("start", "language", "lang"))
    async def start_handler(message: Message) -> None:
        identity = _get_user_identity(message)
        if not identity:
            await message.answer(text("identity_error"))
            return

        user_id, username = identity
        if message.chat.type == ChatType.PRIVATE:
            try:
                await message.bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=message.chat.id))
            except TelegramAPIError:
                logger.warning("Could not reset the chat-specific command menu.")
        try:
            await memory_store.ensure_user(user_id, username)
        except MemoryUnavailableError:
            logger.warning("MongoDB unavailable during /start.")
            await message.answer(text("start_offline"))
            return

        await message.answer(text("start_online"))

    @router.message(Command("remember"))
    async def remember_handler(message: Message) -> None:
        identity = _get_user_identity(message)
        if not identity:
            await message.answer(text("identity_error"))
            return

        payload = _command_payload(message)
        if not payload:
            await message.answer(text("remember_example"))
            return

        user_id, username = identity
        try:
            await memory_writes.wait_for_user(user_id)
            await memory_store.ensure_user(user_id, username)
            extracted_memory = await _extract_memory_with_fallback(payload, llm_client)
            await memory_store.apply_memory(user_id, extracted_memory)
            if not any(
                [
                    extracted_memory.facts,
                    extracted_memory.current_city,
                    extracted_memory.goals,
                    extracted_memory.preferences,
                ]
            ):
                await memory_store.save_explicit_fact(user_id, payload)
        except MemoryUnavailableError:
            await message.answer(text("remember_offline"))
            return

        await message.answer(text("remember_saved"))

    @router.message(Command("forget"))
    async def forget_handler(message: Message) -> None:
        payload = _command_payload(message)
        if not payload:
            await message.answer(text("forget_example"))
            return

        await _perform_forget(message, memory_store, memory_writes, payload)

    @router.message(Command("facts"))
    async def facts_handler(message: Message) -> None:
        identity = _get_user_identity(message)
        if not identity:
            await message.answer(text("identity_error"))
            return

        user_id, username = identity
        try:
            await memory_writes.wait_for_user(user_id)
            await memory_store.ensure_user(user_id, username)
            items = await memory_store.list_memory_items(user_id)
        except MemoryUnavailableError:
            await message.answer(text("facts_offline"))
            return

        lines = [text("facts_title")]
        lines.extend(_render_memory_list(items["facts"], "facts_empty", "facts_section"))
        lines.extend(_render_memory_list(items["goals"], "goals_empty", "goals_section"))
        await message.answer("\n".join(lines))

    @router.message(Command("summary"))
    async def summary_handler(message: Message) -> None:
        identity = _get_user_identity(message)
        if not identity:
            await message.answer(text("identity_error"))
            return

        user_id, username = identity
        try:
            await memory_writes.wait_for_user(user_id)
            await memory_store.ensure_user(user_id, username)
            profile = await memory_store.get_profile(user_id)
        except MemoryUnavailableError:
            await message.answer(text("summary_offline"))
            return

        none_text = text("summary_none")
        preferences_value = (
            ", ".join(f"{key}={value}" for key, value in profile.preferences.items())
            if profile.preferences
            else none_text
        )
        lines = [
            text("summary_title"),
            text("summary_username", username=profile.username) if profile.username else text("summary_username_empty"),
            text("summary_goals", value=", ".join(profile.goals) if profile.goals else none_text),
            text("summary_facts", value=", ".join(profile.facts) if profile.facts else none_text),
            text("summary_preferences", value=preferences_value),
            text("summary_topics", value=", ".join(profile.last_topics) if profile.last_topics else none_text),
            text("summary_messages", value=profile.messages_count),
        ]
        await message.answer("\n".join(lines))

    @router.message(Command("clear"))
    async def clear_handler(message: Message) -> None:
        identity = _get_user_identity(message)
        if not identity:
            await message.answer(text("identity_error"))
            return

        user_id, username = identity
        try:
            await memory_writes.wait_for_user(user_id)
            await memory_store.ensure_user(user_id, username)
            await memory_store.clear_history(user_id)
        except MemoryUnavailableError:
            await message.answer(text("clear_offline"))
            return

        await message.answer(text("clear_done"))

    async def save_automatic_memory(user_id: int, user_text: str) -> None:
        if not await llm_client.should_remember(user_text):
            return

        profile = await memory_store.get_profile(user_id)
        memory = await llm_client.extract_memory(
            user_text,
            user_context=profile.model_dump_json(include={"facts", "goals", "preferences"}),
        )
        await memory_store.apply_memory(user_id, memory)

    async def handle_memory_request(user_id: int, user_text: str) -> str | None:
        try:
            await memory_writes.wait_for_user(user_id)
            profile = await memory_store.get_profile(user_id)
            decision = await llm_client.classify_memory_intent(
                user_text,
                recent_turns=[{"user": turn.user_msg, "assistant": turn.bot_response} for turn in profile.recent_turns],
                saved_items=_saved_items(profile),
            )
            if decision.action == "none":
                return None
            if decision.action == "drop_topic":
                await memory_store.reset_context(user_id)
                return text("topic_dropped")
            if decision.action == "remember" and decision.target:
                memory = await llm_client.extract_memory(decision.target)
                if memory.facts or memory.current_city or memory.goals or memory.preferences:
                    await memory_store.apply_memory(user_id, memory)
                    return text("remember_saved")
                return text("remember_example")
            return text("memory_request_clarify")
        except Exception:
            logger.exception("Could not handle a memory request for user %s.", user_id)
            return text("memory_request_failed")

    @router.message()
    async def chat_handler(message: Message) -> None:
        identity = _get_user_identity(message)
        if not identity:
            await message.answer(text("identity_error"))
            return

        if not message.text:
            await message.answer(text("text_only"))
            return

        user_text = message.text
        user_id, username = identity
        memory_request = is_memory_request(user_text)

        user_context = ""
        memory_enabled = True
        try:
            await memory_store.ensure_user(user_id, username)
            if memory_request:
                response = await handle_memory_request(user_id, user_text)
                if response is not None:
                    await message.answer(response)
                    return
            user_context = await memory_store.get_user_context(user_id)
        except MemoryUnavailableError:
            memory_enabled = False
            logger.warning("MongoDB unavailable during chat handling; continuing without memory.")
            if memory_request:
                await message.answer(text("memory_request_failed"))
                return

        if memory_enabled and not memory_request:
            memory_writes.submit(user_id, lambda: save_automatic_memory(user_id, user_text))

        try:
            reply = await llm_client.generate_reply(user_text, user_context)
        except Exception:
            logger.exception("Failed to generate assistant reply.")
            await message.answer(text("reply_error"))
            return

        final_reply = reply if memory_enabled else reply + "\n\n" + text("memory_suffix")
        await message.answer(telegram_html_from_markdown(final_reply), parse_mode=ParseMode.HTML)
        if not memory_enabled:
            return

        try:
            await memory_store.append_conversation(
                user_id,
                ConversationTurn(user_msg=user_text, bot_response=reply),
            )
        except MemoryUnavailableError:
            logger.warning("MongoDB became unavailable while saving conversation history.")

    return router
