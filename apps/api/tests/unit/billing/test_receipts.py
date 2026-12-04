from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.services.billing.receipt_pdf import generate_receipt_pdf


@pytest.fixture
def mock_clinic():
    return Organization(
        id=uuid4(),
        name="Apollo Health Clinic",
        city="Bengaluru",
        address="100 Feet Road, Indiranagar",
        phone="+919876543210",
        currency_code="INR",
        country_code="IN",
        timezone="Asia/Kolkata",
    )


@pytest.fixture
def mock_doctor():
    return User(
        id=uuid4(),
        email="dr.priya@example.com",
        full_name="Priya Sharma",
        role="doctor",
    )


@pytest.fixture
def mock_patient():
    return Patient(
        id=uuid4(),
        org_id=uuid4(),
        full_name="Ramesh Kumar",
        phone="+919845012345",
    )


@pytest.fixture
def mock_appointment(mock_clinic, mock_patient, mock_doctor):
    return Appointment(
        id=uuid4(),
        org_id=mock_clinic.id,
        patient_id=mock_patient.id,
        doctor_id=mock_doctor.id,
        scheduled_at=datetime.now(UTC),
        status="completed",
        source="walk_in",
        bill_items=[
            {"name": "Cardiology Consultation", "quantity": 1, "unit_price": 500.0, "amount": 500.0},
            {"name": "ECG Recording", "quantity": 1, "unit_price": 300.0, "amount": 300.0},
        ],
    )


@pytest.fixture
def mock_receipt(mock_clinic, mock_appointment):
    return Payment(
        id=uuid4(),
        org_id=mock_clinic.id,
        appointment_id=mock_appointment.id,
        amount=Decimal("800.00"),
        status="paid",
        method="UPI",
        reference="UPI-REF-9928371",
        received_at=datetime.now(UTC),
    )


def test_generate_receipt_pdf_returns_valid_pdf_stream(
    mock_clinic, mock_appointment, mock_patient, mock_doctor, mock_receipt
):
    pdf_bytes = generate_receipt_pdf(
        clinic=mock_clinic,
        appointment=mock_appointment,
        patient=mock_patient,
        doctor=mock_doctor,
        receipts=[mock_receipt],
        bill_items=mock_appointment.bill_items,
        currency_symbol="Rs. ",
    )

    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 500
    assert pdf_bytes.startswith(b"%PDF-")


@pytest.mark.asyncio
async def test_daily_reconciliation_calculation():
    from app.services.billing.reconciliation import get_daily_cash_reconciliation

    org_id = uuid4()
    mock_db = AsyncMock()
    mock_db.get.return_value = Organization(
        id=org_id, name="Recon Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )

    mock_db.execute.side_effect = [
        MagicMock(one=lambda: (3, Decimal("1500.00"))),
        MagicMock(one=lambda: (5, Decimal("3500.00"))),
        MagicMock(
            all=lambda: [
                (
                    SimpleNamespace(bill_items=[{"name": "Consultation", "price": 3000, "qty": 1}]),
                    SimpleNamespace(full_name="Patient One"),
                    SimpleNamespace(full_name="Priya Sharma"),
                ),
                (
                    SimpleNamespace(
                        bill_items=[{"name": "Medicine", "unit_price": 1000, "quantity": 2, "amount": 2000}]
                    ),
                    SimpleNamespace(full_name="Patient Two"),
                    SimpleNamespace(full_name="Priya Sharma"),
                ),
            ]
        ),
        MagicMock(all=lambda: []),
    ]

    result = await get_daily_cash_reconciliation(mock_db, org_id, date.today())
    assert result["cash_total"] == 1500.0
    assert result["cash_count"] == 3
    assert result["upi_total"] == 3500.0
    assert result["upi_count"] == 5
    assert result["total_collected"] == 5000.0
    assert result["total_transactions"] == 8
    assert result["doctor_breakdown"] == [{"doctor_name": "Priya Sharma", "patient_count": 2, "billed_revenue": 5000.0}]
