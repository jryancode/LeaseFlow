"""
Embeddings with graceful degradation.

If OPENAI_API_KEY is set, we use real OpenAI embeddings (text-embedding-3-small),
exactly as production would. If not, we fall back to a deterministic local
hashing embedding so the RAG path still runs offline for the demo. The retrieval
code is identical either way -- only the vector source changes.
"""

import os
import math
import hashlib

_DIM = 256


def _local_embed(text: str):
    """Deterministic bag-of-hashed-tokens vector. Not semantic, but stable and
    good enough to demonstrate the retrieval pipeline with no network."""
    vec = [0.0] * _DIM
    for tok in text.lower().split():
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
        vec[h % _DIM] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed(text: str):
    key = os.environ.get("OPENAI_API_KEY")
    if key:
        try:
            from openai import OpenAI
            client = OpenAI()
            resp = client.embeddings.create(
                model="text-embedding-3-small", input=text
            )
            return resp.data[0].embedding
        except Exception:
            return _local_embed(text)
    return _local_embed(text)


def cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
