FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    HOME=/tmp

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --upgrade pip \
    && pip install matplotlib pillow numpy \
    && mkdir -p /work \
    && chown 65534:65534 /work

USER 65534:65534
WORKDIR /work

CMD ["python3", "--version"]
