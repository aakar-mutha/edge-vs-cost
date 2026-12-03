# Reproducible environment for the synthetic replication of the bar-backtest permutation audit.
#
#   docker build -t edge-vs-cost .
#   docker run --rm edge-vs-cost
#
# The default command runs the synthetic pipeline only; the NSE vendor data needed for the
# real-data experiments is not distributed (see README).
FROM python:3.12-slim

# uv pinned to the version that wrote uv.lock, for a reproducible image.
COPY --from=ghcr.io/astral-sh/uv:0.8.0 /uv /uvx /usr/local/bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ make \
    && rm -rf /var/lib/apt/lists/*

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_FROZEN=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY . .

RUN make -C cpp \
    && uv sync --frozen --extra dev

CMD ["uv", "run", "python", "scripts/paper/run_all.py", "--mode", "synthetic", "--fast"]
