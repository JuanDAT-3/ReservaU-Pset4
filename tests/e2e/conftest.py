"""Configuración y fixtures para pruebas de punta a punta (e2e) contra Docker Compose."""

import os
import time
import uuid
from datetime import date, timedelta

import httpx
import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "e2e: pruebas de punta a punta contra la API levantada con Docker Compose",
    )


def _resolver_api_url() -> str:
    return (os.getenv("API_URL") or os.getenv("BASE_URL") or "http://localhost:8000").rstrip("/")


@pytest.fixture(scope="session")
def api_url() -> str:
    return _resolver_api_url()


@pytest.fixture(scope="session")
def cliente_http(api_url: str):
    """Cliente HTTP real que verifica disponibilidad de /health antes de ejecutar los flujos."""
    limite = time.monotonic() + 20.0
    ultimo_error = None
    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        while time.monotonic() < limite:
            try:
                resp = client.get("/health")
                if resp.status_code == 200:
                    break
                ultimo_error = f"HTTP {resp.status_code}: {resp.text}"
            except httpx.HTTPError as exc:
                ultimo_error = str(exc)
            time.sleep(0.5)
        else:
            pytest.fail(f"La API en {api_url}/health no respondió a tiempo para pruebas e2e: {ultimo_error}")
        yield client


def fecha_unica() -> str:
    """Genera una fecha futura única para evitar colisiones entre ejecuciones sobre PostgreSQL."""
    desplazamiento = (uuid.uuid4().int % 2500) + 1
    return (date(2028, 1, 1) + timedelta(days=desplazamiento)).isoformat()


def clave_unica(prefijo: str = "e2e") -> str:
    return f"{prefijo}-{uuid.uuid4().hex[:12]}"
