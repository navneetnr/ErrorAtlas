"""Evidence-based, explainable matching for the universal error records."""
from __future__ import annotations

import re
from src.ml.documentation_similarity import DocumentationSimilarity

def classify_errors(errors: list[dict], documentation: list[dict]) -> list[dict]:
    similarity = DocumentationSimilarity(documentation)
    output=[]
    for error in errors:
        terms=[]
        for raw in [error.get("exception_name"), error.get("message"), error.get("function"), error.get("source_evidence")]:
            if raw:
                terms.extend(x.lower() for x in re.findall(r"[A-Za-z_][A-Za-z_0-9]{2,}", str(raw)))
        evidence=[]
        for doc in documentation:
            content=doc.get("content","")
            low=content.lower()
            matched=[t for t in dict.fromkeys(terms) if re.search(r"\b"+re.escape(t)+r"\b",low)]
            if not matched: continue
            # An error name alone is weak; require behavioral/context support or multiple independent terms.
            behavioral=bool(re.search(r"fail|error|invalid|unable|permission|denied|timeout|missing|when|if",low))
            score=min(.97, .35*len(matched)+(.25 if behavioral else 0))
            heading=next((s.get("title") for s in doc.get("sections",[]) if any(t in s.get("title","").lower() for t in matched)),None)
            evidence.append({"file":doc["path"],"section":heading,"matching_text":", ".join(matched),
                             "matching_method":"lexical_terms_with_behavior_context" if behavioral else "lexical_context",
                             "confidence":round(score,2),"explanation":"Matched error identifiers and source context in repository documentation."})
        query=" ".join(str(error.get(key) or "") for key in ("exception_name","message","function","source_evidence"))
        nearest=similarity.best_match(query)
        if nearest and nearest["confidence"] >= 0.12:
            doc=nearest["document"]
            evidence.append({"file":doc["path"],"section":nearest.get("section"),"matching_text":nearest.get("matching_text") or "TF-IDF document similarity",
                "matching_method":nearest["method"],"confidence":round(nearest["confidence"],3),
                "explanation":"Unsupervised text similarity identified a candidate documentation passage; review manually."})
        best=max((e["confidence"] for e in evidence),default=0)
        status="documented" if best>=.6 else "uncertain" if evidence else "undocumented"
        output.append({**error,"documentation_status":status,"documentation_evidence":evidence,
                       "evidence":evidence,"reasoning":("Relevant documentation evidence found." if status=="documented" else
                       "Potentially related documentation needs manual review." if status=="uncertain" else
                       "No relevant textual evidence found in scanned documentation."),
                       "classification_confidence":best if evidence else .55})
    return output

def aggregate_errors(errors: list[dict]) -> list[dict]:
    groups={}
    for e in errors:
        key=(e["language"],e["type"],e["exception_name"])
        g=groups.setdefault(key,{**e,"occurrences":0,"locations":[],"files":[],"functions":[],"messages":[],"source_evidence":[]})
        g["occurrences"]+=1
        g["locations"].append({"file":e["file"],"line":e["line"],"function":e.get("function"),"source_evidence":e["source_evidence"]})
        if e.get("file") not in g["files"]: g["files"].append(e.get("file"))
        if e.get("function") and e["function"] not in g["functions"]: g["functions"].append(e["function"])
        if e.get("message") and e["message"] not in g["messages"]: g["messages"].append(e["message"])
        if e.get("source_evidence") and e["source_evidence"] not in g["source_evidence"]: g["source_evidence"].append(e["source_evidence"])
    return list(groups.values())
