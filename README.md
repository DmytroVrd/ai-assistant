# Telegram AI Assistant with Memory

A Telegram bot that replies through Gemini and uses a separate background check to decide what to remember. MongoDB stores each user's facts, goals, preferences, and recent conversation history under their Telegram ID.

## Demo

Captured in Telegram Desktop using an isolated test profile. `/summary` shows the saved city and chess hobby after each step.

**Save Lviv and chess.**

![Telegram summary showing Lviv and the chess hobby](docs/screenshots/telegram-memory-saved.png)

**Update the city to Kyiv.** The chess hobby stays in the profile.

![Telegram summary showing Kyiv and the same chess hobby](docs/screenshots/telegram-update-memory.png)

## How it works

The bot sends conversational replies while a background Gemini check looks for details worth saving. When you say you have moved to a new home city, the saved current city updates to reflect the move.

Talk to the bot naturally to manage memory. `Remember that I enjoy playing chess` saves a fact, `Remove my saved city from memory` removes that detail, and `Let's move on` closes the current topic. `Forget everything about swimming` removes saved details that match the named topic. If the topic or target is unclear, the bot asks you to narrow it down.

MongoDB stores up to 20 full conversation turns per user by default, removing the oldest turns as the window fills. Gemini sees up to three recent turns along with the saved profile. Dropping a topic or deleting a saved detail starts fresh conversation context for Gemini. MongoDB retains earlier turns until they roll out of the window or you purge them with `/clear`.

The command menu and built-in notices use English. AI replies follow the language of the current request or an explicit instruction such as `Please answer in English`.

## Quick start

1. Create and activate a Python virtual environment.
2. Install dependencies with `python -m pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and fill in `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, and `MONGODB_URI`. [Create a Gemini API key](https://aistudio.google.com/apikey)
4. Run `python scripts/check_setup.py` to check MongoDB, Gemini replies, and memory extraction.
5. Run the test suite with `python -m pytest`.
6. Run `python -m app` to start the bot.

Both `GEMINI_REPLY_MODEL` and `GEMINI_MEMORY_MODEL` default to `gemini-3.5-flash-lite`. See [.env.example](.env.example) for model, MongoDB, and history settings. [Gemini 3.5 Flash-Lite documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

For MongoDB Atlas, use your full `mongodb+srv://...` connection string and allow your current IP in Atlas Network Access. Update the allowlist if your IP changes. You can upgrade with your existing database and collection. The bot reads older profiles and adds new fields as needed.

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

`bot` is the service name in [compose.yaml](compose.yaml). The setup check uses `run` for a one-off container, and `--rm` removes it when the check exits. `up -d` starts the ongoing bot service in the background. `logs -f` follows its logs, and `Ctrl+C` exits the log view. `docker compose down` stops the service and removes its container. [Docker Compose CLI reference](https://docs.docker.com/reference/cli/docker/compose/)

The container uses the configured Atlas database, and Telegram polling works without a published port. For a server deployment, add that server's outbound IP to the Atlas allowlist.

## Commands

| Command | Action |
| --- | --- |
| `/start` | Show the available commands. |
| `/summary` | Show a profile overview. |
| `/facts` | List saved facts and goals. |
| `/clear` | Delete stored conversation history. |

Typing the legacy `/remember` or `/forget` command shows English help with a conversational example.

## Try it in Telegram

Illustrative walkthrough for a profile with no saved city.

1. Send `Remember that I live in Lviv and enjoy playing chess.` Check `/summary` for the city and hobby.
2. Send `I moved to Kyiv.` Check `/summary` for Kyiv as the current city.
3. Send `Remove my saved city from memory.` Check `/summary` again. Chess stays in the profile.

## Code

- [app/handlers.py](app/handlers.py) handles Telegram messages and commands.
- [app/llm.py](app/llm.py) handles Gemini replies, memory decisions, and structured extraction.
- [app/db.py](app/db.py) handles MongoDB profiles and conversation history.
- [app/summary.py](app/summary.py) formats the saved profile for Telegram.
