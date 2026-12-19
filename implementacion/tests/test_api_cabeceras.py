"""Pruebas de las cabeceras transversales de la API: X-Request-ID y deprecación de /v1."""

import logging
import re

import pytest
from adaptadores import cabeceras_http

HEX32 = re.compile(r"^[0-9a-f]{32}$")
RESERVA_V1 = {"usuario": "U1", "recurso": "CT", "fecha": "2027-03-10", "hora": 18}
RESERVA_V2 = {"usuario": "U1", "recurso": "S-102", "fecha": "2027-03-10", "inicio": "18:00", "duracion_min": 60}


# --- X-Request-ID ---------------------------------------------------------

def test_genera_request_id_si_el_cliente_no_lo_envia(cliente):
    respuesta = cliente.get("/health")
    assert HEX32.match(respuesta.headers["X-Request-ID"])


def test_cada_peticion_recibe_un_request_id_distinto(cliente):
    ids = {cliente.get("/health").headers["X-Request-ID"] for _ in range(5)}
    assert len(ids) == 5


def test_respeta_el_request_id_valido_del_cliente(cliente):
    respuesta = cliente.get("/health", headers={"X-Request-ID": "web-1234_abc.DEF"})
    assert respuesta.headers["X-Request-ID"] == "web-1234_abc.DEF"


@pytest.mark.parametrize("invalido", ["", "   ", "a" * 65, "id con espacios", "id\tcon\ttab", "<script>", "ñandú"])
def test_reemplaza_request_id_invalido_por_uno_generado(cliente, invalido):
    respuesta = cliente.get("/health", headers={"X-Request-ID": invalido.encode("utf-8")})
    assert HEX32.match(respuesta.headers["X-Request-ID"])


def test_request_id_tambien_en_respuestas_de_error(cliente):
    inexistente = cliente.get("/v2/reservas/NO-EXISTE", headers={"X-Request-ID": "err-1"})
    sin_ruta = cliente.get("/ruta/desconocida", headers={"X-Request-ID": "err-2"})
    assert inexistente.status_code == 404 and inexistente.headers["X-Request-ID"] == "err-1"
    assert sin_ruta.status_code == 404 and sin_ruta.headers["X-Request-ID"] == "err-2"


def test_registra_una_linea_de_log_por_peticion(cliente, caplog):
    with caplog.at_level(logging.INFO, logger="reservau.api"):
        cliente.post("/v2/reservas", json=RESERVA_V2, headers={"X-Request-ID": "log-1"})
    (registro,) = [r for r in caplog.records if r.name == "reservau.api"]
    mensaje = registro.getMessage()
    assert "request_id=log-1" in mensaje
    assert "POST /v2/reservas" in mensaje
    assert "status=201" in mensaje
    assert re.search(r"duracion_ms=\d+(\.\d+)?", mensaje)


def test_el_log_no_incluye_el_cuerpo_ni_la_query(cliente, caplog):
    with caplog.at_level(logging.INFO, logger="reservau.api"):
        cliente.get("/v2/disponibilidad?espacio=BIB&fecha=2027-03-10&inicio=18:00&duracion_min=60")
        cliente.post("/v2/reservas", json=RESERVA_V2)
    texto = " ".join(r.getMessage() for r in caplog.records if r.name == "reservau.api")
    assert "espacio=BIB" not in texto
    assert "U1" not in texto


# --- Deprecación de /v1 ----------------------------------------------------

def test_v1_anuncia_deprecacion_y_su_sucesora_en_v2(cliente):
    respuesta = cliente.post("/v1/reservas", json=RESERVA_V1)
    assert respuesta.status_code == 201
    assert respuesta.headers["Deprecation"] == "true"
    assert respuesta.headers["Link"] == '</v2/reservas>; rel="successor-version"'


def test_v1_con_parametros_de_ruta_enlaza_al_mismo_recurso_en_v2(cliente):
    creada = cliente.post("/v1/reservas", json=RESERVA_V1).json()
    respuesta = cliente.get(f"/v1/reservas/{creada['id']}")
    assert respuesta.status_code == 200
    assert respuesta.headers["Link"] == f'</v2/reservas/{creada["id"]}>; rel="successor-version"'


def test_v1_anuncia_deprecacion_incluso_en_errores(cliente):
    respuesta = cliente.get("/v1/reservas/NO-EXISTE")
    assert respuesta.status_code == 404
    assert respuesta.headers["Deprecation"] == "true"


@pytest.mark.parametrize("ruta", ["/health", "/v2/disponibilidad?espacio=BIB&fecha=2027-03-10&inicio=18:00&duracion_min=60"])
def test_v2_y_health_no_se_marcan_como_deprecadas(cliente, ruta):
    respuesta = cliente.get(ruta)
    assert "Deprecation" not in respuesta.headers
    assert "Link" not in respuesta.headers


def test_las_cabeceras_no_cambian_el_cuerpo_del_contrato(cliente):
    respuesta = cliente.get("/health")
    assert respuesta.json() == {"estado": "ok", "entorno": "pruebas", "commit": "abc123def456"}


# --- Funciones puras -------------------------------------------------------

def test_sucesora_v2_solo_aplica_a_rutas_v1():
    assert cabeceras_http.sucesora_v2("/v1/disponibilidad") == "/v2/disponibilidad"
    assert cabeceras_http.sucesora_v2("/v2/reservas") is None
    assert cabeceras_http.sucesora_v2("/v1") is None
    assert cabeceras_http.sucesora_v2("/health") is None


def test_el_logger_de_la_api_emite_info_aunque_uvicorn_no_lo_configure(sistema):
    from adaptadores.api import crear_app

    logger = logging.getLogger("reservau.api")
    crear_app(sistema=sistema)
    crear_app(sistema=sistema)
    manejadores = [h for h in logger.handlers if getattr(h, "name", "") == cabeceras_http.MANEJADOR]
    assert len(manejadores) == 1, "debe instalarse un solo manejador aunque se creen varias apps"
    assert logger.isEnabledFor(logging.INFO)
