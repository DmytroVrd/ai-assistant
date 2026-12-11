from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.fsm.strategy import FSMStrategy

from .config import get_settings
from .db import UserMemoryStore
from .handlers import PendingMemoryWrites, build_router
from .i18n import command_definitions, normalize_language
from .llm import GeminiClient


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


async def setup_bot_commands(bot: Bot, language: str) -> None:
    await bot.set_my_commands(command_definitions(language))


async def run() -> None:
    settings = get_settings()
    bot = Bot(token=settings.telegram_token, default=DefaultBotProperties(parse_mode=None))
    dispatcher = Dispatcher(
        fsm_strategy=FSMStrategy.GLOBAL_USER,
        events_isolation=SimpleEventIsolation(),
    )
    memory_store = UserMemoryStore(settings)
    llm_client = GeminiClient(settings)
    memory_writes = PendingMemoryWrites()

    dispatcher.include_router(build_router(memory_store, llm_client, settings, memory_writes))
    try:
        await setup_bot_commands(bot, normalize_language(settings.default_language, "en"))
        await dispatcher.start_polling(bot, close_bot_session=False)
    finally:
        try:
            await asyncio.wait_for(memory_writes.close(), timeout=2 * settings.request_timeout_seconds)
        except TimeoutError:
            logging.warning("Timed out waiting for pending memory writes during shutdown.")
        finally:
            await llm_client.close()
            memory_store.close()
            await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run())
