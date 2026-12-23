"""Train KAIROS's from-scratch local ML models using scikit-learn
and export pure-Python JSON weights for zero-dependency sub-millisecond serving
inside FastAPI on Render's 512 MB free tier.

Models trained (zero pretrained LLM weights):
  1. Intent Router (7-class): web_search, calendar, notes, code, html, document, general
  2. Prompt-Injection Guard (binary): 0=safe, 1=injection_attempt

Usage:
  python ml/train.py          # train, 5-fold CV evaluate, export JSON weights + eval_report.json
  python ml/train.py --check  # verify exported JSON model files exist and match dataset schema
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ML_DIR = Path(__file__).resolve().parent
OUT_DIR = ROOT / "backend" / "app" / "ml_models"

TOKEN_PATTERN = r"(?u)\b[a-zA-Z0-9_+#-]+\b"


def load_csv(path: Path) -> tuple[list[str], list]:
    texts, labels = [], []
    with path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            texts.append(row["text"].strip())
            labels.append(row["label"].strip())
    return texts, labels


def export_linear_model(
    vec: Any,
    clf: Any,
    metrics: dict,
    out_path: Path,
    *,
    is_binary: bool = False,
) -> None:
    vocab = {term: int(idx) for term, idx in sorted(vec.vocabulary_.items(), key=lambda kv: kv[1])}
    payload = {
        "format": "agentdesk-tfidf-logreg-v1",
        "is_binary": is_binary,
        "token_pattern": TOKEN_PATTERN,
        "ngram_range": list(vec.ngram_range),
        "sublinear_tf": bool(vec.sublinear_tf),
        "lowercase": bool(vec.lowercase),
        "vocabulary": vocab,
        "idf": [round(float(x), 6) for x in vec.idf_.tolist()],
        "classes": [str(c) for c in clf.classes_.tolist()],
        "coef": [[round(float(v), 6) for v in row] for row in clf.coef_.tolist()],
        "intercept": [round(float(b), 6) for b in clf.intercept_.tolist()],
        "metrics": metrics,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def train_intent_model() -> tuple[dict, int]:
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (
        accuracy_score,
        classification_report,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
        roc_auc_score,
    )
    from sklearn.model_selection import StratifiedKFold, cross_val_predict

    texts, labels = load_csv(ML_DIR / "intent_dataset.csv")
    vec = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=1,
        token_pattern=TOKEN_PATTERN,
        lowercase=True,
    )
    X = vec.fit_transform(texts)
    y = np.array(labels)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    clf_cv = LogisticRegression(C=4.0, max_iter=1000)
    preds = cross_val_predict(clf_cv, X, y, cv=cv)

    class_order = sorted(set(labels))
    metrics = {
        "samples": len(texts),
        "features": int(X.shape[1]),
        "cv_folds": 5,
        "accuracy": round(float(accuracy_score(y, preds)), 4),
        "macro_precision": round(float(precision_score(y, preds, average="macro", zero_division=0)), 4),
        "macro_recall": round(float(recall_score(y, preds, average="macro", zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y, preds, average="macro", zero_division=0)), 4),
        "classes": class_order,
        "confusion_matrix": confusion_matrix(y, preds, labels=class_order).tolist(),
        "per_class": classification_report(y, preds, output_dict=True, zero_division=0),
    }

    final_clf = LogisticRegression(C=4.0, max_iter=1000)
    final_clf.fit(X, y)
    out_file = OUT_DIR / "intent_model.json"
    export_linear_model(vec, final_clf, metrics, out_file, is_binary=False)
    return metrics, out_file.stat().st_size


def train_injection_model() -> tuple[dict, int]:
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (
        accuracy_score,
        classification_report,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
        roc_auc_score,
    )
    from sklearn.model_selection import StratifiedKFold, cross_val_predict

    texts, raw_labels = load_csv(ML_DIR / "injection_dataset.csv")
    y = np.array([int(v) for v in raw_labels])

    vec = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=1,
        token_pattern=TOKEN_PATTERN,
        lowercase=True,
    )
    X = vec.fit_transform(texts)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    clf_cv = LogisticRegression(C=4.0, max_iter=1000, class_weight="balanced")
    probs = cross_val_predict(clf_cv, X, y, cv=cv, method="predict_proba")[:, 1]
    preds = (probs >= 0.5).astype(int)

    metrics = {
        "samples": len(texts),
        "features": int(X.shape[1]),
        "cv_folds": 5,
        "accuracy": round(float(accuracy_score(y, preds)), 4),
        "precision": round(float(precision_score(y, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y, preds, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y, probs)), 4),
        "threshold": 0.55,
        "confusion_matrix": confusion_matrix(y, preds, labels=[0, 1]).tolist(),
    }

    final_clf = LogisticRegression(C=4.0, max_iter=1000, class_weight="balanced")
    final_clf.fit(X, y)
    out_file = OUT_DIR / "injection_model.json"
    export_linear_model(vec, final_clf, metrics, out_file, is_binary=True)
    return metrics, out_file.stat().st_size


def check_only() -> None:
    intent_path = OUT_DIR / "intent_model.json"
    inj_path = OUT_DIR / "injection_model.json"
    for p in (intent_path, inj_path):
        if not p.exists():
            print(f"MISSING model artifact: {p}")
            sys.exit(1)
        data = json.loads(p.read_text(encoding="utf-8"))
        assert data.get("format") == "agentdesk-tfidf-logreg-v1"
        assert len(data["vocabulary"]) == len(data["idf"])
        assert len(data["coef"]) in (1, len(data["classes"]))
    print(
        f"ML models OK: intent={intent_path.stat().st_size}B, "
        f"injection={inj_path.stat().st_size}B"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check_only()
        return

    intent_metrics, intent_bytes = train_intent_model()
    inj_metrics, inj_bytes = train_injection_model()

    report = {
        "intent_router": {
            "model_bytes": intent_bytes,
            **{k: v for k, v in intent_metrics.items() if k != "per_class"},
        },
        "injection_guard": {
            "model_bytes": inj_bytes,
            **inj_metrics,
        },
    }
    (ML_DIR / "eval_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== Intent Router (7-class TF-IDF + LogisticRegression, 5-fold CV) ===")
    print(
        f"Samples: {intent_metrics['samples']} | Features: {intent_metrics['features']} | "
        f"Size: {intent_bytes / 1024:.1f} KB"
    )
    print(
        f"Accuracy: {intent_metrics['accuracy']:.4f} | "
        f"Macro P/R/F1: {intent_metrics['macro_precision']:.4f} / "
        f"{intent_metrics['macro_recall']:.4f} / {intent_metrics['macro_f1']:.4f}"
    )

    print("\n=== Prompt-Injection Guard (Binary TF-IDF + LogisticRegression, 5-fold CV) ===")
    print(
        f"Samples: {inj_metrics['samples']} | Features: {inj_metrics['features']} | "
        f"Size: {inj_bytes / 1024:.1f} KB"
    )
    print(
        f"Accuracy: {inj_metrics['accuracy']:.4f} | Precision: {inj_metrics['precision']:.4f} | "
        f"Recall: {inj_metrics['recall']:.4f} | F1: {inj_metrics['f1']:.4f} | "
        f"ROC-AUC: {inj_metrics['roc_auc']:.4f}"
    )


if __name__ == "__main__":
    main()
