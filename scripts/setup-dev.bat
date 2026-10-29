@echo off
echo 🚀 Setting up Smart CS Assistant - Phase 1 Skeleton
echo.

REM Check if .env exists
if not exist .env (
    echo 📝 Creating .env file from template...
    copy .env.example .env
    echo ⚠️  Please edit .env and add your API keys!
    echo.
)

REM Check if backend/.env exists
if not exist backend\.env (
    echo 📝 Creating backend/.env file...
    copy backend\.env.example backend\.env
    echo.
)

REM Check if frontend/.env exists
if not exist frontend\.env (
    echo 📝 Creating frontend/.env file...
    echo VITE_API_URL=http://localhost:3000/api/v1 > frontend\.env
    echo.
)

echo ✅ Environment files created!
echo.
echo 📦 Next steps:
echo 1. Edit .env and add your OTHER_API_KEY (or use Ollama)
echo 2. Run: docker-compose up --build
echo 3. Access:
echo    - Frontend: http://localhost:5173
echo    - Backend API: http://localhost:3000/api/v1/products
echo    - Swagger Docs: http://localhost:3000/api/docs
echo    - AI Service: http://localhost:8000/docs
echo.
echo 🎉 Ready to start Phase 1!
pause
