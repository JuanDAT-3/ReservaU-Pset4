"""Los 12 escenarios de implementacion/simulacion.py convertidos en pruebas automatizadas de pytest."""

import io
import threading
from contextlib import redirect_stdout

import pytest
from adaptadores.api import Solicitud
from adaptadores.arranque import construir_sistema
from dominio.pagos import EstadoGarantia
from dominio.politicas import EstadoReserva

DIA = "2027-03-02"


def _http(sistema, metodo: str, ruta: str, cuerpo: dict | None = None, clave: str | None = None):
    cabeceras = {"Idempotency-Key": clave} if clave else {}
    return sistema.red.enviar(Solicitud(metodo, ruta, cuerpo or {}, cabeceras))


def _simultaneas(sistema, solicitudes: list[tuple[dict, str]]):
    salida = [None] * len(solicitudes)
    largada = threading.Barrier(len(solicitudes))

    def enviar(i: int, cuerpo: dict, clave: str):
        largada.wait()
        salida[i] = sistema.red.enviar(Solicitud("POST", "/v2/reservas", cuerpo, {"Idempotency-Key": clave}))

    hilos = [threading.Thread(target=enviar, args=(i, c, k)) for i, (c, k) in enumerate(solicitudes)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return salida


def test_escenario_01_busqueda_jerarquica_campus_a_sala(sistema_memoria):
    r = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U1", "recurso": "P-101", "fecha": DIA, "inicio": "18:00", "duracion_min": 60},
        "e1-proy",
    )
    assert r.codigo == 201

    libres_por_nodo = {}
    for espacio in ("N", "BIB", "BIB-P1", "S-101"):
        resp = _http(
            sistema_memoria,
            "GET",
            "/v2/disponibilidad",
            {"espacio": espacio, "fecha": DIA, "inicio": "18:00", "duracion_min": 60},
        )
        assert resp.codigo == 200
        libres = resp.cuerpo["libres"]
        libres_por_nodo[espacio] = libres
        assert "Proyector Sala 101" not in libres
        assert "Sala 101" in libres

    assert libres_por_nodo["S-101"] == ["Sala 101"]


def test_escenario_02_cancha_divisible_mitad_y_completa_sin_cambios(sistema_memoria):
    consulta = {"espacio": "CP", "fecha": DIA, "inicio": "10:00", "duracion_min": 60}
    r1 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U2", "recurso": "CP", "parte": "A", "fecha": DIA, "inicio": "10:00", "duracion_min": 60},
        "e2-a",
    )
    assert r1.codigo == 201

    antes = _http(sistema_memoria, "GET", "/v2/disponibilidad", consulta).cuerpo["libres"]
    assert antes == ["Cancha principal (mitad B)"]

    rechazo = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U1", "recurso": "CP", "parte": "completa", "fecha": DIA, "inicio": "10:00", "duracion_min": 60},
        "e2-completa",
    )
    assert rechazo.codigo == 409

    sistema_memoria.reloj.avanzar(segundos=31)
    despues = _http(sistema_memoria, "GET", "/v2/disponibilidad", consulta).cuerpo["libres"]
    assert despues == antes


def test_escenario_03_tercera_reserva_mismo_recurso_mismo_dia_rechazada(sistema_memoria):
    r1 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": "08:00", "duracion_min": 60},
        "e3-08:00",
    )
    r2 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": "10:00", "duracion_min": 60},
        "e3-10:00",
    )
    r3 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": "12:00", "duracion_min": 60},
        "e3-12:00",
    )
    assert r1.codigo == 201 and r2.codigo == 201 and r3.codigo == 409

    disp = _http(
        sistema_memoria,
        "GET",
        "/v2/disponibilidad",
        {"espacio": "S-201", "fecha": DIA, "inicio": "12:00", "duracion_min": 60},
    )
    assert disp.cuerpo["libres"] == ["Sala 201"]


def test_escenario_04_lista_espera_vencimiento_15_min_reloj_simulado(sistema_memoria):
    franja = {"recurso": "S-102", "fecha": DIA, "inicio": "18:00", "duracion_min": 60}
    r_ana = _http(sistema_memoria, "POST", "/v2/reservas", dict(franja, usuario="U1"), "e4-ana")
    assert r_ana.codigo == 201
    id_ana = r_ana.cuerpo["id"]

    pos_bruno = _http(sistema_memoria, "POST", "/v2/lista-espera", dict(franja, usuario="U2"))
    pos_carla = _http(sistema_memoria, "POST", "/v2/lista-espera", dict(franja, usuario="U3"))
    assert pos_bruno.cuerpo["posicion"] == 1
    assert pos_carla.cuerpo["posicion"] == 2

    cancel = _http(sistema_memoria, "DELETE", f"/v2/reservas/{id_ana}", {"usuario": "U1"})
    assert cancel.cuerpo["estado"] == "Cancelada"

    # Pasan 15 minutos en el reloj simulado: vence la oferta de Bruno y pasa a Carla
    sistema_memoria.reloj.avanzar(minutos=15)
    sistema_memoria.vencer_ofertas.ejecutar()

    tarde = _http(sistema_memoria, "POST", "/v2/ofertas/aceptar", dict(franja, usuario="U2"))
    assert tarde.codigo == 410

    a_tiempo = _http(sistema_memoria, "POST", "/v2/ofertas/aceptar", dict(franja, usuario="U3"))
    assert a_tiempo.codigo == 201
    assert a_tiempo.cuerpo["estado"] == "Activa"
    sistema_memoria.trabajador_avisos.procesar()
    assert sistema_memoria.cola.pendientes("notificaciones") == 0


def test_escenario_05_cache_50_consultas_e_invalidacion(sistema_memoria):
    consulta = {"espacio": "BIB", "fecha": DIA, "inicio": "18:00", "duracion_min": 60}
    lecturas_antes = sistema_memoria.calendarios.lecturas

    for _ in range(50):
        resp = _http(sistema_memoria, "GET", "/v2/disponibilidad", consulta)
        assert resp.codigo == 200

    assert sistema_memoria.calendarios.lecturas - lecturas_antes == 4  # S-101, P-101, S-102, S-201 en 1ra lectura
    assert sistema_memoria.cache.aciertos == 49
    assert sistema_memoria.cache.fallos == 1

    r = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U3", "recurso": "S-201", "fecha": DIA, "inicio": "18:00", "duracion_min": 60},
        "e5-carla",
    )
    assert r.codigo == 201

    actualizada = _http(sistema_memoria, "GET", "/v2/disponibilidad", consulta)
    assert "Sala 201" not in actualizada.cuerpo["libres"]


def test_escenario_06_proveedor_sms_caido_reintento_y_cola_muertos(sistema_memoria):
    sistema_memoria.sms.caido = True
    r_luis = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U5", "recurso": "CS1", "fecha": DIA, "inicio": "19:00", "duracion_min": 60},
        "e6-luis",
    )
    assert r_luis.codigo == 201

    sistema_memoria.trabajador_avisos.procesar()
    assert sistema_memoria.cola.pendientes("notificaciones") == 1

    sistema_memoria.sms.caido = False
    sistema_memoria.trabajador_avisos.procesar()
    assert sistema_memoria.cola.pendientes("notificaciones") == 0

    sistema_memoria.sms.numeros_invalidos.add("+593990000006")
    r_sofia = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U6", "recurso": "CS1", "fecha": DIA, "inicio": "20:00", "duracion_min": 60},
        "e6-sofia",
    )
    assert r_sofia.codigo == 201
    for _ in range(3):
        sistema_memoria.trabajador_avisos.procesar()
    assert len(sistema_memoria.cola.muertos) == 1


def test_escenario_07_cobro_garantia_respuesta_perdida_idempotencia(sistema_memoria):
    r = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U2", "recurso": "CT", "fecha": "2027-03-03", "inicio": "16:00", "duracion_min": 60},
        "e7-res",
    )
    assert r.codigo == 201
    pago = {"id_reserva": r.cuerpo["id"], "usuario": "U2", "monto_centavos": 500}

    sistema_memoria.red.respuestas_a_perder = 2
    for _ in range(2):
        with pytest.raises(TimeoutError):
            _http(sistema_memoria, "POST", "/v2/pagos", pago, "pago-bruno-1")

    resp = _http(sistema_memoria, "POST", "/v2/pagos", pago, "pago-bruno-1")
    assert resp.codigo == 201
    assert resp.cuerpo.get("repetida") is True
    assert sistema_memoria.pasarela.cargos_de("U2") == 1

    conflicto = _http(sistema_memoria, "POST", "/v2/pagos", dict(pago, monto_centavos=1000), "pago-bruno-1")
    assert conflicto.codigo == 422
    assert sistema_memoria.pasarela.cargos_de("U2") == 1


def test_escenario_08_cancelacion_a_tiempo_reembolso_y_tardia_retencion(sistema_memoria):
    # Reloj inicia en 2027-03-01 08:00
    r1 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U3", "recurso": "CT", "fecha": "2027-03-04", "inicio": "10:00", "duracion_min": 60},
        "e8-carla",
    )
    _http(
        sistema_memoria,
        "POST",
        "/v2/pagos",
        {"id_reserva": r1.cuerpo["id"], "usuario": "U3", "monto_centavos": 500},
        "e8-pago-carla",
    )

    r2 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U1", "recurso": "CT", "fecha": "2027-03-01", "inicio": "09:00", "duracion_min": 60},
        "e8-ana",
    )
    _http(
        sistema_memoria,
        "POST",
        "/v2/pagos",
        {"id_reserva": r2.cuerpo["id"], "usuario": "U1", "monto_centavos": 500},
        "e8-pago-ana",
    )

    c1 = _http(sistema_memoria, "DELETE", f"/v2/reservas/{r1.cuerpo['id']}", {"usuario": "U3"})
    c2 = _http(sistema_memoria, "DELETE", f"/v2/reservas/{r2.cuerpo['id']}", {"usuario": "U1"})
    assert c1.cuerpo["estado"] == EstadoReserva.CANCELADA.value
    assert c2.cuerpo["estado"] == EstadoReserva.NO_SHOW.value

    sistema_memoria.trabajador_pagos.procesar()
    assert len(sistema_memoria.pasarela.reembolsos) == 1
    garantias = sistema_memoria.trabajador_pagos.servicio.garantias
    assert garantias.por_reserva(r1.cuerpo["id"]).estado is EstadoGarantia.REEMBOLSADA
    assert garantias.por_reserva(r2.cuerpo["id"]).estado is EstadoGarantia.RETENIDA


def test_escenario_09_interoperabilidad_api_v1_y_v2(sistema_memoria):
    r1 = _http(
        sistema_memoria,
        "POST",
        "/v1/reservas",
        {"usuario": "U4", "recurso": "S-201", "fecha": "2027-03-05", "hora": 18},
    )
    r2 = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U3", "recurso": "S-101", "fecha": "2027-03-05", "inicio": "18:30", "duracion_min": 90},
        "e9-v2",
    )
    assert r1.codigo == 201 and r2.codigo == 201

    v2_de_v1 = _http(sistema_memoria, "GET", f"/v2/reservas/{r1.cuerpo['id']}")
    assert v2_de_v1.codigo == 200
    assert v2_de_v1.cuerpo["inicio"] == "18:00"
    assert v2_de_v1.cuerpo["duracion_min"] == 60

    v1_de_v2 = _http(sistema_memoria, "GET", f"/v1/reservas/{r2.cuerpo['id']}")
    assert v1_de_v2.codigo == 200
    assert v1_de_v2.cuerpo["hora"] == 18


def test_escenario_10_caida_instancia_durante_cobro_sin_doble_cargo(sistema_memoria):
    r = _http(
        sistema_memoria,
        "POST",
        "/v2/reservas",
        {"usuario": "U2", "recurso": "CT", "fecha": "2027-03-05", "inicio": "11:00", "duracion_min": 60},
        "e10-res",
    )
    pago = {"id_reserva": r.cuerpo["id"], "usuario": "U2", "monto_centavos": 500}

    victima = sistema_memoria.balanceador.proxima()
    victima.caer_despues_de_procesar = True

    fallida = _http(sistema_memoria, "POST", "/v2/pagos", pago, "pago-bruno-ct")
    assert fallida.codigo == 502
    assert fallida.instancia == victima.nombre

    reintento = _http(sistema_memoria, "POST", "/v2/pagos", pago, "pago-bruno-ct")
    assert reintento.codigo == 201
    assert reintento.instancia != victima.nombre
    assert reintento.cuerpo.get("repetida") is True
    assert sistema_memoria.pasarela.cargos_de("U2") == 1


def test_escenario_11_equivalencia_memoria_y_sqlite():
    salidas = {}
    for repo in ("memoria", "sqlite"):
        s = construir_sistema(repo)
        buf = io.StringIO()
        with redirect_stdout(buf):
            for hora in ("08:00", "10:00", "12:00"):
                _http(
                    s,
                    "POST",
                    "/v2/reservas",
                    {"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": hora, "duracion_min": 60},
                    f"e3-{hora}",
                )
            _http(
                s,
                "GET",
                "/v2/disponibilidad",
                {"espacio": "S-201", "fecha": DIA, "inicio": "12:00", "duracion_min": 60},
            )
        salidas[repo] = buf.getvalue()

    assert salidas["memoria"] == salidas["sqlite"]


def test_escenario_12_solicitudes_simultaneas_concurrencia_y_limite_diario(sistema_memoria):
    sistema_memoria.calendarios.latencia = 0.05
    franja = {"recurso": "S-102", "fecha": DIA, "inicio": "16:00", "duracion_min": 60}

    r_solape = _simultaneas(
        sistema_memoria,
        [(dict(franja, usuario="U1"), "e12-ana"), (dict(franja, usuario="U2"), "e12-bruno")],
    )
    codigos_solape = sorted(x.codigo for x in r_solape)
    assert codigos_solape == [201, 409]

    pedidos_diego = [
        ({"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": h, "duracion_min": 60}, f"e12-{h}")
        for h in ("08:00", "10:00", "12:00")
    ]
    r_diego = _simultaneas(sistema_memoria, pedidos_diego)
    assert sum(x.codigo == 201 for x in r_diego) == 2
    assert sum(x.codigo == 409 for x in r_diego) == 1
    assert sistema_memoria.calendarios.conflictos >= 1
