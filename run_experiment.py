"""Measure extraction accuracy and batch scaling. Numbers before claims.

Accuracy: 600 seeded synthetic invoices with ground truth, passed
through the OCR-corruption stand-in at stated character error rates,
then extracted. Field accuracy is exact match against truth (money in
cents, dates ISO, vendor/invoice number as strings). Document accuracy
is all seven fields exact.

Scaling: the same documents processed as a batch with 1, 2, 4, and 8
simulated function instances. Per-document OCR latency (50ms) and
cold-start cost (400ms per instance) are SIMULATED platform constants,
stated in pipeline/handler.py; the extraction itself is real. The
sequential single-instance run is the baseline for the reduction math.

Run: python3 run_experiment.py
Writes results/summary.json and prints the same numbers.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from pipeline import FIELDS, generate_dataset, process_document, run_batch

RESULTS = Path(__file__).parent / "results" / "summary.json"


def measure_accuracy(docs, cer: float) -> dict:
    per_field_correct = {f: 0 for f in FIELDS}
    per_field_present = {f: 0 for f in FIELDS}
    docs_exact = 0
    started = time.perf_counter()
    for i, doc in enumerate(docs):
        fields = process_document(doc.text, cer=cer, seed=i)
        all_exact = True
        for field in FIELDS:
            got = fields.get(field, {}).get("value")
            if got is not None:
                per_field_present[field] += 1
            if got == doc.truth[field]:
                per_field_correct[field] += 1
            else:
                all_exact = False
        docs_exact += all_exact
    elapsed = time.perf_counter() - started
    total_fields = len(docs) * len(FIELDS)
    return {
        "cer": cer,
        "documents": len(docs),
        "field_accuracy": round(sum(per_field_correct.values()) / total_fields, 4),
        "document_accuracy_all_fields_exact": round(docs_exact / len(docs), 4),
        "per_field_accuracy": {
            f: round(per_field_correct[f] / len(docs), 4) for f in FIELDS
        },
        "per_field_coverage": {
            f: round(per_field_present[f] / len(docs), 4) for f in FIELDS
        },
        "cpu_seconds_total": round(elapsed, 3),
        "cpu_ms_per_document": round(elapsed / len(docs) * 1000, 2),
    }


async def measure_scaling(docs) -> list[dict]:
    texts = [d.text for d in docs]
    runs = []
    baseline = None
    for instances in (1, 2, 4, 8):
        _, wall = await run_batch(texts, instances=instances, cer=0.02)
        if baseline is None:
            baseline = wall
        runs.append(
            {
                "instances": instances,
                "documents": len(texts),
                "wall_seconds": round(wall, 3),
                "reduction_vs_sequential_pct": round(
                    (1 - wall / baseline) * 100, 1
                ),
            }
        )
        print(
            f"instances={instances}  wall={wall:.2f}s  "
            f"reduction vs sequential={runs[-1]['reduction_vs_sequential_pct']}%"
        )
    return runs


def main() -> None:
    docs = generate_dataset(n=600, seed=42)
    accuracy = []
    for cer in (0.0, 0.01, 0.02, 0.05):
        r = measure_accuracy(docs, cer)
        accuracy.append(r)
        print(
            f"CER={cer:.0%}  field accuracy={r['field_accuracy']:.2%}  "
            f"document accuracy={r['document_accuracy_all_fields_exact']:.2%}  "
            f"cpu={r['cpu_ms_per_document']}ms/doc"
        )
        print(f"  per-field: {r['per_field_accuracy']}")

    scaling_docs = docs[:240]
    scaling = asyncio.run(measure_scaling(scaling_docs))

    summary = {
        "accuracy_runs": accuracy,
        "scaling_runs": scaling,
        "notes": (
            "Synthetic labelled invoices; OCR is a corruption stand-in at "
            "the stated CER. Scaling uses simulated platform constants "
            "(50ms OCR latency/doc, 400ms cold start/instance); see README."
        ),
    }
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {RESULTS}")


if __name__ == "__main__":
    main()
