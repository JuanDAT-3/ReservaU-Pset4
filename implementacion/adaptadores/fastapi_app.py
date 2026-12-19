"""Adaptador HTTP FastAPI para ReservaU.

Las rutas se traducen a casos de uso; la validación de las reglas
sigue exclusivamente en el dominio y en los casos de uso del PSet 3.
"""

import hashlib
import json
import os
from collections.abc import Callable
from datetime import date, datetime, time
from typing import Any

from dominio.errores import (
    ConflictoDeVersionError,
    HorarioNoPermitidoError,
    LimiteDiarioError,
    OfertaNoVigenteError,
    OperacionNoAutorizadaError,
    RecursoNoDisponibleError,
    ReglaDeNegocioError,
    ReservaNoActivaError,
    SolicitanteSuspendidoError,
    ValorInvalidoError,
)
from dominio.franja import Franja
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from adaptadores.cabeceras_http import instalar_cabeceras

# La API conserva los códigos que ya usaba la implementación de ReservaU.
ERRORES_HTTP = (
    (ValorInvalidoError, 400),
    (SolicitanteSuspendidoError, 403),
    (OperacionNoAutorizadaError, 403),
    (RecursoNoDisponibleError, 409),
    (LimiteDiarioError, 409),
    (ReservaNoActivaError, 409),
    (ConflictoDeVersionError, 409),
    (OfertaNoVigenteError, 410),
    (HorarioNoPermitidoError, 422),
    (ReglaDeNegocioError, 422),
    (KeyError, 404),
    (IndexError, 404),
    (ValueError, 400),
    (TypeError, 400),
)


class Campos(dict):
    """Campos requeridos del contrato: campos ausentes generan HTTP 400."""

    def __missing__(self, campo):
        raise ValorInvalidoError(f"Falta el campo: {campo}")


def _entero_estricto(valor: Any, campo: str) -> int:
    """Acepta enteros JSON y dígitos ASCII de consultas; nunca trunca floats o booleanos."""
    if type(valor) is int:
        return valor
    if isinstance(valor, str) and valor.isascii() and valor.isdecimal():
        return int(valor)
    raise ValorInvalidoError(f"{campo} debe ser un número entero")


def _franja(version: str, datos: Campos) -> Franja:
    fecha = date.fromisoformat(datos["fecha"])
    if version == "v1":
        hora = _entero_estricto(datos["hora"], "hora")
        return Franja(datetime.combine(fecha, time(hora)), 60)
    minutos = _entero_estricto(datos["duracion_min"], "duracion_min")
    return Franja(datetime.combine(fecha, time.fromisoformat(datos["inicio"])), minutos)


def _vista_reserva(vista, version: str) -> dict[str, Any]:
    respuesta = {
        "id": vista.id_reserva,
        "recurso": vista.id_recurso,
        "fecha": vista.franja.inicio.date().isoformat(),
        "estado": vista.estado.value,
    }
    if version == "v1":
        respuesta["hora"] = vista.franja.inicio.hour
    else:
        respuesta.update({
            "parte": vista.parte,
            "inicio": f"{vista.franja.inicio:%H:%M}",
            "duracion_min": vista.franja.duracion_min,
        })
    return respuesta


def _interpretar_excepcion(error: Exception) -> tuple[int, dict[str, Any]]:
    for tipo, codigo in ERRORES_HTTP:
        if isinstance(error, tipo):
            return codigo, {"error": str(error).strip("'")}
    # No exponer trazas o datos internos a un cliente HTTP.
    return 500, {"error": "Error interno del servidor"}


def crear_app(
    *,
    sistema=None,
    casos: dict | None = None,
    almacen=None,
    entorno: str | None = None,
    commit: str | None = None,
) -> FastAPI:
    """Crea una API HTTP con dependencias inyectables para TestClient.

    Sin argumentos usa arranque.py (memoria). En el despliegue, el equipo
    sustituirá los adaptadores de persistencia por PostgreSQL sin tocar
    este módulo ni los casos de uso.
    """
    if sistema is None and (casos is None or almacen is None):
        from adaptadores.arranque import construir_sistema

        sistema = construir_sistema()

    if casos is None:
        casos = sistema.instancias[0]._casos
    if almacen is None:
        almacen = sistema.instancias[0]._almacen

    entorno_actual = entorno if entorno is not None else os.getenv("ENTORNO", os.getenv("APP_ENV", "dev"))
    commit_actual = commit if commit is not None else os.getenv("COMMIT_SHA", "local")
    aplicacion = FastAPI(title="ReservaU", description="API versionada /v1 y /v2", version="4.0.0")
    instalar_cabeceras(aplicacion)

    # Referencias a dependencias, no datos de estudiantes ni claves locales.
    aplicacion.state.sistema = sistema
    aplicacion.state.casos = casos
    aplicacion.state.almacen = almacen

    def ejecutar_seguro(operacion: Callable[[], tuple[int, dict]]) -> tuple[int, dict]:
        try:
            return operacion()
        except Exception as exc:  # noqa: BLE001 - toda falla inesperada se traduce a HTTP 500 sin trazas
            return _interpretar_excepcion(exc)

    def ejecutar_con_idempotencia(
        clave: str,
        ruta: str,
        datos: dict[str, Any],
        operacion: Callable[[], tuple[int, dict]],
    ) -> tuple[int, dict]:
        huella = hashlib.sha256(
            json.dumps([ruta, datos], sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        estado, respuesta_anterior = almacen.iniciar(clave, huella)
        if estado == "otro_cuerpo":
            return 422, {"error": "La misma Idempotency-Key llegó con otro cuerpo"}
        if estado == "en_proceso":
            return 409, {"error": "La solicitud con esa clave todavía se está procesando"}
        if estado == "repetida":
            # La web distingue la respuesta recuperada de una operación nueva.
            return respuesta_anterior["codigo"], dict(respuesta_anterior["cuerpo"], repetida=True)
        codigo, cuerpo = ejecutar_seguro(operacion)
        if codigo >= 500:
            almacen.liberar(clave)
        else:
            almacen.completar(clave, {"codigo": codigo, "cuerpo": cuerpo})
        return codigo, cuerpo

    async def recibir_json(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
        try:
            datos = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return None, JSONResponse(status_code=400, content={"error": "JSON inválido"})
        if not isinstance(datos, dict):
            return None, JSONResponse(status_code=400, content={"error": "El cuerpo debe ser un objeto JSON"})
        return datos, None

    async def responder(
        request: Request,
        operacion: Callable[[Campos, str | None], tuple[int, dict]],
        *,
        acepta_idempotencia: bool = False,
        datos_query: bool = False,
    ) -> JSONResponse:
        if datos_query:
            datos = dict(request.query_params)
        else:
            datos, error = await recibir_json(request)
            if error is not None:
                return error
        clave = request.headers.get("Idempotency-Key")
        if clave is not None and not clave.strip():
            return JSONResponse(status_code=400, content={"error": "Idempotency-Key vacía"})
        valores = Campos(datos)

        def trabajo():
            operacion_real = lambda: operacion(valores, clave)
            if acepta_idempotencia and clave:
                return ejecutar_con_idempotencia(clave, request.url.path, datos, operacion_real)
            return ejecutar_seguro(operacion_real)

        codigo, cuerpo = await run_in_threadpool(trabajo)
        return JSONResponse(status_code=codigo, content=cuerpo)

    @aplicacion.get("/health", tags=["Salud"])
    def health():
        return {"estado": "ok", "entorno": entorno_actual, "commit": commit_actual}

    def reservar(version: str, c: Campos, _clave: str | None):
        franja = _franja(version, c)
        vista = casos["reservar"].ejecutar(c["usuario"], c["recurso"], c.get("parte"), franja)
        cuerpo = _vista_reserva(vista, version)
        if vista.requiere_garantia:
            cuerpo["garantia"] = "pendiente: POST /v2/pagos"
        return 201, cuerpo

    def consultar(version: str, c: Campos, _clave: str | None):
        return 200, {"libres": casos["buscar"].ejecutar(c["espacio"], _franja(version, c))}

    def leer(version: str, id_reserva: str):
        return 200, _vista_reserva(casos["leer"](id_reserva), version)

    def cancelar(id_reserva: str, c: Campos):
        vista = casos["cancelar"].ejecutar(c["usuario"], id_reserva)
        return 200, {"id": vista.id_reserva, "estado": vista.estado.value}

    @aplicacion.get("/v1/disponibilidad", tags=["v1"])
    async def disponibilidad_v1(request: Request):
        return await responder(request, lambda c, k: consultar("v1", c, k), datos_query=True)

    @aplicacion.get("/v2/disponibilidad", tags=["v2"])
    async def disponibilidad_v2(request: Request):
        return await responder(request, lambda c, k: consultar("v2", c, k), datos_query=True)

    @aplicacion.post("/v1/reservas", tags=["v1"])
    async def reservas_v1(request: Request):
        return await responder(request, lambda c, k: reservar("v1", c, k))

    @aplicacion.post("/v2/reservas", tags=["v2"])
    async def reservas_v2(request: Request):
        return await responder(request, lambda c, k: reservar("v2", c, k), acepta_idempotencia=True)

    @aplicacion.get("/v1/reservas/{id_reserva}", tags=["v1"])
    def leer_v1(id_reserva: str):
        codigo, cuerpo = ejecutar_seguro(lambda: leer("v1", id_reserva))
        return JSONResponse(status_code=codigo, content=cuerpo)

    @aplicacion.get("/v2/reservas/{id_reserva}", tags=["v2"])
    def leer_v2(id_reserva: str):
        codigo, cuerpo = ejecutar_seguro(lambda: leer("v2", id_reserva))
        return JSONResponse(status_code=codigo, content=cuerpo)

    @aplicacion.delete("/v1/reservas/{id_reserva}", tags=["v1"])
    async def cancelar_v1(id_reserva: str, request: Request):
        return await responder(request, lambda c, k: cancelar(id_reserva, c))

    @aplicacion.delete("/v2/reservas/{id_reserva}", tags=["v2"])
    async def cancelar_v2(id_reserva: str, request: Request):
        return await responder(request, lambda c, k: cancelar(id_reserva, c))

    # Alias útil para los clientes HTTP nuevos, sin quitar DELETE antiguo.
    @aplicacion.post("/v2/reservas/{id_reserva}/cancelar", tags=["v2"])
    async def cancelar_v2_post(id_reserva: str, request: Request):
        return await responder(request, lambda c, k: cancelar(id_reserva, c))

    @aplicacion.post("/v2/lista-espera", tags=["v2"])
    async def unirse_espera(request: Request):
        def accion(c: Campos, _clave: str | None):
            posicion = casos["unirse"].ejecutar(c["usuario"], c["recurso"], c.get("parte"), _franja("v2", c))
            return 201, {"posicion": posicion}

        return await responder(request, accion)

    @aplicacion.post("/v2/ofertas/aceptar", tags=["v2"])
    async def aceptar_oferta(request: Request):
        def accion(c: Campos, _clave: str | None):
            vista = casos["aceptar"].ejecutar(c["usuario"], c["recurso"], c.get("parte"), _franja("v2", c))
            return 201, _vista_reserva(vista, "v2")

        return await responder(request, accion)

    @aplicacion.post("/v2/pagos", tags=["v2"])
    async def pagar(request: Request):
        def accion(c: Campos, clave: str | None):
            # Clave opcional como en el contrato anterior; el cliente debe enviarla
            # para obtener idempotencia en toda la petición HTTP.
            clave_pago = clave or f"pago-{c['id_reserva']}"
            resultado = casos["pagar"].ejecutar(c["id_reserva"], c["usuario"], c["monto_centavos"], clave_pago)
            return (201 if resultado["aprobado"] else 402), resultado

        return await responder(request, accion, acepta_idempotencia=True)

    return aplicacion
