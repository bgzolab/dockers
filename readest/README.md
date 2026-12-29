# Readest

Self-hosted Readest web reader and sync backend, based on
`readest/readest/docker` (compose + SQL init/migration scripts copied from upstream).
Currently stopped and its database/data were removed; the stack definition is kept locally.

## Endpoints

| Port | Service |
| ---- | ------- |
| 8032 | Readest web app (via `readest-proxy` nginx): http://192.168.31.20:8032 |
| 8033 | Supabase Kong API gateway (`/auth/v1`, `/rest/v1`) |
| 8034 | S3 API (browser presigned URLs) |
| 8035 | S3 console |

## Data

- Runtime data lives in `./data` (gitignored, bind-mounted as `./data/db-data`,
  `./data/minio-data`). `db-config` stays a named volume because bind-mounting
  that path hides the image's `supautils.conf`/WAL config; Docker populates the
  empty named volume from the image on first use.
- `/mnt/backup/book-library` is not mounted here: the web client cannot scan a
  server folder. Readest imports books from an OPDS catalog or via the
  desktop/mobile app's folder import. `READEST_READEST_TRUSTED_PRIVATE_HOSTS`
  already allows the LAN host so the OPDS proxy can reach local catalog
  services (e.g. calibre-web on `:8031`, koodo-reader on `:8030`).

## Maintenance

Run from the repo root with the shared env file:

```shell
docker compose -f readest/compose.yaml --env-file .env config -q
docker compose -f readest/compose.yaml --env-file .env logs -f
docker compose -f readest/compose.yaml --env-file .env up -d
```

Upgrade: copy the latest upstream `docker/volumes` into this directory, then:

```shell
docker compose -f readest/compose.yaml --env-file .env pull
docker compose -f readest/compose.yaml --env-file .env up -d --wait db
docker compose -f readest/compose.yaml --env-file .env exec db /docker-entrypoint-initdb.d/zz-readest-migrations.sh
docker compose -f readest/compose.yaml --env-file .env up -d
```

Upstream references the now-removed `quay.io/minio/{minio,mc}` images. This
stack pins the maintained API-compatible community fork
`docker.io/pgsty/silo` and `docker.io/pgsty/mc` instead.

The `nginx` service on port 8032 proxies the client and injects
`<script src="/runtime-config.js"></script>` synchronously before Next.js
chunks. Without it WebKit/Safari can load the app modules before the runtime
config runs, binding supabase/API endpoints to the default Readest Cloud
instead of this self-hosted stack.

First-boot note: the `034_gift_cards.sql` hook can fail before GoTrue adds
`auth.users.email_confirmed_at`. If the first `up` leaves migrations incomplete,
run the `exec db .../zz-readest-migrations.sh` command above once after the stack
is healthy; it is idempotent and finishes 034-040.
