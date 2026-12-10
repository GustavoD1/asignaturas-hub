<div style="text-align: center;">
  <img src="https://www.uvlhub.io/static/img/logos/logo-light.svg" alt="Logo">
</div>

# uvlhub.io

Repository of feature models in UVL format integrated with Zenodo and flamapy following Open Science principles - Developed by DiversoLab

## Official documentation

You can consult the official documentation of the project at [docs.uvlhub.io](https://docs.uvlhub.io/)

## Elasticsearch deployment

Docker and Vagrant provision Elasticsearch 9.3.8, compatible with the Python
client pinned in `requirements.txt`. Set `ELASTICSEARCH_URL` to override the
endpoint. Explore continues to use MariaDB and can run while Elasticsearch is
stopped. This setup creates the service and its storage.

- **Docker development.** Use the usual `docker/docker-compose.dev.yml` stack.
  The application endpoint defaults to `http://elasticsearch:9200` on the
  Compose network. The node requires no credentials and publishes no host port.
  Check its status with
  `docker compose -f docker/docker-compose.dev.yml exec elasticsearch curl -fsS http://localhost:9200/_cluster/health`.
- **Vagrant.** Run `vagrant up --provision` from `vagrant/`. The guest installs
  Elasticsearch as a system service with a 512 MiB JVM heap and a 3 GiB VM.
  Check it from `vagrant ssh` with
  `curl -fsS http://127.0.0.1:9200/_cluster/health`. The app uses that loopback
  endpoint and the port stays inside the guest.
- **Production and staging.** Use the repository's `docker/docker-compose.prod.yml`
  or either of its standalone proxy variants, `docker-compose.prod.ssl.yml` and
  `docker-compose.prod.webhook.yml`. For standalone Compose, run from the
  repository root with `--env-file .env --env-file /path/to/elasticsearch.env`.
  Keep `elasticsearch.env` outside the checkout with owner-only permissions.
  Compose uses it to set the bootstrap password only on the Elasticsearch
  service. Sylve supplies the password through its protected deployment
  configuration. Set a different `ELASTICSEARCH_PASSWORD` per environment
  using `openssl rand -hex 32`. With an existing data volume, rotate the
  password in Elasticsearch and update the deployment configuration together.

The production node authenticates its health check over HTTP on the private
Compose network. Keep port 9200 out of host port mappings and proxy routes.
Sylve uses separate Compose project names for staging and production so each
has its own network and `elasticsearch_data` volume. Preserve those project
names to retain each environment's data across releases.

Set `vm.max_map_count=1048576` on the Linux Docker host (inside Docker Desktop's
Linux VM if applicable) before starting a Compose stack. Vagrant sets it in
the guest. Docker nodes start with a 1 GiB memory limit and Elasticsearch
sizes the heap automatically. Budget 1–2 GiB of RAM per node depending on
workload, in addition to the application, databases, and OS. Before rolling
out to production on a shared host, check available RAM and free disk with
both application stacks running. After starting staging, check memory and
disk again with its node under representative load before adding the
production node. See [Elastic's Docker host requirements](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod).
