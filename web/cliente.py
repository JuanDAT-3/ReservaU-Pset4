"""Cliente HTTP de ReservaU para la aplicación web.

Solo conoce los endpoints /v2/ de la API y JSON: no importa nada del dominio ni de los casos de uso.
app.py usa este módulo y muestra como mensajes las excepciones que lanza.
"""

import hashlib
import json
import os
import time
import uuid
from collections.abc import Callable, MutableMapping
from urllib.parse import quote

import httpx

API_URL_LOCAL = "http://localhost:8000"
GARANTIA_CENTAVOS = 500
REINTENTOS = 2
PAUSA_ENTRE_REINTENTOS = 0.5  # segundos; crece con cada reintento: 0.5 s antes del primero, 1 s antes del segundo
SIN_INSTANCIA_DISPONIBLE = {502, 503, 504}


class ErrorDeReservaU(Exception):
    def __init__(self, mensaje: str, codigo: int | None = None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo


class RechazoDeNegocio(ErrorDeReservaU):
    """La API respondió 4xx: recibió la solicitud y una regla la rechazó (409 ocupada, 422 fuera de horario...)."""


class SolicitudEnProceso(RechazoDeNegocio):
    """409 porque una solicitud con la misma Idempotency-Key todavía se procesa: se reenvía con la misma clave."""


class FallaDeComunicacion(ErrorDeReservaU):
    """Sin respuesta, o un 5xx: no se sabe si la API aplicó la operación. Reenviar con la misma clave no la duplica."""


class ClienteReservaU:
    """Una llamada por caso de uso. Las consultas y los POST con Idempotency-Key se reenvían si se pierde la respuesta;
    la cancelación no, porque un reenvío de una cancelación ya aplicada respondería 409 y confundiría al usuario.
    Antes de cada reenvío espera un poco más que la vez anterior, para no insistir sin pausa a una API que no responde."""

    def __init__(self, url_base: str, transporte: httpx.BaseTransport | None = None, tiempo_limite: float = 10.0,
                 reintentos: int = REINTENTOS, pausa: float = PAUSA_ENTRE_REINTENTOS,
                 esperar: Callable[[float], None] | None = None):
        self.url_base = url_base.rstrip("/")
        self.reintentos = reintentos
        self.pausa = pausa
        self._esperar = esperar or time.sleep
        self._http = httpx.Client(base_url=self.url_base, transport=transporte, timeout=tiempo_limite)

    def salud(self) -> dict:
        return self._enviar("GET", "/health")

    def buscar(self, espacio: str, fecha: str, inicio: str, duracion_min: int) -> list[str]:
        consulta = {"espacio": espacio, "fecha": fecha, "inicio": inicio, "duracion_min": duracion_min}
        return self._enviar("GET", "/v2/disponibilidad", consulta=consulta)["libres"]

    def reservar(self, usuario: str, recurso: str, fecha: str, inicio: str, duracion_min: int, clave: str,
                 parte: str | None = None) -> dict:
        cuerpo = {"usuario": usuario, "recurso": recurso, "fecha": fecha, "inicio": inicio,
                  "duracion_min": duracion_min}
        if parte:
            cuerpo["parte"] = parte
        return self._enviar("POST", "/v2/reservas", cuerpo=cuerpo, clave=clave)

    def consultar(self, id_reserva: str) -> dict:
        return self._enviar("GET", f"/v2/reservas/{quote(id_reserva, safe='')}")

    def cancelar(self, usuario: str, id_reserva: str) -> dict:
        return self._enviar("DELETE", f"/v2/reservas/{quote(id_reserva, safe='')}", cuerpo={"usuario": usuario})

    def pagar(self, usuario: str, id_reserva: str, clave: str, monto_centavos: int = GARANTIA_CENTAVOS) -> dict:
        cuerpo = {"id_reserva": id_reserva, "usuario": usuario, "monto_centavos": monto_centavos}
        return self._enviar("POST", "/v2/pagos", cuerpo=cuerpo, clave=clave)

    def _enviar(self, metodo: str, ruta: str, consulta: dict | None = None, cuerpo: dict | None = None,
                clave: str | None = None) -> dict:
        cabeceras = {"Idempotency-Key": clave} if clave else {}
        reenviable = metodo == "GET" or clave is not None
        falla = None
        for intento in range(1 + (self.reintentos if reenviable else 0)):
            if intento:
                self._esperar(self.pausa * intento)
            try:
                respuesta = self._http.request(metodo, ruta, params=consulta, json=cuerpo, headers=cabeceras)
            except httpx.TransportError as e:
                falla = FallaDeComunicacion(f"No llegó la respuesta de la API ({type(e).__name__}).")
                continue
            if respuesta.status_code in SIN_INSTANCIA_DISPONIBLE:
                falla = FallaDeComunicacion(_mensaje(_json(respuesta)) or f"La API respondió {respuesta.status_code}.",
                                            respuesta.status_code)
                continue
            return _resultado(respuesta)
        raise falla


def _json(respuesta: httpx.Response):
    try:
        return respuesta.json()
    except ValueError:
        return None


def _resultado(respuesta: httpx.Response) -> dict:
    codigo, datos = respuesta.status_code, _json(respuesta)
    if 200 <= codigo < 300 and isinstance(datos, dict):
        return datos
    mensaje = _mensaje(datos) or f"La API respondió {codigo}."
    if 400 <= codigo < 500 and isinstance(datos, dict):
        if codigo == 409 and "procesando" in mensaje:
            raise SolicitudEnProceso(mensaje, codigo)
        raise RechazoDeNegocio(mensaje, codigo)
    raise FallaDeComunicacion(mensaje, codigo)


def _mensaje(datos) -> str:
    """El texto del rechazo: {"error"} de ReservaU, {"motivo"} del pago o {"detail"} de FastAPI."""
    if not isinstance(datos, dict):
        return ""
    for campo in ("error", "motivo", "detail"):
        if isinstance(datos.get(campo), str):
            return datos[campo]
    if isinstance(datos.get("detail"), list):
        return "; ".join(_detalle_de_validacion(d) for d in datos["detail"] if isinstance(d, dict))
    return ""


def _detalle_de_validacion(detalle: dict) -> str:
    campo = ".".join(str(p) for p in detalle.get("loc", []) if p not in ("body", "query", "path"))
    return f"{campo}: {detalle.get('msg', '')}" if campo else str(detalle.get("msg", ""))


def crear_cliente() -> ClienteReservaU:
    return ClienteReservaU(os.environ.get("API_URL") or API_URL_LOCAL)


class ClavesIdempotentes:
    """Una Idempotency-Key por operación, guardada en st.session_state para que sobreviva a cada ejecución del script.

    Reenviar los mismos datos reutiliza la clave: la API devuelve la respuesta guardada y no crea ni cobra dos veces.
    Datos distintos, un rechazo definitivo o la cancelación de lo que la clave creó dan paso a una clave nueva.
    """

    def __init__(self, almacen: MutableMapping):
        self._almacen = almacen

    def para(self, operacion: str, datos: dict) -> str:
        huella = hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()
        previa = self._almacen.get(operacion)
        if previa and previa["huella"] == huella:
            return previa["clave"]
        clave = f"web-{operacion}-{uuid.uuid4().hex}"
        self._almacen[operacion] = {"huella": huella, "clave": clave, "resultado": None}
        return clave

    def asociar(self, operacion: str, id_resultado: str) -> None:
        if operacion in self._almacen:
            self._almacen[operacion]["resultado"] = id_resultado

    def descartar(self, operacion: str) -> None:
        self._almacen.pop(operacion, None)

    def descartar_por_resultado(self, id_resultado: str) -> None:
        for operacion in [op for op, c in self._almacen.items() if c["resultado"] == id_resultado]:
            del self._almacen[operacion]
