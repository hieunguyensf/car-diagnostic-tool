# Third-party notices

This project's own code is MIT. See `LICENSE`.

- **python-OBD** (`obd` on PyPI) is GPL-2.0-only. It is installed as a dependency and is not vendored. Only `src/obd2app/sources/pyobd_source.py` imports it. A bundle that ships python-OBD (a disk image, a PyInstaller binary) has to comply with GPL-2.0. This repository does not ship such a bundle.
- **pyserial** is BSD. **Pint** is BSD-3-Clause. Both are pulled in by python-OBD.
- **FastAPI** is MIT. **Starlette** and **Uvicorn** are BSD. **Pydantic** is MIT.
- **pdfplumber** and **pdfminer.six** are MIT. **pypdf** is BSD-3-Clause. **pypdfium2** is BSD-3-Clause / Apache-2.0 plus the PDFium dependency licenses. PyMuPDF is not used.
- **React** and **Vite** are MIT.
- **OBDex** DTC text is CC0-1.0. The trimmed file is `data/dtc_generic.min.json.gz`. See `data/dtc_generic.NOTICE.txt` and https://github.com/foerbsnavi/OBDex.

Not affiliated with OBDLink, ScanTool.net, Toyota, or The Everyday Build.

OBDLink and ELM327 are used as nominative names for the adapter and the serial protocol.
