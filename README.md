<img src="app/static/img/icons/asignaturas-hub.png" alt="Asignaturas Hub logo" width="72">

# Asignaturas Hub

Asignaturas Hub is a University of Seville project for discovering, publishing, and downloading university subject datasets in JSON and feature models in UVL. It integrates with Zenodo for publishing and FlamaPy for UVL analysis.

Project links · [GitHub repository](https://github.com/GustavoD1/asignaturas-hub) · [Production](https://asignaturas-hub.leonmartin.cc) · [Staging](https://asignaturas-hub-staging.leonmartin.cc)

## Upstream attribution

Asignaturas Hub is built on UVLHub, developed by DiversoLab. See the [upstream repository](https://github.com/diverso-lab/uvlhub), [UVLHub documentation](https://docs.uvlhub.io/), and [UVLHub publication](https://doi.org/10.1016/j.jss.2024.112150).

## Restore existing Zenodo links after upgrading

After applying the database migrations and before serving traffic, prepare a
CSV with the header `dataset_id,deposition_id,backend`. Verify each row against
its original deposit and saved DOI. The supported backends are `production`,
`sandbox`, and `fakenodo`.

Run the import once against the upgraded database using the deployment's
application environment.

```sh
flask zenodo:restore-origins /path/to/verified-origins.csv --verified
```

If validation fails, correct the CSV and rerun the import. The entire batch is
rolled back on validation errors. The application stores the verified origins
in the database for future restarts.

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
The Elasticsearch service uses `ELASTICSEARCH_PASSWORD` for bootstrap and its
health check. Give the app a separate `ELASTICSEARCH_API_KEY` for each environment
through its deployment secrets. Scope the key to `explore-datasets` with
`create_index`, `view_index_metadata`, `read`, `index`, `delete`, and
`maintenance` privileges. Set the key in the Compose environment used to
launch the stack.

Run `rosemary search:reindex` from the web container after migrating the
database and enabling Elasticsearch. For a Compose deployment, use the same
Compose files, project, and environment as the running stack, then run
`docker compose exec web rosemary search:reindex`. The command needs that
environment’s database, Elasticsearch instance, and stored uploads.

Explore uses SQL until the first rebuild succeeds, while a rebuild runs, or
when Elasticsearch is unavailable. If an index write fails after the dataset
commits, restoring the engine keeps SQL active until a maintainer completes a
rebuild. Rebuilds can be repeated to remove stale entries. If a rebuild fails
or a dataset changes during the rebuild, check the reported error and rerun
the command. Run the command after importing data directly into the database
or seeding demo data.

Sylve uses separate Compose project names for staging and production so each
has its own network and `elasticsearch_data` volume. Preserve those project
names to retain each environment's data across releases.

Set `vm.max_map_count=1048576` on the Linux Docker host (inside Docker Desktop's
Linux VM if applicable) before starting a Compose stack. Vagrant sets it in
the guest. Docker gives each node a 1 GiB container memory limit and lets
Elasticsearch choose the initial and maximum heap from that limit and the
node roles. Both heap values were 372 MiB in a Docker test of Elasticsearch
9.3.8 with this limit. Memory outside the heap is available for JVM overhead
and the filesystem cache. Check the effective heap on a running node with
`GET /_nodes/_local/jvm?filter_path=nodes.*.jvm.mem.heap_init_in_bytes,nodes.*.jvm.mem.heap_max_in_bytes`
or the heap-size line in the Elasticsearch startup logs. Elastic recommends
[automatic sizing for production](https://www.elastic.co/docs/reference/elasticsearch/jvm-settings).
Budget 1–2 GiB of RAM per node depending on workload, in addition to the
application, databases, and OS. Before rolling
out to production on a shared host, check available RAM and free disk with
both application stacks running. After starting staging, check memory and
disk again with its node under representative load before adding the
production node. See [Elastic's Docker host requirements](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod).
