import io
from datetime import UTC, datetime
from typing import Any

from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.services.billing.payment import bill_line_total, bill_quantity, bill_unit_price


def generate_receipt_pdf(
    clinic: Organization,
    appointment: Appointment,
    patient: Patient,
    doctor: User | None,
    receipts: list[Payment],
    bill_items: list[dict] | None = None,
    *,
    currency_symbol: str,
) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )

    styles = getSampleStyleSheet()

    clinic_title_style = ParagraphStyle(
        "ClinicTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#0f172a"),
    )
    clinic_sub_style = ParagraphStyle(
        "ClinicSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#475569"),
    )
    invoice_title_style = ParagraphStyle(
        "InvoiceTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=18,
        alignment=2,
        textColor=colors.HexColor("#059669"),
    )
    meta_label = ParagraphStyle(
        "MetaLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#64748b"),
    )
    meta_val = ParagraphStyle(
        "MetaVal",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#0f172a"),
    )
    table_head = ParagraphStyle(
        "THead",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.white,
    )
    table_cell = ParagraphStyle(
        "TCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#0f172a"),
    )
    table_cell_bold = ParagraphStyle(
        "TCellBold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#0f172a"),
    )
    footer_style = ParagraphStyle(
        "Footer",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11,
        alignment=1,
        textColor=colors.HexColor("#94a3b8"),
    )

    story: list[Any] = []

    clinic_name = clinic.name or "Medical Clinic"
    clinic_loc = ", ".join(filter(None, [clinic.address, clinic.city])) or "India"
    clinic_phone = f"Tel: {clinic.phone}" if clinic.phone else ""

    invoice_no = f"REC-{str(appointment.id)[:8].upper()}"
    invoice_date = datetime.now(UTC).strftime("%d %b %Y, %I:%M %p")

    header_table_data = [
        [
            Paragraph(f"<b>{clinic_name}</b>", clinic_title_style),
            Paragraph("PAYMENT RECEIPT", invoice_title_style),
        ],
        [
            Paragraph(f"{clinic_loc}<br/>{clinic_phone}", clinic_sub_style),
            Paragraph(f"<b>Receipt #:</b> {invoice_no}<br/><b>Date:</b> {invoice_date}", clinic_sub_style),
        ],
    ]
    header_table = Table(header_table_data, colWidths=[110 * mm, 70 * mm])
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(header_table)
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#059669"), spaceAfter=4 * mm))

    patient_name = patient.full_name if patient else "N/A"
    patient_phone = patient.phone if patient else "N/A"
    doctor_name = f"Dr. {doctor.full_name}" if doctor else "Attending Clinician"

    info_data = [
        [
            Paragraph("PATIENT DETAILS", meta_label),
            Paragraph("CONSULTING DOCTOR", meta_label),
        ],
        [
            Paragraph(f"<b>Name:</b> {patient_name}<br/><b>Phone:</b> {patient_phone}", meta_val),
            Paragraph(f"<b>Doctor:</b> {doctor_name}", meta_val),
        ],
    ]
    info_table = Table(info_data, colWidths=[90 * mm, 90 * mm])
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3 * mm),
                ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
            ]
        )
    )
    story.append(info_table)
    story.append(Spacer(1, 5 * mm))

    items_header = [
        Paragraph("#", table_head),
        Paragraph("Item / Service Description", table_head),
        Paragraph("Qty", table_head),
        Paragraph("Unit Price", table_head),
        Paragraph("Amount", table_head),
    ]

    items_rows: list[list[Any]] = [items_header]
    total_amount = 0.0

    effective_bill_items = bill_items or appointment.bill_items or []
    if not effective_bill_items:
        fee = float(clinic.consultation_fee or 0.0)
        total_amount = fee
        items_rows.append(
            [
                Paragraph("1", table_cell),
                Paragraph("General Consultation Fee", table_cell),
                Paragraph("1", table_cell),
                Paragraph(f"{currency_symbol}{fee:.2f}", table_cell),
                Paragraph(f"{currency_symbol}{fee:.2f}", table_cell_bold),
            ]
        )
    else:
        for idx, item in enumerate(effective_bill_items, start=1):
            qty = int(bill_quantity(item))
            unit_price = float(bill_unit_price(item))
            amount = float(bill_line_total(item))
            total_amount += amount
            name = item.get("name") or "Medical Service"
            items_rows.append(
                [
                    Paragraph(str(idx), table_cell),
                    Paragraph(name, table_cell),
                    Paragraph(str(qty), table_cell),
                    Paragraph(f"{currency_symbol}{unit_price:.2f}", table_cell),
                    Paragraph(f"{currency_symbol}{amount:.2f}", table_cell_bold),
                ]
            )

    items_table = Table(items_rows, colWidths=[10 * mm, 90 * mm, 20 * mm, 30 * mm, 30 * mm])
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#059669")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5 * mm),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5 * mm),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
            ]
        )
    )
    story.append(items_table)
    story.append(Spacer(1, 4 * mm))

    total_paid = sum(float(r.amount) for r in receipts if r.status == "paid")
    balance_due = max(0.0, total_amount - total_paid)

    payment_modes_str = ", ".join({r.method for r in receipts if r.method}) or "Cash"

    summary_data = [
        [
            Paragraph("Payment Mode:", meta_label),
            Paragraph(payment_modes_str.upper(), meta_val),
            Paragraph("Total Fee:", meta_label),
            Paragraph(f"<b>{currency_symbol}{total_amount:.2f}</b>", meta_val),
        ],
        [
            Paragraph("Status:", meta_label),
            Paragraph(f"<b>{'PAID' if balance_due == 0 else 'PENDING'}</b>", meta_val),
            Paragraph("Amount Paid:", meta_label),
            Paragraph(f"<b>{currency_symbol}{total_paid:.2f}</b>", meta_val),
        ],
        [
            Paragraph("", meta_label),
            Paragraph("", meta_val),
            Paragraph("Balance Due:", meta_label),
            Paragraph(f"<b>{currency_symbol}{balance_due:.2f}</b>", meta_val),
        ],
    ]
    summary_table = Table(summary_data, colWidths=[35 * mm, 55 * mm, 45 * mm, 45 * mm])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm),
                ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
            ]
        )
    )
    story.append(summary_table)

    story.append(Spacer(1, 15 * mm))
    sign_table_data = [
        [
            Paragraph("Thank you for visiting.<br/>Wishing you good health!", clinic_sub_style),
            Paragraph(
                "Authorized Signatory / Receptionist<br/>____________________________",
                ParagraphStyle(
                    "Sign",
                    parent=styles["Normal"],
                    alignment=2,
                    fontName="Helvetica",
                    fontSize=8,
                    textColor=colors.HexColor("#64748b"),
                ),
            ),
        ]
    ]
    sign_table = Table(sign_table_data, colWidths=[100 * mm, 80 * mm])
    story.append(sign_table)

    story.append(Spacer(1, 10 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#e2e8f0"), spaceAfter=2 * mm))
    story.append(Paragraph("This is a computer-generated receipt issued by Dispatch AI Clinic Portal.", footer_style))

    doc.build(story)
    return buffer.getvalue()
