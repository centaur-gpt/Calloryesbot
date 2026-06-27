"""
Telegram-бот для подсчёта калорий по фото еды + дневник питания.

Запуск:
    python bot.py

Перед запуском настройте .env (см. .env.example и README.md).
"""
import asyncio
import logging
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery, FSInputFile
from dotenv import load_dotenv

import database as db
import keyboards as kb
from ai_vision import analyze_food_image

# --------------------------------------------------------------------------
# Настройка логирования и переменных окружения
# --------------------------------------------------------------------------
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError(
        "Не задан TELEGRAM_BOT_TOKEN. Создайте .env файл на основе .env.example"
    )

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

PHOTOS_DIR = "data/photos"
os.makedirs(PHOTOS_DIR, exist_ok=True)


# --------------------------------------------------------------------------
# Состояния (FSM) — для редактирования веса и установки цели
# --------------------------------------------------------------------------
class EditMeal(StatesGroup):
    waiting_for_weight = State()


class SetGoal(StatesGroup):
    waiting_for_goal = State()


# Временное хранилище последнего анализа по пользователю (между фото и подтверждением)
pending_meals: dict[int, dict] = {}


# --------------------------------------------------------------------------
# Команды
# --------------------------------------------------------------------------
@dp.message(CommandStart())
async def cmd_start(message: Message):
    db.add_user(message.from_user.id, message.from_user.username)
    await message.answer(
        "👋 Привет! Я помогу считать калории по фотографиям еды.\n\n"
        "📸 Просто пришли мне фото блюда — я определю, что это, "
        "и оценю калорийность и БЖУ с помощью AI.\n\n"
        "Команды:\n"
        "/menu — дневник питания и настройки\n"
        "/today — что я съел сегодня\n"
        "/goal — задать дневную цель по калориям\n"
        "/help — помощь",
    )


@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "📖 <b>Как пользоваться ботом</b>\n\n"
        "1. Отправь фото блюда или еды\n"
        "2. Бот распознает блюдо и оценит калории/БЖУ\n"
        "3. Подтверди сохранение — запись попадёт в дневник\n\n"
        "📊 /menu — дневник, история, цель по калориям\n"
        "📅 /today — сводка за сегодня\n"
        "🎯 /goal — изменить дневную цель калорий\n\n"
        "⚠️ Оценка калорийности приблизительная — AI определяет блюдо "
        "и вес порции на глаз. Для точных диет сверяйтесь с весами."
    )


@dp.message(Command("menu"))
async def cmd_menu(message: Message):
    await message.answer("📋 Главное меню:", reply_markup=kb.main_menu_keyboard())


@dp.message(Command("today"))
async def cmd_today(message: Message):
    await send_daily_summary(message.from_user.id, message.chat.id)


@dp.message(Command("goal"))
async def cmd_goal(message: Message, state: FSMContext):
    await state.set_state(SetGoal.waiting_for_goal)
    await message.answer("🎯 Введи новую дневную цель по калориям (число, например 2200):")


# --------------------------------------------------------------------------
# Обработка фотографий
# --------------------------------------------------------------------------
@dp.message(F.photo)
async def handle_photo(message: Message):
    user_id = message.from_user.id
    db.add_user(user_id, message.from_user.username)

    processing_msg = await message.answer("🔍 Анализирую фото, подожди немного...")

    # Берём фото в максимальном качестве
    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    local_path = os.path.join(PHOTOS_DIR, f"{user_id}_{photo.file_unique_id}.jpg")
    await bot.download_file(file.file_path, destination=local_path)

    # Запускаем анализ в отдельном потоке, чтобы не блокировать event loop
    result = await asyncio.to_thread(analyze_food_image, local_path)

    # Подчищаем фото с диска (не храним лишнее)
    try:
        os.remove(local_path)
    except OSError:
        pass

    if "error" in result:
        await processing_msg.edit_text(f"⚠️ {result['error']}")
        return

    if result.get("dish_name") == "не еда" or result.get("calories", 0) == 0:
        await processing_msg.edit_text(
            "🤔 Не удалось распознать еду на фото.\n"
            f"{result.get('comment', '')}\n\n"
            "Попробуй сделать фото более чётким и при хорошем освещении."
        )
        return

    pending_meals[user_id] = result

    confidence_emoji = {"high": "🟢", "medium": "🟡", "low": "🔴"}.get(
        result.get("confidence", "medium"), "🟡"
    )

    text = (
        f"🍽 <b>{result['dish_name']}</b>\n\n"
        f"⚖️ Примерный вес: {result['weight_grams']:.0f} г\n"
        f"🔥 Калории: <b>{result['calories']:.0f} ккал</b>\n"
        f"🥩 Белки: {result['proteins']:.1f} г\n"
        f"🧈 Жиры: {result['fats']:.1f} г\n"
        f"🍞 Углеводы: {result['carbs']:.1f} г\n\n"
        f"{confidence_emoji} Уверенность AI: {result.get('confidence', 'medium')}\n"
    )
    if result.get("comment"):
        text += f"💬 {result['comment']}\n"

    await processing_msg.edit_text(text, reply_markup=kb.confirm_meal_keyboard())


# --------------------------------------------------------------------------
# Callback-обработчики (inline-кнопки)
# --------------------------------------------------------------------------
@dp.callback_query(F.data == "save_meal")
async def cb_save_meal(callback: CallbackQuery):
    user_id = callback.from_user.id
    meal = pending_meals.get(user_id)
    if not meal:
        await callback.answer("Нет данных для сохранения. Отправь фото заново.", show_alert=True)
        return

    db.add_meal(
        user_id=user_id,
        dish_name=meal["dish_name"],
        calories=meal["calories"],
        proteins=meal["proteins"],
        fats=meal["fats"],
        carbs=meal["carbs"],
        weight_grams=meal["weight_grams"],
    )
    pending_meals.pop(user_id, None)

    await callback.message.edit_text(
        f"✅ Сохранено в дневник: <b>{meal['dish_name']}</b> "
        f"({meal['calories']:.0f} ккал)"
    )
    await callback.answer("Добавлено в дневник питания! 📔")


@dp.callback_query(F.data == "cancel_meal")
async def cb_cancel_meal(callback: CallbackQuery):
    pending_meals.pop(callback.from_user.id, None)
    await callback.message.edit_text("❌ Запись отменена. Можешь прислать другое фото.")
    await callback.answer()


@dp.callback_query(F.data == "edit_meal")
async def cb_edit_meal(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if user_id not in pending_meals:
        await callback.answer("Нет данных для редактирования.", show_alert=True)
        return
    await state.set_state(EditMeal.waiting_for_weight)
    await callback.message.answer(
        "✏️ Введи фактический вес порции в граммах (например: 350).\n"
        "Калории и БЖУ будут пересчитаны пропорционально."
    )
    await callback.answer()


@dp.message(EditMeal.waiting_for_weight)
async def process_edit_weight(message: Message, state: FSMContext):
    user_id = message.from_user.id
    meal = pending_meals.get(user_id)

    if not meal:
        await message.answer("Сессия истекла, отправь фото заново.")
        await state.clear()
        return

    try:
        new_weight = float(message.text.replace(",", ".").strip())
        if new_weight <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введи положительное число, например: 250")
        return

    old_weight = meal["weight_grams"] or 1  # защита от деления на 0
    ratio = new_weight / old_weight

    meal["weight_grams"] = new_weight
    meal["calories"] = meal["calories"] * ratio
    meal["proteins"] = meal["proteins"] * ratio
    meal["fats"] = meal["fats"] * ratio
    meal["carbs"] = meal["carbs"] * ratio

    pending_meals[user_id] = meal
    await state.clear()

    text = (
        f"🔄 Пересчитано:\n\n"
        f"🍽 <b>{meal['dish_name']}</b>\n"
        f"⚖️ Вес: {meal['weight_grams']:.0f} г\n"
        f"🔥 Калории: <b>{meal['calories']:.0f} ккал</b>\n"
        f"🥩 Белки: {meal['proteins']:.1f} г\n"
        f"🧈 Жиры: {meal['fats']:.1f} г\n"
        f"🍞 Углеводы: {meal['carbs']:.1f} г"
    )
    await message.answer(text, reply_markup=kb.confirm_meal_keyboard())


@dp.callback_query(F.data == "diary_today")
async def cb_diary_today(callback: CallbackQuery):
    await callback.answer()
    await send_daily_summary(callback.from_user.id, callback.message.chat.id)


@dp.callback_query(F.data == "undo_last")
async def cb_undo_last(callback: CallbackQuery):
    user_id = callback.from_user.id
    meal_id = db.get_last_meal_id(user_id)
    if not meal_id:
        await callback.answer("Нет записей для удаления.", show_alert=True)
        return
    db.delete_meal(meal_id, user_id)
    await callback.message.edit_text(
        "🗑 Последняя запись удалена.", reply_markup=kb.back_to_menu_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data == "set_goal")
async def cb_set_goal(callback: CallbackQuery, state: FSMContext):
    await state.set_state(SetGoal.waiting_for_goal)
    await callback.message.answer("🎯 Введи новую дневную цель по калориям (например: 2200):")
    await callback.answer()


@dp.message(SetGoal.waiting_for_goal)
async def process_set_goal(message: Message, state: FSMContext):
    try:
        goal = int(message.text.strip())
        if goal <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введи целое положительное число, например: 2000")
        return

    db.set_daily_goal(message.from_user.id, goal)
    await state.clear()
    await message.answer(
        f"✅ Дневная цель установлена: <b>{goal} ккал</b>",
        reply_markup=kb.back_to_menu_keyboard(),
    )


@dp.callback_query(F.data == "diary_history")
async def cb_diary_history(callback: CallbackQuery):
    dates = db.get_history_dates(callback.from_user.id, limit=14)
    if not dates:
        await callback.answer("История пуста.", show_alert=True)
        return
    await callback.message.edit_text(
        "📅 Выбери день:", reply_markup=kb.history_dates_keyboard(dates)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("show_date:"))
async def cb_show_date(callback: CallbackQuery):
    date_str = callback.data.split(":", 1)[1]
    await callback.answer()
    await send_daily_summary(callback.from_user.id, callback.message.chat.id, date_str)


@dp.callback_query(F.data == "back_to_menu")
async def cb_back_to_menu(callback: CallbackQuery):
    await callback.message.edit_text("📋 Главное меню:", reply_markup=kb.main_menu_keyboard())
    await callback.answer()


# --------------------------------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------------------------------
async def send_daily_summary(user_id: int, chat_id: int, date_str: str | None = None):
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")

    meals = db.get_meals_for_date(user_id, date_str)
    summary = db.get_daily_summary(user_id, date_str)
    goal = db.get_daily_goal(user_id)

    if not meals:
        await bot.send_message(
            chat_id,
            f"📅 <b>{date_str}</b>\n\nЗаписей пока нет. Пришли фото еды, чтобы начать!",
            reply_markup=kb.back_to_menu_keyboard(),
        )
        return

    lines = [f"📅 <b>Дневник питания — {date_str}</b>\n"]
    for m in meals:
        time_str = datetime.fromisoformat(m["created_at"]).strftime("%H:%M")
        lines.append(f"🕐 {time_str} — {m['dish_name']} ({m['calories']:.0f} ккал)")

    remaining = goal - summary["calories"]
    progress_bar = _progress_bar(summary["calories"], goal)

    lines.append("")
    lines.append(f"{progress_bar}")
    lines.append(
        f"🔥 Итого: <b>{summary['calories']:.0f} / {goal} ккал</b>"
        f" ({'осталось ' + str(int(remaining)) if remaining >= 0 else 'превышение на ' + str(int(-remaining))})"
    )
    lines.append(
        f"🥩 Белки: {summary['proteins']:.1f} г   "
        f"🧈 Жиры: {summary['fats']:.1f} г   "
        f"🍞 Углеводы: {summary['carbs']:.1f} г"
    )

    await bot.send_message(
        chat_id, "\n".join(lines), reply_markup=kb.back_to_menu_keyboard()
    )


def _progress_bar(current: float, goal: int, length: int = 10) -> str:
    if goal <= 0:
        return ""
    ratio = min(current / goal, 1.0)
    filled = int(ratio * length)
    return "▓" * filled + "░" * (length - filled) + f" {ratio*100:.0f}%"


# --------------------------------------------------------------------------
# Точка входа
# --------------------------------------------------------------------------
async def main():
    db.init_db()
    logger.info("База данных инициализирована.")
    logger.info("Бот запускается...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
