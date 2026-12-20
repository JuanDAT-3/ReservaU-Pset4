# Diagramas de ReservaU PSet 4

Los diagramas describen la arquitectura y los workflows integrados en `dev`. Los requisitos de protección de ramas y la configuración de Render que dependen del equipo se indican donde corresponden.

## Arquitectura hexagonal

Las flechas continuas del lado de entrada muestran llamadas. Las flechas punteadas van del adaptador que implementa una interfaz al puerto del núcleo. `arranque.py` configura las dependencias y elige PostgreSQL cuando recibe `DATABASE_URL`.

```mermaid
flowchart LR
    Browser["Navegador"]
    subgraph Web["Aplicación web"]
        UI["Streamlit · web/app.py"]
        Client["Cliente HTTP · web/cliente.py"]
        UI --> Client
    end

    subgraph Entry["Adaptador de entrada"]
        API["FastAPI + Uvicorn"]
        Health["GET /health · estado, entorno y commit"]
        API --> Health
    end

    subgraph Core["Núcleo hexagonal"]
        direction TB
        UseCases["Casos de uso de reservas,<br/>garantías y lista de espera"]
        Domain["Dominio · calendarios, reservas, políticas y eventos"]
        Storage["Puertos de calendarios, garantías y generación de IDs"]
        Support["Puertos de listas, solicitantes, reloj,<br/>caché, pagos y mensajería"]
        UseCases --> Domain
        UseCases --> Storage
        UseCases --> Support
    end

    subgraph Output["Adaptadores de salida"]
        direction TB
        Postgres["Repositorios PostgreSQL<br/>de calendarios y garantías"]
        Store["AlmacenPostgres · IDs e idempotencia"]
        Memory["Repositorios en memoria de listas y solicitantes"]
        Sim["Reloj y pasarela simulados<br/>Caché y mensajería en memoria"]
        Database[("PostgreSQL")]
    end

    Browser --> UI
    Client -->|"HTTP /v2/ · API_URL<br/>Idempotency-Key en escrituras compatibles"| API
    API -->|"Contratos /v1/ y /v2/"| UseCases
    API -->|"Registro y recuperación de solicitudes idempotentes"| Store
    Postgres -.-> Storage
    Store -.-> Storage
    Memory -.-> Support
    Sim -.-> Support
    Postgres --> Database
    Store --> Database
```

El arranque también admite calendarios en memoria o SQLite. `simulacion.py` usa `ApiReservaU`, `RedSimulada` y el balanceador del PSet 3. FastAPI reutiliza las dependencias creadas por el arranque y atiende HTTP sin pasar por esa red simulada. [Arranque](../implementacion/adaptadores/arranque.py) · [FastAPI](../implementacion/adaptadores/fastapi_app.py) · [Puertos](../implementacion/casos_de_uso/puertos.py)

## Flujo de desarrollo

El PSet exige una aprobación de otro integrante, `calidad` y `punta_a_punta` en ambas ramas y `origen` en `main`. También exige bloquear pushes directos, forzados, eliminación y bypass. GitHub muestra ambas ramas como protegidas. Los checks de cada PR se consultan en GitHub Actions y las reglas de protección se administran en los ajustes del repositorio.

```mermaid
flowchart TD
    Issue["Issue en GitHub"] --> Work["Crear feat/* o fix/* desde dev"]
    Work --> PRDev["PR a dev · plantilla y Closes #N"]
    PRDev --> QualityDev["calidad · Ruff, unitarias e integración, cobertura ≥ 80 %"]
    QualityDev --> E2EDev["punta_a_punta · Docker Compose y pytest -m e2e"]
    PRDev --> ReviewDev["Revisión por otro integrante"]
    E2EDev --> MergeDev["Merge a dev"]
    ReviewDev --> MergeDev
    MergeDev --> PushDev["Push a dev · calidad → punta_a_punta → publicar"]
    PushDev --> AutoDev["Despliegue automático en dev → humo"]

    MergeDev --> PRMain["PR de dev a main en el mismo repositorio"]
    PRMain --> Origin["origen · valida dev del mismo repositorio"]
    PRMain --> QualityMain["calidad"]
    QualityMain --> E2EMain["punta_a_punta"]
    PRMain --> ReviewMain["Revisión por otro integrante"]
    Origin --> MergeMain["Merge a main"]
    E2EMain --> MergeMain
    ReviewMain --> MergeMain
    MergeMain --> PushMain["Push a main · calidad → punta_a_punta → publicar"]
    PushMain --> ProdApproval["Aprobación del entorno prod · Prevent self-review"]
    ProdApproval --> DeployProd["Despliegue por SHA en prod → humo"]
```

Los PR ejecutan las validaciones. La publicación de imágenes y el despliegue se disparan con el push a `dev` o `main` tras el merge. El rollback es un flujo manual independiente. [CI/CD](../.github/workflows/ci-cd.yml) · [Plantilla de PR](../.github/pull_request_template.md)

## Despliegue

```mermaid
flowchart TD
    Repo["GitHub · dev y main"] --> CI

    subgraph Actions["GitHub Actions"]
        direction TB
        CI["calidad · PostgreSQL aislado en el job"]
        E2E["punta_a_punta<br/>Compose temporal con db, API y web"]
        Publish["publicar · build con COMMIT_SHA y validación"]
        DevDeploy["desplegar · Environment dev"]
        ProdDeploy["desplegar · Environment prod con aprobación"]
        Smoke["humo · /health, HTTP 200<br/>y SHA de la web"]
        Rollback["rollback.yml · ejecución manual con un SHA existente"]
        CI --> E2E
        E2E -->|"solo push"| Publish
        Publish -->|"push a dev"| DevDeploy
        Publish -->|"push a main"| ProdDeploy
        Rollback -->|"aprueba prod y reutiliza las imágenes"| ProdDeploy
        DevDeploy --> Smoke
        ProdDeploy --> Smoke
    end

    Registry["GHCR · reservau-api y reservau-web<br/>Tags SHA y dev o prod"]
    Publish -->|"publica con GITHUB_TOKEN"| Registry
    Registry -.->|"comprueba que existen ambas imágenes"| Rollback

    subgraph Dev["Render Free · desarrollo"]
        direction TB
        WebDev["reservau-web-dev · Existing Image"]
        ApiDev["reservau-api-dev · Existing Image"]
        DbDev[("PostgreSQL dev<br/>Segunda cuenta de Render")]
        WebDev -->|"HTTP /v2/ · API_URL"| ApiDev
        ApiDev -->|"DATABASE_URL · External Database URL"| DbDev
    end

    subgraph Prod["Render Free · producción"]
        direction TB
        WebProd["reservau-web-prod · Existing Image"]
        ApiProd["reservau-api-prod · Existing Image"]
        DbProd[("PostgreSQL prod<br/>Cuenta principal de Render")]
        WebProd -->|"HTTP /v2/ · API_URL"| ApiProd
        ApiProd -->|"DATABASE_URL · Internal Database URL"| DbProd
    end

    DevDeploy -->|"deploy hooks con imgURL por SHA"| Dev
    ProdDeploy -->|"deploy hooks con imgURL por SHA"| Prod
    Registry -.->|"Render descarga ambas imágenes por SHA"| Dev
    Registry -.->|"Render descarga ambas imágenes por SHA"| Prod
```

| Ubicación | Configuración |
| --- | --- |
| GitHub Actions | `GITHUB_TOKEN` automático con `packages: write` en `publicar` y `packages: read` en el rollback. |
| GitHub Environments `dev` y `prod` | Secretos `RENDER_DEPLOY_HOOK_API` y `RENDER_DEPLOY_HOOK_WEB`. Variables `API_URL` y `WEB_URL` para humo. Cada entorno usa sus propios valores. |
| Servicios API en Render | `DATABASE_URL` de la base del entorno, `ENTORNO`, `PORT` y health check en `/health`. En producción se usa la Internal Database URL de la cuenta principal. En desarrollo se usa la External Database URL de la segunda cuenta. |
| Servicios web en Render | `API_URL` de la API del mismo entorno y `PORT`. |
| Credencial de registro en Render | Token con `read:packages` si las imágenes de GHCR son privadas. |
| Imágenes Docker | `COMMIT_SHA` se pasa al construir ambas imágenes. La API lo devuelve en `/health` y la web lo publica en `/app/static/version.txt`. |

El rollback comparte el límite de concurrencia de producción con el despliegue normal. Después de recuperar el SHA solicitado, humo verifica ambas versiones y la respuesta HTTP 200 de la web. Los runs de [desarrollo](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50554845048) y [producción](https://github.com/JuanDAT-3/ReservaU-Pset4/actions/runs/50562431881) registran un despliegue y humo exitosos en sus respectivos entornos. [CI/CD](../.github/workflows/ci-cd.yml) · [Rollback](../.github/workflows/rollback.yml) · [Compose](../compose.yaml)
