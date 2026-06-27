"""
Inline-клавиатуры для бота.
"""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def confirm_meal_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения сохранения распознанного блюда."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Сохранить в дневник", callback_data="save_meal")
    builder.button(text="✏️ Изменить вес/калории", callback_data="edit_meal")
    builder.button(text="❌ Отменить", callback_data="cancel_meal")
    builder.adjust(1)
    return builder.as_markup()


def main_menu_keyboard() -> InlineKeyboardMarkup:
    """Главное меню."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Дневник за сегодня", callback_data="diary_today")
    builder.button(text="📅 История по дням", callback_data="diary_history")
    builder.button(text="🎯 Задать цель по калориям", callback_data="set_goal")
    builder.button(text="↩️ Удалить последнюю запись", callback_data="undo_last")
    builder.adjust(1)
    return builder.as_markup()


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ В меню", callback_data="back_to_menu")
    return builder.as_markup()


def history_dates_keyboard(dates: list[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for d in dates:
        builder.button(text=d, callback_data=f"show_date:{d}")
    builder.button(text="⬅️ В меню", callback_data="back_to_menu")
    builder.adjust(2)
    return builder.as_markup()
