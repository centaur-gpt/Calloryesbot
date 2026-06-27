"""
Модуль анализа фотографий еды с помощью AI через OpenRouter
(https://openrouter.ai) — единый шлюз к десяткам моделей, включая
бесплатные vision-модели (Mistral, Qwen, Gemma и др.).

OpenRouter совместим с OpenAI SDK, поэтому используется пакет `openai`
с изменённым base_url.

Список бесплатных vision-моделей периодически меняется на стороне
OpenRouter, поэтому модель задаётся через .env (переменная OPENROUTER_MODEL),
а на случай, если основная модель временно недоступна / перегружена —
используется список резервных моделей (FALLBACK_MODELS), которые
бот перебирает по очереди.

Актуальный список бесплатных моделей всегда можно посмотреть тут:
https://openrouter.ai/models?q=free&modality=vision  (фильтр Price: Free + Vision)
"""
import base64
import json
import logging
import os
from dotenv import load_dotenv  # ← добавь
load_dotenv()
from openai import OpenAI

logger = logging.getLogger(__name__)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

# Модель по умолчанию — берётся из .env, либо используется значение ниже.
# Это должна быть free-модель с поддержкой vision (картинок на входе).
DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL", "mistralai/mistral-small-3.2-24b-instruct:free")

# Резервные модели — пробуются по очереди, если основная вернула ошибку
# (бесплатные модели на OpenRouter иногда перегружены / временно недоступны).
FALLBACK_MODELS = [
    m.strip() for m in os.getenv(
        "OPENROUTER_FALLBACK_MODELS",
        "google/gemma-4-31b-it:free,qwen/qwen2.5-vl-32b-instruct:free,"
        "google/gemma-3-27b-it:free,meta-llama/llama-3.2-11b-vision-instruct:free",
    ).split(",")
    if m.strip()
]

# Необязательные заголовки, которые OpenRouter рекомендует передавать
# для статистики/рейтинга приложений в их каталоге (https://openrouter.ai/docs)
APP_URL = os.getenv("APP_URL", "https://github.com/")
APP_NAME = os.getenv("APP_NAME", "Calorie Counter Telegram Bot")

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    # Если ключ не задан, подставляем заглушку, чтобы SDK не падал при импорте.
    # Реальная проверка наличия ключа происходит в analyze_food_image().
    api_key=OPENROUTER_API_KEY or "not-set",
)

SYSTEM_PROMPT = """Ты — эксперт-нутрициолог, который анализирует фотографии еды.
Твоя задача — по фотографии определить, что за блюдо изображено, и оценить
его пищевую ценность.

Отвечай СТРОГО в формате JSON, без какого-либо текста до или после, без markdown-разметки,
без тегов <think> или рассуждений — только готовый JSON-объект.
Формат ответа:
{
  "dish_name": "название блюда на русском языке",
  "weight_grams": число (оценочный вес порции в граммах),
  "calories": число (общая калорийность порции в ккал),
  "proteins": число (белки в граммах),
  "fats": число (жиры в граммах),
  "carbs": число (углеводы в граммах),
  "confidence": "high" | "medium" | "low",
  "comment": "краткий комментарий-уточнение, если оценка приблизительная (1 предложение)"
}

Если на фото несколько разных продуктов/блюд — оцени их суммарно как один приём пищи,
а в dish_name перечисли через запятую.
Если на фото вообще нет еды — верни dish_name: "не еда", calories: 0 и остальные поля 0,
confidence: "low", и в comment объясни, что еды не обнаружено.
Все числовые поля — это числа (int или float), не строки."""

USER_PROMPT = "Проанализируй это фото еды и верни JSON с оценкой КБЖУ."


def _encode_image(image_path: str) -> tuple[str, str]:
    """Кодирует изображение в base64 и определяет media_type."""
    ext = image_path.split(".")[-1].lower()
    media_type_map = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "gif": "image/gif",
    }
    media_type = media_type_map.get(ext, "image/jpeg")
    with open(image_path, "rb") as f:
        data = base64.standard_b64encode(f.read()).decode("utf-8")
    return data, media_type


def _extract_json(raw_text: str) -> dict:
    """Достаёт JSON-объект из ответа модели, даже если она добавила лишний текст."""
    raw_text = raw_text.strip()

    # Убираем markdown-обёртку ```json ... ```
    if raw_text.startswith("```"):
        raw_text = raw_text.strip("`")
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]
        raw_text = raw_text.strip()

    # Некоторые open-source модели иногда добавляют рассуждения до/после JSON —
    # вырезаем содержимое между первой "{" и последней "}".
    if not raw_text.startswith("{"):
        start = raw_text.find("{")
        end = raw_text.rfind("}")
        if start != -1 and end != -1:
            raw_text = raw_text[start:end + 1]

    return json.loads(raw_text)


def _call_model(model: str, image_data: str, media_type: str):
    """Делает один запрос к конкретной модели через OpenRouter. Может выбросить исключение."""
    response = client.chat.completions.create(
        model=model,
        max_tokens=1000,
        temperature=0.3,
        extra_headers={
            "HTTP-Referer": APP_URL,
            "X-Title": APP_NAME,
        },
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": USER_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{media_type};base64,{image_data}"},
                    },
                ],
            },
        ],
    )
    raw_text = response.choices[0].message.content
    if not raw_text:
        raise ValueError("Модель вернула пустой ответ")
    return raw_text


def analyze_food_image(image_path: str) -> dict:
    """
    Анализирует фото еды через OpenRouter и возвращает словарь с данными о КБЖУ.
    Перебирает основную модель и резервные (FALLBACK_MODELS), если та недоступна.
    В случае ошибки возвращает словарь с ключом "error".
    """
    if not OPENROUTER_API_KEY:
        return {"error": "Не задан OPENROUTER_API_KEY. Проверьте файл .env."}

    image_data, media_type = _encode_image(image_path)
    models_to_try = [DEFAULT_MODEL] + [m for m in FALLBACK_MODELS if m != DEFAULT_MODEL]

    last_error = None

    for model in models_to_try:
        try:
            logger.info(f"Запрос к модели: {model}")
            raw_text = _call_model(model, image_data, media_type)
            result = _extract_json(raw_text)

            # Валидация и приведение типов
            result["calories"] = float(result.get("calories", 0))
            result["proteins"] = float(result.get("proteins", 0))
            result["fats"] = float(result.get("fats", 0))
            result["carbs"] = float(result.get("carbs", 0))
            result["weight_grams"] = float(result.get("weight_grams", 0))
            result.setdefault("dish_name", "Неизвестное блюдо")
            result.setdefault("confidence", "medium")
            result.setdefault("comment", "")
            result["_model_used"] = model  # для отладки, в UI не показываем

            return result

        except json.JSONDecodeError as e:
            logger.warning(f"Модель {model} вернула не-JSON ответ: {e}")
            last_error = "Модель вернула ответ в неожиданном формате."
            continue
        except Exception as e:
            # Сюда попадают: rate limit, модель перегружена, временная недоступность и т.д.
            logger.warning(f"Модель {model} недоступна или вернула ошибку: {e}")
            last_error = str(e)
            continue

    logger.error(f"Все модели недоступны. Последняя ошибка: {last_error}")
    return {
        "error": (
            "Все доступные бесплатные модели сейчас перегружены или недоступны. "
            "Попробуй ещё раз через минуту."
        )
    }
