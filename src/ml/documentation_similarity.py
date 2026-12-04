"""Unsupervised TF-IDF retrieval baseline; it is not a trained classifier."""
from __future__ import annotations

from importlib.util import find_spec
import re

def availability() -> dict:
    installed = find_spec("sklearn") is not None
    return {"tfidf_available": installed,
            "method": "TF-IDF with cosine similarity" if installed else "Lexical rule-based fallback",
            "supervised_model": "not trained"}

class DocumentationSimilarity:
    def __init__(self, documents: list[dict]):
        self.documents = documents
        self.vectorizer = None
        self.matrix = None
        if not documents or find_spec("sklearn") is None:
            return
        from sklearn.feature_extraction.text import TfidfVectorizer
        texts=[str(doc.get("content", ""))[:30000] for doc in documents]
        self.vectorizer=TfidfVectorizer(stop_words="english",ngram_range=(1,2),max_features=30000)
        try:
            self.matrix=self.vectorizer.fit_transform(texts)
        except ValueError:
            self.vectorizer=None
            self.matrix=None

    def best_match(self, query: str) -> dict | None:
        if self.vectorizer is None or self.matrix is None or not query.strip():
            return None
        from sklearn.metrics.pairwise import cosine_similarity
        vector=self.vectorizer.transform([query])
        scores=cosine_similarity(vector,self.matrix).ravel()
        if not len(scores):
            return None
        index=int(scores.argmax())
        document=self.documents[index]
        query_terms=set(re.findall(r"[a-zA-Z_][a-zA-Z_0-9]{2,}",query.lower()))
        sentences=[part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+",str(document.get("content",""))) if part.strip()]
        passage=max(sentences,key=lambda sentence:len(query_terms & set(re.findall(r"[a-zA-Z_][a-zA-Z_0-9]{2,}",sentence.lower()))),default="")[:400]
        section=None
        for entry in document.get("sections",[]):
            heading_terms=set(re.findall(r"[a-zA-Z_][a-zA-Z_0-9]{2,}",str(entry.get("title","")).lower()))
            if query_terms & heading_terms:
                section=entry.get("title")
                break
        return {"document":document,"confidence":float(scores[index]),"matching_text":passage,
                "section":section,"method":"tfidf_cosine_similarity"}
