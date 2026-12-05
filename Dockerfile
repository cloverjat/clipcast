FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY clipcast ./clipcast
RUN pip install --no-cache-dir ".[all]"
WORKDIR /data
ENTRYPOINT ["clipcast"]
CMD ["post", "--loop"]
