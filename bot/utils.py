"""Helper utilities for dates, formatting, filenames, and image processing."""

from __future__ import annotations

import base64
import html
import io
import mimetypes
import re
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

KHMER_MONTHS = [
    "",
    "មករា",
    "កុម្ភៈ",
    "មីនា",
    "មេសា",
    "ឧសភា",
    "មិថុនា",
    "កក្កដា",
    "សីហា",
    "កញ្ញា",
    "តុលា",
    "វិច្ឆិកា",
    "ធ្នូ",
]

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic"}
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv"}


def format_khmer_date(dt: datetime | None = None) -> str:
    now = dt or datetime.now()
    return f"{now.day} {KHMER_MONTHS[now.month]} {now.year}"


def sanitize_filename(name: str, fallback: str = "report") -> str:
    """Create a safe filesystem filename preserving Latin letters, digits, underscores, hyphens."""
    cleaned = re.sub(r"[^\w\s-]", "", name, flags=re.ASCII).strip()
    cleaned = re.sub(r"[\s]+", "_", cleaned)
    return cleaned[:60] or fallback


def format_score(val: float) -> str:
    """Format score neatly (e.g. 81.0 -> '81.0', 4 -> '4', 3.5 -> '3.5')."""
    if float(val).is_integer():
        return str(int(val))
    return f"{val:.1f}"


def format_score_one_dec(val: float) -> str:
    return f"{val:.1f}"


def rich_text_to_html(text: str) -> str:
    """Safely escape HTML while preserving **bold** markers and harmless chem/math sub/sup tags."""
    if not text:
        return ""
    escaped = html.escape(text, quote=False)
    # Restore safe inline chemical/math formatting tags if the model emitted them
    for tag in ("sub", "sup", "b", "strong", "i", "em", "code"):
        escaped = re.sub(rf"&lt;{tag}&gt;", f"<{tag}>", escaped, flags=re.IGNORECASE)
        escaped = re.sub(rf"&lt;/{tag}&gt;", f"</{tag}>", escaped, flags=re.IGNORECASE)
    # Convert **bold** markdown to <strong>
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    return escaped


def detect_mime_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".png":
        return "image/png"
    if ext == ".webp":
        return "image/webp"
    if ext == ".pdf":
        return "application/pdf"
    mime, _ = mimetypes.guess_type(str(path))
    return mime or "application/octet-stream"


def normalize_image_for_ai(src: Path, dst: Path | None = None, max_side: int = 2000, quality: int = 88) -> Path:
    """Apply EXIF rotation, convert to RGB JPEG, and resize large photos to keep AI uploads fast."""
    target = dst or src.with_suffix(".jpg")
    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")
        w, h = img.size
        longest = max(w, h)
        if longest > max_side:
            scale = max_side / longest
            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        target.parent.mkdir(parents=True, exist_ok=True)
        img.save(target, format="JPEG", quality=quality, optimize=True)
    return target


def image_to_data_uri(path: Path, max_side: int = 900, quality: int = 80) -> str:
    """Create a compact base64 JPEG data URI for embedding inside HTML/PDF appendix grids."""
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        w, h = img.size
        longest = max(w, h)
        if longest > max_side:
            scale = max_side / longest
            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def pdf_to_jpeg_pages(pdf_path: Path, out_dir: Path, prefix: str = "page", dpi: int = 130, max_pages: int = 16) -> list[Path]:
    """Render PDF pages to JPEG thumbnails for the PDF appendix gallery."""
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        from pdf2image import convert_from_path

        pages = convert_from_path(str(pdf_path), dpi=dpi, first_page=1, last_page=max_pages)
        saved: list[Path] = []
        for idx, page in enumerate(pages, start=1):
            out_file = out_dir / f"{prefix}-{idx}.jpg"
            page.convert("RGB").save(out_file, format="JPEG", quality=85)
            saved.append(out_file)
        return saved
    except Exception:
        return []
