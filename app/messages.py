from aiogram.types import BotCommand


MESSAGES = {
    "identity_error": "Failed to identify the user for this message.",
    "start_online": (
        "Hi! I am an AI assistant with memory.\n"
        "I can answer questions, remember facts about you, and use them in later replies.\n\n"
        "Commands: /remember, /forget, /facts, /summary, /clear"
    ),
    "start_offline": (
        "Hi! I am an AI assistant with memory.\n"
        "Memory storage is currently unavailable, so I can still chat with you, "
        "but I cannot save new facts until MongoDB is back.\n\n"
        "Commands: /remember, /forget, /facts, /summary, /clear"
    ),
    "remember_example": "Example: /remember I have been studying Python for 3 months",
    "remember_saved": "Saved. I will keep that in mind in future replies.",
    "remember_offline": "Memory storage is temporarily unavailable. I cannot save anything right now.",
    "memory_request_failed": "I could not verify that memory request. Please try again in a moment.",
    "memory_request_clarify": "Do you want to drop the topic or remove a specific saved detail?",
    "topic_dropped": "We can leave that topic there.",
    "forget_example": "Example: /forget Python or /forget name",
    "forget_done_with_details": "Done, I removed this from memory:\n{details}",
    "forget_done": "Done, I removed it from memory.",
    "forget_name_missing": "I could not find a saved name in memory.",
    "forget_no_match": "I could not find matching facts or goals in memory.",
    "forget_offline": "Memory storage is temporarily unavailable. I cannot update memory right now.",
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
    "commands_remember": "Save a fact about you",
    "commands_forget": "Remove a fact from memory",
    "commands_facts": "Show stored facts and goals",
    "commands_summary": "Show what the bot remembers",
    "commands_clear": "Clear chat history",
}


def text(key: str, **kwargs: object) -> str:
    return MESSAGES[key].format(**kwargs)


def command_definitions() -> list[BotCommand]:
    return [
        BotCommand(command=command, description=text(f"commands_{command}"))
        for command in ("start", "remember", "forget", "facts", "summary", "clear")
    ]
