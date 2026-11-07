"""
In-memory Prometheus-compatible metrics registry and collector.
"""

from collections import defaultdict
import threading


class MetricsCollector:
    """Thread-safe in-memory metrics collector for Prometheus exposition."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.chat_requests_total: int = 0
        self.chat_latency_seconds_sum: float = 0.0
        self.chat_latency_seconds_count: int = 0
        self.mcp_tools_invocations: dict[str, int] = defaultdict(int)

    def record_chat_request(
        self, latency_seconds: float, spans: list[dict] | None = None
    ) -> None:
        with self._lock:
            self.chat_requests_total += 1
            self.chat_latency_seconds_sum += latency_seconds
            self.chat_latency_seconds_count += 1

            if spans:
                for span in spans:
                    name = span.get("name", "")
                    if name.startswith("mcp_tool_exec:"):
                        tool_name = name.split(":", 1)[1]
                        self.mcp_tools_invocations[tool_name] += 1

    def record_mcp_tool_invocation(self, tool_name: str, count: int = 1) -> None:
        with self._lock:
            self.mcp_tools_invocations[tool_name] += count

    def reset(self) -> None:
        with self._lock:
            self.chat_requests_total = 0
            self.chat_latency_seconds_sum = 0.0
            self.chat_latency_seconds_count = 0
            self.mcp_tools_invocations.clear()

    def generate_prometheus_metrics(self) -> str:
        """Render metrics in Prometheus exposition format (text/plain; version=0.0.4)."""
        lines: list[str] = []

        # chat_requests_total
        lines.append(
            "# HELP chat_requests_total Total number of chat requests processed."
        )
        lines.append("# TYPE chat_requests_total counter")
        lines.append(f"chat_requests_total {self.chat_requests_total}")

        # chat_latency_seconds
        lines.append(
            "# HELP chat_latency_seconds Total chat request latency in seconds."
        )
        lines.append("# TYPE chat_latency_seconds summary")
        lines.append(f"chat_latency_seconds_sum {self.chat_latency_seconds_sum:.6f}")
        lines.append(f"chat_latency_seconds_count {self.chat_latency_seconds_count}")

        # mcp_tools_invocations_total
        lines.append(
            "# HELP mcp_tools_invocations_total Total invocations of MCP tools."
        )
        lines.append("# TYPE mcp_tools_invocations_total counter")
        if self.mcp_tools_invocations:
            for tool, count in sorted(self.mcp_tools_invocations.items()):
                lines.append(f'mcp_tools_invocations_total{{tool="{tool}"}} {count}')
        else:
            lines.append('mcp_tools_invocations_total{tool="none"} 0')

        return "\n".join(lines) + "\n"


# Global singleton collector
metrics_collector = MetricsCollector()
