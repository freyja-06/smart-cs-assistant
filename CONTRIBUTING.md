# Quick Guide - GitFlow Team Workflow

## 🚀 Bắt đầu nhanh

```bash
# 1. Clone repo (lần đầu)
git clone <repo-url>
cd smart-cs-assistant

# 2. Checkout develop
git checkout develop
git pull origin develop

# 3. Tạo nhánh mới
git checkout -b feat/ten-tinh-nang

# 4. Code → Commit → Push
git add .
git commit -m "feat: mô tả ngắn"
git push origin feat/ten-tinh-nang

# 5. Tạo Merge Request trên GitLab/GitHub
# 6. Chờ review và merge
```

## 📋 Quy tắc vàng

- ❌ **KHÔNG BAO GIỜ** push trực tiếp vào `main` hoặc `develop`
- ✅ Luôn tạo nhánh mới từ `develop` cho mỗi task
- ✅ Tạo MR và chờ review trước khi merge
- ✅ Pull `develop` thường xuyên để tránh conflict
- ✅ Commit message rõ ràng: `feat:`, `fix:`, `docs:`

## 🌳 Cấu trúc nhánh

```
main (stable, chỉ demo/nộp bài)
  ↑
develop (integration)
  ↑
feat/* fix/* docs/* (working branches)
```

## 📝 Convention

**Tên nhánh:**
- `feat/chat-interface`
- `fix/login-bug`
- `docs/sp1-report`

**Commit message:**
- `feat: thêm API endpoint`
- `fix: sửa lỗi validation`
- `docs: cập nhật README`

## 🆘 Help

Chi tiết đầy đủ: [docs/GITFLOW.md](docs/GITFLOW.md)

Có vấn đề? Hỏi trong group chat!
