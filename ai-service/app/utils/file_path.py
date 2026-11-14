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


def _validate_absolute_path(
    raw_path: Path, valid_bases: list[Path], original_input: str
) -> Path:
    resolved_abs = raw_path.resolve()
    if not any(resolved_abs.is_relative_to(base) for base in valid_bases):
        raise ValueError(f"Path traversal detected: {original_input}")
    if not resolved_abs.exists() or not resolved_abs.is_file():
        raise FileNotFoundError(f"File not found: {resolved_abs}")
    return resolved_abs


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

    settings = get_settings()
    configured_dir = Path(settings.upload_dir).resolve()
    candidate_bases = [
        configured_dir,
        Path("uploads").resolve(),
        Path("../uploads").resolve(),
        Path("../../uploads").resolve(),
    ]
    valid_bases = [b for b in candidate_bases if b.exists()] or [configured_dir]

    if raw_path.is_absolute():
        return _validate_absolute_path(raw_path, valid_bases, file_path_or_name)

    matched = _search_candidate_bases(raw_path.name, candidate_bases)
    if matched is not None:
        return matched

    test_traversal = (configured_dir / raw_path).resolve()
    if not test_traversal.is_relative_to(configured_dir):
        raise ValueError(f"Path traversal detected: {file_path_or_name}")

    raise FileNotFoundError(
        f"Upload file '{file_path_or_name}' not found in any uploads directory."
    )
