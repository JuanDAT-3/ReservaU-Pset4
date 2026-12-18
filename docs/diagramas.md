# Diagramas de Arquitectura, Flujo de Desarrollo y Despliegue

Estos tres diagramas corresponden exactamente con la arquitectura hexagonal del código, las reglas de GitHub y el pipeline de CI/CD configurado para **ReservaU (PSet 4)**.

---

## 1. Diagrama Hexagonal

Muestra el núcleo de dominio y casos de uso sin dependencias externas, los puertos de entrada/salida, los nuevos adaptadores reales de PSet 4 (**FastAPI** y **PostgreSQL**) y la aplicación web en **Streamlit** como cliente HTTP de `/v2/`.

```mermaid
flowchart LR
    subgraph Cliente["Cliente Externo (Navegador / Web)"]
        UI["Streamlit web/app.py"]
        HTTPCli["Cliente HTTP web/cliente.py (solo /v2/ + Idempotency-Key)"]
        UI --> HTTPCli
    end

    subgraph Entrada["Adaptadores de Entrada"]
        FastAPI["API REST FastAPI + Uvicorn (/v1/, /v2/, /health)"]
        RedSim["ApiReservaU / Balanceador (pruebas en memoria)"]
    end

    subgraph Nucleo["Núcleo Hexagonal (Sin dependencias de framework ni BD)"]
        subgraph Casos["Casos de Uso y Puertos (implementacion/casos_de_uso/)"]
            CU["ReservarRecurso, BuscarEspaciosDisponibles, CancelarReserva, PagarGarantia, UnirseListaEspera, AceptarOferta, VencerOfertas, ServicioGarantias"]
            Puertos["Puertos ABC (puertos.py): RepositorioCalendarios, RepositorioListasEspera, RepositorioSolicitantes, RepositorioGarantias, Reloj, Notificador, PasarelaPagos, ColaMensajes, CacheDisponibilidad"]
            CU --> Puertos
        end

        subgraph Dominio["Dominio (implementacion/dominio/)"]
            Dom["CalendarioRecurso, Reserva, ListaEspera, Oferta, Garantia, Aviso, Espacio (Composite), Franja, Solicitante, PoliticaCancelacion, ConfiguracionReglas"]
        end

        CU --> Dom
    end

    subgraph Salida["Adaptadores de Salida (implementacion/adaptadores/)"]
        PG["RepositorioCalendariosPostgres (PostgreSQL / DATABASE_URL)"]
        SQLite["RepositorioCalendariosSQLite (SQLite)"]
        Mem["RepositoriosMemoria (Calendarios, Listas, Solicitantes, Garantías)"]
        Cache["CacheDisponibilidadMemoria + InvalidadorCache"]
        Cola["ColaEnMemoria + TrabajadorNotificaciones + TrabajadorPagos"]
        Sim["Adaptadores Simulados: PasarelaPagosSimulada, NotificadorCorreoInstitucional, NotificadorMensajeTexto, RelojSimulado, AlmacenCompartido"]
    end

    HTTPCli -->|"HTTP JSON /v2/ (API_URL)"| FastAPI
    FastAPI --> CU
    RedSim --> CU
    Puertos -.->|"implementa"| PG
    Puertos -.->|"implementa"| SQLite
    Puertos -.->|"implementa"| Mem
    Puertos -.->|"implementa"| Cache
    Puertos -.->|"implementa"| Cola
    Puertos -.->|"implementa"| Sim
```

---

## 2. Diagrama de Flujo de Desarrollo

Describe la estrategia de ramas, las protecciones en `dev` y `main`, los checks obligatorios del pipeline y el flujo de aprobaciones hasta producción (y rollback).

```mermaid
flowchart TD
    Issue["GitHub Issue (#N)"] --> Rama["Crear rama feat/* o fix/* desde dev"]
    Rama --> DevLocal["Desarrollo + Pruebas locales / TDD (rojo -> verde)"]
    DevLocal --> PRDev["Pull Request hacia dev (plantilla + Closes #N)"]

    subgraph ProtDev["Protección de rama dev (sin excepciones)"]
        CheckCal1["Check obligatorio: calidad (ruff + unitarias + integracion + cov >= 80% + Postgres)"]
        CheckE2E1["Check obligatorio: punta_a_punta (Docker Compose + pytest -m e2e)"]
        Rev1["Mínimo 1 aprobación de otro integrante (sin push directo ni forzado)"]
    end

    PRDev --> CheckCal1 --> CheckE2E1 --> Rev1
    Rev1 -->|"Merge a dev"| PushDev["Push en dev"]
    PushDev --> AutoDev["Pipeline dev: calidad -> punta_a_punta -> publicar (ghcr.io) -> desplegar (env dev) -> humo"]

    PushDev --> PRMain["Pull Request exclusivamente desde dev hacia main"]

    subgraph ProtMain["Protección de rama main (sin excepciones)"]
        CheckOrig["Check obligatorio: origen (falla si head_ref != dev)"]
        CheckCal2["Check obligatorio: calidad"]
        CheckE2E2["Check obligatorio: punta_a_punta"]
        Rev2["Mínimo 1 aprobación de otro integrante"]
    end

    PRMain --> CheckOrig --> CheckCal2 --> CheckE2E2 --> Rev2
    Rev2 -->|"Merge a main"| PushMain["Push en main"]
    PushMain --> PubMain["Pipeline main: calidad -> punta_a_punta -> publicar (ghcr.io)"]
    PubMain --> AprProd["Aprobación manual en GitHub Environment prod (Prevent self-review)"]
    AprProd --> DepProd["desplegar (Render prod por SHA) -> humo (/health == SHA y web HTTP 200)"]

    RollbackWF["rollback.yml (workflow_dispatch con SHA)"] --> AprProdRB["Aprobación manual en Environment prod"]
    AprProdRB --> DepRB["Desplegar imágenes existentes en ghcr.io sin reconstruir -> humo"]
```

---

## 3. Diagrama de Despliegue y Ubicación de Secretos

Muestra la infraestructura completa entre GitHub, GitHub Actions, `ghcr.io` y Render (entornos `dev` y `prod` en plan Free), detallando la ubicación exacta de cada secreto y variable de configuración.

```mermaid
flowchart LR
    subgraph Repo["GitHub Repository (JuanDAT-3/ReservaU-Pset4)"]
        Code["Código fuente + Dockerfiles + .env.example (SIN valores secretos)"]
        WF["Workflows: .github/workflows/ci-cd.yml y rollback.yml"]
    end

    subgraph GHA["GitHub Actions Runner"]
        Jobs["Jobs: origen -> calidad (servicio Postgres) -> punta_a_punta (Docker Compose) -> publicar -> desplegar -> humo / rollback"]
        GHSec["Secretos runner: GITHUB_TOKEN automático (packages: write en publicar)"]
    end

    subgraph EnvDev["GitHub Environment: dev (despliegue automático)"]
        EnvDevVars["Secretos: RENDER_DEPLOY_HOOK_API, RENDER_DEPLOY_HOOK_WEB | Variables: API_URL, WEB_URL"]
    end

    subgraph EnvProd["GitHub Environment: prod (aprobación manual + Prevent self-review)"]
        EnvProdVars["Secretos: RENDER_DEPLOY_HOOK_API, RENDER_DEPLOY_HOOK_WEB | Variables: API_URL, WEB_URL"]
    end

    subgraph GHCR["GitHub Container Registry (ghcr.io)"]
        ImgAPI["ghcr.io/juandat-3/reservau-api (tags: SHA, dev, prod)"]
        ImgWeb["ghcr.io/juandat-3/reservau-web (tags: SHA, dev, prod)"]
    end

    subgraph RenderDev["Render Free - Ambiente Desarrollo (Cuenta A)"]
        ApiDev["reservau-api-dev | Vars/Secretos: DATABASE_URL, PORT, ENTORNO=dev, COMMIT_SHA | Health: /health"]
        WebDev["reservau-web-dev | Vars: API_URL, PORT, ENTORNO=dev"]
        DbDev[("PostgreSQL dev (Render Free Cuenta A)")]
        WebDev -->|"HTTP /v2/"| ApiDev
        ApiDev -->|"DATABASE_URL"| DbDev
    end

    subgraph RenderProd["Render Free - Ambiente Producción (Cuenta B para BD aislada)"]
        ApiProd["reservau-api-prod | Vars/Secretos: DATABASE_URL (External DB URL), PORT, ENTORNO=prod, COMMIT_SHA | Health: /health"]
        WebProd["reservau-web-prod | Vars: API_URL, PORT, ENTORNO=prod"]
        DbProd[("PostgreSQL prod (Render Free Cuenta B)")]
        WebProd -->|"HTTP /v2/"| ApiProd
        ApiProd -->|"External DATABASE_URL"| DbProd
    end

    Code --> Jobs
    WF --> Jobs
    GHSec -.-> Jobs
    Jobs -->|"docker push (SHA + dev/prod)"| ImgAPI
    Jobs -->|"docker push (SHA + dev/prod)"| ImgWeb
    EnvDevVars -.->|"POST deploy hook + ?imgURL=...SHA"| ApiDev
    EnvDevVars -.->|"POST deploy hook + ?imgURL=...SHA"| WebDev
    EnvProdVars -.->|"POST deploy hook + ?imgURL=...SHA"| ApiProd
    EnvProdVars -.->|"POST deploy hook + ?imgURL=...SHA"| WebProd
    ImgAPI -->|"pull por SHA (credencial ghcr read:packages si privada)"| ApiDev
    ImgWeb -->|"pull por SHA"| WebDev
    ImgAPI -->|"pull por SHA"| ApiProd
    ImgWeb -->|"pull por SHA"| WebProd
```
