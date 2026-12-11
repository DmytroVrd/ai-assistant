from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings, get_settings
from app.db import UserMemoryStore
from app.llm import GeminiClient


async def check_mongodb(settings: Settings) -> bool:
    try:
        store = UserMemoryStore(settings)
        try:
            await store.ping()
        finally:
            store.close()
    except Exception as exc:
        print(f"MongoDB check failed ({type(exc).__name__}).")
        return False

    print("MongoDB connection OK.")
    return True


async def check_gemini(settings: Settings) -> bool:
    stage = "client initialization"
    try:
        client = GeminiClient(settings)
        try:
            stage = "reply"
            await client.generate_reply("Say hello in one sentence.", "", language="uk")
            print("Gemini reply OK.")

            stage = "memory decision"
            example = "I enjoy playing chess."
            if await client.should_remember("What is 2 + 2?"):
                print("Gemini memory check marked an ordinary question for saving.")
                return False
            if not await client.should_remember(example):
                print("Gemini memory check skipped a clear personal interest.")
                return False
            print("Gemini memory decision OK.")

            stage = "memory extraction"
            memory = await client.extract_memory(example)
            if not memory.facts:
                print("Gemini memory extraction returned no facts for a clear personal interest.")
                return False
            print("Gemini memory extraction OK.")
        finally:
            await client.close()
    except Exception as exc:
        code = getattr(exc, "code", None)
        status = f", HTTP {code}" if isinstance(code, int) else ""
        print(f"Gemini {stage} check failed ({type(exc).__name__}{status}).")
        return False

    return True


async def main() -> int:
    try:
        settings = get_settings()
    except RuntimeError as exc:
        print(exc)
        return 1

    print(f"Gemini models: reply={settings.gemini_reply_model}, memory={settings.gemini_memory_model}")
    mongo_ok, gemini_ok = await asyncio.gather(check_mongodb(settings), check_gemini(settings))
    if mongo_ok and gemini_ok:
        print("MongoDB and Gemini are ready.")
        return 0

    print("Setup is incomplete. Fix the failed checks above.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
