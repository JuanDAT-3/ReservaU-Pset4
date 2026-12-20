import threading
from datetime import datetime, timedelta

from casos_de_uso.puertos import GeneradorIds, Reloj, Trazador


class TrazadorConsola(Trazador):
    _candado = threading.Lock()

    def __init__(self):
        self.silencio = False

    def paso(self, texto: str) -> None:
        if self.silencio:
            return
        with self._candado:
            print(f"      {texto}", flush=True)


class RelojSimulado(Reloj):
    def __init__(self, inicio: datetime):
        self._ahora = inicio

    def ahora(self) -> datetime:
        return self._ahora

    def avanzar(self, minutos: int = 0, segundos: int = 0) -> None:
        self._ahora += timedelta(minutes=minutos, seconds=segundos)


class AlmacenCompartido(GeneradorIds):
    """Almacén compartido por todas las instancias (en producción, Redis): ids y claves de idempotencia."""

    def __init__(self):
        self._candado = threading.Lock()
        self._contadores: dict[str, int] = {}
        self._idempotencia: dict[str, dict] = {}

    def siguiente(self, prefijo: str) -> str:
        with self._candado:
            self._contadores[prefijo] = self._contadores.get(prefijo, 0) + 1
            return f"{prefijo}-{self._contadores[prefijo]:03d}"

    def iniciar(self, clave: str, huella: str) -> tuple[str, object]:
        with self._candado:
            previo = self._idempotencia.get(clave)
            if previo is None:
                self._idempotencia[clave] = {"huella": huella, "respuesta": None}
                return "nueva", None
            if previo["huella"] != huella:
                return "otro_cuerpo", None
            if previo["respuesta"] is None:
                return "en_proceso", None
            return "repetida", previo["respuesta"]

    def completar(self, clave: str, respuesta) -> None:
        with self._candado:
            self._idempotencia[clave]["respuesta"] = respuesta

    def liberar(self, clave: str) -> None:
        with self._candado:
            self._idempotencia.pop(clave, None)
