"""Pruebas unitarias de cliente.py con respuestas simuladas: httpx.MockTransport responde en lugar de la API."""

import json

import cliente as modulo_cliente
import httpx
import pytest
from cliente import (
    GARANTIA_CENTAVOS,
    ClavesIdempotentes,
    ClienteReservaU,
    FallaDeComunicacion,
    RechazoDeNegocio,
    SolicitudEnProceso,
    crear_cliente,
)

RESERVA = {"id": "R-001", "recurso": "S-101", "parte": "unica", "fecha": "2027-03-02", "inicio": "10:00",
           "duracion_min": 60, "estado": "Activa"}


class ApiFalsa:
    """Doble de prueba de la API: guarda cada solicitud y responde con lo que se le programe, en orden."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.solicitudes: list[httpx.Request] = []

    def __call__(self, solicitud: httpx.Request) -> httpx.Response:
        self.solicitudes.append(solicitud)
        respuesta = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def cliente(self, **opciones) -> ClienteReservaU:
        opciones.setdefault("esperar", no_esperar)
        return ClienteReservaU("http://api.prueba", transporte=httpx.MockTransport(self), **opciones)

    @property
    def ultima(self) -> httpx.Request:
        return self.solicitudes[-1]

    def cuerpo(self, i: int = -1) -> dict:
        return json.loads(self.solicitudes[i].content)


def responde(codigo: int, cuerpo) -> httpx.Response:
    return httpx.Response(codigo, json=cuerpo)


def respuesta_perdida() -> httpx.ReadTimeout:
    return httpx.ReadTimeout("la respuesta se perdió en la red")


def no_esperar(segundos: float) -> None:
    """Las pruebas no esperan de verdad entre reintentos: las que miden la espera pasan su propio `esperar`."""


# --- Buscar --------------------------------------------------------------------------------------------------------

def test_buscar_envia_la_consulta_en_la_url_y_devuelve_los_libres():
    api = ApiFalsa(responde(200, {"libres": ["Sala 101", "Proyector Sala 101"]}))

    libres = api.cliente().buscar("BIB-P1", "2027-03-02", "18:00", 60)

    assert libres == ["Sala 101", "Proyector Sala 101"]
    assert api.ultima.method == "GET"
    assert api.ultima.url.path == "/v2/disponibilidad"
    assert dict(api.ultima.url.params) == {"espacio": "BIB-P1", "fecha": "2027-03-02", "inicio": "18:00",
                                           "duracion_min": "60"}


def test_buscar_sin_libres_devuelve_una_lista_vacia():
    api = ApiFalsa(responde(200, {"libres": []}))

    assert api.cliente().buscar("S-101", "2027-03-02", "18:00", 60) == []


# --- Reservar ------------------------------------------------------------------------------------------------------

def test_reservar_envia_el_cuerpo_v2_con_la_idempotency_key():
    api = ApiFalsa(responde(201, RESERVA))

    reserva = api.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="reservar-abc")

    assert reserva == RESERVA
    assert api.ultima.method == "POST"
    assert api.ultima.url.path == "/v2/reservas"
    assert api.ultima.headers["Idempotency-Key"] == "reservar-abc"
    assert api.cuerpo() == {"usuario": "U1", "recurso": "S-101", "fecha": "2027-03-02", "inicio": "10:00",
                            "duracion_min": 60}


def test_reservar_media_cancha_envia_la_parte():
    api = ApiFalsa(responde(201, dict(RESERVA, recurso="CP", parte="A")))

    api.cliente().reservar("U2", "CP", "2027-03-02", "10:00", 60, clave="k", parte="A")

    assert api.cuerpo()["parte"] == "A"


def test_reserva_que_requiere_garantia_trae_el_aviso_de_pago():
    con_garantia = dict(RESERVA, recurso="CT", garantia="pendiente: POST /v2/pagos")
    api = ApiFalsa(responde(201, con_garantia))

    reserva = api.cliente().reservar("U2", "CT", "2027-03-03", "16:00", 60, clave="k")

    assert reserva["garantia"] == "pendiente: POST /v2/pagos"


# --- Rechazos de negocio: llegan como excepción con el mensaje de la API, nunca como traza -------------------------

@pytest.mark.parametrize("codigo, error", [
    (409, "CP no está disponible en 2027-03-02 10:00-11:00"),
    (409, "U1 ya tiene 2 reservas en S-101 ese día"),
    (422, "2027-03-02 22:00-23:00 está fuera del horario de Campus Norte"),
    (403, "Ana está suspendido"),
    (400, "Las salas se reservan por bloques de 30, 60 o 90 minutos"),
])
def test_rechazo_de_negocio_lleva_el_codigo_y_el_mensaje_de_la_api(codigo, error):
    api = ApiFalsa(responde(codigo, {"error": error}))

    with pytest.raises(RechazoDeNegocio) as rechazo:
        api.cliente().reservar("U1", "CP", "2027-03-02", "10:00", 60, clave="k")

    assert rechazo.value.codigo == codigo
    assert rechazo.value.mensaje == error
    assert len(api.solicitudes) == 1


def test_detalle_de_validacion_de_fastapi_se_lee_como_mensaje():
    detalle = {"detail": [{"loc": ["body", "fecha"], "msg": "Input should be a valid date",
                           "type": "date_from_string"}]}
    api = ApiFalsa(responde(422, detalle))

    with pytest.raises(RechazoDeNegocio) as rechazo:
        api.cliente().reservar("U1", "S-101", "mañana", "10:00", 60, clave="k")

    assert rechazo.value.mensaje == "fecha: Input should be a valid date"


def test_detalle_de_texto_de_fastapi_se_lee_como_mensaje():
    api = ApiFalsa(responde(404, {"detail": "Not Found"}))

    with pytest.raises(RechazoDeNegocio) as rechazo:
        api.cliente().consultar("R-999")

    assert (rechazo.value.codigo, rechazo.value.mensaje) == (404, "Not Found")


def test_misma_clave_todavia_en_proceso_no_es_un_rechazo_definitivo():
    api = ApiFalsa(responde(409, {"error": "La solicitud con esa clave todavía se está procesando"}))

    with pytest.raises(SolicitudEnProceso):
        api.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="k")


def test_misma_clave_con_otro_cuerpo_es_un_rechazo_422():
    api = ApiFalsa(responde(422, {"error": "La misma Idempotency-Key llegó con otro cuerpo"}))

    with pytest.raises(RechazoDeNegocio) as rechazo:
        api.cliente().pagar("U2", "R-001", clave="pagar-R-001", monto_centavos=1000)

    assert rechazo.value.codigo == 422
    assert not isinstance(rechazo.value, SolicitudEnProceso)


# --- Respuestas perdidas: se reenvía la misma solicitud con la misma clave -----------------------------------------

def test_respuesta_perdida_dos_veces_se_reenvia_con_la_misma_clave():
    repetida = dict(RESERVA, repetida=True)
    api = ApiFalsa(respuesta_perdida(), respuesta_perdida(), responde(201, repetida))

    reserva = api.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="reservar-abc")

    assert reserva["id"] == "R-001" and reserva["repetida"] is True
    assert len(api.solicitudes) == 3
    assert {s.headers["Idempotency-Key"] for s in api.solicitudes} == {"reservar-abc"}
    assert len({s.content for s in api.solicitudes}) == 1


def test_sin_respuesta_tras_los_reintentos_es_una_falla_de_comunicacion():
    api = ApiFalsa(httpx.ConnectError("conexión rechazada"))

    with pytest.raises(FallaDeComunicacion) as falla:
        api.cliente(reintentos=2).pagar("U2", "R-001", clave="pagar-R-001")

    assert len(api.solicitudes) == 3
    assert falla.value.codigo is None


@pytest.mark.parametrize("codigo", [502, 503, 504])
def test_balanceador_sin_instancias_se_reintenta(codigo):
    api = ApiFalsa(responde(codigo, {"error": "No hay instancias sanas"}), responde(201, RESERVA))

    assert api.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="k")["id"] == "R-001"
    assert len(api.solicitudes) == 2


def test_error_interno_no_se_reintenta():
    api = ApiFalsa(responde(500, {"error": "Error interno: boom"}))

    with pytest.raises(FallaDeComunicacion) as falla:
        api.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="k")

    assert falla.value.codigo == 500
    assert len(api.solicitudes) == 1


def test_respuesta_que_no_es_json_es_una_falla_de_comunicacion():
    api = ApiFalsa(httpx.Response(502, text="<html>Bad Gateway</html>"))

    with pytest.raises(FallaDeComunicacion) as falla:
        api.cliente(reintentos=0).buscar("S-101", "2027-03-02", "10:00", 60)

    assert falla.value.codigo == 502


def test_las_consultas_tambien_se_reintentan():
    api = ApiFalsa(respuesta_perdida(), responde(200, {"libres": ["Sala 101"]}))

    assert api.cliente().buscar("S-101", "2027-03-02", "10:00", 60) == ["Sala 101"]
    assert len(api.solicitudes) == 2


# --- Espera entre reintentos: no se reenvía de inmediato a una API que no está respondiendo ------------------------

def test_cada_reintento_espera_mas_que_el_anterior():
    esperas = []
    api = ApiFalsa(respuesta_perdida(), respuesta_perdida(), responde(201, RESERVA))

    api.cliente(esperar=esperas.append).reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="k")

    assert esperas == [0.5, 1.0]


def test_si_la_api_responde_a_la_primera_no_espera():
    esperas = []
    api = ApiFalsa(responde(200, {"libres": []}))

    api.cliente(esperar=esperas.append).buscar("S-101", "2027-03-02", "10:00", 60)

    assert esperas == []


def test_despues_del_ultimo_intento_no_espera():
    esperas = []
    api = ApiFalsa(respuesta_perdida())

    with pytest.raises(FallaDeComunicacion):
        api.cliente(reintentos=2, esperar=esperas.append).pagar("U2", "R-001", clave="pagar-R-001")

    assert len(api.solicitudes) == 3
    assert esperas == [0.5, 1.0]


def test_cancelar_no_espera_porque_no_se_reenvia():
    esperas = []
    api = ApiFalsa(respuesta_perdida())

    with pytest.raises(FallaDeComunicacion):
        api.cliente(esperar=esperas.append).cancelar("U1", "R-001")

    assert esperas == []


def test_la_pausa_entre_reintentos_se_puede_configurar():
    esperas = []
    api = ApiFalsa(responde(503, {"error": "No hay instancias sanas"}), respuesta_perdida(),
                   responde(200, {"libres": ["Sala 101"]}))

    api.cliente(pausa=0.2, esperar=esperas.append).buscar("S-101", "2027-03-02", "10:00", 60)

    assert esperas == [0.2, 0.4]


def test_por_defecto_la_espera_es_de_verdad(monkeypatch):
    esperas = []
    monkeypatch.setattr(modulo_cliente.time, "sleep", esperas.append)
    api = ApiFalsa(respuesta_perdida(), responde(200, {"libres": []}))

    api.cliente(esperar=None).buscar("S-101", "2027-03-02", "10:00", 60)

    assert esperas == [0.5]


# --- Consultar y cancelar ------------------------------------------------------------------------------------------

def test_consultar_lee_la_reserva_por_su_id():
    api = ApiFalsa(responde(200, RESERVA))

    assert api.cliente().consultar("R-001") == RESERVA
    assert (api.ultima.method, api.ultima.url.path) == ("GET", "/v2/reservas/R-001")


def test_cancelar_envia_delete_con_el_usuario_en_el_cuerpo():
    api = ApiFalsa(responde(200, {"id": "R-001", "estado": "Cancelada"}))

    resultado = api.cliente().cancelar("U1", "R-001")

    assert resultado == {"id": "R-001", "estado": "Cancelada"}
    assert (api.ultima.method, api.ultima.url.path) == ("DELETE", "/v2/reservas/R-001")
    assert api.cuerpo() == {"usuario": "U1"}
    assert "Idempotency-Key" not in api.ultima.headers


def test_cancelar_una_reserva_que_ya_no_esta_activa_es_un_rechazo_409():
    api = ApiFalsa(responde(409, {"error": "R-001 está Cancelada"}))

    with pytest.raises(RechazoDeNegocio) as rechazo:
        api.cliente().cancelar("U1", "R-001")

    assert (rechazo.value.codigo, rechazo.value.mensaje) == (409, "R-001 está Cancelada")


def test_cancelar_no_se_reenvia_si_se_pierde_la_respuesta():
    api = ApiFalsa(respuesta_perdida(), responde(200, {"id": "R-001", "estado": "Cancelada"}))

    with pytest.raises(FallaDeComunicacion):
        api.cliente().cancelar("U1", "R-001")

    assert len(api.solicitudes) == 1


def test_el_id_de_la_reserva_se_escapa_en_la_ruta():
    api = ApiFalsa(responde(200, RESERVA))

    api.cliente().consultar("R 1/2")

    assert api.ultima.url.raw_path == b"/v2/reservas/R%201%2F2"


# --- Pagar ---------------------------------------------------------------------------------------------------------

def test_pagar_envia_la_garantia_de_500_centavos_con_la_clave():
    aprobado = {"aprobado": True, "id_garantia": "G-001", "monto": "$5.00"}
    api = ApiFalsa(responde(201, aprobado))

    assert api.cliente().pagar("U2", "R-001", clave="pagar-R-001") == aprobado
    assert GARANTIA_CENTAVOS == 500
    assert (api.ultima.method, api.ultima.url.path) == ("POST", "/v2/pagos")
    assert api.ultima.headers["Idempotency-Key"] == "pagar-R-001"
    assert api.cuerpo() == {"id_reserva": "R-001", "usuario": "U2", "monto_centavos": 500}


def test_pago_rechazado_402_es_un_rechazo_con_el_motivo():
    api = ApiFalsa(responde(402, {"aprobado": False, "motivo": "tarjeta rechazada"}))

    with pytest.raises(RechazoDeNegocio) as rechazo:
        api.cliente().pagar("U2", "R-001", clave="pagar-R-001")

    assert (rechazo.value.codigo, rechazo.value.mensaje) == (402, "tarjeta rechazada")


# --- Configuración y salud -----------------------------------------------------------------------------------------

def test_salud_devuelve_estado_entorno_y_sha():
    api = ApiFalsa(responde(200, {"estado": "ok", "entorno": "dev", "sha": "abc1234"}))

    assert api.cliente().salud() == {"estado": "ok", "entorno": "dev", "sha": "abc1234"}
    assert api.ultima.url.path == "/health"


def test_url_base_con_barra_final():
    api = ApiFalsa(responde(200, {"libres": []}))
    cliente = ClienteReservaU("http://api.prueba/", transporte=httpx.MockTransport(api))

    cliente.buscar("S-101", "2027-03-02", "10:00", 60)

    assert str(api.ultima.url).startswith("http://api.prueba/v2/disponibilidad?")


def test_crear_cliente_toma_la_url_de_api_url(monkeypatch):
    monkeypatch.setenv("API_URL", "http://reservau-api:8000")

    assert crear_cliente().url_base == "http://reservau-api:8000"


def test_crear_cliente_sin_api_url_usa_la_api_local(monkeypatch):
    monkeypatch.delenv("API_URL", raising=False)

    assert crear_cliente().url_base == "http://localhost:8000"


# --- Claves de idempotencia guardadas en st.session_state (aquí, un dict) ------------------------------------------

DATOS = {"usuario": "U1", "recurso": "S-101", "fecha": "2027-03-02", "inicio": "10:00", "duracion_min": 60}


def test_reenviar_el_mismo_formulario_reutiliza_la_clave():
    claves = ClavesIdempotentes({})

    assert claves.para("reservar", DATOS) == claves.para("reservar", dict(DATOS))


def test_la_clave_sobrevive_entre_ejecuciones_del_script():
    estado_de_sesion = {}
    primera = ClavesIdempotentes(estado_de_sesion).para("reservar", DATOS)

    assert ClavesIdempotentes(estado_de_sesion).para("reservar", DATOS) == primera


def test_otros_datos_son_otra_solicitud_y_llevan_otra_clave():
    claves = ClavesIdempotentes({})

    assert claves.para("reservar", DATOS) != claves.para("reservar", dict(DATOS, inicio="11:00"))


def test_cada_operacion_tiene_su_propia_clave():
    claves = ClavesIdempotentes({})

    assert claves.para("pagar:R-001", {"id": "R-001"}) != claves.para("pagar:R-002", {"id": "R-002"})


def test_despues_de_un_rechazo_definitivo_el_reenvio_es_una_solicitud_nueva():
    claves = ClavesIdempotentes({})
    antes = claves.para("reservar", DATOS)

    claves.descartar("reservar")

    assert claves.para("reservar", DATOS) != antes


def test_cancelar_la_reserva_libera_la_clave_que_la_creo():
    claves = ClavesIdempotentes({})
    antes = claves.para("reservar", DATOS)
    claves.asociar("reservar", "R-001")

    claves.descartar_por_resultado("R-001")

    assert claves.para("reservar", DATOS) != antes


def test_descartar_por_resultado_no_toca_otras_claves():
    claves = ClavesIdempotentes({})
    pago = claves.para("pagar:R-002", {"id": "R-002"})
    claves.asociar("pagar:R-002", "R-002")

    claves.descartar_por_resultado("R-001")

    assert claves.para("pagar:R-002", {"id": "R-002"}) == pago
