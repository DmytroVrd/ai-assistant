# Telegram AI Assistant with Memory

A Telegram bot that replies through Gemini and uses a separate background check to decide what to remember. MongoDB stores each user's facts, goals, preferences, and recent conversation history under their Telegram ID.

## How it works

The bot sends the conversational reply as soon as Gemini returns it. In parallel, Gemini checks whether the latest message contains something worth remembering. A positive decision triggers structured extraction and a MongoDB profile update. Ordinary turns still go into the bounded conversation history.

The command menu and built-in notices use English. AI replies follow the language of the current request or an explicit instruction such as `Please answer in English`.

## Quick start

1. Create and activate a Python virtual environment.
2. Install dependencies with `python -m pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and fill in `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, and `MONGODB_URI`. [Create a Gemini API key](https://aistudio.google.com/apikey)
4. Run `python scripts/check_setup.py` to check MongoDB, Gemini replies, and memory extraction.
5. Run the test suite with `python -m pytest`.
6. Run `python -m app` to start the bot.

Both `GEMINI_REPLY_MODEL` and `GEMINI_MEMORY_MODEL` default to `gemini-3.5-flash-lite`. See [.env.example](.env.example) for model, MongoDB, and history settings. [Gemini 3.5 Flash-Lite documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

For MongoDB Atlas, use your full `mongodb+srv://...` connection string and allow your current IP in Atlas Network Access. Update the allowlist if your IP changes.

## Run with Docker Compose

Start Docker Desktop and keep your bot settings in the root `.env` file. Stop any bot instance using the same Telegram token before starting the container.

Build the image and verify Gemini and Atlas from inside it.

```sh
docker compose build bot
docker compose run --rm bot python scripts/check_setup.py
```

Once the checks pass, start the bot and follow its logs.

```sh
docker compose up -d bot
docker compose logs -f bot
```

Press `Ctrl+C` to exit the log view. Run `docker compose down` to stop the bot. The container uses the configured Atlas database, and Telegram polling works without a published port. For a server deployment, add that server's outbound IP to the Atlas allowlist.

## Commands

| Command | Action |
| --- | --- |
| `/start` | Show the available commands. |
| `/remember <fact>` | Save a fact explicitly. |
| `/forget <query>` | Remove matching saved facts or goals. |
| `/facts` | List saved facts and goals. |
| `/summary` | Show a profile overview. |
| `/clear` | Clear the recent conversation history. |

To try automatic memory, send `I enjoy playing chess`. Once the background write finishes, `/facts` shows the stored fact. Ask `What game do I enjoy?` to see it used in a reply.

![Telegram demo showing a saved fact removed with /forget and checked with /facts](docs/screenshots/forget-en.png)

## Code

- [app/handlers.py](app/handlers.py) handles Telegram messages and commands.
- [app/llm.py](app/llm.py) handles Gemini replies, memory decisions, and structured extraction.
- [app/db.py](app/db.py) handles MongoDB profiles and conversation history.
