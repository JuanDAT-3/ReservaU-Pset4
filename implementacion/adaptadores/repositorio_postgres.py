import json
import os
import threading
import time
from datetime import datetime
from typing import Self

from casos_de_uso.puertos import (
    GeneradorIds,
    RepositorioCalendarios,
    RepositorioGarantias,
)
from dominio.calendario import CalendarioRecurso
from dominio.errores import ConflictoDeVersionError
from dominio.pagos import Dinero, EstadoGarantia, Garantia, Movimiento
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

DDL_ESQUEMA_CALENDARIOS = (
    """
    CREATE TABLE IF NOT EXISTS calendarios (
        id_recurso TEXT PRIMARY KEY,
        version INTEGER NOT NULL,
        datos JSONB NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reservas (
        id_reserva TEXT PRIMARY KEY,
        id_recurso TEXT NOT NULL REFERENCES calendarios(id_recurso) ON DELETE CASCADE,
        fecha TEXT NOT NULL,
        id_solicitante TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_reservas_id_recurso ON reservas (id_recurso)",
)

SQL_OBTENER_CALENDARIO = "SELECT datos FROM calendarios WHERE id_recurso = %s"
SQL_INSERTAR_CALENDARIO_V0 = (
    "INSERT INTO calendarios (id_recurso, version, datos) "
    "VALUES (%s, %s, %s) ON CONFLICT (id_recurso) DO NOTHING"
)
SQL_ACTUALIZAR_CALENDARIO = (
    "UPDATE calendarios SET version = %s, datos = %s "
    "WHERE id_recurso = %s AND version = %s"
)
SQL_REGISTRAR_RESERVA = (
    "INSERT INTO reservas (id_reserva, id_recurso, fecha, id_solicitante) "
    "VALUES (%s, %s, %s, %s) ON CONFLICT (id_reserva) DO NOTHING"
)
SQL_OBTENER_RECURSO_DE_RESERVA = "SELECT id_recurso FROM reservas WHERE id_reserva = %s"


def normalizar_database_url(database_url: str | None = None) -> str:
    """Resuelve y normaliza DATABASE_URL (incluyendo esquemas postgres:// de Render)."""
    url = (database_url or os.getenv("DATABASE_URL", "")).strip()
    if not url:
        raise ValueError("Se requiere DATABASE_URL para conectar con PostgreSQL")
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


class RepositorioCalendariosPostgres(RepositorioCalendarios):
    """Adaptador PostgreSQL del puerto RepositorioCalendarios.

    Usa un ConnectionPool compartido y control de concurrencia optimista mediante
    comparación atómica de versión (INSERT ... ON CONFLICT DO NOTHING en versión 0
    y UPDATE ... WHERE version = %s).
    """

    def __init__(
        self,
        database_url: str | None = None,
        *,
        pool: ConnectionPool | None = None,
        min_size: int = 1,
        max_size: int = 5,
    ):
        self._database_url = normalizar_database_url(database_url) if pool is None else ""
        self._pool_propio = pool is None
        self._pool = (
            pool
            if pool is not None
            else ConnectionPool(
                conninfo=self._database_url,
                min_size=min_size,
                max_size=max_size,
                open=True,
            )
        )
        self._candado = threading.Lock()
        self.lecturas = 0
        self.conflictos = 0
        self.latencia = 0.0
        self._inicializar_esquema()

    def cerrar(self) -> None:
        if self._pool_propio:
            self._pool.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cerrar()

    def _inicializar_esquema(self) -> None:
        with self._pool.connection() as con, con.transaction():
            for sentencia in DDL_ESQUEMA_CALENDARIOS:
                con.execute(sentencia)

    def _aplicar_latencia(self) -> None:
        if self.latencia > 0:
            time.sleep(self.latencia)

    def obtener(self, id_recurso: str) -> CalendarioRecurso:
        self._aplicar_latencia()
        with self._candado:
            self.lecturas += 1
        with self._pool.connection() as con:
            fila = con.execute(SQL_OBTENER_CALENDARIO, (id_recurso,)).fetchone()
        if not fila:
            return CalendarioRecurso(id_recurso)
        crudo = fila[0]
        datos = crudo if isinstance(crudo, dict) else json.loads(crudo)
        return CalendarioRecurso.desde_dict(datos)

    def guardar(self, calendario: CalendarioRecurso) -> None:
        self._aplicar_latencia()
        datos = calendario.a_dict()
        nueva_version = calendario.version + 1
        datos["version"] = nueva_version

        with self._pool.connection() as con, con.transaction():
            if calendario.version == 0:
                cur = con.execute(
                    SQL_INSERTAR_CALENDARIO_V0,
                    (calendario.id_recurso, nueva_version, Jsonb(datos)),
                )
            else:
                cur = con.execute(
                    SQL_ACTUALIZAR_CALENDARIO,
                    (nueva_version, Jsonb(datos), calendario.id_recurso, calendario.version),
                )
            if cur.rowcount != 1:
                with self._candado:
                    self.conflictos += 1
                raise ConflictoDeVersionError(calendario.id_recurso)

            filas_reservas = [
                (r["id"], calendario.id_recurso, r["inicio"][:10], r["solicitante"])
                for r in datos["reservas"]
            ]
            if filas_reservas:
                with con.cursor() as cur_lote:
                    cur_lote.executemany(SQL_REGISTRAR_RESERVA, filas_reservas)

        calendario.version = nueva_version

    def recurso_de(self, id_reserva: str) -> str:
        with self._pool.connection() as con:
            fila = con.execute(SQL_OBTENER_RECURSO_DE_RESERVA, (id_reserva,)).fetchone()
        if not fila:
            raise KeyError(f"No existe la reserva {id_reserva}")
        return fila[0]


DDL_ESQUEMA_ALMACEN = (
    """
    CREATE TABLE IF NOT EXISTS contadores (
        prefijo TEXT PRIMARY KEY,
        valor INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS idempotencia (
        clave TEXT PRIMARY KEY,
        huella TEXT NOT NULL,
        respuesta JSONB NULL,
        creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
)

SQL_SIGUIENTE_CONTADOR = (
    "INSERT INTO contadores (prefijo, valor) VALUES (%s, 1) "
    "ON CONFLICT (prefijo) DO UPDATE SET valor = contadores.valor + 1 "
    "RETURNING valor"
)
SQL_INSERTAR_IDEMPOTENCIA = (
    "INSERT INTO idempotencia (clave, huella, respuesta) "
    "VALUES (%s, %s, NULL) ON CONFLICT (clave) DO NOTHING"
)
SQL_CONSULTAR_IDEMPOTENCIA = "SELECT huella, respuesta FROM idempotencia WHERE clave = %s"
SQL_COMPLETAR_IDEMPOTENCIA = "UPDATE idempotencia SET respuesta = %s WHERE clave = %s"
SQL_LIBERAR_IDEMPOTENCIA = "DELETE FROM idempotencia WHERE clave = %s"


class AlmacenPostgres(GeneradorIds):
    """Almacén compartido en PostgreSQL para generación atómica de IDs y claves de idempotencia."""

    def __init__(
        self,
        database_url: str | None = None,
        *,
        pool: ConnectionPool | None = None,
        min_size: int = 1,
        max_size: int = 5,
    ):
        self._database_url = normalizar_database_url(database_url) if pool is None else ""
        self._pool_propio = pool is None
        self._pool = (
            pool
            if pool is not None
            else ConnectionPool(
                conninfo=self._database_url,
                min_size=min_size,
                max_size=max_size,
                open=True,
            )
        )
        self._inicializar_esquema()

    def _inicializar_esquema(self) -> None:
        with self._pool.connection() as con, con.transaction():
            for sentencia in DDL_ESQUEMA_ALMACEN:
                con.execute(sentencia)

    def cerrar(self) -> None:
        if self._pool_propio:
            self._pool.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cerrar()

    def siguiente(self, prefijo: str) -> str:
        with self._pool.connection() as con, con.transaction():
            valor = con.execute(SQL_SIGUIENTE_CONTADOR, (prefijo,)).fetchone()[0]
        return f"{prefijo}-{valor:03d}"

    def iniciar(self, clave: str, huella: str) -> tuple[str, object]:
        with self._pool.connection() as con, con.transaction():
            cur = con.execute(SQL_INSERTAR_IDEMPOTENCIA, (clave, huella))
            if cur.rowcount == 1:
                return "nueva", None
            fila = con.execute(SQL_CONSULTAR_IDEMPOTENCIA, (clave,)).fetchone()
        if fila is None:
            return self.iniciar(clave, huella)
        huella_previa, resp_previa = fila
        if huella_previa != huella:
            return "otro_cuerpo", None
        if resp_previa is None:
            return "en_proceso", None
        respuesta = resp_previa if isinstance(resp_previa, dict) else json.loads(resp_previa)
        return "repetida", respuesta

    def completar(self, clave: str, respuesta) -> None:
        with self._pool.connection() as con, con.transaction():
            con.execute(SQL_COMPLETAR_IDEMPOTENCIA, (Jsonb(respuesta), clave))

    def liberar(self, clave: str) -> None:
        with self._pool.connection() as con, con.transaction():
            con.execute(SQL_LIBERAR_IDEMPOTENCIA, (clave,))


class RepositorioGarantiasPostgres(RepositorioGarantias):
    """Adaptador PostgreSQL del puerto RepositorioGarantias con ConnectionPool compartido."""

    def __init__(
        self,
        database_url: str | None = None,
        *,
        pool: ConnectionPool | None = None,
        min_size: int = 1,
        max_size: int = 5,
    ):
        self._database_url = normalizar_database_url(database_url) if pool is None else ""
        self._pool_propio = pool is None
        self._pool = (
            pool
            if pool is not None
            else ConnectionPool(
                conninfo=self._database_url,
                min_size=min_size,
                max_size=max_size,
                open=True,
            )
        )
        self._inicializar_esquema()

    def _inicializar_esquema(self) -> None:
        with self._pool.connection() as con, con.transaction():
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS garantias (
                    id_reserva TEXT PRIMARY KEY,
                    id_garantia TEXT UNIQUE NOT NULL,
                    id_pagador TEXT NOT NULL,
                    estado TEXT NOT NULL,
                    datos JSONB NOT NULL
                )
                """
            )

    def cerrar(self) -> None:
        if self._pool_propio:
            self._pool.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cerrar()

    def por_reserva(self, id_reserva: str) -> Garantia | None:
        with self._pool.connection() as con:
            fila = con.execute(
                "SELECT datos FROM garantias WHERE id_reserva = %s",
                (id_reserva,),
            ).fetchone()
        if fila is None:
            return None
        datos = fila[0] if isinstance(fila[0], dict) else json.loads(fila[0])
        movimientos = [
            Movimiento(
                tipo=m["tipo"],
                monto=Dinero(m["monto"]["centavos"], m["monto"]["moneda"]),
                fecha=datetime.fromisoformat(m["fecha"]),
                referencia=m["referencia"],
            )
            for m in datos["movimientos"]
        ]
        return Garantia(
            id_garantia=datos["id_garantia"],
            id_reserva=datos["id_reserva"],
            id_pagador=datos["id_pagador"],
            monto=Dinero(datos["monto"]["centavos"], datos["monto"]["moneda"]),
            estado=EstadoGarantia(datos["estado"]),
            movimientos=movimientos,
        )

    def guardar(self, garantia: Garantia) -> None:
        datos = {
            "id_garantia": garantia.id_garantia,
            "id_reserva": garantia.id_reserva,
            "id_pagador": garantia.id_pagador,
            "monto": {"centavos": garantia.monto.centavos, "moneda": garantia.monto.moneda},
            "estado": garantia.estado.value,
            "movimientos": [
                {
                    "tipo": m.tipo,
                    "monto": {"centavos": m.monto.centavos, "moneda": m.monto.moneda},
                    "fecha": m.fecha.isoformat(),
                    "referencia": m.referencia,
                }
                for m in garantia.movimientos
            ],
        }
        with self._pool.connection() as con, con.transaction():
            con.execute(
                """
                INSERT INTO garantias (id_reserva, id_garantia, id_pagador, estado, datos)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (id_reserva) DO UPDATE SET
                    id_garantia = EXCLUDED.id_garantia,
                    id_pagador = EXCLUDED.id_pagador,
                    estado = EXCLUDED.estado,
                    datos = EXCLUDED.datos
                """,
                (
                    garantia.id_reserva,
                    garantia.id_garantia,
                    garantia.id_pagador,
                    garantia.estado.value,
                    Jsonb(datos),
                ),
            )
