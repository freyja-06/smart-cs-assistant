#!/bin/bash

echo "🚀 Setting up Smart CS Assistant - Phase 1 Skeleton"
echo ""

# Check if .env exists
if [ ! -f .env ]; then
    echo "📝 Creating .env file from template..."
    cp .env.example .env
    echo "⚠️  Please edit .env and add your API keys!"
    echo ""
fi

# Check if backend/.env exists
if [ ! -f backend/.env ]; then
    echo "📝 Creating backend/.env file..."
    cp backend/.env.example backend/.env
    echo ""
fi

# Check if frontend/.env exists
if [ ! -f frontend/.env ]; then
    echo "📝 Creating frontend/.env file..."
    echo "VITE_API_URL=http://localhost:3000/api/v1" > frontend/.env
    echo ""
fi

echo "✅ Environment files created!"
echo ""
echo "📦 Next steps:"
echo "1. Edit .env and add your OTHER_API_KEY (or use Ollama)"
echo "2. Run: docker-compose up --build"
echo "3. Access:"
echo "   - Frontend: http://localhost:5173"
echo "   - Backend API: http://localhost:3000/api/v1/products"
echo "   - Swagger Docs: http://localhost:3000/api/docs"
echo "   - AI Service: http://localhost:8000/docs"
echo ""
echo "🎉 Ready to start Phase 1!"
