import asyncio
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline import (  # noqa: E402
    corrupt,
    extract_fields,
    generate_dataset,
    generate_document,
    http_handler,
    process_document,
    run_batch,
)

SAMPLE = """Acme Industrial Co
INVOICE
Invoice Number: INV-2024-5506
Invoice Date: 05/06/2026
Due Date: 06/05/2026

  Freight surcharge            USD 1935.61

Subtotal: USD 1935.61
Tax: USD 0.00
Total Due: USD 1935.61
"""


def test_generator_truth_is_consistent():
    doc = generate_document(random.Random(1), 0)
    t = doc.truth
    assert t["subtotal_cents"] + t["tax_cents"] == t["total_cents"]
    assert t["invoice_number"] in doc.text
    assert t["vendor"] in doc.text


def test_clean_extraction_exact():
    fields = extract_fields(SAMPLE)
    assert fields["vendor"]["value"] == "Acme Industrial Co"
    assert fields["invoice_number"]["value"] == "INV-2024-5506"
    assert fields["invoice_date"]["value"] == "2026-05-06"
    assert fields["due_date"]["value"] == "2026-06-05"
    assert fields["subtotal_cents"]["value"] == 193561
    assert fields["tax_cents"]["value"] == 0
    assert fields["total_cents"]["value"] == 193561


def test_ocr_corruption_is_seeded_and_bounded():
    a = corrupt(SAMPLE, cer=0.05, seed=3)
    b = corrupt(SAMPLE, cer=0.05, seed=3)
    assert a == b
    assert a != SAMPLE
    assert corrupt(SAMPLE, cer=0.0, seed=3) == SAMPLE


def test_extraction_survives_light_ocr_noise():
    fields = process_document(SAMPLE, cer=0.01, seed=3)
    assert fields["total_cents"]["value"] == 193561
    assert fields["invoice_number"]["value"] == "INV-2024-5506"


def test_money_validation_repairs_total_with_flag():
    broken = SAMPLE.replace("Total Due: USD 1935.61", "Total Due: USD 1935.99")
    fields = extract_fields(broken)
    assert fields["total_cents"]["value"] == 193561
    assert "repaired_from_subtotal_plus_tax" in fields["total_cents"]["flags"]


def test_tax_rate_not_read_as_money():
    text = SAMPLE.replace("Tax: USD 0.00", "Sales Tax (8.25%): USD 159.69").replace(
        "Total Due: USD 1935.61", "Total Due: USD 2095.30"
    )
    fields = extract_fields(text)
    assert fields["tax_cents"]["value"] == 15969


def test_handler_contract():
    ok = http_handler({"document_text": SAMPLE})
    assert ok["status"] == 200
    assert ok["body"]["fields"]["total_cents"]["value"] == 193561
    bad = http_handler({})
    assert bad["status"] == 400


def test_accuracy_on_labelled_set():
    docs = generate_dataset(n=120, seed=11)
    correct = total = 0
    for i, doc in enumerate(docs):
        fields = process_document(doc.text, cer=0.01, seed=i)
        for field, truth in doc.truth.items():
            total += 1
            correct += fields.get(field, {}).get("value") == truth
    assert correct / total > 0.85


def test_batch_scaling_runs_and_preserves_order():
    docs = generate_dataset(n=24, seed=5)
    texts = [d.text for d in docs]
    results, wall = asyncio.run(run_batch(texts, instances=4, cer=0.0))
    assert wall > 0
    assert len(results) == 24
    for result, doc in zip(results, docs):
        assert result["invoice_number"]["value"] == doc.truth["invoice_number"]
