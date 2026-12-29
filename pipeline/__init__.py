"""Serverless document intelligence pipeline (local, stdlib-only build)."""

from .extract import FIELDS, extract_fields
from .generator import Document, generate_dataset, generate_document
from .handler import http_handler, process_document, run_batch
from .ocr import corrupt

__all__ = [
    "FIELDS",
    "Document",
    "corrupt",
    "extract_fields",
    "generate_dataset",
    "generate_document",
    "http_handler",
    "process_document",
    "run_batch",
]
