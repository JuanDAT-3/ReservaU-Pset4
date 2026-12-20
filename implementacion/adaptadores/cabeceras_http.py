"""Cabeceras HTTP transversales de la API ReservaU.

- X-Request-ID: se respeta el identificador válido que envíe el cliente
  (por ejemplo, la web) o se genera uno, y se devuelve en toda respuesta,
  incluidos los errores, para correlacionar peticiones en los logs.
- Una línea de log por petición con método, ruta, estado y duración; sin
  query ni cuerpo, para no registrar datos de los estudiantes.
- /v1 se anuncia como deprecada (Deprecation, RFC 9745) y enlaza su ruta
  sucesora en /v2 (Link rel="successor-version", RFC 5829), sin cambiar
  el contrato ni el cuerpo de las respuestas.
"""

import logging
import re
import time
import uuid

from fastapi import FastAPI, Request

CABECERA_REQUEST_ID = "X-Request-ID"
REQUEST_ID_VALIDO = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

MANEJADOR = "reservau-api-stderr"

registro = logging.getLogger("reservau.api")


def configurar_registro() -> None:
    """Emite el log de la API por stderr: Uvicorn solo configura sus propios loggers."""
    registro.setLevel(logging.INFO)
    if not any(getattr(h, "name", "") == MANEJADOR for h in registro.handlers):
        manejador = logging.StreamHandler()
        manejador.set_name(MANEJADOR)
        manejador.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
        registro.addHandler(manejador)


def request_id_de(valor: str | None) -> str:
    """Devuelve el identificador del cliente si es seguro; si no, uno nuevo."""
    if valor and REQUEST_ID_VALIDO.match(valor):
        return valor
    return uuid.uuid4().hex


def sucesora_v2(ruta: str) -> str | None:
    """Ruta equivalente en /v2 para una ruta de /v1, o None si no aplica."""
    if ruta.startswith("/v1/"):
        return "/v2/" + ruta.removeprefix("/v1/")
    return None


def instalar_cabeceras(aplicacion: FastAPI) -> None:
    """Registra el middleware de cabeceras transversales en la aplicación."""
    configurar_registro()

    @aplicacion.middleware("http")
    async def cabeceras_transversales(request: Request, siguiente):
        request_id = request_id_de(request.headers.get(CABECERA_REQUEST_ID))
        request.state.request_id = request_id
        inicio = time.perf_counter()

        respuesta = await siguiente(request)

        respuesta.headers[CABECERA_REQUEST_ID] = request_id
        sucesora = sucesora_v2(request.url.path)
        if sucesora is not None:
            respuesta.headers["Deprecation"] = "true"
            respuesta.headers["Link"] = f'<{sucesora}>; rel="successor-version"'

        registro.info(
            "request_id=%s %s %s status=%d duracion_ms=%.1f",
            request_id,
            request.method,
            request.url.path,
            respuesta.status_code,
            (time.perf_counter() - inicio) * 1000,
        )
        return respuesta
