.PHONY: help install dev-install test lint format clean run docker-build docker-up docker-down

help:
	@echo "Available commands:"
	@echo "  make install       - Install production dependencies"
	@echo "  make dev-install   - Install development dependencies"
	@echo "  make test          - Run tests"
	@echo "  make lint          - Run linting checks"
	@echo "  make format        - Format code with black and isort"
	@echo "  make clean         - Clean build artifacts"
	@echo "  make run           - Run the application"
	@echo "  make docker-build  - Build Docker image"
	@echo "  make docker-up     - Start Docker containers"
	@echo "  make docker-down   - Stop Docker containers"

install:
	cd ai-service && pip install -r requirements.txt

dev-install:
	cd ai-service && pip install -r requirements.txt
	pip install black isort flake8 pytest pytest-cov pre-commit
	pre-commit install

test:
	cd ai-service && pytest tests/ -v --cov=app --cov-report=term-missing

lint:
	cd ai-service && flake8 app tests
	cd ai-service && black --check app tests
	cd ai-service && isort --check-only app tests

format:
	cd ai-service && black app tests
	cd ai-service && isort app tests

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name "*.egg-info" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	find . -type d -name "htmlcov" -exec rm -rf {} +
	find . -type f -name ".coverage" -delete
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete

run:
	cd ai-service && python -m app.main

docker-build:
	docker-compose build

docker-up:
	docker-compose up -d

docker-down:
	docker-compose down
