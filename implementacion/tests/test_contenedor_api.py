"""Pruebas del contenedor de la API: Dockerfile, HEALTHCHECK y arranque con Uvicorn."""

import importlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adaptadores import salud_contenedor

RAIZ = Path(__file__).resolve().parents[1]
DOCKERFILE = (RAIZ / "Dockerfile").read_text(encoding="utf-8")


def _instrucciones(nombre: str) -> list[str]:
    patron = rf"^{nombre}\s+(.+?)(?<!\\)$"
    return [m.group(1) for m in re.finditer(patron, DOCKERFILE, flags=re.MULTILINE | re.DOTALL)]


# --- Dockerfile -----------------------------------------------------------

def test_dockerfile_usa_python_312_slim():
    assert _instrucciones("FROM") == ["python:3.12-slim"]


def test_dockerfile_arranca_uvicorn_con_el_puerto_de_la_variable_port():
    (cmd,) = _instrucciones("CMD")
    assert "uvicorn adaptadores.servidor:app" in cmd
    assert "--host 0.0.0.0" in cmd
    assert "--port ${PORT}" in cmd
    assert "exec uvicorn" in cmd, "Uvicorn debe ser PID 1 para recibir SIGTERM"
    assert "simulacion.py" not in cmd


def test_dockerfile_instala_solo_dependencias_de_produccion():
    instalaciones = [r for r in _instrucciones("RUN") if "pip install" in r]
    assert instalaciones == ["pip install --no-cache-dir -r requirements.txt"]
    produccion = (RAIZ / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "fastapi" in produccion and "uvicorn" in produccion
    assert "pytest" not in produccion and "httpx" not in produccion


def test_dockerfile_no_ejecuta_como_root():
    usuarios = _instrucciones("USER")
    assert usuarios and usuarios[-1] not in {"root", "0"}


def test_dockerfile_expone_8000_y_recibe_el_commit_como_argumento():
    assert _instrucciones("EXPOSE") == ["8000"]
    assert "COMMIT_SHA=local" in _instrucciones("ARG")
    assert any("COMMIT_SHA=${COMMIT_SHA}" in e for e in _instrucciones("ENV"))


def test_dockerfile_declara_healthcheck_contra_health():
    (chequeo,) = _instrucciones("HEALTHCHECK")
    assert "adaptadores.salud_contenedor" in chequeo


def test_dockerignore_excluye_pruebas_pero_no_las_dependencias():
    ignorados = (RAIZ / ".dockerignore").read_text(encoding="utf-8").split()
    assert "tests/" in ignorados
    assert "requirements-dev.txt" in ignorados
    assert "requirements.txt" not in ignorados


# --- Módulo de arranque de Uvicorn ---------------------------------------

def test_servidor_expone_app_con_entorno_y_commit_del_contenedor(monkeypatch):
    monkeypatch.setenv("ENTORNO", "produccion")
    monkeypatch.setenv("COMMIT_SHA", "0123abcd")
    servidor = importlib.reload(importlib.import_module("adaptadores.servidor"))

    with TestClient(servidor.app) as cliente:
        respuesta = cliente.get("/health")

    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok", "entorno": "produccion", "commit": "0123abcd"}


# --- Comprobación de salud del HEALTHCHECK -------------------------------

class _ApiFalsa(BaseHTTPRequestHandler):
    codigo = 200
    cuerpo: bytes = b"{}"

    def do_GET(self):  # noqa: N802 - nombre exigido por BaseHTTPRequestHandler
        self.send_response(self.codigo)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.cuerpo)

    def log_message(self, *_args):
        pass


@pytest.fixture
def api_falsa():
    """Servidor HTTP local cuyo código y cuerpo de /health controla cada prueba."""
    servidor = HTTPServer(("127.0.0.1", 0), _ApiFalsa)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()

    def configurar(codigo: int, cuerpo) -> str:
        _ApiFalsa.codigo = codigo
        _ApiFalsa.cuerpo = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
        return f"http://127.0.0.1:{servidor.server_port}/health"

    yield configurar
    servidor.shutdown()
    servidor.server_close()


def test_salud_ok_cuando_health_responde_estado_ok(api_falsa):
    url = api_falsa(200, {"estado": "ok", "entorno": "dev", "commit": "abc"})
    assert salud_contenedor.api_saludable(url) is True


@pytest.mark.parametrize(
    ("codigo", "cuerpo"),
    [
        (500, {"error": "Error interno del servidor"}),
        (200, {"estado": "degradado"}),
        (200, b"no es json"),
        (200, ["ok"]),
    ],
)
def test_salud_falla_con_respuestas_no_saludables(api_falsa, codigo, cuerpo):
    assert salud_contenedor.api_saludable(api_falsa(codigo, cuerpo)) is False


def test_salud_falla_si_la_api_no_escucha():
    with HTTPServer(("127.0.0.1", 0), _ApiFalsa) as libre:
        puerto = libre.server_port
    assert salud_contenedor.api_saludable(f"http://127.0.0.1:{puerto}/health", timeout=1) is False


def test_url_de_salud_usa_la_variable_port(monkeypatch):
    monkeypatch.setenv("PORT", "10000")
    assert salud_contenedor.url_salud() == "http://127.0.0.1:10000/health"
    monkeypatch.delenv("PORT")
    assert salud_contenedor.url_salud() == "http://127.0.0.1:8000/health"


def test_main_devuelve_codigo_de_salida_para_docker(monkeypatch):
    monkeypatch.setattr(salud_contenedor, "api_saludable", lambda _url: True)
    assert salud_contenedor.main() == 0
    monkeypatch.setattr(salud_contenedor, "api_saludable", lambda _url: False)
    assert salud_contenedor.main() == 1
