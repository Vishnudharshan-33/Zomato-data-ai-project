# Zomato batch pipeline: Airflow 3 + Snowflake provider + dbt + Groq/Cohere AI task.
# Build from the REPO ROOT:  docker build -f airflow/Dockerfile -t zomatoai-project-airflow .
FROM apache/airflow:3.0.3

# Providers: snowflake (COPY task), fab (username/password login), groq + cohere (AI task).
# python-dotenv is needed because the ai/ scripts call load_dotenv().
RUN pip install --no-cache-dir \
      apache-airflow-providers-snowflake \
      apache-airflow-providers-fab \
      groq \
      cohere \
      python-dotenv

# dbt in its own venv so it never clashes with Airflow's deps.
# Versions are pinned to match uv.lock (an unpinned install pulls a dbt-core beta).
# The DAG calls /opt/airflow/dbt_venv/bin/dbt
RUN python -m venv /opt/airflow/dbt_venv && \
    /opt/airflow/dbt_venv/bin/pip install --no-cache-dir "dbt-core==1.12.7" "dbt-snowflake==1.12.5"

# Bake the project code into the image so it runs anywhere with just `docker pull`.
# (.dockerignore keeps .env, raw data, logs and dbt target/ out of the image.)
COPY --chown=airflow:root airflow/dags /opt/airflow/dags
COPY --chown=airflow:root zomato        /opt/airflow/dbt/zomato
COPY --chown=airflow:root ai            /opt/airflow/ai
