import asyncio
import json

import httpx
import pytest
from google import genai
from google.genai import types

from app.config import Settings
from app.intents import MemoryIntent, bulk_forget_scope, is_memory_request
from app.llm import GeminiClient
from app.schemas import ExtractedMemory


@pytest.fixture
def gemini_transport(monkeypatch):
    requests = []
    replies = []
    real_client = genai.Client

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {"role": "model", "parts": [{"text": replies.pop(0)}]},
                    "finishReason": "STOP",
                }],
            },
        )

    def client(*, api_key, vertexai, http_options: types.HttpOptions):
        transport = httpx.MockTransport(respond)
        http_options.httpx_async_client = httpx.AsyncClient(transport=transport)
        return real_client(api_key=api_key, vertexai=vertexai, http_options=http_options)

    monkeypatch.setattr(genai, "Client", client)
    return requests, replies


def test_gemini_uses_configured_reply_and_memory_models(gemini_transport) -> None:
    requests, replies = gemini_transport
    replies.extend([
        "Вітаю!",
        '{"should_remember":false}',
        '{"should_remember":true}',
        json.dumps({
            "current_city": None,
            "facts": ["The user plays football.", "The user likes music."],
            "goals": ["Learn to play guitar."],
            "preferences": [{"key": "answer_style", "value": "short"}],
            "topics": ["football", "music"],
        }),
    ])
    settings = Settings(
        TELEGRAM_TOKEN="test-bot",
        GEMINI_API_KEY="test-gemini",
        GEMINI_REPLY_MODEL="gemini-test-reply",
        GEMINI_MEMORY_MODEL="gemini-test-memory",
    )

    async def exercise() -> ExtractedMemory:
        client = GeminiClient(settings)
        try:
            assert await client.generate_reply("Привіт", "Saved preference: language=en") == "Вітаю!"
            assert await client.should_remember("Привіт") is False
            message = "Люблю футбол та музику. Хочу навчитися грати на гітарі. Відповідай коротко."
            assert await client.should_remember(message) is True
            return await client.extract_memory(message, user_context="Saved preferences: none")
        finally:
            await client.close()

    assert asyncio.run(exercise()) == ExtractedMemory(
        facts=["The user plays football.", "The user likes music."],
        goals=["Learn to play guitar."],
        preferences={"answer_style": "short"},
        topics=["football", "music"],
    )
    reply, rejected_gate, accepted_gate, extraction = requests
    assert reply.url.path.endswith("/gemini-test-reply:generateContent")
    for request in (rejected_gate, accepted_gate, extraction):
        assert request.url.path.endswith("/gemini-test-memory:generateContent")
        config = json.loads(request.content)["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert config["responseJsonSchema"]["type"] == "object"
    reply_payload = json.loads(reply.content)
    assert "responseMimeType" not in reply_payload.get("generationConfig", {})
    instruction = reply_payload["systemInstruction"]["parts"][0]["text"]
    assert "language of the current request" in instruction
    assert "explicitly asks for a different reply language" in instruction


def test_gemini_extracts_a_completed_move_as_current_city(gemini_transport) -> None:
    requests, replies = gemini_transport
    replies.append(json.dumps({
        "current_city": "Kyiv",
        "facts": ["The user enjoys football."],
        "goals": [],
        "preferences": [],
        "topics": [],
    }))
    settings = Settings(TELEGRAM_TOKEN="test-bot", GEMINI_API_KEY="test-gemini")

    async def exercise() -> ExtractedMemory:
        client = GeminiClient(settings)
        try:
            return await client.extract_memory(
                "Я переїхав зі Львова до Києва. Люблю футбол.",
                user_context='{"current_city":"Lviv"}',
            )
        finally:
            await client.close()

    assert asyncio.run(exercise()) == ExtractedMemory(
        current_city="Kyiv",
        facts=["The user enjoys football."],
    )
    schema = json.loads(requests[0].content)["generationConfig"]["responseJsonSchema"]
    assert "current_city" in schema["required"]
    assert {option["type"] for option in schema["properties"]["current_city"]["anyOf"]} == {"string", "null"}


@pytest.mark.parametrize(("message", "scope"), [
    ("Forget everything about swimming", "topic"),
    ("Please delete all my saved facts about swimming.", "topic"),
    ("Забудь усе, що ти пам’ятаєш про плавання", "topic"),
    ("Видали всі спогади про плавання", "topic"),
    ("Forget everything", "unscoped"),
    ("Forget everything about it", "unscoped"),
    ("Forget everything about me except swimming", "unscoped"),
    ("Забудь усе про це", "unscoped"),
    ("Forget swimming", None),
    ('Translate "forget everything about swimming"', None),
    ('"Forget everything about swimming"', None),
])
def test_bulk_forget_requires_a_direct_named_topic(message: str, scope: str | None) -> None:
    assert bulk_forget_scope(message) == scope
    if scope is not None:
        assert is_memory_request(message)


def test_gemini_bulk_forget_uses_exact_ids_for_the_named_topic(gemini_transport) -> None:
    requests, replies = gemini_transport
    saved_items = {
        "fact-1": "The user loves swimming.",
        "fact-2": "The user hates swimming.",
        "fact-3": "The user's name is Dmytro.",
    }
    swimming_only = '{"action":"delete_memory","target":null,"item_ids":["fact-1","fact-2"]}'
    unknown_id = '{"action":"delete_memory","target":null,"item_ids":["fact-1","invented"]}'
    replies.extend([swimming_only, swimming_only, unknown_id])
    settings = Settings(TELEGRAM_TOKEN="test-bot", GEMINI_API_KEY="test-gemini")

    async def exercise() -> None:
        client = GeminiClient(settings)
        try:
            decision = await client.classify_memory_intent(
                "Forget everything about swimming", recent_turns=[], saved_items=saved_items,
            )
            assert decision == MemoryIntent(action="delete_memory", item_ids=["fact-1", "fact-2"])
            for request in ("Forget swimming", "Forget everything about swimming", "Forget everything about it"):
                decision = await client.classify_memory_intent(request, recent_turns=[], saved_items=saved_items)
                assert decision == MemoryIntent(action="clarify")
        finally:
            await client.close()

    asyncio.run(exercise())

    bulk, single, unknown = map(lambda request: json.loads(request.content), requests)
    bulk_input = json.loads(bulk["contents"][0]["parts"][0]["text"])
    assert bulk_input["saved_items"] == saved_items
    assert bulk_input["bulk_scope"] == "topic"
    assert json.loads(single["contents"][0]["parts"][0]["text"])["bulk_scope"] is None
    assert json.loads(unknown["contents"][0]["parts"][0]["text"])["bulk_scope"] == "topic"
    instruction = bulk["systemInstruction"]["parts"][0]["text"]
    assert "every saved item ID" in instruction
    assert "both liking and disliking swimming" in instruction
    assert "the user's name and unrelated memories do not match" in instruction
    schema = bulk["generationConfig"]["responseJsonSchema"]
    assert set(schema["required"]) == {"action", "target", "item_ids"}
    assert schema["properties"]["item_ids"]["items"]["type"] == "string"


@pytest.mark.parametrize("payload", ['{"should_remember":"true"}', "{}", "not JSON"])
def test_gemini_gate_rejects_invalid_structured_output(gemini_transport, payload: str) -> None:
    _, replies = gemini_transport
    replies.append(payload)
    settings = Settings(TELEGRAM_TOKEN="test-bot", GEMINI_API_KEY="test-gemini")

    async def exercise() -> None:
        client = GeminiClient(settings)
        try:
            with pytest.raises(ValueError):
                await client.should_remember("My name is Dmytro.")
        finally:
            await client.close()

    asyncio.run(exercise())


def test_gemini_rejects_an_unsafe_preference_key(gemini_transport) -> None:
    _, replies = gemini_transport
    replies.append(json.dumps({
        "current_city": None,
        "facts": [],
        "goals": [],
        "preferences": [{"key": "language.test", "value": "uk"}],
        "topics": [],
    }))
    settings = Settings(TELEGRAM_TOKEN="test-bot", GEMINI_API_KEY="test-gemini")

    async def exercise() -> None:
        client = GeminiClient(settings)
        try:
            with pytest.raises(ValueError, match="Preference keys must be lowercase identifiers"):
                await client.extract_memory("Please remember that I prefer Ukrainian.")
        finally:
            await client.close()

    asyncio.run(exercise())
