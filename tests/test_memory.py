import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.types import BotCommandScopeChat

from app.db import MemoryUnavailableError, UserMemoryStore, _entry_matches_query, is_name_related_query
from app.handlers import PendingMemoryWrites, _extract_memory_with_fallback, build_router
from app.messages import command_definitions
from app.schemas import ExtractedMemory, UserProfile


def test_extracted_memory_defaults_to_empty_collections() -> None:
    memory = ExtractedMemory()

    assert memory.facts == []
    assert memory.goals == []
    assert memory.preferences == {}
    assert memory.topics == []


def test_name_related_query_detection() -> None:
    assert is_name_related_query("ім'я")
    assert is_name_related_query("забудь як мене звати")
    assert is_name_related_query("name")
    assert not is_name_related_query("python")


def test_entry_matches_partial_and_name_related_queries() -> None:
    assert _entry_matches_query("User's name is Дмитро", "ім'я", name_related=True)
    assert _entry_matches_query("I study Python", "python", name_related=False)
    assert not _entry_matches_query("I study Python", "mongodb", name_related=False)


def test_extracted_memory_validates_structured_llm_output() -> None:
    memory = ExtractedMemory.model_validate(
        {
            "facts": ["User's name is Dmytro"],
            "goals": ["Build an AI assistant"],
            "preferences": {"language": "en", "answer_style": "short"},
            "topics": ["AI", "Telegram"],
        }
    )

    assert "User's name is Dmytro" in memory.facts
    assert "Build an AI assistant" in memory.goals
    assert memory.preferences["language"] == "en"
    assert memory.preferences["answer_style"] == "short"
    assert memory.topics == ["AI", "Telegram"]


def _build_chat_test(llm_client: SimpleNamespace):
    profile = UserProfile(user_id=123, joined="2026-12-10", facts=["User plays guitar."])
    store = SimpleNamespace(
        ensure_user=AsyncMock(),
        get_profile=AsyncMock(return_value=profile),
        get_user_context=AsyncMock(return_value="Facts: User plays guitar."),
        apply_memory=AsyncMock(),
        append_conversation=AsyncMock(),
        forget_fact=AsyncMock(return_value={"facts": ["User plays football."], "goals": []}),
    )
    writes = PendingMemoryWrites()
    router = build_router(store, llm_client, writes)
    return router.message.handlers[-1].callback, store, writes


def _message(text: str) -> SimpleNamespace:
    return SimpleNamespace(text=text, from_user=SimpleNamespace(id=123, username="dmytro"), answer=AsyncMock())


def test_start_resets_legacy_chat_menu_to_the_english_default() -> None:
    store = SimpleNamespace(ensure_user=AsyncMock())
    router = build_router(store, SimpleNamespace(), PendingMemoryWrites())
    message = _message("/start")
    message.chat = SimpleNamespace(type="private", id=123)
    message.bot = SimpleNamespace(delete_my_commands=AsyncMock())

    asyncio.run(router.message.handlers[0].callback(message))

    message.bot.delete_my_commands.assert_awaited_once_with(scope=BotCommandScopeChat(chat_id=123))
    welcome = message.answer.await_args.args[0]
    assert "Hi!" in welcome
    assert "/language" not in welcome
    assert "language" not in {command.command for command in command_definitions()}


@pytest.mark.parametrize("gate_error", [None, RuntimeError("Gemini unavailable")])
def test_chat_skips_extraction_when_gate_declines_or_fails(gate_error: Exception | None) -> None:
    async def scenario() -> None:
        llm_client = SimpleNamespace(
            generate_reply=AsyncMock(return_value="Hello!"),
            should_remember=AsyncMock(return_value=False, side_effect=gate_error),
            extract_memory=AsyncMock(),
        )
        handle_chat, store, writes = _build_chat_test(llm_client)
        message = _message("Привіт!")

        await handle_chat(message)
        await writes.close()

        llm_client.should_remember.assert_awaited_once_with("Привіт!")
        llm_client.extract_memory.assert_not_awaited()
        store.apply_memory.assert_not_awaited()
        store.append_conversation.assert_awaited_once()
        assert message.answer.await_args.args == ("Hello!",)

    asyncio.run(scenario())


def test_chat_replies_during_extraction_and_forget_waits_for_the_write() -> None:
    async def scenario() -> None:
        extraction_started = asyncio.Event()
        finish_extraction = asyncio.Event()
        operations: list[str] = []
        expected = ExtractedMemory(facts=["User plays football."])

        async def extract_memory(user_text: str, *, user_context: str) -> ExtractedMemory:
            assert user_text == "Я граю у футбол."
            assert "User plays guitar." in user_context
            extraction_started.set()
            await finish_extraction.wait()
            return expected

        async def generate_reply(*args, **kwargs) -> str:
            await extraction_started.wait()
            return "Клас!"

        llm_client = SimpleNamespace(
            generate_reply=AsyncMock(side_effect=generate_reply),
            should_remember=AsyncMock(return_value=True),
            extract_memory=AsyncMock(side_effect=extract_memory),
        )
        handle_chat, store, writes = _build_chat_test(llm_client)
        store.apply_memory.side_effect = lambda *args: operations.append("write")
        store.forget_fact.side_effect = lambda *args: operations.append("forget") or {"facts": [], "goals": []}
        message = _message("Я граю у футбол.")

        await asyncio.wait_for(handle_chat(message), timeout=2)
        assert message.answer.await_args.args == ("Клас!",)
        store.apply_memory.assert_not_awaited()

        forget = asyncio.create_task(handle_chat(_message("forget football")))
        await asyncio.sleep(0)
        store.forget_fact.assert_not_awaited()
        finish_extraction.set()
        await asyncio.wait_for(forget, timeout=2)
        await writes.close()

        store.apply_memory.assert_awaited_once_with(123, expected)
        store.forget_fact.assert_awaited_once_with(123, "football")
        assert operations == ["write", "forget"]

    asyncio.run(scenario())


def test_llm_extraction_result_is_used_directly() -> None:
    expected = ExtractedMemory(
        facts=["User's name is Dmytro"],
        goals=["Build an AI assistant"],
        topics=["AI"],
    )

    class FakeLLMClient:
        async def extract_memory(self, user_message: str) -> ExtractedMemory:
            assert user_message == "My name is Dmytro and I want to build an AI assistant."
            return expected

    result = asyncio.run(
        _extract_memory_with_fallback(
            "My name is Dmytro and I want to build an AI assistant.",
            FakeLLMClient(),
        )
    )

    assert result == expected


def test_failed_llm_extraction_allows_explicit_memory_fallback() -> None:
    class BrokenLLMClient:
        async def extract_memory(self, user_message: str) -> ExtractedMemory:
            raise RuntimeError("Gemini unavailable")

    result = asyncio.run(_extract_memory_with_fallback("My name is Dmytro.", BrokenLLMClient()))

    assert result == ExtractedMemory()


def test_memory_update_does_not_fail_silently_when_user_document_is_missing() -> None:
    class MissingDocumentResult:
        matched_count = 0

    class MissingDocumentCollection:
        def update_one(self, *args: object, **kwargs: object) -> MissingDocumentResult:
            return MissingDocumentResult()

    store = object.__new__(UserMemoryStore)
    store._collection = MissingDocumentCollection()

    with pytest.raises(MemoryUnavailableError):
        store._apply_memory_sync(
            123,
            ExtractedMemory(facts=["The user lives in Ukraine."]),
        )
