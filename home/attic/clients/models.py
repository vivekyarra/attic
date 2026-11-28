"""Thin gateway clients for Ollama (prose + vision), Pinecone (semantic index) and Apify (format research).

Every client is optional: it activates only when the matching connector is
discovered from /v1/gateway/list. Paths marked VERIFY are recorded in VERIFY_LOG.md.
"""

import base64
import json
from pathlib import Path

from .gateway import GatewayError, call_json, connection_for


class Ollama:
    """OpenAI-compatible /v1 on the Ollama Cloud connector. Models are discovered, never hardcoded."""

    def __init__(self, connection):
        self.connection = connection
        self._models = None

    @classmethod
    def from_discovery(cls, discovery):
        connection = connection_for(discovery, "ollama")
        return cls(connection) if connection else None

    def models(self):
        if self._models is None:
            data = call_json(self.connection, "GET", "v1/models", timeout=20)
            self._models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
        return self._models

    def _pick(self, vision=False):
        models = self.models()
        hints = ("vl", "vision", "llava", "gemma3") if vision else ("gpt-oss", "llama", "qwen", "gemma")
        for hint in hints:
            for model in models:
                if hint in model.lower():
                    return model
        return models[0] if models else None

    def chat(self, prompt, image: Path | None = None, timeout=90):
        model = self._pick(vision=image is not None)
        if not model:
            raise GatewayError("ollama has no models", None)
        content = [{"type": "text", "text": prompt}]
        if image is not None:
            encoded = base64.b64encode(image.read_bytes()).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}})
        data = call_json(self.connection, "POST", "v1/chat/completions", {
            "model": model, "messages": [{"role": "user", "content": content}], "max_tokens": 400}, timeout=timeout)
        return data["choices"][0]["message"]["content"].strip(), model


class Pinecone:
    """Integrated-embedding index `attic`. VERIFY: data-plane routing through the gateway."""

    INDEX = "attic"

    def __init__(self, connection):
        self.connection = connection

    @classmethod
    def from_discovery(cls, discovery):
        connection = connection_for(discovery, "pinecone")
        return cls(connection) if connection else None

    def upsert(self, namespace, records):
        body = "\n".join(json.dumps(r) for r in records).encode()
        call_json(self.connection, "POST", f"records/namespaces/{namespace}/upsert", raw=body,
                  headers={"Content-Type": "application/x-ndjson", "X-Pinecone-Index": self.INDEX}, timeout=60)

    def search(self, namespace, text, top_k=10):
        data = call_json(self.connection, "POST", f"records/namespaces/{namespace}/search", {
            "query": {"inputs": {"text": text}, "top_k": top_k}, "fields": ["item_id", "chunk_text"]},
            headers={"X-Pinecone-Index": self.INDEX}, timeout=30)
        hits = (data.get("result") or {}).get("hits") or []
        return [{"item_id": h.get("fields", {}).get("item_id"), "snippet": h.get("fields", {}).get("chunk_text", "")[:240],
                 "score": h.get("_score")} for h in hits if isinstance(h, dict)]


def chunks(text, size=800, overlap=100):
    text = " ".join(text.split())
    step = size - overlap
    return [text[i:i + size] for i in range(0, max(1, len(text)), step) if text[i:i + size].strip()]


class Apify:
    """Format research with apify/rag-web-browser, sized to finish inside the gateway's 120 s limit."""

    def __init__(self, connection):
        self.connection = connection

    @classmethod
    def from_discovery(cls, discovery):
        connection = connection_for(discovery, "apify")
        return cls(connection) if connection else None

    def research(self, query):
        data = call_json(self.connection, "POST",
                         "v2/acts/apify~rag-web-browser/run-sync-get-dataset-items?timeout=90",
                         {"query": query, "maxResults": 3, "outputFormats": ["markdown"]}, timeout=115)
        results = []
        for row in data if isinstance(data, list) else []:
            meta = row.get("metadata") or {}
            results.append({"url": meta.get("url"), "title": meta.get("title"), "text": (row.get("markdown") or "")[:4000]})
        return results
