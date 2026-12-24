"""Gemini multimodal grading engine turning rubric + student work into GradingReport JSON."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from google import genai
from google.genai import errors, types

from bot.database import RubricFileRecord, RubricRecord
from bot.schemas import GradingReport, RubricSummary
from bot.utils import detect_mime_type, format_khmer_date

logger = logging.getLogger(__name__)

RUBRIC_ANALYSIS_PROMPT = """អ្នកជាជំនួយការគ្រូបង្រៀននៅកម្ពុជា។
សូមអានឯកសារអត្រាកំណែ (rubric / answer key) ដែលភ្ជាប់មកជាមួយ ហើយស្រង់ព័ត៌មានសង្ខេបជាភាសាខ្មែរ៖
1. suggested_title: ចំណងជើងខ្លីៗងាយចាំសម្រាប់អត្រាកំណែនេះ (ឧ. «ប្រឡងឆមាស គីមីវិទ្យា ថ្នាក់ទី១២»)
2. subject_label: មុខវិជ្ជាជាខ្មែរ និងអង់គ្លេស (ឧ. «គីមីវិទ្យា (Chemistry)», «គណិតវិទ្យា (Mathematics)»)
3. total_points: ពិន្ទុសរុបបើមានបញ្ជាក់ (បើមិនមានទេ ដាក់ 0)
4. summary_text: សេចក្ដីសង្ខេប ២-៣ បន្ទាត់ពីចំនួនលំហាត់ និងខ្លឹមសារសំខាន់ៗនៃអត្រាកំណែ។
ឆ្លើយតបជា JSON តាម schema ប៉ុណ្ណោះ។"""

GRADING_SYSTEM_PROMPT = """អ្នកជាគ្រូបង្រៀន និងអ្នកកែកិច្ចការជំនាញជាន់ខ្ពស់នៅកម្ពុជា។
ភារកិច្ចរបស់អ្នកគឺកែកិច្ចការសិស្សឱ្យបានលម្អិត យុត្តិធម៌ ត្រឹមត្រូវតាមវិទ្យាសាស្ត្រ និងផ្ដល់មតិយោបល់ស្ថាបនាជាភាសាខ្មែរដែលងាយយល់ និងលើកទឹកចិត្តសិស្ស។

គោលការណ៍សំខាន់ៗ៖
1. **ប្រើអត្រាកំណែ (Official Rubric) ជាមូលដ្ឋានចម្បង**៖
   - គោរពតាមពិន្ទុពេញ និងលក្ខខណ្ឌកាត់ពិន្ទុក្នុងអត្រាកំណែយ៉ាងតឹងរ៉ឹង។
   - ប្រសិនបើអត្រាកំណែមិនមានបញ្ជាក់ទម្ងន់ពិន្ទុសម្រាប់ផ្នែកណាមួយទេ សូមប៉ាន់ស្មានសមាមាត្រតាមស្តង់ដារកម្មវិធីសិក្សា ហើយបញ្ជាក់ច្បាស់ក្នុង `rubric_note`។
2. **រៀបលំដាប់ទំព័រអានកិច្ចការសិស្ស (`appendix_order`)**៖
   - ពិនិត្យមើលរូបភាពកិច្ចការសិស្សទាំងអស់ (អាចមកខុសលំដាប់) ហើយរៀបលំដាប់អានពិតប្រាកដពីលំហាត់ដើមដល់ចុងក្រោយ។
   - ប្រើឈ្មោះឯកសារ (`filename`) ឱ្យដូចបេះបិទទៅនឹងឈ្មោះដែលបានផ្ដល់ឱ្យ (ឧ. `photo-1.jpg`)។
3. **ពិនិត្យលម្អិតគ្រប់ចំណុច**៖
   - ពិនិត្យភាពត្រឹមត្រូវនៃគោលគំនិត, ជំហានដោះស្រាយ, ការតុល្យការសមីការ, ខ្នាត, ការបង្គត់លេខ, និមិត្តសញ្ញា និងអក្ខរាវិរុទ្ធខ្មែរ។
   - ដាក់ `status_kind`:
     - `"correct"` បើត្រូវពេញលេញ 100% (`earned_score == max_score`)
     - `"minor"` បើកំហុសតិចតួច (អក្ខរាវិរុទ្ធ, និមិត្តសញ្ញា, ខ្នាត, បង្គត់លេខ)
     - `"major"` បើកំហុសគោលគំនិត ឬគណនាខុសធំ
     - `"incomplete"` បើសិស្សមិនទាន់សរសេរចប់ ឬទុកទទេ
   - ដាក់ `status_label` ខ្លីៗជាខ្មែរ ដូចជា «ត្រឹមត្រូវ», «កែតិចតួច», «បង្គត់ខុស», «មិនទាន់ចប់», «កំហុសគំនិត», «កំហុសសំខាន់», «មិនស្របម៉ូល»។
4. **មតិយោបល់ស្ថាបនា & ដំណោះស្រាយគំរូ**៖
   - សរសេរជាភាសាខ្មែរច្បាស់លាស់ ទន់ភ្លន់ លើកទឹកចិត្តសិស្ស។
   - សម្រាប់សំណួរដែលខុសធំ ឬមិនទាន់ចប់ សូមបន្ថែម `model_solution` បង្ហាញដំណោះស្រាយត្រឹមត្រូវជាជំហានៗ។
   - បើមានការប្រៀបធៀបសំខាន់ (ឧ. ប្រភេទប្រតិកម្ម ឬរូបមន្ត ២ ផ្ទុយគ្នា) អាចប្រើ `comparison_table`។
   - ប្រើ **អក្សរដិត** (`**text**`) សម្រាប់ពាក្យគន្លឹះ និងអាចប្រើ `<sub>`, `<sup>` សម្រាប់រូបមន្តគីមី/គណិត (ឧ. H<sub>2</sub>SO<sub>4</sub>, 10<sup>−2</sup>)។
5. **ផ្ទៀងផ្ទាត់ពិន្ទុ និងភាពស្មោះត្រង់**៖
   - បើរូបភាពស្រអាប់ ឬពិបាកអានផ្នែកណាមួយ សូមសម្គាល់ច្បាស់ក្នុងចំណាំដើម្បីឱ្យគ្រូផ្ទៀងផ្ទាត់ កុំទស្សន៍ទាយខុស។
   - បញ្ចប់ដោយចំណុចខ្លាំង, ចំណុចអាទិភាពត្រូវកែលម្អ (`high`/`medium`/`low`), តារាងកំហុសនិមិត្តសញ្ញា និងអក្ខរាវិរុទ្ធ (`notation_fixes`), ផែនការសិក្សា ៤ ជំហាន (`study_plan`), និងសារលើកទឹកចិត្ត (`encouragement_message`)។
   - ត្រូវតែឆ្លើយតបជា JSON ស្របតាម schema ប៉ុណ្ណោះ។"""


class GeminiGrader:
    """Wrapper around google-genai for rubric analysis and multimodal student grading."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.8-flash",
        fallback_models: tuple[str, ...] = ("gemini-2.5-flash", "gemini-3.5-flash-lite"),
    ) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is missing. Please configure it in .env.")
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.fallback_models = fallback_models

    def _file_to_part(self, path: Path, mime_type: str | None = None) -> types.Part:
        mime = mime_type or detect_mime_type(path)
        return types.Part.from_bytes(data=path.read_bytes(), mime_type=mime)

    def _generate_with_retry(
        self,
        contents: list[object],
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse:
        """Call Gemini with automatic retries on 503/429 spikes and model fallback."""
        candidates = list(dict.fromkeys([self.model, *self.fallback_models]))
        last_error: Exception | None = None

        for model_name in candidates:
            for attempt in range(3):
                try:
                    return self.client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=config,
                    )
                except (errors.ServerError, errors.ClientError) as exc:
                    last_error = exc
                    status_code = getattr(exc, "code", None)
                    if status_code == 404:
                        logger.warning("Model=%s not found (404). Skipping to next model...", model_name)
                        break
                    if status_code in (429, 500, 502, 503, 504):
                        wait_s = 2 ** attempt
                        logger.warning(
                            "Gemini model=%s returned %s (attempt %d/3). Retrying in %ds...",
                            model_name,
                            status_code,
                            attempt + 1,
                            wait_s,
                        )
                        time.sleep(wait_s)
                        continue
                    raise

            logger.warning("Switching from overloaded model=%s to fallback model...", model_name)

        raise RuntimeError(
            "All configured Gemini models are temporarily unavailable due to high demand."
        ) from last_error

    def analyze_rubric(
        self,
        rubric_files: list[RubricFileRecord],
        text_content: str = "",
    ) -> RubricSummary:
        """Analyze newly uploaded rubric files to suggest title, subject, total points, and summary."""
        contents: list[object] = [RUBRIC_ANALYSIS_PROMPT]
        if text_content.strip():
            contents.append(f"\n[អត្ថបទអត្រាកំណែ]\n{text_content.strip()}")

        for rf in rubric_files:
            path = Path(rf.file_path)
            if not path.exists():
                continue
            if rf.file_type == "text":
                contents.append(
                    f"\n[ឯកសារអត្ថបទ: {rf.original_name}]\n"
                    f"{path.read_text(encoding='utf-8', errors='replace')}"
                )
            else:
                contents.append(f"\n[ឯកសារអត្រាកំណែ: {rf.original_name}]")
                contents.append(self._file_to_part(path, rf.mime_type))

        response = self._generate_with_retry(
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=RubricSummary,
                temperature=0.2,
            ),
        )
        return RubricSummary.model_validate_json(response.text)

    def grade_submission(
        self,
        rubric: RubricRecord,
        rubric_files: list[RubricFileRecord],
        student_files: list[tuple[str, Path]],
        student_name_hint: str = "",
        teacher_name: str = "គ្រូបង្រៀន / អ្នកកែ",
        teacher_note: str = "",
    ) -> GradingReport:
        """Grade student work against a saved rubric and return a validated GradingReport."""
        contents: list[object] = [
            "=== ផ្នែកទី ១៖ អត្រាកំណែ (OFFICIAL RUBRIC / ANSWER KEY) ===",
            f"ឈ្មោះអត្រាកំណែ៖ {rubric.title}",
        ]
        if rubric.subject:
            contents.append(f"មុខវិជ្ជា៖ {rubric.subject}")
        if rubric.total_points > 0:
            contents.append(f"ពិន្ទុសរុបគោលដៅ៖ {rubric.total_points}")
        if rubric.text_content.strip():
            contents.append(f"\n[អត្ថបទអត្រាកំណែ]\n{rubric.text_content.strip()}")

        for rf in rubric_files:
            path = Path(rf.file_path)
            if not path.exists():
                continue
            if rf.file_type == "text":
                contents.append(
                    f"\n[ឯកសារអត្រាកំណែ {rf.original_name}]\n"
                    f"{path.read_text(encoding='utf-8', errors='replace')}"
                )
            else:
                contents.append(f"\n[ឯកសារអត្រាកំណែ: {rf.original_name}]")
                contents.append(self._file_to_part(path, rf.mime_type))

        contents.append("\n=== ផ្នែកទី ២៖ កិច្ចការសិស្ស (STUDENT SUBMISSION) ===")
        if student_name_hint.strip():
            contents.append(f"ឈ្មោះសិស្ស (ផ្ដល់ដោយគ្រូ/Telegram)៖ {student_name_hint.strip()}")
        else:
            contents.append("ឈ្មោះសិស្ស៖ សូមអានពីលើសន្លឹកកិច្ចការ (បើមិនឃើញ ដាក់ 'សិស្សមិនបញ្ចេញឈ្មោះ')")

        if teacher_note.strip():
            contents.append(f"ចំណាំបន្ថែមពីគ្រូ៖ {teacher_note.strip()}")

        contents.append(f"ចំនួនឯកសារកិច្ចការសិស្សសរុប៖ {len(student_files)}")
        for label_name, path in student_files:
            contents.append(f"\n[កិច្ចការសិស្ស filename=\"{label_name}\"]")
            contents.append(self._file_to_part(path))

        contents.append(
            "\nសូមកែកិច្ចការសិស្សខាងលើដោយផ្អែកលើអត្រាកំណែឱ្យបានលម្អិត ហើយបង្កើតរបាយការណ៍ JSON ពេញលេញ។ "
            "ត្រូវប្រាកដថា appendix_order មានគ្រប់ filename ទាំងអស់តាមលំដាប់អានពិតប្រាកដ។"
        )

        logger.info(
            "Calling Gemini model=%s with %d rubric files and %d student files",
            self.model,
            len(rubric_files),
            len(student_files),
        )
        response = self._generate_with_retry(
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=GRADING_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=GradingReport,
                temperature=0.25,
            ),
        )

        report = GradingReport.model_validate_json(response.text)

        # Normalize metadata & math consistency
        if student_name_hint.strip() and (
            not report.student_name.strip() or report.student_name == "សិស្សមិនបញ្ចេញឈ្មោះ"
        ):
            report.student_name = student_name_hint.strip()
        if not report.date_khmer.strip():
            report.date_khmer = format_khmer_date()
        report.teacher_name = teacher_name
        report.rubric_title = rubric.title
        if not report.rubric_note.strip():
            report.rubric_note = f"កែពិន្ទុផ្អែកលើអត្រាកំណែ «{rubric.title}» ដែលគ្រូបានបញ្ចូលក្នុង Bot។"
        report.reconcile_totals()
        return report
