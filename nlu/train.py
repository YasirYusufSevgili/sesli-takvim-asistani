"""NLU veri seti doğrulama, model eğitimi, değerlendirme ve hata analizi betiği."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from nlu.model import TurkishIntentClassifier
from nlu.schemas import INTENTS
from nlu.time_parser import extract_event_title, parse_time_and_slots


def load_dataset(dataset_path: str | Path) -> list[dict[str, Any]]:
    """JSONL veri setini okur ve temel şema doğrulamasını yapar."""
    path = Path(dataset_path)
    if not path.exists():
        raise FileNotFoundError(f"Veri seti bulunamadı: {path}")

    records: list[dict[str, Any]] = []
    valid_intents = set(INTENTS)

    for line_no, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no} geçersiz JSON: {exc}") from exc

        if not isinstance(row.get("text"), str) or not row["text"].strip():
            raise ValueError(f"{path}:{line_no} 'text' alanı boş olamaz.")
        if row.get("intent") not in valid_intents:
            raise ValueError(f"{path}:{line_no} geçersiz intent: {row.get('intent')}")
        if not isinstance(row.get("slots"), dict):
            raise ValueError(f"{path}:{line_no} 'slots' alanı sözlük olmalıdır.")
        records.append(row)

    if len(records) < 30:
        raise ValueError(f"Veri seti çok küçük ({len(records)} kayıt).")
    return records


def stratified_split(
    records: list[dict[str, Any]],
    val_ratio: float = 0.2,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Sınıf dengesini koruyarak eğitim ve doğrulama ayrımı yapar."""
    rng = random.Random(seed)
    by_intent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        by_intent[row["intent"]].append(row)

    train_rows: list[dict[str, Any]] = []
    val_rows: list[dict[str, Any]] = []

    for intent in sorted(by_intent.keys()):
        bucket = list(by_intent[intent])
        rng.shuffle(bucket)
        n_val = max(1, int(round(len(bucket) * val_ratio)))
        val_rows.extend(bucket[:n_val])
        train_rows.extend(bucket[n_val:])

    rng.shuffle(train_rows)
    rng.shuffle(val_rows)
    return train_rows, val_rows


def compute_classification_metrics(
    y_true: list[str],
    y_pred: list[str],
    labels: tuple[str, ...] = INTENTS,
) -> dict[str, Any]:
    """Accuracy, sınıf bazlı Precision/Recall/F1 ve hata matrisi hesaplar."""
    total = len(y_true)
    correct = sum(1 for a, b in zip(y_true, y_pred) if a == b)
    accuracy = correct / total if total else 0.0

    per_class: dict[str, dict[str, float | int]] = {}
    confusion: dict[str, dict[str, int]] = {t: {p: 0 for p in labels} for t in labels}
    for t, p in zip(y_true, y_pred):
        confusion[t][p] += 1

    f1_sum = 0.0
    for lbl in labels:
        tp = confusion[lbl][lbl]
        fp = sum(confusion[other][lbl] for other in labels if other != lbl)
        fn = sum(confusion[lbl][other] for other in labels if other != lbl)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1_sum += f1
        per_class[lbl] = {
            "support": sum(confusion[lbl].values()),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    return {
        "total": total,
        "correct": correct,
        "accuracy": round(accuracy, 4),
        "macro_f1": round(f1_sum / len(labels), 4),
        "per_class": per_class,
        "confusion": confusion,
    }


def evaluate_slot_extraction(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Saat, gün ve hatırlatma çıkarım doğruluğunu veri seti üzerinde ölçer."""
    checked = 0
    matched = 0
    mismatches: list[dict[str, Any]] = []

    for row in records:
        ref_str = row.get("reference_time", "2026-11-30T14:00:00")
        ref_dt = datetime.fromisoformat(ref_str)
        parsed = parse_time_and_slots(row["text"], reference_now=ref_dt, intent_hint=row["intent"])
        gold = row["slots"]

        slot_ok = True
        diffs: dict[str, tuple[Any, Any]] = {}
        for key in ("day_offset", "start_time", "end_time", "reminder_time"):
            if key in gold and gold[key] is not None:
                actual = getattr(parsed, key)
                if actual != gold[key]:
                    slot_ok = False
                    diffs[key] = (gold[key], actual)

        if gold.get("title"):
            extracted_title = extract_event_title(parsed.cleaned_event_text)
            if (extracted_title or "").lower() != str(gold["title"]).lower():
                slot_ok = False
                diffs["title"] = (gold["title"], extracted_title)

        checked += 1
        if slot_ok:
            matched += 1
        else:
            mismatches.append({"text": row["text"], "diffs": diffs})

    return {
        "total": checked,
        "exact_match": matched,
        "slot_accuracy": round(matched / checked if checked else 0.0, 4),
        "mismatches": mismatches[:10],
    }


def train_and_evaluate(
    dataset_path: str | Path = "dataset/calendar_commands.jsonl",
    model_output: str | Path = "artifacts/intent_model.json",
    metrics_output: str | Path = "artifacts/metrics.json",
    seed: int = 42,
    val_ratio: float = 0.2,
    strict_min_accuracy: float = 0.0,
    verbose: bool = True,
) -> tuple[TurkishIntentClassifier, dict[str, Any]]:
    """Veri setini yükler, eğitir, doğrular, diske kaydeder ve rapor üretir."""
    records = load_dataset(dataset_path)
    train_rows, val_rows = stratified_split(records, val_ratio=val_ratio, seed=seed)

    # 1. Doğrulama ölçümü için eğitim bölümünde eğit
    eval_model = TurkishIntentClassifier(seed=seed)
    eval_model.fit([r["text"] for r in train_rows], [r["intent"] for r in train_rows])

    train_preds = [eval_model.predict(r["text"])[0] for r in train_rows]
    val_preds = [eval_model.predict(r["text"])[0] for r in val_rows]
    val_top2_hits = sum(
        1
        for r in val_rows
        if r["intent"] in [lbl for lbl, _ in eval_model.predict_top_k(r["text"], k=2)]
    )
    top2_acc = round(val_top2_hits / len(val_rows), 4) if val_rows else 0.0

    train_metrics = compute_classification_metrics([r["intent"] for r in train_rows], train_preds)
    val_metrics = compute_classification_metrics([r["intent"] for r in val_rows], val_preds)
    val_metrics["top2_accuracy"] = top2_acc

    errors = []
    for row, pred in zip(val_rows, val_preds):
        if row["intent"] != pred:
            _, conf, _ = eval_model.predict(row["text"])
            errors.append(
                {
                    "text": row["text"],
                    "expected": row["intent"],
                    "predicted": pred,
                    "confidence": round(conf, 4),
                }
            )

    slot_metrics = evaluate_slot_extraction(records)

    # 2. Üretim kullanımı için tüm veri setiyle nihai modeli eğit ve kaydet
    final_model = TurkishIntentClassifier(seed=seed)
    final_model.fit([r["text"] for r in records], [r["intent"] for r in records])
    saved_model_path = final_model.save(model_output)

    sample_utterances = [
        "Takvim saat 8 9 arası maçım var 7 de bana hatırlat",
        "yarin aksam 8 9 arasi mac var 7 de hatirlat",
        "2 saat sonra ilacimi hatirlat",
        "Yarın 14 15 arası proje toplantısı ekle yarım saat önce uyar",
        "Bugünkü programımı söyle",
        "Yarınki etkinliklerimi listele",
        "Doktor randevusunu iptal et",
        "Toplantıyı saat 16:00 olarak güncelle",
    ]
    sample_predictions = []
    ref_sample = datetime(2026, 11, 30, 14, 0, 0)
    for utt in sample_utterances:
        intent, conf, _ = final_model.predict(utt)
        slots = parse_time_and_slots(utt, reference_now=ref_sample, intent_hint=intent)
        sample_predictions.append(
            {
                "text": utt,
                "intent": intent,
                "confidence": round(conf, 4),
                "title": extract_event_title(slots.cleaned_event_text),
                "day_offset": slots.day_offset,
                "start_time": slots.start_time,
                "end_time": slots.end_time,
                "reminder_time": slots.reminder_time,
            }
        )

    intent_counts = dict(Counter(r["intent"] for r in records))
    report = {
        "dataset_path": str(dataset_path),
        "total_records": len(records),
        "train_size": len(train_rows),
        "val_size": len(val_rows),
        "vocab_size": len(final_model.vocab),
        "intent_distribution": intent_counts,
        "train_metrics": train_metrics,
        "val_metrics": val_metrics,
        "slot_metrics": slot_metrics,
        "validation_errors": errors,
        "sample_predictions": sample_predictions,
        "model_path": str(saved_model_path),
    }

    metrics_path = Path(metrics_output)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if verbose:
        _print_report(report)

    if strict_min_accuracy > 0 and val_metrics["accuracy"] < strict_min_accuracy:
        raise SystemExit(
            f"Doğrulama doğruluğu ({val_metrics['accuracy']:.4f}) eşik değerinin "
            f"({strict_min_accuracy:.4f}) altında kaldı!"
        )

    return final_model, report


def _print_report(report: dict[str, Any]) -> None:
    print("=" * 72)
    print("Türkçe NLU Model Eğitim ve Değerlendirme Raporu")
    print("=" * 72)
    print(f"Veri Seti       : {report['dataset_path']} ({report['total_records']} örnek)")
    print(f"Eğitim / Doğr.  : {report['train_size']} / {report['val_size']} (Öznitelik Dağarcığı: {report.get('vocab_size', 0)})")
    print(f"Eğitim Accuracy : {report['train_metrics']['accuracy']:.4f} (Macro-F1: {report['train_metrics']['macro_f1']:.4f})")
    print(f"Doğr.  Accuracy : {report['val_metrics']['accuracy']:.4f} (Macro-F1: {report['val_metrics']['macro_f1']:.4f}, Top-2: {report['val_metrics'].get('top2_accuracy', 0.0):.4f})")
    print(f"Slot Doğruluğu  : {report['slot_metrics']['slot_accuracy']:.4f} ({report['slot_metrics']['exact_match']}/{report['slot_metrics']['total']})")
    print("-" * 72)
    print("Sınıf Bazlı Doğrulama Metrikleri:")
    for intent, m in report["val_metrics"]["per_class"].items():
        print(f"  {intent:<25} sup={m['support']:<3} P={m['precision']:.2f} R={m['recall']:.2f} F1={m['f1']:.2f}")

    if report["validation_errors"]:
        print("-" * 72)
        print("Hata Analizi (Doğrulama Hataları):")
        for err in report["validation_errors"]:
            print(f"  - \"{err['text']}\" | beklenen={err['expected']} tahmin={err['predicted']} ({err['confidence']})")
    else:
        print("-" * 72)
        print("Hata Analizi: Doğrulama kümesinde yanlış sınıflandırılan örnek yok.")

    if report["slot_metrics"]["mismatches"]:
        print("-" * 72)
        print("Slot Ayrıştırma Uyuşmazlıkları (ilk 10):")
        for mm in report["slot_metrics"]["mismatches"]:
            print(f"  - \"{mm['text']}\" -> {mm['diffs']}")

    print("-" * 72)
    print("Örnek Tahminler:")
    for sp in report["sample_predictions"]:
        print(
            f"  * \"{sp['text']}\"\n"
            f"    intent={sp['intent']} ({sp['confidence']}) | title={sp['title']} | "
            f"day={sp['day_offset']} | {sp['start_time']}-{sp['end_time']} | rem={sp['reminder_time']}"
        )
    print("=" * 72)
    print(f"Model kaydedildi: {report['model_path']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Türkçe Takvim NLU modelini eğit ve değerlendir.")
    parser.add_argument("--dataset", default="dataset/calendar_commands.jsonl", help="JSONL veri seti yolu")
    parser.add_argument("--output", default="artifacts/intent_model.json", help="Çıktı model dosya yolu")
    parser.add_argument("--metrics", default="artifacts/metrics.json", help="Değerlendirme metrikleri dosya yolu")
    parser.add_argument("--seed", type=int, default=42, help="Rastgelelik tohumu")
    parser.add_argument("--val-ratio", type=float, default=0.2, help="Doğrulama bölümü oranı")
    parser.add_argument(
        "--strict-min-accuracy",
        type=float,
        default=0.0,
        help="Doğrulama doğruluğu bu değerin altındaysa hata kodu ile çık",
    )
    args = parser.parse_args(argv)

    train_and_evaluate(
        dataset_path=args.dataset,
        model_output=args.output,
        metrics_output=args.metrics,
        seed=args.seed,
        val_ratio=args.val_ratio,
        strict_min_accuracy=args.strict_min_accuracy,
        verbose=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
