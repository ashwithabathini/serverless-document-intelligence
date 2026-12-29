"""Serverless-style function handler + local autoscaling runner.

The handler mirrors an Azure Functions HTTP trigger shape: one stateless
function, JSON in, JSON out, no server to manage. Locally it runs
in-process; in production the same `process_document` body deploys as
the function and the platform scales instances with load.

What is real: the extraction pipeline and the handler contract.
What is simulated: platform behaviour. Cold-start cost and per-document
OCR service latency are modelled with explicit constants (labelled
SIMULATED below) because no Azure account is available here. The
concurrency experiment therefore shows how the architecture scales
under those stated assumptions, not measured Azure performance.
"""

from __future__ import annotations

import asyncio
import time

from .extract import extract_fields
from .ocr import corrupt

# SIMULATED platform constants (assumptions, not measurements):
SIMULATED_OCR_LATENCY_S = 0.050  # OCR service round-trip per document
SIMULATED_COLD_START_S = 0.400  # first call on a fresh instance


def process_document(document_text: str, cer: float = 0.0, seed: int = 0) -> dict:
    """One document end to end: OCR stage, extraction, structured output."""
    ocr_text = corrupt(document_text, cer=cer, seed=seed) if cer > 0 else document_text
    fields = extract_fields(ocr_text)
    return {
        field: {
            "value": data["value"],
            "confidence": round(data["confidence"], 2),
            "flags": data["flags"],
        }
        for field, data in sorted(fields.items())
    }


def http_handler(request: dict) -> dict:
    """Azure Functions-shaped HTTP handler: {document_text} -> {fields}."""
    text = request.get("document_text")
    if not isinstance(text, str) or not text.strip():
        return {"status": 400, "body": {"error": "document_text is required"}}
    fields = process_document(
        text, cer=float(request.get("cer", 0.0)), seed=int(request.get("seed", 0))
    )
    return {"status": 200, "body": {"fields": fields}}


async def _instance_worker(
    queue: asyncio.Queue, results: list, cer: float
) -> None:
    """One simulated function instance: cold start once, then warm."""
    await asyncio.sleep(SIMULATED_COLD_START_S)  # SIMULATED cold start
    while True:
        item = await queue.get()
        if item is None:
            queue.task_done()
            return
        index, text = item
        await asyncio.sleep(SIMULATED_OCR_LATENCY_S)  # SIMULATED OCR call
        results[index] = process_document(text, cer=cer, seed=index)
        queue.task_done()


async def run_batch(
    texts: list[str], instances: int, cer: float = 0.02
) -> tuple[list, float]:
    """Process a batch with `instances` concurrent simulated instances.

    instances=1 is the sequential baseline; more instances model the
    platform autoscaling out under load. Returns (results, wall_seconds).
    """
    queue: asyncio.Queue = asyncio.Queue()
    results: list = [None] * len(texts)
    started = time.perf_counter()
    workers = [
        asyncio.ensure_future(_instance_worker(queue, results, cer))
        for _ in range(instances)
    ]
    for index, text in enumerate(texts):
        queue.put_nowait((index, text))
    for _ in range(instances):
        queue.put_nowait(None)
    await asyncio.gather(*workers)
    return results, time.perf_counter() - started
