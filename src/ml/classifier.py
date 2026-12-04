"""Opt-in supervised classifier for future verified labels; no model ships pre-trained."""
from __future__ import annotations

from collections import Counter

def _record_text(record: dict) -> str:
    return " ".join(str(record.get(key) or "") for key in
                    ("language", "category", "type", "exception_name", "message", "function", "source_evidence"))

def train_error_classifier(records: list[dict], labels: list[str], *, minimum_samples: int = 20) -> dict:
    """Train only when callers supply enough verified labels spanning at least two classes."""
    if len(records) != len(labels):
        raise ValueError("Each training record must have exactly one verified label.")
    counts=Counter(labels)
    if len(records) < minimum_samples or len(counts) < 2 or min(counts.values(), default=0) < 2:
        return {"status":"insufficient_verified_labels","model":None,"evaluation":None,
                "label_count":len(records),"class_counts":dict(counts)}
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from src.ml.evaluation import evaluate_predictions
    texts=[_record_text(record) for record in records]
    x_train,x_test,y_train,y_test=train_test_split(texts,labels,test_size=.25,random_state=42,stratify=labels)
    model=Pipeline([("tfidf",TfidfVectorizer(ngram_range=(1,2),max_features=20000)),
                    ("classifier",RandomForestClassifier(n_estimators=200,class_weight="balanced",random_state=42))])
    model.fit(x_train,y_train)
    predictions=model.predict(x_test)
    evaluation=evaluate_predictions(list(y_test),list(predictions))
    return {"status":"trained_from_supplied_verified_labels","model":model,"evaluation":evaluation,
            "label_count":len(records),"class_counts":dict(counts),"random_state":42}
