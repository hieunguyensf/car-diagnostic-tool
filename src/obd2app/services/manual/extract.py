"""PDF text extraction. pdfplumber first, pypdf as fallback. No PyMuPDF."""

from __future__ import annotations

from pathlib import Path


def extract_pages(path: Path) -> list[tuple[int, str]]:
    try:
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            return [(index + 1, page.extract_text() or "") for index, page in enumerate(pdf.pages)]
    except Exception:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return [(index + 1, page.extract_text() or "") for index, page in enumerate(reader.pages)]


def text_page_count(pages: list[tuple[int, str]], minimum_chars: int = 50) -> int:
    count = 0
    for _page, text in pages:
        if len("".join(text.split())) >= minimum_chars:
            count += 1
    return count


def needs_ocr(pages: list[tuple[int, str]]) -> bool:
    if not pages:
        return True
    return text_page_count(pages) < 0.5 * len(pages)


OCR_INSTRUCTION = (
    "This PDF looks scanned (little or no text layer). Install Tesseract, then run "
    "`ocrmypdf --skip-text input.pdf output.pdf` and add the result. "
    "OCRmyPDF is optional and is not bundled."
)
