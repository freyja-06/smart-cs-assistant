"""Phase 0 stub for DeterministicAgentService (full pipeline wired in Phase 4)."""

import time
from typing import Any, AsyncIterator

from app.config import Settings
from app.services.base import AgentService, AgentStreamMetadata

PHASE0_STUB_RESPONSE = (
    "Hệ thống đang nâng cấp bộ xử lý truy vấn (Giai đoạn 0). "
    "Vui lòng thử lại sau khi hoàn tất tích hợp pipeline mới."
)


class DeterministicAgentService(AgentService):
    """Contract-compatible stub replacing the legacy agent during refactor."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)

    async def invoke(self, message: str, **kwargs: Any) -> dict:
        started = time.perf_counter()
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return {
            "answer": PHASE0_STUB_RESPONSE,
            "model": "deterministic-stub",
            "usage": None,
            "latency_ms": latency_ms,
            "citations": None,
            "safety_warning": None,
        }

    async def stream(
        self, message: str, **kwargs: Any
    ) -> AsyncIterator[str | AgentStreamMetadata]:
        yield PHASE0_STUB_RESPONSE
