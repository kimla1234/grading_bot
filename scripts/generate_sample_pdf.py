"""Smoke tests for Database, Pydantic schemas, HTML escaping, and bot module wiring."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.database import Database
from bot.pdf_renderer import ReportPDFRenderer
from bot.schemas import GradingReport, RubricSummary
from bot.utils import format_khmer_date, rich_text_to_html, sanitize_filename
from scripts.generate_sample_pdf import build_sample_report


def test_database() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "test.db")
        r = db.create_rubric(
            teacher_id=123,
            title="អត្រាកំណែគីមីវិទ្យា ទី១២",
            subject="គីមីវិទ្យា (Chemistry)",
            total_points=100,
            summary="9 លំហាត់",
            text_content="I. ទ្រឹស្តី (14pt)",
        )
        assert r.id > 0
        db.add_rubric_file(r.id, "/tmp/rubric-1.jpg", "rubric-1.jpg", "image", "image/jpeg")

        rubrics = db.list_rubrics(123)
        assert len(rubrics) == 1 and rubrics[0].title == "អត្រាកំណែគីមីវិទ្យា ទី១២"
        assert len(db.get_rubric_files(r.id)) == 1

        h = db.add_grading_history(123, r.id, "Eoum Sorphea", 81.0, 100.0, 81.0, "B", "/tmp/report.pdf")
        assert h.id > 0
        assert len(db.list_history(123)) == 1

        assert db.delete_rubric(r.id, 123) is True
        assert db.list_rubrics(123) == []
        print("OK: database CRUD + cascade delete")


def test_schemas_and_utils() -> None:
    report = build_sample_report()
    report.reconcile_totals()
    assert report.total_max_score == 100
    assert report.total_earned_score == 81.0
    assert report.total_percentage == 81.0
    assert report.grade_letter == "B"
    assert report.kpi_correct == 8
    assert report.kpi_minor == 8
    assert report.kpi_major == 4
    assert report.kpi_total == 20

    # Ensure JSON round-trip works
    raw = report.model_dump_json()
    reloaded = GradingReport.model_validate_json(raw)
    assert reloaded.student_name == "Eoum Sorphea"

    # Ensure RubricSummary schema generates cleanly
    rs = RubricSummary(
        suggested_title="Chemistry Test",
        subject_label="គីមីវិទ្យា (Chemistry)",
        total_points=100,
        summary_text="Test summary",
    )
    assert rs.total_points == 100

    # Verify rich text sanitization escapes scripts but preserves **bold** and <sub>/<sup>
    out = rich_text_to_html("<script>x</script> **CaCl<sub>2</sub>** 10<sup>-2</sup>")
    assert "&lt;script&gt;" in out
    assert "<strong>CaCl<sub>2</sub></strong>" in out
    assert "10<sup>-2</sup>" in out

    assert sanitize_filename("Eoum Sorphea! @2026") == "Eoum_Sorphea_2026"
    assert "2026" in format_khmer_date()
    print("OK: schemas, math reconciliation, KPI counts, and utils")


def test_html_render() -> None:
    report = build_sample_report()
    renderer = ReportPDFRenderer(ROOT / "bot" / "templates")
    html = renderer.render_html(report, {})
    assert "របាយការណ៍កែពិន្ទុ" in html
    assert "81.0" in html
    assert "និទ្ទេស B" in html
    assert "Ca<sub>3</sub>(PO<sub>4</sub>)<sub>2</sub>" in html
    print("OK: HTML template rendering")


if __name__ == "__main__":
    test_database()
    test_schemas_and_utils()
    test_html_render()
    print("ALL SMOKE TESTS PASSED!")
