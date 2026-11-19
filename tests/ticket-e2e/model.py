"""Local deterministic model; real graph and MCP code run in the AI container."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        tools = {item["function"]["name"] for item in req.get("tools", [])}
        assert "create_support_ticket" not in tools and "execute_support_ticket" not in tools
        message = {"role": "assistant", "content": "Vui lòng kiểm tra đề xuất hỗ trợ."}
        reason = "stop"
        if "propose_support_ticket" in tools and not any(m["role"] == "tool" for m in req["messages"]):
            message.update(content=None, tool_calls=[{
                "id": "call_ticket_demo",
                "type": "function",
                "function": {"name": "propose_support_ticket", "arguments": json.dumps({
                    "subject": "Mẫu đề xuất", "description": "Thiết bị không khởi động.",
                })},
            }])
            reason = "tool_calls"
        meta = {"id": "chatcmpl-ticket-fixture", "created": 1, "model": "ticket-fixture"}
        if req.get("stream"):
            if "tool_calls" in message:
                message["tool_calls"][0]["index"] = 0
            frames = [json.dumps({**meta, "object": "chat.completion.chunk", "choices": [
                {"index": 0, "delta": delta, "finish_reason": finish},
            ]}) for delta, finish in [(message, None), ({}, reason)]]
            content_type = "text/event-stream"
            encoded = "".join(f"data: {frame}\n\n" for frame in [*frames, "[DONE]"]).encode()
        else:
            content_type = "application/json"
            encoded = json.dumps({**meta, "object": "chat.completion", "choices": [
                {"index": 0, "message": message, "finish_reason": reason},
            ], "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Model).serve_forever()
