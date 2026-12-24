# The API and nothing else: no wallet, no working state (see .dockerignore).
#   docker build -t gantang-api . && docker run --rm -p 127.0.0.1:8080:8080 gantang-api
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app
# The health check starts a new Python each time, so the standard library is compiled once here.
RUN python -m compileall -q -j0 /usr/local/lib/python3.12
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-cache
COPY . .
RUN python -m compileall -q app.py teras servis

USER 65534:65534
EXPOSE 8080
HEALTHCHECK --interval=120s --timeout=5s --start-period=30s --start-interval=2s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]
CMD ["python", "app.py"]
