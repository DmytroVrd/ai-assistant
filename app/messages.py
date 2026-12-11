from aiogram.types import BotCommand


MESSAGES = {
    "identity_error": "Failed to identify the user for this message.",
    "start_online": (
        "Hi! I am an AI assistant with memory.\n"
        "I can answer questions, remember facts about you, and use them in later replies.\n\n"
        "Say ‘Remember that I play chess’ or ‘Remove my saved city from memory’.\n"
        "Commands: /facts, /summary, /clear"
    ),
    "start_offline": (
        "Hi! I am an AI assistant with memory.\n"
        "Memory storage is currently unavailable, so I can still chat with you, "
        "but I cannot save new facts until MongoDB is back.\n\n"
        "Commands: /facts, /summary, /clear"
    ),
    "remember_clarify": "Which detail would you like me to remember?",
    "remember_saved": "Saved. I will keep that in mind in future replies.",
    "memory_request_failed": "I could not verify that memory request. Please try again in a moment.",
    "memory_request_clarify": "Do you want to drop the topic or remove a specific saved detail?",
    "memory_request_stale": "Your saved details changed. Please ask me again so I can find the right item.",
    "memory_removed": "I removed that saved detail and reset the active chat context.",
    "topic_dropped": "We can leave that topic there.",
    "legacy_memory_help": "Use a message such as ‘Remember that I play chess’ or ‘Remove my saved city from memory’.",
    "facts_title": "Here is what is currently stored in memory:",
    "facts_section": "- Facts:",
    "facts_empty": "- Facts: nothing saved yet",
    "goals_section": "- Goals:",
    "goals_empty": "- Goals: nothing saved yet",
    "facts_offline": "Memory storage is temporarily unavailable. I cannot show memory right now.",
    "summary_title": "Here is what I currently remember about you:",
    "summary_username": "- Username: @{username}",
    "summary_username_empty": "- Username: not provided",
    "summary_goals": "- Goals: {value}",
    "summary_facts": "- Facts: {value}",
    "summary_preferences": "- Preferences: {value}",
    "summary_topics": "- Recent topics: {value}",
    "summary_messages": "- Messages in memory: {value}",
    "summary_none": "nothing saved yet",
    "summary_offline": "Memory storage is temporarily unavailable. I cannot show saved data right now.",
    "clear_done": "Conversation history was cleared. Facts, goals, and preferences were kept.",
    "clear_offline": "Memory storage is temporarily unavailable. I cannot clear history right now.",
    "text_only": "For now I only work with text messages.",
    "reply_error": "I could not get a reply from Gemini. Please try again shortly.",
    "memory_suffix": "[Memory is temporarily unavailable.]",
    "commands_start": "Start the bot and show help",
    "commands_facts": "Show stored facts and goals",
    "commands_summary": "Show what the bot remembers",
    "commands_clear": "Clear chat history",
}


def text(key: str, **kwargs: object) -> str:
    return MESSAGES[key].format(**kwargs)


def command_definitions() -> list[BotCommand]:
    return [
        BotCommand(command=command, description=text(f"commands_{command}"))
        for command in ("start", "facts", "summary", "clear")
    ]
