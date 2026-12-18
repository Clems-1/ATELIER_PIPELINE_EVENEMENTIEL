# syntax=docker/dockerfile:1

# ---- Stage 1 « builder » : installe les dépendances dans un virtualenv ----
FROM python:3.12.16-slim-trixie AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ---- Stage 2 final : seulement le venv et worker.py (pas de pip cache, pas d'outils de build) ----
FROM python:3.12.16-slim-trixie
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
# Utilisateur non-root d'UID fixe 10001 (-l : évite un gros fichier lastlog avec un UID élevé)
RUN useradd -l -u 10001 -M -s /usr/sbin/nologin worker
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY worker.py .
USER 10001
EXPOSE 9100
# Sain = le serveur de métriques répond (il démarre en premier dans main())
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9100/metrics', timeout=2)"]
CMD ["python", "worker.py"]