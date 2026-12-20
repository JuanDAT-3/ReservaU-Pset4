"""Entrada de Uvicorn: uvicorn adaptadores.servidor:app --host 0.0.0.0 --port 8000."""
from adaptadores.api import crear_app

app = crear_app()
