import asyncio
import zoneinfo
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.database import get_db
from app.core.security import get_current_tenant_org, get_current_user
from app.main import app
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.schemas.appointment import BillItem, ClinicPaymentUpdate
from app.services.appointments.queue import get_ordered_active_queue
from app.services.billing.payment import (
    calculate_bill,
    collect_appointment_fee,
    get_clinic_revenue_data,
    list_visit_payment_receipts_service,
    money,
)


def _make_test_org(org_id=None):
    return Organization(
        id=org_id or uuid4(),
        name="Apex Diagnostics & Clinic",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
        consultation_fee=500,
    )


def _make_test_user(user_id=None, org_id=None):
    return User(
        id=user_id or uuid4(),
        email="cashier@example.com",
        full_name="Pooja Sharma",
        role="receptionist",
        org_id=org_id or uuid4(),
        is_active=True,
    )


@pytest.mark.anyio
async def test_collect_fee_consultation_plus_diagnostic_receipt_e2e():
    tz = zoneinfo.ZoneInfo("Asia/Kolkata")
    today = datetime.now(tz).date()
    org_id = uuid4()
    cashier_id = uuid4()
    org = _make_test_org(org_id)
    cashier = _make_test_user(cashier_id, org_id)

    patient = Patient(
        id=uuid4(),
        org_id=org_id,
        full_name="Ananya Rao",
        phone="+919876511111",
    )

    start_dt = datetime(today.year, today.month, today.day, 10, 30, tzinfo=tz)
    appointment = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=patient.id,
        source="walk_in",
        status="completed",
        scheduled_at=start_dt,
        bill_items=[],
    )

    db = AsyncMock()

    async def _mock_get(model, obj_id):
        if model is Appointment and obj_id == appointment.id:
            return appointment
        if model is Organization and obj_id == org_id:
            return org
        return None

    db.get.side_effect = _mock_get
    db.scalar.side_effect = [appointment, None, 0.0]

    recorded_receipts = []

    def _sync_add(instance):
        if isinstance(instance, Payment):
            instance.id = uuid4()
            instance.received_at = datetime.now(tz)
            recorded_receipts.append(instance)

    db.add = MagicMock(side_effect=_sync_add)

    req = ClinicPaymentUpdate(
        idempotency_key="test-step3-pay-1",
        payment_status="paid",
        payment_method="UPI",
        amount_received=800.0,
        reference="UPI-REF-9928172",
        bill_items=[
            BillItem(name="Consultation", amount=500.0, category="consultation"),
            BillItem(name="CBC Blood Test", amount=300.0, category="diagnostic"),
        ],
    )

    res = await collect_appointment_fee(
        db=db,
        appointment_id=appointment.id,
        req=req,
        org_id=org_id,
        received_by_id=cashier.id,
    )

    assert res["total_fee"] == 800.0
    assert res["payment_status"] == "paid"
    assert res["method"] == "UPI"
    assert len(recorded_receipts) == 1
    receipt = recorded_receipts[0]
    assert receipt.amount == 800.0
    assert receipt.method == "UPI"
    assert receipt.reference == "UPI-REF-9928172"
    assert receipt.received_by == cashier.id
    assert appointment.bill_items is not None
    assert len(appointment.bill_items) == 2


@pytest.mark.anyio
async def test_revenue_endpoint_increments_and_aggregates_properly():
    tz = zoneinfo.ZoneInfo("Asia/Kolkata")
    today = datetime.now(tz).date()
    org_id = uuid4()
    org = _make_test_org(org_id)
    cashier = _make_test_user(org_id=org_id)

    patient = Patient(
        id=uuid4(),
        org_id=org_id,
        full_name="Ananya Rao",
        phone="+919876511111",
    )

    now_local = datetime.now(tz)
    start_dt = datetime(today.year, today.month, today.day, 10, 30, tzinfo=tz)
    appointment = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=patient.id,
        source="walk_in",
        status="completed",
        scheduled_at=start_dt,
        bill_items=[
            {"name": "Consultation", "price": 500.0, "qty": 1},
            {"name": "Diagnostic", "price": 300.0, "qty": 1},
        ],
    )
    appointment.payment_method = "UPI"

    receipt = Payment(
        id=uuid4(),
        org_id=org_id,
        appointment_id=appointment.id,
        amount=800.0,
        method="UPI",
        reference="UPI-REF-9928172",
        received_at=now_local,
        received_by=cashier.id,
    )

    db = AsyncMock()

    async def _mock_get(model, obj_id):
        if model is Organization and obj_id == org_id:
            return org
        return None

    db.get.side_effect = _mock_get

    mock_execute_query = MagicMock()
    mock_execute_query.all.return_value = [(appointment, patient)]

    mock_execute_receipts = MagicMock()
    mock_execute_receipts.scalars.return_value.all.return_value = [receipt]

    db.execute.side_effect = [mock_execute_query, mock_execute_receipts]

    rev_data = await get_clinic_revenue_data(db, org_id=org_id, period="today")

    assert rev_data["total_settled"] == 800.0
    assert rev_data["upi_total"] == 800.0
    assert rev_data["cash_total"] == 0.0
    assert rev_data["total_pending"] == 0.0
    assert len(rev_data["transactions"]) == 1
    txn = rev_data["transactions"][0]
    assert txn["id"] == str(appointment.id)
    assert txn["patient_name"] == "Ananya Rao"
    assert txn["fee_amount"] == 800
    assert txn["amount_paid"] == 800.0
    assert txn["balance_due"] == 0.0
    assert txn["status"] == "settled"
    assert txn["payment_method"] == "UPI"


@pytest.mark.anyio
async def test_payment_audit_ledger_lists_receipt_with_timestamp_and_cashier():
    org_id = uuid4()
    appt_id = uuid4()
    cashier_id = uuid4()
    cashier_name = "Pooja Sharma"

    appointment = Appointment(
        id=appt_id,
        org_id=org_id,
        source="walk_in",
        status="completed",
        scheduled_at=datetime(2026, 10, 6, 10, 0, tzinfo=zoneinfo.ZoneInfo("Asia/Kolkata")),
    )

    receipt_timestamp = datetime(2026, 10, 6, 11, 15, 0, tzinfo=zoneinfo.ZoneInfo("Asia/Kolkata"))
    receipt = Payment(
        id=uuid4(),
        org_id=org_id,
        appointment_id=appt_id,
        amount=800.0,
        method="UPI",
        reference="UPI-REF-9928172",
        received_at=receipt_timestamp,
        received_by=cashier_id,
    )

    db = AsyncMock()
    db.scalar.return_value = appointment

    mock_exec = MagicMock()
    mock_exec.all.return_value = [(receipt, cashier_name)]
    db.execute.return_value = mock_exec

    receipts = await list_visit_payment_receipts_service(db, org_id=org_id, appointment_id=appt_id)

    assert len(receipts) == 1
    r = receipts[0]
    assert r["id"] == str(receipt.id)
    assert r["visit_id"] == str(appt_id)
    assert r["amount"] == 800.0
    assert r["method"] == "UPI"
    assert r["reference"] == "UPI-REF-9928172"
    assert r["received_at"] == receipt_timestamp
    assert r["received_by"] == str(cashier_id)
    assert r["received_by_name"] == cashier_name


@pytest.mark.anyio
async def test_partial_payment_and_overpayment_protection():
    tz = zoneinfo.ZoneInfo("Asia/Kolkata")
    org_id = uuid4()
    org = _make_test_org(org_id)
    cashier = _make_test_user(org_id=org_id)

    appointment = Appointment(
        id=uuid4(),
        org_id=org_id,
        source="walk_in",
        status="completed",
        scheduled_at=datetime.now(tz),
        bill_items=[{"name": "Consultation", "price": 800.0, "qty": 1}],
    )

    db = AsyncMock()

    async def _mock_get(model, obj_id):
        if model is Appointment:
            return appointment
        if model is Organization:
            return org
        return None

    db.get.side_effect = _mock_get
    db.scalar.side_effect = [appointment, None, 0.0, appointment, None, 0.0]

    recorded_receipts = []
    db.add = MagicMock(side_effect=lambda inst: recorded_receipts.append(inst) if isinstance(inst, Payment) else None)

    overpay_req = ClinicPaymentUpdate(
        idempotency_key="test-step3-overpay-1",
        payment_status="paid",
        payment_method="Cash",
        amount_received=1000.0,
    )
    with pytest.raises(HTTPException) as exc_info:
        await collect_appointment_fee(
            db=db,
            appointment_id=appointment.id,
            req=overpay_req,
            org_id=org_id,
            received_by_id=cashier.id,
        )
    assert exc_info.value.status_code == 422
    assert "no more than the outstanding balance" in exc_info.value.detail

    partial_req = ClinicPaymentUpdate(
        idempotency_key="test-step3-partial-1",
        payment_status="paid",
        payment_method="Cash",
        amount_received=500.0,
    )
    res_partial = await collect_appointment_fee(
        db=db,
        appointment_id=appointment.id,
        req=partial_req,
        org_id=org_id,
        received_by_id=cashier.id,
    )
    assert res_partial["payment_status"] == "pending"
    assert res_partial["method"] == "Cash"
    assert len(recorded_receipts) == 1
    assert recorded_receipts[0].amount == 500.0


def run_async(coroutine):
    return asyncio.run(coroutine)


def test_fifo_ignores_booking_type_and_token_priority():
    now = datetime.now(UTC)
    earlier = SimpleNamespace(
        id=uuid4(),
        status="arrived",
        arrived_at=now - timedelta(minutes=10),
        created_at=now,
    )
    later = SimpleNamespace(
        id=uuid4(),
        status="arrived",
        arrived_at=now,
        created_at=now,
    )
    db = MagicMock()
    db.get = AsyncMock(return_value=SimpleNamespace(timezone="Asia/Kolkata"))
    result = MagicMock()
    result.scalars.return_value.all.return_value = [later, earlier]
    db.execute = AsyncMock(return_value=result)
    assert run_async(get_ordered_active_queue(db, uuid4(), doctor_id=uuid4())) == [earlier, later]
    assert "doctor_id" in str(db.execute.call_args.args[0])


def test_decimal_bill_and_item_validation():
    total, _ = calculate_bill([BillItem(name="Medicine", amount=25.5, quantity=3, unit_price=8.5)])
    assert total == Decimal("25.50")
    with pytest.raises(HTTPException):
        calculate_bill([BillItem(name="Medicine", amount=30, quantity=3, unit_price=8.5)])
    with pytest.raises(HTTPException):
        money("1.001")


def billing_db(visit, paid=0):
    db = MagicMock()
    db.scalar = AsyncMock(side_effect=[visit, None, Decimal(str(paid)), Decimal(str(paid)), Decimal(str(paid))])
    db.get = AsyncMock(return_value=visit)
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.add.side_effect = lambda receipt: setattr(receipt, "id", uuid4())
    return db


def test_partial_collection_retry_does_not_duplicate_receipt():
    visit = Appointment(
        id=uuid4(),
        org_id=uuid4(),
        status="completed",
        bill_items=[{"name": "Consultation", "price": 100.0, "qty": 1}],
    )
    req = ClinicPaymentUpdate(
        idempotency_key=str(uuid4()), payment_status="paid", payment_method="Cash", amount_received=40
    )
    db = billing_db(visit)
    result = run_async(collect_appointment_fee(db, visit.id, req, visit.org_id))
    assert result["balance_due"] == 60
    assert result["payment_status"] == "pending"
    assert db.add.call_count == 1
    retry_db = billing_db(visit)
    retry_db.scalar = AsyncMock(
        side_effect=[
            visit,
            Payment(id=uuid4(), amount=40, method="Cash", reference=req.idempotency_key),
            Decimal("40.00"),
        ]
    )
    retry_res = run_async(collect_appointment_fee(retry_db, visit.id, req, visit.org_id))
    assert retry_res["payment_status"] == "pending"
    retry_db.add.assert_not_called()


def test_no_collection_before_completion_or_beyond_balance():
    visit = Appointment(
        id=uuid4(),
        org_id=uuid4(),
        status="arrived",
        bill_items=[{"name": "Consultation", "price": 100.0, "qty": 1}],
    )
    req = ClinicPaymentUpdate(
        idempotency_key=str(uuid4()), payment_status="paid", payment_method="Cash", amount_received=50
    )
    with pytest.raises(HTTPException):
        run_async(collect_appointment_fee(billing_db(visit), visit.id, req, visit.org_id))
    visit.status = "completed"
    with pytest.raises(HTTPException):
        run_async(collect_appointment_fee(billing_db(visit, 80), visit.id, req, visit.org_id))


def test_zero_bill_has_no_fake_receipt():
    visit = Appointment(id=uuid4(), org_id=uuid4(), status="completed", bill_items=[])
    db = billing_db(visit)
    result = run_async(
        collect_appointment_fee(
            db, visit.id, ClinicPaymentUpdate(idempotency_key=str(uuid4()), payment_status="paid"), visit.org_id
        )
    )
    assert result["payment_status"] == "paid"
    assert result["bill_finalized_at"]
    db.add.assert_not_called()


def test_daily_reconciliation_route_forbidden_for_receptionist():
    from fastapi import status
    from fastapi.testclient import TestClient

    org_id = uuid4()
    receptionist = User(id=uuid4(), org_id=org_id, role="receptionist", email="recept@test.com")

    app.dependency_overrides[get_current_tenant_org] = lambda: org_id
    app.dependency_overrides[get_current_user] = lambda: receptionist
    app.dependency_overrides[get_db] = lambda: AsyncMock()

    client = TestClient(app)
    try:
        response = client.get("/api/v1/appointments/billing/daily-reconciliation?target_date=2026-11-24")
        assert response.status_code == status.HTTP_403_FORBIDDEN
    finally:
        app.dependency_overrides.pop(get_current_tenant_org, None)
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


def test_daily_reconciliation_route_authorized_for_doctor():
    from fastapi import status
    from fastapi.testclient import TestClient

    org_id = uuid4()
    doctor = User(id=uuid4(), org_id=org_id, role="doctor", email="doc@test.com")
    mock_recon_data = {
        "date": "2026-11-24",
        "cash_total": 500.0,
        "cash_count": 1,
        "upi_total": 0.0,
        "upi_count": 0,
        "total_collected": 500.0,
        "total_transactions": 1,
        "doctor_breakdown": [],
        "uncollected_visits": [],
    }

    app.dependency_overrides[get_current_tenant_org] = lambda: org_id
    app.dependency_overrides[get_current_user] = lambda: doctor
    app.dependency_overrides[get_db] = lambda: AsyncMock()

    with patch("app.api.v1.clinic.dashboard.get_daily_cash_reconciliation", AsyncMock(return_value=mock_recon_data)):
        client = TestClient(app)
        try:
            response = client.get("/api/v1/appointments/billing/daily-reconciliation?target_date=2026-11-24")
            assert response.status_code == status.HTTP_200_OK
            assert response.json()["cash_total"] == 500.0
        finally:
            app.dependency_overrides.pop(get_current_tenant_org, None)
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(get_db, None)
