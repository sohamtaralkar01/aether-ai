import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path
from docx import Document as DocxDocument
from pypdf import PdfReader

ALLOWED_EXTENSIONS = {
    "pdf", "txt", "md", "docx", "csv",
    # Code & structured config files
    "py", "js", "ts", "tsx", "jsx", "go", "rs", "java", "c", "cpp", "h",
    "json", "yaml", "yml", "sql", "html", "css", "sh",
}


class ExtractionError(ValueError):
    pass


@dataclass(slots=True)
class ExtractedSegment:
    text: str
    page_number: int | None = None


def sanitize_filename(raw_name: str) -> str:
    base = Path(raw_name or "document.txt").name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", base).strip("._")
    return cleaned[:200] if cleaned else "document.txt"


def validate_upload(filename: str, size_bytes: int, max_mb: int) -> tuple[str, str]:
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower().lstrip(".")
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ExtractionError(f"Unsupported file type '.{ext or 'unknown'}'. Allowed: {allowed}.")
    if size_bytes <= 0:
        raise ExtractionError("Uploaded file is empty.")
    if size_bytes > max_mb * 1024 * 1024:
        raise ExtractionError(f"File exceeds the {max_mb} MB upload limit.")
    return safe_name, ext


def _clean_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_document(file_path: Path, file_type: str) -> list[ExtractedSegment]:
    ext = file_type.lower().lstrip(".")
    segments: list[ExtractedSegment] = []

    if ext == "pdf":
        try:
            reader = PdfReader(str(file_path))
            for index, page in enumerate(reader.pages, start=1):
                raw = page.extract_text() or ""
                cleaned = _clean_text(raw)
                if cleaned:
                    segments.append(ExtractedSegment(text=cleaned, page_number=index))
        except Exception as exc:
            raise ExtractionError(f"Failed to read PDF file: {type(exc).__name__}.") from exc
    elif ext in {
        "txt", "md", "py", "js", "ts", "tsx", "jsx", "go", "rs", "java",
        "c", "cpp", "h", "json", "yaml", "yml", "sql", "html", "css", "sh",
    }:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        cleaned = _clean_text(raw)
        if cleaned:
            segments.append(ExtractedSegment(text=cleaned, page_number=None))
    elif ext == "docx":
        try:
            doc = DocxDocument(str(file_path))
            parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            cleaned = _clean_text("\n\n".join(parts))
            if cleaned:
                segments.append(ExtractedSegment(text=cleaned, page_number=None))
        except Exception as exc:
            raise ExtractionError(f"Failed to read DOCX file: {type(exc).__name__}.") from exc
    elif ext == "csv":
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        reader = csv.reader(io.StringIO(raw))
        rows = [", ".join(cell.strip() for cell in row if cell.strip()) for row in reader]
        cleaned = _clean_text("\n".join(r for r in rows if r))
        if cleaned:
            segments.append(ExtractedSegment(text=cleaned, page_number=None))
    else:
        raise ExtractionError(f"Unsupported file type '.{ext}'.")

    if not segments:
        raise ExtractionError("No readable text could be extracted from this document.")
    return segments
