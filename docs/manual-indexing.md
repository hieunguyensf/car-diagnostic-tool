# Manual indexing

The PDF stays in `var/manuals/`. It is not uploaded anywhere and it is gitignored.

1. Add it from the Manual page or `POST /api/manual` (multipart) or `POST /api/manual/path` with a local path.
2. Text is extracted with pdfplumber, then pypdf if that fails. PyMuPDF is not used.
3. If fewer than half the pages have 50 non-space characters, status is `needs_ocr`. The message tells you to run `ocrmypdf --skip-text input.pdf output.pdf` and add the result. OCRmyPDF is not bundled.
4. Chunks are about 1,200 characters. Headings are short ALL-CAPS lines or numbered titles. Torque-like spans and DTC tokens are tagged.
5. Search is SQLite FTS5. Snippets are highlighted. Open the page image to check the diagram.
6. A code such as P0420 links to chunks that contain that code. You can pin a different chunk; the pin is kept across a re-index when the page and heading still match.

`fixtures/manuals/fake_manual.pdf` is synthetic. Its torque sentence is fictional. Do not commit a real service manual.

For the 2024 Maverick, put your own PDF at `var/manuals/` (gitignored) or pass its path to `POST /api/manual/path`. Ford's 2024 owner's manual is copyrighted and is not in this repository. A local index check against a downloaded copy is noted in `docs/maverick-2024.md`.

Record real-manual search results here after the first car session. That check is still open.
