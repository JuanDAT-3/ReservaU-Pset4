# Imagen de la API ReservaU (FastAPI + Uvicorn).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    ENTORNO=dev

# El pipeline pasa el SHA del commit para que GET /health lo informe.
ARG COMMIT_SHA=local
ENV COMMIT_SHA=${COMMIT_SHA}

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

RUN useradd --create-home reservau
USER reservau

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-m", "adaptadores.salud_contenedor"]

# Render y docker compose definen PORT; exec deja a Uvicorn como PID 1 para recibir SIGTERM.
CMD ["sh", "-c", "exec uvicorn adaptadores.servidor:app --host 0.0.0.0 --port ${PORT}"]
