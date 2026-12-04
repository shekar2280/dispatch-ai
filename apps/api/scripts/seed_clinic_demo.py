import argparse
import asyncio
import sys
import uuid
import zoneinfo
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import delete
from sqlalchemy.future import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.appointment import Appointment
from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User


async def run_seed(org_id: uuid.UUID | None = None, anchor_date: date | None = None):
    if settings.ENVIRONMENT.lower() in ("production", "prod"):
        raise RuntimeError("Demo seeding is allowed only in development, test, or staging")
    async with AsyncSessionLocal() as db:
        if anchor_date is None:
            anchor_date = datetime.now(UTC).date()

        doc = None
        if org_id:
            org = await db.get(Organization, org_id)
            if not org:
                raise RuntimeError(f"Organization {org_id} not found")
            lead_doctor = await db.scalar(
                select(User)
                .where(
                    User.org_id == org_id,
                    User.role == "doctor",
                )
                .order_by(User.id)
            )
            if not lead_doctor:
                raise RuntimeError("The selected clinic needs an active doctor membership")
            doc = lead_doctor
            await db.execute(delete(Call).where(Call.org_id == org_id))
            await db.execute(delete(Payment).where(Payment.org_id == org_id))
            await db.execute(delete(Appointment).where(Appointment.org_id == org_id))
            await db.execute(delete(Patient).where(Patient.org_id == org_id))
        else:
            org_res = await db.execute(select(Organization).limit(1))
            org = org_res.scalars().first()
            if not org:
                org = Organization(
                    id=uuid.uuid4(),
                    name="Apex Care Clinic",
                    phone="+919876543210",
                    address="123 Healthway Avenue",
                    city="Bangalore",
                    country_code="IN",
                    timezone="Asia/Kolkata",
                    currency_code="INR",
                    inbound_voice_number="+918000000001",
                    slot_minutes=30,
                    patients_per_slot=1,
                    buffer_minutes=0,
                    max_daily_patients=30,
                    consultation_fee=Decimal("500.00"),
                    billing_catalog=[
                        {"name": "Consultation Fee", "price": 500.0, "qty": 1},
                        {"name": "Blood Pressure Check", "price": 100.0, "qty": 1},
                        {"name": "ECG", "price": 400.0, "qty": 1},
                    ],
                )
                db.add(org)
                await db.flush()

        org_id = getattr(org, "id", None) or org_id
        tz = zoneinfo.ZoneInfo(getattr(org, "timezone", "UTC") or "UTC")

        if not doc:
            doc = User(
                id=uuid.uuid4(),
                org_id=org_id,
                email=f"doctor.{str(org_id)[:6]}@apexcare.demo",
                full_name="Dr. Sarah Mitchell",
                role="doctor",
                is_active=True,
            )
            db.add(doc)
            await db.flush()

        rec_id = uuid.uuid4()

        sample_patients_data = [
            ("Aarav Patel", "+919811111111", "male", date(1988, 5, 12), "Hypertension on follow up"),
            ("Priya Sharma", "+919822222222", "female", date(1994, 9, 23), "Seasonal allergy and dry cough"),
            ("Rohan Gupta", "+919833333333", "male", date(1975, 2, 17), "Type 2 diabetes quarterly review"),
            ("Ananya Verma", "+919844444444", "female", date(2001, 11, 4), "Routine wellness checkup"),
            ("Vikram Singh", "+919855555555", "male", date(1965, 8, 30), "Knee osteoarthritis follow up"),
        ]

        patients = []
        for name, phone, gender, dob, notes in sample_patients_data:
            p = Patient(
                id=uuid.uuid4(),
                org_id=org_id,
                full_name=name,
                phone=phone,
                gender=gender,
                dob=dob,
                notes=notes,
            )
            db.add(p)
            patients.append(p)
        await db.flush()

        base_dt = datetime.combine(anchor_date, time(9, 30), tzinfo=tz).astimezone(UTC)
        appt_samples = [
            (patients[0].id, "completed", base_dt - timedelta(days=2), "Completed follow up visit", True),
            (patients[1].id, "arrived", base_dt, "Mild fever and cough", False),
            (patients[2].id, "booked", base_dt + timedelta(hours=1), "Diabetes check", False),
            (patients[3].id, "booked", base_dt + timedelta(days=1), "Routine wellness checkup", False),
            (patients[4].id, "no_show", base_dt - timedelta(days=1), "Missed appointment", False),
        ]

        for p_id, st, sched_at, note_txt, paid in appt_samples:
            appt = Appointment(
                id=uuid.uuid4(),
                org_id=org_id,
                patient_id=p_id,
                doctor_id=doc.id,
                source="voice",
                status=st,
                scheduled_at=sched_at,
                arrived_at=sched_at if st in ("arrived", "completed") else None,
                notes=note_txt,
                bill_items=[{"name": "Consultation Fee", "price": 500.0, "qty": 1}],
            )
            db.add(appt)
            await db.flush()

            if paid:
                db.add(
                    Payment(
                        id=uuid.uuid4(),
                        org_id=org_id,
                        appointment_id=appt.id,
                        amount=Decimal("500.00"),
                        status="paid",
                        method="Cash",
                        received_by=rec_id,
                    )
                )

        db.add(
            Call(
                id=uuid.uuid4(),
                org_id=org_id,
                caller_phone=patients[1].phone,
                patient_id=patients[1].id,
                started_at=datetime.now(UTC) - timedelta(hours=2),
                ended_at=datetime.now(UTC) - timedelta(hours=2) + timedelta(seconds=125),
                duration_seconds=125,
                transcript=[
                    {"role": "user", "text": "Hello, I want to book an appointment with the doctor."},
                    {
                        "role": "assistant",
                        "text": "Sure, we have a slot available today at 9:30 AM. Can I have your name?",
                    },
                    {"role": "user", "text": "Priya Sharma."},
                    {
                        "role": "assistant",
                        "text": "You are booked for today at 9:30 AM. Please arrive 10 minutes early.",
                    },
                ],
                summary="Booked appointment for cough and fever.",
            )
        )

        await db.commit()
        print(f"Successfully seeded demo data for clinic {org.name} ({org_id})")


def main():
    parser = argparse.ArgumentParser(description="Seed demo clinic data")
    parser.add_argument("--org-id", type=str, required=True)
    parser.add_argument("--confirm-org-id", type=str, required=True)
    parser.add_argument("--anchor-date", type=date.fromisoformat, default=None)
    args = parser.parse_args()

    if settings.ENVIRONMENT.lower() not in {"development", "test", "staging"}:
        parser.error("Demo seeding is allowed only in development, test, or staging")
    if args.confirm_org_id != args.org_id:
        parser.error("--confirm-org-id must match --org-id; this replaces clinic activity")

    target_org_id = uuid.UUID(str(args.org_id))
    asyncio.run(run_seed(target_org_id, args.anchor_date))


if __name__ == "__main__":
    main()
