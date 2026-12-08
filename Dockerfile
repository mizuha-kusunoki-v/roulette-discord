FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[bot]" \
    && rm -rf /app/src /app/build

# 非 root ユーザーで動かす。データは /data (compose でボリュームをつなぐ)
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown 10001:10001 /data
USER 10001:10001

ENV DATA_DIR=/data
VOLUME ["/data"]

CMD ["python", "-m", "roulette_bot"]
