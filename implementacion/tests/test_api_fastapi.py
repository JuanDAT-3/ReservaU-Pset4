"""Pruebas de contratos /v1, /v2, errores e idempotencia."""

from fixtures_api import cliente as cliente, sistema as sistema


from fastapi.testclient import TestClient
from adaptadores.api import crear_app


def reserva_v2(usuario="U1", recurso="S-102", inicio="18:00", fecha="2027-03-10", duracion=60):
    return {"usuario": usuario, "recurso": recurso, "fecha": fecha,
            "inicio": inicio, "duracion_min": duracion}


def reserva_v1(usuario="U1", recurso="CT", hora=18, fecha="2027-03-10"):
    return {"usuario": usuario, "recurso": recurso, "fecha": fecha, "hora": hora}


def test_v1_crea_y_lee_reserva_con_formato_antiguo(cliente):
    creada = cliente.post("/v1/reservas", json=reserva_v1())
    assert creada.status_code == 201, creada.text
    assert creada.json()["hora"] == 18
    assert "duracion_min" not in creada.json()
    leida = cliente.get(f"/v1/reservas/{creada.json()['id']}")
    assert leida.status_code == 200
    assert {k: v for k, v in creada.json().items() if k != "garantia"} == leida.json()


def test_v2_crea_reserva_de_sala_de_90_minutos(cliente):
    creada = cliente.post("/v2/reservas", json=reserva_v2(inicio="18:30", duracion=90))
    assert creada.status_code == 201, creada.text
    assert creada.json()["inicio"] == "18:30"
    assert creada.json()["duracion_min"] == 90
    assert cliente.get(f"/v2/reservas/{creada.json()['id']}").status_code == 200


def test_ambas_versiones_ven_las_mismas_reservas(cliente):
    v1 = cliente.post("/v1/reservas", json=reserva_v1())
    assert v1.status_code == 201
    v2 = cliente.get(f"/v2/reservas/{v1.json()['id']}")
    assert v2.status_code == 200
    assert v2.json()["duracion_min"] == 60
    otra = cliente.post("/v2/reservas", json=reserva_v2(inicio="18:30", duracion=90))
    assert otra.status_code == 201
    legada = cliente.get(f"/v1/reservas/{otra.json()['id']}")
    assert legada.status_code == 200
    assert legada.json()["hora"] == 18


def test_buscar_disponibilidad_v1_y_v2(cliente):
    antigua = cliente.get("/v1/disponibilidad", params={"espacio": "N", "fecha": "2027-03-10", "hora": 18})
    nueva = cliente.get("/v2/disponibilidad", params={"espacio": "BIB", "fecha": "2027-03-10",
                                                         "inicio": "18:30", "duracion_min": 90})
    assert antigua.status_code == 200
    assert nueva.status_code == 200
    assert isinstance(antigua.json()["libres"], list)
    assert isinstance(nueva.json()["libres"], list)


def test_v2_rechaza_horario_fuera_de_la_sede(cliente):
    respuesta = cliente.post("/v2/reservas", json=reserva_v2(inicio="23:00"))
    assert respuesta.status_code == 422, respuesta.text
    assert "error" in respuesta.json()


def test_v2_rechaza_sala_con_inicio_no_permitido(cliente):
    respuesta = cliente.post("/v2/reservas", json=reserva_v2(inicio="18:15"))
    assert respuesta.status_code == 400
    assert "error" in respuesta.json()


def test_colision_de_reservas_devuelve_409(cliente):
    cuerpo = reserva_v2()
    primera = cliente.post("/v2/reservas", json=cuerpo)
    segunda = cliente.post("/v2/reservas", json=cuerpo)
    assert primera.status_code == 201
    assert segunda.status_code == 409


def test_limite_dos_reservas_mismo_recurso_dia(cliente):
    for hora in ("16:00", "17:00"):
        assert cliente.post("/v2/reservas", json=reserva_v2(inicio=hora)).status_code == 201
    tercera = cliente.post("/v2/reservas", json=reserva_v2(inicio="18:00"))
    assert tercera.status_code == 409
    assert "2 reservas" in tercera.json()["error"]


def test_idempotencia_reservas_misma_clave_misma_respuesta(cliente, sistema):
    cuerpo = reserva_v2()
    cabeceras = {"Idempotency-Key": "reserva-ana-001"}
    primera = cliente.post("/v2/reservas", json=cuerpo, headers=cabeceras)
    segunda = cliente.post("/v2/reservas", json=cuerpo, headers=cabeceras)
    assert primera.status_code == segunda.status_code == 201
    assert primera.json() == {k: v for k, v in segunda.json().items() if k != "repetida"}
    assert segunda.json()["repetida"] is True
    calendario = sistema.calendarios.obtener("S-102")
    assert len(calendario.a_dict()["reservas"]) == 1


def test_idempotencia_reservas_misma_clave_otro_cuerpo_da_422(cliente):
    cab = {"Idempotency-Key": "reserva-ana-002"}
    assert cliente.post("/v2/reservas", json=reserva_v2(), headers=cab).status_code == 201
    cambiado = cliente.post("/v2/reservas", json=reserva_v2(inicio="19:00"), headers=cab)
    assert cambiado.status_code == 422
    assert "Idempotency-Key" in cambiado.json()["error"]


def test_idempotencia_pagos_evitan_cobro_duplicado(cliente, sistema):
    reserva = cliente.post("/v2/reservas", json=reserva_v2(recurso="CT"))
    assert reserva.status_code == 201
    assert "garantia" in reserva.json()
    pago = {"id_reserva": reserva.json()["id"], "usuario": "U1", "monto_centavos": 500}
    cab = {"Idempotency-Key": "cobro-unico-ana"}
    primera = cliente.post("/v2/pagos", json=pago, headers=cab)
    segunda = cliente.post("/v2/pagos", json=pago, headers=cab)
    assert primera.status_code == segunda.status_code == 201
    assert primera.json() == {k: v for k, v in segunda.json().items() if k != "repetida"}
    assert segunda.json()["repetida"] is True
    assert sistema.pasarela.cargos_de("U1") == 1
    cambio = dict(pago, monto_centavos=600)
    assert cliente.post("/v2/pagos", json=cambio, headers=cab).status_code == 422
    assert sistema.pasarela.cargos_de("U1") == 1


def test_cancelacion_v2_del_y_alias_post(cliente):
    r1 = cliente.post("/v2/reservas", json=reserva_v2(inicio="16:00"))
    r2 = cliente.post("/v2/reservas", json=reserva_v2(inicio="18:00"))
    assert r1.status_code == r2.status_code == 201
    a = cliente.request("DELETE", f"/v2/reservas/{r1.json()['id']}", json={"usuario": "U1"})
    b = cliente.post(f"/v2/reservas/{r2.json()['id']}/cancelar", json={"usuario": "U1"})
    assert a.status_code == b.status_code == 200
    assert a.json()["estado"] == b.json()["estado"]
    otra = cliente.request("DELETE", f"/v2/reservas/{r1.json()['id']}", json={"usuario": "U1"})
    assert otra.status_code == 409


def test_error_permiso_para_cancelar_reserva_de_otro(cliente):
    r = cliente.post("/v2/reservas", json=reserva_v2())
    assert r.status_code == 201
    respuesta = cliente.request("DELETE", f"/v2/reservas/{r.json()['id']}", json={"usuario": "U2"})
    assert respuesta.status_code == 403


def test_rutas_desconocidas_y_reserva_inexistente(cliente):
    assert cliente.get("/v3/reservas/123").status_code == 404
    assert cliente.post("/v1/pagos", json={}).status_code == 404
    assert cliente.get("/v2/reservas/NO-EXISTE").status_code == 404


def test_cuerpo_invalido_y_campos_ausentes(cliente):
    assert cliente.post("/v2/reservas", content="{", headers={"Content-Type": "application/json"}).status_code == 400
    assert cliente.post("/v2/reservas", json=[1, 2]).status_code == 400
    respuesta = cliente.post("/v2/reservas", json={"usuario": "U1"})
    assert respuesta.status_code == 400
    assert "campo" in respuesta.json()["error"]
    assert cliente.post("/v2/reservas", json=reserva_v2(), headers={"Idempotency-Key": "  "}).status_code == 400


def test_lista_espera_y_oferta_no_vigente(cliente):
    reserva = cliente.post("/v2/reservas", json=reserva_v2())
    assert reserva.status_code == 201
    respuesta = cliente.post("/v2/lista-espera", json=reserva_v2(usuario="U2"))
    assert respuesta.status_code == 201
    assert respuesta.json()["posicion"] == 1
    sin_oferta = cliente.post("/v2/ofertas/aceptar", json=reserva_v2(usuario="U2"))
    assert sin_oferta.status_code == 410


def test_fastapi_llama_casos_de_uso_sin_entrada_simulada(sistema):
    # Si alguien elimina la capa de simulación en producción, la API real
    # sigue funcionando: no delega en ApiReservaU.manejar().
    def prohibido(_solicitud):
        raise AssertionError("FastAPI no debe llamar a manejar()")

    sistema.instancias[0].manejar = prohibido
    with TestClient(crear_app(sistema=sistema)) as cliente_real:
        respuesta = cliente_real.post("/v2/reservas", json=reserva_v2())
    assert respuesta.status_code == 201


def test_dos_apps_comparten_idempotencia_si_comparten_almacen(sistema):
    # El almacén compartido lo inyecta arranque.py. PostgreSQL hará
    # persistente este estado cuando el otro equipo integre el adaptador.
    app_a = crear_app(sistema=sistema, entorno="test", commit="sha-a")
    app_b = crear_app(sistema=sistema, entorno="test", commit="sha-b")
    cab = {"Idempotency-Key": "retry-entre-instancias"}
    with TestClient(app_a) as a, TestClient(app_b) as b:
        primera = a.post("/v2/reservas", json=reserva_v2(), headers=cab)
        repetida = b.post("/v2/reservas", json=reserva_v2(), headers=cab)
    assert primera.status_code == repetida.status_code == 201
    assert primera.json() == {k: v for k, v in repetida.json().items() if k != "repetida"}
    assert repetida.json()["repetida"] is True
    assert len(sistema.calendarios.obtener("S-102").a_dict()["reservas"]) == 1


def test_pago_monto_erroneo_no_genera_cargo(cliente, sistema):
    reserva = cliente.post("/v2/reservas", json=reserva_v2(recurso="CT"))
    assert reserva.status_code == 201
    pago = {"id_reserva": reserva.json()["id"], "usuario": "U1", "monto_centavos": 400}
    respuesta = cliente.post("/v2/pagos", json=pago, headers={"Idempotency-Key": "pago-invalido"})
    assert respuesta.status_code == 400
    assert sistema.pasarela.cargos_de("U1") == 0



def test_rechaza_duracion_decimal_en_post_y_get(cliente):
    respuesta = cliente.post("/v2/reservas", json=reserva_v2(duracion=60.9))
    assert respuesta.status_code == 400, respuesta.text
    assert "duracion_min" in respuesta.json()["error"]

    consulta = cliente.get("/v2/disponibilidad", params={
        "espacio": "BIB", "fecha": "2027-03-10",
        "inicio": "18:30", "duracion_min": "60.9",
    })
    assert consulta.status_code == 400, consulta.text
    assert "duracion_min" in consulta.json()["error"]


def test_rechaza_flotantes_booleanos_y_nulos_sin_truncarlos(cliente):
    for hora in (18.9, True, False, None, "18.0"):
        respuesta = cliente.post("/v1/reservas", json=reserva_v1(hora=hora))
        assert respuesta.status_code == 400, (hora, respuesta.text)
        assert "hora" in respuesta.json()["error"]

    for minutos in (60.9, True, False, None, "60.9", "٦٠"):
        respuesta = cliente.post("/v2/reservas", json=reserva_v2(duracion=minutos))
        assert respuesta.status_code == 400, (minutos, respuesta.text)
        assert "duracion_min" in respuesta.json()["error"]


def test_consultas_validas_permiten_enteros_como_texto(cliente):
    para_v1 = {"espacio": "N", "fecha": "2027-03-10", "hora": "18"}
    para_v2 = {"espacio": "BIB", "fecha": "2027-03-10", "inicio": "18:30", "duracion_min": "60"}
    assert cliente.get("/v1/disponibilidad", params=para_v1).status_code == 200
    assert cliente.get("/v2/disponibilidad", params=para_v2).status_code == 200


def test_respuesta_rechazada_no_crea_reserva(cliente, sistema):
    respuesta = cliente.post("/v2/reservas", json=reserva_v2(duracion=True))
    assert respuesta.status_code == 400
    assert len(sistema.calendarios.obtener("S-102").a_dict()["reservas"]) == 0
