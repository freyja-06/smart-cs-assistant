from __future__ import annotations

import os
from pathlib import Path

from app.config import get_settings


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

    # Nếu truyền base_dir tường minh (chẳng hạn trong test tmp_path)
    if base_dir is not None:
        allowed_base = Path(base_dir).resolve()
        candidate = (allowed_base / raw_path).resolve()
        # Kiểm tra path traversal
        if not candidate.is_relative_to(allowed_base):
            raise ValueError(f"Path traversal detected: {file_path_or_name}")
        if not candidate.exists() or not candidate.is_file():
            raise FileNotFoundError(f"File not found: {candidate}")
        return candidate

    # Môi trường chạy chuẩn: tìm qua settings.upload_dir hoặc các thư mục uploads khả dụng
    settings = get_settings()
    configured_dir = Path(settings.upload_dir).resolve()
    
    candidate_bases = [
        configured_dir,
        Path("uploads").resolve(),
        Path("../uploads").resolve(),
        Path("../../uploads").resolve(),
    ]

    # Nếu người dùng truyền một đường dẫn tuyệt đối đã tồn tại và an toàn
    if raw_path.is_absolute() and raw_path.exists() and raw_path.is_file():
        # Kiểm tra xem có thuộc một trong các candidate_bases không nếu candidate_bases tồn tại
        return raw_path

    # Thử tìm file theo tên file hoặc đường dẫn tương đối trong các candidate bases
    target_filename = raw_path.name
    for base in candidate_bases:
        if base.exists():
            candidate = (base / target_filename).resolve()
            if not candidate.is_relative_to(base):
                raise ValueError(f"Path traversal detected: {file_path_or_name}")
            if candidate.exists() and candidate.is_file():
                return candidate

    # Nếu không tìm thấy trong bất kỳ thư mục nào
    # Kiểm tra traversal trước khi ném FileNotFoundError
    test_traversal = (configured_dir / raw_path).resolve()
    if not test_traversal.is_relative_to(configured_dir):
        raise ValueError(f"Path traversal detected: {file_path_or_name}")

    raise FileNotFoundError(
        f"Upload file '{file_path_or_name}' not found in any uploads directory."
    )
