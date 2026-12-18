# syntax=docker/dockerfile:1
FROM python:3.12.16-slim-trixie AS builder
WORKDIR /build
COPY requirements.txt .
# Le venv est créé sans pip : inutile à l'exécution, l'image finale est plus légère
RUN python -m venv --without-pip /opt/venv \
    && pip --python /opt/venv/bin/python install --no-cache-dir -r requirements.txt

FROM python:3.12.16-slim-trixie
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY app.py .
# Après les couches lourdes : changer de version ne réinstalle pas les dépendances
ARG APP_VERSION=1.0.0
ENV APP_VERSION=$APP_VERSION
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=8s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=7)"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--no-control-socket", "--access-logfile", "-", "app:app"]
