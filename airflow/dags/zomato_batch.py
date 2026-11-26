"""Daily Zomato batch pipeline.

reload_raw_data -> dbt_build_core -> enrich_reviews -> dbt_build_ai

1. COPY INTO the RAW tables from the S3 external stage (already-loaded files are skipped).
2. dbt build everything except models tagged `ai`.
3. Enrich new reviews with an LLM (sentiment / topic / key issue).
4. dbt build the `ai`-tagged models that depend on the enriched table.
"""
from datetime import datetime

from airflow import DAG
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.standard.operators.bash import BashOperator

DBT = "/opt/airflow/dbt_venv/bin/dbt"
DBT_PROJECT = "/opt/airflow/dbt/zomato"
DBT_ARGS = (
    f"--project-dir {DBT_PROJECT} --profiles-dir {DBT_PROJECT} "
    "--target-path /tmp/dbt_target --log-path /tmp/dbt_logs"
)
# profiles.yml reads the PEM key from SNOWFLAKE_PRIVATE_KEY; the container only carries the
# single-line base64 form (SNOWFLAKE_PRIVATE_KEY_B64), so decode it right before dbt runs.
DBT_ENV = 'export SNOWFLAKE_PRIVATE_KEY="$(printf %s "$SNOWFLAKE_PRIVATE_KEY_B64" | base64 -d)" && '

# Folder names must match the S3 prefixes / local raw/ layout (note: `restaurant`, singular).
COPY_RAW = [
    "USE WAREHOUSE ZOMATO_WH",
    "COPY INTO ZOMATO.RAW.restaurants FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/restaurant/  ON_ERROR='CONTINUE'",
    "COPY INTO ZOMATO.RAW.users       FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/users/        ON_ERROR='CONTINUE'",
    "COPY INTO ZOMATO.RAW.food        FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/food/         ON_ERROR='CONTINUE'",
    "COPY INTO ZOMATO.RAW.menu        FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/menu/         ON_ERROR='CONTINUE'",
    "COPY INTO ZOMATO.RAW.orders      FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/orders/",
    "COPY INTO ZOMATO.RAW.order_items FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/order_items/",
    "COPY INTO ZOMATO.RAW.reviews     FROM @ZOMATO.RAW.ZOMATO_RAW_STAGE/reviews/",
]

with DAG(
    dag_id="zomato_batch_dag-v01",
    start_date=datetime(2024, 6, 1),
    schedule="@daily",
    catchup=False,
    tags=["zomato", "batch", "dbt"],
    doc_md=__doc__,
) as dag:

    reload_raw_data = SQLExecuteQueryOperator(
        task_id="reload_raw_data",
        conn_id="snowflake_default",
        sql=COPY_RAW,
        split_statements=True,
        autocommit=True,
    )

    dbt_build_core = BashOperator(
        task_id="dbt_build_core",
        bash_command=f"{DBT_ENV}{DBT} build --exclude tag:ai {DBT_ARGS}",
    )

    enrich_reviews = BashOperator(
        task_id="enrich_reviews",
        bash_command="python /opt/airflow/ai/enrich_reviews.py",
    )

    dbt_build_ai = BashOperator(
        task_id="dbt_build_ai",
        bash_command=f"{DBT_ENV}{DBT} build --select tag:ai {DBT_ARGS}",
    )

    reload_raw_data >> dbt_build_core >> enrich_reviews >> dbt_build_ai
