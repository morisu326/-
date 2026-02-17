# rag.py（検索専用）
from typing import List
import chromadb
from openai import OpenAI

# =========================
# 設定（同じでOK）
# =========================
DB_DIR = "./chroma_msd"
COLLECTION_NAME = "msd_ja"
EMBED_MODEL = "text-embedding-3-small"

client = OpenAI()

# =========================
# ChromaDB ロード（重要）
# =========================
chroma_client = chromadb.Client(
    chromadb.config.Settings(
        persist_directory=DB_DIR
    )
)

collection = chroma_client.get_or_create_collection(
    name=COLLECTION_NAME
)

# =========================
# embedding（クエリ用のみ）
# =========================
def embed_query(text: str) -> List[float]:
    response = client.embeddings.create(
        model=EMBED_MODEL,
        input=text
    )
    return response.data[0].embedding

# =========================
# 検索
# =========================
def retrieve(query: str, k=3) -> List[str]:
    query_emb = embed_query(query)

    results = collection.query(
        query_embeddings=[query_emb],
        n_results=k
    )

    return results["documents"][0]

# =========================
# 回答生成
# =========================
def generate_answer(question: str, contexts: List[str]) -> str:
    context_text = "\n\n".join(contexts)

    prompt = f"""
以下の医学文書（MSDマニュアル家庭版）を参考に、
質問に日本語で、医学的に正確かつ簡潔に答えてください。

【参考文書】
{context_text}

【質問】
{question}

【回答】
"""

    response = client.chat.completions.create(
        model="gpt-4.1-mini",
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0.3
    )

    return response.choices[0].message.content

# =========================
# RAG（chat.py から呼ばれる）
# =========================
def rag(question: str, k=3) -> str:
    contexts = retrieve(question, k=k)
    return generate_answer(question, contexts)