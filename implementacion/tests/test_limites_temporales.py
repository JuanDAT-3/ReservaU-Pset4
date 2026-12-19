"""Límites de tiempo con la API y el reloj de prueba en memoria."""

import pytest


def reservar(cliente, recurso, fecha, inicio):
    franja = {"recurso": recurso, "fecha": fecha, "inicio": inicio, "duracion_min": 60}
    respuesta = cliente.post(
        "/v2/reservas",
        json=dict(franja, usuario="U1"),
        headers={"Idempotency-Key": "reserva-limite"},
    )
    assert respuesta.status_code == 201
    return respuesta.json()["id"], franja


def cancelar(cliente, reserva):
    respuesta = cliente.request(
        "DELETE", f"/v2/reservas/{reserva}", json={"usuario": "U1"}
    )
    assert respuesta.status_code == 200


@pytest.mark.parametrize("minutos", [14, 15])
def test_oferta_cambia_de_turno_al_cumplir_quince_minutos(cliente, sistema, minutos):
    reserva, franja = reservar(cliente, "S-102", "2027-03-02", "18:00")
    for posicion, usuario in enumerate(("U2", "U3"), start=1):
        ingreso = cliente.post("/v2/lista-espera", json=dict(franja, usuario=usuario))
        assert ingreso.status_code == 201
        assert ingreso.json()["posicion"] == posicion
    cancelar(cliente, reserva)
    sistema.reloj.avanzar(minutos=minutos)
    sistema.vencer_ofertas.ejecutar()
    primera = cliente.post("/v2/ofertas/aceptar", json=dict(franja, usuario="U2"))
    if minutos == 14:
        assert primera.status_code == 201
    else:
        assert primera.status_code == 410
        segunda = cliente.post("/v2/ofertas/aceptar", json=dict(franja, usuario="U3"))
        assert segunda.status_code == 201


@pytest.mark.parametrize(("minutos", "reembolsos"), [(0, 1), (1, 0)])
def test_garantia_con_dos_horas_exactas_y_un_minuto_menos(
    cliente, sistema, minutos, reembolsos
):
    # El reloj de ReservaU comienza el 1 de marzo de 2027 a las 08:00.
    reserva, _ = reservar(cliente, "CT", "2027-03-01", "10:00")
    pago = cliente.post(
        "/v2/pagos",
        headers={"Idempotency-Key": "garantia-limite"},
        json={"id_reserva": reserva, "usuario": "U1", "monto_centavos": 500},
    )
    assert pago.status_code == 201
    sistema.reloj.avanzar(minutos=minutos)
    cancelar(cliente, reserva)
    sistema.trabajador_pagos.procesar()
    assert sistema.pasarela.cargos_de("U1") == 1
    assert len(sistema.pasarela.reembolsos) == reembolsos
