from __future__ import annotations

from .schemas import UserProfile


MESSAGE_LIMIT = 3900


def render_summary(profile: UserProfile) -> list[str]:
    sections = (
        ("Facts", profile.facts),
        ("Goals", profile.goals),
        ("Preferences", [f"{name}: {value}" for name, value in profile.preferences.items()]),
    )
    rendered = []
    for title, items in sections:
        if items:
            lines = [f"- {item}" for item in items]
            rendered.append("\n".join([title, *lines]))
    if not rendered:
        return ["Nothing saved yet."]

    return _split_messages("\n\n".join(rendered))


def _split_messages(summary: str) -> list[str]:
    messages = []
    start = 0
    units = 0
    for index, character in enumerate(summary):
        # UTF-16 uses two units for characters above U+FFFF.
        character_units = 2 if ord(character) > 0xFFFF else 1
        if units + character_units > MESSAGE_LIMIT:
            messages.append(summary[start:index])
            start = index
            units = 0
        units += character_units

    messages.append(summary[start:])
    return [message for message in messages if message.strip()]
