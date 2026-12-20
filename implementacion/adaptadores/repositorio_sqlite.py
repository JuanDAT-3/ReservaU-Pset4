import json
import sqlite3
import threading

from casos_de_uso.puertos import RepositorioCalendarios
from dominio.calendario import CalendarioRecurso
from dominio.errores import ConflictoDeVersionError


class RepositorioCalendariosSQLite(RepositorioCalendarios):
    """Adaptador SQLite del mismo puerto. El control de versión se hace con UPDATE ... WHERE version = ?."""

    def __init__(self, ruta: str = ":memory:"):
        self._con = sqlite3.connect(ruta, check_same_thread=False)
        self._candado = threading.Lock()
        self.lecturas = 0
        with self._con:
            self._con.execute("CREATE TABLE IF NOT EXISTS calendarios (id_recurso TEXT PRIMARY KEY, "
                              "version INTEGER NOT NULL, datos TEXT NOT NULL)")
            self._con.execute("CREATE TABLE IF NOT EXISTS reservas (id_reserva TEXT PRIMARY KEY, "
                              "id_recurso TEXT NOT NULL, fecha TEXT NOT NULL, id_solicitante TEXT NOT NULL)")

    def obtener(self, id_recurso):
        with self._candado:
            self.lecturas += 1
            fila = self._con.execute("SELECT datos FROM calendarios WHERE id_recurso = ?", (id_recurso,)).fetchone()
        return CalendarioRecurso.desde_dict(json.loads(fila[0])) if fila else CalendarioRecurso(id_recurso)

    def guardar(self, calendario):
        datos = calendario.a_dict()
        nueva = calendario.version + 1
        datos["version"] = nueva
        with self._candado, self._con:
            if calendario.version == 0:
                cur = self._con.execute("INSERT OR IGNORE INTO calendarios VALUES (?, ?, ?)",
                                        (calendario.id_recurso, nueva, json.dumps(datos)))
            else:
                cur = self._con.execute("UPDATE calendarios SET version = ?, datos = ? WHERE id_recurso = ? AND version = ?",
                                        (nueva, json.dumps(datos), calendario.id_recurso, calendario.version))
            if cur.rowcount != 1:
                raise ConflictoDeVersionError(calendario.id_recurso)
            for r in datos["reservas"]:
                self._con.execute("INSERT OR IGNORE INTO reservas VALUES (?, ?, ?, ?)",
                                  (r["id"], calendario.id_recurso, r["inicio"][:10], r["solicitante"]))
        calendario.version = nueva

    def recurso_de(self, id_reserva):
        with self._candado:
            fila = self._con.execute("SELECT id_recurso FROM reservas WHERE id_reserva = ?", (id_reserva,)).fetchone()
        if not fila:
            raise KeyError(f"No existe la reserva {id_reserva}")
        return fila[0]
