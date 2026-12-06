# Thiết lập `.env` cho AI service

File `ai-service/.env` đã được tạo với cấu hình mẫu và **không chứa API key thật**. File này nằm trong `.gitignore`; không commit hoặc chia sẻ file sau khi đã điền key.

## Thiết lập API key

AI service dùng **hai bộ credential độc lập**:

| Mục đích | Biến | Ghi chú |
| :--- | :--- | :--- |
| LLM | `OTHER_API_KEY`, `OTHER_BASE_URL` | Chỉ dùng cho `LLM_PROVIDER=other` (OpenAI-compatible) |
| LLM reasoning | `LLM_REASONING_EFFORT` | `none`/`low`/`medium`/`high`/`max`/`xhigh`; để trống = mặc định provider |
| Embedding | `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL` | Tách riêng khỏi LLM |

Nếu `EMBEDDING_API_KEY` / `EMBEDDING_BASE_URL` để trống, service sẽ fallback về `OTHER_*` và ghi warning để tương thích cấu hình cũ. Nên set riêng để tránh vô tình dùng nhầm key.

1. Mở `ai-service/.env` bằng editor UTF-8 (VS Code, Notepad++...).
2. Điền credential cho LLM:

   ```dotenv
   LLM_PROVIDER=other
   OTHER_API_KEY=your_llm_key_here
   OTHER_BASE_URL=https://api.shopaikey.com/v1
   OTHER_MODEL=gpt-4o-mini
   LLM_REASONING_EFFORT=none
   ```

   Với DeepSeek Flash, `LLM_REASONING_EFFORT=none` tắt Thinking Mode; `low`/`high`/`max` bật suy luận. Để trống nếu muốn dùng mặc định của provider (DeepSeek Flash mặc định `high`). Đổi biến này cần restart `ai-service`.

3. Giữ `EMBEDDING_PROVIDER=shopaikey` nếu đây là provider đã dùng để tạo vector trong DB. Điền credential embedding riêng:

   ```dotenv
   EMBEDDING_PROVIDER=shopaikey
   SHOPAIKEY_EMBEDDING_MODEL=text-embedding-3-small
   EMBEDDING_DIMENSION=768
   EMBEDDING_API_KEY=your_embedding_key_here
   EMBEDDING_BASE_URL=https://api.shopaikey.com/v1
   ```

   `DATABASE_URL` đang trỏ tới PostgreSQL local `smart_cs_db`. Nếu thông tin kết nối khác, chỉnh lại tương ứng.

4. Chạy các lệnh từ thư mục `ai-service`, vì `Settings` đọc `.env` theo thư mục làm việc hiện tại:

   ```powershell
   cd ai-service
   py -3 -c "from app.config import get_settings; s=get_settings(); print('provider=', s.embedding_provider, 'model=', s.shopaikey_embedding_model, 'dim=', s.embedding_dimension, 'has_llm_key=', bool(s.other_api_key), 'has_embedding_key=', bool(s.embedding_api_key or s.other_api_key))"
   ```

   Kết quả cần có `has_embedding_key= True`. Lệnh chỉ in trạng thái có key, không in key.

## Kiểm tra embedding thật

Khi key đã được cấu hình, chạy:

```powershell
py -3 -c "import asyncio; from app.core.dependencies import get_embedding_service; r=asyncio.run(get_embedding_service().embed('test')); print('model=', r.get('model'), 'dimensions=', r.get('dimensions'))"
```

Kết quả mong đợi có `dimensions= 768`. Nếu gặp 401, kiểm tra `EMBEDDING_API_KEY`/quyền truy cập; nếu 429, kiểm tra hạn mức; nếu timeout, kiểm tra mạng và `EMBEDDING_BASE_URL`.

**768 chiều chỉ đảm bảo tương thích kiểu vector, không chứng minh cùng không gian embedding.** Trước khi đánh giá Layer 6, cần xác nhận provider, model, phiên bản model và cấu hình dimension đúng như lúc ingest các vector hiện có trong DB. Không chuyển sang Ollama hoặc local chỉ vì chúng cũng trả về 768 chiều.

## Chạy benchmark

Chỉ chạy sau khi runner được sửa/kiểm thử đầy đủ và embedding đã được xác nhận tương thích:

```powershell
py -3 scripts/benchmark_phase2_final_400.py --with-db-retrieval --embedding-provider default --top-k 5
```

Nếu thiết lập biến môi trường trực tiếp trong PowerShell, biến môi trường sẽ ưu tiên hơn giá trị trong `.env`. Tránh dán key vào terminal được ghi log; đặt key trong file `.env` cục bộ là lựa chọn thuận tiện hơn cho môi trường phát triển.
