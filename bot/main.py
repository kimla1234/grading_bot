"""Entry point for the Teacher Grading Assistant Telegram Bot."""

from __future__ import annotations

import logging
import sys

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot.config import load_settings
from bot.database import Database
from bot.handlers.common import (
    cb_cancel,
    cb_help,
    cb_history,
    cb_home,
    cmd_cancel,
    cmd_help,
    cmd_history,
    cmd_start,
    ensure_authorized,
)
from bot.handlers.grading import (
    cb_grade_clear_files,
    cb_grade_menu,
    cb_grade_pick,
    cb_grade_set_name,
    cb_grade_start,
    cmd_grade,
    handle_grade_name_text,
    handle_student_input,
)
from bot.handlers.rubric import (
    cb_add_rubric,
    cb_list_rubrics,
    cb_rubric_del,
    cb_rubric_del_confirm,
    cb_rubric_finish,
    cb_rubric_use_suggested,
    cb_rubric_view,
    cmd_list_rubrics,
    cmd_rubric,
    handle_rubric_input,
    handle_rubric_name_text,
)
from bot.keyboards import main_menu_keyboard

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def route_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Route incoming photos, documents, and text messages based on the teacher's active mode."""
    if not await ensure_authorized(update, context):
        return

    mode = context.user_data.get("mode")
    msg = update.effective_message

    if mode == "rubric_upload":
        await handle_rubric_input(update, context)
    elif mode == "rubric_name" and msg.text:
        await handle_rubric_name_text(update, context)
    elif mode == "grade_collect":
        await handle_student_input(update, context)
    elif mode == "grade_name" and msg.text:
        await handle_grade_name_text(update, context)
    else:
        await msg.reply_text(
            "សូមជ្រើសរើសមុខងារជាមុនសិន៖\n"
            "• បញ្ចូល **អត្រាកំណែថ្មី** ឬ\n"
            "• ចុច **កែកិច្ចការសិស្ស** ដើម្បីរើសអត្រាកំណែរួចផ្ញើ/Forward កិច្ចការសិស្ស!",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )


def build_application() -> Application:
    settings = load_settings()
    if not settings.telegram_bot_token:
        logger.error("TELEGRAM_BOT_TOKEN is missing! Copy .env.example to .env and fill in your token.")
        sys.exit(1)

    db = Database(settings.db_path)

    app = Application.builder().token(settings.telegram_bot_token).build()
    app.bot_data["settings"] = settings
    app.bot_data["db"] = db

    # Commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CommandHandler("rubric", cmd_rubric))
    app.add_handler(CommandHandler("grade", cmd_grade))
    app.add_handler(CommandHandler("list", cmd_list_rubrics))
    app.add_handler(CommandHandler("history", cmd_history))

    # Inline button callbacks
    app.add_handler(CallbackQueryHandler(cb_home, pattern=r"^menu:home$"))
    app.add_handler(CallbackQueryHandler(cb_help, pattern=r"^menu:help$"))
    app.add_handler(CallbackQueryHandler(cb_history, pattern=r"^menu:history$"))
    app.add_handler(CallbackQueryHandler(cb_add_rubric, pattern=r"^menu:add_rubric$"))
    app.add_handler(CallbackQueryHandler(cb_list_rubrics, pattern=r"^menu:list_rubrics$"))
    app.add_handler(CallbackQueryHandler(cb_grade_menu, pattern=r"^menu:grade$"))
    app.add_handler(CallbackQueryHandler(cb_cancel, pattern=r"^action:cancel$"))

    # Rubric callbacks
    app.add_handler(CallbackQueryHandler(cb_rubric_finish, pattern=r"^rubric:finish$"))
    app.add_handler(CallbackQueryHandler(cb_rubric_use_suggested, pattern=r"^rubric:use_suggested$"))
    app.add_handler(CallbackQueryHandler(cb_rubric_view, pattern=r"^rubric_view:\d+$"))
    app.add_handler(CallbackQueryHandler(cb_rubric_del_confirm, pattern=r"^rubric_del_confirm:\d+$"))
    app.add_handler(CallbackQueryHandler(cb_rubric_del, pattern=r"^rubric_del:\d+$"))

    # Grading callbacks
    app.add_handler(CallbackQueryHandler(cb_grade_pick, pattern=r"^grade_pick:\d+$"))
    app.add_handler(CallbackQueryHandler(cb_grade_set_name, pattern=r"^grade:set_name$"))
    app.add_handler(CallbackQueryHandler(cb_grade_clear_files, pattern=r"^grade:clear_files$"))
    app.add_handler(CallbackQueryHandler(cb_grade_start, pattern=r"^grade:start$"))

    # All non-command messages (photos, PDFs/documents, forwarded albums, text)
    app.add_handler(
        MessageHandler(
            (filters.PHOTO | filters.Document.ALL | (filters.TEXT & ~filters.COMMAND)),
            route_message,
        )
    )

    return app


def main() -> None:
    app = build_application()
    logger.info("Teacher Grading Telegram Bot is running (polling)...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
