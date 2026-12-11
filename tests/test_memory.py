import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.types import BotCommandScopeChat

from app.db import MemoryUnavailableError, UserMemoryStore
from app.handlers import PendingMemoryWrites, build_router
from app.intents import MemoryIntent
from app.messages import command_definitions
from app.schemas import ConversationTurn, ExtractedMemory, UserProfile


def test_extracted_memory_defaults_to_empty_collections() -> None:
    memory = ExtractedMemory()

    assert memory.facts == []
    assert memory.goals == []
    assert memory.preferences == {}
    assert memory.topics == []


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


def _build_chat_test(llm_client: SimpleNamespace, profile: UserProfile | None = None):
    profile = profile or UserProfile(user_id=123, joined="2026-12-10", facts=["User plays guitar."])
    store = SimpleNamespace(
        ensure_user=AsyncMock(),
        get_profile=AsyncMock(return_value=profile),
        get_user_context=AsyncMock(return_value="Facts: User plays guitar."),
        apply_memory=AsyncMock(),
        append_conversation=AsyncMock(),
        delete_saved_items=AsyncMock(return_value=1),
        reset_context=AsyncMock(),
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
    assert {command.command for command in command_definitions()} == {"start", "facts", "summary", "clear"}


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


def test_chat_replies_during_extraction_and_topic_reset_waits_for_the_write() -> None:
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
            classify_memory_intent=AsyncMock(return_value=MemoryIntent(action="drop_topic", target=None)),
        )
        handle_chat, store, writes = _build_chat_test(llm_client)
        store.apply_memory.side_effect = lambda *args: operations.append("write")
        store.reset_context.side_effect = lambda *args: operations.append("reset")
        message = _message("Я граю у футбол.")

        await asyncio.wait_for(handle_chat(message), timeout=2)
        assert message.answer.await_args.args == ("Клас!",)
        store.apply_memory.assert_not_awaited()

        forget = asyncio.create_task(handle_chat(_message("Forget it")))
        await asyncio.sleep(0)
        store.reset_context.assert_not_awaited()
        finish_extraction.set()
        await asyncio.wait_for(forget, timeout=2)
        await writes.close()

        store.apply_memory.assert_awaited_once_with(123, expected)
        store.reset_context.assert_awaited_once_with(123)
        store.delete_saved_items.assert_not_awaited()
        assert operations == ["write", "reset"]

    asyncio.run(scenario())


def test_a_quoted_forget_request_never_calls_the_mutation_path() -> None:
    async def scenario() -> None:
        llm = SimpleNamespace(
            generate_reply=AsyncMock(return_value="Translation"),
            should_remember=AsyncMock(return_value=False),
            classify_memory_intent=AsyncMock(),
        )
        handle, store, writes = _build_chat_test(llm)
        await handle(_message('Як перекласти «забудь моє ім’я»?'))
        await writes.close()
        llm.classify_memory_intent.assert_not_awaited()
        store.delete_saved_items.assert_not_awaited()
        store.reset_context.assert_not_awaited()

    asyncio.run(scenario())


def test_remember_this_uses_the_previous_turn_and_extracts_before_saving() -> None:
    async def scenario() -> None:
        profile = UserProfile(user_id=123, joined="2026-12-10", conversation_history=[
            ConversationTurn(user_msg="I volunteer on Saturdays.", bot_response="That sounds rewarding."),
        ])
        memory = ExtractedMemory(facts=["The user volunteers on Saturdays."])
        llm = SimpleNamespace(
            classify_memory_intent=AsyncMock(return_value=MemoryIntent(action="remember", target="I volunteer on Saturdays.")),
            extract_memory=AsyncMock(return_value=memory),
            generate_reply=AsyncMock(),
        )
        handle, store, writes = _build_chat_test(llm, profile)
        message = _message("Запам’ятай це, будь ласка.")
        await handle(message)
        await writes.close()
        llm.classify_memory_intent.assert_awaited_once_with(
            message.text, recent_turns=[{"user": "I volunteer on Saturdays.", "assistant": "That sounds rewarding."}], saved_items={},
        )
        llm.extract_memory.assert_awaited_once_with("I volunteer on Saturdays.")
        store.apply_memory.assert_awaited_once_with(123, memory)
        llm.generate_reply.assert_not_awaited()

    asyncio.run(scenario())


def test_recent_turns_keep_history_but_hide_turns_before_the_boundary() -> None:
    turns = [ConversationTurn(user_msg=str(i), bot_response="ok") for i in range(4)]
    profile = UserProfile(user_id=123, joined="2026-12-10", conversation_history=turns, messages_count=30)
    assert profile.recent_turns == turns[-3:]
    profile.context_start_message_count = 29
    assert profile.recent_turns == turns[-1:]
    profile.context_start_message_count = 30
    assert profile.recent_turns == []
    assert profile.conversation_history == turns


@pytest.mark.parametrize(
    ("user_text", "target", "db_result", "expected"),
    [
        ("Remove my saved city from memory", "fact:0", 1, "I removed that saved detail"),
        ("Remove my saved city from memory", "fact:0", 0, "Your saved details changed"),
        ("Remove my saved city from memory", "fact:99", None, "Do you want to drop the topic"),
        ("Forget it", "fact:0", None, "Do you want to drop the topic"),
    ],
)
def test_conversational_delete_verifies_the_target_and_the_write(user_text, target, db_result, expected) -> None:
    async def scenario() -> None:
        profile = UserProfile(user_id=123, joined="2026-12-10", facts=["The user lives in Kyiv."])
        llm = SimpleNamespace(classify_memory_intent=AsyncMock(
            return_value=MemoryIntent(action="delete_memory", item_ids=[target]),
        ))
        handle, store, writes = _build_chat_test(llm, profile)
        store.delete_saved_items.return_value = db_result
        message = _message(user_text)
        await handle(message)
        await writes.close()

        if db_result is None:
            store.delete_saved_items.assert_not_awaited()
        else:
            store.delete_saved_items.assert_awaited_once_with(123, profile, [target])
        store.append_conversation.assert_not_awaited()
        assert message.answer.await_args.args[0].startswith(expected)

    asyncio.run(scenario())


def test_forget_it_after_discussing_saved_details_asks_instead_of_guessing() -> None:
    async def scenario() -> None:
        profile = UserProfile(user_id=123, joined="2026-12-10", conversation_history=[
            ConversationTurn(user_msg="Is my city saved?", bot_response="Yes, I have that stored."),
        ])
        llm = SimpleNamespace(classify_memory_intent=AsyncMock())
        handle, store, writes = _build_chat_test(llm, profile)
        message = _message("Forget it.")
        await handle(message)
        await writes.close()
        llm.classify_memory_intent.assert_not_awaited()
        store.delete_saved_items.assert_not_awaited()
        store.reset_context.assert_not_awaited()
        assert "Do you want to drop the topic" in message.answer.await_args.args[0]

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("user_text", "expected", "allow_batch"),
    [
        ("forget everything about swimming", "I removed 2 saved details", True),
        ("forget my favorite sport", "Do you want to drop the topic", False),
    ],
)
def test_multiple_targets_require_a_named_bulk_topic(user_text: str, expected: str, allow_batch: bool) -> None:
    async def scenario() -> None:
        profile = UserProfile(user_id=123, joined="2026-12-10", facts=[
            "User loves swimming", "User's name is Morgan", "User hates swimming",
        ])
        targets = ["fact:0", "fact:2"]
        llm = SimpleNamespace(classify_memory_intent=AsyncMock(
            return_value=MemoryIntent(action="delete_memory", item_ids=targets),
        ))
        handle, store, writes = _build_chat_test(llm, profile)
        store.delete_saved_items.return_value = 2
        message = _message(user_text)
        await handle(message)
        await writes.close()

        if allow_batch:
            store.delete_saved_items.assert_awaited_once_with(123, profile, targets)
        else:
            store.delete_saved_items.assert_not_awaited()
        assert message.answer.await_args.args[0].startswith(expected)

    asyncio.run(scenario())


def test_forget_everything_without_a_topic_asks_without_calling_gemini() -> None:
    async def scenario() -> None:
        llm = SimpleNamespace(classify_memory_intent=AsyncMock())
        handle, store, writes = _build_chat_test(llm)
        message = _message("Forget everything")
        await handle(message)
        await writes.close()
        llm.classify_memory_intent.assert_not_awaited()
        store.delete_saved_items.assert_not_awaited()
        assert "Which topic" in message.answer.await_args.args[0]

    asyncio.run(scenario())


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
