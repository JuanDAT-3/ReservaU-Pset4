"""Pruebas de punta a punta (e2e) por HTTP real contra la API levantada con Docker Compose.

Nota de diseño (PSet 4):
Los escenarios que dependen del paso del tiempo (como el vencimiento de 15 minutos en lista de
espera o las ventanas de cancelación de 2 h / 24 h) utilizan RelojSimulado en pruebas unitarias
y de integración; intencionalmente NO se prueban como e2e.
"""

import os

import httpx
import pytest

from .conftest import clave_unica, fecha_unica

pytestmark = pytest.mark.e2e


def test_e2e_health_devuelve_estado_entorno_y_sha(cliente_http):
    esperado = os.getenv("GITHUB_SHA") or os.getenv("COMMIT_SHA") or "local"
    web = (os.getenv("WEB_URL") or "http://127.0.0.1:8501").rstrip("/")
    resp = cliente_http.get("/health")

    assert resp.status_code == 200
    datos = resp.json()
    assert datos["estado"] == "ok"
    assert datos.get("entorno")
    assert datos["commit"] == esperado, "La API ejecuta otra versión"

    version = httpx.get(f"{web}/app/static/version.txt", timeout=10)
    assert version.status_code == 200
    assert version.text.strip() == esperado, "La web ejecuta otra versión"


def test_e2e_busqueda_disponibilidad_jerarquica(cliente_http):
    dia = fecha_unica()
    r = cliente_http.post(
        "/v2/reservas",
        json={"usuario": "U1", "recurso": "P-101", "fecha": dia, "inicio": "18:00", "duracion_min": 60},
        headers={"Idempotency-Key": clave_unica("e1-proy")},
    )
    assert r.status_code == 201

    for espacio in ("N", "BIB", "BIB-P1", "S-101"):
        disp = cliente_http.get(
            "/v2/disponibilidad",
            params={"espacio": espacio, "fecha": dia, "inicio": "18:00", "duracion_min": 60},
        )
        assert disp.status_code == 200
        libres = disp.json()["libres"]
        assert "Proyector Sala 101" not in libres
        assert "Sala 101" in libres


def test_e2e_cancha_divisible_parcial_y_completa_conflicto(cliente_http):
    dia = fecha_unica()
    r_mitad = cliente_http.post(
        "/v2/reservas",
        json={"usuario": "U2", "recurso": "CP", "parte": "A", "fecha": dia, "inicio": "10:00", "duracion_min": 60},
        headers={"Idempotency-Key": clave_unica("e2-a")},
    )
    assert r_mitad.status_code == 201

    disp_antes = cliente_http.get(
        "/v2/disponibilidad",
        params={"espacio": "CP", "fecha": dia, "inicio": "10:00", "duracion_min": 60},
    )
    assert disp_antes.status_code == 200
    assert disp_antes.json()["libres"] == ["Cancha principal (mitad B)"]

    r_completa = cliente_http.post(
        "/v2/reservas",
        json={
            "usuario": "U1",
            "recurso": "CP",
            "parte": "completa",
            "fecha": dia,
            "inicio": "10:00",
            "duracion_min": 60,
        },
        headers={"Idempotency-Key": clave_unica("e2-completa")},
    )
    assert r_completa.status_code == 409


def test_e2e_limite_dos_reservas_mismo_recurso_por_dia(cliente_http):
    dia = fecha_unica()
    for hora in ("08:00", "10:00"):
        ok = cliente_http.post(
            "/v2/reservas",
            json={"usuario": "U4", "recurso": "S-201", "fecha": dia, "inicio": hora, "duracion_min": 60},
            headers={"Idempotency-Key": clave_unica(f"e3-{hora}")},
        )
        assert ok.status_code == 201

    tercera = cliente_http.post(
        "/v2/reservas",
        json={"usuario": "U4", "recurso": "S-201", "fecha": dia, "inicio": "12:00", "duracion_min": 60},
        headers={"Idempotency-Key": clave_unica("e3-12")},
    )
    assert tercera.status_code == 409

    disp = cliente_http.get(
        "/v2/disponibilidad",
        params={"espacio": "S-201", "fecha": dia, "inicio": "12:00", "duracion_min": 60},
    )
    assert disp.status_code == 200
    assert disp.json()["libres"] == ["Sala 201"]


def test_e2e_crear_consultar_y_cancelar_reserva(cliente_http):
    dia = fecha_unica()
    clave = clave_unica("e2e-ciclo")
    payload = {"usuario": "U1", "recurso": "S-102", "fecha": dia, "inicio": "14:00", "duracion_min": 60}

    creada = cliente_http.post("/v2/reservas", json=payload, headers={"Idempotency-Key": clave})
    assert creada.status_code == 201
    id_reserva = creada.json()["id"]

    # Reenviar con la misma Idempotency-Key no duplica la reserva
    repetida = cliente_http.post("/v2/reservas", json=payload, headers={"Idempotency-Key": clave})
    assert repetida.status_code == 201
    assert repetida.json()["id"] == id_reserva

    lectura = cliente_http.get(f"/v2/reservas/{id_reserva}")
    assert lectura.status_code == 200
    assert lectura.json()["estado"] == "Activa"

    cancelada = cliente_http.request("DELETE", f"/v2/reservas/{id_reserva}", json={"usuario": "U1"})
    assert cancelada.status_code == 200
    assert cancelada.json()["estado"] == "Cancelada"


def test_e2e_pago_garantia_e_idempotencia_http(cliente_http):
    dia = fecha_unica()
    reserva = cliente_http.post(
        "/v2/reservas",
        json={"usuario": "U2", "recurso": "CT", "fecha": dia, "inicio": "16:00", "duracion_min": 60},
        headers={"Idempotency-Key": clave_unica("e2e-res-ct")},
    )
    assert reserva.status_code == 201
    id_reserva = reserva.json()["id"]

    clave_pago = clave_unica("e2e-pago")
    pago = {"id_reserva": id_reserva, "usuario": "U2", "monto_centavos": 500}

    p1 = cliente_http.post("/v2/pagos", json=pago, headers={"Idempotency-Key": clave_pago})
    assert p1.status_code == 201
    assert p1.json()["aprobado"] is True

    p2 = cliente_http.post("/v2/pagos", json=pago, headers={"Idempotency-Key": clave_pago})
    assert p2.status_code == 201
    assert p2.json()["id_garantia"] == p1.json()["id_garantia"]

    # Misma clave con monto distinto debe rechazarse con 422
    conflicto = cliente_http.post(
        "/v2/pagos",
        json={"id_reserva": id_reserva, "usuario": "U2", "monto_centavos": 1000},
        headers={"Idempotency-Key": clave_pago},
    )
    assert conflicto.status_code == 422


def test_e2e_interoperabilidad_v1_y_v2(cliente_http):
    dia = fecha_unica()
    r_v1 = cliente_http.post(
        "/v1/reservas",
        json={"usuario": "U4", "recurso": "S-201", "fecha": dia, "hora": 18},
    )
    assert r_v1.status_code == 201

    r_v2 = cliente_http.post(
        "/v2/reservas",
        json={"usuario": "U3", "recurso": "S-101", "fecha": dia, "inicio": "18:30", "duracion_min": 90},
        headers={"Idempotency-Key": clave_unica("e2e-v2")},
    )
    assert r_v2.status_code == 201

    lectura_v2 = cliente_http.get(f"/v2/reservas/{r_v1.json()['id']}")
    assert lectura_v2.status_code == 200
    assert lectura_v2.json()["inicio"] == "18:00"
    assert lectura_v2.json()["duracion_min"] == 60

    lectura_v1 = cliente_http.get(f"/v1/reservas/{r_v2.json()['id']}")
    assert lectura_v1.status_code == 200
    assert lectura_v1.json()["hora"] == 18
