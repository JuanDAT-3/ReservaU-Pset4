import copy
import json
import threading
import time

from casos_de_uso.puertos import (RepositorioCalendarios, RepositorioGarantias, RepositorioListasEspera,
                                  RepositorioSolicitantes)
from dominio.calendario import CalendarioRecurso
from dominio.errores import ConflictoDeVersionError
from dominio.lista_espera import ListaEspera


class RepositorioCalendariosMemoria(RepositorioCalendarios):
    """Adaptador en memoria. Guarda copias serializadas para comportarse como una base de datos.
    La latencia simula el viaje de red a la base de datos (sirve para provocar lecturas simultáneas)."""

    def __init__(self):
        self._datos: dict[str, str] = {}
        self._candado = threading.Lock()
        self.lecturas = 0
        self.conflictos = 0
        self.latencia = 0.0

    def obtener(self, id_recurso):
        time.sleep(self.latencia)
        with self._candado:
            self.lecturas += 1
            crudo = self._datos.get(id_recurso)
        return CalendarioRecurso.desde_dict(json.loads(crudo)) if crudo else CalendarioRecurso(id_recurso)

    def guardar(self, calendario):
        time.sleep(self.latencia)
        with self._candado:
            crudo = self._datos.get(calendario.id_recurso)
            actual = json.loads(crudo)["version"] if crudo else 0
            if actual != calendario.version:
                self.conflictos += 1
                raise ConflictoDeVersionError(calendario.id_recurso)
            calendario.version += 1
            self._datos[calendario.id_recurso] = json.dumps(calendario.a_dict())

    def recurso_de(self, id_reserva):
        with self._candado:
            for id_recurso, crudo in self._datos.items():
                if any(r["id"] == id_reserva for r in json.loads(crudo)["reservas"]):
                    return id_recurso
        raise KeyError(f"No existe la reserva {id_reserva}")


class RepositorioListasMemoria(RepositorioListasEspera):
    def __init__(self):
        self._listas: dict[str, ListaEspera] = {}
        self._candado = threading.Lock()

    def obtener(self, id_recurso, parte, franja):
        clave = ListaEspera.clave(id_recurso, parte, franja)
        with self._candado:
            lista = self._listas.get(clave)
            return copy.deepcopy(lista) if lista else ListaEspera(id_recurso, parte, franja)

    def guardar(self, lista):
        with self._candado:
            self._listas[ListaEspera.clave(lista.id_recurso, lista.parte, lista.franja)] = copy.deepcopy(lista)

    def con_oferta_pendiente(self):
        with self._candado:
            return [copy.deepcopy(l) for l in self._listas.values() if l.oferta_vigente()]


class RepositorioSolicitantesMemoria(RepositorioSolicitantes):
    def __init__(self, solicitantes):
        self._solicitantes = {s.id_usuario: s for s in solicitantes}

    def obtener(self, id_usuario):
        return self._solicitantes[id_usuario]

    def guardar(self, solicitante):
        self._solicitantes[solicitante.id_usuario] = solicitante


class RepositorioGarantiasMemoria(RepositorioGarantias):
    def __init__(self):
        self._garantias = {}
        self._candado = threading.Lock()

    def por_reserva(self, id_reserva):
        with self._candado:
            g = self._garantias.get(id_reserva)
            return copy.deepcopy(g) if g else None

    def guardar(self, garantia):
        with self._candado:
            self._garantias[garantia.id_reserva] = copy.deepcopy(garantia)
