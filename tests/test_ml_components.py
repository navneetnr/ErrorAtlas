import pytest

from src.ml.classifier import train_error_classifier
from src.ml.documentation_similarity import DocumentationSimilarity, availability
from src.ml.evaluation import evaluate_predictions


def test_tfidf_similarity_returns_a_real_evidence_candidate():
    docs=[{"path":"docs/errors.md","content":"Requests fail when a user lacks permission to access a protected resource."}]
    match=DocumentationSimilarity(docs).best_match("PermissionError protected resource access")
    if availability()["tfidf_available"]:
        assert match is not None
        assert match["document"]["path"]=="docs/errors.md"
        assert 0 <= match["confidence"] <= 1
    else:
        assert match is None


def test_supervised_model_refuses_to_train_without_verified_label_volume():
    result=train_error_classifier([{"language":"python","source_evidence":"raise ValueError"}], ["undocumented"])
    assert result["status"]=="insufficient_verified_labels"
    assert result["model"] is None
    assert result["evaluation"] is None


def test_evaluation_metrics_require_equal_nonempty_reviewed_labels():
    metrics=evaluate_predictions(["documented","undocumented"],["documented","uncertain"])
    assert metrics["sample_count"]==2
    assert metrics["source"]=="caller-supplied reviewed labels"
    assert 0 <= metrics["macro_f1"] <= 1
    with pytest.raises(ValueError):
        evaluate_predictions([],[])
