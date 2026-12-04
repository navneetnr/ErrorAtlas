"""Evaluation helpers for explicitly supplied reviewed labels and predictions."""
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

def evaluate_predictions(expected: list[str], predicted: list[str]) -> dict:
    if len(expected) != len(predicted) or not expected:
        raise ValueError("Expected and predicted labels must be non-empty lists of equal length.")
    labels=sorted(set(expected) | set(predicted))
    precision,recall,f1,_=precision_recall_fscore_support(expected,predicted,labels=labels,average="macro",zero_division=0)
    matrix=confusion_matrix(expected,predicted,labels=labels)
    return {"sample_count":len(expected),"labels":labels,"macro_precision":round(float(precision),4),
            "macro_recall":round(float(recall),4),"macro_f1":round(float(f1),4),
            "confusion_matrix":matrix.tolist(),"source":"caller-supplied reviewed labels"}
