"""Seeded synthetic invoice generator with ground-truth labels.

Documents are synthetic and labelled as such. Three layout templates,
varied date/money formats, and varied label wording ("Invoice Date",
"Issued", "Date of issue"...) so extraction has to generalize a little
instead of matching one fixed form. Ground truth is returned alongside
the rendered text so accuracy is measured, never asserted.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

VENDORS = [
    "Northwind Supplies LLC",
    "Acme Industrial Co",
    "BluePeak Logistics Inc",
    "Harbor & Finch LLP",
    "Summit Office Group",
    "CedarWorks Manufacturing",
    "Brightline Media LLC",
    "Pioneer Foods Inc",
    "Atlas Hardware Supply",
    "Willow Creek Consulting",
]

ITEMS = [
    "Consulting hours",
    "Freight surcharge",
    "Office supplies",
    "Equipment rental",
    "Software subscription",
    "Maintenance visit",
    "Packaging materials",
    "Delivery service",
    "Training session",
    "Storage fees",
]

DATE_LABELS = ["Invoice Date", "Issued", "Date of issue", "Billing Date"]
DUE_LABELS = ["Due Date", "Payment Due", "Due by"]
TOTAL_LABELS = ["Total Due", "Amount Due", "Grand Total", "Balance Due"]
SUBTOTAL_LABELS = ["Subtotal", "Sub-total", "Net Amount"]
TAX_LABELS = ["Tax", "Sales Tax", "VAT"]


@dataclass
class Document:
    text: str
    truth: dict  # field -> normalized value (money in cents, dates ISO)


def _fmt_money(cents: int, style: int) -> str:
    dollars = cents / 100
    if style == 0:
        return f"${dollars:,.2f}"
    if style == 1:
        return f"{dollars:,.2f} USD"
    return f"USD {dollars:.2f}"


def _fmt_date(d: date, style: int) -> str:
    if style == 0:
        return d.isoformat()
    if style == 1:
        return d.strftime("%m/%d/%Y")
    return d.strftime("%b %d, %Y")


def generate_document(rng: random.Random, index: int) -> Document:
    vendor = rng.choice(VENDORS)
    invoice_number = f"INV-{rng.randint(2024, 2026)}-{rng.randint(1000, 9999)}"
    issued = date(2026, 1, 1) + timedelta(days=rng.randint(0, 330))
    due = issued + timedelta(days=rng.choice([14, 30, 30, 45]))
    n_items = rng.randint(1, 4)
    items = []
    subtotal = 0
    for _ in range(n_items):
        amount = rng.randint(500, 200_000)
        items.append((rng.choice(ITEMS), amount))
        subtotal += amount
    tax_rate = rng.choice([0.0, 0.05, 0.0825, 0.10])
    tax = round(subtotal * tax_rate)
    total = subtotal + tax

    money_style = rng.randint(0, 2)
    date_style = rng.randint(0, 2)
    template = rng.randint(0, 2)
    dl, due_l = rng.choice(DATE_LABELS), rng.choice(DUE_LABELS)
    sl, tl, tot_l = (
        rng.choice(SUBTOTAL_LABELS),
        rng.choice(TAX_LABELS),
        rng.choice(TOTAL_LABELS),
    )
    item_lines = [
        f"  {name:<28} {_fmt_money(amount, money_style)}"
        for name, amount in items
    ]

    if template == 0:
        lines = [
            vendor,
            "INVOICE",
            f"Invoice Number: {invoice_number}",
            f"{dl}: {_fmt_date(issued, date_style)}",
            f"{due_l}: {_fmt_date(due, date_style)}",
            "",
            *item_lines,
            "",
            f"{sl}: {_fmt_money(subtotal, money_style)}",
            f"{tl}: {_fmt_money(tax, money_style)}",
            f"{tot_l}: {_fmt_money(total, money_style)}",
        ]
    elif template == 1:
        lines = [
            f"{vendor}  |  Invoice {invoice_number}",
            f"{dl} {_fmt_date(issued, date_style)}   {due_l} {_fmt_date(due, date_style)}",
            "-" * 48,
            *item_lines,
            "-" * 48,
            f"{sl}  {_fmt_money(subtotal, money_style)}",
            f"{tl} ({tax_rate * 100:g}%)  {_fmt_money(tax, money_style)}",
            f"{tot_l}  {_fmt_money(total, money_style)}",
        ]
    else:
        lines = [
            "INVOICE",
            f"From: {vendor}",
            f"Invoice #: {invoice_number}",
            f"{dl}: {_fmt_date(issued, date_style)}",
            f"{due_l}: {_fmt_date(due, date_style)}",
            "Items:",
            *item_lines,
            f"{sl}: {_fmt_money(subtotal, money_style)}",
            f"{tl}: {_fmt_money(tax, money_style)}",
            f"{tot_l}: {_fmt_money(total, money_style)}",
            "Thank you for your business.",
        ]

    truth = {
        "vendor": vendor,
        "invoice_number": invoice_number,
        "invoice_date": issued.isoformat(),
        "due_date": due.isoformat(),
        "subtotal_cents": subtotal,
        "tax_cents": tax,
        "total_cents": total,
    }
    return Document(text="\n".join(lines), truth=truth)


def generate_dataset(n: int = 600, seed: int = 42) -> list[Document]:
    rng = random.Random(seed)
    return [generate_document(rng, i) for i in range(n)]
