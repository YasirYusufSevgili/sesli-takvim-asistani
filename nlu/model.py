"""Saf Python tabanlı Türkçe niyet sınıflandırıcısı (TF-IDF + Çok Sınıflı Lojistik Regresyon)."""

from __future__ import annotations

import json
import math
import random
import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from nlu.normalizer import fold_turkish_ascii, replace_number_words
from nlu.schemas import INTENTS


def _featurize_text(text: str) -> list[str]:
    """Metinden Türkçe + ASCII katlanmış kelime, 2-gram, karakter n-gramı ve ipucu öznitelikleri üretir."""
    normalized = replace_number_words(text)
    masked = re.sub(r"\b\d+(?:[:.]\d+)?\b", "<num>", normalized)
    tokens = re.findall(r"[\w<>ğüşıöçĞÜŞİÖÇ']+", masked)
    folded_tokens = [fold_turkish_ascii(t) if t != "<num>" else "<num>" for t in tokens]

    features: list[str] = []

    for tok in tokens:
        features.append(f"w:{tok}")
    for tok in folded_tokens:
        features.append(f"a:{tok}")

    for i in range(len(tokens) - 1):
        features.append(f"w2:{tokens[i]}_{tokens[i + 1]}")
        features.append(f"a2:{folded_tokens[i]}_{folded_tokens[i + 1]}")

    # Türkçe ek ve yazım hatası genellemesi için karakter 3/4/5-gramları
    for tok in folded_tokens:
        if tok == "<num>":
            continue
        padded = f"^{tok}$"
        for n in (3, 4, 5):
            if len(padded) >= n:
                for idx in range(len(padded) - n + 1):
                    features.append(f"c{n}:{padded[idx : idx + n]}")

    # Alan ipucu meta-öznitelikleri
    folded_text = fold_turkish_ascii(normalized)
    if re.search(r"\b(?:hatirlat\w*|uyar\w*|haber\s*ver\w*|bildir\w*|alarm\w*|unutturma\w*)\b", folded_text):
        features.append("cue:reminder")
    if re.search(r"\b(?:sil\w*|iptal\w*|kaldir\w*|vazgec\w*|cikar\w*)\b", folded_text):
        features.append("cue:delete")
    if re.search(r"\b(?:guncelle\w*|degistir\w*|ertele\w*|tasi\w*|cek\b|al\b|uzat\w*|kisalt\w*)\b", folded_text):
        features.append("cue:update")
    if re.search(r"\b(?:listele\w*|goster\w*|neler\s+var|hangi\s+etkinlik\w*|musait\s+miyim|bos\s+muyum)\b", folded_text):
        features.append("cue:list")
    if re.search(r"\b(?:brifing\w*|gunaydin|gun\s+baslangic\w*|ozet\w*|programimi\s+soyle|programimi\s+oku)\b", folded_text):
        features.append("cue:briefing")
    if re.search(r"\b(?:saat|dakika|dk)\s+sonra\b", folded_text):
        features.append("cue:relative_future")
    if re.search(r"\b(?:arasi|baslangic|kadar)\b", folded_text):
        features.append("cue:time_range")

    return features


class TurkishIntentClassifier:
    """Türkçe takvim komutları için eğitilebilir çok sınıflı metin sınıflandırıcısı."""

    def __init__(
        self,
        labels: tuple[str, ...] = INTENTS,
        learning_rate: float = 0.55,
        l2_reg: float = 1e-4,
        epochs: int = 240,
        seed: int = 42,
    ) -> None:
        self.labels: list[str] = list(labels)
        self.learning_rate = learning_rate
        self.l2_reg = l2_reg
        self.epochs = epochs
        self.seed = seed
        self.vocab: dict[str, int] = {}
        self.idf: list[float] = []
        self.weights: list[list[float]] = []
        self.biases: list[float] = []
        self.is_trained: bool = False

    def _transform_sparse(self, text: str) -> dict[int, float]:
        feats = _featurize_text(text)
        counts = Counter(feats)
        vec: dict[int, float] = {}
        norm_sq = 0.0
        for feat, tf in counts.items():
            idx = self.vocab.get(feat)
            if idx is None:
                continue
            val = (1.0 + math.log(tf)) * self.idf[idx]
            vec[idx] = val
            norm_sq += val * val

        if norm_sq > 0.0:
            inv_norm = 1.0 / math.sqrt(norm_sq)
            for idx in vec:
                vec[idx] *= inv_norm
        return vec

    @staticmethod
    def _softmax(logits: list[float]) -> list[float]:
        max_logit = max(logits)
        exps = [math.exp(x - max_logit) for x in logits]
        total = sum(exps)
        return [e / total for e in exps]

    def fit(self, texts: Iterable[str], labels: Iterable[str]) -> "TurkishIntentClassifier":
        """Verilen metin ve niyet etiketleri ile modeli eğitir."""
        text_list = list(texts)
        label_list = list(labels)
        if not text_list or len(text_list) != len(label_list):
            raise ValueError("Eğitim metinleri ve etiketleri boş olamaz ve aynı uzunlukta olmalıdır.")

        n_samples = len(text_list)
        doc_freq: Counter[str] = Counter()
        tokenized_docs: list[list[str]] = []

        for txt in text_list:
            feats = _featurize_text(txt)
            tokenized_docs.append(feats)
            for feat in set(feats):
                doc_freq[feat] += 1

        # En az 1 dokümanda geçen tüm öznitelikleri deterministik sırayla indeksle
        sorted_feats = sorted(doc_freq.keys())
        self.vocab = {feat: idx for idx, feat in enumerate(sorted_feats)}
        self.idf = [math.log((1.0 + n_samples) / (1.0 + doc_freq[feat])) + 1.0 for feat in sorted_feats]

        label_to_idx = {lbl: idx for idx, lbl in enumerate(self.labels)}
        n_classes = len(self.labels)
        n_features = len(self.vocab)

        self.weights = [[0.0] * n_features for _ in range(n_classes)]
        self.biases = [0.0] * n_classes

        encoded_x = [self._transform_sparse(txt) for txt in text_list]
        encoded_y = [label_to_idx[lbl] for lbl in label_list]

        rng = random.Random(self.seed)
        indices = list(range(n_samples))

        for epoch in range(self.epochs):
            rng.shuffle(indices)
            lr = self.learning_rate / (1.0 + 0.015 * epoch)
            for i in indices:
                x_vec = encoded_x[i]
                y_true = encoded_y[i]

                logits = [self.biases[c] for c in range(n_classes)]
                for c in range(n_classes):
                    w_c = self.weights[c]
                    dot = 0.0
                    for f_idx, f_val in x_vec.items():
                        dot += w_c[f_idx] * f_val
                    logits[c] += dot

                probs = self._softmax(logits)

                for c in range(n_classes):
                    err = probs[c] - (1.0 if c == y_true else 0.0)
                    self.biases[c] -= lr * err
                    w_c = self.weights[c]
                    for f_idx, f_val in x_vec.items():
                        w_c[f_idx] -= lr * (err * f_val + self.l2_reg * w_c[f_idx])

        self.is_trained = True
        return self

    def predict_proba(self, text: str) -> dict[str, float]:
        """Her niyet sınıfı için olasılık dağılımı döndürür."""
        if not self.is_trained:
            raise RuntimeError("Model henüz eğitilmedi veya yüklenmedi.")
        x_vec = self._transform_sparse(text)
        logits: list[float] = []
        for c in range(len(self.labels)):
            w_c = self.weights[c]
            dot = self.biases[c]
            for f_idx, f_val in x_vec.items():
                dot += w_c[f_idx] * f_val
            logits.append(dot)
        probs = self._softmax(logits)
        return {lbl: probs[idx] for idx, lbl in enumerate(self.labels)}

    def predict(self, text: str) -> tuple[str, float, dict[str, float]]:
        """En olası niyeti, güven skorunu ve tüm sınıf skorlarını döndürür."""
        scores = self.predict_proba(text)
        best_label = max(scores, key=lambda k: scores[k])
        return best_label, scores[best_label], scores

    def predict_top_k(self, text: str, k: int = 3) -> list[tuple[str, float]]:
        """En olası k niyet sınıfını azalan olasılık sırasıyla döndürür."""
        scores = self.predict_proba(text)
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        return ranked[:k]

    def save(self, path: str | Path) -> Path:
        """Eğitilen modeli JSON formatında diske kaydeder."""
        if not self.is_trained:
            raise RuntimeError("Kaydedilecek eğitilmiş model bulunamadı.")
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "labels": self.labels,
            "learning_rate": self.learning_rate,
            "l2_reg": self.l2_reg,
            "epochs": self.epochs,
            "seed": self.seed,
            "vocab": self.vocab,
            "idf": self.idf,
            "weights": [[round(w, 6) for w in row] for row in self.weights],
            "biases": [round(b, 6) for b in self.biases],
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return out_path

    @classmethod
    def load(cls, path: str | Path) -> "TurkishIntentClassifier":
        """Diskteki JSON model dosyasını yükler."""
        in_path = Path(path)
        payload = json.loads(in_path.read_text(encoding="utf-8"))
        model = cls(
            labels=tuple(payload["labels"]),
            learning_rate=float(payload.get("learning_rate", 0.6)),
            l2_reg=float(payload.get("l2_reg", 1e-4)),
            epochs=int(payload.get("epochs", 180)),
            seed=int(payload.get("seed", 42)),
        )
        model.vocab = {str(k): int(v) for k, v in payload["vocab"].items()}
        model.idf = [float(x) for x in payload["idf"]]
        model.weights = [[float(w) for w in row] for row in payload["weights"]]
        model.biases = [float(b) for b in payload["biases"]]
        model.is_trained = True
        return model
