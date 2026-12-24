"""PDF report renderer supporting Playwright Chromium (best Khmer shaping) and WeasyPrint fallback."""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from bot.schemas import GradingReport
from bot.utils import format_score, format_score_one_dec, image_to_data_uri, rich_text_to_html

logger = logging.getLogger(__name__)


@dataclass
class GalleryItem:
    order_index: int
    filename: str
    caption: str
    data_uri: str


class ReportPDFRenderer:
    """Renders a GradingReport into a print-ready A4 PDF matching the teacher template."""

    def __init__(self, templates_dir: Path, engine: str = "playwright") -> None:
        self.templates_dir = templates_dir
        self.engine = engine.lower().strip()
        self.env = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            autoescape=select_autoescape(["html", "xml"]),
        )
        self.env.globals["rich"] = lambda text: Markup(rich_text_to_html(text or ""))
        self.env.globals["fmt0"] = lambda val: str(int(round(float(val))))
        self.env.globals["fmt1"] = lambda val: format_score_one_dec(float(val))
        self.env.globals["fmt_neat"] = lambda val: format_score(float(val))

    def build_gallery_items(
        self,
        report: GradingReport,
        image_paths: dict[str, Path],
    ) -> list[GalleryItem]:
        """Build ordered base64 image thumbnails for Section 7 (Appendix)."""
        gallery: list[GalleryItem] = []
        used: set[str] = set()

        ordered_meta = sorted(report.appendix_order, key=lambda x: x.order_index)
        for meta in ordered_meta:
            path = image_paths.get(meta.filename)
            if path and path.exists() and meta.filename not in used:
                gallery.append(
                    GalleryItem(
                        order_index=len(gallery) + 1,
                        filename=meta.filename,
                        caption=meta.caption,
                        data_uri=image_to_data_uri(path),
                    )
                )
                used.add(meta.filename)

        # Include any uploaded images that the model omitted from appendix_order
        for fname, path in image_paths.items():
            if fname not in used and path.exists():
                gallery.append(
                    GalleryItem(
                        order_index=len(gallery) + 1,
                        filename=fname,
                        caption="រូបភាពកិច្ចការសិស្ស",
                        data_uri=image_to_data_uri(path),
                    )
                )
                used.add(fname)

        return gallery

    def render_html(self, report: GradingReport, image_paths: dict[str, Path]) -> str:
        gallery_items = self.build_gallery_items(report, image_paths)
        page_count = len(image_paths) or len(gallery_items)
        template = self.env.get_template("report.html")
        return template.render(
            report=report,
            gallery_items=gallery_items,
            page_count=page_count,
        )

    def render_pdf(
        self,
        report: GradingReport,
        image_paths: dict[str, Path],
        output_pdf: Path,
    ) -> Path:
        """Render the HTML report to a PDF file at output_pdf."""
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        html_content = self.render_html(report, image_paths)

        if self.engine == "weasyprint":
            try:
                return self._render_with_weasyprint(html_content, output_pdf)
            except Exception as exc:
                logger.warning("WeasyPrint failed (%s), falling back to Playwright.", exc)
                return self._render_with_playwright(html_content, report, output_pdf)

        try:
            return self._render_with_playwright(html_content, report, output_pdf)
        except Exception as exc:
            logger.warning("Playwright failed (%s), falling back to WeasyPrint.", exc)
            return self._render_with_weasyprint(html_content, output_pdf)

    def _render_with_playwright(
        self,
        html_content: str,
        report: GradingReport,
        output_pdf: Path,
    ) -> Path:
        import html as html_lib

        from playwright.sync_api import sync_playwright

        safe_student = html_lib.escape(report.student_name or "", quote=True)
        safe_subject = html_lib.escape(report.subject_label or "", quote=True)
        header_html = "<div></div>"
        footer_html = (
            "<div style='width:100%; font-family:\"Noto Sans Khmer\",\"Khmer OS Siemreap\",sans-serif; "
            "font-size:6.8pt; color:#94a3b8; padding:0 11mm; display:flex; "
            "justify-content:space-between; border-top:0.5pt solid #e2e8f0; padding-top:3px;'>"
            f"<span>របាយការណ៍កែពិន្ទុ និងមតិយោបល់ — {safe_student} · {safe_subject}</span>"
            "<span>ទំព័រ <span class='pageNumber'></span> / <span class='totalPages'></span></span>"
            "</div>"
        )

        with tempfile.NamedTemporaryFile(suffix=".html", mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(html_content)
            tmp_path = Path(tmp.name)

        try:
            with sync_playwright() as p:
                try:
                    # Use system Google Chrome first (works on macOS 13 where Playwright Chromium isn't supported)
                    browser = p.chromium.launch(channel="chrome")
                except Exception:
                    # Fallback to bundled Chromium (e.g., on Linux/Ubuntu servers)
                    browser = p.chromium.launch()

                page = browser.new_page()
                page.goto(tmp_path.as_uri(), wait_until="load")
                page.evaluate("() => document.fonts.ready")
                page.pdf(
                    path=str(output_pdf),
                    format="A4",
                    print_background=True,
                    display_header_footer=True,
                    header_template=header_html,
                    footer_template=footer_html,
                    margin={"top": "9mm", "bottom": "12mm", "left": "10mm", "right": "10mm"},
                )
                browser.close()
        finally:
            tmp_path.unlink(missing_ok=True)

        return output_pdf

    def _render_with_weasyprint(self, html_content: str, output_pdf: Path) -> Path:
        from weasyprint import HTML

        HTML(string=html_content).write_pdf(str(output_pdf))
        return output_pdf
