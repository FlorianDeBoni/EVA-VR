# Infrastructure

Local services for development (Langfuse v3: web, worker, Postgres, ClickHouse, Redis, MinIO).

## Setup

```bash
cp infrastructure/.env.infrastructure.template infrastructure/.env.infrastructure   # then adjust the values
task local:start     # Langfuse, database, backend and frontend; Langfuse UI at http://localhost:3000
task local:stop      # stop, keep data
```

All settings live in `.env.infrastructure` (git-ignored). The compose file at
`langfuse/docker-compose.yml` has no hard-coded values: a missing variable makes
`docker compose` fail with an explicit message. The defaults in the template are for
local development only, change every secret before exposing anything.
