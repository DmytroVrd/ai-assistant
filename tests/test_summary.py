from app.schemas import ConversationTurn, UserProfile
from app.summary import render_summary


def test_summary_only_lists_saved_facts_goals_and_preferences() -> None:
    profile = UserProfile(
        user_id=1,
        joined="2026-12-10",
        username="hidden-username",
        facts=["The user lives in Kyiv.", "The user plays chess."],
        current_city="Kyiv",
        goals=["Build a Telegram bot."],
        preferences={"tone": "concise", "language": "uk"},
        conversation_history=[ConversationTurn(user_msg="Old message", bot_response="Old reply")],
        last_topics=["Old topic"],
        messages_count=17,
        summary="Old summary",
    )

    assert render_summary(profile) == [
        "Facts\n- The user lives in Kyiv.\n- The user plays chess.\n\n"
        "Goals\n- Build a Telegram bot.\n\n"
        "Preferences\n- tone: concise\n- language: uk"
    ]


def test_empty_summary_is_a_short_message() -> None:
    profile = UserProfile(user_id=1, joined="2026-12-10", last_topics=["Old topic"])

    assert render_summary(profile) == ["Nothing saved yet."]


def test_summary_splits_a_long_single_value_with_emoji() -> None:
    fact = "🧩" * 4500
    profile = UserProfile(user_id=1, joined="2026-12-10", facts=[fact], goals=["A goal."])

    messages = render_summary(profile)

    assert len(messages) > 1
    assert all(0 < len(message.encode("utf-16-le")) // 2 <= 3900 for message in messages)
    assert "".join(messages) == f"Facts\n- {fact}\n\nGoals\n- A goal."
