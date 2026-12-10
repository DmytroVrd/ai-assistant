# Telegram AI Assistant with Memory

[Українська версія](README.uk.md)

Telegram bot built with `aiogram` that replies through Gemini, stores user context in MongoDB, and uses saved facts in later replies.

## Features

- replies through Gemini while a separate, fast Gemini model checks whether the profile should remember the message
- stores facts, goals, preferences, topics, and short conversation history
- uses saved memory in later replies
- supports `/remember`, `/forget`, `/facts`, `/summary`, `/clear`, `/language`
- supports both English and Ukrainian bot UI
- isolates memory per Telegram user id, so multiple users can try the same bot safely

## Tech stack

- Python 3
- aiogram
- Gemini API via the official Google Gen AI SDK
- MongoDB Atlas / MongoDB
- pytest

## Architecture

```text
Telegram -> aiogram -> Gemini reply model + MongoDB context -> Telegram reply
                   |-> Gemini memory model: should this be remembered?
                       yes -> Gemini extraction -> MongoDB profile update
                       no  -> skip the profile update
```

In normal chat the reply runs independently of the memory check and extraction. The profile write can finish after the reply arrives. Ordinary turns still go into the bounded conversation history. `/remember` bypasses the check and explicitly saves a fact.

## Project structure

- `main.py` — bot startup and Telegram command registration
- `config.py` — environment-based settings
- `handlers.py` — commands and message handling logic
- `i18n.py` — bot UI translations and command descriptions
- `db.py` — MongoDB memory backend
- `llm.py` — Gemini replies, memory decisions, and structured extraction
- `schemas.py` — Pydantic models
- `scripts/check_setup.py` — setup smoke test
- `tests/` — basic tests

## Quick start

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env`.
4. Fill in your Telegram bot token, Gemini API key, and MongoDB Atlas connection string. [Create a Gemini API key](https://aistudio.google.com/apikey)
5. Run the setup check to verify MongoDB and both Gemini models.

```bash
python scripts/check_setup.py
```

6. Run the test suite:

```bash
python -m pytest
```

7. Start the bot:

```bash
python main.py
```

## Environment variables

```env
TELEGRAM_TOKEN=your-telegram-bot-token
GEMINI_API_KEY=your-gemini-api-key
MONGODB_URI=mongodb+srv://USERNAME:PASSWORD@cluster0.example.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0
MONGODB_DB=telegram_ai_assistant
MONGODB_USERS_COLLECTION=users
MONGODB_TIMEOUT_MS=5000
DEFAULT_LANGUAGE=en
DEFAULT_TONE=friendly
HISTORY_WINDOW=20
REQUEST_TIMEOUT_SECONDS=45
```

Set `GEMINI_REPLY_MODEL` and `GEMINI_MEMORY_MODEL` to override the default reply and memory models listed in [`.env.example`](.env.example).

## MongoDB Atlas notes

To keep memory working reliably:

- add your current IP to `Network Access`
- verify the database username and password
- paste the full `mongodb+srv://...` string into `.env`
- if your IP or network changes, update the Atlas allowlist

## Multi-user memory

Each Telegram user gets a separate MongoDB document keyed by their Telegram user id. This means recruiters and other testers can try the same live bot without sharing memory or conversation history.

## Commands

- `/start` — start the bot and show a short intro
- `/remember <fact>` — store a fact explicitly
- `/forget <query>` — remove a fact or a group of matching facts
- `/facts` — show the exact items stored in memory
- `/summary` — show a short user memory summary
- `/clear` — clear dialog history without removing long-term memory
- `/language <en|uk>` — switch the bot interface language

## Demo flow

Typical flow:

1. The user starts the bot with `/start`
2. Send `I enjoy playing chess` as a regular message.
3. The bot replies, and the memory model saves the fact in the background.
4. After the write finishes, `/facts` shows the saved fact. Ask `What game do I enjoy?` to see it used in a reply.
5. Send `/remember I am learning Python` to explicitly save another fact.
6. `/language uk` switches the bot UI to Ukrainian.

## Screenshots

Use English screenshots in `docs/screenshots/` with these names:

- `start.png`
- `remember-and-reply.png`
- `facts.png`
- `forget.png`
- `clear.png`

| Start | Remember and personalized reply |
| --- | --- |
| ![Start](docs/screenshots/start-en.png) | ![Remember and reply](docs/screenshots/remember-and-reply-en.png) |

| Stored facts | Forget flow |
| --- | --- |
| ![Facts](docs/screenshots/facts-en2.png) | ![Forget](docs/screenshots/forget-en.png) |

| Clear history |
| --- |
| ![Clear](docs/screenshots/clear-en.png) |

## Example MongoDB document

```json
{
  "_id": 123456789,
  "username": "dima123",
  "created_at": "2026-04-28T12:00:00Z",
  "facts": [
    "User's name is Dmytro",
    "User is interested in Python and AI"
  ],
  "goals": [
    "Learn AI",
    "Get better at building AI assistants"
  ],
  "preferences": {
    "language": "en",
    "tone": "friendly"
  },
  "last_topics": ["AI", "Python"],
  "messages_count": 12
}
```

## Testing

```bash
python -m pytest
```

## Repository

[GitHub repository](https://github.com/DmytroVrd/ai-assistant)

## What this project demonstrates

- Telegram Bot API integration with `aiogram`
- Gemini API integration through the Google Gen AI SDK
- background memory decisions and structured extraction of facts, goals, preferences, and topics
- bilingual bot UX with memory-backed preferences
- MongoDB-backed user context storage isolated per Telegram user
- product-oriented AI logic beyond a single chat completion call
