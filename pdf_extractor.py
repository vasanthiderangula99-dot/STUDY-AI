"""Real text extraction for uploaded PDF and TXT study documents."""

from pathlib import Path
from pypdf import PdfReader


def extract_text_from_file(file_path: str, file_type: str) -> tuple[str, int, int]:
    """
    Extract readable text from a PDF or TXT file.

    Returns:
        (extracted_text, page_count, word_count)
    """
    ext = file_type.lower().lstrip(".")
    path = Path(file_path)

    if ext == "txt":
        raw_bytes = path.read_bytes()
        text = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw_bytes.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw_bytes.decode("utf-8", errors="replace")

        cleaned = "\n".join(line.rstrip() for line in text.splitlines()).strip()
        word_count = len(cleaned.split()) if cleaned else 0
        return cleaned, 1, word_count

    if ext == "pdf":
        reader = PdfReader(str(path))
        pages_text = []
        for idx, page in enumerate(reader.pages, start=1):
            page_content = (page.extract_text() or "").strip()
            if page_content:
                pages_text.append(f"--- Page {idx} ---\n{page_content}")

        combined = "\n\n".join(pages_text).strip()
        page_count = len(reader.pages)
        word_count = len(combined.split()) if combined else 0
        return combined, page_count, word_count

    raise ValueError(f"Unsupported file type: {file_type}")
