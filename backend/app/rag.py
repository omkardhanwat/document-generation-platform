import re
from collections import Counter

def chunks(text: str, size: int = 900, overlap: int = 120):
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean: return []
    result = []; start = 0
    while start < len(clean):
        end = min(len(clean), start + size); result.append(clean[start:end])
        if end == len(clean): break
        start = max(end - overlap, start + 1)
    return result

def retrieve(query: str, documents: list[dict], session_id: str | None = None, limit: int = 5):
    if session_id:
        try:
            semantic = _pinecone_retrieve(query, session_id, limit)
            if semantic is not None: return semantic
        except Exception:
            pass
    terms = [t.lower() for t in re.findall(r"[\w-]{3,}", query)]
    if not terms: return []
    ranked = []
    for doc in documents:
        for i, chunk in enumerate(chunks(doc.get("content", ""))):
            words = re.findall(r"[\w-]{3,}", chunk.lower()); counts = Counter(words)
            score = sum(counts[t] for t in terms) / max(len(words) ** 0.5, 1)
            if score > 0:
                ranked.append((score, {"source_id": f"D{doc['id'][:8]}-{i+1}", "title": doc["filename"], "url": None, "kind": "uploaded_document", "excerpt": chunk[:1000]}))
    ranked.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in ranked[:limit]]


def _pinecone_index():
    import os
    if not (os.getenv("PINECONE_API_KEY") and os.getenv("PINECONE_INDEX") and os.getenv("OPENAI_API_KEY")): return None
    from pinecone import Pinecone
    return Pinecone(api_key=os.environ["PINECONE_API_KEY"]).Index(os.environ["PINECONE_INDEX"])

def index_document(session_id: str, document_id: str, filename: str, text: str):
    index = _pinecone_index()
    if index is None: return 0
    from langchain_openai import OpenAIEmbeddings
    pieces = chunks(text)
    if not pieces: return 0
    vectors = OpenAIEmbeddings(model="text-embedding-3-small").embed_documents(pieces)
    items = [{"id": f"{document_id}-{i}", "values": vector, "metadata": {"session_id": session_id, "document_id": document_id, "filename": filename, "chunk": i, "text": piece[:3000]}} for i, (piece, vector) in enumerate(zip(pieces, vectors))]
    for start in range(0, len(items), 100): index.upsert(vectors=items[start:start+100], namespace=session_id)
    return len(items)

def _pinecone_retrieve(query: str, session_id: str, limit: int):
    index = _pinecone_index()
    if index is None: return None
    from langchain_openai import OpenAIEmbeddings
    vector = OpenAIEmbeddings(model="text-embedding-3-small").embed_query(query)
    response = index.query(vector=vector, top_k=limit, include_metadata=True, namespace=session_id)
    found = []
    for match in response.get("matches", []):
        meta = match.get("metadata") or {}
        found.append({"source_id": f"P{str(meta.get('document_id',''))[:8]}-{meta.get('chunk',0)+1}", "title": meta.get("filename", "Uploaded document"), "url": None, "kind": "pinecone_document", "excerpt": meta.get("text", ""), "score": match.get("score")})
    return found
