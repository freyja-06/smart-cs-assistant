# Setup script for Windows
# Smart CS Assistant Setup

Write-Host "================================" -ForegroundColor Cyan
Write-Host "Smart CS Assistant Setup" -ForegroundColor Cyan
Write-Host "================================" -ForegroundColor Cyan
Write-Host ""

# Check Python version
Write-Host "[1/7] Checking Python version..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1 | Select-String -Pattern "Python (\d+\.\d+)" | ForEach-Object { $_.Matches.Groups[1].Value }
    if ([version]$pythonVersion -lt [version]"3.9") {
        Write-Host "Error: Python 3.9 or higher is required. Found: $pythonVersion" -ForegroundColor Red
        exit 1
    }
    Write-Host "Python version OK: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "Error: Python not found. Please install Python 3.9 or higher." -ForegroundColor Red
    exit 1
}
Write-Host ""

# Create virtual environment
Write-Host "[2/7] Creating virtual environment..." -ForegroundColor Yellow
Set-Location ai-service
if (-not (Test-Path ".venv")) {
    python -m venv .venv
    Write-Host "Virtual environment created" -ForegroundColor Green
} else {
    Write-Host "Virtual environment already exists" -ForegroundColor Green
}
Write-Host ""

# Activate virtual environment
Write-Host "[3/7] Activating virtual environment..." -ForegroundColor Yellow
& .venv\Scripts\Activate.ps1
Write-Host "Virtual environment activated" -ForegroundColor Green
Write-Host ""

# Upgrade pip
Write-Host "[4/7] Upgrading pip..." -ForegroundColor Yellow
python -m pip install --upgrade pip
Write-Host ""

# Install dependencies
Write-Host "[5/7] Installing dependencies..." -ForegroundColor Yellow
pip install -r requirements.txt
Write-Host ""

# Setup environment file
Write-Host "[6/7] Setting up environment file..." -ForegroundColor Yellow
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env file. Please edit it with your API keys." -ForegroundColor Green
} else {
    Write-Host ".env file already exists" -ForegroundColor Green
}
Write-Host ""

# Install pre-commit hooks
Write-Host "[7/7] Installing pre-commit hooks..." -ForegroundColor Yellow
Set-Location ..
pip install pre-commit
pre-commit install
Write-Host ""

Write-Host "================================" -ForegroundColor Cyan
Write-Host "Setup Complete!" -ForegroundColor Cyan
Write-Host "================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Yellow
Write-Host "1. Edit ai-service\.env with your API keys"
Write-Host "2. Activate virtual environment: cd ai-service; .venv\Scripts\Activate.ps1"
Write-Host "3. Run the application: python -m app.main"
Write-Host ""
Write-Host "For development:" -ForegroundColor Yellow
Write-Host "  - Run tests: pytest tests/"
Write-Host "  - Format code: black app tests"
Write-Host "  - Check lint: flake8 app tests"
Write-Host ""
