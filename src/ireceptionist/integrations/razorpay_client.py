"""Razorpay Subscriptions / Webhook verification and GST Tax Invoice renderer."""

from __future__ import annotations

import hashlib
import hmac
import html
import json
from typing import Any
from urllib.parse import urlencode

import httpx
import segno

from ireceptionist.integrations.billing_storage import (
    PLAN_CATALOG,
    InvoiceRecord,
    SubscriptionRecord,
)
from ireceptionist.settings import AppSettings

RAZORPAY_SUBSCRIPTIONS_URL = "https://api.razorpay.com/v1/subscriptions"


def is_razorpay_configured(settings: AppSettings) -> bool:
    return bool(settings.razorpay_key_id.strip() and settings.razorpay_key_secret.strip())


def is_direct_upi_configured(settings: AppSettings) -> bool:
    return bool(settings.merchant_upi_id.strip())


def build_upi_payment_uri(
    *,
    upi_id: str,
    payee_name: str,
    amount_inr: float,
    transaction_note: str,
    transaction_ref: str = "",
) -> str:
    """Build a standard NPCI `upi://pay` deep link for any Indian UPI app."""
    params: dict[str, str] = {
        "pa": upi_id.strip(),
        "pn": (payee_name or "iReceptionist").strip()[:60],
        "am": f"{max(1.0, float(amount_inr)):.2f}",
        "cu": "INR",
        "tn": transaction_note.strip()[:50],
    }
    if transaction_ref.strip():
        params["tr"] = transaction_ref.strip()[:35]
    return f"upi://pay?{urlencode(params)}"


def render_upi_qr_data_uri(upi_uri: str) -> str:
    """Render an inline SVG data URI QR code for a UPI deep link."""
    return segno.make(upi_uri, error="m").svg_data_uri(scale=5, border=2, dark="#131313")


def verify_razorpay_signature(body: bytes, signature: str, secret: str) -> bool:
    """Verify `X-Razorpay-Signature` HMAC-SHA256 hex signature."""
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


async def create_razorpay_subscription(
    *,
    client_id: str,
    plan_code: str,
    billing_cycle: str,
    customer_email: str,
    settings: AppSettings,
) -> dict[str, Any]:
    """Create a Razorpay recurring subscription (or sandbox preview when keys are unset)."""
    plan_key = f"{plan_code}_{billing_cycle}"
    plan_id = ""
    if settings.razorpay_plan_ids_json.strip():
        try:
            mapping = json.loads(settings.razorpay_plan_ids_json)
            plan_id = str(mapping.get(plan_key, "")).strip()
        except (json.JSONDecodeError, TypeError, ValueError):
            plan_id = ""

    if not is_razorpay_configured(settings) or not plan_id:
        if settings.app_env.lower() == "production":
            raise RuntimeError(
                "Razorpay billing is not configured in production (RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_PLAN_IDS_JSON required)."
            )
        sandbox_sub_id = f"sub_sandbox_{client_id[:16]}_{plan_code}"
        return {
            "mode": "sandbox",
            "subscription_id": sandbox_sub_id,
            "customer_id": f"cust_sandbox_{client_id[:16]}",
            "short_url": None,
            "status": "active",
            "detail": (
                f"Activated in local sandbox mode ({PLAN_CATALOG[plan_code]['name']}). "
                "Add RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, and RAZORPAY_PLAN_IDS_JSON to enable live UPI Autopay checkout."
            ),
        }

    total_count = 12 if billing_cycle == "monthly" else 5
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            RAZORPAY_SUBSCRIPTIONS_URL,
            auth=(settings.razorpay_key_id.strip(), settings.razorpay_key_secret.strip()),
            json={
                "plan_id": plan_id,
                "total_count": total_count,
                "customer_notify": 1,
                "notes": {"client_id": client_id, "plan_code": plan_code, "billing_cycle": billing_cycle},
                **({"notify_info": {"notify_email": customer_email}} if customer_email else {}),
            },
        )
        resp.raise_for_status()
        data = resp.json()
    return {
        "mode": "live",
        "subscription_id": str(data.get("id", "")),
        "customer_id": str(data.get("customer_id", "")),
        "short_url": data.get("short_url"),
        "status": str(data.get("status", "created")),
        "detail": "Redirecting to Razorpay UPI Autopay / Card mandate checkout.",
    }


def render_gst_invoice_html(
    *,
    invoice: InvoiceRecord,
    subscription: SubscriptionRecord | None,
    agency_name: str,
    supplier_name: str,
    supplier_gstin: str,
    supplier_state_code: str,
    upi_id: str = "",
    upi_payee_name: str = "",
) -> str:
    """Render a clean, printable GST Tax Invoice (or Non-GST Bill of Supply)."""
    client_gstin = subscription.gstin if subscription else ""
    gst_active = bool(supplier_gstin.strip()) or invoice.gst_inr > 0
    same_state = (
        bool(client_gstin)
        and len(client_gstin) >= 2
        and client_gstin[:2] == supplier_state_code
    )
    if not gst_active:
        tax_rows = '<tr><td>GST (Unregistered Supplier)</td><td style="text-align:right">₹0.00</td></tr>'
    elif same_state:
        tax_rows = f"""
        <tr><td>CGST @ 9% (SAC 998314)</td><td style="text-align:right">₹{invoice.gst_inr / 2:,.2f}</td></tr>
        <tr><td>SGST @ 9% (SAC 998314)</td><td style="text-align:right">₹{invoice.gst_inr / 2:,.2f}</td></tr>
        """
    else:
        tax_rows = f"""
        <tr><td>IGST @ 18% (SAC 998314)</td><td style="text-align:right">₹{invoice.gst_inr:,.2f}</td></tr>
        """
    doc_heading = "TAX INVOICE · SAC 998314" if gst_active else "INVOICE · BILL OF SUPPLY (NON-GST)"
    total_label = "Total Payable (incl. 18% GST)" if gst_active else "Total Payable (INR)"
    supplier_tax_line = (
        f"GSTIN: {html.escape(supplier_gstin)}" if supplier_gstin.strip() else "Status: Unregistered (Non-GST)"
    )
    plan_label = (
        PLAN_CATALOG.get(invoice.plan_code, {}).get("name")
        or (PLAN_CATALOG.get(subscription.plan_code, {}).get("name") if subscription else None)
        or "Subscription"
    )
    status_color = "#15803d" if invoice.status == "paid" else "#b45309"
    upi_section = ""
    if invoice.status != "paid" and upi_id.strip() and invoice.total_inr > 0:
        upi_uri = build_upi_payment_uri(
            upi_id=upi_id,
            payee_name=upi_payee_name or supplier_name,
            amount_inr=invoice.total_inr,
            transaction_note=f"iReceptionist {invoice.invoice_number}",
            transaction_ref=invoice.invoice_number.replace("/", "-"),
        )
        qr_uri = render_upi_qr_data_uri(upi_uri)
        utr_line = (
            f'<div class="muted" style="margin-top:6px;">Submitted UTR: <strong>{html.escape(invoice.upi_utr)}</strong> (awaiting confirmation)</div>'
            if invoice.upi_utr
            else '<div class="muted" style="margin-top:6px;">After paying, submit your 12-digit UTR in the Client Portal to activate.</div>'
        )
        upi_section = f"""
    <div style="margin-top:24px;padding:18px;border:1px solid #e4e6ef;border-radius:12px;background:#fafbfe;display:flex;align-items:center;gap:18px;flex-wrap:wrap;">
      <img src="{qr_uri}" alt="UPI QR Code" style="width:132px;height:132px;border-radius:8px;border:1px solid #e4e6ef;background:#fff;" />
      <div style="flex:1;min-width:220px;">
        <div class="muted">DIRECT UPI PAYMENT (0% GATEWAY FEE)</div>
        <strong style="font-size:15px;">Scan &amp; Pay ₹{invoice.total_inr:,.2f} to {html.escape(upi_id.strip())}</strong>
        <div style="margin-top:10px;">
          <a class="no-print" href="{html.escape(upi_uri)}" style="display:inline-block;padding:8px 14px;border-radius:8px;background:#059669;color:#fff;text-decoration:none;font-size:12px;font-weight:600;">Open UPI App</a>
        </div>
        {utr_line}
      </div>
    </div>"""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Tax Invoice {html.escape(invoice.invoice_number)}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; color: #131313; background: #f8f9fc; margin: 0; padding: 32px; }}
    .sheet {{ max-width: 720px; margin: 0 auto; background: #fff; border: 1px solid #e4e6ef; border-radius: 16px; padding: 36px; }}
    .row {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 24px; }}
    h1 {{ margin: 0; font-size: 22px; }}
    .muted {{ color: #64748b; font-size: 13px; }}
    .badge {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; border: 1px solid {status_color}; color: {status_color}; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 24px; font-size: 14px; }}
    th, td {{ padding: 12px 8px; border-bottom: 1px solid #eef0f6; text-align: left; }}
    th {{ font-size: 11px; text-transform: uppercase; color: #64748b; }}
    .total {{ font-size: 17px; font-weight: 700; }}
    @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ border: none; }} .no-print {{ display: none; }} }}
  </style>
</head>
<body>
  <div class="sheet">
    <div class="row">
      <div>
        <div class="muted">{doc_heading}</div>
        <h1>{html.escape(invoice.invoice_number)}</h1>
        <p class="muted">Billing Period: {html.escape(invoice.period_start)} to {html.escape(invoice.period_end)}</p>
      </div>
      <div style="text-align:right">
        <span class="badge">{html.escape(invoice.status)}</span>
        <div style="margin-top:10px;display:flex;gap:8px;justify-content:flex-end;">
          <a class="no-print" href="/api/v1/invoices/{html.escape(invoice.id)}/receipt?format=pdf" style="padding:8px 14px;border-radius:8px;border:1px solid #4f46e5;background:#4f46e5;color:#fff;text-decoration:none;font-size:12px;">Download PDF</a>
          <button class="no-print" onclick="window.print()" style="padding:8px 14px;border-radius:8px;border:1px solid #dcdfe9;background:#fff;cursor:pointer;font-size:12px;">Print</button>
        </div>
      </div>
    </div>

    <div class="row" style="margin-top:24px;padding-top:20px;border-top:1px solid #eef0f6;">
      <div>
        <div class="muted">SUPPLIER</div>
        <strong>{html.escape(supplier_name)}</strong><br/>
        <span class="muted">{supplier_tax_line}</span>
      </div>
      <div style="text-align:right">
        <div class="muted">BILLED TO</div>
        <strong>{html.escape(agency_name)}</strong><br/>
        <span class="muted">Tenant ID: {html.escape(invoice.client_id)}</span><br/>
        <span class="muted">GSTIN: {html.escape(client_gstin or 'Unregistered / B2C')}</span>
      </div>
    </div>

    <table>
      <thead>
        <tr><th>Description</th><th style="text-align:right">Amount (INR)</th></tr>
      </thead>
      <tbody>
        <tr><td>iReceptionist {html.escape(plan_label)} Plan &amp; Metered Overages</td><td style="text-align:right">₹{invoice.subtotal_inr:,.2f}</td></tr>
        {tax_rows}
        <tr class="total"><td>{total_label}</td><td style="text-align:right">₹{invoice.total_inr:,.2f}</td></tr>
      </tbody>
    </table>

    <p class="muted" style="margin-top:24px;">
      Payment Reference: {html.escape(invoice.razorpay_payment_id or (f"UTR {invoice.upi_utr}" if invoice.upi_utr else "Pending Settlement"))} · Generated electronically by iReceptionist Billing.
    </p>{upi_section}
  </div>
</body>
</html>
"""


def _pdf_escape(text: str) -> str:
    ascii_safe = text.encode("latin-1", "replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_gst_invoice_pdf(
    *,
    invoice: InvoiceRecord,
    subscription: SubscriptionRecord | None,
    agency_name: str,
    supplier_name: str,
    supplier_gstin: str,
    supplier_state_code: str,
) -> bytes:
    """Render a valid single-page PDF 1.4 invoice without external deps."""
    client_gstin = subscription.gstin if subscription else ""
    gst_active = bool(supplier_gstin.strip()) or invoice.gst_inr > 0
    same_state = (
        bool(client_gstin)
        and len(client_gstin) >= 2
        and client_gstin[:2] == supplier_state_code
    )
    plan_label = (
        PLAN_CATALOG.get(invoice.plan_code, {}).get("name")
        or (PLAN_CATALOG.get(subscription.plan_code, {}).get("name") if subscription else None)
        or "Subscription"
    )
    title_line = (
        f"TAX INVOICE (SAC 998314) - {invoice.invoice_number}"
        if gst_active
        else f"INVOICE (BILL OF SUPPLY) - {invoice.invoice_number}"
    )
    sup_tax = supplier_gstin.strip() or "Non-GST (Unregistered)"
    lines: list[tuple[str, int, int]] = [
        (title_line, 15, 750),
        (f"Status: {invoice.status.upper()}    Period: {invoice.period_start} to {invoice.period_end}", 10, 728),
        ("--------------------------------------------------------------------------", 10, 710),
        (f"Supplier: {supplier_name} | GST: {sup_tax}", 10, 688),
        (f"Billed To: {agency_name} (Tenant: {invoice.client_id})", 10, 670),
        (f"Buyer GSTIN: {client_gstin or 'Unregistered / B2C'}", 10, 652),
        ("--------------------------------------------------------------------------", 10, 634),
        (f"iReceptionist {plan_label} Plan & Metered Usage:  INR {invoice.subtotal_inr:,.2f}", 11, 610),
    ]
    if not gst_active:
        lines.append(("GST (Unregistered Supplier):                       INR 0.00", 11, 590))
    elif same_state:
        lines.append((f"CGST @ 9% (SAC 998314):                            INR {invoice.gst_inr / 2:,.2f}", 11, 590))
        lines.append((f"SGST @ 9% (SAC 998314):                            INR {invoice.gst_inr / 2:,.2f}", 11, 572))
    else:
        lines.append((f"IGST @ 18% (SAC 998314):                           INR {invoice.gst_inr:,.2f}", 11, 590))
    total_pdf_label = "TOTAL PAYABLE (incl. 18% GST):" if gst_active else "TOTAL PAYABLE (NON-GST):      "
    pay_ref = invoice.razorpay_payment_id or (f"UTR {invoice.upi_utr}" if invoice.upi_utr else "Pending Settlement")
    lines.extend(
        [
            ("--------------------------------------------------------------------------", 10, 550),
            (f"{total_pdf_label}                     INR {invoice.total_inr:,.2f}", 13, 526),
            (f"Payment Ref: {pay_ref}", 10, 492),
            (f"Generated electronically by {supplier_name} Billing.", 9, 468),
        ]
    )

    stream_cmds = ["BT"]
    for text, size, y in lines:
        stream_cmds.append(f"/F1 {size} Tf")
        stream_cmds.append(f"1 0 0 1 54 {y} Tm")
        stream_cmds.append(f"({_pdf_escape(text)}) Tj")
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(pdf)
