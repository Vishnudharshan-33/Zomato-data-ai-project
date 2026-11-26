import os
import re
import numpy as np
import pandas as pd
import streamlit as st
from snowflake_conn import connect
#from openai import OpenAI
from groq import Groq
import json
from dotenv import load_dotenv

load_dotenv()

MODEL= "openai/gpt-oss-120b"

FORBIDDEN_WORDS = ['drop', 'delete', 'truncate', 'alter', 'update', 'insert', 'create', 'replace']

EXAMPLE_QUESTIONS = [
    "Top 5 cities with the highest average rating",
    "Which cuisine has the most reviews?",
    "tell me about restaurants in New York with a rating above 4.5",
    "how many orders based on city"
]

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))

SCHEMA = """
Tables available (Snowflake). Use bare table names, no database or schema prefix.
 
FCT_ORDERS(order_id, order_date, customer_id, restaurant_id, city, cuisine,
           payment_method, order_status, is_delivered, sales_amount, discount,
           delivery_fee, gst, customer_rating, delivery_time_min)
DIM_RESTAURANTS(restaurant_id, restaurant_name, city, cuisine, rating, rating_count, cost_for_two)
DIM_CUSTOMER(customer_id, customer_name, age, age_segment, gender)
MART_DAILY_CITY_REVENUE(order_date, city, orders, delivered_orders, cancel_rate, gmv, aov)
MART_RESTAURANT_PERFORMANCE(restaurant_id, restaurant_name, city, cuisine,
                            orders, revenue, avg_customer_rating, avg_delivery_min)
MART_DELIVERY_SLA(city, order_hour, delivered_orders, p50, p90)

 
Note: gmv means delivered revenue. Prefer the MART_ tables when they fit the question.
"""


SYSTEM_PROMPT = f"""
You are a Snowflake SQL expert. Write ONE SELECT query that answers the question.
 
Rules:
- SELECT queries only, never modify data.
- Use bare table names (FCT_ORDERS, not ZOMATO.MARTS.FCT_ORDERS).
- Add a LIMIT of 100 or less, unless the question asks for a single total.
- Reply as JSON in this exact format: {{"sql": "your query here"}}
 
{SCHEMA}
"""

@st.cache_resource
def get_connection():
    """Get a Snowflake connection."""
    conn = connect(schema="MARTS", role="DBT_ROLE")

    return conn


def generate_sql(question):
    response = groq_client.chat.completions.create(
        model= MODEL,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question}
        ]
    )
    answer = response.choices[0].message.content
    sql = json.loads(answer)["sql"]

    sql = sql.replace("ZOMATO.MARTS.", "").replace("ZOMATO.", "")
    return sql.strip().rstrip(";")


def is_safe_sql(sql):
    """Check if the SQL query contains any forbidden words."""
    sql_lower = sql.lower()
    
    if not sql_lower.startswith("select") and not sql_lower.startswith("with"):
        return False
    
    if ";" in sql_lower:   # generate_sql() already strips the trailing ';'
        return False

    for word in FORBIDDEN_WORDS:
        if re.search(rf"\b{word}\b", sql_lower):   # whole words only, so columns like `created_at` pass
            return False
    return True


def run_query(sql):
    """Run a SQL query against Snowflake and return the results as a DataFrame."""

    conn = get_connection()
    cursor = conn.cursor()
    return cursor.execute(sql).fetch_pandas_all()

st.title("Zomato SQL Query Generator")
st.caption("Ask a question about the Zomato dataset and get the SQL query and results.")

with st.sidebar:
    st.header("Example Questions")
    for question in EXAMPLE_QUESTIONS:
        if st.button(question):
            st.session_state.question = question


question = st.text_input("Enter your question:", value=st.session_state.get("question", ""), placeholder="e.g., Top 5 cities with the highest average rating")


if question:
    sql = generate_sql(question)
    st.code(sql, language="sql")

    if not is_safe_sql(sql):
        st.error("The generated SQL query is not safe to execute.")

    else:
        try:
            df = run_query(sql)
            st.success(f"{len(df)} rows returned")
            st.dataframe(df, hide_index=True)

            if len(df.columns) == 2 and pd.api.types.is_numeric_dtype(df.iloc[:, 1]):
                st.bar_chart(df, x=df.columns[0], y=df.columns[1])

        except Exception as e:
            st.error(f"Error running query: {e}")
            