from pathlib import Path

from dengue_pipeline.extract import bulletin_download


def test_candidate_urls_cover_both_patterns() -> None:
    urls = bulletin_download.candidate_urls(2026, 27)
    assert any("buscador-eventos/BoletinEpidemiologico" in url for url in urls)
    assert any(
        "BibliotecaDigital/2026-bulletin-epidemiologico-semana-27.pdf" in url for url in urls
    )


def test_download_uses_first_valid_pdf(tmp_path: Path) -> None:
    calls: list[str] = []

    def opener(url: str, _timeout: float) -> bytes:
        calls.append(url)
        return b"%PDF-1.7 fake"

    result = bulletin_download.download_bulletin(2026, 27, tmp_path, opener=opener)
    assert result.status == "downloaded"
    assert result.path is not None
    assert result.path.read_bytes().startswith(b"%PDF")
    assert len(calls) == 1


def test_report_records_failures(tmp_path: Path) -> None:
    results = [
        bulletin_download.DownloadResult(2026, 1, None, None, "not found"),
        bulletin_download.DownloadResult(2026, 2, tmp_path / "x.pdf", "http://x", "downloaded"),
    ]
    report = bulletin_download.write_report(results, tmp_path / "report.csv")
    text = report.read_text(encoding="utf-8")
    assert "not found" in text
    assert "downloaded" in text
