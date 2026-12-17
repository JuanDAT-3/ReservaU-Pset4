import json
import os
import threading
import time

import psycopg
from psycopg.types.json import Jsonb

from casos_de_uso.puertos import RepositorioCalendarios
from dominio.calendario import CalendarioRecurso
from dominio.errores import ConflictoDeVersionError


class RepositorioCalendariosPostgres(RepositorioCalendarios):
    """Adaptador PostgreSQL del puerto RepositorioCalendarios con control de versión optimista."""

    def __init__(self, database_url: str | None = None):
        self._database_url = database_url or os.getenv("DATABASE_URL", "")
        if not self._database_url:
            raise ValueError("Se requiere DATABASE_URL para inicializar RepositorioCalendariosPostgres")
        self._candado = threading.Lock()
        self.lecturas = 0
        self.conflictos = 0
        self.latencia = 0.0
        with psycopg.connect(self._database_url) as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS calendarios ("
                "id_recurso TEXT PRIMARY KEY, "
                "version INTEGER NOT NULL, "
                "datos JSONB NOT NULL)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS reservas ("
                "id_reserva TEXT PRIMARY KEY, "
                "id_recurso TEXT NOT NULL, "
                "fecha TEXT NOT NULL, "
                "id_solicitante TEXT NOT NULL)"
            )

    def obtener(self, id_recurso: str) -> CalendarioRecurso:
        if self.latencia:
            time.sleep(self.latencia)
        with self._candado:
            self.lecturas += 1
        with psycopg.connect(self._database_url) as con:
            fila = con.execute(
                "SELECT datos FROM calendarios WHERE id_recurso = %s",
                (id_recurso,),
            ).fetchone()
        if not fila:
            return CalendarioRecurso(id_recurso)
        crudo = fila[0]
        datos = crudo if isinstance(crudo, dict) else json.loads(crudo)
        return CalendarioRecurso.desde_dict(datos)

    def guardar(self, calendario: CalendarioRecurso) -> None:
        if self.latencia:
            time.sleep(self.latencia)
        datos = calendario.a_dict()
        nueva = calendario.version + 1
        datos["version"] = nueva
        with psycopg.connect(self._database_url) as con:
            if calendario.version == 0:
                cur = con.execute(
                    "INSERT INTO calendarios (id_recurso, version, datos) "
                    "VALUES (%s, %s, %s) ON CONFLICT (id_recurso) DO NOTHING",
                    (calendario.id_recurso, nueva, Jsonb(datos)),
                )
            else:
                cur = con.execute(
                    "UPDATE calendarios SET version = %s, datos = %s "
                    "WHERE id_recurso = %s AND version = %s",
                    (nueva, Jsonb(datos), calendario.id_recurso, calendario.version),
                )
            if cur.rowcount != 1:
                with self._candado:
                    self.conflictos += 1
                raise ConflictoDeVersionError(calendario.id_recurso)
            for r in datos["reservas"]:
                con.execute(
                    "INSERT INTO reservas (id_reserva, id_recurso, fecha, id_solicitante) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (id_reserva) DO NOTHING",
                    (r["id"], calendario.id_recurso, r["inicio"][:10], r["solicitante"]),
                )
        calendario.version = nueva

    def recurso_de(self, id_reserva: str) -> str:
        with psycopg.connect(self._database_url) as con:
            fila = con.execute(
                "SELECT id_recurso FROM reservas WHERE id_reserva = %s",
                (id_reserva,),
            ).fetchone()
        if not fila:
            raise KeyError(f"No existe la reserva {id_reserva}")
        return fila[0]
