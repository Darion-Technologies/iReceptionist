"""Matching screen, print and PDF presentations of stored billing records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from io import BytesIO
from pathlib import Path
from threading import Lock
from urllib.parse import quote

import reportlab
import segno
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from ireceptionist.integrations.billing_storage import (
    PLAN_CATALOG,
    InvoiceRecord,
    SubscriptionRecord,
)
from ireceptionist.integrations.cashfree_client import (
    build_upi_payment_uri,
    render_upi_qr_data_uri,
)

INK = "#161b2d"
MUTED = "#475569"
RULE = "#dbe1ee"
WASH = "#f4f6fb"
ACCENT = "#404bcb"
BRAND_ACCENT = "#5162f6"
PDF_REGULAR = "InvoiceSans"
PDF_BOLD = "InvoiceSans-Bold"
_PDF_BUILD_LOCK = Lock()
_FONT_DIRECTORY = Path(reportlab.__file__).with_name("fonts")
pdfmetrics.registerFont(TTFont(PDF_REGULAR, str(_FONT_DIRECTORY / "Vera.ttf")))
pdfmetrics.registerFont(TTFont(PDF_BOLD, str(_FONT_DIRECTORY / "VeraBd.ttf")))
STATUS_LABEL = {
    "draft": "Draft",
    "issued": "Payment due",
    "paid": "Paid",
    "void": "Void",
}
TOTAL_LABEL = {
    "draft": "Draft total",
    "issued": "Amount due",
    "paid": "Amount paid",
    "void": "Voided total",
}


def _format_date(value: str) -> str:
    try:
        return date.fromisoformat(value[:10]).strftime("%d %b %Y")
    except ValueError:
        return value or "—"


@dataclass(frozen=True)
class _InvoiceDocument:
    invoice: InvoiceRecord
    title: str
    supplier_name: str
    supplier_tax: str
    customer_name: str
    customer_tax: str
    description: str
    charges: tuple[tuple[str, float | Decimal], ...]
    payment_reference: str
    upi_id: str
    upi_uri: str

    @property
    def status_label(self) -> str:
        if self.invoice.status == "issued" and self.invoice.upi_utr:
            return "Payment under review"
        return STATUS_LABEL[self.invoice.status]

    @property
    def total_label(self) -> str:
        return TOTAL_LABEL[self.invoice.status]

    @property
    def period(self) -> str:
        return f"{_format_date(self.invoice.period_start)} to {_format_date(self.invoice.period_end)}"


def build_invoice_document(
    *,
    invoice: InvoiceRecord,
    subscription: SubscriptionRecord | None,
    agency_name: str,
    supplier_name: str,
    supplier_gstin: str,
    supplier_state_code: str,
    upi_id: str = "",
    upi_payee_name: str = "",
) -> _InvoiceDocument:
    supplier_gstin = supplier_gstin.strip()
    client_gstin = subscription.gstin.strip() if subscription else ""
    has_gst = bool(supplier_gstin) or invoice.gst_inr > 0
    taxes: tuple[tuple[str, float | Decimal], ...]
    if not has_gst:
        taxes = (("GST", invoice.gst_inr),)
    elif client_gstin and client_gstin[:2] == supplier_state_code:
        gst = Decimal(str(invoice.gst_inr)).quantize(Decimal("0.01"))
        central = (gst / 2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        taxes = (("CGST @ 9%", central), ("SGST @ 9%", gst - central))
    else:
        taxes = (("IGST @ 18%", invoice.gst_inr),)

    plan = PLAN_CATALOG.get(invoice.plan_code) or (
        PLAN_CATALOG.get(subscription.plan_code) if subscription else None
    )
    description = (
        f"{plan['name']} subscription and metered usage"
        if plan
        else "Subscription and metered usage"
    )
    payment_reference = invoice.cashfree_payment_id or (
        f"UTR {invoice.upi_utr}" if invoice.upi_utr else ""
    )

    # Only collectible invoices without an already-submitted reference offer payment.
    upi_uri = ""
    upi_id = upi_id.strip()
    if (
        invoice.status == "issued"
        and not invoice.upi_utr
        and upi_id
        and invoice.total_inr >= 1
    ):
        upi_uri = build_upi_payment_uri(
            upi_id=upi_id,
            payee_name=upi_payee_name or supplier_name,
            amount_inr=invoice.total_inr,
            transaction_note=f"iReceptionist {invoice.invoice_number}",
            transaction_ref=invoice.invoice_number.replace("/", "-"),
        )

    return _InvoiceDocument(
        invoice=invoice,
        title="Tax invoice" if has_gst else "Bill of supply",
        supplier_name=supplier_name,
        supplier_tax=f"GSTIN {supplier_gstin}"
        if supplier_gstin
        else "GST registration: Unregistered",
        customer_name=agency_name,
        customer_tax=f"GSTIN {client_gstin}" if client_gstin else "GSTIN not provided",
        description=description,
        charges=(("Subtotal", invoice.subtotal_inr), *taxes),
        payment_reference=payment_reference,
        upi_id=upi_id,
        upi_uri=upi_uri,
    )


def render_gst_invoice_html(document: _InvoiceDocument) -> str:
    invoice = document.invoice
    status_class = (
        "review" if document.status_label == "Payment under review" else invoice.status
    )
    reference = (
        f'<p class="detail-label">Payment reference</p><p class="value">{escape(document.payment_reference)}</p>'
        if document.payment_reference
        else ""
    )
    payment = ""
    if document.upi_uri:
        payment = f"""
        <section class="payment" aria-labelledby="payment-title">
          <img src="{escape(render_upi_qr_data_uri(document.upi_uri))}" alt="Scan to pay this invoice with UPI" width="120" height="120">
          <div>
            <h2 id="payment-title">Pay with UPI</h2>
            <p class="value">{escape(document.upi_id)}</p>
            <p>After paying, submit the UTR in your workspace.</p>
            <a class="screen-only payment-link" href="{escape(document.upi_uri)}">Open UPI app</a>
          </div>
        </section>"""
    rows = "".join(
        f'<tr><th scope="row">{label}</th><td>₹{amount:,.2f}</td></tr>'
        for label, amount in document.charges
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{document.title} {escape(invoice.invoice_number)} | iReceptionist</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: clamp(12px, 4vw, 42px); background: {WASH}; color: {INK};
      font: 14px/1.55 system-ui, sans-serif; }}
    h1, h2, p, dl, dd {{ margin: 0; }}
    h1 {{ font-size: clamp(28px, 5vw, 42px); line-height: 1.08; letter-spacing: -.045em; }}
    h2 {{ font-size: 14px; font-weight: 650; }}
    a {{ color: #303ca5; }}
    a:focus-visible, button:focus-visible {{ outline: 3px solid {ACCENT}; outline-offset: 3px; }}
    .toolbar, .sheet {{ max-width: 780px; margin-inline: auto; }}
    .toolbar {{ display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; margin-bottom: 12px; }}
    .button {{ display: inline-flex; align-items: center; min-height: 44px; padding: 7px 15px;
      border: 1px solid {RULE}; border-radius: 6px; background: white; color: {INK}; font: inherit;
      font-weight: 650; text-decoration: none; cursor: pointer; }}
    .primary {{ color: white; background: #3945be; border-color: #3945be; }}
    .sheet {{ background: white; border: 1px solid {RULE}; border-top: 4px solid {ACCENT};
      border-radius: 8px; padding: clamp(16px, 5vw, 46px); overflow-wrap: anywhere; }}
    .header {{ display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 18px; }}
    .brand {{ display: inline-flex; align-items: center; gap: 7px; font-size: 17px; font-weight: 720;
      letter-spacing: -.04em; margin-bottom: 22px; }}
    .brand img {{ display: block; }}
    .number {{ margin-top: 7px; color: {MUTED}; font-weight: 600; }}
    .status {{ align-self: flex-start; padding: 5px 11px; border: 1px solid {RULE}; border-radius: 6px;
      font-weight: 650; background: {WASH}; }}
    .paid {{ background: #e9f7ef; color: #155b37; border-color: #bce2cb; }}
    .issued, .review {{ background: #fff5de; color: #794706; border-color: #ebd6a0; }}
    .void {{ background: #fff1f1; color: #902929; border-color: #edc5c5; }}
    .details, .parties {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px 24px;
      border-top: 1px solid {RULE}; padding-top: 18px; margin-top: 24px; }}
    .detail-label, .subline, .payment p {{ color: {MUTED}; }}
    .detail-label {{ font-size: 12px; margin-bottom: 2px; }}
    .value {{ font-weight: 650; }}
    .parties h2 {{ margin-bottom: 5px; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 25px; }}
    .items {{ table-layout: fixed; }}
    .items th:last-child {{ width: min(38%, 160px); }}
    th, td {{ text-align: left; padding: 10px 12px; }}
    th:last-child, td:last-child {{ text-align: right; }}
    td:last-child {{ white-space: nowrap; font-variant-numeric: tabular-nums; }}
    .items thead {{ background: {WASH}; }}
    .items tbody {{ border-bottom: 1px solid {RULE}; }}
    .items td {{ vertical-align: top; }}
    .summary {{ width: min(100%, 340px); margin: 12px 0 0 auto; }}
    .summary th {{ text-align: left; font-weight: 500; }}
    .summary th, .summary td {{ padding-block: 6px; }}
    .summary .total {{ border-top: 2px solid {ACCENT}; }}
    .summary .total th, .summary .total td {{ padding-block: 12px; font-size: clamp(15px, 3vw, 20px); font-weight: 720; }}
    .settlement {{ margin-top: 16px; }}
    .payment {{ display: flex; align-items: center; flex-wrap: wrap; gap: 16px; margin-top: 24px;
      padding: 14px; border: 1px solid {RULE}; border-radius: 6px; break-inside: avoid; }}
    .payment-link {{ display: inline-flex; align-items: center; min-height: 44px; font-weight: 650; text-underline-offset: 3px; }}
    .payment img {{ display: block; }}
    @media screen and (max-width: 420px) {{
      .details, .parties {{ grid-template-columns: minmax(0, 1fr); }}
      th, td {{ padding-inline: 7px; }}
      .items th:last-child {{ width: 42%; }}
    }}
    @page {{ size: A4; margin: 15mm; }}
    @media print {{
      body {{ padding: 0; background: white; }}
      .sheet {{ padding: 12px 0 0; max-width: none; border-width: 2px 0 0; border-radius: 0; }}
      .screen-only {{ display: none !important; }}
      .header, .details, .parties, table {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar screen-only">
    <button class="button" type="button" onclick="window.print()">Print</button>
    <a class="button primary" href="/api/v1/invoices/{quote(invoice.id, safe="")}/receipt?format=pdf">Download PDF</a>
  </div>
  <main class="sheet">
    <header class="header">
      <div>
        <div class="brand"><img src="/favicon.svg" alt="" width="25" height="25"> ireceptionist</div>
        <h1>{document.title}</h1>
        <p class="number">{escape(invoice.invoice_number)}</p>
      </div>
      <span class="status {status_class}">{document.status_label}</span>
    </header>
    <dl class="details">
      <div><dt class="detail-label">Invoice date</dt><dd>{_format_date(invoice.created_at.date().isoformat())}</dd></div>
      <div><dt class="detail-label">Billing period</dt><dd>{escape(document.period)}</dd></div>
    </dl>
    <div class="parties">
      <section aria-labelledby="supplier-heading">
        <h2 id="supplier-heading">Supplier</h2>
        <p class="value">{escape(document.supplier_name)}</p>
        <p class="subline">{escape(document.supplier_tax)}</p>
      </section>
      <section aria-labelledby="buyer-heading">
        <h2 id="buyer-heading">Billed to</h2>
        <p class="value">{escape(document.customer_name)}</p>
        <p class="subline">{escape(document.customer_tax)}</p>
        <p class="subline">Workspace ID {escape(invoice.client_id)}</p>
      </section>
    </div>
    <table class="items" aria-label="Invoice line items">
      <thead><tr><th scope="col">Description</th><th scope="col">Amount (INR)</th></tr></thead>
      <tbody><tr>
        <td><strong>{escape(document.description)}</strong><br><span class="subline">iReceptionist · SAC 998314</span></td>
        <td>₹{invoice.subtotal_inr:,.2f}</td>
      </tr></tbody>
    </table>
    <table class="summary" aria-label="Invoice totals">
      <tbody>{rows}</tbody>
      <tfoot><tr class="total"><th scope="row">{document.total_label}</th><td>₹{invoice.total_inr:,.2f}</td></tr></tfoot>
    </table>
    {f'<div class="settlement">{reference}</div>' if reference else ""}
    {payment}
  </main>
</body>
</html>
"""


def _pdf_logo() -> Drawing:
    mark = Drawing(24, 24)
    # Geometry matches the waveform in the site favicon.
    for x, y, width, height, color in (
        (2.5, 9, 2.6, 6, "#131313"),
        (7, 5, 2.6, 14, BRAND_ACCENT),
        (11.5, 2.5, 2.6, 19, "#131313"),
        (16, 6.5, 2.6, 11, BRAND_ACCENT),
        (20.5, 9.5, 2.2, 5, "#131313"),
    ):
        mark.add(
            Rect(
                x,
                24 - y - height,
                width,
                height,
                rx=width / 2,
                ry=width / 2,
                fillColor=colors.HexColor(color),
                strokeColor=None,
            )
        )
    return mark


def _pdf_upi_qr(uri: str) -> Drawing:
    qr = segno.make(uri, error="m")
    side = 92
    size = qr.symbol_size(scale=1, border=4)[0]
    cell = side / size
    drawing = Drawing(side, side)
    drawing.add(Rect(0, 0, side, side, fillColor=colors.white, strokeColor=None))
    for row, modules in enumerate(qr.matrix_iter(border=4)):
        for col, dark in enumerate(modules):
            if dark:
                drawing.add(
                    Rect(
                        col * cell,
                        side - (row + 1) * cell,
                        cell,
                        cell,
                        fillColor=colors.black,
                        strokeColor=None,
                    )
                )
    return drawing


def render_gst_invoice_pdf(document: _InvoiceDocument) -> bytes:
    invoice = document.invoice
    output = BytesIO()
    pdf = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=42,
        rightMargin=42,
        topMargin=39,
        bottomMargin=42,
        title=f"{document.title} {invoice.invoice_number}",
        author=document.supplier_name,
        subject="iReceptionist billing",
    )
    width = pdf.width - 12  # The default frame has six points of padding on each side.
    styles = {
        "brand": ParagraphStyle(
            "brand", fontName=PDF_BOLD, fontSize=15, leading=19, textColor=INK
        ),
        "title": ParagraphStyle(
            "title", fontName=PDF_BOLD, fontSize=32, leading=36, textColor=INK
        ),
        "text": ParagraphStyle(
            "text", fontName=PDF_REGULAR, fontSize=10.5, leading=15, textColor=INK
        ),
        "label": ParagraphStyle(
            "label", fontName=PDF_BOLD, fontSize=10, leading=15, textColor=INK
        ),
        "note": ParagraphStyle(
            "note", fontName=PDF_REGULAR, fontSize=10, leading=14, textColor=MUTED
        ),
        "amount": ParagraphStyle(
            "amount",
            fontName=PDF_REGULAR,
            fontSize=10.5,
            leading=15,
            alignment=TA_RIGHT,
            textColor=INK,
        ),
        "total": ParagraphStyle(
            "total", fontName=PDF_BOLD, fontSize=15, leading=21, textColor=INK
        ),
    }
    status_color = {"paid": "#155b37", "issued": "#794706", "void": "#902929"}.get(
        invoice.status, MUTED
    )
    styles["status"] = ParagraphStyle(
        "status", parent=styles["label"], alignment=TA_RIGHT, textColor=status_color
    )
    styles["column amount"] = ParagraphStyle(
        "column amount", parent=styles["label"], alignment=TA_RIGHT
    )
    styles["total amount"] = ParagraphStyle(
        "total amount", parent=styles["total"], alignment=TA_RIGHT
    )

    def p(text: str, style: str = "text") -> Paragraph:
        return Paragraph(escape(text), styles[style])

    brand = Table(
        [[_pdf_logo(), p("ireceptionist", "brand")]],
        colWidths=[29, width - 29],
        style=[
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ],
    )
    header = Table(
        [
            [
                [p(document.title, "title"), p(invoice.invoice_number, "note")],
                p(document.status_label, "status"),
            ]
        ],
        colWidths=[width * 0.65, width * 0.35],
        style=[
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ],
    )
    details = Table(
        [
            [
                [
                    p("Invoice date", "label"),
                    p(_format_date(invoice.created_at.date().isoformat())),
                ],
                [p("Billing period", "label"), p(document.period)],
            ],
            [
                [
                    p("Supplier", "label"),
                    p(document.supplier_name),
                    p(document.supplier_tax, "note"),
                ],
                [
                    p("Billed to", "label"),
                    p(document.customer_name),
                    p(document.customer_tax, "note"),
                    p(f"Workspace ID {invoice.client_id}", "note"),
                ],
            ],
        ],
        colWidths=[width / 2, width / 2],
        splitInRow=True,
        style=[
            ("LINEABOVE", (0, 0), (-1, -1), 0.65, RULE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 18),
            ("TOPPADDING", (0, 0), (-1, -1), 12),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ],
    )
    items = Table(
        [
            [p("Description", "label"), p("Amount (INR)", "column amount")],
            [
                [
                    p(document.description, "label"),
                    p("iReceptionist · SAC 998314", "note"),
                ],
                p(f"{invoice.subtotal_inr:,.2f}", "amount"),
            ],
        ],
        colWidths=[width * 0.68, width * 0.32],
        style=[
            ("BACKGROUND", (0, 0), (-1, 0), WASH),
            ("LINEBELOW", (0, -1), (-1, -1), 0.65, RULE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ],
    )
    summary = Table(
        [
            [p(label), p(f"{amount:,.2f}", "amount")]
            for label, amount in document.charges
        ]
        + [
            [
                p(document.total_label, "total"),
                p(f"INR {invoice.total_inr:,.2f}", "total amount"),
            ]
        ],
        colWidths=[138, 170],
        hAlign="RIGHT",
        style=[
            ("LINEABOVE", (0, -1), (-1, -1), 1.5, ACCENT),
            ("TOPPADDING", (0, -1), (-1, -1), 9),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 9),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ],
    )
    story = [
        brand,
        Spacer(1, 14),
        header,
        Spacer(1, 15),
        details,
        Spacer(1, 13),
        items,
        Spacer(1, 10),
        summary,
    ]
    if document.payment_reference:
        story.extend(
            [
                Spacer(1, 13),
                p("Payment reference", "label"),
                p(document.payment_reference),
            ]
        )
    if document.upi_uri:
        payment = Table(
            [
                [
                    _pdf_upi_qr(document.upi_uri),
                    [
                        p("Pay with UPI", "label"),
                        p(document.upi_id),
                        p("After paying, submit the UTR in your workspace.", "note"),
                    ],
                ]
            ],
            colWidths=[104, width - 104],
            style=[
                ("BOX", (0, 0), (-1, -1), 0.7, RULE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ],
        )
        story.extend([Spacer(1, 15), payment])

    def finish_page(canvas, doc) -> None:
        page_width, page_height = A4
        canvas.setFillColor(ACCENT)
        canvas.rect(48, page_height - 35, page_width - 96, 2.5, stroke=0, fill=1)
        canvas.setStrokeColor(RULE)
        canvas.line(48, 39, page_width - 48, 39)
        canvas.setFillColor(MUTED)
        canvas.setFont(PDF_REGULAR, 9)
        canvas.drawString(48, 25, "iReceptionist Billing")
        canvas.drawRightString(page_width - 48, 25, str(doc.page))

    # ReportLab's embedded TrueType fonts maintain mutable subset state while rendering.
    with _PDF_BUILD_LOCK:
        pdf.build(story, onFirstPage=finish_page, onLaterPages=finish_page)
    return output.getvalue()
