import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, time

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


@dataclass
class Solicitud:
    metodo: str
    ruta: str
    cuerpo: dict = field(default_factory=dict)
    cabeceras: dict = field(default_factory=dict)


@dataclass
class Respuesta:
    codigo: int
    cuerpo: dict
    instancia: str = ""


class Cuerpo(dict):
    """Cuerpo JSON: si falta un campo obligatorio es un 400, no un 404."""

    def __missing__(self, campo):
        raise ValorInvalidoError(f"Falta el campo: {campo}")


ERRORES = [
    (ValorInvalidoError, 400), (SolicitanteSuspendidoError, 403), (OperacionNoAutorizadaError, 403),
    (RecursoNoDisponibleError, 409), (LimiteDiarioError, 409), (ReservaNoActivaError, 409),
    (ConflictoDeVersionError, 409), (OfertaNoVigenteError, 410), (HorarioNoPermitidoError, 422),
    (ReglaDeNegocioError, 422), (KeyError, 404), (IndexError, 404), (ValueError, 400), (TypeError, 400),
]


class ApiReservaU:
    """Adaptador de entrada REST. Sin estado: en self solo hay referencias a casos de uso y al almacén compartido."""

    def __init__(self, nombre: str, casos: dict, almacen):
        self.nombre = nombre
        self._casos = casos
        self._almacen = almacen
        self.vivo = True
        self.caer_despues_de_procesar = False

    def manejar(self, sol: Solicitud) -> Respuesta:
        if not self.vivo:
            raise ConnectionError(f"{self.nombre} no responde")
        if sol.metodo == "GET" and sol.ruta == "/health":
            return Respuesta(200, {"estado": "ok"}, self.nombre)
        clave = sol.cabeceras.get("Idempotency-Key")
        if sol.metodo == "POST" and sol.ruta in ("/v2/reservas", "/v2/pagos") and clave:
            return self._idempotente(sol, clave)
        return self._enrutar(sol)

    def _idempotente(self, sol: Solicitud, clave: str) -> Respuesta:
        huella = hashlib.sha256(json.dumps([sol.ruta, sol.cuerpo], sort_keys=True).encode()).hexdigest()
        estado, guardada = self._almacen.iniciar(clave, huella)
        if estado == "otro_cuerpo":
            return Respuesta(422, {"error": "La misma Idempotency-Key llegó con otro cuerpo"}, self.nombre)
        if estado == "en_proceso":
            return Respuesta(409, {"error": "La solicitud con esa clave todavía se está procesando"}, self.nombre)
        if estado == "repetida":
            return Respuesta(guardada["codigo"], dict(guardada["cuerpo"], repetida=True), self.nombre)
        respuesta = self._enrutar(sol)
        if respuesta.codigo >= 500:
            self._almacen.liberar(clave)
        else:
            self._almacen.completar(clave, {"codigo": respuesta.codigo, "cuerpo": respuesta.cuerpo})
        if self.caer_despues_de_procesar:
            self.vivo = False
            raise ConnectionError(f"{self.nombre} se cayó antes de responder")
        return respuesta

    def _enrutar(self, sol: Solicitud) -> Respuesta:
        partes = sol.ruta.strip("/").split("/")
        sol = Solicitud(sol.metodo, sol.ruta, Cuerpo(sol.cuerpo), sol.cabeceras)
        try:
            version, recurso = partes[0], partes[1]
            if recurso == "disponibilidad" and sol.metodo == "GET":
                cuerpo = self._disponibilidad(version, sol.cuerpo)
                return Respuesta(200, cuerpo, self.nombre)
            if recurso == "reservas" and sol.metodo == "POST":
                return Respuesta(201, self._reservar(version, sol.cuerpo), self.nombre)
            if recurso == "reservas" and sol.metodo == "GET":
                return Respuesta(200, self._leer(version, partes[2]), self.nombre)
            if recurso == "reservas" and sol.metodo == "DELETE":
                vista = self._casos["cancelar"].ejecutar(sol.cuerpo["usuario"], partes[2])
                return Respuesta(200, {"id": vista.id_reserva, "estado": vista.estado.value}, self.nombre)
            if version == "v2" and recurso == "lista-espera" and sol.metodo == "POST":
                c = sol.cuerpo
                pos = self._casos["unirse"].ejecutar(c["usuario"], c["recurso"], c.get("parte"), self._franja_v2(c))
                return Respuesta(201, {"posicion": pos}, self.nombre)
            if version == "v2" and recurso == "ofertas" and partes[2] == "aceptar" and sol.metodo == "POST":
                c = sol.cuerpo
                vista = self._casos["aceptar"].ejecutar(c["usuario"], c["recurso"], c.get("parte"), self._franja_v2(c))
                return Respuesta(201, self._formato_v2(vista), self.nombre)
            if version == "v2" and recurso == "pagos" and sol.metodo == "POST":
                c = sol.cuerpo
                clave = sol.cabeceras.get("Idempotency-Key", f"pago-{c['id_reserva']}")
                res = self._casos["pagar"].ejecutar(c["id_reserva"], c["usuario"], c["monto_centavos"], clave)
                return Respuesta(201 if res["aprobado"] else 402, res, self.nombre)
            return Respuesta(404, {"error": f"Ruta desconocida {sol.metodo} {sol.ruta}"}, self.nombre)
        except tuple(e for e, _ in ERRORES) as e:
            codigo = next(c for tipo, c in ERRORES if isinstance(e, tipo))
            return Respuesta(codigo, {"error": str(e).strip("'")}, self.nombre)
        except Exception:
            logging.getLogger(__name__).exception("Error inesperado al procesar la solicitud")
            return Respuesta(500, {"error": "Error interno del servidor"}, self.nombre)

    @staticmethod
    def _franja_v1(c: dict) -> Franja:
        return Franja(datetime.combine(date.fromisoformat(c["fecha"]), time(int(c["hora"]))), 60)

    @staticmethod
    def _franja_v2(c: dict) -> Franja:
        return Franja(datetime.combine(date.fromisoformat(c["fecha"]), time.fromisoformat(c["inicio"])), int(c["duracion_min"]))

    def _disponibilidad(self, version: str, c: dict) -> dict:
        franja = self._franja_v1(c) if version == "v1" else self._franja_v2(c)
        return {"libres": self._casos["buscar"].ejecutar(c["espacio"], franja)}

    def _reservar(self, version: str, c: dict) -> dict:
        franja = self._franja_v1(c) if version == "v1" else self._franja_v2(c)
        parte = c.get("parte")
        vista = self._casos["reservar"].ejecutar(c["usuario"], c["recurso"], parte, franja)
        cuerpo = self._formato_v1(vista) if version == "v1" else self._formato_v2(vista)
        if vista.requiere_garantia:
            cuerpo["garantia"] = "pendiente: POST /v2/pagos"
        return cuerpo

    def _leer(self, version: str, id_reserva: str) -> dict:
        vista = self._casos["leer"](id_reserva)
        return self._formato_v1(vista) if version == "v1" else self._formato_v2(vista)

    @staticmethod
    def _formato_v1(v) -> dict:
        return {"id": v.id_reserva, "recurso": v.id_recurso, "fecha": v.franja.inicio.date().isoformat(),
                "hora": v.franja.inicio.hour, "estado": v.estado.value}

    @staticmethod
    def _formato_v2(v) -> dict:
        return {"id": v.id_reserva, "recurso": v.id_recurso, "parte": v.parte,
                "fecha": v.franja.inicio.date().isoformat(), "inicio": f"{v.franja.inicio:%H:%M}",
                "duracion_min": v.franja.duracion_min, "estado": v.estado.value}


class BalanceadorDeCarga:
    """Round robin entre instancias sanas. Antes de enviar, revisa el health check."""

    def __init__(self, instancias: list[ApiReservaU], traza):
        self.instancias = instancias
        self.traza = traza
        self._turno = 0
        self._candado = threading.Lock()

    def _sana(self, instancia: ApiReservaU) -> bool:
        try:
            return instancia.manejar(Solicitud("GET", "/health")).codigo == 200
        except ConnectionError:
            return False

    def proxima(self) -> ApiReservaU:
        for k in range(len(self.instancias)):
            instancia = self.instancias[(self._turno + k) % len(self.instancias)]
            if self._sana(instancia):
                return instancia
        raise RuntimeError("No hay instancias sanas")

    def enviar(self, sol: Solicitud) -> Respuesta:
        for _ in range(len(self.instancias)):
            with self._candado:
                instancia = self.instancias[self._turno % len(self.instancias)]
                self._turno += 1
            if not self._sana(instancia):
                self.traza.paso(f"[Balanceador] {instancia.nombre} no pasa el health check: se salta")
                continue
            try:
                return instancia.manejar(sol)
            except ConnectionError as e:
                self.traza.paso(f"[Balanceador] {e}: responde 502 al cliente")
                return Respuesta(502, {"error": str(e)}, instancia.nombre)
        return Respuesta(503, {"error": "No hay instancias sanas"})


class RedSimulada:
    """La red entre la app y el balanceador. Puede perder respuestas que el servidor sí procesó."""

    def __init__(self, balanceador: BalanceadorDeCarga):
        self.balanceador = balanceador
        self.respuestas_a_perder = 0

    def enviar(self, sol: Solicitud) -> Respuesta:
        respuesta = self.balanceador.enviar(sol)
        if self.respuestas_a_perder > 0:
            self.respuestas_a_perder -= 1
            raise TimeoutError(f"la respuesta de {respuesta.instancia} se perdió en la red")
        return respuesta


def crear_app(*, sistema=None, casos=None, almacen=None, entorno=None, commit=None):
    """PSet 4: punto de entrada a FastAPI sin eliminar la API simulada PSet 3."""
    from adaptadores.fastapi_app import crear_app as construir_fastapi

    return construir_fastapi(sistema=sistema, casos=casos, almacen=almacen, entorno=entorno, commit=commit)
