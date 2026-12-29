FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ORAF_ENVIRONMENT=production \
    ORAF_CORS_ORIGINS=[] \
    ORAF_HOST=0.0.0.0

WORKDIR /srv/oraf
COPY pyproject.toml ./
# Keep dependency installation cached independently of application edits.
RUN --mount=type=cache,target=/root/.cache/pip \
    python -c "import tomllib; print(*tomllib.load(open('pyproject.toml','rb'))['project']['dependencies'], sep='\n')" > /tmp/runtime.txt \
    && python -m pip install --only-binary=:all: -r /tmp/runtime.txt \
    && rm /tmp/runtime.txt

RUN groupadd --gid 10001 oraf \
    && useradd --uid 10001 --gid oraf --no-create-home --shell /usr/sbin/nologin oraf
COPY app/ ./app/
COPY alembic.ini ./
COPY migrations/ ./migrations/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('ORAF_PORT', '8000') + '/health/live', timeout=2).close()"]
CMD ["python", "-m", "app.main"]
