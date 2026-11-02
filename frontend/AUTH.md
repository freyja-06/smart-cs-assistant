# Auth thật và CRUD Products

## Chạy frontend
Backend phải chạy tại http://localhost:3000 và database đã seed.
Mở frontend qua http://localhost:5173 để khớp CORS backend.
Trong .env.local:
```dotenv
VITE_API_URL=http://localhost:3000/api/v1
VITE_MOCK_AUTH=false
VITE_MOCK_CHAT=true
```
Chạy npm.cmd run dev. Không có tài khoản/mật khẩu thật được nhúng trong frontend.
Admin dùng tài khoản được backend seed; đăng ký mới luôn là khách hàng.
Sau khi đổi biến môi trường, khởi động lại Vite nếu cần.

## Contract backend
- POST /auth/login: { email, password }.
- Response: { access_token, user: { id, email, fullName, role } }.
- services/auth.ts chuyển fullName thành full_name và thêm token_type: 'bearer' cho store nội bộ.
- POST /auth/register: { fullName, email, password }; không gửi role hoặc confirmation.
- Đăng ký thành công hiển thị liên kết đăng nhập với email đã điền; không tự đăng nhập bằng response đăng ký.
- Họ tên tối đa 255 ký tự; mật khẩu đăng ký 8–72 ký tự.
- JWT tự gắn bằng Axios. 401 của phiên hiện tại đăng xuất; 403 không đăng xuất.
- Đăng xuất/đổi phiên xóa React Query cache. Mock và real localStorage được tách riêng.
- Backend chưa có forgot-password: ẩn liên kết ở chế độ thật, route trực tiếp hiển thị thông báo chưa khả dụng.
- Mock Auth còn là fixture phát triển opt-in, mặc định tắt; production luôn dùng API thật.

## Products
/admin/products và /products cùng dùng src/pages/ProductList.tsx.
Khách hàng chỉ xem; admin có modal thêm/sửa và xác nhận xóa. Backend vẫn là nơi thực thi phân quyền.
- GET /products trả { data, total }, tải qua useQuery; lọc category/tên/model/hãng ở frontend.
- POST /products và PATCH /products/:id gửi modelCode, name, category, manufacturer, description.
- DELETE /products/:id trả 204; không đọc body.
- Category: washing_machine, air_conditioner, fryer, network_device.
- Mã model 1–100 ký tự; tên 1–255; nhà sản xuất tối đa 255; description có thể để trống.
- Giá trị nullable từ API được chuyển thành chuỗi rỗng trong form.
- useMutation khóa thao tác khi đang gửi; thành công invalidate ['products'].
- Hiển thị lỗi mạng, 400/401/403/404/409/429. 409 gồm trùng model hoặc bị ticket tham chiếu.
- Modal native dialog giữ focus bên trong, Escape đóng khi không gửi, khôi phục focus khi đóng.
- Không tạo dữ liệu seed từ frontend, không tự thêm sản phẩm minh họa.

## Kiểm tra
```powershell
npx.cmd tsc --noEmit -p tsconfig.app.json
npx.cmd tsc --noEmit -p tsconfig.node.json
npm.cmd run lint
npm.cmd test
npm.cmd run build
```
tsconfig.json gốc là solution references; chạy từng config để thực sự kiểm tra app và Vite config.
Browser acceptance: login admin/user, refresh phiên, user bị chuyển khỏi /admin/*, danh sách 10 seed,
lọc category, form trống, create/edit/delete sản phẩm kiểm thử riêng, lỗi trùng model, đăng ký email trùng.
Chỉ xóa dữ liệu kiểm thử do chính mình tạo; không sửa/xóa seed khi kiểm tra.

## Chat
VITE_MOCK_CHAT=true giữ chat demo trong development độc lập với Auth thật.
Giao diện vẫn ghi Bản demo. Chưa ghép API AI; production không sinh câu trả lời mock.
