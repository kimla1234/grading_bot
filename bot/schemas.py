"""Pydantic schemas defining the structured grading report JSON."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


StatusKind = Literal["correct", "minor", "major", "incomplete"]
PriorityKind = Literal["high", "medium", "low"]


class SubItemScore(BaseModel):
    """Single row in the Summary Scorecard table (e.g., I. ក)."""

    item_id: str = Field(..., description="Short item code such as 'I. ក', 'II. ខ', 'IV.'")
    topic: str = Field(..., description="Short Khmer topic / question description")
    photo_ref: str = Field(..., description="Photo index or short label where found, e.g. '1' or '2, 6'")
    max_score: float = Field(..., ge=0, description="Maximum possible points for this item")
    earned_score: float = Field(..., ge=0, description="Points earned by the student")
    status_kind: StatusKind = Field(
        ..., description="Status category: correct (100%), minor, major, or incomplete"
    )
    status_label: str = Field(
        ...,
        description="Short Khmer badge label, e.g. 'ត្រឹមត្រូវ', 'កែតិចតួច', 'បង្គត់ខុស', 'មិនទាន់ចប់', 'កំហុសគំនិត', 'កំហុសសំខាន់'",
    )
    short_note: str = Field(..., description="Concise one-line Khmer summary note")


class SectionScoreGroup(BaseModel):
    """Exercise/section group in the scorecard and performance bar chart."""

    section_code: str = Field(..., description="Section code like 'I', 'II', 'III'")
    short_label: str = Field(..., description="Compact bar chart label, e.g. 'I. ទ្រឹស្តី'")
    title: str = Field(..., description="Full Khmer section title, e.g. 'សំណួរទ្រឹស្តី'")
    english_subtitle: str = Field(default="", description="Optional short English subtitle")
    subtotal_label: str = Field(
        ..., description="Subtotal row label, e.g. 'សរុបផ្នែក I — សំណួរទ្រឹស្តី'"
    )
    remark: str = Field(
        default="", description="Short Khmer performance remark, e.g. 'ល្អប្រសើរ', 'ល្អណាស់', 'ល្អ', 'ត្រូវរំលឹកបន្ថែម'"
    )
    show_subtotal: bool = Field(
        default=True, description="Whether to show a subtotal row under this section (false if single item)"
    )
    items: list[SubItemScore] = Field(default_factory=list)

    @property
    def max_score(self) -> float:
        return round(sum(i.max_score for i in self.items), 2)

    @property
    def earned_score(self) -> float:
        return round(sum(i.earned_score for i in self.items), 2)

    @property
    def percentage(self) -> int:
        if self.max_score <= 0:
            return 0
        return round((self.earned_score / self.max_score) * 100)


class ComparisonTable(BaseModel):
    """Optional mini table inside detailed feedback (e.g., reaction comparison)."""

    headers: list[str]
    rows: list[list[str]]


class ModelSolutionBox(BaseModel):
    """Green callout box displaying the correct model answer or solution steps."""

    title: str = Field(..., description="Khmer heading of the solution box")
    lines: list[str] = Field(default_factory=list, description="Ordered lines of the model solution")
    note: str = Field(default="", description="Optional italic verification note at the bottom")


class FeedbackItem(BaseModel):
    """Detailed feedback block for a single sub-question."""

    heading: str = Field(..., description="e.g. 'I. ក (3.5 / 4) — សមាសធាតុអំផូទែ និងអេស្ទែកម្ម'")
    status_kind: StatusKind = Field(default="correct")
    bullets: list[str] = Field(
        default_factory=list,
        description="Khmer feedback bullet points. You may use **bold** markers for key lead-ins.",
    )
    callout_title: str = Field(default="", description="Optional amber/red/green inline note title")
    callout_text: str = Field(default="", description="Optional text under callout_title")
    model_solution: ModelSolutionBox | None = None
    comparison_table: ComparisonTable | None = None
    full_width: bool = Field(
        default=False,
        description="Set true if this item contains a model solution, table, or long explanation",
    )


class DetailedSectionFeedback(BaseModel):
    """Card for one exercise section in Section 3 (Detailed Feedback & Corrections)."""

    section_code: str
    heading: str = Field(..., description="e.g. 'លំហាត់ I — សំណួរទ្រឹស្តី (Theory Questions)'")
    photo_refs: list[str] = Field(default_factory=list, description="e.g. ['photo-1.jpg', 'photo-2.jpg']")
    max_score: float = Field(..., ge=0)
    earned_score: float = Field(..., ge=0)
    items: list[FeedbackItem] = Field(default_factory=list)


class ImprovementPoint(BaseModel):
    """Priority improvement item for Section 4."""

    priority: PriorityKind = Field(default="medium")
    priority_label: str = Field(default="មធ្យម", description="'ខ្ពស់', 'មធ្យម', or 'ទាប'")
    title: str = Field(..., description="Short bold Khmer issue title")
    detail: str = Field(..., description="Concise Khmer explanation")


class NotationFix(BaseModel):
    """Single row in Section 5 (Quick Notation & Spelling Fixes)."""

    location: str = Field(..., description="e.g. 'I. ក' or 'II. ក'")
    student_wrote: str
    correct_form: str
    category: str = Field(..., description="e.g. 'អក្ខរាវិរុទ្ធ', 'និមិត្តសញ្ញា', 'បង្គត់លេខ', 'រូបមន្ត'")


class StudyPlanStep(BaseModel):
    """Single numbered step in Section 6 (Actionable Study Plan)."""

    title: str
    detail: str


class AppendixImageInfo(BaseModel):
    """Ordering and caption metadata for a student submission image."""

    filename: str = Field(..., description="Exact filename provided in the prompt, e.g. 'photo-1.jpg'")
    order_index: int = Field(..., ge=1, description="1-based reading order position")
    caption: str = Field(..., description="Short Khmer caption describing what exercises are on this page")


class ReadingOrderNote(BaseModel):
    """Bullet summarizing a contiguous group of pages in reading order."""

    range_label: str = Field(..., description="e.g. 'photo-1 → photo-2'")
    description: str = Field(..., description="What exercises appear in these pages")


class GradingReport(BaseModel):
    """Complete structured grading report matching the teacher PDF template."""

    report_title: str = Field(
        default="របាយការណ៍កែពិន្ទុ និងមតិយោបល់កែលម្អ",
        description="Main report title in Khmer",
    )
    subject_label: str = Field(
        ..., description="Khmer + English subject label, e.g. 'គីមីវិទ្យា (Chemistry)'"
    )
    student_name: str = Field(..., description="Student name extracted from submission or provided by teacher")
    rubric_title: str = Field(default="", description="Name of the rubric (អត្រាកំណែ) used")
    rubric_note: str = Field(
        ...,
        description="Yellow banner note explaining the rubric / score weighting basis in Khmer",
    )
    date_khmer: str = Field(default="", description="Khmer date string, e.g. '24 ធ្នូ 2026'")
    total_max_score: float = Field(..., ge=0)
    total_earned_score: float = Field(..., ge=0)
    grade_letter: str = Field(..., description="e.g. 'A', 'B', 'C', 'D', 'E', 'F'")
    grade_label_khmer: str = Field(
        ..., description="e.g. 'ល្អប្រសើរ', 'ល្អណាស់', 'ល្អ', 'ល្អបង្គួរ', 'មធ្យម', 'ខ្សោយ'"
    )
    sections: list[SectionScoreGroup] = Field(default_factory=list)
    detailed_feedback: list[DetailedSectionFeedback] = Field(default_factory=list)
    strengths: list[str] = Field(
        default_factory=list,
        description="Bullet points in Khmer; may use **bold** lead-in text",
    )
    improvements: list[ImprovementPoint] = Field(default_factory=list)
    notation_fixes: list[NotationFix] = Field(default_factory=list)
    study_plan: list[StudyPlanStep] = Field(default_factory=list)
    encouragement_message: str = Field(
        ..., description="Warm, encouraging closing paragraph addressed to the student in Khmer"
    )
    appendix_order: list[AppendixImageInfo] = Field(default_factory=list)
    reading_order_notes: list[ReadingOrderNote] = Field(default_factory=list)
    presentation_tip: str = Field(
        default="",
        description="Short Khmer advice to the student about numbering pages/photo clarity",
    )
    teacher_name: str = Field(default="គ្រូបង្រៀន / អ្នកកែ")

    # Computed summary helpers used by PDF renderer
    @property
    def total_percentage(self) -> float:
        if self.total_max_score <= 0:
            return 0.0
        return round((self.total_earned_score / self.total_max_score) * 100, 1)

    @property
    def all_items(self) -> list[SubItemScore]:
        return [item for sec in self.sections for item in sec.items]

    @property
    def kpi_total(self) -> int:
        return len(self.all_items)

    @property
    def kpi_correct(self) -> int:
        return sum(1 for item in self.all_items if item.status_kind == "correct")

    @property
    def kpi_minor(self) -> int:
        return sum(1 for item in self.all_items if item.status_kind == "minor")

    @property
    def kpi_major(self) -> int:
        return sum(1 for item in self.all_items if item.status_kind in ("major", "incomplete"))

    def reconcile_totals(self) -> None:
        """Ensure totals match the sum of scored items so scorecard math is always consistent."""
        items = self.all_items
        if items:
            self.total_max_score = round(sum(i.max_score for i in items), 2)
            self.total_earned_score = round(sum(i.earned_score for i in items), 2)

        for fb in self.detailed_feedback:
            matching = next((s for s in self.sections if s.section_code == fb.section_code), None)
            if matching:
                fb.max_score = matching.max_score
                fb.earned_score = matching.earned_score

        pct = self.total_percentage
        if pct >= 90:
            self.grade_letter, self.grade_label_khmer = "A", "ល្អប្រសើរ"
        elif pct >= 80:
            self.grade_letter, self.grade_label_khmer = "B", "ល្អណាស់"
        elif pct >= 70:
            self.grade_letter, self.grade_label_khmer = "C", "ល្អ"
        elif pct >= 60:
            self.grade_letter, self.grade_label_khmer = "D", "ល្អបង្គួរ"
        elif pct >= 50:
            self.grade_letter, self.grade_label_khmer = "E", "មធ្យម"
        else:
            self.grade_letter, self.grade_label_khmer = "F", "ត្រូវខិតខំបន្ថែម"


class RubricSummary(BaseModel):
    """Lightweight metadata extracted when a teacher uploads a new rubric (អត្រាកំណែ)."""

    suggested_title: str = Field(..., description="Short Khmer/English rubric title")
    subject_label: str = Field(..., description="Detected subject e.g. 'គីមីវិទ្យា (Chemistry)'")
    total_points: float = Field(default=0, ge=0, description="Detected total points (0 if unspecified)")
    summary_text: str = Field(..., description="2-3 line Khmer summary of exercises/sections found")
