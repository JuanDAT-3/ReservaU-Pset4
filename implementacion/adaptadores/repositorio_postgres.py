import os

from casos_de_uso.puertos import RepositorioCalendarios
from dominio.calendario import CalendarioRecurso


class RepositorioCalendariosPostgres(RepositorioCalendarios):
    """Esqueleto inicial para fase RED de TDD del adaptador PostgreSQL."""

    def __init__(self, database_url: str | None = None):
        self._database_url = database_url or os.getenv("DATABASE_URL", "")
        self.lecturas = 0
        self.conflictos = 0
        self.latencia = 0.0

    def obtener(self, id_recurso: str) -> CalendarioRecurso:
        raise NotImplementedError("Pendiente de implementar en fase GREEN")

    def guardar(self, calendario: CalendarioRecurso) -> None:
        raise NotImplementedError("Pendiente de implementar en fase GREEN")

    def recurso_de(self, id_reserva: str) -> str:
        raise NotImplementedError("Pendiente de implementar en fase GREEN")
