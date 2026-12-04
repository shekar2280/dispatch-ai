import io
from datetime import UTC
from html import escape
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.core.database import get_db
from app.core.security import get_current_tenant_org, get_current_user
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.user import User

router = APIRouter()


PRESCRIPTION_TEXT_FIELDS = ("diagnosis", "clinical_notes", "follow_up_date", "follow_up_instructions")


def normalize_prescription(value: Any) -> dict[str, Any] | None:
    if not value:
        return None
    if isinstance(value, list):
        return {"items": [item for item in value if isinstance(item, dict)]}
    if isinstance(value, dict):
        items = value.get("items")
        normalized = {key: value.get(key) for key in PRESCRIPTION_TEXT_FIELDS}
        normalized["items"] = [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
        return normalized
    return None


def _is_doctor(user: User) -> bool:
    return user.role == "doctor" or bool(user.is_platform_admin)


def _require_doctor(user: User) -> None:
    if not _is_doctor(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctor authorization required.")


async def _clinic_appointment(db: AsyncSession, org_id: UUID, appointment_id: UUID) -> Appointment:
    appt = await db.get(Appointment, appointment_id)
    if not appt or appt.org_id != org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")
    return appt


def _clinical_payload(appt: Appointment) -> dict[str, Any]:
    return {
        "status": "success",
        "appointment_id": str(appt.id),
        "notes": appt.notes,
        "vitals": appt.vitals,
        "prescription": normalize_prescription(appt.prescription),
        "updated_at": appt.updated_at.isoformat() if appt.updated_at else None,
    }


class ClinicalUpdateRequest(BaseModel):
    notes: str | None = None
    vitals: dict[str, Any] | None = None
    prescription: dict[str, Any] | list[dict[str, Any]] | None = None


@router.patch("/appointments/{appointment_id}/clinical")
async def update_appointment_clinical(
    appointment_id: UUID,
    req: ClinicalUpdateRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_doctor(current_user)
    appt = await _clinic_appointment(db, org_id, appointment_id)
    if req.notes is not None:
        appt.notes = req.notes
    if req.vitals is not None:
        appt.vitals = req.vitals
    if req.prescription is not None:
        appt.prescription = normalize_prescription(req.prescription)
    await db.commit()
    await db.refresh(appt)
    return _clinical_payload(appt)


@router.get("/appointments/{appointment_id}/clinical")
async def get_appointment_clinical(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_doctor(current_user)
    appt = await _clinic_appointment(db, org_id, appointment_id)
    return _clinical_payload(appt)


@router.get("/patients/{patient_id}/visits")
async def get_patient_visits_history(
    patient_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patient = await db.get(Patient, patient_id)
    if not patient or patient.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found.",
        )

    res = await db.execute(
        select(Appointment)
        .where(Appointment.org_id == org_id, Appointment.patient_id == patient_id)
        .order_by(Appointment.scheduled_at.desc())
    )
    appointments = res.scalars().all()

    doctor_ids = {a.doctor_id for a in appointments if a.doctor_id}
    doctors = {}
    if doctor_ids:
        doc_res = await db.execute(select(User).where(User.id.in_(doctor_ids)))
        doctors = {d.id: d.full_name for d in doc_res.scalars().all()}

    clinical = _is_doctor(current_user)
    return [
        {
            "id": str(a.id),
            "org_id": str(a.org_id),
            "patient_id": str(a.patient_id),
            "doctor_id": str(a.doctor_id) if a.doctor_id else None,
            "doctor_name": doctors.get(a.doctor_id),
            "source": str(getattr(a.source, "value", a.source)),
            "status": str(getattr(a.status, "value", a.status)),
            "scheduled_at": a.scheduled_at.isoformat() if a.scheduled_at else None,
            "arrived_at": a.arrived_at.isoformat() if a.arrived_at else None,
            "notes": a.notes if clinical else None,
            "vitals": a.vitals if clinical else None,
            "prescription": normalize_prescription(a.prescription) if clinical else None,
            "bill_items": a.bill_items or [],
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "updated_at": a.updated_at.isoformat() if a.updated_at else None,
        }
        for a in appointments
    ]


@router.get("/appointments/{appointment_id}/prescription/pdf")
async def get_appointment_prescription_pdf(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_doctor(current_user)
    appt = await _clinic_appointment(db, org_id, appointment_id)

    org = await db.get(Organization, org_id)
    patient = await db.get(Patient, appt.patient_id) if appt.patient_id else None
    doctor = await db.get(User, appt.doctor_id) if appt.doctor_id else None

    scheduled_label = ""
    if appt.scheduled_at:
        scheduled_utc = appt.scheduled_at.replace(tzinfo=UTC) if appt.scheduled_at.tzinfo is None else appt.scheduled_at
        clinic_tz = ZoneInfo(require_clinic_timezone(org))
        scheduled_label = scheduled_utc.astimezone(clinic_tz).strftime("%Y-%m-%d %H:%M")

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
    title_style = ParagraphStyle(
        "PrescTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#0f172a"),
    )
    sub_style = ParagraphStyle(
        "PrescSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#475569"),
    )
    body_style = ParagraphStyle(
        "PrescBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1e293b"),
    )

    elements = [
        Paragraph(org.name if org else "Medical Clinic", title_style),
        Paragraph(org.address or org.city or "", sub_style),
        Spacer(1, 10 * mm),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cbd5e1")),
        Spacer(1, 5 * mm),
        Paragraph(f"<b>Patient:</b> {patient.full_name if patient else 'N/A'}", body_style),
        Paragraph(f"<b>Phone:</b> {patient.phone if patient else 'N/A'}", body_style),
        Paragraph(f"<b>Doctor:</b> {doctor.full_name if doctor else 'Attending Clinician'}", body_style),
        Paragraph(f"<b>Date:</b> {scheduled_label}", body_style),
        Spacer(1, 5 * mm),
    ]

    rx = normalize_prescription(appt.prescription) or {"items": []}
    if rx.get("diagnosis"):
        elements.append(Paragraph(f"<b>Diagnosis:</b> {escape(str(rx['diagnosis']))}", body_style))
        elements.append(Spacer(1, 3 * mm))

    if appt.vitals:
        elements.append(Paragraph("<b>Vitals:</b>", body_style))
        vitals_text = ", ".join(
            f"{escape(str(k)).replace('_', ' ').upper()}: {escape(str(v))}"
            for k, v in appt.vitals.items()
            if v not in (None, "")
        )
        elements.append(Paragraph(vitals_text, sub_style))
        elements.append(Spacer(1, 3 * mm))

    if appt.notes:
        elements.append(Paragraph("<b>Clinical Notes:</b>", body_style))
        elements.append(Paragraph(escape(appt.notes), sub_style))
        elements.append(Spacer(1, 3 * mm))

    elements.append(Paragraph("<b>Prescription:</b>", body_style))
    prescriptions = rx["items"]
    if prescriptions:
        data = [["Medicine", "Dosage", "Frequency", "Duration"]]
        for item in prescriptions:
            if isinstance(item, dict):
                data.append(
                    [
                        str(item.get("medicine_name") or item.get("medicine") or item.get("name") or ""),
                        str(item.get("dosage") or ""),
                        str(item.get("frequency") or ""),
                        str(item.get("days") or item.get("duration") or ""),
                    ]
                )
        tbl = Table(data, colWidths=[60 * mm, 35 * mm, 45 * mm, 35 * mm])
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
                ]
            )
        )
        elements.append(tbl)
    else:
        elements.append(Paragraph("No prescription items recorded.", sub_style))

    follow_up = " ".join(str(part) for part in (rx.get("follow_up_date"), rx.get("follow_up_instructions")) if part)
    if follow_up:
        elements.append(Spacer(1, 3 * mm))
        elements.append(Paragraph(f"<b>Follow-up:</b> {escape(follow_up)}", body_style))

    doc.build(elements)
    buffer.seek(0)
    return Response(
        content=buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=prescription_{appointment_id}.pdf"},
    )
