FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY ai-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Build from the repository root so the shared contract is in the image.
COPY ai-service/ .
COPY contracts/ /contracts/

# Create non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import requests; requests.get('http://localhost:8000/health')"

# Run application
# app/main.py exposes a module-level `app = FastAPI(...)` with no `if __name__ == "__main__"`
# entrypoint (its own docstring prescribes `uvicorn app.main:app --reload`), so `python -m
# app.main` would import the module and exit immediately without ever binding port 8000,
# causing the HEALTHCHECK above to fail forever. Must run via the uvicorn ASGI server.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
