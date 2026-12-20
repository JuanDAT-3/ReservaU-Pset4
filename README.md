# ReservaU PSet 4

ReservaU permite buscar y reservar espacios universitarios, cancelar reservas, gestionar garantías y usar listas de espera. Streamlit consume la API FastAPI por HTTP. PostgreSQL persiste calendarios, garantías y datos de idempotencia.

- [Arquitectura hexagonal](docs/diagramas.md#arquitectura-hexagonal)
- [Flujo de desarrollo](docs/diagramas.md#flujo-de-desarrollo)
- [Despliegue](docs/diagramas.md#despliegue)

La [implementación del PSet 3 de Juan](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1) se eligió porque separa el dominio y los casos de uso de los adaptadores. Esa separación permitió llevar la entrada HTTP a FastAPI y conectar PostgreSQL mediante los puertos existentes. Su [simulación](implementacion/simulacion.py) también ofrece 12 escenarios de referencia para organizar las pruebas.

El [PR #24](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/24) ajustó el formato y el orden de las importaciones en `implementacion/dominio/` y `implementacion/casos_de_uso/` para cumplir las reglas de Ruff. Las reglas de negocio y los casos de uso se conservaron al integrar FastAPI y PostgreSQL.

## Requerimientos

Continúan la numeración del [PSet 3](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1) (RF-01 a RF-32 y RNF-01 a RNF-15, sin cambios). Los nuevos surgen de la solicitud de Servicios Estudiantiles y de los siete incidentes de Operaciones de Tecnología.

### Requerimientos funcionales

- **RF-33 [Nuevo]:** El sistema debe ofrecer una aplicación web que permita, desde el navegador, buscar espacios disponibles, reservar, ver las reservas hechas en la sesión o consultar cualquiera por su id, pagar la garantía y cancelar.
  - Verificación: pruebas con `AppTest` en [test_app.py](web/tests/test_app.py): `test_buscar_muestra_los_recursos_libres`, `test_reservar_muestra_la_confirmacion_y_la_agrega_a_mis_reservas`, `test_pagar_la_garantia_dos_veces_cobra_una_sola_vez`, `test_cancelar_cambia_el_estado_y_quita_los_botones_de_la_reserva` y `test_consultar_por_id_agrega_la_reserva_de_otra_sesion`.
- **RF-34 [Nuevo]:** La aplicación web debe comunicarse con el sistema solo por HTTP con la API `/v2/`, sin importar el dominio ni los casos de uso.
  - Verificación: `test_la_app_no_importa_el_dominio_ni_los_casos_de_uso` en [test_app.py](web/tests/test_app.py) revisa que `app.py` y `cliente.py` no importen `dominio`, `casos_de_uso` ni `adaptadores`; corre en `calidad`.
- **RF-35 [Nuevo]:** Reenviar un formulario de la web (doble clic o recarga) no debe crear una segunda reserva ni un segundo cobro.
  - Verificación: la web reutiliza la misma `Idempotency-Key` (RNF-06); lo prueban `test_pulsar_reservar_dos_veces_no_crea_dos_reservas`, `test_respuesta_perdida_al_reservar_y_reenvio_desde_la_app_no_duplica` y `test_pagar_la_garantia_dos_veces_cobra_una_sola_vez` en [test_app.py](web/tests/test_app.py).
- **RF-36 [Nuevo]:** La API debe exponer `GET /health` con el estado, el ambiente y el SHA del commit que se ejecuta.
  - Verificación: `/health` de los cuatro servicios en [Servicios y evidencias](#servicios-y-evidencias).

### Requerimientos no funcionales (uno por incidente)

- **RNF-16 [Nuevo] (incidente 1):** Ningún cambio llega a `dev` ni a `main` sin un PR aprobado por otra persona y con los checks `calidad` y `punta_a_punta` en verde (`main` además exige `origen`: el PR debe venir de `dev`). Nadie puede saltarse estas reglas, ni los administradores. Desplegar en `prod` requiere la aprobación de otra persona.
  - Verificación: reglas de protección de `dev` y `main`, environment `prod` con `Prevent self-review` y la [aprobación de prod](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50562431881). Cambiar la ventana del capitán de 24 h a 2 h hace fallar `test_politica_cancelacion_capitan_exige_24_horas_y_estudiante_2_horas` en `calidad`.
- **RNF-17 [Nuevo] (incidente 2):** Cada PR a `dev` ejecuta las pruebas unitarias, de integración con PostgreSQL y E2E, con al menos 80 % de cobertura. Romper la regla de 2 reservas por recurso al día hace fallar el PR. Una rama de trabajo se integra a `dev` en menos de 3 días.
  - Verificación: jobs `calidad` (`--cov-fail-under=80`) y `punta_a_punta`, escenario 3 en pytest y la mediana de 5,17 h entre apertura y merge (pregunta de diseño 1).
- **RNF-18 [Nuevo] (incidente 3):** La API y la web se ejecutan en contenedores con Python 3.12 fijado en la imagen. En cada push a `dev` o `main`, las imágenes de la API y la web deben construirse desde el commit que superó `calidad` y `punta_a_punta`. Antes de publicarlas, ambas deben informar el SHA de ese commit. Render debe desplegarlas por esa etiqueta en el ambiente correspondiente.
  - Verificación: `FROM python:3.12-slim` en ambos Dockerfiles, `python-version: "3.12"` en CI y [flujo de CI/CD](.github/workflows/ci-cd.yml). Tras las pruebas con Compose, `publicar` vuelve a construir las dos imágenes y comprueba el SHA en `/health` de la API y `/app/static/version.txt` de la web. Después del despliegue, `humo` vuelve a comparar ambos valores con el SHA esperado.
- **RNF-19 [Nuevo] (incidente 4):** Ninguna prueba se ejecuta contra la base de producción. `dev` y `prod` usan bases distintas, en cuentas de Render distintas, y las pruebas de CI usan un PostgreSQL temporal que se destruye al terminar.
  - Verificación: `DATABASE_URL` distinta en cada servicio de Render, servicio `postgres:16` en `calidad` y Compose en `punta_a_punta`.
- **RNF-20 [Nuevo] (incidente 5):** Ninguna credencial (URL de base de datos, Deploy Hooks) está en el repositorio ni en su historial. Se guardan como secretos de GitHub Environments o como variables de Render.
  - Verificación: `git log -p` no contiene URLs de Render ni contraseñas reales; `.env.example` solo trae los nombres de las variables.
- **RNF-21 [Nuevo] (incidente 6):** El sistema debe permitir hacer rollback de producción a cualquier SHA ya publicado en menos de 10 minutos, sin reconstruir la imagen y con la aprobación de `prod`.
  - Verificación: [rollback.yml](.github/workflows/rollback.yml); el [ejercicio de rollback](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50563570545) tardó 3 min 58 s.
- **RNF-22 [Nuevo] (incidente 7):** Cualquier persona puede saber en segundos qué versión corre en cada ambiente: `/health` de la API y `/app/static/version.txt` de la web devuelven el SHA del commit desplegado. Si no coincide con el commit esperado, el despliegue falla.
  - Verificación: job `humo` compara ambos SHA con `github.sha`.

## Ejecutar localmente

Requisitos para la aplicación completa: Docker y Docker Compose. Desde la raíz del repositorio:

```bash
docker compose up --build -d --wait
```

- Web Streamlit en http://127.0.0.1:8501.
- API FastAPI en http://127.0.0.1:8000 y OpenAPI en http://127.0.0.1:8000/docs.
- Estado y versión de la API en http://127.0.0.1:8000/health.

Compose incluye PostgreSQL y conecta la web con la API por la red interna. [.env.example](.env.example) describe variables de desarrollo y de pruebas. Para apagar el entorno local, ejecutar `docker compose down`.

## Pruebas

Instalar las dependencias con Python 3.12, la versión que usa CI:

```bash
python -m pip install -r requirements-ci.txt

# Unitarias del núcleo, cliente HTTP y web.
python -m pytest tests/unitarias web/tests -q

# Integración de los 12 escenarios, API, límites temporales y persistencia.
python -m pytest tests/integracion implementacion/tests -q

# Mismo alcance de cobertura que calidad.
python -m pytest . -m "not e2e" --cov=implementacion/dominio --cov=implementacion/casos_de_uso --cov-fail-under=80
```

Para incluir las variantes PostgreSQL en la integración, exportar `TEST_DATABASE_URL` de una base exclusiva para pruebas. Las fixtures pueden limpiar sus tablas. En CI, el job [calidad](.github/workflows/ci-cd.yml) también exige por separado el 80 % en cada uno de los dos directorios. El [PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20) incorporó las suites `tests/unitarias` y `tests/integracion` a `dev`.

Las pruebas E2E consultan `/health` de la API y `/app/static/version.txt` de la web. En GitHub Actions ambas versiones deben coincidir con `GITHUB_SHA`. En local se espera `local` por defecto. Para probar otro SHA, exportar `COMMIT_SHA` antes de construir con Compose y mantenerlo en la misma terminal al ejecutar pytest. Si se cambian los puertos, ajustar `API_URL` y `WEB_URL` para las pruebas.

```bash
python -m pytest tests/e2e -m e2e -v -ra
```

| Nivel | Pruebas | Tiempo y evidencia |
| --- | --- | --- |
| Unitarias de núcleo, cliente HTTP y web | 91 aprobadas | 4,93 s en Windows con Python 3.14, sobre el commit `c3aa6ff` del [PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20). |
| Integración | 112 aprobadas y 23 omitidas sin PostgreSQL | 5,25 s en la misma revisión local. |
| Unitarias e integración con PostgreSQL en CI | 226 aprobadas | 14,58 s en [calidad del PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50563759539/job/156019978256). Cobertura de 94,51 % combinada, 98 % en dominio y 90 % en casos de uso. |
| Punta a punta con Docker Compose | 7 aprobadas | 0,12 s de pytest en [punta_a_punta del PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50563759539/job/156020332780), con Compose ya iniciado. |

### Los 12 escenarios del PSet 3

[tests/integracion/test_escenarios_pset3.py][escenarios] contiene los 12 casos de integración del [PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20/files). La tabla enlaza también las pruebas relacionadas disponibles en `dev`. Los escenarios con ventanas de tiempo se prueban con el reloj simulado.

El [PR #48](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/48) refuerza el escenario 10 con dos aplicaciones FastAPI independientes conectadas a la misma base PostgreSQL. La primera procesa el cobro, pierde la respuesta y se cierra. La segunda recupera la respuesta por la misma clave de idempotencia y devuelve el mismo ID de garantía sin generar otro cargo. La variante con PostgreSQL se ejecuta en el [CI del PR #48](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50565001788).

| N.º | Escenario | Nivel y archivo |
| --- | --- | --- |
| 1 | Disponibilidad por campus, biblioteca, piso y sala | Integración ([escenarios][escenarios]) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 2 | Media cancha ocupada y rechazo de la cancha completa | Integración ([escenarios][escenarios]) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 3 | Tercera reserva del mismo recurso en un día | Integración ([escenarios][escenarios], [contrato](implementacion/tests/test_repositorio_postgres.py)) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 4 | Dos personas en lista de espera y oferta que vence a los 15 minutos | Integración con reloj simulado ([escenarios][escenarios], [límites temporales](implementacion/tests/test_limites_temporales.py)). |
| 5 | 50 consultas repetidas e invalidación de caché | Integración ([escenarios][escenarios], PR #20). |
| 6 | Caída del proveedor de SMS, reintentos y cola de mensajes muertos | Integración ([escenarios][escenarios], PR #20). |
| 7 | Respuesta de cobro perdida e idempotencia | Integración ([escenarios][escenarios], [FastAPI](implementacion/tests/test_api_fastapi.py)) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 8 | Reembolso por cancelación a tiempo y retención por ausencia | Integración con reloj simulado ([escenarios][escenarios], PR #20). |
| 9 | Interoperabilidad de `/v1/` y `/v2/` sobre las mismas reservas | Integración ([escenarios][escenarios], [FastAPI](implementacion/tests/test_api_fastapi.py)) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 10 | Caída durante un cobro y reintento sin cargo duplicado | Integración ([simulación][escenarios] y [prueba de dos aplicaciones FastAPI][dos-apps] con calendarios, garantías e idempotencia en PostgreSQL). |
| 11 | Equivalencia entre memoria, SQLite y PostgreSQL | Integración ([escenarios][escenarios] y [contrato parametrizado](implementacion/tests/test_repositorio_postgres.py)). |
| 12 | Solicitudes simultáneas y concurrencia optimista | Integración ([escenarios][escenarios] y [concurrencia en PostgreSQL](implementacion/tests/test_repositorio_postgres.py)). |

[escenarios]: https://github.com/JuanDAT-3/ReservaU-Pset4/blob/c3aa6ff4d638748c18e43c6b41c435de8d3da5e6/tests/integracion/test_escenarios_pset3.py
[dos-apps]: https://github.com/JuanDAT-3/ReservaU-Pset4/blob/a812fa8b5abffa66e69c5df45de33fb3babab96d/tests/integracion/test_api_integracion.py#L69

## Servicios y evidencias

| Recurso | Desarrollo | Producción |
| --- | --- | --- |
| API Render | [reservau-api-dev](https://reservau-api-dev-hppz.onrender.com/health) | [reservau-api-prod](https://eservau-api-prod.onrender.com/health) |
| Web Render | [reservau-web-dev](https://reservau-web-dev-28v9.onrender.com) | [reservau-web-prod](https://reservau-web-prod-sgx6.onrender.com) |
| PostgreSQL | Base de desarrollo en la segunda cuenta de Render. La API usa su **External Database URL**. | Base de producción en la cuenta principal de Render. La API usa su **Internal Database URL**. |

Cada API recibe la URL de su propia base mediante la variable `DATABASE_URL` de su servicio en Render.

Imágenes en GHCR: `ghcr.io/juandat-3/reservau-api` y `ghcr.io/juandat-3/reservau-web`. Cada publicación crea un tag con el SHA y otro con el entorno. Render recibe el SHA en `imgURL`.

- CI/CD: [ejecución roja](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50527107273) y [ejecución verde en dev](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50554845048).
- TDD de idempotencia, [PR #25](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/25). [RED `344a1b0`](https://github.com/JuanDAT-3/ReservaU-Pset4/commit/344a1b07e72134ebdd0aca5460ec568a4a52a1cb) introduce las pruebas y [GREEN `e976d5f`](https://github.com/JuanDAT-3/ReservaU-Pset4/commit/e976d5f8270922464b1a7881dab0c6c773a14fbd) implementa el almacén PostgreSQL. El PR registra 30 pruebas aprobadas contra PostgreSQL tras la implementación.
- TDD de garantías, [PR #39](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/39). [RED `18a22f2`](https://github.com/JuanDAT-3/ReservaU-Pset4/commit/18a22f2dc1ef92d79ff1cad68358b7202fc11da7) registra un fallo de importación señalado en el PR y [GREEN `018df30`](https://github.com/JuanDAT-3/ReservaU-Pset4/commit/018df306915a30e0a7e81fff8fb45852e749f0a9) agrega el repositorio. [CI verde del PR #39](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50533295560).
- Producción: [despliegue y humo en `main` con aprobación de Wilkar en el entorno `prod`](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50562431881).
- [Rollback manual en producción](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50563570545). Recuperó el SHA `8d81990` en 3 min 58 s desde el inicio del run, con aprobación incluida. Desde el inicio de `desplegar` hasta el final de `humo` transcurrieron 1 min 24 s. [Humo verificó el SHA de API y web y HTTP 200](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50563570545/job/156020206215). Después del ejercicio, el equipo [redesplegó la última versión de `main`](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50564334434). Humo verificó el SHA `c4a0e0f` en API y web y HTTP 200. [Workflow de rollback](.github/workflows/rollback.yml).

### Contribuciones

| Integrante | Responsabilidad | PRs fusionados en `dev` | Revisiones con comentarios |
| --- | --- | --- | --- |
| Valeria (`@ValeriaAlanuca`) | API con FastAPI y `/health` con el SHA del commit. | [#31](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/31), [#29](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/29), [#9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9) | [#19](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/19#pullrequestreview-6415624702), [#12](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/12#pullrequestreview-6414852762), [#17](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/17#pullrequestreview-6415511430) |
| Wilkar (`@wilkarr`) | Base de datos PostgreSQL y TDD. | [#39](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/39), [#25](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/25), [#6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6) | [#4](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/4#pullrequestreview-6360878028), [#43](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/43#pullrequestreview-6427004636), [#35](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/35#pullrequestreview-6427021015) |
| Jhoan (`@JhoanL2005`) | Aplicación Streamlit. | [#27](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/27), [#19](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/19), [#12](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/12), [#8](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/8) | [#41](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/41#pullrequestreview-6427037366), [#17](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/17#pullrequestreview-6415506371), [#9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9#pullrequestreview-6418602981) |
| Harvy (`@harvymhe`) | Docker y jobs `origen`, `calidad` y `punta_a_punta`. | [#37](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/37), [#34](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/34), [#24](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/24), [#22](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/22), [#4](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/4) | [#6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6#pullrequestreview-6413781962), [#8](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/8#pullrequestreview-6413804353), [#21](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/21#pullrequestreview-6425776143) |
| Juan (`@JuanDAT-3`) | Producción en Render y jobs `publicar`, `desplegar` y `humo`, además del rollback. | [#43](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/43), [#41](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/41), [#35](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/35), [#17](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/17), [#5](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/5), [#1](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1) | [#37](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/37#pullrequestreview-6427016313), [#34](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/34#pullrequestreview-6425834915), [#24](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/24#pullrequestreview-6418499677) |
| Joshua (`@JoshuaVEc`) | Los 12 escenarios en pytest, cobertura del 80 %, pruebas E2E, diagramas hexagonal, de flujo y de despliegue, y README. | [#48](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/48), [#46](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/46), [#21](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/21), [#20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20) | [#19](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/19#pullrequestreview-6415778169), [#9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9#pullrequestreview-6415823582), [#6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6#pullrequestreview-6415837860) |

## Preguntas de diseño

1. **Integración continua.** En el corte de 22 PR fusionados en `dev` la mediana entre apertura y merge fue de 5,17 h. El [PR #6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6) tardó alrededor de 52,87 h. Durante la revisión se pidieron cambios en la configuración de la base de pruebas, la fixture parametrizada, el pool de conexiones y las dependencias de desarrollo. [Revisión del PR #6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6#pullrequestreview-6412589413). Un cambio grande puede entrar como PR pequeños con una interfaz estable y una opción de configuración desactivada en producción hasta completar la funcionalidad.
2. **Entrega y despliegue continuos.** En `dev`, las imágenes se despliegan automáticamente tras pasar las pruebas. En `prod`, el workflow configura una aprobación adicional. La revisión del PR acepta el cambio en el código y el revisor de `prod` autoriza desplegar una versión concreta.
3. **Versionado.** El SHA identifica la versión comprobada por humo y permite recuperar las imágenes de un commit. Las etiquetas de entorno se mueven con cada publicación. Un PR solo valida el cambio propuesto y el workflow publica tras el push a una rama de destino.
4. **Pruebas intermitentes.** Registrar el fallo y corregir la causa, por ejemplo sustituyendo esperas fijas por una comprobación de disponibilidad con límite de tiempo. Reintentar hasta ver verde oculta señales y hace difícil distinguir problemas del entorno de regresiones.
5. **Disponibilidad.** El arranque en frío de Render Free retrasa la primera petición. Humo sondea durante una ventana nominal de cinco minutos. Si el requisito de latencia del PSet 3 se aplica también a la primera petición, una instancia siempre activa permitiría medirlo y cumplirlo sin esperar el arranque.
6. **Tiempo real.** El segundo estudiante ve la ocupación en su siguiente consulta. Se podría emitir un evento por SSE al cambiar la disponibilidad. Con varias instancias, un canal compartido haría llegar los cambios a los clientes conectados a cualquier instancia.
7. **Feed de actividad.** Para un conjunto acotado de equipos seguidos, `fan-out on read` permitiría consultar las reservas oficiales recientes con índices y una caché corta. El [escenario 5 del PSet 3](implementacion/simulacion.py#L94) ejercita 50 consultas iguales seguidas de una reserva, una relación de 50 a 1 en ese escenario. Esa carga favorece índices y caché de lecturas. El feed incorpora además un factor de seguidores que se debe medir antes de duplicar escrituras por cada reserva. `Fan-out on write` cobraría sentido si la lectura repetida de las mismas publicaciones pasa a dominar el costo.

## Decisiones de diseño

| Decisión | Requerimiento que la justifica | Alternativa evaluada | Qué se pierde sin la decisión | Dónde se verifica |
| --- | --- | --- | --- | --- |
| Ramas de trabajo desde `dev` y promoción a `main` | RNF-16, RNF-17 (incidentes 1 y 2) | Ramas largas independientes | Detectar conflictos y regresiones temprano | [Flujo de desarrollo](docs/diagramas.md#flujo-de-desarrollo), job `origen` |
| Protección de ambas ramas | RNF-16 (incidente 1) | Revisión informal | Evidencia verificable del control de merge | [Configuración de ramas en GitHub](https://github.com/JuanDAT-3/ReservaU-Pset4/settings/branches) y job `origen` |
| Calidad, E2E, publicación, despliegue y humo | RNF-17, RNF-18, RNF-22 (incidentes 2, 3 y 7) | Validación manual local | Repetibilidad y validación de la versión desplegada | [CI/CD](.github/workflows/ci-cd.yml) |
| Imágenes por SHA | RNF-21, RNF-22 (incidentes 6 y 7) | Tag mutable de entorno como identificador | Reconocer el artefacto exacto y restaurarlo | `publicar`, `/health` y `/app/static/version.txt` |
| Entornos `dev` y `prod` | RNF-19 (incidente 4) | Un solo entorno compartido | Aislamiento del despliegue | GitHub Environments y Render |
| Aprobación de `prod` | RNF-16, RNF-21 (incidentes 1 y 6) | Despliegue productivo automático | Revisión operativa antes de liberar y recuperar una versión | Environment `prod`, con `Prevent self-review` |
| Bases de datos separadas | RNF-19 (incidente 4) | Una sola base compartida | Aislamiento de datos | `DATABASE_URL` interna para prod y externa para dev en Render, con PostgreSQL temporal en CI |
| Secretos fuera del repositorio | RNF-20 (incidente 5) | Guardar configuración privada en Git | Separación entre credenciales y código | [Mapa de configuración](docs/diagramas.md#despliegue) |
| Rollback con imágenes existentes | RNF-21 (incidente 6) | Reconstruir y desplegar un commit viejo | Restaurar el mismo artefacto ya publicado | [rollback.yml](.github/workflows/rollback.yml) |
| Web cliente de `/v2/` por HTTP | RF-33, RF-34, RF-35 y RNF-13 | Importar los casos de uso en Streamlit | Independencia de la web y de la API | [cliente.py](web/cliente.py), [app.py](web/app.py) |

### Trazabilidad de incidentes

| Incidente | Requerimiento | Verificación y evidencia | Recuperación o control |
| --- | --- | --- | --- |
| La ventana del capitán pasó de 24 h a 2 h | RNF-16 | `test_politica_cancelacion_capitan_exige_24_horas_y_estudiante_2_horas` en [test_dominio.py](https://github.com/JuanDAT-3/ReservaU-Pset4/blob/c3aa6ff4d638748c18e43c6b41c435de8d3da5e6/tests/unitarias/test_dominio.py#L165). La política exige 24 h al capitán y 2 h al estudiante. | El check `calidad` ejecuta la prueba unitaria. La revisión y los checks requeridos del PR protegen el merge, y `origen` exige que el PR a `main` venga de `dev`. Si se despliega la regresión, recuperar el SHA sano con [rollback.yml](.github/workflows/rollback.yml). El ejercicio documentado tardó 3 min 58 s. |
| Se perdió el límite de dos reservas | RNF-17 | [E2E](tests/e2e/test_flujos_e2e.py) y [prueba de contrato](implementacion/tests/test_repositorio_postgres.py) | `calidad` y `punta_a_punta` antes de promover un cambio. |
| Diferencias de versión de Python | RNF-18 | [Dockerfile de API](implementacion/Dockerfile), [Dockerfile web](web/Dockerfile) y CI | Validar las imágenes construidas desde el commit probado y desplegarlas por SHA. |
| Reservas ficticias visibles | RNF-19 | PostgreSQL temporal para CI y bases separadas por entorno en el [diseño de despliegue](docs/diagramas.md#despliegue) | Ejecutar las pruebas sobre la base temporal y revisar la separación de las conexiones en Render. |
| Credenciales en el historial | RNF-20 | [Plantilla local](.env.example) sin valores, secretos de los entornos y variables en Render | Revocar y rotar una credencial expuesta en el servicio que la emite. |
| Rollback lento | RNF-21 | [Workflow manual por SHA](.github/workflows/rollback.yml) y paso de humo | Recuperar la imagen existente y medir el tiempo real del rollback. |
| Versión desplegada desconocida | RNF-22 | `/health` y la versión estática de la web identifican el SHA que [humo](.github/workflows/ci-cd.yml) compara | Consultar ambos servicios y contrastarlos con el commit esperado. |
