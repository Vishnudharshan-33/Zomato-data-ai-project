# Zomato Data + AI Platform

An end-to-end batch data platform for a Zomato-style food delivery dataset (~10M orders, ~23M order items), with an AI layer on top.

**S3 → Snowflake → dbt → Airflow → LLM enrichment → RAG chat & text-to-SQL**

[![Build & publish Airflow image](https://github.com/Vishnudharshan-33/Zomato-data-ai-project/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/Vishnudharshan-33/Zomato-data-ai-project/actions/workflows/docker-publish.yml)

---

## 📦 Dataset

**Download the source CSVs here:** [Google Drive: Zomato dataset](https://drive.google.com/drive/folders/1FEnGWMHhHzzTUCZOw1-YnH2v3DMuM-rs)

| Folder | File | Size / rows |
|---|---|---|
| `restaurant/` | `restaurant.csv` | restaurants |
| `users/` | `users.csv` | customers |
| `food/` | `food.csv` | food items |
| `menu/` | `menu.csv` | restaurant menus |
| `orders/` | `orders.csv` | ~10M rows, ~1.2 GB |
| `order_items/` | `order_items.csv` | ~23M rows, ~0.9 GB |
| `reviews/` | `reviews.csv` | customer reviews |

The full set is ~2.2 GB, too large for GitHub. Keep the folder names exactly as above (note: `restaurant`, singular). They become the S3 prefixes and the `raw/` layout. Details are in [`raw/README.md`](raw/README.md).

---

## 🏗️ Architecture

```mermaid
flowchart LR
    A[CSVs in S3<br/>raw/&lt;table&gt;/] -->|COPY INTO| B[(Snowflake RAW<br/>7 tables)]
    B -->|dbt| C[STAGING<br/>views]
    C -->|dbt| D[MARTS<br/>tables]
    B -->|reviews| E[Groq LLM<br/>enrich_reviews.py]
    E --> F[(AI.REVIEW_ENRICHED)]
    F -->|dbt| G[mart_review_insights]
    D --> H[Streamlit: text-to-SQL]
    C --> I[Streamlit: RAG chat<br/>Cohere embeddings + Groq]
```

**Airflow DAG** `zomato_batch_dag-v01` (daily):

```
reload_raw_data → dbt_build_core → enrich_reviews → dbt_build_ai
```

| Task | What it does |
|---|---|
| `reload_raw_data` | `COPY INTO` the 7 RAW tables from the S3 external stage (already-loaded files are skipped) |
| `dbt_build_core` | `dbt build --exclude tag:ai` (staging views and marts tables, with tests) |
| `enrich_reviews` | Groq LLM adds sentiment, topic and key issue to new reviews |
| `dbt_build_ai` | `dbt build --select tag:ai` (models that depend on the enriched table) |

### dbt models

| Layer | Models |
|---|---|
| **Staging** (views) | `stg_orders`, `stg_order_items`, `stg_restaurants`, `stg_users`, `stg_food`, `stg_menu`, `stg_reviews` |
| **Dimensions / facts** (tables) | `dim_customer`, `dim_restaurants`, `dim_food`, `dim_date`, `fct_orders`, `fact_order_items` |
| **Marts** (tables) | `mart_daily_city_revenue`, `mart_restaurant_performance`, `mart_delivery_sla`, `mart_review_insights` (AI) |

---

## 🧰 Tech stack

Snowflake · AWS S3 + IAM · dbt (dbt-snowflake) · Apache Airflow 3 · Docker Compose · Groq (`openai/gpt-oss-120b`) · Cohere (`embed-english-v3.0`) · Streamlit · Python 3.14 + [uv](https://docs.astral.sh/uv/) · GitHub Actions + GHCR

---

## 📁 Repo layout

| Path | What's in it |
|---|---|
| `airflow/` | `Dockerfile` and the DAG (`dags/zomato_batch.py`) |
| `zomato/` | dbt project (`models/staging`, `models/marts`, `profiles.yml`) |
| `ai/` | `enrich_reviews.py` (LLM enrichment), `rag_chat.py` (RAG app), `text_to_sql.py` (text-to-SQL app), `snowflake_conn.py` (shared connection helper) |
| `infra/snowflake/` | Numbered setup SQL: `01_setup` → `05_copy_into`; `06_key_pair_auth` sets up key-pair login |
| `infra/aws/iam/` | S3 read policy, pipeline permissions policy, trust-policy template |
| `scripts/check_connections.py` | One-command health check for every external connection |
| `raw/` | Local copy of the source CSVs (**not in git**) |
| `docs/` | Curriculum deck |
| `docker-compose.yml` | Airflow (api-server, scheduler, dag-processor) + Postgres |
| `.github/workflows/` | CI that builds and publishes the Airflow image to GHCR |

---

## 🚀 Setup (from scratch)

### Prerequisites
- Python 3.14+ and [uv](https://docs.astral.sh/uv/)
- Docker + Docker Compose
- A Snowflake account, an AWS account (S3 + IAM), a [Groq](https://console.groq.com) API key and a [Cohere](https://dashboard.cohere.com) API key

### 1. Clone and install
```bash
git clone https://github.com/Vishnudharshan-33/Zomato-data-ai-project.git
cd Zomato-data-ai-project
uv sync
```

### 2. Get the data into S3
1. Download the CSVs from the [dataset link](#-dataset).
2. Create an S3 bucket and upload each file to `raw/<folder>/` (layout in [`raw/README.md`](raw/README.md)).
3. Create the IAM role using `infra/aws/iam/s3-read-policy.json` and the trust-policy template.

### 3. Set up Snowflake
In a Snowsight worksheet, run `infra/snowflake/01_setup.sql` through `05_copy_into.sql` in order. Replace the `<YOUR_BUCKET>` and `<AWS_ACCOUNT_ID>` placeholders first.

### 4. Key-pair authentication
Follow `infra/snowflake/06_key_pair_auth.sql`, then store the key as a single-line base64 string:
```bash
base64 -w0 ~/.snowflake/snowflake_key.p8
```

### 5. Configure `.env`
```bash
cp .env.example .env
```
Fill in the credentials. Variables are documented in `.env.example`. Make sure the file uses **LF** line endings (see [Troubleshooting](#-troubleshooting)).

| Variable | Purpose |
|---|---|
| `SNOWFLAKE_ACCOUNT` | `ORG-ACCOUNT` only, with no `https://` or `.snowflakecomputing.com` |
| `SNOWFLAKE_USER` | Snowflake user with the public key registered |
| `SNOWFLAKE_PRIVATE_KEY_B64` | Single-line base64 of the unencrypted PKCS#8 PEM key |
| `SNOWFLAKE_WAREHOUSE` / `DATABASE` / `SCHEMA` | Defaults: `ZOMATO_WH` / `ZOMATO` / `STAGING` |
| `GROQ_API_KEY`, `COHERE_API_KEY` | LLM and embeddings |
| `AIRFLOW_JWT_SECRET`, `AIRFLOW_ADMIN_PASSWORD` | Airflow secrets and UI login |
| `SAMPLE_N` | Reviews enriched per run (default `5`) |
| `AIRFLOW_PORT` | Optional host port for the Airflow UI (default `8080`) |

> Never commit `.env` or any `*.p8` / `*.pem` key. They are in `.gitignore`.

### 6. Verify every connection
```bash
uv run python scripts/check_connections.py
```
All checks (env vars, Snowflake key and login, RAW tables and stage, Groq, Cohere, dbt, Docker) should show `PASS`.

---

## ▶️ Run the pipeline

### Step by step (recommended the first time)

Run from the repo root. dbt reads the key from `SNOWFLAKE_PRIVATE_KEY`:

```bash
set -a; source .env; set +a
export SNOWFLAKE_PRIVATE_KEY="$(printf %s "$SNOWFLAKE_PRIVATE_KEY_B64" | base64 -d)"

# 0. confirm dbt can connect
uv run dbt debug --project-dir zomato --profiles-dir zomato
```

```sql
-- 1. Load raw data (Snowsight): COPY INTO the 7 RAW tables (see 05_copy_into.sql / the DAG)
USE WAREHOUSE ZOMATO_WH;
SELECT COUNT(*) FROM ZOMATO.RAW.orders;
```

```bash
# 2. dbt core build (staging + marts)
uv run dbt build --exclude tag:ai --project-dir zomato --profiles-dir zomato

# 3. LLM enrichment (set SAMPLE_N in .env to process more per run)
uv run python ai/enrich_reviews.py

# 4. dbt AI models
uv run dbt build --select tag:ai --project-dir zomato --profiles-dir zomato
```

### With Airflow (Docker)
```bash
docker compose up -d        # UI: http://localhost:8080 (or $AIRFLOW_PORT), login admin / $AIRFLOW_ADMIN_PASSWORD
```
Unpause and trigger `zomato_batch_dag-v01` in the UI, or test one task at a time:
```bash
docker compose exec scheduler airflow tasks test zomato_batch_dag-v01 reload_raw_data 2026-01-01
docker compose exec scheduler airflow dags trigger zomato_batch_dag-v01
```

The image bundles the DAG, the dbt project and the `ai/` scripts. Credentials are **never** baked in; they come from `.env` at runtime. To use the prebuilt image instead of building locally:
```bash
docker compose pull
```
To build locally: `docker compose build`. To edit code without rebuilding, uncomment the three dev volume lines in `docker-compose.yml`.

### AI apps
```bash
uv run streamlit run ai/rag_chat.py       # RAG chat over reviews (Cohere embeddings + Groq)
uv run streamlit run ai/text_to_sql.py    # natural language → SQL over the marts
```
- **RAG chat** embeds a sample of reviews (cached in a local `.parquet` file), retrieves the most similar ones for a question and answers from them.
- **Text-to-SQL** generates a single `SELECT`, blocks anything unsafe (non-SELECT statements, `;` and DDL/DML keywords) and runs it as `DBT_ROLE`.

---

## 🛠️ Troubleshooting

| Symptom | Fix |
|---|---|
| Snowflake login fails with `400 Bad Request, body length 0` while a direct key login works | `.env` has stray whitespace or Windows (CRLF) line endings. Run `sed -i 's/\r$//' .env`. `ai/snowflake_conn.py` also strips values. |
| dbt error: `Deprecated test arguments` | Newer dbt needs generic-test settings under `arguments:` and the `data_tests:` key (already applied in `_marts.yml`). |
| `UserWarning: Unknown parameter 'reuse_connections'` | Harmless connector warning, not an error. |
| `Bind for 0.0.0.0:8080 failed: port is already allocated` | Set `AIRFLOW_PORT=8081` in `.env` and run `docker compose up -d` again. |
| Airflow tasks use old code | The image is stale. Run `docker compose build`, or mount the code volumes. |
| `dbt` command behaves differently from Airflow | Use `uv run dbt ...` so you run the project's pinned dbt, not a global install. |

---

## 🔄 CI/CD

Pushing to `main` with changes under `airflow/`, `zomato/` or `ai/` triggers `.github/workflows/docker-publish.yml`. It builds the Airflow image and publishes it to GHCR as `ghcr.io/vishnudharshan-33/zomato-data-ai-project-airflow` with `latest` and commit-SHA tags.

---

## 🔐 Security notes

- Snowflake uses key-pair auth (no password). dbt reads `SNOWFLAKE_PRIVATE_KEY`; Airflow and the `ai/` scripts read `SNOWFLAKE_PRIVATE_KEY_B64`.
- Secrets and data files are excluded via `.gitignore`: `.env*`, `*.p8`, `*.pem`, `*.key`, `raw/**/*.csv`, `*.parquet`, logs.
- Keep a backup of your `.env` and private key in a password manager. They are not in the repo.

---

## 📄 License

Add a license of your choice (for example MIT) as `LICENSE`.
