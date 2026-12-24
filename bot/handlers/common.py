"""Shared helpers, authorization, and welcome/help/menu handlers."""

from __future__ import annotations

import logging
from typing import Any

from telegram import CallbackQuery, InlineKeyboardMarkup, Message, MessageOriginHiddenUser, MessageOriginUser, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from bot.config import Settings
from bot.database import Database
from bot.keyboards import main_menu_keyboard

logger = logging.getLogger(__name__)

WELCOME_TEXT = (
    "សួស្ដីលោកគ្រូ/អ្នកគ្រូ! 👋\n"
    "ខ្ញុំជា **Bot ជំនួយការកែកិច្ចការសិស្ស (AI Grading Assistant)**\n\n"
    "📌 **របៀបប្រើប្រាស់ងាយៗ ៣ ជំហាន៖**\n"
    "1️⃣ បញ្ចូល **អត្រាកំណែ (Rubric / Answer Key)** ជាមុនសិន (រូបភាព, PDF, ឬអត្ថបទ)\n"
    "2️⃣ ពេលចង់កែសិស្ស ចុច **កែកិច្ចការសិស្ស** → រើសអត្រាកំណែដែលបានរក្សាទុក\n"
    "3️⃣ ផ្ញើ ឬ **Forward** កិច្ចការសិស្សចូល → Bot នឹងផ្ញើ **របាយការណ៍ PDF លម្អិត** ជូនវិញភ្លាម!\n\n"
    "ជ្រើសរើសមុខងារខាងក្រោម៖"
)

HELP_TEXT = (
    "❓ **ជំនួយ និងរបៀបប្រើប្រាស់**\n\n"
    "**ពាក្យបញ្ជា (Commands):**\n"
    "• `/start` — បើកម៉ឺនុយដើម\n"
    "• `/rubric` — បញ្ចូលអត្រាកំណែថ្មី\n"
    "• `/grade` — ចាប់ផ្ដើមកែកិច្ចការសិស្ស\n"
    "• `/list` — មើល/គ្រប់គ្រងអត្រាកំណែដែលបានរក្សាទុក\n"
    "• `/history` — មើលប្រវត្តិរបាយការណ៍ដែលបានកែ\n"
    "• `/cancel` — បោះបង់ប្រតិបត្តិការបច្ចុប្បន្ន\n\n"
    "**គន្លឹះ (Tips):**\n"
    "• អ្នកអាចផ្ញើរូបភាពច្រើនសន្លឹក (Album) ឬ **Forward** ពីសិស្សផ្ទាល់បាន — Bot នឹងរៀបលំដាប់ទំព័រអានដោយស្វ័យប្រវត្តិ។\n"
    "• ប្រសិនបើអ្នក Forward ពីគណនីសិស្ស Bot នឹងព្យាយាមចាប់យកឈ្មោះសិស្សដោយស្វ័យប្រវត្តិ។\n"
    "• Bot គាំទ្ររូបភាព JPG/PNG, PDF, និងអត្ថបទ TXT។"
)


def get_settings(context: ContextTypes.DEFAULT_TYPE) -> Settings:
    return context.bot_data["settings"]


def get_db(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.bot_data["db"]


def is_authorized(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    settings = get_settings(context)
    if not settings.allowed_user_ids:
        return True
    user = update.effective_user
    return bool(user and user.id in settings.allowed_user_ids)


async def ensure_authorized(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if is_authorized(update, context):
        return True
    user_id = update.effective_user.id if update.effective_user else "unknown"
    text = f"⛔ គណនីរបស់អ្នក (ID: `{user_id}`) មិនទាន់មានសិទ្ធិប្រើ Bot នេះទេ។"
    if update.callback_query:
        await update.callback_query.answer("គ្មានសិទ្ធិប្រើប្រាស់", show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(text, parse_mode="Markdown")
    return False


def extract_forwarded_student_name(message: Message) -> str:
    """Attempt to extract student name from Telegram forward_origin metadata."""
    origin: Any = getattr(message, "forward_origin", None)
    if origin is None:
        return ""
    if isinstance(origin, MessageOriginUser) and origin.sender_user:
        return origin.sender_user.full_name.strip()
    if isinstance(origin, MessageOriginHiddenUser) and origin.sender_user_name:
        return origin.sender_user_name.strip()
    return ""


async def safe_edit_or_reply(
    query: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str | None = None,
) -> None:
    """Edit message text if possible; fall back to sending a new reply if attached to media/PDF."""
    try:
        await query.edit_message_text(
            text=text,
            parse_mode=parse_mode,
            reply_markup=reply_markup,
        )
    except BadRequest as exc:
        err_msg = str(exc)
        if "There is no text in the message to edit" in err_msg:
            if query.message:
                await query.message.reply_text(
                    text=text,
                    parse_mode=parse_mode,
                    reply_markup=reply_markup,
                )
        elif "Message is not modified" not in err_msg:
            raise


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    context.user_data.clear()
    await update.effective_message.reply_text(
        WELCOME_TEXT,
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await update.effective_message.reply_text(
        HELP_TEXT,
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    context.user_data.clear()
    await update.effective_message.reply_text(
        "↩️ បានបោះបង់ប្រតិបត្តិការ។ ត្រឡប់ទៅម៉ឺនុយដើម៖",
        reply_markup=main_menu_keyboard(),
    )


async def cb_home(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()
    context.user_data.clear()
    await safe_edit_or_reply(
        query,
        WELCOME_TEXT,
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def cb_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()
    await safe_edit_or_reply(
        query,
        HELP_TEXT,
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def cb_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer("បានបោះបង់")
    context.user_data.clear()
    await safe_edit_or_reply(
        query,
        "↩️ បានបោះបង់ប្រតិបត្តិការ។ ត្រឡប់ទៅម៉ឺនុយដើម៖",
        reply_markup=main_menu_keyboard(),
    )


async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await _send_history(update, context, edit=False)


async def cb_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await update.callback_query.answer()
    await _send_history(update, context, edit=True)


async def _send_history(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool) -> None:
    db = get_db(context)
    teacher_id = update.effective_user.id
    rows = db.list_history(teacher_id, limit=10)
    if not rows:
        text = "📊 មិនទាន់មានប្រវត្តិកែកិច្ចការសិស្សនៅឡើយទេ។"
    else:
        lines = ["📊 **ប្រវត្តិកែកិច្ចការថ្មីៗ (១០ ចុងក្រោយ)៖**\n"]
        for i, h in enumerate(rows, start=1):
            lines.append(
                f"{i}. **{h.student_name}** — {h.earned_score:.1f}/{h.max_score:.0f} "
                f"({h.percentage:.1f}%, និទ្ទេស {h.grade_letter}) · `{h.created_at[:10]}`"
            )
        text = "\n".join(lines)

    if edit and update.callback_query:
        await safe_edit_or_reply(
            update.callback_query,
            text,
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode="Markdown", reply_markup=main_menu_keyboard()
        )
