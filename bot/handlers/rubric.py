"""Handlers for uploading, naming, listing, viewing, and deleting teacher rubrics (អត្រាកំណែ)."""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from pathlib import Path

from telegram import Update
from telegram.ext import ContextTypes

from bot.grader import GeminiGrader
from bot.handlers.common import ensure_authorized, get_db, get_settings
from bot.keyboards import (
    main_menu_keyboard,
    rubric_confirm_title_keyboard,
    rubric_delete_confirm_keyboard,
    rubric_detail_keyboard,
    rubric_upload_keyboard,
    rubrics_list_keyboard,
)
from bot.utils import IMAGE_EXTENSIONS, PDF_EXTENSIONS, TEXT_EXTENSIONS, detect_mime_type, normalize_image_for_ai

logger = logging.getLogger(__name__)


def _init_rubric_draft(context: ContextTypes.DEFAULT_TYPE) -> dict:
    settings = get_settings(context)
    draft_id = uuid.uuid4().hex[:10]
    draft_dir = settings.rubrics_dir / f"draft_{draft_id}"
    draft_dir.mkdir(parents=True, exist_ok=True)
    draft = {
        "draft_dir": str(draft_dir),
        "files": [],  # list of dicts: {file_path, original_name, file_type, mime_type}
        "texts": [],  # list of str
        "suggested_title": "",
        "subject": "",
        "total_points": 0.0,
        "summary": "",
    }
    context.user_data["mode"] = "rubric_upload"
    context.user_data["rubric_draft"] = draft
    return draft


def _draft_prompt_text(draft: dict) -> str:
    fcount = len(draft["files"])
    tcount = len(draft["texts"])
    return (
        "📥 **បញ្ចូលអត្រាកំណែថ្មី (Upload Rubric / Answer Key)**\n\n"
        "សូមផ្ញើ ឬ Forward អត្រាកំណែរបស់លោកគ្រូ/អ្នកគ្រូមកទីនេះ៖\n"
        "• រូបភាព (១ ឬច្រើនសន្លឹក)\n"
        "• ឯកសារ PDF ឬ TXT\n"
        "• ឬសរសេរអត្ថបទអត្រាកំណែផ្ទាល់\n\n"
        f"📦 បច្ចុប្បន្នទទួលបាន៖ **{fcount} ឯកសារ** | **{tcount} សារអត្ថបទ**\n"
        "ពេលផ្ញើរួចរាល់ ចុច **✅ រក្សាទុកអត្រាកំណែ**"
    )


async def _schedule_rubric_status(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    media_group_id: str | None,
) -> None:
    """Debounce Telegram album messages so only one summary message is sent."""
    settings = get_settings(context)
    draft = context.user_data.get("rubric_draft")
    if not draft:
        return

    if media_group_id:
        pending_key = f"rubric_mg_{media_group_id}"
        if context.user_data.get(pending_key):
            return
        context.user_data[pending_key] = True
        await asyncio.sleep(settings.album_group_delay)
        context.user_data.pop(pending_key, None)

    draft = context.user_data.get("rubric_draft")
    if not draft or context.user_data.get("mode") != "rubric_upload":
        return

    await update.effective_message.reply_text(
        _draft_prompt_text(draft),
        parse_mode="Markdown",
        reply_markup=rubric_upload_keyboard(len(draft["files"]), bool(draft["texts"])),
    )


async def cmd_rubric(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    draft = _init_rubric_draft(context)
    await update.effective_message.reply_text(
        _draft_prompt_text(draft),
        parse_mode="Markdown",
        reply_markup=rubric_upload_keyboard(0, False),
    )


async def cb_add_rubric(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await update.callback_query.answer()
    draft = _init_rubric_draft(context)
    await update.callback_query.edit_message_text(
        _draft_prompt_text(draft),
        parse_mode="Markdown",
        reply_markup=rubric_upload_keyboard(0, False),
    )


async def handle_rubric_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Collect photos, PDF/text documents, and plain text for the current rubric draft."""
    msg = update.effective_message
    draft = context.user_data.get("rubric_draft")
    if not draft:
        draft = _init_rubric_draft(context)
    draft_dir = Path(draft["draft_dir"])
    draft_dir.mkdir(parents=True, exist_ok=True)
    settings = get_settings(context)

    if msg.photo:
        idx = len(draft["files"]) + 1
        tg_file = await msg.photo[-1].get_file()
        raw_path = draft_dir / f"rubric-{idx}_raw.jpg"
        norm_path = draft_dir / f"rubric-{idx}.jpg"
        await tg_file.download_to_drive(str(raw_path))
        await asyncio.to_thread(normalize_image_for_ai, raw_path, norm_path)
        if raw_path != norm_path:
            raw_path.unlink(missing_ok=True)
        draft["files"].append(
            {
                "file_path": str(norm_path),
                "original_name": f"rubric-{idx}.jpg",
                "file_type": "image",
                "mime_type": "image/jpeg",
            }
        )
        if msg.caption and msg.caption.strip():
            draft["texts"].append(msg.caption.strip())
        await _schedule_rubric_status(update, context, msg.media_group_id)
        return

    if msg.document:
        doc = msg.document
        max_bytes = settings.max_file_mb * 1024 * 1024
        if doc.file_size and doc.file_size > max_bytes:
            await msg.reply_text(f"⚠️ ឯកសារធំពេក (លើសពី {settings.max_file_mb} MB)។ សូមបង្រួមទំហំឯកសារ។")
            return
        orig_name = doc.file_name or f"rubric-{len(draft['files']) + 1}"
        ext = Path(orig_name).suffix.lower()
        idx = len(draft["files"]) + 1
        local_name = f"rubric-{idx}{ext or '.bin'}"
        save_path = draft_dir / local_name
        tg_file = await doc.get_file()
        await tg_file.download_to_drive(str(save_path))

        if ext in IMAGE_EXTENSIONS:
            norm_path = draft_dir / f"rubric-{idx}.jpg"
            await asyncio.to_thread(normalize_image_for_ai, save_path, norm_path)
            if save_path != norm_path:
                save_path.unlink(missing_ok=True)
            file_path, ftype, mime = norm_path, "image", "image/jpeg"
        elif ext in PDF_EXTENSIONS:
            file_path, ftype, mime = save_path, "pdf", "application/pdf"
        elif ext in TEXT_EXTENSIONS:
            file_path, ftype, mime = save_path, "text", "text/plain"
        else:
            save_path.unlink(missing_ok=True)
            await msg.reply_text("⚠️ ប្រភេទឯកសារនេះមិនទាន់គាំទ្រទេ។ សូមផ្ញើ JPG, PNG, PDF ឬ TXT។")
            return

        draft["files"].append(
            {
                "file_path": str(file_path),
                "original_name": orig_name,
                "file_type": ftype,
                "mime_type": mime or detect_mime_type(file_path),
            }
        )
        if msg.caption and msg.caption.strip():
            draft["texts"].append(msg.caption.strip())
        await _schedule_rubric_status(update, context, msg.media_group_id)
        return

    if msg.text and msg.text.strip():
        draft["texts"].append(msg.text.strip())
        await _schedule_rubric_status(update, context, None)


async def cb_rubric_finish(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()

    draft = context.user_data.get("rubric_draft")
    if not draft or (not draft["files"] and not draft["texts"]):
        await query.edit_message_text(
            "⚠️ មិនទាន់មានទិន្នន័យអត្រាកំណែទេ។ សូមផ្ញើរូបភាព ឯកសារ ឬអត្ថបទជាមុន។",
            reply_markup=rubric_upload_keyboard(0, False),
        )
        return

    status_msg = await query.edit_message_text("⏳ កំពុងវិភាគអត្រាកំណែដោយ AI... សូមរង់ចាំបន្តិច។")
    settings = get_settings(context)

    suggested_title = "អត្រាកំណែថ្មី"
    subject = ""
    total_points = 0.0
    summary = ""

    if settings.gemini_api_key:
        try:
            grader = GeminiGrader(settings.gemini_api_key, settings.gemini_model)
            # Build lightweight objects matching RubricFileRecord interface
            from bot.database import RubricFileRecord

            temp_records = [
                RubricFileRecord(
                    id=i,
                    rubric_id=0,
                    file_path=f["file_path"],
                    original_name=f["original_name"],
                    file_type=f["file_type"],
                    mime_type=f["mime_type"],
                    created_at="",
                )
                for i, f in enumerate(draft["files"], start=1)
            ]
            ai_sum = await asyncio.to_thread(
                grader.analyze_rubric,
                temp_records,
                "\n\n".join(draft["texts"]),
            )
            suggested_title = ai_sum.suggested_title or suggested_title
            subject = ai_sum.subject_label
            total_points = ai_sum.total_points
            summary = ai_sum.summary_text
        except Exception as exc:
            logger.warning("Rubric AI summary failed: %s", exc)

    draft["suggested_title"] = suggested_title
    draft["subject"] = subject
    draft["total_points"] = total_points
    draft["summary"] = summary
    context.user_data["mode"] = "rubric_name"

    pts_line = f"• ពិន្ទុសរុប៖ **{int(total_points) if total_points.is_integer() else total_points}**\n" if total_points > 0 else ""
    subj_line = f"• មុខវិជ្ជា៖ **{subject}**\n" if subject else ""
    sum_line = f"\n📝 {summary}\n" if summary else ""

    await status_msg.edit_text(
        "✅ **បានអានអត្រាកំណែរួចរាល់!**\n\n"
        f"• ឈ្មោះស្នើឡើង៖ **{suggested_title}**\n"
        f"{subj_line}{pts_line}{sum_line}\n"
        "👉 ចុចប៊ូតុងខាងក្រោមដើម្បីប្រើឈ្មោះនេះ ឬ **វាយឈ្មោះផ្ទាល់ខ្លួន** ផ្ញើមក៖",
        parse_mode="Markdown",
        reply_markup=rubric_confirm_title_keyboard(suggested_title),
    )


async def _persist_rubric_draft(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    chosen_title: str,
) -> None:
    draft = context.user_data.get("rubric_draft")
    if not draft:
        return
    db = get_db(context)
    settings = get_settings(context)
    teacher_id = update.effective_user.id

    rubric = db.create_rubric(
        teacher_id=teacher_id,
        title=chosen_title,
        subject=draft.get("subject", ""),
        total_points=float(draft.get("total_points", 0.0)),
        summary=draft.get("summary", ""),
        text_content="\n\n".join(draft.get("texts", [])),
    )

    final_dir = settings.rubrics_dir / f"rubric_{rubric.id}"
    final_dir.mkdir(parents=True, exist_ok=True)
    for f in draft.get("files", []):
        src = Path(f["file_path"])
        if src.exists():
            dst = final_dir / src.name
            shutil.move(str(src), str(dst))
            db.add_rubric_file(
                rubric_id=rubric.id,
                file_path=str(dst),
                original_name=f["original_name"],
                file_type=f["file_type"],
                mime_type=f["mime_type"],
            )

    # Remove empty draft directory
    old_dir = Path(draft["draft_dir"])
    if old_dir.exists() and old_dir != final_dir:
        shutil.rmtree(old_dir, ignore_errors=True)

    context.user_data.clear()

    text = (
        "🎉 **បានរក្សាទុកអត្រាកំណែជោគជ័យ!**\n\n"
        f"📚 ឈ្មោះ៖ **{rubric.title}**\n"
        f"📎 ឯកសារភ្ជាប់៖ **{len(draft.get('files', []))}**\n\n"
        "ឥឡូវលោកគ្រូ/អ្នកគ្រូអាចចុចប៊ូតុងខាងក្រោមដើម្បីចាប់ផ្ដើមកែកិច្ចការសិស្សបានភ្លាម!"
    )
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode="Markdown", reply_markup=rubric_detail_keyboard(rubric.id)
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode="Markdown", reply_markup=rubric_detail_keyboard(rubric.id)
        )


async def cb_rubric_use_suggested(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await update.callback_query.answer("កំពុងរក្សាទុក...")
    draft = context.user_data.get("rubric_draft")
    if not draft:
        await update.callback_query.edit_message_text("⚠️ មិនមានអត្រាកំណែរង់ចាំរក្សាទុកទេ។", reply_markup=main_menu_keyboard())
        return
    await _persist_rubric_draft(update, context, draft.get("suggested_title") or "អត្រាកំណែថ្មី")


async def handle_rubric_name_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    title = update.effective_message.text.strip()
    if len(title) > 120:
        title = title[:120]
    await _persist_rubric_draft(update, context, title)


async def cmd_list_rubrics(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await _show_rubrics(update, context, mode="manage", edit=False)


async def cb_list_rubrics(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await update.callback_query.answer()
    await _show_rubrics(update, context, mode="manage", edit=True)


async def _show_rubrics(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    mode: str,
    edit: bool,
) -> None:
    db = get_db(context)
    rubrics = db.list_rubrics(update.effective_user.id)
    if not rubrics:
        text = "📚 មិនទាន់មានអត្រាកំណែណាមួយទេ។ សូមចុច «បញ្ចូលអត្រាកំណែថ្មី» ជាមុនសិន!"
        kb = main_menu_keyboard()
    elif mode == "grade":
        text = "📝 **ជ្រើសរើសអត្រាកំណែសម្រាប់កែកិច្ចការសិស្ស៖**"
        kb = rubrics_list_keyboard(rubrics, mode="grade")
    else:
        text = "📚 **អត្រាកំណែរបស់អ្នក៖**\nចុចលើអត្រាកំណែណាមួយដើម្បីមើល ប្រើកែ ឬលុប៖"
        kb = rubrics_list_keyboard(rubrics, mode="manage")

    if edit and update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=kb)
    else:
        await update.effective_message.reply_text(text, parse_mode="Markdown", reply_markup=kb)


async def cb_rubric_view(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()
    rubric_id = int(query.data.split(":")[1])
    db = get_db(context)
    rubric = db.get_rubric(rubric_id, update.effective_user.id)
    if not rubric:
        await query.edit_message_text("⚠️ រកមិនឃើញអត្រាកំណែនេះទេ។", reply_markup=main_menu_keyboard())
        return
    files = db.get_rubric_files(rubric.id)
    pts = f"{int(rubric.total_points)}" if rubric.total_points > 0 else "តាមស្តង់ដារ"
    text = (
        f"📚 **{rubric.title}**\n\n"
        f"• មុខវិជ្ជា៖ {rubric.subject or 'មិនបញ្ជាក់'}\n"
        f"• ពិន្ទុពេញ៖ {pts}\n"
        f"• ឯកសារ៖ {len(files)} ឯកសារ\n"
        f"• បញ្ចូលថ្ងៃ៖ `{rubric.created_at[:10]}`\n"
    )
    if rubric.summary:
        text += f"\n📝 {rubric.summary}"
    await query.edit_message_text(
        text, parse_mode="Markdown", reply_markup=rubric_detail_keyboard(rubric.id)
    )


async def cb_rubric_del_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()
    rubric_id = int(query.data.split(":")[1])
    await query.edit_message_text(
        "🗑 តើអ្នកពិតជាចង់លុបអត្រាកំណែនេះមែនទេ? (ឯកសារទាំងអស់នឹងត្រូវលុបដែរ)",
        reply_markup=rubric_delete_confirm_keyboard(rubric_id),
    )


async def cb_rubric_del(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer("បានលុប")
    rubric_id = int(query.data.split(":")[1])
    db = get_db(context)
    settings = get_settings(context)
    deleted = db.delete_rubric(rubric_id, update.effective_user.id)
    if deleted:
        rubric_dir = settings.rubrics_dir / f"rubric_{rubric_id}"
        shutil.rmtree(rubric_dir, ignore_errors=True)
    await _show_rubrics(update, context, mode="manage", edit=True)
