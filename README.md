# Serverless Document Intelligence API

An event-driven document extraction pipeline: invoice text in, structured
fields with confidence scores out, behind a serverless-style HTTP handler.
Accuracy is measured on a labelled synthetic set under OCR noise, and
batch scaling is measured against a sequential baseline.

Built by Ashwitha Bathini. Collaborator: Shajahan Mohammed, engineering
review and validation.

## Architecture

```
document ──► OCR stage ──► extraction ──► validation ──► structured JSON
                              │              │
                    label-anchored     subtotal + tax
                    candidates,        == total check,
                    fuzzy labels,      vendor-master
                    typed parsers      snapping

handler: stateless function, JSON in / JSON out (Azure Functions shape)
batch:   N concurrent instances, platform-style autoscaling
frontend: demo page calling the same handler contract
```

- **Generator** (`pipeline/generator.py`): seeded synthetic invoices,
  three layout templates, varied label wording and date/money formats,
  with ground-truth labels for seven fields (vendor, invoice number,
  invoice date, due date, subtotal, tax, total).
- **OCR stage** (`pipeline/ocr.py`): see stand-ins below.
- **Extraction** (`pipeline/extract.py`): line segmentation,
  label-anchored candidate detection with fuzzy label matching (an
  OCR-garbled "Tota1 Due" still anchors), typed parsers with
  OCR-confusion repair inside numeric tokens (O→0, l→1, S→5, B→8),
  cross-field validation (subtotal + tax must equal total; the odd one
  out is repaired and flagged, never silently overwritten), and
  vendor-master snapping.
- **Handler** (`pipeline/handler.py`): Azure Functions-shaped HTTP
  handler plus a local batch runner with simulated instances.

## What is real, what is a stand-in

- **Real here:** the extraction pipeline, validation logic, handler
  contract, accuracy measurement against ground truth, and the
  concurrency structure of the batch runner.
- **OCR is a stand-in:** no OCR engine runs in this repo. Documents pass
  through a seeded corruption model (digit/letter confusions, dropped
  characters, spacing glitches) at a stated character error rate (CER).
  In production this stage is a document-intelligence service behind the
  same text-in/text-out interface.
- **Extractor is not a Transformer:** it is a rule/context scorer. The
  production design swaps the candidate stage for a document-understanding
  model behind the same interface; what is measured here is this
  extractor.
- **Platform is simulated:** per-document OCR latency (50 ms) and
  cold-start cost (400 ms per instance) are stated assumptions in
  `pipeline/handler.py`, not measured Azure performance. Scaling numbers
  show how the architecture behaves under those assumptions.
- **Frontend** (`frontend/index.html`) is a minimal vanilla-JS demo page
  calling the handler contract; the production frontend is React and
  TypeScript.
- **Data:** synthetic invoices only. No real documents.

## Measured results

600 labelled invoices, exact-match field accuracy (money in cents, dates
ISO). Reproduce with `python3 run_experiment.py`
(writes `results/summary.json`).

| OCR noise (CER) | Field accuracy | All-7-fields-exact documents |
|---|---|---|
| 0% (clean text) | 100.00% | 100.00% |
| 1% | 94.29% | 69.00% |
| 2% | 88.48% | 46.17% |
| 5% | 74.38% | 16.00% |

Per-field accuracy at 2% CER: vendor 93.0%, invoice number 86.5%,
invoice date 86.2%, due date 80.8%, subtotal 91.3%, tax 94.3%,
total 87.2%. Extraction itself costs about 1.9 ms of CPU per document.

Read plainly: field accuracy clears 92% at 1% CER and falls to 88.5% at
2% CER, and whole-document exactness drops much faster than field
accuracy. That gap is the honest headline: per-field numbers flatter,
and a production system needs the confidence flags and validation
repairs to route the uncertain remainder to review.

**Batch scaling** (240 documents, simulated platform constants above):

| Instances | Wall time | Reduction vs sequential |
|---|---|---|
| 1 (sequential baseline) | 13.00 s | — |
| 2 | 6.72 s | 48.3% |
| 4 | 3.57 s | 72.5% |
| 8 | 2.01 s | 84.5% |

Under the stated latency assumptions, four concurrent instances cut
batch wall time by about 72% against sequential processing; cold starts
are included in every run.

## Run it

```bash
python3 run_experiment.py        # accuracy + scaling measurements
python3 -m pytest -q             # 9 tests
```

Standard library only. No services, no API keys. Open
`frontend/index.html` for the demo page (needs a deployed endpoint to
return live results).

## Limitations

- Synthetic invoices with three templates; real document variety
  (scans, skew, stamps, handwriting) is not represented.
- OCR corruption is a character-level model, not a real OCR engine's
  error distribution.
- Extractor is rule/context-based; layout-heavy documents would need the
  model stage described above.
- Scaling constants are assumptions; real cold-start and OCR latency
  vary by plan, region, and document size.
