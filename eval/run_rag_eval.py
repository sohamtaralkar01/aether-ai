"""Reproducible 30-question Hindi / English / Hinglish retrieval evaluation script."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.services.rag.retriever import _bm25_scores  # noqa: E402


def main() -> None:
    dataset_path = ROOT / "eval" / "bilingual_rag_eval.json"
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    corpus = data["corpus"]
    doc_ids = [d["id"] for d in corpus]
    doc_texts = [d["text"] for d in corpus]
    questions = data["questions"]

    hits_at_1 = 0
    hits_at_3 = 0
    rr_sum = 0.0
    by_lang: dict[str, dict[str, float]] = {}

    for q in questions:
        scores = _bm25_scores(q["query"], doc_texts)
        ranked = [doc_ids[i] for i in sorted(range(len(doc_ids)), key=lambda i: scores[i], reverse=True)]
        expected = q["expected_doc"]
        rank = ranked.index(expected) + 1 if expected in ranked else 999
        lang = q["lang"]
        by_lang.setdefault(lang, {"count": 0, "hit1": 0, "hit3": 0, "rr": 0.0})
        by_lang[lang]["count"] += 1
        if rank == 1:
            hits_at_1 += 1
            by_lang[lang]["hit1"] += 1
        if rank <= 3:
            hits_at_3 += 1
            by_lang[lang]["hit3"] += 1
        rr = (1.0 / rank) if rank <= len(doc_ids) else 0.0
        rr_sum += rr
        by_lang[lang]["rr"] += rr

    total = len(questions)
    report = {
        "total_questions": total,
        "retriever": "bm25_devanagari_latin_v1",
        "hit_at_1": round(hits_at_1 / total, 4),
        "hit_at_3": round(hits_at_3 / total, 4),
        "mrr": round(rr_sum / total, 4),
        "by_language": {
            lang: {
                "count": int(stats["count"]),
                "hit_at_1": round(stats["hit1"] / stats["count"], 4),
                "hit_at_3": round(stats["hit3"] / stats["count"], 4),
                "mrr": round(stats["rr"] / stats["count"], 4),
            }
            for lang, stats in by_lang.items()
        },
    }
    out_path = ROOT / "eval" / "latest_scores.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
