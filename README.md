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
- **Despliegue continuo** en Sylve con GitHub Actions, Docker Compose y Cloudflare Tunnel.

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

## Despliegue en Sylve

### Infraestructura y enrutamiento

Producción y staging comparten una VM Ubuntu en Sylve. Cada entorno tiene su
propio proyecto Docker Compose, red privada y credenciales. Gunicorn sirve la
aplicación Flask, que conecta con MariaDB y Elasticsearch mediante el DNS
interno de Docker.

```mermaid
flowchart LR
    Browser["Navegador"] -->|"HTTPS"| Edge["Cloudflare"]
    Edge -->|"Cloudflare Tunnel"| Tunnel
    subgraph VM["VM Ubuntu en Sylve"]
        Tunnel["cloudflared"]
        subgraph Prod["Producción"]
            ProdWeb["Gunicorn + Flask"]
            ProdWeb --> ProdDB["MariaDB"]
            ProdWeb -.-> ProdSearch["Elasticsearch"]
        end
        subgraph Stage["Staging"]
            StageWeb["Gunicorn + Flask"]
            StageWeb --> StageDB["MariaDB"]
            StageWeb -.-> StageSearch["Elasticsearch"]
        end
        Tunnel -->|"HTTP por loopback"| ProdWeb
        Tunnel -->|"HTTP por loopback"| StageWeb
    end
```

| Entorno | URL pública | Origen de Cloudflare en la VM | Referencia que selecciona Sylve |
| --- | --- | --- | --- |
| Producción | [asignaturas-hub.leonmartin.cc](https://asignaturas-hub.leonmartin.cc/) | `http://127.0.0.1:8080` | Última release estable publicada en GitHub con un tag en el historial de `main` |
| Staging | [asignaturas-hub-staging.leonmartin.cc](https://asignaturas-hub-staging.leonmartin.cc/) | `http://127.0.0.1:8081` | Último commit de `trunk` cuando pasan sus **Integration Tests** |

Cloudflare gestiona el DNS público y termina TLS. `cloudflared` establece el
túnel desde la VM con una conexión saliente y envía cada nombre de host a su
origen local. Los dos puertos web escuchan únicamente en loopback. MariaDB y
Elasticsearch se alcanzan desde la red Docker de su entorno.

La interfaz de la VM está conectada a un conmutador virtual sin puerto físico.
El cortafuegos de Sylve bloquea conexiones entrantes y el acceso de la VM al
host y a las redes privadas. El tráfico autorizado hacia Internet sale por
NAT. La administración de la VM se realiza mediante la consola de Sylve.

### CI/CD y despliegue

Dos temporizadores de systemd consultan GitHub cada tres minutos.

1. El actualizador descarga el código de la revisión seleccionada y combina
   [el manifiesto Compose del repositorio](docker/docker-compose.prod.yml) con
   la configuración de la VM. El repositorio declara los servicios, las
   comprobaciones de salud y los volúmenes del proyecto. La VM controla la
   entrada de tráfico, los puertos del host y los secretos.
2. Sylve valida el Compose resultante y construye la imagen de Flask con el
   [Dockerfile de producción](docker/images/Dockerfile.prod).
3. Antes de actualizar una instancia existente, guarda una copia de MariaDB.
   El servicio de migración aplica Alembic antes del arranque de la web. El
   actualizador registra la revisión activa cuando el stack supera sus
   comprobaciones de salud.

### Datos y operación

Cada entorno conserva sus propios volúmenes de MariaDB y Elasticsearch y su
propio directorio de ficheros subidos. Los secretos se suministran desde la
configuración protegida de la VM. Elasticsearch usa una contraseña de
inicialización para el nodo. Si se activa la búsqueda con Elasticsearch, la
aplicación se autentica con una clave de API independiente y limitada al
índice de su entorno.

Explore usa MariaDB mientras Elasticsearch está indisponible o el índice está
pendiente de reconstruir. Ejecutar `rosemary search:reindex` en el contenedor
`web` reconstruye el índice a partir de la base de datos y los ficheros de ese
entorno.

Si un despliegue falla, el actualizador intenta recuperar el stack anterior.
Si el esquema ya cambió, recuperar la base de datos requiere restaurar
explícitamente la copia previa.

Desde la consola de la VM se pueden consultar los temporizadores y sus
registros y comprobar ambos orígenes.

```bash
systemctl list-timers 'asignaturas*-update.timer'
sudo journalctl -u asignaturas-update.service -n 50
sudo journalctl -u asignaturas-staging-update.service -n 50
curl -fsS -o /dev/null http://127.0.0.1:8080/
curl -fsS -o /dev/null http://127.0.0.1:8081/
```

## Documentación

La documentación de la plataforma base está en [docs.uvlhub.io](https://docs.uvlhub.io/).
