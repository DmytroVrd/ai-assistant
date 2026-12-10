# Telegram AI-асистент з пам'яттю

[English version](README.md)

Telegram-бот на `aiogram`, який відповідає через Gemini, зберігає контекст користувача в MongoDB і використовує збережені факти в наступних відповідях.

## Що вміє

- відповідає через Gemini, поки окрема швидка модель Gemini вирішує, чи варто зберегти інформацію з повідомлення в профіль
- запам'ятовує факти, цілі, уподобання, теми та коротку історію діалогу
- використовує пам'ять у наступних відповідях
- підтримує `/remember`, `/forget`, `/facts`, `/summary`, `/clear`, `/language`
- має англійський і український інтерфейс бота
- ізолює пам'ять окремо для кожного Telegram user id

## Стек

- Python 3
- aiogram
- Gemini API через офіційний Google Gen AI SDK
- MongoDB Atlas / MongoDB
- pytest

## Архітектура

```text
Telegram -> aiogram -> модель відповіді Gemini + контекст із MongoDB -> відповідь у Telegram
                   |-> модель пам'яті Gemini: чи варто це запам'ятати?
                       так -> витягування даних через Gemini -> оновлення профілю в MongoDB
                       ні  -> пропустити оновлення профілю
```

У звичайному чаті відповідь формується незалежно від перевірки й витягування пам'яті. Запис у профіль може завершитися вже після відповіді. Звичайні репліки й далі зберігаються в короткій історії діалогу. Команда `/remember` зберігає факт явно та оминає перевірку.

## Структура проекту

- `main.py` — запуск бота та реєстрація Telegram-команд
- `config.py` — конфігурація через `.env`
- `handlers.py` — логіка команд і обробка повідомлень
- `i18n.py` — переклади інтерфейсу та описів команд
- `db.py` — робота з MongoDB та пам'яттю
- `llm.py` — відповіді через Gemini, перевірка доцільності запису та структуроване витягування даних
- `schemas.py` — Pydantic-моделі
- `scripts/check_setup.py` — швидка перевірка конфігурації
- `tests/` — базові тести

## Швидкий запуск

1. Створи та активуй віртуальне середовище.
2. Встанови залежності:

```bash
pip install -r requirements.txt
```

3. Скопіюй `.env.example` у `.env`.
4. Заповни токен Telegram-бота, ключ Gemini API і рядок підключення до MongoDB Atlas. [Створити ключ Gemini API](https://aistudio.google.com/apikey)
5. Запусти перевірку MongoDB та обох моделей Gemini.

```bash
python scripts/check_setup.py
```

6. Запусти бота:

```bash
python main.py
```

## Змінні середовища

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

У `GEMINI_REPLY_MODEL` і `GEMINI_MEMORY_MODEL` можна вказати власні моделі відповіді й пам'яті. Типові значення наведені в [`.env.example`](.env.example).

## MongoDB Atlas

Щоб пам'ять працювала стабільно:

- додай свій поточний IP у `Network Access`
- перевір правильність `database user` і пароля
- встав повний `mongodb+srv://...` рядок у `.env`
- після зміни IP або мережі за потреби онови allowlist в Atlas

## Пам'ять для багатьох користувачів

Кожен Telegram-користувач отримує окремий документ у MongoDB за своїм Telegram user id. Завдяки цьому рекрутери та інші тестувальники можуть користуватись одним live bot без змішування пам'яті або історії діалогу.

## Команди

- `/start` — старт і коротка інструкція
- `/remember <факт>` — явно зберегти факт
- `/forget <запит>` — видалити факт або групу фактів
- `/facts` — показати, що саме зараз лежить у пам'яті
- `/summary` — короткий підсумок пам'яті про користувача
- `/clear` — очистити історію діалогу, не видаляючи довготривалу пам'ять
- `/language <en|uk>` — змінити мову інтерфейсу бота

## Демонстрація

Типовий сценарій:

1. Користувач запускає `/start`
2. Надішли звичайне повідомлення `Я люблю грати в шахи`.
3. Бот відповість, а модель пам'яті збереже факт у фоні.
4. Після запису `/facts` покаже збережений факт. Запитай `У яку гру я люблю грати?`, щоб побачити, як бот використовує його у відповіді.
5. Надішли `/remember Я вивчаю Python`, щоб явно зберегти ще один факт.
6. Через `/language uk` або `/language en` можна перемикати мову інтерфейсу.

## Скріншоти

Для англомовного GitHub README використовуються ті самі файли з `docs/screenshots/`:

- `start.png`
- `remember-and-reply.png`
- `facts.png`
- `forget.png`
- `clear.png`

| Старт | Запам'ятовування і персоналізація |
| --- | --- |
| ![Start](docs/screenshots/start-en.png) | ![Remember and reply](docs/screenshots/remember-and-reply-en.png) |

| Збережені факти | Видалення фактів |
| --- | --- |
| ![Facts](docs/screenshots/facts-en2.png) | ![Forget](docs/screenshots/forget-en.png) |

| Очищення історії |
| --- |
| ![Clear](docs/screenshots/clear-en.png) |

## Приклад документа в MongoDB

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
    "Вивчити AI",
    "Краще навчитись створювати AI-асистентів"
  ],
  "preferences": {
    "language": "en",
    "tone": "friendly"
  },
  "last_topics": ["AI", "Python"],
  "messages_count": 12
}
```

## Тестування

```bash
python -m pytest
```

## Репозиторій

[GitHub repository](https://github.com/DmytroVrd/ai-assistant)

## Що демонструє проект

- інтеграцію Telegram Bot API через `aiogram`
- інтеграцію Gemini API через Google Gen AI SDK
- фонову перевірку доцільності запису та структуроване витягування фактів, цілей, уподобань і тем
- двомовний UX бота з пам'яттю та преференціями
- зберігання контексту користувача в MongoDB окремо для кожного Telegram user id
- продуктову логіку навколо AI-асистента, а не просто один API-виклик
