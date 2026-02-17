# rag_build.py
import json
from typing import List
from urllib.parse import urlparse

import chromadb
from openai import OpenAI

# =========================
# 設定（元コードそのまま）
# =========================
MSD_JSON_PATH = "msd_diseases.json"

DB_DIR = "./chroma_msd"
COLLECTION_NAME = "msd_ja"
EMBED_MODEL = "text-embedding-3-small"

CHUNK_SIZE = 800
EMBED_BATCH_SIZE = 100
ADD_BATCH_SIZE = 5000

client = OpenAI()

# =========================
# Utility
# =========================
def split_text(text: str, max_chars=CHUNK_SIZE) -> List[str]:
    paragraphs = text.split("。")
    chunks = []
    current = ""

    for p in paragraphs:
        if len(current) + len(p) + 1 <= max_chars:
            current += p + "\n"
        else:
            chunks.append(current.strip())
            current = p + "\n"

    if current.strip():
        chunks.append(current.strip())

    return chunks


def embed_texts(texts: List[str], batch_size=EMBED_BATCH_SIZE):
    vectors = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        response = client.embeddings.create(
            model=EMBED_MODEL,
            input=batch
        )
        vectors.extend([e.embedding for e in response.data])
    return vectors


# =========================
# MSD JSON 読み込み
# =========================
with open(MSD_JSON_PATH, "r", encoding="utf-8") as f:
    msd_data = json.load(f)


# =========================
# MSD → documents / ids
# =========================
documents = []
doc_ids = []

for sec in msd_data:
    for sub in sec.get("subsections", []):
        for topic in sub.get("topics", []):
            disease = topic.get("title", "")
            url = topic.get("url", "")

            for section_title, section_text in topic.get("sections", {}).items():
                base_text = f"""【疾患名】
{disease}

【セクション】
{section_title}

【本文】
{section_text}
"""
                chunks = split_text(base_text)

                for i, chunk in enumerate(chunks):
                    doc_id = f"{url}::{section_title}::{i}"
                    documents.append(chunk)
                    doc_ids.append(doc_id)

print(f"📄 総ドキュメント数: {len(documents)}")


# =========================
# ChromaDB 初期化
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
# 既存ID取得（差分登録）
# =========================
def get_existing_ids(collection):
    existing_ids = set()
    offset = 0
    limit = 1000

    while True:
        results = collection.get(
            limit=limit,
            offset=offset
        )
        ids = results["ids"]
        if not ids:
            break

        existing_ids.update(ids)
        offset += limit

    return existing_ids


existing_ids = get_existing_ids(collection)

new_documents = []
new_doc_ids = []

for doc, doc_id in zip(documents, doc_ids):
    if doc_id not in existing_ids:
        new_documents.append(doc)
        new_doc_ids.append(doc_id)


# =========================
# ベクトルDBへ登録
# =========================
if new_documents:
    print(f"📥 新規文書 {len(new_documents)} 件を登録中...")

    new_embeddings = embed_texts(new_documents)

    for i in range(0, len(new_documents), ADD_BATCH_SIZE):
        collection.add(
            ids=new_doc_ids[i:i + ADD_BATCH_SIZE],
            documents=new_documents[i:i + ADD_BATCH_SIZE],
            embeddings=new_embeddings[i:i + ADD_BATCH_SIZE],
        )

    print("✅ 差分登録完了")
else:
    print("✅ すべて登録済みです")
