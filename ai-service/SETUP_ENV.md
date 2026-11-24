# Thiết lập `.env` cho AI service

File `ai-service/.env` đã được tạo với cấu hình mẫu và **không chứa API key thật**. File này nằm trong `.gitignore`; không commit hoặc chia sẻ file sau khi đã điền key.

## Thiết lập API key

1. Mở `ai-service/.env` bằng editor UTF-8 (VS Code, Notepad++...).
2. Bỏ comment và điền key thật vào dòng:

   ```dotenv
   OTHER_API_KEY=your_actual_key_here
   ```

3. Giữ `EMBEDDING_PROVIDER=shopaikey` nếu đây là provider đã dùng để tạo vector trong DB. Các biến liên quan:

   ```dotenv
   EMBEDDING_PROVIDER=shopaikey
   SHOPAIKEY_EMBEDDING_MODEL=text-embedding-3-small
   EMBEDDING_DIMENSION=768
   OTHER_BASE_URL=https://api.shopaikey.com/v1
   ```

   `DATABASE_URL` đang trỏ tới PostgreSQL local `smart_cs_db`. Nếu thông tin kết nối khác, chỉnh lại tương ứng.

4. Chạy các lệnh từ thư mục `ai-service`, vì `Settings` đọc `.env` theo thư mục làm việc hiện tại:

   ```powershell
   cd ai-service
   py -3 -c "from app.config import get_settings; s=get_settings(); print('provider=', s.embedding_provider, 'model=', s.shopaikey_embedding_model, 'dim=', s.embedding_dimension, 'has_key=', bool(s.other_api_key))"
   ```

   Kết quả cần có `has_key= True`. Lệnh chỉ in trạng thái có key, không in key.

## Kiểm tra embedding thật

Khi key đã được cấu hình, chạy:

```powershell
py -3 -c "import asyncio; from app.core.dependencies import get_embedding_service; r=asyncio.run(get_embedding_service().embed('test')); print('model=', r.get('model'), 'dimensions=', r.get('dimensions'))"
```

Kết quả mong đợi có `dimensions= 768`. Nếu gặp 401, kiểm tra key/quyền truy cập; nếu 429, kiểm tra hạn mức; nếu timeout, kiểm tra mạng và `OTHER_BASE_URL`.

**768 chiều chỉ đảm bảo tương thích kiểu vector, không chứng minh cùng không gian embedding.** Trước khi đánh giá Layer 6, cần xác nhận provider, model, phiên bản model và cấu hình dimension đúng như lúc ingest các vector hiện có trong DB. Không chuyển sang Ollama hoặc local chỉ vì chúng cũng trả về 768 chiều.

## Chạy benchmark

Chỉ chạy sau khi runner được sửa/kiểm thử đầy đủ và embedding đã được xác nhận tương thích:

```powershell
py -3 scripts/benchmark_phase2_final_400.py --with-db-retrieval --embedding-provider default --top-k 5
```

Nếu thiết lập biến môi trường trực tiếp trong PowerShell, biến môi trường sẽ ưu tiên hơn giá trị trong `.env`. Tránh dán key vào terminal được ghi log; đặt key trong file `.env` cục bộ là lựa chọn thuận tiện hơn cho môi trường phát triển.
