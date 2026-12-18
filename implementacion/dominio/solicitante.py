from datetime import datetime, timedelta

from dominio.configuracion import ConfiguracionReglas
from dominio.politicas import PrioridadAntesDeLas18, ReglaPrioridad, SinPrioridad
from dominio.reserva import (
    CreadorReserva,
    CreadorReservaEquipoOficial,
    CreadorReservaRegular,
)


class Rol:
    puede_anular = False
    paga_garantia = False

    def __init__(self, nombre: str, regla: ReglaPrioridad, creador: CreadorReserva):
        self.nombre = nombre
        self._regla = regla
        self.creador_reserva = creador

    def tiene_prioridad(self, hora) -> bool:
        return self._regla.tiene_prioridad(hora)


class RolEstudiante(Rol):
    paga_garantia = True

    def __init__(self):
        super().__init__("Estudiante", SinPrioridad(), CreadorReservaRegular())


class RolCapitan(Rol):
    def __init__(self):
        super().__init__("Capitán", PrioridadAntesDeLas18(), CreadorReservaEquipoOficial())


class RolAdministrador(Rol):
    puede_anular = True

    def __init__(self):
        super().__init__("Administrador", SinPrioridad(), CreadorReservaRegular())


class Solicitante:
    """Agregado: lleva la cuenta de no-shows y la suspensión."""

    def __init__(self, id_usuario: str, nombre: str, rol: Rol, contacto: str):
        self.id_usuario = id_usuario
        self.nombre = nombre
        self.rol = rol
        self.contacto = contacto
        self._no_shows: list[datetime] = []
        self.suspendido_hasta: datetime | None = None

    def no_shows_del_mes(self, ahora: datetime) -> int:
        return sum(1 for f in self._no_shows if (f.year, f.month) == (ahora.year, ahora.month))

    def registrar_no_show(self, ahora: datetime) -> bool:
        config = ConfiguracionReglas()
        self._no_shows.append(ahora)
        if self.no_shows_del_mes(ahora) >= config.max_no_shows_mes:
            self.suspendido_hasta = ahora + timedelta(days=config.dias_suspension)
            return True
        return False

    def esta_suspendido(self, ahora: datetime) -> bool:
        return self.suspendido_hasta is not None and ahora < self.suspendido_hasta
