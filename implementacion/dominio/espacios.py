from abc import ABC, abstractmethod
from datetime import time

from dominio.errores import HorarioNoPermitidoError, ValorInvalidoError
from dominio.franja import Franja


class Espacio(ABC):
    """Composite: cualquier nodo del árbol responde a buscar_libres de la misma forma."""

    def __init__(self, id_espacio: str, nombre: str):
        self.id = id_espacio
        self.nombre = nombre
        self.sede = None

    def asignar_sede(self, sede) -> None:
        self.sede = sede

    @abstractmethod
    def buscar_libres(self, franja: Franja, calendarios) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def ids_recursos(self) -> set[str]:
        raise NotImplementedError

    @abstractmethod
    def buscar(self, id_espacio: str):
        raise NotImplementedError


class EspacioCompuesto(Espacio):
    def __init__(self, id_espacio: str, nombre: str):
        super().__init__(id_espacio, nombre)
        self._hijos: list[Espacio] = []

    def agregar(self, espacio: Espacio) -> "EspacioCompuesto":
        self._hijos.append(espacio)
        espacio.asignar_sede(self.sede)
        return self

    def asignar_sede(self, sede) -> None:
        super().asignar_sede(sede)
        for hijo in self._hijos:
            hijo.asignar_sede(sede)

    def buscar_libres(self, franja, calendarios):
        libres = []
        for hijo in self._hijos:
            libres.extend(hijo.buscar_libres(franja, calendarios))
        return libres

    def ids_recursos(self):
        ids = set()
        for hijo in self._hijos:
            ids |= hijo.ids_recursos()
        return ids

    def buscar(self, id_espacio):
        if self.id == id_espacio:
            return self
        for hijo in self._hijos:
            encontrado = hijo.buscar(id_espacio)
            if encontrado:
                return encontrado
        return None


class Sede(EspacioCompuesto):
    def __init__(self, id_espacio: str, nombre: str, apertura: time, cierre: time, canal: str):
        super().__init__(id_espacio, nombre)
        self.apertura = apertura
        self.cierre = cierre
        self.canal = canal
        self.sede = self

    def validar_horario(self, franja: Franja) -> None:
        if not (self.apertura <= franja.inicio.time() and franja.fin.date() == franja.inicio.date()
                and franja.fin.time() <= self.cierre):
            raise HorarioNoPermitidoError(f"{franja} está fuera del horario de {self.nombre}")


class Edificio(EspacioCompuesto):
    pass


class Piso(EspacioCompuesto):
    pass


class Recurso(Espacio):
    """Hoja del árbol: lo que se reserva. Tiene su propio calendario."""

    requiere_garantia = False

    def partes(self) -> list[str]:
        return ["unica"]

    def nombre_parte(self, parte: str) -> str:
        return self.nombre

    def validar_franja(self, franja: Franja) -> None:
        pass

    def validar_parte(self, parte: str) -> None:
        if parte not in self.partes():
            raise ValorInvalidoError(f"{self.nombre} no tiene la parte '{parte}'")

    def buscar_libres(self, franja, calendarios):
        calendario = calendarios(self.id)
        return [self.nombre_parte(p) for p in self.partes() if calendario.esta_libre(franja, p)]

    def ids_recursos(self):
        return {self.id}

    def buscar(self, id_espacio):
        return self if self.id == id_espacio else None


class Cancha(Recurso):
    requiere_garantia = True

    def validar_franja(self, franja):
        if franja.inicio.minute != 0 or franja.duracion_min % 60:
            raise ValorInvalidoError("Las canchas se reservan por horas completas")


class CanchaDivisible(Cancha):
    """Se reserva completa o por mitades, con un solo calendario (todo o nada)."""

    def partes(self):
        return ["completa", "A", "B"]

    def nombre_parte(self, parte):
        return f"{self.nombre} (completa)" if parte == "completa" else f"{self.nombre} (mitad {parte})"


class Sala(Recurso):
    def __init__(self, id_espacio: str, nombre: str, proyector: "Proyector" = None):
        super().__init__(id_espacio, nombre)
        self.proyector = proyector

    def asignar_sede(self, sede):
        super().asignar_sede(sede)
        if self.proyector:
            self.proyector.asignar_sede(sede)

    def validar_franja(self, franja):
        if franja.duracion_min not in (30, 60, 90):
            raise ValorInvalidoError("Las salas se reservan por bloques de 30, 60 o 90 minutos")

    def buscar_libres(self, franja, calendarios):
        libres = super().buscar_libres(franja, calendarios)
        if self.proyector:
            libres.extend(self.proyector.buscar_libres(franja, calendarios))
        return libres

    def ids_recursos(self):
        return {self.id} | (self.proyector.ids_recursos() if self.proyector else set())

    def buscar(self, id_espacio):
        if self.id == id_espacio:
            return self
        return self.proyector.buscar(id_espacio) if self.proyector else None


class Proyector(Recurso):
    pass


class Equipo(Recurso):
    def __init__(self, id_espacio: str, nombre: str, tipo: str):
        super().__init__(id_espacio, nombre)
        self.tipo = tipo


def partes_en_conflicto(a: str, b: str) -> bool:
    return a == b or "completa" in (a, b)
