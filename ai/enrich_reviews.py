import os
import json
from snowflake_conn import connect
# --- OpenAI (disabled: no credits) ---
# from openai import OpenAI
# --- Groq ---
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

# MODEL= 'gpt-4o-mini'   # OpenAI (disabled)
MODEL = 'openai/gpt-oss-120b'   # Groq. Alternative: 'llama-3.3-70b-versatile'

SAMPLE_N = int(os.getenv("SAMPLE_N", "5"))
TOPICS= ["food quality", "delivery", "pricing", "service", "packaging", "other"]

# client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))   # OpenAI (disabled)
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

SYSTEM_PROMPT = f"""
You classify customer reviews for a food delivery app.

For the review you are given, return:
- sentiment_label: positive, negative, or neutral
- sentiment_score: a number between -1.0 and 1.0
- topic: one of {TOPICS}
- key_issue: a short phrase of 6 words or less that describes the main issue in the review, if any. If there is no issue, return null

Reply as JSON in this exact format:
{{
    "sentiment_label": "<sentiment_label>",
    "sentiment_score": <sentiment_score>,
    "topic": "<topic>",
    "key_issue": "<key_issue>"}}
"""


def get_connection():
    return connect()

def create_output_table(cursor):
    cursor.execute("CREATE SCHEMA IF NOT EXISTS ZOMATO.AI")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ZOMATO.AI.REVIEW_ENRICHED(
            REVIEW_ID STRING,
            SENTIMENT_LABEL STRING,
            SENTIMENT_SCORE FLOAT,
            TOPIC STRING,
            KEY_ISSUE STRING,
            ENRICHED_AT TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP
            )
        """)

def get_reviews_to_enrich(cursor):
    cursor.execute(f"""
        SELECT REVIEW_ID, COMMENT 
        FROM ZOMATO.RAW.REVIEWS
        WHERE REVIEW_ID NOT IN (SELECT REVIEW_ID FROM ZOMATO.AI.REVIEW_ENRICHED)
        LIMIT {SAMPLE_N}
    """)
    return cursor.fetchall()


def classify_review(comment):
    response = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        # response_format={"type": "json"},   # OpenAI version (invalid value)
        response_format={"type": "json_object"},   # Groq JSON mode
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": comment}
        ]
    )

    answer = response.choices[0].message.content
    return json.loads(answer)


def save_results(cursor, results):
    """Insert all the enriched rows into Snowflake in one go."""
    if not results:
        print("No enriched results to save.")
        return

    print(f"Saving {len(results)} enriched reviews to Snowflake...")

    cursor.executemany("""
        INSERT INTO ZOMATO.AI.REVIEW_ENRICHED (REVIEW_ID, SENTIMENT_LABEL, SENTIMENT_SCORE, TOPIC, KEY_ISSUE)
        VALUES (%s, %s, %s, %s, %s)
    """, results)


def main():
    conn = get_connection()
    cursor = conn.cursor()
    create_output_table(cursor)

    reviews = get_reviews_to_enrich(cursor)

    if len(reviews) == 0:
        print("No new reviews to enrich.")
        return

    print(f"Enriching {len(reviews)} reviews...")

    results = []
    for review_id, comment in reviews:
        print(f"Enriching review {review_id}...")
        try:
            labels = classify_review(comment)
            print(f"Enriched review {review_id}: {labels}")
            results.append((
                review_id,
                labels["sentiment_label"],
                labels["sentiment_score"],
                labels["topic"],
                labels["key_issue"]
            ))
        except Exception as e:
            print(f"Error enriching review {review_id}: {e}")

    save_results(cursor, results)
    print("Done enriching reviews.")
    conn.commit()
    cursor.close()
    conn.close()

if __name__ == "__main__":
    main()
