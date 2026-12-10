<div align="center">
  <img src="logo_us.png" alt="Universidad de Sevilla" width="160">

# Asignaturas Hub

**Repositorio de asignaturas universitarias en formato JSON, con datasets versionados, API y principios de Open Science.**

Proyecto académico de la Universidad de Sevilla, construido sobre [uvlhub.io](https://www.uvlhub.io/) (DiversoLab).

</div>

---

## ¿Qué es?

Asignaturas Hub es una aplicación web Flask que permite **subir, validar, publicar y descargar datasets de asignaturas**. Cada asignatura se describe en un fichero JSON (código, nombre, curso, duración, créditos, tipo de formación, departamento, profesorado y URL de la ficha) y se valida antes de guardarse.

Reutiliza la base de uvlhub.io (datasets, autenticación, perfiles, integración con Zenodo) y añade la feature `asignatura` como un nuevo tipo de dataset.

## Funcionalidades

- **Asignaturas**: subida de ficheros JSON con validación de campos, edición, descarga y publicación de datasets.
- **Datasets**: abstracción base (`BaseDataset`) con subtipos, metadatos, autores, métricas y registros de descargas y visualizaciones.
- **Autenticación**: registro, login, sesiones de usuario y límite de intentos (rate limiting) en el login.
- **API keys**: gestión desde el perfil (`/profile/api-keys`) con límites de uso por clave.
- **Exploración**: búsqueda de datasets.
- **Integración con Zenodo** (con `fakenodo` para desarrollo) y **flamapy**.
- **Despliegue continuo** mediante webhook.

## Stack

Python 3.13 · Flask · SQLAlchemy + Alembic · MariaDB · Docker Compose · Selenium · Pytest · Locust · Nginx

## Estructura

```
app/features/    Features modulares (auth, asignatura, dataset, api_keys, ...)
rosemary/        CLI de desarrollo del proyecto
docker/          Compose y Dockerfiles de desarrollo y producción
migrations/      Migraciones de base de datos
tests/           Configuración común de tests
.github/         Workflows de CI/CD
```

Cada feature contiene sus modelos, repositorios, servicios, rutas, plantillas y tests (`unit`, `integration`, `selenium`, `locust`).

## Puesta en marcha (desarrollo)

```bash
cp .env.docker.example .env
docker compose -f docker/docker-compose.dev.yml up --build
```

La aplicación queda disponible en `http://localhost`.

## CLI `rosemary`

```bash
rosemary --help        # lista de comandos
rosemary db:seed       # datos de ejemplo
rosemary db:reset      # reinicia la base de datos
rosemary test          # ejecuta los tests
rosemary coverage      # cobertura
rosemary linter        # black, flake8, isort
```

## Despliegue

- **El entorno de producción (main):** https://asignaturas-hub.leonmartin.cc
- **El entorno de staging (trunk):** https://asignaturas-hub-staging.leonmartin.cc

## Documentación

La documentación de la plataforma base está en [docs.uvlhub.io](https://docs.uvlhub.io/).
