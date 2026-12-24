"""Configuration loader for the Teacher Grading Telegram Bot."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_int_set(raw: str) -> set[int]:
    result: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned.isdigit():
            result.add(int(cleaned))
    return result


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    gemini_api_key: str
    gemini_model: str
    allowed_user_ids: set[int] = field(default_factory=set)
    default_teacher_name: str = "គ្រូបង្រៀន / អ្នកកែ"
    data_dir: Path = BASE_DIR / "data"
    pdf_engine: str = "playwright"
    max_file_mb: int = 20
    album_group_delay: float = 1.5

    @property
    def db_path(self) -> Path:
        return self.data_dir / "grading_bot.db"

    @property
    def rubrics_dir(self) -> Path:
        return self.data_dir / "rubrics"

    @property
    def submissions_dir(self) -> Path:
        return self.data_dir / "submissions"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def templates_dir(self) -> Path:
        return Path(__file__).resolve().parent / "templates"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.rubrics_dir, self.submissions_dir, self.reports_dir):
            path.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    raw_data_dir = os.getenv("DATA_DIR", "./data")
    data_dir = Path(raw_data_dir)
    if not data_dir.is_absolute():
        data_dir = (BASE_DIR / data_dir).resolve()

    settings = Settings(
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-pro").strip(),
        allowed_user_ids=_parse_int_set(os.getenv("ALLOWED_USER_IDS", "")),
        default_teacher_name=os.getenv("DEFAULT_TEACHER_NAME", "គ្រូបង្រៀន / អ្នកកែ").strip(),
        data_dir=data_dir,
        pdf_engine=os.getenv("PDF_ENGINE", "playwright").strip().lower(),
        max_file_mb=int(os.getenv("MAX_FILE_MB", "20")),
        album_group_delay=float(os.getenv("ALBUM_GROUP_DELAY", "1.5")),
    )
    settings.ensure_dirs()
    return settings
