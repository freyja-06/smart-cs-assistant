# Quy ước GitFlow - Smart CS Assistant

**Team:** 5 thành viên  
**Mô hình:** GitFlow rút gọn (phù hợp cho dự án học kỳ)  
**Nguyên tắc:** Không ai được push trực tiếp vào `main` hoặc `develop`

---

## 1. Cấu trúc nhánh

| Nhánh | Vai trò | Ai được push trực tiếp? | Merge từ đâu? |
|-------|---------|-------------------------|---------------|
| `main` | Phiên bản ổn định để demo và nộp bài cuối kỳ | ❌ Không ai | Merge từ `develop` qua MR |
| `develop` | Nhánh tích hợp code của cả nhóm | ❌ Không ai | Merge từ `feat/*`, `fix/*`, `docs/*` qua MR |
| `feat/*` | Phát triển tính năng mới | ✅ Developer phụ trách | Branch từ `develop` |
| `fix/*` | Sửa lỗi | ✅ Thành viên phụ trách | Branch từ `develop` |
| `docs/*` | Tài liệu, báo cáo SP1, dataset manual | ✅ BA/QA phụ trách | Branch từ `develop` |

---

## 2. Workflow chuẩn

### 2.1. Bắt đầu làm việc mới

```bash
# 1. Đảm bảo develop mới nhất
git checkout develop
git pull origin develop

# 2. Tạo nhánh feature/fix/docs mới
git checkout -b feat/ten-tinh-nang    # Ví dụ: feat/chat-interface
# hoặc
git checkout -b fix/ten-loi           # Ví dụ: fix/login-validation
# hoặc
git checkout -b docs/ten-tai-lieu     # Ví dụ: docs/sp1-report
```

### 2.2. Làm việc trên nhánh của bạn

```bash
# Commit thường xuyên với message rõ ràng
git add .
git commit -m "feat: thêm giao diện chat"

# Push lên remote
git push origin feat/ten-tinh-nang
```

### 2.3. Tạo Merge Request (MR)

1. **Trên GitLab/GitHub:** Tạo MR từ nhánh của bạn → `develop`
2. **Tiêu đề MR:** `[FEAT/FIX/DOCS] Mô tả ngắn gọn`
3. **Mô tả:** 
   - Tính năng gì được thêm/sửa?
   - Đã test chưa? Kết quả thế nào?
   - Screenshots (nếu có UI)
4. **Assign reviewer:** Ít nhất 1 thành viên khác review code
5. **Chờ approve** trước khi merge

### 2.4. Merge vào develop

```bash
# Sau khi MR được approve:
# - Trên GitLab/GitHub: Click "Merge" button
# - Xóa nhánh feature sau khi merge (để giữ repo gọn)
```

### 2.5. Cập nhật nhánh local

```bash
# Sau khi merge, cập nhật develop
git checkout develop
git pull origin develop

# Xóa nhánh local đã merge (optional)
git branch -d feat/ten-tinh-nang
```

---

## 3. Quy ước đặt tên

### 3.1. Tên nhánh

```
feat/chat-interface
feat/user-authentication
fix/database-connection
fix/api-response-error
docs/sp1-report
docs/dataset-preparation
```

**Lưu ý:** Dùng lowercase và dấu gạch ngang `-` thay vì underscore `_`

### 3.2. Commit message

Format: `<type>: <mô tả ngắn>`

**Types:**
- `feat:` - Tính năng mới
- `fix:` - Sửa lỗi
- `docs:` - Cập nhật tài liệu
- `refactor:` - Refactor code (không thay đổi chức năng)
- `test:` - Thêm/sửa test
- `chore:` - Các task khác (setup, config, etc.)

**Ví dụ:**
```
feat: thêm API endpoint cho chat
fix: sửa lỗi validation input user
docs: cập nhật hướng dẫn cài đặt
refactor: tối ưu hóa query database
```

---

## 4. Xử lý conflict

```bash
# 1. Update nhánh develop mới nhất
git checkout develop
git pull origin develop

# 2. Quay lại nhánh của bạn và merge develop vào
git checkout feat/ten-tinh-nang
git merge develop

# 3. Giải quyết conflicts (nếu có)
# - Mở file conflict trong editor
# - Chọn code giữ lại
# - Xóa các markers: <<<<<<, ======, >>>>>>

# 4. Commit merge
git add .
git commit -m "merge: resolve conflicts with develop"
git push origin feat/ten-tinh-nang
```

---

## 5. Release vào main (Demo/Nộp bài)

**Chỉ thực hiện khi:**
- Hoàn thành sprint/milestone
- Tất cả features trong `develop` đã được test kỹ
- Sẵn sàng demo cho giảng viên

```bash
# 1. Tạo MR từ develop → main
# 2. Review kỹ bởi TOÀN BỘ team
# 3. Merge và tag version

git checkout main
git pull origin main
git tag -a v1.0.0 -m "Release Sprint 1"
git push origin v1.0.0
```

---

## 6. Checklist trước khi tạo MR

- [ ] Code chạy được trên máy local
- [ ] Đã test các tính năng mới/sửa
- [ ] Không có file `.env` hoặc credentials trong commit
- [ ] Commit message rõ ràng
- [ ] Code được format đúng chuẩn (PEP8 cho Python)
- [ ] Không có `print()` debug hoặc code thừa
- [ ] Đã update documentation (nếu cần)

---

## 7. Vai trò và trách nhiệm

| Vai trò | Trách nhiệm Git |
|---------|----------------|
| **Developer** | Tạo `feat/*`, `fix/*` branches, code, tạo MR |
| **Reviewer** | Review code, comment, approve/reject MR |
| **BA/QA** | Tạo `docs/*` branches, viết tài liệu, test |
| **Team Lead** | Merge MR, giải quyết conflicts lớn, quản lý release |

---

## 8. Tips & Best Practices

### ✅ NÊN:
- Commit nhỏ và thường xuyên
- Pull `develop` thường xuyên để tránh conflict lớn
- Viết commit message rõ ràng
- Test trước khi tạo MR
- Review code của người khác tích cực

### ❌ KHÔNG NÊN:
- Push trực tiếp vào `main` hoặc `develop`
- Commit file `.env` hoặc credentials
- Commit code không chạy được
- Tạo MR quá lớn (>500 lines changed)
- Merge MR của chính mình mà không có review

---

## 9. Troubleshooting

### "Làm sao undo commit?"

```bash
# Undo commit gần nhất (giữ lại changes)
git reset --soft HEAD~1

# Undo commit và xóa changes
git reset --hard HEAD~1  # ⚠️ NGUY HIỂM
```

### "Làm sao lấy code mới nhất từ develop vào nhánh của tôi?"

```bash
git checkout develop
git pull origin develop
git checkout feat/my-feature
git merge develop
```

### "Tôi push nhầm file .env rồi!"

```bash
# Xóa file khỏi Git (giữ lại local)
git rm --cached .env
git commit -m "chore: remove .env from git"
git push origin feat/my-feature

# Thêm .env vào .gitignore
echo ".env" >> .gitignore
```

### "Nhánh của tôi quá cũ so với develop"

```bash
git checkout develop
git pull origin develop
git checkout feat/my-feature
git rebase develop  # hoặc git merge develop
```

---

## 10. Liên hệ

**Câu hỏi về Git?** Hỏi trong group chat hoặc liên hệ Team Lead.

**Conflict không giải quyết được?** Gọi họp mini team để cùng resolve.

---

**Cập nhật:** 21/10/2026  
**Version:** 1.0
