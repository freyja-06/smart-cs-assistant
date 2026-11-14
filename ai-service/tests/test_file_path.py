# File: ai-service/tests/test_file_path.py
from pathlib import Path

import pytest
from app.utils.file_path import resolve_upload_file_path


def test_resolve_valid_filename(tmp_path: Path):
    test_file = tmp_path / "manual.pdf"
    test_file.write_text("dummy content", encoding="utf-8")
    resolved = resolve_upload_file_path("manual.pdf", base_dir=tmp_path)
    assert resolved == test_file
    assert resolved.exists()


def test_resolve_rejects_path_traversal(tmp_path: Path):
    with pytest.raises(ValueError, match="Path traversal detected"):
        resolve_upload_file_path("../../etc/passwd", base_dir=tmp_path)


def test_resolve_file_not_found(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        resolve_upload_file_path("nonexistent.pdf", base_dir=tmp_path)


def test_resolve_rejects_absolute_path_outside_base(tmp_path: Path):
    with pytest.raises(ValueError, match="Path traversal detected"):
        resolve_upload_file_path("C:/Windows/win.ini", base_dir=tmp_path)


def test_resolve_rejects_arbitrary_absolute_path_when_base_dir_none(
    monkeypatch, tmp_path: Path
):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    with pytest.raises(ValueError, match="Path traversal detected"):
        resolve_upload_file_path("C:/Windows/win.ini")
