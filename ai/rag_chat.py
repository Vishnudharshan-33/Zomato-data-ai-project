import os
import numpy as np
import pandas as pd
import streamlit as st
from snowflake_conn import connect
# --- OpenAI (disabled) ---
# from openai import OpenAI
# --- Groq (chat) + Cohere (embeddings) ---
from groq import Groq
import cohere
from dotenv import load_dotenv

load_dotenv()

# EMDBEDDING_MODEL = 'text-embedding-3-small'   # OpenAI (disabled)
# CHAT_MODEL = 'gpt-4o-mini'                     # OpenAI (disabled)
EMDBEDDING_MODEL = 'embed-english-v3.0'          # Cohere (1024-dim)
CHAT_MODEL = 'openai/gpt-oss-120b'           # Groq. Faster/cheaper: 'llama-3.1-8b-instant'
NO_REVIEWS = 500
TOP_K = 5
CACHE_FILE = "review_embeddings_cohere_cache.parquet"

# client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))   # OpenAI (disabled)
groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))
co = cohere.ClientV2(api_key=os.getenv("COHERE_API_KEY"))


def embed(texts, input_type="search_document"):
    """Embed a list of texts with Cohere. Use input_type='search_query' for questions."""
    texts = [str(t) for t in texts]
    vectors = []
    for i in range(0, len(texts), 96):   # Cohere allows max 96 texts per call
        batch = texts[i:i + 96]
        resp = co.embed(
            texts=batch,
            model=EMDBEDDING_MODEL,
            input_type=input_type,
            embedding_types=["float"],
        )
        vectors.extend(resp.embeddings.float_)
    return vectors

# --- OpenAI version of embed (disabled) ---
# def embed(texts):
#     resp = client.embeddings.create(model=EMDBEDDING_MODEL, input=texts)
#     return [d.embedding for d in resp.data]

def get_reviews_from_snowflake():
    conn = connect()

    query = f"""
        SELECT REVIEW_ID, CITY, RATING, COMMENT
        FROM ZOMATO.STAGING.STG_REVIEWS
        SAMPLE ({NO_REVIEWS} ROWS)
        """

    df = conn.cursor().execute(query).fetch_pandas_all()
    conn.close()

    df.columns = [col.lower() for col in df.columns]
    return df

@st.cache_data
def load_reviews():
    if os.path.exists(CACHE_FILE):
        return pd.read_parquet(CACHE_FILE)

    df = get_reviews_from_snowflake()
    df['embedding'] = embed(df['comment'].tolist())
    df.to_parquet(CACHE_FILE, index=False)
    return df

st.title("Food Delivery Reviews - RAG Chat")
st.caption("This app demonstrates a Retrieval-Augmented Generation (RAG) approach to analyze food delivery reviews.")

def cosine_similarity(vec1, vec2):
    return np.dot(vec1, vec2) / (np.linalg.norm(vec1) * np.linalg.norm(vec2))


def find_similar_reviews(question, df):
    question_vector =  embed([question], input_type="search_query")[0]

    scores=[]
    for review_vector in df['embedding']:
        scores.append(cosine_similarity(question_vector, review_vector))

    df = df.copy()
    df['score'] = scores
    return df.nlargest(TOP_K, 'score')


def ask_llm(question, top_reviews):
    context = ""

    for _, row in top_reviews.iterrows():
        context += f"Review ID: {row['review_id']}\n"
        context += f"City: {row['city']}\n"
        context += f"Rating: {row['rating']}\n"
        context += f"Comment: {row['comment']}\n\n"

    system_prompt = f"""
You are a helpful assistant that analyzes food delivery reviews.
You are given a question and a set of relevant reviews. Use the reviews to answer the question. If the reviews do not contain enough information to answer the question, say "I don't know".
"""
    user_prompt = f"""Question: {question}\n\n Relevant Reviews:\n{context}\n\nAnswer the question based on the reviews above."""

    # response = client.chat.completions.create(   # OpenAI (disabled)
    response = groq_client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
    )
    return response.choices[0].message.content

reviews_df = load_reviews()

question = st.text_input("Ask a question about the reviews:", placeholder="e.g., What are the common complaints about delivery time?")

if question:
    top_reviews = find_similar_reviews(question, reviews_df)
    answer = ask_llm(question, top_reviews)

    st.subheader("Answer:")
    st.write(answer)

    with st.expander("Relevant Reviews"):
        for _, row in top_reviews.iterrows():
            st.write(f"**Review ID:** {row['review_id']}")
            st.write(f"**City:** {row['city']}")
            st.write(f"**Rating:** {row['rating']}")
            st.write(f"**Comment:** {row['comment']}")
            st.write("---")
