FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core fonts-liberation && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir uv

COPY pyproject.toml uv.lock README.md ./
COPY apps/api ./apps/api
COPY research ./research

RUN uv sync --frozen --no-dev && \
    groupadd --system dealtruth && \
    useradd --system --gid dealtruth --create-home dealtruth && \
    chown -R dealtruth:dealtruth /app

USER dealtruth

EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "dealtruth.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
