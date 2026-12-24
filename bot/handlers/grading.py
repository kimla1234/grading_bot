"""Handlers for selecting a rubric, collecting/forwarding student work, grading, and sending PDF."""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from pathlib import Path

from telegram import Update
from telegram.ext import ContextTypes

from bot.grader import GeminiGrader
from bot.handlers.common import (
    ensure_authorized,
    extract_forwarded_student_name,
    get_db,
    get_settings,
    safe_edit_or_reply,
)
from bot.handlers.rubric import _show_rubrics
from bot.keyboards import main_menu_keyboard, post_grade_keyboard, student_collect_keyboard
from bot.pdf_renderer import ReportPDFRenderer
from bot.utils import (
    IMAGE_EXTENSIONS,
    PDF_EXTENSIONS,
    normalize_image_for_ai,
    pdf_to_jpeg_pages,
    sanitize_filename,
)

logger = logging.getLogger(__name__)


def _init_grade_session(context: ContextTypes.DEFAULT_TYPE, rubric_id: int) -> dict:
    settings = get_settings(context)
    session_id = uuid.uuid4().hex[:10]
    work_dir = settings.submissions_dir / f"sub_{session_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    session = {
        "session_id": session_id,
        "rubric_id": rubric_id,
        "work_dir": str(work_dir),
        "files": [],  # list of dict: {label, path, is_pdf}
        "gallery_images": {},  # filename -> str path (includes rendered PDF page thumbnails)
        "student_name": "",
        "teacher_note": "",
    }
    context.user_data["mode"] = "grade_collect"
    context.user_data["grade_session"] = session
    return session


def _collect_prompt_text(rubric_title: str, session: dict) -> str:
    count = len(session["files"])
    student_line = (
        f"👤 ឈ្មោះសិស្ស៖ **{session['student_name']}**\n"
        if session["student_name"]
        else "👤 ឈ្មោះសិស្ស៖ *(ស្វ័យប្រវត្តិពីក្រដាស/Forward ឬចុចប៊ូតុងបញ្ចូល)*\n"
    )
    return (
        f"📝 **កែកិច្ចការសិស្ស**\n"
        f"📚 អត្រាកំណែ៖ **{rubric_title}**\n"
        f"{student_line}"
        f"📎 កិច្ចការទទួលបាន៖ **{count} ឯកសារ**\n\n"
        "👉 សូមផ្ញើ ឬ **Forward** រូបភាព/PDF កិច្ចការសិស្សចូលមកទីនេះ!\n"
        "ពេលគ្រប់ទំព័រហើយ ចុច **🚀 ចាប់ផ្ដើមកែឥឡូវនេះ**"
    )


async def _schedule_student_status(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    media_group_id: str | None,
) -> None:
    settings = get_settings(context)
    session = context.user_data.get("grade_session")
    if not session:
        return

    if media_group_id:
        pending_key = f"grade_mg_{media_group_id}"
        if context.user_data.get(pending_key):
            return
        context.user_data[pending_key] = True
        await asyncio.sleep(settings.album_group_delay)
        context.user_data.pop(pending_key, None)

    session = context.user_data.get("grade_session")
    if not session or context.user_data.get("mode") != "grade_collect":
        return

    rubric = get_db(context).get_rubric(session["rubric_id"], update.effective_user.id)
    title = rubric.title if rubric else "អត្រាកំណែ"
    await update.effective_message.reply_text(
        _collect_prompt_text(title, session),
        parse_mode="Markdown",
        reply_markup=student_collect_keyboard(len(session["files"]), session["student_name"]),
    )


async def cmd_grade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await _show_rubrics(update, context, mode="grade", edit=False)


async def cb_grade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    await update.callback_query.answer()
    await _show_rubrics(update, context, mode="grade", edit=True)


async def cb_grade_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()
    rubric_id = int(query.data.split(":")[1])
    db = get_db(context)
    rubric = db.get_rubric(rubric_id, update.effective_user.id)
    if not rubric:
        await safe_edit_or_reply(query, "⚠️ រកមិនឃើញអត្រាកំណែនេះទេ។", reply_markup=main_menu_keyboard())
        return
    session = _init_grade_session(context, rubric.id)
    await safe_edit_or_reply(
        query,
        _collect_prompt_text(rubric.title, session),
        parse_mode="Markdown",
        reply_markup=student_collect_keyboard(0, ""),
    )


async def handle_student_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Receive student photos/PDFs (including forwarded albums) and optional text notes."""
    msg = update.effective_message
    session = context.user_data.get("grade_session")
    if not session:
        return
    settings = get_settings(context)
    work_dir = Path(session["work_dir"])
    work_dir.mkdir(parents=True, exist_ok=True)

    # Auto-detect student name from forwarded Telegram message if not set yet
    if not session["student_name"]:
        fwd_name = extract_forwarded_student_name(msg)
        if fwd_name:
            session["student_name"] = fwd_name

    if msg.photo:
        idx = len(session["files"]) + 1
        label = f"photo-{idx}.jpg"
        raw_path = work_dir / f"raw-{idx}.jpg"
        norm_path = work_dir / label
        tg_file = await msg.photo[-1].get_file()
        await tg_file.download_to_drive(str(raw_path))
        await asyncio.to_thread(normalize_image_for_ai, raw_path, norm_path)
        if raw_path != norm_path:
            raw_path.unlink(missing_ok=True)
        session["files"].append({"label": label, "path": str(norm_path), "is_pdf": False})
        session["gallery_images"][label] = str(norm_path)
        if msg.caption and msg.caption.strip():
            session["teacher_note"] = (session["teacher_note"] + "\n" + msg.caption.strip()).strip()
        await _schedule_student_status(update, context, msg.media_group_id)
        return

    if msg.document:
        doc = msg.document
        max_bytes = settings.max_file_mb * 1024 * 1024
        if doc.file_size and doc.file_size > max_bytes:
            await msg.reply_text(f"⚠️ ឯកសារធំពេក (លើសពី {settings.max_file_mb} MB)។")
            return
        orig_name = doc.file_name or f"file-{len(session['files']) + 1}"
        ext = Path(orig_name).suffix.lower()
        idx = len(session["files"]) + 1
        tg_file = await doc.get_file()

        if ext in IMAGE_EXTENSIONS:
            label = f"photo-{idx}.jpg"
            raw_path = work_dir / f"raw-{idx}{ext}"
            norm_path = work_dir / label
            await tg_file.download_to_drive(str(raw_path))
            await asyncio.to_thread(normalize_image_for_ai, raw_path, norm_path)
            if raw_path != norm_path:
                raw_path.unlink(missing_ok=True)
            session["files"].append({"label": label, "path": str(norm_path), "is_pdf": False})
            session["gallery_images"][label] = str(norm_path)
        elif ext in PDF_EXTENSIONS:
            label = f"student-{idx}.pdf"
            save_path = work_dir / label
            await tg_file.download_to_drive(str(save_path))
            session["files"].append({"label": label, "path": str(save_path), "is_pdf": True})
            thumbs = await asyncio.to_thread(
                pdf_to_jpeg_pages, save_path, work_dir / f"pdf_{idx}_pages", f"p{idx}"
            )
            for thumb in thumbs:
                session["gallery_images"][thumb.name] = str(thumb)
        else:
            await msg.reply_text("⚠️ សូមផ្ញើជារូបភាព (JPG/PNG) ឬ PDF សម្រាប់កិច្ចការសិស្ស។")
            return

        if msg.caption and msg.caption.strip():
            session["teacher_note"] = (session["teacher_note"] + "\n" + msg.caption.strip()).strip()
        await _schedule_student_status(update, context, msg.media_group_id)
        return

    if msg.text and msg.text.strip():
        # If teacher hasn't sent a name yet and sends a short text before files, treat as student name
        txt = msg.text.strip()
        if not session["student_name"] and len(txt) <= 60 and "\n" not in txt:
            session["student_name"] = txt
        else:
            session["teacher_note"] = (session["teacher_note"] + "\n" + txt).strip()
        rubric = get_db(context).get_rubric(session["rubric_id"], update.effective_user.id)
        title = rubric.title if rubric else "អត្រាកំណែ"
        await msg.reply_text(
            _collect_prompt_text(title, session),
            parse_mode="Markdown",
            reply_markup=student_collect_keyboard(len(session["files"]), session["student_name"]),
        )


async def cb_grade_set_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()
    if not context.user_data.get("grade_session"):
        await safe_edit_or_reply(query, "⚠️ មិនមានកិច្ចការកំពុងរៀបចំទេ។", reply_markup=main_menu_keyboard())
        return
    context.user_data["mode"] = "grade_name"
    await safe_edit_or_reply(
        query,
        "👤 សូមវាយ **ឈ្មោះសិស្ស** ផ្ញើមកទីនេះ (ឧ. `Eoum Sorphea` ឬ `សុខ ដារ៉ា`)៖",
        parse_mode="Markdown",
    )


async def handle_grade_name_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = context.user_data.get("grade_session")
    if not session:
        context.user_data.clear()
        return
    session["student_name"] = update.effective_message.text.strip()[:80]
    context.user_data["mode"] = "grade_collect"
    rubric = get_db(context).get_rubric(session["rubric_id"], update.effective_user.id)
    title = rubric.title if rubric else "អត្រាកំណែ"
    await update.effective_message.reply_text(
        _collect_prompt_text(title, session),
        parse_mode="Markdown",
        reply_markup=student_collect_keyboard(len(session["files"]), session["student_name"]),
    )


async def cb_grade_clear_files(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer("បានសម្អាតឯកសារ")
    session = context.user_data.get("grade_session")
    if not session:
        await safe_edit_or_reply(query, "ត្រឡប់ទៅម៉ឺនុយដើម៖", reply_markup=main_menu_keyboard())
        return
    rubric_id = session["rubric_id"]
    shutil.rmtree(session["work_dir"], ignore_errors=True)
    new_session = _init_grade_session(context, rubric_id)
    rubric = get_db(context).get_rubric(rubric_id, update.effective_user.id)
    title = rubric.title if rubric else "អត្រាកំណែ"
    await safe_edit_or_reply(
        query,
        _collect_prompt_text(title, new_session),
        parse_mode="Markdown",
        reply_markup=student_collect_keyboard(0, ""),
    )


async def cb_grade_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update, context):
        return
    query = update.callback_query
    await query.answer()

    session = context.user_data.get("grade_session")
    if not session or not session["files"]:
        await safe_edit_or_reply(
            query,
            "⚠️ មិនទាន់មានកិច្ចការសិស្សទេ។ សូមផ្ញើរូបភាព ឬ PDF ជាមុនសិន។",
            reply_markup=main_menu_keyboard(),
        )
        return

    settings = get_settings(context)
    if not settings.gemini_api_key:
        await safe_edit_or_reply(
            query,
            "⛔ មិនទាន់បានកំណត់ `GEMINI_API_KEY` ក្នុង `.env` ទេ។ សូមកំណត់សោ AI ជាមុនសិន។",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
        return

    db = get_db(context)
    rubric = db.get_rubric(session["rubric_id"], update.effective_user.id)
    if not rubric:
        await safe_edit_or_reply(query, "⚠️ រកមិនឃើញអត្រាកំណែដែលបានរើសទេ។", reply_markup=main_menu_keyboard())
        return

    rubric_files = db.get_rubric_files(rubric.id)
    student_files = [(f["label"], Path(f["path"])) for f in session["files"]]
    gallery_paths = {k: Path(v) for k, v in session["gallery_images"].items()}
    student_name_hint = session["student_name"]
    teacher_note = session["teacher_note"]
    work_dir = Path(session["work_dir"])

    status_msg = await query.edit_message_text(
        f"⏳ **កំពុងកែកិច្ចការសិស្សដោយ AI...**\n"
        f"📚 អត្រាកំណែ៖ {rubric.title}\n"
        f"📎 ឯកសារសិស្ស៖ {len(student_files)} ឯកសារ\n\n"
        "*(អាចចំណាយពេលប្រហែល 20–60 វិនាទី អាស្រ័យលើចំនួនទំព័រ)*",
        parse_mode="Markdown",
    )

    try:
        grader = GeminiGrader(settings.gemini_api_key, settings.gemini_model)
        report = await asyncio.to_thread(
            grader.grade_submission,
            rubric,
            rubric_files,
            student_files,
            student_name_hint,
            settings.default_teacher_name,
            teacher_note,
        )

        await status_msg.edit_text(
            "📄 **កែកិច្ចការរួចរាល់!** កំពុងបង្កើតរបាយការណ៍ PDF ស្អាត..."
        )

        safe_student = sanitize_filename(report.student_name, fallback="Student")
        pdf_name = f"{safe_student}_Grading_Report_{uuid.uuid4().hex[:6]}.pdf"
        output_pdf = settings.reports_dir / pdf_name

        renderer = ReportPDFRenderer(settings.templates_dir, engine=settings.pdf_engine)
        await asyncio.to_thread(renderer.render_pdf, report, gallery_paths, output_pdf)

        db.add_grading_history(
            teacher_id=update.effective_user.id,
            rubric_id=rubric.id,
            student_name=report.student_name,
            earned_score=report.total_earned_score,
            max_score=report.total_max_score,
            percentage=report.total_percentage,
            grade_letter=report.grade_letter,
            report_pdf_path=str(output_pdf),
        )

        caption = (
            f"✅ **របាយការណ៍កែពិន្ទុរួចរាល់!**\n\n"
            f"👤 សិស្ស៖ **{report.student_name}**\n"
            f"📚 អត្រាកំណែ៖ {rubric.title}\n"
            f"🏆 ពិន្ទុ៖ **{report.total_earned_score:.1f} / {report.total_max_score:.0f}** "
            f"({report.total_percentage:.1f}%)\n"
            f"🎓 និទ្ទេស៖ **{report.grade_letter} — {report.grade_label_khmer}**\n"
            f"🟢 ត្រូវពេញ៖ {report.kpi_correct}/{report.kpi_total} | "
            f"🟡 កែតិច៖ {report.kpi_minor}/{report.kpi_total} | "
            f"🔴 ខ្វះ/ខុស៖ {report.kpi_major}/{report.kpi_total}"
        )

        with output_pdf.open("rb") as pdf_fp:
            await update.effective_message.reply_document(
                document=pdf_fp,
                filename=f"{safe_student}_Grading_Report.pdf",
                caption=caption,
                parse_mode="Markdown",
                reply_markup=post_grade_keyboard(rubric.id),
            )
        await status_msg.delete()

    except Exception as exc:
        logger.exception("Grading failed: %s", exc)
        await status_msg.edit_text(
            f"❌ **មានបញ្ហាពេលកែកិច្ចការ៖**\n`{str(exc)[:300]}`\n\n"
            "សូមព្យាយាមម្ដងទៀត ឬពិនិត្យ `GEMINI_API_KEY` និងអ៊ីនធឺណិត។",
            parse_mode="Markdown",
            reply_markup=post_grade_keyboard(rubric.id),
        )
    finally:
        # Clean up session temp directory after PDF is rendered and sent
        shutil.rmtree(work_dir, ignore_errors=True)
        context.user_data.clear()
