FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8501

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py cliente.py ./

# Versión de la web: el pipeline pasa el SHA y humo la compara en /app/static/version.txt
ARG COMMIT_SHA=local
RUN mkdir static && echo "$COMMIT_SHA" > static/version.txt

RUN useradd --create-home reservau
USER reservau

EXPOSE 8501
# API_URL se configura en cada entorno (docker compose, Render); sin ella, el cliente usa http://localhost:8000.
CMD ["sh", "-c", "exec streamlit run app.py --server.port=${PORT} --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false --client.toolbarMode=viewer --server.enableStaticServing=true"]
