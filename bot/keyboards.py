"""Bilingual Khmer + English Telegram inline & reply keyboards."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from bot.database import RubricRecord


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📥 បញ្ចូលអត្រាកំណែថ្មី (Add Rubric)", callback_data="menu:add_rubric")],
            [InlineKeyboardButton("📝 កែកិច្ចការសិស្ស (Grade Student)", callback_data="menu:grade")],
            [
                InlineKeyboardButton("📚 អត្រាកំណែរបស់ខ្ញុំ", callback_data="menu:list_rubrics"),
                InlineKeyboardButton("📊 ប្រវត្តិកែ", callback_data="menu:history"),
            ],
            [InlineKeyboardButton("❓ ជំនួយ / របៀបប្រើ", callback_data="menu:help")],
        ]
    )


def rubric_upload_keyboard(file_count: int, has_text: bool) -> InlineKeyboardMarkup:
    has_data = file_count > 0 or has_text
    rows: list[list[InlineKeyboardButton]] = []
    if has_data:
        rows.append(
            [InlineKeyboardButton("✅ រក្សាទុកអត្រាកំណែ (Save Rubric)", callback_data="rubric:finish")]
        )
    rows.append([InlineKeyboardButton("❌ បោះបង់ (Cancel)", callback_data="action:cancel")])
    return InlineKeyboardMarkup(rows)


def rubric_confirm_title_keyboard(suggested_title: str) -> InlineKeyboardMarkup:
    short_title = suggested_title if len(suggested_title) <= 32 else suggested_title[:29] + "..."
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"✅ ប្រើឈ្មោះ «{short_title}»", callback_data="rubric:use_suggested")],
            [InlineKeyboardButton("❌ បោះបង់ (Cancel)", callback_data="action:cancel")],
        ]
    )


def rubrics_list_keyboard(rubrics: list[RubricRecord], mode: str = "manage") -> InlineKeyboardMarkup:
    """Build inline buttons for either managing rubrics or choosing one for grading."""
    rows: list[list[InlineKeyboardButton]] = []
    for r in rubrics:
        pts = f" ({int(r.total_points)}pt)" if r.total_points > 0 else ""
        label = f"📄 {r.title}{pts}"
        if len(label) > 45:
            label = label[:42] + "..."
        prefix = "grade_pick" if mode == "grade" else "rubric_view"
        rows.append([InlineKeyboardButton(label, callback_data=f"{prefix}:{r.id}")])
    rows.append([InlineKeyboardButton("⬅️ ត្រឡប់ទៅម៉ឺនុយដើម", callback_data="menu:home")])
    return InlineKeyboardMarkup(rows)


def rubric_detail_keyboard(rubric_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📝 ប្រើអត្រាកំណែនេះដើម្បីកែសិស្ស", callback_data=f"grade_pick:{rubric_id}")],
            [InlineKeyboardButton("🗑 លុបអត្រាកំណែនេះ", callback_data=f"rubric_del_confirm:{rubric_id}")],
            [InlineKeyboardButton("⬅️ ត្រឡប់ក្រោយ", callback_data="menu:list_rubrics")],
        ]
    )


def rubric_delete_confirm_keyboard(rubric_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ បាទ/ចាស លុប", callback_data=f"rubric_del:{rubric_id}"),
                InlineKeyboardButton("↩️ អត់ទេ", callback_data=f"rubric_view:{rubric_id}"),
            ]
        ]
    )


def student_collect_keyboard(file_count: int, student_name: str = "") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if file_count > 0:
        rows.append(
            [InlineKeyboardButton("🚀 ចាប់ផ្ដើមកែឥឡូវនេះ (Start Grading)", callback_data="grade:start")]
        )
        name_btn = f"👤 ឈ្មោះសិស្ស៖ {student_name}" if student_name else "👤 បញ្ចូលឈ្មោះសិស្ស (Student Name)"
        rows.append([InlineKeyboardButton(name_btn, callback_data="grade:set_name")])
        rows.append([InlineKeyboardButton("🔄 សម្អាតឯកសារសិស្ស", callback_data="grade:clear_files")])
    rows.append([InlineKeyboardButton("⬅️ ប្ដូរអត្រាកំណែ", callback_data="menu:grade")])
    rows.append([InlineKeyboardButton("❌ បោះបង់ (Cancel)", callback_data="action:cancel")])
    return InlineKeyboardMarkup(rows)


def post_grade_keyboard(rubric_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📝 កែសិស្សបន្ទាប់ (អត្រាកំណែដដែល)", callback_data=f"grade_pick:{rubric_id}")],
            [InlineKeyboardButton("📚 ប្ដូរអត្រាកំណែផ្សេង", callback_data="menu:grade")],
            [InlineKeyboardButton("🏠 ម៉ឺនុយដើម", callback_data="menu:home")],
        ]
    )
