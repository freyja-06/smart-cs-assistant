from __future__ import annotations

from pathlib import Path

from app.config import get_settings


def _search_candidate_bases(
    target_filename: str, candidate_bases: list[Path]
) -> Path | None:
    for base in candidate_bases:
        if base.exists():
            candidate = (base / target_filename).resolve()
            if not candidate.is_relative_to(base):
                raise ValueError(f"Path traversal detected: {target_filename}")
            if candidate.exists() and candidate.is_file():
                return candidate
    return None


def resolve_upload_file_path(
    file_path_or_name: str, base_dir: Path | str | None = None
) -> Path:
    """
    Xác định đường dẫn tuyệt đối an toàn tới file upload:
    - Chống Path Traversal (từ chối ../.. ngoài thư mục cho phép).
    - Linh hoạt giữa môi trường Docker (/app/uploads) và Local (./uploads hoặc ../uploads).
    - Trả về đối tượng Path hợp lệ hoặc ném FileNotFoundError / ValueError.
    """
    if not file_path_or_name:
        raise ValueError("file_path_or_name cannot be empty")

    raw_path = Path(file_path_or_name)

    if base_dir is not None:
        allowed_base = Path(base_dir).resolve()
        candidate = (allowed_base / raw_path).resolve()
        if not candidate.is_relative_to(allowed_base):
            raise ValueError(f"Path traversal detected: {file_path_or_name}")
        if not candidate.exists() or not candidate.is_file():
            raise FileNotFoundError(f"File not found: {candidate}")
        return candidate

    if raw_path.is_absolute() and raw_path.exists() and raw_path.is_file():
        return raw_path

    settings = get_settings()
    configured_dir = Path(settings.upload_dir).resolve()
    candidate_bases = [
        configured_dir,
        Path("uploads").resolve(),
        Path("../uploads").resolve(),
        Path("../../uploads").resolve(),
    ]

    matched = _search_candidate_bases(raw_path.name, candidate_bases)
    if matched is not None:
        return matched

    test_traversal = (configured_dir / raw_path).resolve()
    if not test_traversal.is_relative_to(configured_dir):
        raise ValueError(f"Path traversal detected: {file_path_or_name}")

    raise FileNotFoundError(
        f"Upload file '{file_path_or_name}' not found in any uploads directory."
    )
