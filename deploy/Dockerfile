FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    PYTHONPATH=/opt/kai/src \
    KAI_DATA_DIR=/var/lib/kai

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 kai \
    && useradd --uid 10001 --gid kai --home-dir /home/kai --create-home kai \
    && install -d -o kai -g kai /var/lib/kai

WORKDIR /opt/kai
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir '.[voice]'

USER kai:kai
EXPOSE 8765
STOPSIGNAL SIGTERM
CMD ["kai-backend"]
