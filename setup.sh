#!/bin/bash

# Setup script for Smart CS Assistant
# This script automates the initial setup process

set -e

echo "================================"
echo "Smart CS Assistant Setup"
echo "================================"
echo ""

# Check Python version
echo "[1/7] Checking Python version..."
python_version=$(python3 --version 2>&1 | awk '{print $2}')
required_version="3.9"

if [ "$(printf '%s\n' "$required_version" "$python_version" | sort -V | head -n1)" != "$required_version" ]; then
    echo "Error: Python $required_version or higher is required. Found: $python_version"
    exit 1
fi
echo "Python version OK: $python_version"
echo ""

# Create virtual environment
echo "[2/7] Creating virtual environment..."
cd ai-service
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
    echo "Virtual environment created"
else
    echo "Virtual environment already exists"
fi
echo ""

# Activate virtual environment
echo "[3/7] Activating virtual environment..."
source .venv/bin/activate
echo "Virtual environment activated"
echo ""

# Upgrade pip
echo "[4/7] Upgrading pip..."
pip install --upgrade pip
echo ""

# Install dependencies
echo "[5/7] Installing dependencies..."
pip install -r requirements.txt
echo ""

# Setup environment file
echo "[6/7] Setting up environment file..."
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "Created .env file. Please edit it with your API keys."
else
    echo ".env file already exists"
fi
echo ""

# Install pre-commit hooks
echo "[7/7] Installing pre-commit hooks..."
cd ..
pip install pre-commit
pre-commit install
echo ""

echo "================================"
echo "Setup Complete!"
echo "================================"
echo ""
echo "Next steps:"
echo "1. Edit ai-service/.env with your API keys"
echo "2. Activate virtual environment: cd ai-service && source .venv/bin/activate"
echo "3. Run the application: python -m app.main"
echo "4. Or use: make run"
echo ""
echo "For development:"
echo "  - Run tests: make test"
echo "  - Format code: make format"
echo "  - Check lint: make lint"
echo ""
