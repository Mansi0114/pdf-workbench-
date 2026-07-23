import os
from pathlib import Path
import tempfile


class Config:
    BASE_DIR = Path(__file__).resolve().parents[2]
    STORAGE_ROOT = Path(os.getenv("PDF_WORKBENCH_STORAGE_DIR", Path(tempfile.gettempdir()) / "pdf-workbench-storage"))
    UPLOAD_ROOT = STORAGE_ROOT / "uploads"
    OUTPUT_ROOT = STORAGE_ROOT / "outputs"
    DATABASE_PATH = STORAGE_ROOT / "pdf_workbench.sqlite3"

    MAX_CONTENT_LENGTH = 100 * 1024 * 1024
