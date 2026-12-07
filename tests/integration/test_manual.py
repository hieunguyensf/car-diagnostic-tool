"""Index the synthetic manual and search it. No real service manual is used."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient
from fpdf import FPDF
from scripts.make_fake_manual import build


def test_index_search_and_png(client: TestClient, tmp_path: Path) -> None:
    pdf = build(tmp_path / "fake_manual.pdf", pages=60)
    with pdf.open("rb") as handle:
        response = client.post(
            "/api/manual", files={"file": ("fake_manual.pdf", handle, "application/pdf")}
        )
    assert response.status_code == 200
    manual_id = response.json()["id"]
    status = {}
    for _ in range(60):
        status = client.get(f"/api/manual/{manual_id}/status").json()
        if status["status"] in {"ready", "needs_ocr", "error"}:
            break
        time.sleep(0.5)
    assert status["status"] == "ready"
    found = client.get(f"/api/manual/{manual_id}/search", params={"q": "hub nut torque"}).json()
    assert found["results"]
    assert found["results"][0]["page_start"] == 12
    torque = client.get(
        f"/api/manual/{manual_id}/search",
        params={"q": "hub nut", "torque_only": True},
    ).json()
    assert torque["results"]
    assert torque["results"][0]["has_torque"] is True
    page = client.get(f"/api/manual/{manual_id}/page/12.png")
    assert page.status_code == 200
    assert page.content[:8] == b"\x89PNG\r\n\x1a\n"
    downloaded = client.get(f"/api/manual/{manual_id}/file")
    assert downloaded.status_code == 200
    assert "inline" in downloaded.headers.get("content-disposition", "").lower()
    lights = client.get(f"/api/manual/{manual_id}/search", params={"q": "wrench light"}).json()
    assert lights["results"]
    assert "WARNING LAMPS" in str(lights["results"][0]["heading"])
    junk = client.get(f"/api/manual/{manual_id}/search", params={"q": "EATC"}).json()
    assert all(
        "…" not in str(row["heading"]) and "..." not in str(row["heading"])
        for row in junk["results"]
    )
    codes = client.put("/api/mode", json={"mode": "sim", "scenario": "dtc_p0420"})
    assert codes.status_code == 200
    read = client.post("/api/dtc/read").json()
    links = read["stored"][0]["manual_links"]
    assert links
    assert links[0]["page_start"] == 30


def test_image_only_needs_ocr(client: TestClient, tmp_path: Path) -> None:
    pdf = FPDF()
    for _ in range(4):
        pdf.add_page()
        pdf.set_fill_color(10, 10, 10)
        pdf.rect(20, 20, 100, 100, style="F")
    path = tmp_path / "scan.pdf"
    pdf.output(path)
    with path.open("rb") as handle:
        response = client.post(
            "/api/manual", files={"file": ("scan.pdf", handle, "application/pdf")}
        )
    manual_id = response.json()["id"]
    status = {}
    for _ in range(40):
        status = client.get(f"/api/manual/{manual_id}/status").json()
        if status["status"] in {"needs_ocr", "ready", "error"}:
            break
        time.sleep(0.25)
    assert status["status"] == "needs_ocr"
    assert "ocrmypdf --skip-text" in str(status["error"])


def test_health_during_index(client: TestClient, tmp_path: Path) -> None:
    pdf = build(tmp_path / "thick.pdf", pages=80)
    with pdf.open("rb") as handle:
        client.post("/api/manual", files={"file": ("thick.pdf", handle, "application/pdf")})
    started = time.perf_counter()
    response = client.get("/api/health")
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    # The index runs off the request thread. A loaded macOS runner can spend a
    # few hundred milliseconds in the client itself; this only fails if health
    # waits for the 80-page extract to finish.
    assert elapsed < 2.0
