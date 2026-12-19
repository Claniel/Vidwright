# Vidwright in a container: docker build -t vidwright . && docker run --rm -v "$PWD:/work" vidwright make shots.json
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[yaml]" && python -m playwright install --with-deps chromium
ENV VIDWRIGHT_CACHE=/cache
WORKDIR /work
ENTRYPOINT ["vidwright"]
