# ReservaU — PSet 4: ReservaU en Producción

Sistema de reservas de espacios y recursos universitarios llevado a producción con arquitectura hexagonal, API REST en **FastAPI**, persistencia en **PostgreSQL**, aplicación web en **Streamlit**, pruebas automatizadas en tres niveles, pipeline **CI/CD** en GitHub Actions y despliegue en **Render**.

---

## 1. Arquitectura y Diagramas

Los tres diagramas exigidos por la rúbrica se encuentran en [docs/diagramas.md](docs/diagramas.md):
- **Diagrama hexagonal:** actualizado con adaptadores de entrada **FastAPI** (`/v1/`, `/v2/`, `/health`), aplicación web **Streamlit** como cliente HTTP de `/v2/` y adaptador de salida **PostgreSQL**.
- **Diagrama de flujo de desarrollo:** estrategia de ramas (`main`, `dev`, `feat/*`, `fix/*`), pull requests con Issue vinculado, protecciones de rama, checks obligatorios (`calidad`, `punta_a_punta`, `origen`) y aprobaciones hasta producción.
- **Diagrama de despliegue:** GitHub, GitHub Actions, `ghcr.io` y Render (`dev` y `prod`), indicando la ubicación exacta de cada secreto y variable.

---

## 2. Justificación de la Implementación del PSet 3 Elegida

<!-- TODO: confirmar el nombre del integrante autor de la implementación base fusionada en el PR #1 -->
Se seleccionó la implementación base integrada en el [PR #1](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1) por las siguientes razones técnicas:

1. **Aislamiento estricto del núcleo hexagonal:** `implementacion/dominio/` e `implementacion/casos_de_uso/` dependen únicamente de abstracciones en `casos_de_uso/puertos.py` (`RepositorioCalendarios`, `Reloj`, `PasarelaPagos`, `Notificador`, `ColaMensajes`, `CacheDisponibilidad`). Esto permitió reemplazar el adaptador HTTP simulado por FastAPI y agregar `RepositorioCalendariosPostgres` **sin modificar una sola línea de negocio**.
2. **Reglas de negocio centralizadas y explícitas:** `ConfiguracionReglas` (Singleton) concentra umbrales críticos (24 h de cancelación para capitanes, 2 h para estudiantes, máximo 2 reservas diarias por recurso, 15 min de oferta en lista de espera y garantía de 500 centavos).
3. **Concurrencia optimista y desacoplamiento por eventos:** `CalendarioRecurso` versiona cada agregado y lanza `ConflictoDeVersionError` ante escrituras obsoletas, mientras los eventos `OCUPADA` y `LIBERADA` desacoplan la invalidación de caché y la lista de espera.
4. **Cobertura completa de los 12 escenarios del PSet 3:** `implementacion/simulacion.py` ya modelaba de forma determinista el balanceador, la idempotencia en pagos, las colas con DLQ y la equivalencia entre repositorios.

---

## 3. Instrucciones de Ejecución Local y Pruebas

### Requisitos previos
- Python 3.12+ (o `uv`)
- Docker y Docker Compose (para levantar el stack completo y ejecutar pruebas `e2e`)

### Levantar el sistema completo localmente con Docker Compose

```bash
# Copiar plantilla de variables (sin secretos en Git)
cp .env.example .env

# Levantar PostgreSQL, API FastAPI y aplicación web Streamlit
docker compose up --build
```

Servicios locales:
- API FastAPI: `http://localhost:8000` (health check en `GET /health`)
- Aplicación Web Streamlit: `http://localhost:8501`

### Ejecutar cada nivel de pruebas localmente

```bash
# Instalar dependencias de desarrollo
pip install -r implementacion/requirements-dev.txt
pip install -r web/requirements-dev.txt

# 1. Pruebas unitarias (dominio, casos de uso y cliente web)
pytest tests/unitarias web/tests

# 2. Pruebas de integración (12 escenarios PSet 3, contrato de repositorios y API)
# Para incluir PostgreSQL en el contrato parametrizado, exportar DATABASE_URL antes:
pytest tests/integracion

# 3. Suite completa (unitarias + integración + web) con cobertura mínima del 80%
pytest --cov

# 4. Linter (ruff)
ruff check .

# 5. Pruebas de punta a punta (e2e) contra Docker Compose levantado
API_URL=http://localhost:8000 pytest -m e2e
```

---

## 4. Servicios Desplegados en Render e Imágenes en `ghcr.io`

| Recurso | Entorno | URL / Referencia |
| :--- | :--- | :--- |
| API (`reservau-api-dev`) | Desarrollo | `PENDIENTE: URL pública de Render (Juan)` |
| Web (`reservau-web-dev`) | Desarrollo | `PENDIENTE: URL pública de Render (Juan)` |
| API (`reservau-api-prod`) | Producción | `PENDIENTE: URL pública de Render (Juan)` |
| Web (`reservau-web-prod`) | Producción | `PENDIENTE: URL pública de Render (Juan)` |
| Imagen API | GHCR | `ghcr.io/juandat-3/reservau-api` (tags: `<sha>`, `dev`, `prod`) |
| Imagen Web | GHCR | `ghcr.io/juandat-3/reservau-web` (tags: `<sha>`, `dev`, `prod`) |

---

## 5. Tabla de Contribuciones por Integrante

| Integrante | Usuario GitHub | Rol / Responsabilidad | PRs Fusionados en `dev` (enlaces) | Revisiones con Comentarios (enlaces) |
| :--- | :--- | :--- | :--- | :--- |
| **Aleria** | `@ValeriaAlanuca` | API FastAPI y `/health` con commit | [PR #9](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/9) *(pendiente de enlace adicional)* | `PENDIENTE: 3 enlaces a revisiones` |
| **Wilkar** | `@wilkarr` | Base de datos PostgreSQL y TDD | [PR #6](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/6) *(+ 2 PRs de TDD)* | `PENDIENTE: 3 enlaces a revisiones` |
| **Jhoan** | `@JhoanL2005` | Aplicación web Streamlit y requisitos | [PR #8](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/8), [PR #12](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/12) *(+ 1 PR)* | `PENDIENTE: 3 enlaces a revisiones` |
| **Harvy** | `@harvymhe` | Docker y jobs `origen`, `calidad`, `punta_a_punta` | [PR #4](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/4) *(+ PRs de calidad y e2e/docker)* | `PENDIENTE: 3 enlaces a revisiones` |
| **Juan** | `@JuanDAT-3` | Render, `publicar`, `desplegar`, `humo` y `rollback` | [PR #1](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/1), [PR #5](https://github.com/JuanDAT-3/ReservaU-Pset4/pull/5) *(+ PRs)* | `PENDIENTE: 3 enlaces a revisiones` |
| **Joshua** | `@JoshuaVEc` | Pruebas (`pytest`, `e2e`, cov 80%), diagramas y README | `PENDIENTE: enlaces PRs de Issues #13, #14, #15` | `PENDIENTE: 3 enlaces a revisiones` |

---

## 6. Evidencias de TDD, CI/CD, Aprobación y Rollback

- **PR de TDD #1 (corrección del feedback PSet 3 — rojo -> verde):** `PENDIENTE: enlace al PR de Wilkar`
- **PR de TDD #2 (corrección del feedback PSet 3 — rojo -> verde):** `PENDIENTE: enlace al PR de Wilkar`
- **Ejecución del pipeline en rojo:** `PENDIENTE: enlace al run fallido en GitHub Actions`
- **Ejecución del pipeline en verde:** `PENDIENTE: enlace al run exitoso en GitHub Actions`
- **Aprobación del entorno `prod` en GitHub Actions:** `PENDIENTE: enlace al run aprobado de main`
- **Rollback ejecutado en producción (`rollback.yml`):** `PENDIENTE: enlace al run de rollback` — **Duración medida:** `PENDIENTE: X min Y s` (y re-despliegue posterior de la última versión de `main`: `PENDIENTE: enlace`).

---

## 7. Escenarios del PSet 3, Niveles de Prueba y Tiempos de Ejecución

### Resumen por nivel de prueba (medido localmente en `feat/pruebas-unitarias-e-integracion` y `feat/pruebas-e2e`)

| Nivel | Directorio / Alcance | Número de pruebas | Tiempo de ejecución | Cobertura (`dominio/` + `casos_de_uso/`) |
| :--- | :--- | :---: | :---: | :---: |
| **Unitarias (núcleo + cliente web)** | `tests/unitarias/` | 31 | 0.18 s | — |
| **Unitarias / App Streamlit** | `web/tests/` | 54 | 3.56 s | — |
| **Integración (escenarios, contrato y API)** | `tests/integracion/` | 23 ejecutadas + 7 omitidas sin Postgres/FastAPI | 0.45 s | — |
| **Suite completa (`pytest --cov`)** | `tests/` (sin `e2e`) + `web/tests/` | 108 ejecutadas + 7 condicionales | 10.21 s | **94.42 %** (mínimo 80.0 %) |
| **Punta a punta (`e2e`)** | `tests/e2e/` (`pytest -m e2e`) | 7 | `PENDIENTE: medir contra Docker Compose` | N/A |

### Mapeo de los 12 escenarios de `simulacion.py`

| Escenario | Descripción | Nivel de prueba | Archivo de prueba | N.º de pruebas |
| :---: | :--- | :--- | :--- | :---: |
| **1** | Búsqueda jerárquica en campus, biblioteca, piso y sala | Integración + E2E | `tests/integracion/test_escenarios_pset3.py`, `tests/e2e/test_flujos_e2e.py` | 2 |
| **2** | Cancha divisible (mitad A reservada y rechazo de cancha completa) | Integración + E2E | `tests/integracion/test_escenarios_pset3.py`, `tests/e2e/test_flujos_e2e.py` | 2 |
| **3** | Tercera reserva del mismo recurso en el mismo día rechazada | Unitaria + Integración + E2E | `tests/unitarias/test_dominio.py`, `tests/integracion/test_escenarios_pset3.py`, `tests/e2e/test_flujos_e2e.py` | 3 |
| **4** | Cancelación con dos personas en lista de espera (plazo 15 min) | Unitaria + Integración *(reloj simulado, NO e2e)* | `tests/unitarias/test_dominio.py`, `tests/unitarias/test_casos_de_uso.py`, `tests/integracion/test_escenarios_pset3.py` | 3 |
| **5** | 50 consultas iguales de disponibilidad y caché con invalidación | Unitaria + Integración | `tests/unitarias/test_casos_de_uso.py`, `tests/integracion/test_escenarios_pset3.py` | 2 |
| **6** | Proveedor SMS caído, reintentos y cola de mensajes muertos (DLQ) | Unitaria + Integración | `tests/unitarias/test_dominio.py`, `tests/integracion/test_escenarios_pset3.py` | 2 |
| **7** | Cobro de garantía con respuestas perdidas e `Idempotency-Key` | Unitaria + Integración + E2E | `tests/unitarias/test_cliente_web.py`, `tests/integracion/test_escenarios_pset3.py`, `tests/e2e/test_flujos_e2e.py` | 3 |
| **8** | Cancelación a tiempo (reembolso) vs. tardía (retención) y ventanas | Unitaria + Integración *(reloj simulado, NO e2e)* | `tests/unitarias/test_dominio.py`, `tests/unitarias/test_casos_de_uso.py`, `tests/integracion/test_escenarios_pset3.py` | 3 |
| **9** | Interoperabilidad entre `/v1/` y `/v2/` sobre las mismas reservas | Integración + E2E | `tests/integracion/test_escenarios_pset3.py`, `tests/integracion/test_api_integracion.py`, `tests/e2e/test_flujos_e2e.py` | 3 |
| **10** | Caída de instancia durante cobro; reintento sin doble cargo | Integración (memoria y 2 FastAPI + Postgres) | `tests/integracion/test_escenarios_pset3.py`, `tests/integracion/test_api_integracion.py` | 2 |
| **11** | Equivalencia entre repositorio en memoria, SQLite y PostgreSQL | Integración (contrato parametrizado) | `tests/integracion/test_escenarios_pset3.py`, `tests/integracion/test_contrato_repositorio.py` | 6 |
| **12** | Solicitudes simultáneas y control de concurrencia optimista | Integración (hilos y contrato) | `tests/integracion/test_escenarios_pset3.py`, `tests/integracion/test_contrato_repositorio.py` | 2 |

---

## 8. Respuestas a las 7 Preguntas de Diseño

1. **Integración continua.**
   - *Mediana de horas entre abrir y fusionar PRs:* Con los 5 PRs fusionados hasta el corte inicial (`#1` 9.89 h, `#4` 1.37 h, `#5` 45.50 h, `#8` 42.54 h, `#12` 0.54 h), la mediana observada es **9.89 horas** *(nota: recalcular con la lista completa de PRs fusionados antes de la entrega final)*.
   - *Qué retrasó al PR que más tardó:* El PR `#5` (`45.50 h`) y el PR `#8` (`42.54 h`) tardaron más porque correspondían a piezas base transversales (`render.yaml` / contrato del cliente HTTP) que esperaron la definición de variables de entorno, endpoints `/v2/` y revisión cruzada del equipo antes de entrar a `dev`.
   - *Cómo integrar un cambio grande en `dev` sin activarlo en producción:* Mediante **Branch by Abstraction** y **Feature Flags / variables de entorno** (por ejemplo, mantener el nuevo código desactivado detrás de un flag por ambiente `FEATURE_X=false` en `prod` o sin exponer la ruta en producción hasta completar todos los incrementos pequeños en `dev`).

2. **Entrega continua o despliegue continuo.**
   - En **`dev`** implementamos **despliegue continuo**: cada merge a `dev` que supera `calidad`, `punta_a_punta` y `publicar` dispara automáticamente el job `desplegar` y verifica `humo`.
   - En **`prod`** implementamos **entrega continua**: el pipeline construye, prueba y deja lista la imagen versionada en `ghcr.io`, pero el despliegue espera una **aprobación manual** en el GitHub Environment `prod` (con `Prevent self-review`).
   - *Qué decide la aprobación del ambiente `prod` que no decide la aprobación del PR:* La aprobación del PR revisa el **código de un cambio puntual** antes de integrarse; la aprobación del ambiente `prod` decide el **momento operativo de liberar todo lo acumulado en `main`** al entorno productivo (ventana de mantenimiento, validación previa en `dev`, coordinación ante incidentes y revisión por un integrante distinto a quien hizo el merge).

3. **Versionado.**
   - *Por qué desplegamos por SHA y no con `prod` o `latest`:* Porque tags mutables como `latest` o `prod` cambian de contenido en cada push: no garantizan reproducibilidad, dificultan saber qué código exacto corre en Render e impiden hacer un rollback determinista sin reconstruir. Con el **SHA del commit** cada imagen es inmutable, `/health` reporta exactamente qué commit está activo y `rollback.yml` recupera una imagen exacta ya probada.
   - *Por qué un PR no publica imágenes:* Porque un PR contiene código todavía no integrado ni aprobado en `dev`/`main`; publicar desde PRs contaminaría `ghcr.io` con artefactos no aprobados, consumiría almacenamiento/cuota innecesariamente y abriría riesgo de desplegar código sin revisión.

4. **Pruebas intermitentes (*flaky tests*).**
   - Si una prueba `e2e` falla 1 de cada 100 veces por una causa ajena a ReservaU, **se debe arreglar (aislar la causa raíz, eliminar esperas fijas por sondeos deterministas, usar datos únicos o dobles para dependencias externas)**; nunca ignorarla ni acostumbrarse a reintentar.
   - *Qué pasa si un equipo se acostumbra a reintentar hasta ver el verde:* Se erosiona la confianza en la suite de CI (**fatiga de alertas**): cuando aparezca un bug real en `dev` o `main`, el equipo asumirá que es "otro fallo intermitente", volverá a reintentar o aprobará cambios rotos, dejando pasar regresiones a producción.

5. **Disponibilidad en Render Free.**
   - Render Free suspende los servicios tras 15 minutos de inactividad, por lo que **la primera solicitud sufre un arranque en frío (*cold start*) de decenas de segundos (30–60 s)**. El job `humo` debe contemplar reintentos y un timeout total de hasta 5 minutos para no fallar por ese despertar inicial mientras `/health` responde `200` con el SHA esperado.
   - *Qué requisito no funcional del PSet 3 no cumple esta infraestructura:* No cumple los requisitos de **latencia máxima de respuesta bajo demanda / disponibilidad continua sin interrupciones** (arranque en frío rompe los tiempos de respuesta esperados en la primera petición). Para cumplirlo se debería migrar a un **plan pago con instancias siempre activas (*always-on*)** y al menos dos réplicas detrás del balanceador con `/health` continuo.

6. **Comunicación en tiempo real *(solo diseño, no se implementa)*.**
   - *Cuándo se entera el otro estudiante hoy:* Solo cuando vuelve a consultar `/v2/disponibilidad` o recarga manualmente la pantalla (y si la caché de 30 s ya fue invalidada por el evento `OCUPADA`).
   - *Cómo actualizar la disponibilidad sin recargar la página:* Mediante **Server-Sent Events (SSE)** o **WebSockets** (o *long-polling* como alternativa simple): cuando `CalendarioRecurso` publica `OCUPADA`/`LIBERADA`, la API emite un evento de actualización por fecha/espacio a los clientes suscritos.
   - *Qué cambia con varias instancias de la API:* Una conexión WebSocket/SSE abierta en `api-1` no se entera de reservas procesadas en `api-2`. Se necesita un **bus Pub/Sub compartido** (por ejemplo, Redis Pub/Sub o `LISTEN/NOTIFY` de PostgreSQL) para propagar el evento de cambio de disponibilidad a todas las réplicas de FastAPI.

7. **Feed de actividad *(solo diseño, no se implementa)*.**
   - Conviene **fan-out on read** (consultar bajo demanda las últimas reservas de los equipos oficiales que sigue el estudiante, apoyado en índices por `equipo/solicitante` y caché corta).
   - *Justificación con la proporción de lecturas y escrituras del PSet 3:* En ReservaU las lecturas (consultas de disponibilidad/estado, ejemplificadas por las 50 consultas repetidas frente a 1 reserva) superan ampliamente a las escrituras de reservas oficiales de capitanes, y el número de equipos oficiales que sigue un estudiante es acotado. Hacer *fan-out on write* duplicaría escrituras y requeriría actualizar múltiples bandejas ante cada cancelación o desplazamiento por prioridad, mientras *fan-out on read* mantiene una sola fuente de verdad consistente y menor complejidad operativa.

---

## 9. Tabla de Decisiones de Diseño

| Decisión | Requerimiento que la justifica | Alternativa descartada | Qué se rompe sin ella | Dónde está configurada |
| :--- | :--- | :--- | :--- | :--- |
| **Estrategia de ramas (`main`, `dev`, `feat/*`, `fix/*`)** | Evitar commits directos a producción y reducir conflictos tras semanas aisladas (Incidentes 1 y 2) | Trabajar todos en una sola rama o integrar ramas largas directo en `main` | Se rompen reglas en producción sin revisión y tomaría días resolver conflictos | GitHub (rama por defecto `dev`, PRs hacia `dev` y `dev -> main`) |
| **Protección de ramas (`dev` y `main`, sin excepciones)** | Ningún cambio entra sin revisión ni checks, ni siquiera administradores (Incidente 1) | Confiar en disciplina manual del equipo o permitir bypass a admins | Un `git push` directo a `main` puede alterar reglas de negocio en producción | GitHub Branch Protection Rules (`dev`, `main`, check `origen` en `main`) |
| **Etapas del pipeline (`origen`, `calidad`, `punta_a_punta`, `publicar`, `desplegar`, `humo`)** | Detectar regresiones de reglas, entorno y contratos antes de construir/desplegar (Incidentes 2 y 3) | Correr pruebas solo en la máquina del desarrollador antes de hacer push | Código roto o dependiente de la versión local de Python llega a `dev`/`prod` | `.github/workflows/ci-cd.yml` |
| **Versionado de imágenes por SHA (+ tag de ambiente)** | Saber exactamente qué versión corre y poder revertir sin reconstruir (Incidentes 6 y 7) | Usar únicamente el tag mutable `:latest` o reconstruir al revertir | El rollback tardaría horas o desplegaría un código distinto al probado | `.github/workflows/ci-cd.yml`, `GET /health` (`COMMIT_SHA`) |
| **Ambientes separados (`dev` y `prod`)** | Aislar pruebas e integración de los datos y usuarios reales (Incidente 4) | Usar un único entorno compartido para pruebas y estudiantes | Reservas ficticias de pruebas quedan visibles para los estudiantes | GitHub Environments (`dev`, `prod`) y servicios en Render |
| **Aprobación de producción (`Prevent self-review`)** | Controlar cuándo pasa el código de `dev` a `prod` por un par independiente (Incidente 1 y 6) | Despliegue automático a `prod` tras cada merge sin revisión operativa | Quien fusiona puede auto-aprobar su propio pase a producción sin doble control | GitHub Environment `prod` (`Required reviewers` + `Prevent self-review`) |
| **Separación de bases de datos (`dev` vs `prod`)** | Evitar contaminación de datos productivos durante pruebas manuales o `e2e` (Incidente 4) | Compartir la misma instancia PostgreSQL entre `dev` y `prod` | Las pruebas crean o borran reservas reales de los estudiantes | Render (dos cuentas Free con `DATABASE_URL` independientes) |
| **Manejo de secretos fuera del historial** | Impedir fuga de credenciales de BD o hooks en Git (Incidente 5) | Guardar `.env` o cadenas de conexión en `render.yaml` o código | Credenciales expuestas permanentemente en el historial público de GitHub | `.env.example`, GitHub Environment Secrets, Render Environment Variables |
| **Rollback automatizado (`rollback.yml`)** | Recuperar producción en < 10 min usando imagen existente sin reconstruir (Incidente 6) | Revertir manualmente en el panel de Render o reconstruir un commit viejo | Se pierden minutos/horas buscando qué versión usar o compilando de nuevo | `.github/workflows/rollback.yml` |
| **Comunicación HTTP Web–API (`/v2/` + `Idempotency-Key`)** | Desacoplar Streamlit del núcleo hexagonal y evitar duplicados al reenviar (Servicios Estudiantiles) | Importar `dominio`/`casos_de_uso` directo desde `web/app.py` | La web rompería la arquitectura hexagonal y duplicaría reservas/cobros al reintentar | `web/cliente.py`, `web/app.py` (`API_URL`, `st.session_state`) |

---

## 10. Consistencia de los 7 Incidentes de Operaciones de Tecnología

| Incidente | Requerimiento no funcional verificable | Prueba que lo detecta y nivel | Check y regla de protección que lo bloquea | Evidencia / Recuperación |
| :--- | :--- | :--- | :--- | :--- |
| **1. Push directo a `prod` redujo ventana del capitán de 24 h a 2 h** | `RNF-P4-01`: La ventana de cancelación del capitán es 24 h y ningún cambio entra a `main` sin PR desde `dev`, revisión de otro integrante y checks en verde. | `test_politica_cancelacion_capitan_exige_24_horas_y_estudiante_2_horas` (Unitaria, `test_dominio.py`) y `test_cancelar_reserva_respeta_ventana_de_24h_para_capitan_y_2h_para_estudiante` (Unitaria, `test_casos_de_uso.py`). | Protección de `main` y `dev` (bloqueo push directo/forzado, sin bypass, >= 1 aprobación) + jobs `origen` y `calidad`. | Evidencia en `tests/unitarias/` y reglas de rama. Si llegara a `prod`, se ejecuta `rollback.yml` con el SHA anterior (< 10 min sin reconstruir). |
| **2. Tres semanas en ramas separadas rompieron límite de 2 reservas/día** | `RNF-P4-02`: Todo cambio se integra continuamente en `dev` vía PRs pequeños validando el límite diario de 2 reservas por recurso antes de fusionar. | `test_calendario_protege_limite_de_dos_reservas_por_dia` (Unitaria), `test_escenario_03_tercera_reserva_mismo_recurso_mismo_dia_rechazada` (Integración) y `test_e2e_limite_dos_reservas_mismo_recurso_por_dia` (E2E). | Jobs `calidad` y `punta_a_punta` obligatorios en PRs hacia `dev` y `main`, más `>= 1` aprobación. | Evidencia en `tests/` y runs de Actions; rollback vía `rollback.yml` si ocurriera en `prod`. |
| **3. Fallaba en servidor por distinta versión de Python** | `RNF-P4-03`: El sistema se empaqueta y prueba en contenedores Docker reproducibles (Python 3.12) validados en CI antes de publicar. | Suite completa en job `calidad` + `punta_a_punta` contra `docker compose` + `docker run` de `/health` en `publicar`. | Jobs `calidad`, `punta_a_punta` y `publicar` (misma imagen publicada en `ghcr.io` es la que corre en Render). | Dockerfiles + `docker-compose.yml` + `humo` verificando HTTP 200. |
| **4. Prueba manual en producción dejó 40 reservas ficticias** | `RNF-P4-04`: Los ambientes `dev` y `prod` operan con servicios y bases de datos PostgreSQL totalmente separados. | Pruebas `e2e` e integración corren contra PostgreSQL de CI/Compose o `dev`, nunca contra `DATABASE_URL` de `prod`. | Ambientes separados en GitHub (`dev` vs `prod`), aprobación manual en `prod` y dos BDs distintas en Render. | Configuración de Render (`reservau-api-dev`/`prod`, 2 BDs) + diagrama de despliegue. |
| **5. Credenciales de BD expuestas en historial de Git** | `RNF-P4-05`: Ningún secreto se almacena en el repositorio; todas las credenciales residen en secretos de entorno de GitHub y Render. | Inspección de `.env.example` (sin valores) y revisión obligatoria en PRs antes de fusionar. | Protección de ramas + plantilla `.github/pull_request_template.md` + `>= 1` aprobación de revisor. | `.env.example` en raíz + secretos en GitHub Environments y Render. |
| **6. Revertir despliegue defectuoso tomó 2 horas** | `RNF-P4-06`: El sistema permite ejecutar un rollback a un SHA anterior en menos de 10 minutos sin reconstruir la imagen. | Validación de tags inmutables por SHA en `ghcr.io` y verificación en `humo` de que `/health` responde con el SHA recuperado. | Workflow `rollback.yml` (`workflow_dispatch`, aprobación de `prod`, despliega imagen por SHA sin build, corre `humo`). | Run documentado de `rollback.yml` en la sección 6 de este README. |
| **7. No se pudo identificar qué versión corría en producción** | `RNF-P4-07`: `GET /health` expone estado, entorno y SHA del commit desplegado inyectado en construcción Docker. | `test_e2e_health_devuelve_estado_entorno_y_sha` (E2E) y `test_fastapi_testclient_health_y_ciclo_v1_v2` (Integración). | Job `publicar` valida `/health` con `docker run` y `humo` exige coincidencia exacta del SHA tras `desplegar`. | Respuesta de `GET /health` en `reservau-api-dev` y `reservau-api-prod`. |
