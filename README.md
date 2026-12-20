# ReservaU PSet 4

ReservaU permite buscar y reservar espacios universitarios, cancelar reservas, gestionar garantías y usar listas de espera. Streamlit consume la API FastAPI por HTTP. PostgreSQL persiste calendarios, garantías y datos de idempotencia.

- [Arquitectura hexagonal](docs/diagramas.md#arquitectura-hexagonal)
- [Flujo de desarrollo](docs/diagramas.md#flujo-de-desarrollo)
- [Despliegue](docs/diagramas.md#despliegue)

La [base del PSet 3](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1) se eligió porque separa el dominio y los casos de uso de los adaptadores. Esa separación permitió llevar la entrada HTTP a FastAPI y conectar PostgreSQL mediante los puertos existentes. Su [simulación](implementacion/simulacion.py) también ofrece 12 escenarios de referencia para organizar las pruebas.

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

# Cliente HTTP y aplicación web con dobles de prueba.
python -m pytest web/tests -q

# Integración de API, límites temporales y contrato de persistencia.
python -m pytest implementacion/tests -q

# Mismo alcance de cobertura que calidad.
python -m pytest . -m "not e2e" --cov=implementacion/dominio --cov=implementacion/casos_de_uso --cov-fail-under=80
```

Para incluir las variantes PostgreSQL en la integración, exportar `TEST_DATABASE_URL` de una base exclusiva para pruebas. Las fixtures pueden limpiar sus tablas. En CI, el job [calidad](.github/workflows/ci-cd.yml) también exige por separado el 80 % en cada uno de los dos directorios. La suite específica de unitarias del núcleo y el mapeo completo de integración se encuentran en el [PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20).

Las pruebas E2E hacen peticiones HTTP contra el entorno local de Compose. Después de iniciarlo:

```bash
python -m pytest tests/e2e -m e2e -v -ra
```

| Medición | Pruebas | Tiempo y evidencia |
| --- | --- | --- |
| Cliente HTTP y web (local) | 60 aprobadas | 2,95 s |
| Implementación e integración (local) | 88 aprobadas, 17 omitidas sin PostgreSQL | 4,65 s |
| Suite combinada con cobertura (local) | 148 aprobadas, 17 omitidas, 7 E2E excluidas | 13,60 s. Cobertura combinada de 86,64 %, con 91 % en dominio y 81 % en casos de uso. |
| Unitarias e integración en CI | Suite combinada de `calidad` | Paso de pytest de unos 9 s en el [run verde de dev](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50554845048), con PostgreSQL de prueba y ambos umbrales aprobados. |
| E2E en CI | 7 en [test_flujos_e2e.py](tests/e2e/test_flujos_e2e.py) | Paso de pytest de alrededor de 1 s en ese run, con Compose ya iniciado. |

Mediciones locales en Windows con Python 3.14. El workflow de CI usa Python 3.12.

### Los 12 escenarios del PSet 3

`test_escenarios_pset3.py` contiene los 12 casos de integración del [PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20/files). La tabla indica además el archivo equivalente o relacionado que ya está disponible en `dev`. Para los escenarios dependientes del tiempo se usa el reloj simulado. El escenario con caída de instancia requiere verificar el reintento entre dos aplicaciones FastAPI sobre la misma base PostgreSQL.

| N.º | Escenario | Nivel y archivo |
| --- | --- | --- |
| 1 | Disponibilidad por campus, biblioteca, piso y sala | Integración (`test_escenarios_pset3.py`) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 2 | Media cancha ocupada y rechazo de la cancha completa | Integración (`test_escenarios_pset3.py`) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 3 | Tercera reserva del mismo recurso en un día | Integración (`test_escenarios_pset3.py`, [contrato](implementacion/tests/test_repositorio_postgres.py)) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 4 | Dos personas en lista de espera y oferta que vence a los 15 minutos | Integración con reloj simulado (`test_escenarios_pset3.py`, [límites temporales](implementacion/tests/test_limites_temporales.py)). |
| 5 | 50 consultas repetidas e invalidación de caché | Integración (`test_escenarios_pset3.py`, PR #20). |
| 6 | Caída del proveedor de SMS, reintentos y cola de mensajes muertos | Integración (`test_escenarios_pset3.py`, PR #20). |
| 7 | Respuesta de cobro perdida e idempotencia | Integración (`test_escenarios_pset3.py`, [FastAPI](implementacion/tests/test_api_fastapi.py)) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 8 | Reembolso por cancelación a tiempo y retención por ausencia | Integración con reloj simulado (`test_escenarios_pset3.py`, PR #20). |
| 9 | Interoperabilidad de `/v1/` y `/v2/` sobre las mismas reservas | Integración (`test_escenarios_pset3.py`, [FastAPI](implementacion/tests/test_api_fastapi.py)) y [E2E](tests/e2e/test_flujos_e2e.py). |
| 10 | Caída durante un cobro y reintento sin cargo duplicado | Integración (`test_escenarios_pset3.py` con simulación y `test_api_integracion.py` con FastAPI/PostgreSQL, PR #20). |
| 11 | Equivalencia entre memoria, SQLite y PostgreSQL | Integración (`test_escenarios_pset3.py` y [contrato parametrizado](implementacion/tests/test_repositorio_postgres.py)). |
| 12 | Solicitudes simultáneas y concurrencia optimista | Integración (`test_escenarios_pset3.py` y [concurrencia en PostgreSQL](implementacion/tests/test_repositorio_postgres.py)). |

## Servicios y evidencias

| Recurso | Desarrollo | Producción |
| --- | --- | --- |
| API Render | [reservau-api-dev](https://reservau-api-dev-hppz.onrender.com/health) | [reservau-api-prod](https://eservau-api-prod.onrender.com/health) |
| Web Render | [reservau-web-dev](https://reservau-web-dev-28v9.onrender.com) | [reservau-web-prod](https://reservau-web-prod-sgx6.onrender.com) |
| PostgreSQL | Base de desarrollo en la segunda cuenta de Render. La API usa su **External Database URL**. | Base de producción en la cuenta principal de Render. La API usa su **Internal Database URL**. |

Cada API recibe la URL de su propia base mediante la variable `DATABASE_URL` de su servicio en Render.

Imágenes en GHCR: `ghcr.io/juandat-3/reservau-api` y `ghcr.io/juandat-3/reservau-web`. Cada publicación crea un tag con el SHA y otro con el entorno. Render recibe el SHA en `imgURL`.

- CI/CD: [ejecución roja](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50527107273) y [ejecución verde en dev](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50554845048).
- TDD: [PR #25 de idempotencia](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/25/commits) y [PR #39 de garantías](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/39/commits) registran commits RED y GREEN. Queda asociar las ejecuciones y el feedback del PSet 3 que corrige cada PR.
- Producción: [despliegue y humo en `main` con aprobación de Wilkar en el entorno `prod`](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50562431881). El [rollback manual](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50563570545) quedó a la espera de aprobación en el momento de esta revisión. [Workflow de rollback](.github/workflows/rollback.yml).

### Contribuciones

| Integrante | Responsabilidad | PRs fusionados en `dev` | Revisiones con comentarios |
| --- | --- | --- | --- |
| Aleria (`@ValeriaAlanuca`) | API con FastAPI y `/health` con el SHA del commit. | [#31](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/31), [#29](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/29), [#9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9) | [#19](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/19#pullrequestreview-6415624702), [#12](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/12#pullrequestreview-6414852762), [#17](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/17#pullrequestreview-6415511430) |
| Wilkar (`@wilkarr`) | Base de datos PostgreSQL y TDD. | [#39](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/39), [#25](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/25), [#6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6) | [#4](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/4#pullrequestreview-6360878028), [#43](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/43#pullrequestreview-6427004636), [#35](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/35#pullrequestreview-6427021015) |
| Jhoan (`@JhoanL2005`) | Aplicación Streamlit y requisitos de los siete incidentes. | [#27](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/27), [#19](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/19), [#12](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/12), [#8](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/8) | [#41](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/41#pullrequestreview-6427037366), [#17](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/17#pullrequestreview-6415506371), [#9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9#pullrequestreview-6418602981) |
| Harvy (`@harvymhe`) | Docker y jobs `origen`, `calidad` y `punta_a_punta`. | [#37](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/37), [#34](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/34), [#24](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/24), [#22](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/22), [#4](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/4) | [#27](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/27#pullrequestreview-6425773822), [#8](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/8#pullrequestreview-6413804353), [#21](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/21#pullrequestreview-6425776143) |
| Juan (`@JuanDAT-3`) | Producción en Render y jobs `publicar`, `desplegar` y `humo`, además del rollback. | [#43](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/43), [#41](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/41), [#35](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/35), [#17](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/17), [#5](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/5), [#1](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1) | [#37](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/37#pullrequestreview-6427016313), [#34](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/34#pullrequestreview-6425834915), [#24](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/24#pullrequestreview-6418499677) |
| Joshua (`@JoshuaVEc`) | Los 12 escenarios en pytest, cobertura del 80 %, pruebas E2E, diagramas hexagonal, de flujo y de despliegue, y README. | [#21](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/21) | [#19](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/19#pullrequestreview-6415778169), [#9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9#pullrequestreview-6415823582), [#6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6#pullrequestreview-6415837860) |

## Preguntas de diseño

1. **Integración continua.** En el corte de 22 PR fusionados en `dev` la mediana entre apertura y merge fue de 5,17 h. El [PR #6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6) tardó alrededor de 52,87 h. Durante la revisión se pidieron cambios en la configuración de la base de pruebas, la fixture parametrizada, el pool de conexiones y las dependencias de desarrollo. [Revisión del PR #6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6#pullrequestreview-6412589413). Un cambio grande puede entrar como PR pequeños con una interfaz estable y una opción de configuración desactivada en producción hasta completar la funcionalidad.
2. **Entrega y despliegue continuos.** En `dev`, las imágenes se despliegan automáticamente tras pasar las pruebas. En `prod`, el workflow configura una aprobación adicional. La revisión del PR acepta el cambio en el código y el revisor de `prod` autoriza desplegar una versión concreta.
3. **Versionado.** El SHA identifica la versión comprobada por humo y permite recuperar las imágenes de un commit. Las etiquetas de entorno se mueven con cada publicación. Un PR solo valida el cambio propuesto y el workflow publica tras el push a una rama de destino.
4. **Pruebas intermitentes.** Registrar el fallo y corregir la causa, por ejemplo sustituyendo esperas fijas por una comprobación de disponibilidad con límite de tiempo. Reintentar hasta ver verde oculta señales y hace difícil distinguir problemas del entorno de regresiones.
5. **Disponibilidad.** El arranque en frío de Render Free retrasa la primera petición. Humo sondea durante una ventana nominal de cinco minutos. Si el requisito de latencia del PSet 3 se aplica también a la primera petición, una instancia siempre activa permitiría medirlo y cumplirlo sin esperar el arranque.
6. **Tiempo real.** El segundo estudiante ve la ocupación en su siguiente consulta. Se podría emitir un evento por SSE al cambiar la disponibilidad. Con varias instancias, un canal compartido haría llegar los cambios a los clientes conectados a cualquier instancia.
7. **Feed de actividad.** Para un conjunto acotado de equipos seguidos, `fan-out on read` permitiría consultar las reservas oficiales recientes con índices y una caché corta. Las consultas de disponibilidad del PSet sugieren un uso intensivo de lecturas, pero conviene medir la proporción propia del feed. `Fan-out on write` cobraría sentido si la lectura repetida de las mismas publicaciones pasa a dominar el costo.

## Decisiones de diseño

| Decisión | Requerimiento o incidente | Alternativa evaluada | Qué se pierde sin la decisión | Dónde se verifica |
| --- | --- | --- | --- | --- |
| Ramas de trabajo desde `dev` y promoción a `main` | Integración frecuente, incidentes 1 y 2 | Ramas largas independientes | Detectar conflictos y regresiones temprano | [Flujo de desarrollo](docs/diagramas.md#flujo-de-desarrollo), job `origen` |
| Protección de ambas ramas | Revisiones, checks y bloqueo de bypass, incidente 1 | Revisión informal | Evidencia verificable del control de merge | [Configuración de ramas en GitHub](https://github.com/JuanDAT-3/ReservaU-Pset4/settings/branches) y job `origen` |
| Calidad, E2E, publicación, despliegue y humo | Detectar regresiones y diferencias del entorno, incidentes 2 y 3 | Validación manual local | Repetibilidad y validación de la versión desplegada | [CI/CD](.github/workflows/ci-cd.yml) |
| Imágenes por SHA | Trazabilidad y recuperación, incidentes 6 y 7 | Tag mutable de entorno como identificador | Reconocer el artefacto exacto y restaurarlo | `publicar`, `/health` y `/app/static/version.txt` |
| Entornos `dev` y `prod` | Separar trabajo y servicio real, incidente 4 | Un solo entorno compartido | Aislamiento del despliegue | GitHub Environments y Render |
| Aprobación de `prod` | Control de liberación, incidentes 1 y 6 | Despliegue productivo automático | Revisión operativa antes de liberar y recuperar una versión | Environment `prod`, con `Prevent self-review` |
| Bases de datos separadas | Evitar datos de prueba en producción, incidente 4 | Una sola base compartida | Aislamiento de datos | `DATABASE_URL` interna para prod y externa para dev en Render, con PostgreSQL temporal en CI |
| Secretos fuera del repositorio | Proteger credenciales, incidente 5 | Guardar configuración privada en Git | Separación entre credenciales y código | [Mapa de configuración](docs/diagramas.md#despliegue) |
| Rollback con imágenes existentes | Recuperación por SHA, incidente 6 | Reconstruir y desplegar un commit viejo | Restaurar el mismo artefacto ya publicado | [rollback.yml](.github/workflows/rollback.yml) |
| Web cliente de `/v2/` por HTTP | Aplicación web y separación hexagonal | Importar los casos de uso en Streamlit | Independencia de la web y de la API | [cliente.py](web/cliente.py), [app.py](web/app.py) |

### Trazabilidad de incidentes

| Incidente | Verificación y evidencia | Recuperación o control |
| --- | --- | --- |
| La ventana del capitán pasó de 24 h a 2 h | Prueba de política de cancelación en el [PR #20](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/20/files), ejecutada por `calidad` al integrarse | Revisión y checks en el PR. Ante una regresión desplegada, ejecutar el rollback con el SHA anterior y registrar la duración. |
| Se perdió el límite de dos reservas | [E2E](tests/e2e/test_flujos_e2e.py) y [prueba de contrato](implementacion/tests/test_repositorio_postgres.py) | `calidad` y `punta_a_punta` antes de promover un cambio. |
| Diferencias de versión de Python | [Dockerfile de API](implementacion/Dockerfile), [Dockerfile web](web/Dockerfile) y CI | Probar los contenedores y desplegar el artefacto identificado por SHA. |
| Reservas ficticias visibles | PostgreSQL temporal para CI y bases separadas por entorno en el [diseño de despliegue](docs/diagramas.md#despliegue) | Ejecutar las pruebas sobre la base temporal y revisar la separación de las conexiones en Render. |
| Credenciales en el historial | [Plantilla local](.env.example) con valores ilustrativos, secretos de los entornos y variables en Render | Revocar y rotar una credencial expuesta en el servicio que la emite. |
| Rollback lento | [Workflow manual por SHA](.github/workflows/rollback.yml) y paso de humo | Recuperar la imagen existente y medir el tiempo real del rollback. |
| Versión desplegada desconocida | `/health` y la versión estática de la web identifican el SHA que [humo](.github/workflows/ci-cd.yml) compara | Consultar ambos servicios y contrastarlos con el commit esperado. |
