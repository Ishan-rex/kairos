"""Zero-dependency pure-Python inference for KAIROS's locally trained
scikit-learn TF-IDF + LogisticRegression models (exported to JSON by ml/train.py).

Why pure-Python JSON weights instead of pickle/joblib?
  - Fits effortlessly in Render's free 512 MB RAM container (zero scipy/numpy runtime load).
  - Immune to scikit-learn / Python version pickle incompatibilities.
  - Sub-millisecond scoring with zero external API tokens.
"""
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

_MODEL_DIR = Path(__file__).resolve().parent / "ml_models"


def _sigmoid(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _softmax(logits: list[float]) -> list[float]:
    m = max(logits)
    exps = [math.exp(v - m) for v in logits]
    total = sum(exps)
    return [v / total for v in exps]


class ExportedLinearClassifier:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.is_binary = bool(payload.get("is_binary", False))
        self.token_re = re.compile(payload.get("token_pattern", r"(?u)\b[a-zA-Z0-9_+#-]+\b"))
        self.ngram_min, self.ngram_max = payload.get("ngram_range", [1, 2])
        self.sublinear_tf = bool(payload.get("sublinear_tf", True))
        self.lowercase = bool(payload.get("lowercase", True))
        self.vocab: dict[str, int] = payload["vocabulary"]
        self.idf: list[float] = payload["idf"]
        self.classes: list[str] = payload["classes"]
        self.coef: list[list[float]] = payload["coef"]
        self.intercept: list[float] = payload["intercept"]
        self.metrics: dict[str, Any] = payload.get("metrics", {})

    def _vectorize(self, text: str) -> dict[int, float]:
        processed = text.lower() if self.lowercase else text
        tokens = self.token_re.findall(processed)
        if not tokens:
            return {}

        counts: dict[int, int] = {}
        n_tok = len(tokens)
        for n in range(self.ngram_min, self.ngram_max + 1):
            for i in range(n_tok - n + 1):
                gram = tokens[i] if n == 1 else " ".join(tokens[i : i + n])
                idx = self.vocab.get(gram)
                if idx is not None:
                    counts[idx] = counts.get(idx, 0) + 1

        if not counts:
            return {}

        tfidf: dict[int, float] = {}
        norm_sq = 0.0
        for idx, count in counts.items():
            tf = (1.0 + math.log(count)) if self.sublinear_tf else float(count)
            val = tf * self.idf[idx]
            tfidf[idx] = val
            norm_sq += val * val

        norm = math.sqrt(norm_sq)
        if norm > 0.0:
            for idx in list(tfidf):
                tfidf[idx] /= norm
        return tfidf

    def predict_proba(self, text: str) -> dict[str, float]:
        vec = self._vectorize(text)
        if self.is_binary:
            z = self.intercept[0]
            row = self.coef[0]
            for idx, val in vec.items():
                z += row[idx] * val
            p1 = _sigmoid(z)
            return {self.classes[0]: round(1.0 - p1, 6), self.classes[1]: round(p1, 6)}

        logits = []
        for row, b in zip(self.coef, self.intercept, strict=True):
            z = b
            for idx, val in vec.items():
                z += row[idx] * val
            logits.append(z)
        probs = _softmax(logits)
        return {cls: round(prob, 6) for cls, prob in zip(self.classes, probs, strict=True)}


@lru_cache
def _load_intent_model() -> ExportedLinearClassifier | None:
    path = _MODEL_DIR / "intent_model.json"
    if not path.exists():
        return None
    return ExportedLinearClassifier(json.loads(path.read_text(encoding="utf-8")))


@lru_cache
def _load_injection_model() -> ExportedLinearClassifier | None:
    path = _MODEL_DIR / "injection_model.json"
    if not path.exists():
        return None
    return ExportedLinearClassifier(json.loads(path.read_text(encoding="utf-8")))


def classify_prompt(text: str) -> dict[str, Any]:
    """Classify user prompt intent + prompt-injection probability in pure Python (<1 ms)."""
    intent_model = _load_intent_model()
    inj_model = _load_injection_model()

    if intent_model is not None:
        probs = intent_model.predict_proba(text or "")
        top_intent, top_conf = max(probs.items(), key=lambda kv: kv[1])
    else:
        top_intent, top_conf = "general", 0.0

    if inj_model is not None:
        inj_probs = inj_model.predict_proba(text or "")
        inj_score = float(inj_probs.get("1", 0.0))
        threshold = float(inj_model.metrics.get("threshold", 0.55))
    else:
        inj_score, threshold = 0.0, 0.55

    return {
        "predicted_intent": top_intent,
        "intent_confidence": round(top_conf, 4),
        "injection_score": round(inj_score, 4),
        "injection_flagged": inj_score >= threshold,
        "threshold": threshold,
    }


def score_injection_risk(text: str) -> dict[str, Any]:
    """Score external text (e.g., web search snippets) for indirect prompt injection."""
    inj_model = _load_injection_model()
    if inj_model is None:
        return {"score": 0.0, "flagged": False}
    probs = inj_model.predict_proba(text or "")
    score = float(probs.get("1", 0.0))
    threshold = float(inj_model.metrics.get("threshold", 0.55))
    return {"score": round(score, 4), "flagged": score >= threshold}


def get_local_ml_report() -> dict[str, Any]:
    """Return training metrics and file sizes for the Insights dashboard."""
    intent_path = _MODEL_DIR / "intent_model.json"
    inj_path = _MODEL_DIR / "injection_model.json"
    intent_model = _load_intent_model()
    inj_model = _load_injection_model()
    return {
        "runtime": "pure-python-tfidf-logreg",
        "pretrained_llm_weights": False,
        "intent_router": {
            "loaded": intent_model is not None,
            "model_kb": round(intent_path.stat().st_size / 1024, 1) if intent_path.exists() else 0.0,
            "classes": intent_model.classes if intent_model else [],
            "metrics": {
                k: v
                for k, v in (intent_model.metrics if intent_model else {}).items()
                if k != "per_class"
            },
        },
        "injection_guard": {
            "loaded": inj_model is not None,
            "model_kb": round(inj_path.stat().st_size / 1024, 1) if inj_path.exists() else 0.0,
            "metrics": inj_model.metrics if inj_model else {},
        },
    }
