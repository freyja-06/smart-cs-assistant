# MCP Server Integration Guide

> **Tài liệu template để tích hợp MCP Server vào Backend Systems**  
> Áp dụng được cho nhiều loại dự án: RAG, CRM, Analytics, Business Logic Services

---

## 📋 Mục lục

1. [Tổng quan về MCP](#1-tổng-quan-về-mcp)
2. [Flow tổng thể](#2-flow-tổng-thể)
3. [Các mô hình triển khai](#3-các-mô-hình-triển-khai)
4. [Template Implementation](#4-template-implementation)
5. [Ví dụ Code và Cấu hình](#5-ví-dụ-code-và-cấu-hình)
6. [Best Practices](#6-best-practices)

---

## 1. Tổng quan về MCP

### 1.1. MCP là gì?

**MCP (Model Context Protocol)** là một giao thức chuẩn để kết nối AI systems với external tools, data sources, và business logic. Được phát triển bởi Anthropic, MCP cung cấp:

- **Standardized interface** cho AI-to-Service communication
- **Bidirectional communication** - AI có thể gọi tools và đọc resources
- **Type-safe schema** với JSON Schema validation
- **Multiple transport layers** (stdio, HTTP, SSE)

### 1.2. Tại sao dùng MCP thay vì REST API?

| Aspect | REST API | MCP |
|--------|----------|-----|
| **Use Case** | Human → Service | AI Agent → Service |
| **Discovery** | Manual documentation | Auto-discovery với list_tools() |
| **Schema** | OpenAPI/Swagger | JSON Schema trong tool definition |
| **Context** | Stateless/token-based | Built-in conversation context |
| **Streaming** | SSE/WebSocket riêng biệt | Native SSE support |
| **Tool Chaining** | Client phải orchestrate | AI tự động chain tools |
| **Error Handling** | HTTP status codes | Structured error objects |

### 1.3. Khi nào nên dùng MCP?

✅ **Nên dùng MCP khi:**
- Backend service cần được AI agents sử dụng (Claude, ChatGPT, custom agents)
- Cần AI tự động discover và call nhiều tools phức tạp
- Xây dựng AI-first applications với tool orchestration
- Muốn standardize cách AI tương tác với business logic

❌ **Không cần MCP khi:**
- Chỉ có human users sử dụng qua UI/mobile app
- REST API đơn giản đã đủ
- Không có use case cho AI agents

---

## 2. Flow tổng thể

### 2.1. Architecture Overview

```
┌─────────────────┐
│   AI Client     │  (Claude Desktop, Custom Agent, IDE Plugin)
│  (MCP Client)   │
└────────┬────────┘
         │ MCP Protocol
         │ (stdio/HTTP/SSE)
         ▼
┌─────────────────┐
│   MCP Server    │  ← Điểm tích hợp chính
│                 │
│ • list_tools    │  Expose business capabilities
│ • call_tool     │  Execute business logic
│ • list_resources│  Provide data access
│ • read_resource │
└────────┬────────┘
         │ Internal API
         │ (Function calls, REST, gRPC)
         ▼
┌─────────────────┐
│ Business Logic  │
│    Service      │  (RAG, CRM, Analytics, Database...)
│                 │
│ • Existing APIs │
│ • Data Models   │
│ • Domain Logic  │
└─────────────────┘
```

### 2.2. Communication Flow

**Bước 1: Discovery**
```
AI Client → list_tools()
          ← [tool1, tool2, tool3] with schemas
```

**Bước 2: Tool Execution**
```
AI Client → call_tool(name="search_documents", args={query: "..."})
MCP Server → Business Service (execute search)
           ← Results
AI Client ← Tool response with data
```

**Bước 3: Resource Access** (Optional)
```
AI Client → list_resources()
          ← [resource1, resource2]
AI Client → read_resource(uri="resource://docs/123")
          ← Resource content
```

### 2.3. Sequence Diagram

```
┌──────┐         ┌────────┐         ┌─────────┐
│ AI   │         │  MCP   │         │Business │
│Client│         │ Server │         │ Service │
└──┬───┘         └───┬────┘         └────┬────┘
   │                 │                   │
   │ list_tools()    │                   │
   ├────────────────>│                   │
   │                 │                   │
   │   [tools]       │                   │
   │<────────────────┤                   │
   │                 │                   │
   │ call_tool()     │                   │
   ├────────────────>│                   │
   │                 │   execute()       │
   │                 ├──────────────────>│
   │                 │                   │
   │                 │   result          │
   │                 │<──────────────────┤
   │   response      │                   │
   │<────────────────┤                   │
   │                 │                   │
```

---

## 3. Các mô hình triển khai

### 3.1. Standalone Process Model

**Đặc điểm:**
- MCP Server chạy như một process độc lập
- Giao tiếp với business service qua REST/gRPC
- AI client khởi động MCP server process khi cần

**Ưu điểm:**
- ✅ Tách biệt hoàn toàn với business logic
- ✅ Dễ deploy và scale độc lập
- ✅ Không ảnh hưởng đến existing service
- ✅ Có thể restart mà không ảnh hưởng business service

**Nhược điểm:**
- ❌ Network latency giữa MCP và business service
- ❌ Cần quản lý thêm 1 process
- ❌ Authentication/authorization giữa 2 services

**Kiến trúc:**
```
┌────────────┐
│ AI Client  │
└─────┬──────┘
      │ stdio/HTTP
      ▼
┌─────────────┐
│ MCP Server  │ (Standalone Process)
│   Process   │ Port: 3000
└─────┬───────┘
      │ HTTP/gRPC
      ▼
┌─────────────┐
│ Business    │ (Existing Service)
│   Service   │ Port: 8000
└─────────────┘
```

**Khi nào dùng:**
- Business service đã tồn tại, không muốn modify code
- Cần deploy MCP server trên infrastructure khác
- Nhiều MCP servers kết nối đến 1 business service

---

### 3.2. Embedded Module Model

**Đặc điểm:**
- MCP Server được embed như một module trong business service
- Shared memory và resources
- Cùng process lifecycle

**Ưu điểm:**
- ✅ Zero network latency
- ✅ Direct access đến business logic và data
- ✅ Đơn giản hóa deployment (1 service thay vì 2)
- ✅ Shared configuration và dependencies

**Nhược điểm:**
- ❌ Phải modify existing service code
- ❌ MCP issues có thể ảnh hưởng business service
- ❌ Khó scale MCP độc lập

**Kiến trúc:**
```
┌────────────┐
│ AI Client  │
└─────┬──────┘
      │ stdio
      ▼
┌─────────────────────────┐
│   Combined Service      │
│                         │
│  ┌────────────────┐    │
│  │  MCP Module    │    │
│  │  (stdio stdin) │    │
│  └────────┬───────┘    │
│           │             │
│           ▼             │
│  ┌────────────────┐    │
│  │ Business Logic │    │
│  │   Functions    │    │
│  └────────────────┘    │
│                         │
│  ┌────────────────┐    │
│  │  REST API      │    │
│  │  (FastAPI)     │    │
│  └────────────────┘    │
└─────────────────────────┘
```

**Khi nào dùng:**
- Xây dựng service mới từ đầu
- Cần performance cao, low latency
- Business logic đơn giản, dễ integrate

---

### 3.3. Hybrid/Gateway Model

**Đặc điểm:**
- MCP Server như một gateway/proxy layer
- Route requests đến nhiều business services
- Có thể aggregate kết quả từ nhiều services

**Ưu điểm:**
- ✅ Một MCP server cho nhiều backend services
- ✅ Có thể compose tools từ nhiều nguồn
- ✅ Centralized authentication và logging
- ✅ Load balancing và retry logic

**Nhược điểm:**
- ❌ Phức tạp hơn để implement
- ❌ Single point of failure
- ❌ Cần maintain routing logic

**Kiến trúc:**
```
┌────────────┐
│ AI Client  │
└─────┬──────┘
      │
      ▼
┌─────────────────────────┐
│   MCP Gateway Server    │
│                         │
│  • Route requests       │
│  • Aggregate responses  │
│  • Auth/logging         │
└──┬────────┬────────┬───┘
   │        │        │
   ▼        ▼        ▼
┌─────┐ ┌─────┐ ┌─────┐
│ RAG │ │ CRM │ │ DB  │
│ API │ │ API │ │ API │
└─────┘ └─────┘ └─────┘
```

**Khi nào dùng:**
- Microservices architecture với nhiều backend services
- Cần centralized governance cho AI access
- Tools cần compose data từ nhiều sources

---

## 4. Template Implementation

### 4.1. Project Structure

```
your-project/
├── app/
│   ├── mcp/
│   │   ├── __init__.py
│   │   ├── server.py           # MCP server implementation
│   │   ├── tools.py            # Tool definitions
│   │   ├── resources.py        # Resource definitions
│   │   └── transport.py        # Transport layer (stdio/HTTP)
│   │
│   ├── services/
│   │   └── business_service.py # Existing business logic
│   │
│   ├── config.py
│   └── main.py
│
├── scripts/
│   └── run_mcp.py              # Entry point for standalone mode
│
└── mcp_config.json             # MCP client configuration
```

### 4.2. Implementation Steps

#### Step 1: Install Dependencies

```bash
# Python MCP SDK
pip install mcp

# Optional: for async support
pip install aiohttp asyncio
```

#### Step 2: Define Tools Schema

**File: `app/mcp/tools.py`**

```python
from mcp.types import Tool

def get_tool_definitions() -> list[Tool]:
    """
    Define tools that expose your business capabilities.
    
    Template: Customize này theo business logic của bạn
    """
    return [
        Tool(
            name="your_tool_name",
            description="Clear description of what this tool does",
            inputSchema={
                "type": "object",
                "properties": {
                    "param1": {
                        "type": "string",
                        "description": "Description of param1"
                    },
                    "param2": {
                        "type": "integer",
                        "description": "Description of param2",
                        "default": 10
                    }
                },
                "required": ["param1"]
            }
        ),
        # Add more tools...
    ]
```

**Tool Design Guidelines:**
- **Tên tool:** Động từ + danh từ (vd: `search_documents`, `create_user`)
- **Description:** Rõ ràng, ngắn gọn, AI có thể hiểu được khi nào dùng
- **Parameters:** Dùng JSON Schema types (string, number, boolean, array, object)
- **Required vs Optional:** Chỉ mark required khi thực sự cần thiết

#### Step 3: Implement Tool Handlers

**File: `app/mcp/server.py`**

```python
import logging
from typing import Any, Sequence
from mcp.server import Server
from mcp.types import TextContent, Tool
from app.mcp.tools import get_tool_definitions
from app.services.business_service import BusinessService

logger = logging.getLogger(__name__)


class MCPServerTemplate:
    """
    Template MCP Server có thể tái sử dụng.
    
    Customize:
    1. Inject business service dependencies
    2. Implement tool handlers
    3. Add resources if needed
    """
    
    def __init__(self, business_service: BusinessService):
        self.server = Server("your-service-name")
        self.business_service = business_service
        self._register_handlers()
    
    def _register_handlers(self):
        """Register MCP protocol handlers."""
        
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            return get_tool_definitions()
        
        @self.server.call_tool()
        async def call_tool(
            name: str, 
            arguments: dict[str, Any]
        ) -> Sequence[TextContent]:
            """
            Route tool calls to appropriate handlers.
            
            Template pattern: Add your tool handlers here
            """
            try:
                if name == "your_tool_name":
                    return await self._handle_your_tool(arguments)
                elif name == "another_tool":
                    return await self._handle_another_tool(arguments)
                else:
                    raise ValueError(f"Unknown tool: {name}")
            
            except Exception as e:
                logger.error(f"Tool error ({name}): {e}", exc_info=True)
                return [TextContent(
                    type="text",
                    text=f"Error: {str(e)}"
                )]
    
    async def _handle_your_tool(
        self, 
        arguments: dict[str, Any]
    ) -> Sequence[TextContent]:
        """
        Template tool handler.
        
        Pattern:
        1. Extract and validate arguments
        2. Call business service
        3. Format response
        """
        param1 = arguments["param1"]
        param2 = arguments.get("param2", 10)
        
        # Call business logic
        result = await self.business_service.do_something(
            param1=param1,
            param2=param2
        )
        
        # Format response for AI
        return [TextContent(
            type="text",
            text=str(result)  # Or JSON.dumps for complex objects
        )]


def create_mcp_server(business_service: BusinessService) -> MCPServerTemplate:
    """Factory function - dependency injection pattern."""
    return MCPServerTemplate(business_service)
```

#### Step 4: Add Transport Layer

**Option A: Stdio Transport (Recommended cho desktop apps)**

```python
# File: scripts/run_mcp.py
import asyncio
from mcp.server.stdio import stdio_server
from app.mcp.server import create_mcp_server
from app.services.business_service import BusinessService


async def main():
    """Run MCP server with stdio transport."""
    business_service = BusinessService()
    mcp_server = create_mcp_server(business_service)
    
    async with stdio_server() as (read_stream, write_stream):
        await mcp_server.server.run(
            read_stream,
            write_stream,
            mcp_server.server.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())
```

**Option B: HTTP Transport (Cho web integrations)**

```python
# File: app/mcp/transport.py
from fastapi import FastAPI
from mcp.server.sse import sse_server
from app.mcp.server import create_mcp_server

app = FastAPI()


@app.post("/mcp/sse")
async def mcp_sse_endpoint(request: Request):
    """MCP over Server-Sent Events."""
    business_service = BusinessService()
    mcp_server = create_mcp_server(business_service)
    
    async with sse_server() as (read_stream, write_stream):
        await mcp_server.server.run(
            read_stream,
            write_stream,
            mcp_server.server.create_initialization_options()
        )
```

#### Step 5: Configuration

**File: `mcp_config.json`** (for MCP clients like Claude Desktop)

```json
{
  "mcpServers": {
    "your-service": {
      "command": "python",
      "args": ["scripts/run_mcp.py"],
      "env": {
        "API_KEY": "your-api-key",
        "SERVICE_URL": "http://localhost:8000"
      }
    }
  }
}
```

**File: `app/config.py`**

```python
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # MCP Settings
    mcp_server_name: str = "your-service"
    mcp_transport: str = "stdio"  # or "http"
    
    # Business Service Settings
    service_url: str = "http://localhost:8000"
    api_key: str = ""
    
    class Config:
        env_file = ".env"


def get_settings() -> Settings:
    return Settings()
```

---

## 5. Ví dụ Code và Cấu hình

### 5.1. Complete Example: RAG Service

**Business Service Interface:**

```python
# app/services/rag_service.py
from typing import List, Dict, Any


class RAGService:
    """Example business logic service."""
    
    async def search_documents(
        self, 
        query: str, 
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """Search in document database."""
        # Your actual implementation
        results = await self.vector_db.search(query, limit=top_k)
        return results
    
    async def get_document(self, doc_id: str) -> Dict[str, Any]:
        """Retrieve a specific document."""
        return await self.db.get(doc_id)
```

**MCP Tools Definition:**

```python
# app/mcp/tools.py
from mcp.types import Tool


def get_rag_tools() -> list[Tool]:
    return [
        Tool(
            name="search_knowledge_base",
            description="Search for relevant documents in the knowledge base using semantic search",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query or question"
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of results to return",
                        "minimum": 1,
                        "maximum": 20,
                        "default": 5
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="get_document",
            description="Retrieve full content of a specific document by ID",
            inputSchema={
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "description": "Unique document identifier"
                    }
                },
                "required": ["document_id"]
            }
        )
    ]
```

**MCP Server Implementation:**

```python
# app/mcp/server.py
import json
import logging
from typing import Any, Sequence
from mcp.server import Server
from mcp.types import TextContent, Tool
from app.mcp.tools import get_rag_tools
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)


class RAGMCPServer:
    def __init__(self, rag_service: RAGService):
        self.server = Server("rag-service")
        self.rag_service = rag_service
        self._register_handlers()
    
    def _register_handlers(self):
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            return get_rag_tools()
        
        @self.server.call_tool()
        async def call_tool(
            name: str,
            arguments: dict[str, Any]
        ) -> Sequence[TextContent]:
            try:
                if name == "search_knowledge_base":
                    query = arguments["query"]
                    top_k = arguments.get("top_k", 5)
                    
                    results = await self.rag_service.search_documents(
                        query=query,
                        top_k=top_k
                    )
                    
                    return [TextContent(
                        type="text",
                        text=json.dumps(results, ensure_ascii=False)
                    )]
                
                elif name == "get_document":
                    doc_id = arguments["document_id"]
                    doc = await self.rag_service.get_document(doc_id)
                    
                    return [TextContent(
                        type="text",
                        text=json.dumps(doc, ensure_ascii=False)
                    )]
                
                else:
                    raise ValueError(f"Unknown tool: {name}")
            
            except Exception as e:
                logger.error(f"Tool execution error: {e}", exc_info=True)
                return [TextContent(
                    type="text",
                    text=f"Error: {str(e)}"
                )]
    
    async def run(self):
        from mcp.server.stdio import stdio_server
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options()
            )
```

**Entry Point:**

```python
# scripts/run_mcp.py
import asyncio
import logging
from app.mcp.server import RAGMCPServer
from app.services.rag_service import RAGService

logging.basicConfig(level=logging.INFO)


async def main():
    rag_service = RAGService()
    mcp_server = RAGMCPServer(rag_service)
    await mcp_server.run()


if __name__ == "__main__":
    asyncio.run(main())
```

### 5.2. Client Configuration Examples

**Claude Desktop:**

```json
{
  "mcpServers": {
    "rag-service": {
      "command": "python",
      "args": ["/path/to/your/project/scripts/run_mcp.py"],
      "env": {
        "PYTHONPATH": "/path/to/your/project",
        "DATABASE_URL": "postgresql://localhost/rag_db",
        "API_KEY": "your-api-key"
      }
    }
  }
}
```

**Custom MCP Client:**

```python
from mcp.client import Client
from mcp.client.stdio import stdio_client


async def use_mcp_server():
    async with stdio_client(
        command="python",
        args=["scripts/run_mcp.py"]
    ) as (read, write):
        async with Client(read, write) as client:
            # List available tools
            tools = await client.list_tools()
            print(f"Available tools: {[t.name for t in tools]}")
            
            # Call a tool
            result = await client.call_tool(
                "search_knowledge_base",
                arguments={"query": "What is MCP?", "top_k": 3}
            )
            print(f"Results: {result}")
```

### 5.3. Docker Deployment

**Dockerfile:**

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# For stdio mode
CMD ["python", "scripts/run_mcp.py"]

# For HTTP mode
# CMD ["uvicorn", "app.mcp.transport:app", "--host", "0.0.0.0", "--port", "3000"]
```

**docker-compose.yml:**

```yaml
version: '3.8'

services:
  mcp-server:
    build: .
    environment:
      - DATABASE_URL=postgresql://postgres:password@db:5432/mydb
      - API_KEY=${API_KEY}
    depends_on:
      - db
    # Stdio mode: interact via docker exec
    stdin_open: true
    tty: true
  
  business-service:
    build: ./business-service
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=postgresql://postgres:password@db:5432/mydb
  
  db:
    image: postgres:15
    environment:
      - POSTGRES_PASSWORD=password
      - POSTGRES_DB=mydb
    volumes:
      - postgres_data:/var/lib/postgresql/data

volumes:
  postgres_data:
```

---

## 6. Best Practices

### 6.1. Error Handling

**Always return structured errors:**

```python
@self.server.call_tool()
async def call_tool(name: str, arguments: dict) -> Sequence[TextContent]:
    try:
        result = await self.execute_tool(name, arguments)
        return [TextContent(type="text", text=json.dumps(result))]
    
    except ValueError as e:
        # User input errors
        return [TextContent(
            type="text",
            text=json.dumps({
                "error": "Invalid input",
                "message": str(e),
                "type": "validation_error"
            })
        )]
    
    except TimeoutError as e:
        # Timeout errors
        return [TextContent(
            type="text",
            text=json.dumps({
                "error": "Request timeout",
                "message": "Operation took too long",
                "type": "timeout_error"
            })
        )]
    
    except Exception as e:
        # Unexpected errors
        logger.error(f"Unexpected error in {name}: {e}", exc_info=True)
        return [TextContent(
            type="text",
            text=json.dumps({
                "error": "Internal server error",
                "message": "An unexpected error occurred",
                "type": "server_error"
            })
        )]
```

### 6.2. Security Considerations

**1. Input Validation:**

```python
def validate_tool_arguments(name: str, arguments: dict) -> None:
    """Validate before execution."""
    if name == "search_knowledge_base":
        query = arguments.get("query", "")
        if len(query) > 1000:
            raise ValueError("Query too long (max 1000 chars)")
        
        top_k = arguments.get("top_k", 5)
        if not 1 <= top_k <= 20:
            raise ValueError("top_k must be between 1 and 20")
```

**2. Authentication & Authorization:**

```python
class SecureMCPServer:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.server = Server("secure-service")
        self._register_handlers()
    
    def _verify_auth(self, context: dict) -> bool:
        """Verify caller has proper credentials."""
        client_key = context.get("api_key")
        return client_key == self.api_key
    
    async def call_tool_with_auth(
        self,
        name: str,
        arguments: dict,
        context: dict
    ) -> Sequence[TextContent]:
        if not self._verify_auth(context):
            return [TextContent(
                type="text",
                text=json.dumps({"error": "Unauthorized"})
            )]
        
        return await self.call_tool(name, arguments)
```

**3. Rate Limiting:**

```python
from collections import defaultdict
from time import time


class RateLimiter:
    def __init__(self, max_requests: int = 100, window: int = 60):
        self.max_requests = max_requests
        self.window = window
        self.requests = defaultdict(list)
    
    def is_allowed(self, client_id: str) -> bool:
        now = time()
        requests = self.requests[client_id]
        
        # Remove old requests
        requests = [r for r in requests if now - r < self.window]
        self.requests[client_id] = requests
        
        if len(requests) >= self.max_requests:
            return False
        
        requests.append(now)
        return True
```

**4. Sensitive Data:**

```python
# Never log sensitive data
logger.info(f"Tool called: {name}")  # ✅ OK
logger.info(f"Arguments: {arguments}")  # ❌ May contain secrets

# Sanitize before returning
def sanitize_response(data: dict) -> dict:
    """Remove sensitive fields from response."""
    sensitive_fields = ["password", "api_key", "token", "secret"]
    return {
        k: v for k, v in data.items() 
        if k.lower() not in sensitive_fields
    }
```

### 6.3. Performance Optimization

**1. Async Operations:**

```python
async def call_multiple_tools_parallel(self, requests: list) -> list:
    """Execute multiple tool calls in parallel."""
    tasks = [
        self.call_tool(req["name"], req["arguments"])
        for req in requests
    ]
    return await asyncio.gather(*tasks)
```

**2. Caching:**

```python
from functools import lru_cache
from datetime import datetime, timedelta


class CachedMCPServer:
    def __init__(self):
        self.cache = {}
        self.cache_ttl = timedelta(minutes=5)
    
    async def call_tool_cached(self, name: str, arguments: dict):
        cache_key = f"{name}:{json.dumps(arguments, sort_keys=True)}"
        
        if cache_key in self.cache:
            cached_value, timestamp = self.cache[cache_key]
            if datetime.now() - timestamp < self.cache_ttl:
                return cached_value
        
        result = await self.call_tool(name, arguments)
        self.cache[cache_key] = (result, datetime.now())
        return result
```

**3. Connection Pooling:**

```python
# For HTTP transport to business services
import aiohttp


class MCPServerWithPool:
    def __init__(self, service_url: str):
        self.service_url = service_url
        self.session = None
    
    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.session.close()
    
    async def call_business_api(self, endpoint: str, data: dict):
        async with self.session.post(
            f"{self.service_url}{endpoint}",
            json=data
        ) as response:
            return await response.json()
```

### 6.4. Monitoring & Logging

**1. Structured Logging:**

```python
import logging
import json
from datetime import datetime


class MCPLogger:
    def __init__(self, server_name: str):
        self.logger = logging.getLogger(server_name)
        self.server_name = server_name
    
    def log_tool_call(
        self,
        name: str,
        arguments: dict,
        duration_ms: float,
        success: bool,
        error: str = None
    ):
        log_data = {
            "timestamp": datetime.utcnow().isoformat(),
            "server": self.server_name,
            "tool": name,
            "duration_ms": duration_ms,
            "success": success,
            "error": error
        }
        
        if success:
            self.logger.info(json.dumps(log_data))
        else:
            self.logger.error(json.dumps(log_data))
```

**2. Metrics Collection:**

```python
from prometheus_client import Counter, Histogram


# Define metrics
tool_calls_total = Counter(
    'mcp_tool_calls_total',
    'Total number of tool calls',
    ['tool_name', 'status']
)

tool_duration = Histogram(
    'mcp_tool_duration_seconds',
    'Tool execution duration',
    ['tool_name']
)


# Use in tool handler
@tool_duration.labels(tool_name=name).time()
async def call_tool(name: str, arguments: dict):
    try:
        result = await self.execute_tool(name, arguments)
        tool_calls_total.labels(tool_name=name, status='success').inc()
        return result
    except Exception as e:
        tool_calls_total.labels(tool_name=name, status='error').inc()
        raise
```

### 6.5. Testing

**1. Unit Tests:**

```python
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.mcp.server import MCPServerTemplate


@pytest.mark.asyncio
async def test_tool_execution():
    # Mock business service
    mock_service = AsyncMock()
    mock_service.do_something.return_value = {"result": "success"}
    
    # Create server
    server = MCPServerTemplate(mock_service)
    
    # Test tool call
    result = await server._handle_your_tool({
        "param1": "test",
        "param2": 10
    })
    
    assert len(result) == 1
    assert "success" in result[0].text
    mock_service.do_something.assert_called_once()
```

**2. Integration Tests:**

```python
from mcp.client import Client
from mcp.client.stdio import stdio_client


@pytest.mark.asyncio
async def test_mcp_server_integration():
    async with stdio_client(
        command="python",
        args=["scripts/run_mcp.py"]
    ) as (read, write):
        async with Client(read, write) as client:
            # Test tool discovery
            tools = await client.list_tools()
            assert len(tools) > 0
            
            # Test tool execution
            result = await client.call_tool(
                "your_tool_name",
                arguments={"param1": "test"}
            )
            assert result is not None
```

### 6.6. Documentation

**Tool Documentation Template:**

```python
Tool(
    name="tool_name",
    description="""
    Brief one-line description.
    
    Detailed explanation:
    - What it does
    - When to use it
    - What it returns
    
    Examples:
    - Example 1: search_documents(query="python tutorial")
    - Example 2: search_documents(query="API docs", top_k=10)
    """,
    inputSchema={...}
)
```

**README for MCP Server:**

```markdown
# Your Service MCP Server

## Available Tools

### tool_name
Description of what this tool does.

**Parameters:**
- `param1` (string, required): Description
- `param2` (integer, optional): Description (default: 10)

**Returns:**
JSON object with...

**Example:**
\`\`\`json
{
  "param1": "example",
  "param2": 5
}
\`\`\`

## Setup

1. Install dependencies: `pip install -r requirements.txt`
2. Configure environment variables
3. Run: `python scripts/run_mcp.py`

## Configuration

See `mcp_config.json` for client configuration.
```

---

## 7. Troubleshooting

### Common Issues

**1. "Tool not found"**
- Verify tool name matches exactly in `list_tools()` and `call_tool()`
- Check tool is returned in `list_tools()` response

**2. "Invalid arguments"**
- Validate JSON Schema in tool definition
- Check required vs optional parameters
- Verify parameter types match schema

**3. "Connection refused"**
- For HTTP transport: Check server is running on correct port
- For stdio: Verify command and args in client config
- Check firewall and network settings

**4. "Timeout"**
- Increase timeout in client configuration
- Optimize business service performance
- Add caching for slow operations

**5. "Authentication failed"**
- Verify API key in environment variables
- Check authentication logic in server
- Ensure client passes auth context

### Debug Mode

```python
import logging

# Enable debug logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# Log all MCP protocol messages
mcp_logger = logging.getLogger("mcp")
mcp_logger.setLevel(logging.DEBUG)
```

---

## 8. Resources

### Official Documentation
- [MCP Specification](https://spec.modelcontextprotocol.io/)
- [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk)
- [MCP Examples](https://github.com/modelcontextprotocol/servers)

### Tools & Libraries
- **mcp** - Python SDK for MCP protocol
- **FastAPI** - For HTTP transport layer
- **aiohttp** - Async HTTP client
- **pydantic** - Data validation

### Community
- [MCP Discord](https://discord.gg/mcp)
- [GitHub Discussions](https://github.com/modelcontextprotocol/specification/discussions)

---

## 9. Checklist for Implementation

Khi implement MCP server cho dự án của bạn:

- [ ] **Architecture Decision**
  - [ ] Chọn mô hình triển khai (Standalone/Embedded/Gateway)
  - [ ] Quyết định transport layer (stdio/HTTP)
  - [ ] Design tool boundaries

- [ ] **Implementation**
  - [ ] Define tool schemas với JSON Schema
  - [ ] Implement tool handlers
  - [ ] Add error handling
  - [ ] Setup logging

- [ ] **Security**
  - [ ] Add authentication/authorization
  - [ ] Implement input validation
  - [ ] Add rate limiting
  - [ ] Sanitize sensitive data

- [ ] **Testing**
  - [ ] Write unit tests cho tool handlers
  - [ ] Integration tests với MCP client
  - [ ] Load testing for performance

- [ ] **Documentation**
  - [ ] Document tool APIs
  - [ ] Write setup instructions
  - [ ] Add usage examples

- [ ] **Deployment**
  - [ ] Containerize with Docker
  - [ ] Setup monitoring & alerts
  - [ ] Configure logging & metrics
  - [ ] Plan for scaling

---

## Kết luận

Template này cung cấp foundation để tích hợp MCP server vào bất kỳ backend service nào. Key takeaways:

1. **MCP là interface chuẩn** giữa AI và business logic
2. **Chọn mô hình phù hợp** với architecture hiện tại
3. **Tool design rõ ràng** giúp AI sử dụng hiệu quả
4. **Security và monitoring** là must-have, không phải nice-to-have
5. **Start simple, iterate** - Bắt đầu với 1-2 tools, mở rộng dần

Customize template này theo nhu cầu cụ thể của dự án!
