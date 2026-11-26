# zomato (dbt project)

dbt models on Snowflake (`ZOMATO` database).

| Layer | Path | Materialization | Schema |
|---|---|---|---|
| Staging | `models/staging/` | view | `STAGING` |
| Marts | `models/marts/` | table | `MARTS` |

Models tagged `ai` (e.g. `mart_review_insights`) depend on `ZOMATO.AI.REVIEW_ENRICHED`, which is produced by `ai/enrich_reviews.py`, so the Airflow DAG builds them last.

## Run locally

Authentication is key-pair (see `infra/snowflake/06_key_pair_auth.sql`). `profiles.yml` reads
`SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and `SNOWFLAKE_PRIVATE_KEY` (the PEM text of the key).

```bash
set -a; source ../.env; set +a
export SNOWFLAKE_PRIVATE_KEY="$(printf %s "$SNOWFLAKE_PRIVATE_KEY_B64" | base64 -d)"

dbt build --exclude tag:ai --profiles-dir .
dbt build --select tag:ai   --profiles-dir .
```

Inside Docker, the DAG does the base64 decode for you.
