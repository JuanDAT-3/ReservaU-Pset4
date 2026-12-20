"""Pruebas de app.py con AppTest de Streamlit: se ejecuta el script sin navegador, contra la API en memoria."""

import ast
from datetime import date, time
from pathlib import Path

import cliente
import pytest
import streamlit as st
from api_en_memoria import ApiEnMemoria
from streamlit.testing.v1 import AppTest

WEB = Path(__file__).resolve().parents[1]
FECHA = date(2027, 3, 2)


@pytest.fixture
def api(monkeypatch) -> ApiEnMemoria:
    falsa = ApiEnMemoria()
    monkeypatch.setattr(cliente, "crear_cliente",
                        lambda: cliente.ClienteReservaU("http://api.prueba", transporte=falsa.transporte(),
                                                        esperar=lambda segundos: None))
    st.cache_resource.clear()
    st.cache_data.clear()
    return falsa


def abrir(usuario: str = "U1") -> AppTest:
    app = AppTest.from_file(str(WEB / "app.py"), default_timeout=10).run()
    app.selectbox(key="usuario").set_value(usuario).run()
    return app


def reservar(app: AppTest, recurso: str = "S-101", inicio: time = time(10, 0)) -> AppTest:
    app.selectbox(key="reservar_recurso").set_value(recurso)
    app.date_input(key="reservar_fecha").set_value(FECHA)
    app.time_input(key="reservar_inicio").set_value(inicio)
    return app.button(key="reservar").click().run()


def textos(elementos) -> list[str]:
    return [e.value for e in elementos]


def test_la_app_no_importa_el_dominio_ni_los_casos_de_uso():
    prohibidos = {"dominio", "casos_de_uso", "adaptadores"}
    for archivo in ("app.py", "cliente.py"):
        arbol = ast.parse((WEB / archivo).read_text(encoding="utf-8"))
        importados = {alias.name.split(".")[0] for nodo in ast.walk(arbol) if isinstance(nodo, ast.Import)
                      for alias in nodo.names}
        importados |= {nodo.module.split(".")[0] for nodo in ast.walk(arbol)
                       if isinstance(nodo, ast.ImportFrom) and nodo.module}
        assert not importados & prohibidos, archivo


def test_la_barra_lateral_muestra_el_entorno_y_la_version_de_la_api(api):
    app = abrir()

    assert "API pruebas · versión 0123456" in textos(app.sidebar.caption)
    assert not app.exception


def test_buscar_muestra_los_recursos_libres(api):
    app = abrir()
    app.selectbox(key="buscar_espacio").set_value("BIB-P1")
    app.date_input(key="buscar_fecha").set_value(FECHA)
    app.button(key="buscar").click().run()

    assert "- Sala 101\n- Sala 102\n- Cancha de tenis" in textos(app.markdown)
    assert api.solicitudes[-1].url.params["espacio"] == "BIB-P1"


def test_reservar_muestra_la_confirmacion_y_la_agrega_a_mis_reservas(api):
    app = reservar(abrir("U1"))

    assert textos(app.success) == ["Reserva R-001 confirmada: Sala 101 (S-101) · 2027-03-02 a las 10:00 · 60 min."]
    assert any(m.startswith("**R-001**") for m in textos(app.markdown))
    assert api.reservas["R-001"]["usuario"] == "U1"


def test_una_franja_ocupada_se_muestra_como_mensaje_y_no_como_error(api):
    app = reservar(abrir("U1"))
    app.selectbox(key="usuario").set_value("U2").run()

    reservar(app)

    assert textos(app.warning) == ["No se pudo reservar: S-101 no está disponible en 2027-03-02 10:00"]
    assert not app.exception
    assert len(api.reservas) == 1


def test_pulsar_reservar_dos_veces_no_crea_dos_reservas(api):
    app = reservar(abrir("U1"))

    app.button(key="reservar").click().run()

    assert len(api.reservas) == 1
    assert len(set(api.claves_recibidas("/v2/reservas"))) == 1
    assert textos(app.info) == ["Esta solicitud ya se había enviado: es la misma reserva R-001, no se creó otra."]


def test_respuesta_perdida_al_reservar_y_reenvio_desde_la_app_no_duplica(api):
    app = abrir("U1")
    api.perder_respuestas = 3

    reservar(app)
    assert app.error and "no se sabe si la reserva se creó" in app.error[0].value

    app.button(key="reservar").click().run()

    assert len(api.reservas) == 1
    assert len(set(api.claves_recibidas("/v2/reservas"))) == 1
    assert "no se creó otra" in app.info[0].value


def test_despues_de_cancelar_el_mismo_formulario_pide_una_reserva_nueva(api):
    app = reservar(abrir("U1"))
    app.button(key="cancelar_R-001").click().run()

    app.button(key="reservar").click().run()

    assert sorted(api.reservas) == ["R-001", "R-002"]
    assert len(set(api.claves_recibidas("/v2/reservas"))) == 2


def test_pagar_la_garantia_dos_veces_cobra_una_sola_vez(api):
    app = reservar(abrir("U2"), recurso="CT", inicio=time(16, 0))
    assert "Requiere una garantía de $5.00" in app.success[0].value
    api.perder_respuestas = 3

    app.button(key="pagar_R-001").click().run()
    assert "no se sabe si el pago se cobró" in app.error[0].value

    app.button(key="pagar_R-001").click().run()

    assert api.cobros == ["R-001"]
    assert len(set(api.claves_recibidas("/v2/pagos"))) == 1
    assert textos(app.info) == ["El pago de R-001 ya se había hecho: no se cobró de nuevo."]
    assert not any(b.key == "pagar_R-001" for b in app.button)


def test_pago_rechazado_se_muestra_como_mensaje_y_la_reserva_queda_anulada(api):
    app = reservar(abrir("U2"), recurso="CT", inicio=time(16, 0))
    api.rechazar_tarjeta = True

    app.button(key="pagar_R-001").click().run()

    assert textos(app.warning) == ["Pago rechazado: tarjeta rechazada."]
    assert "Estado: AnuladaPorAdmin · pago de la garantía rechazado" in textos(app.caption)
    assert not any(b.key == "pagar_R-001" for b in app.button)
    assert not app.exception


def test_cancelar_cambia_el_estado_y_quita_los_botones_de_la_reserva(api):
    app = reservar(abrir("U1"))

    app.button(key="cancelar_R-001").click().run()

    assert textos(app.success) == ["Reserva R-001 cancelada."]
    assert "Estado: Cancelada" in textos(app.caption)
    assert not any(b.key == "cancelar_R-001" for b in app.button)


def test_cancelar_una_reserva_ya_cancelada_es_un_mensaje(api):
    app = reservar(abrir("U1"))
    api.reservas["R-001"]["estado"] = "Cancelada"

    app.button(key="cancelar_R-001").click().run()

    assert textos(app.warning) == ["No se pudo cancelar R-001: R-001 está Cancelada"]
    assert "Estado: Cancelada" in textos(app.caption)
    assert not app.exception


def test_consultar_por_id_agrega_la_reserva_de_otra_sesion(api):
    api.reservas["R-001"] = {"id": "R-001", "usuario": "U3", "recurso": "S-201", "parte": "unica",
                             "fecha": "2027-03-02", "inicio": "09:00", "duracion_min": 30, "estado": "Activa"}
    app = abrir("U3")
    app.text_input(key="consultar_id").input("R-001")

    app.button(key="consultar").click().run()

    assert any(m.startswith("**R-001** · Sala 201 (S-201)") for m in textos(app.markdown))


def test_cada_usuario_ve_solo_sus_reservas_de_la_sesion(api):
    app = reservar(abrir("U1"))

    app.selectbox(key="usuario").set_value("U2").run()

    assert not any(m.startswith("**R-001**") for m in textos(app.markdown))
