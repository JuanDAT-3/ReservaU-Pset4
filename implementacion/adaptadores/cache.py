from datetime import timedelta

from casos_de_uso.puertos import CacheDisponibilidad, Reloj
from dominio.eventos import EventoCalendario, ObservadorCalendario


class CacheDisponibilidadMemoria(CacheDisponibilidad):
    """Caché compartida. Cache-aside con tiempo de vida e invalidación por evento."""

    def __init__(self, reloj: Reloj, ttl_segundos: int):
        self._reloj = reloj
        self._ttl = timedelta(seconds=ttl_segundos)
        self._datos: dict[str, tuple] = {}
        self.aciertos = 0
        self.fallos = 0

    def obtener(self, clave):
        entrada = self._datos.get(clave)
        if entrada and self._reloj.ahora() < entrada[1]:
            self.aciertos += 1
            return list(entrada[0])
        self.fallos += 1
        return None

    def guardar(self, clave, valor, ids_recursos):
        self._datos[clave] = (list(valor), self._reloj.ahora() + self._ttl, set(ids_recursos))

    def invalidar_recurso(self, id_recurso: str) -> int:
        claves = [c for c, (_, _, ids) in self._datos.items() if id_recurso in ids]
        for c in claves:
            del self._datos[c]
        return len(claves)


class InvalidadorCache(ObservadorCalendario):
    """Observer: escucha 'ocupada' y 'liberada' y borra las entradas que incluyen ese recurso."""

    def __init__(self, cache: CacheDisponibilidadMemoria):
        self._cache = cache

    def notificar(self, evento: EventoCalendario) -> None:
        self._cache.invalidar_recurso(evento.id_recurso)
