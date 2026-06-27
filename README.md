# 🍽 Telegram-бот для подсчёта калорий по фото

Бот принимает фотографию еды, распознаёт блюдо с помощью AI через **OpenRouter**
(бесплатные vision-модели — Mistral, Qwen, Gemma и др.), оценивает калорийность
и БЖУ (белки/жиры/углеводы), и ведёт дневник питания с дневной целью по калориям.

## Возможности

- 📸 Анализ фото еды через бесплатные AI-модели (OpenRouter)
- 🆓 Не требует платных API — только бесплатная регистрация на OpenRouter
- 🔄 Автоматический fallback на резервные модели, если основная перегружена
- 🔢 Оценка калорий, белков, жиров, углеводов и веса порции
- ✏️ Ручная корректировка веса порции (с пересчётом КБЖУ)
- 📔 Дневник питания — все приёмы пищи по дням
- 🎯 Дневная цель по калориям с прогресс-баром
- 📅 История за последние 14 дней
- ↩️ Удаление последней записи (отмена ошибки)

## Структура проекта

```
calorie_bot/
├── bot.py            # основной файл бота, точка входа
├── database.py       # работа с SQLite (дневник питания)
├── ai_vision.py       # анализ фото через OpenRouter (бесплатные vision-модели)
├── keyboards.py       # inline-клавиатуры
├── requirements.txt   # зависимости
├── .env.example        # пример файла с токенами
└── data/               # создаётся автоматически (БД и временные фото)
```

---

## Шаг 1. Установка Python и зависимостей

Понадобится **Python 3.10+**.

```bash
cd calorie_bot
python3 -m venv venv
source venv/bin/activate      # на Windows: venv\Scripts\activate
pip install -r requirements.txt
```

---

## Шаг 2. Создание Telegram-бота и получение токена

1. Откройте Telegram, найдите бота **@BotFather**.
2. Отправьте команду `/newbot`.
3. Укажите имя бота (например, "Calorie Counter") и username, который должен заканчиваться на `bot` (например, `my_calorie_counter_bot`).
4. BotFather пришлёт токен вида:
   ```
   123456789:AAExampleTokenAbCdEfGhIjKlMnOpQrStUv
   ```
   Сохраните его — он понадобится дальше.

(Опционально) Через BotFather можно настроить:
- `/setdescription` — описание бота
- `/setuserpic` — аватарку
- `/setcommands` — список команд в меню, например:
  ```
  start - Начать работу
  menu - Главное меню
  today - Дневник за сегодня
  goal - Задать цель по калориям
  help - Помощь
  ```

---

## Шаг 3. Получение бесплатного API-ключа OpenRouter

[OpenRouter](https://openrouter.ai) — это единый шлюз к десяткам AI-моделей
(включая платные GPT-4o, Claude, Gemini), но у него есть и набор **полностью
бесплатных моделей** (помечены суффиксом `:free`), которых достаточно для
анализа фото еды. Карта не требуется.

1. Зарегистрируйтесь на [openrouter.ai](https://openrouter.ai) (можно через Google/GitHub).
2. Перейдите в [openrouter.ai/keys](https://openrouter.ai/keys).
3. Нажмите **Create Key**, скопируйте ключ (показывается один раз), вида:
   ```
   sk-or-v1-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   ```

### Какую модель использовать

В боте по умолчанию используется **`mistralai/mistral-small-3.2-24b-instruct:free`** —
бесплатная модель с поддержкой анализа изображений (vision). Бот также
настроен на автоматический **fallback**: если основная модель временно
перегружена (у бесплатных моделей бывают пиковые нагрузки), бот по очереди
попробует резервные:
- `google/gemma-4-31b-it:free`
- `qwen/qwen2.5-vl-32b-instruct:free`
- `google/gemma-3-27b-it:free`
- `meta-llama/llama-3.2-11b-vision-instruct:free`

Список бесплатных моделей на OpenRouter периодически меняется. Актуальный
список с фильтром "только бесплатные + с поддержкой изображений" смотрите тут:
👉 https://openrouter.ai/models?q=free&modality=vision

Если какая-то модель из примера перестанет быть бесплатной или исчезнет —
просто замените её в `.env` (переменные `OPENROUTER_MODEL` и
`OPENROUTER_FALLBACK_MODELS`), перезапускать код не нужно — значения
читаются из `.env` при старте бота.

> **О лимитах:** у бесплатных моделей на OpenRouter есть ограничение
> по числу запросов в минуту/день (обычно около 20 запросов/мин и
> 50-1000 запросов/день в зависимости от модели и того, пополняли ли вы
> баланс хоть раз). Для личного использования или маленькой группы
> пользователей этого вполне достаточно. Если бот станет популярным —
> можно пополнить баланс OpenRouter на пару долларов, это снимает
> большинство ограничений, либо использовать платные модели (например,
> `openai/gpt-4o` или `anthropic/claude-sonnet-4`), просто поменяв
> `OPENROUTER_MODEL` в `.env`.

---

## Шаг 4. Настройка переменных окружения

Скопируйте `.env.example` в `.env`:

```bash
cp .env.example .env
```

Откройте `.env` и впишите свои значения:

```env
TELEGRAM_BOT_TOKEN=123456789:AAExampleTokenAbCdEfGhIjKlMnOpQrStUv
OPENROUTER_API_KEY=sk-or-v1-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
OPENROUTER_MODEL=mistralai/mistral-small-3.2-24b-instruct:free
OPENROUTER_FALLBACK_MODELS=google/gemma-4-31b-it:free,qwen/qwen2.5-vl-32b-instruct:free,google/gemma-3-27b-it:free,meta-llama/llama-3.2-11b-vision-instruct:free
```

⚠️ **Никогда не публикуйте `.env` и не загружайте его в git** (он уже не должен попадать в репозиторий — добавьте в `.gitignore`).

---

## Шаг 5. Запуск бота

```bash
python bot.py
```

При успешном запуске в консоли появится:
```
INFO - База данных инициализирована.
INFO - Бот запускается...
```

Откройте бота в Telegram по его username и отправьте `/start`.

---

## Как пользоваться

1. Отправьте боту фото блюда — он скажет, что это, сколько калорий, БЖУ.
2. Нажмите **✅ Сохранить в дневник**, либо **✏️ Изменить вес/калории**, если оценка веса неточная.
3. Команда `/today` или кнопка **📊 Дневник за сегодня** покажет сводку за день с прогресс-баром по цели.
4. `/goal` — установить свою дневную норму калорий.
5. **📅 История по дням** в `/menu` — посмотреть прошлые дни.

---

## Технические детали

- **Фреймворк бота:** [aiogram 3](https://docs.aiogram.dev/) — асинхронный, современный.
- **БД:** SQLite (файл `data/nutrition.db`), создаётся автоматически. Для продакшена с большим числом пользователей рекомендуется перейти на PostgreSQL.
- **Хранение фото:** фотографии скачиваются временно в `data/photos/` и сразу удаляются после анализа — на диске не остаются.
- **AI-модель:** бесплатные vision-модели через [OpenRouter](https://openrouter.ai) (по умолчанию `mistralai/mistral-small-3.2-24b-instruct:free`), вызываются через OpenAI-совместимый SDK `openai` с изменённым `base_url`. При сбое основной модели бот автоматически пробует резервные модели из списка `OPENROUTER_FALLBACK_MODELS`.
- **Состояния (FSM):** используется `aiogram.fsm` для пошагового ввода (изменение веса порции, установка цели).

---

## Деплой (чтобы бот работал постоянно)

Для локального запуска `python bot.py` достаточно держать терминал открытым. Для постоянной работы 24/7 — варианты:

### Вариант A: systemd (Linux-сервер)

Создайте файл `/etc/systemd/system/calorie-bot.service`:

```ini
[Unit]
Description=Calorie Counter Telegram Bot
After=network.target

[Service]
Type=simple
User=youruser
WorkingDirectory=/path/to/calorie_bot
ExecStart=/path/to/calorie_bot/venv/bin/python bot.py
Restart=always
RestartSec=5
EnvironmentFile=/path/to/calorie_bot/.env

[Install]
WantedBy=multi-user.target
```

Затем:
```bash
sudo systemctl daemon-reload
sudo systemctl enable calorie-bot
sudo systemctl start calorie-bot
sudo systemctl status calorie-bot   # проверить статус
```

### Вариант B: Docker

Создайте `Dockerfile`:
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "bot.py"]
```

Запуск:
```bash
docker build -t calorie-bot .
docker run -d --name calorie-bot --env-file .env -v $(pwd)/data:/app/data calorie-bot
```

### Вариант C: облачные хостинги
Подойдут Railway, Render, VPS (Timeweb, Selectel, Hetzner и т.д.) — везде логика одна: установить зависимости, задать переменные окружения, запустить `python bot.py` с автоперезапуском.

---

## Возможные доработки

- Добавить распознавание штрихкодов/готовых продуктов через базу данных (например, Open Food Facts API).
- Графики прогресса (через `matplotlib`) — отправка картинки с динамикой калорий по неделям.
- Поддержка ручного ввода блюда текстом (без фото) — AI оценит калории по описанию.
- Многопользовательская аналитика, экспорт дневника в Excel/PDF.
- Локализация на другие языки.

---

## Лицензия / использование

Код предоставлен как стартовый шаблон — дорабатывайте под свои нужды.
