from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User


class PaymentCreateRequest(BaseModel):
    amount: float = Field(..., gt=0)
    method: str = Field(default="Cash")
    reference: str | None = None


def money(val: Any) -> Decimal:
    try:
        d = Decimal(str(val))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid money amount") from None
    if d.as_tuple().exponent < -2:
        raise HTTPException(status_code=400, detail="Amount cannot have more than 2 decimal places")
    return d.quantize(Decimal("0.01"))


MAX_BILL_ITEMS = 100
MAX_LINE_AMOUNT = Decimal("10000000")


def _bill_error(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def calculate_bill(items: list[Any] | None) -> tuple[Decimal, list[dict[str, Any]]]:
    if not items:
        return Decimal("0.00"), []
    if len(items) > MAX_BILL_ITEMS:
        raise _bill_error(f"A bill can have at most {MAX_BILL_ITEMS} items.")
    total = Decimal("0.00")
    serialized = []
    for item in items:
        name = str(_bill_field(item, "name") or "").strip()
        if not name:
            raise _bill_error("Every bill item needs a name.")
        try:
            qty = bill_quantity(item)
            price = bill_unit_price(item)
            raw_amount = _bill_field(item, "amount")
            amt = Decimal(str(raw_amount)) if raw_amount is not None else price * qty
        except (InvalidOperation, ValueError, TypeError):
            raise _bill_error(f"Bill item '{name}' has an invalid number.") from None
        if not qty.is_finite() or not price.is_finite() or not amt.is_finite():
            raise _bill_error(f"Bill item '{name}' has an invalid number.")
        if qty <= 0 or price < 0 or amt < 0:
            raise _bill_error(f"Bill item '{name}' must have a positive quantity and a non-negative price.")
        if amt > MAX_LINE_AMOUNT:
            raise _bill_error(f"Bill item '{name}' is too large.")
        explicit_price = _bill_field(item, "unit_price") is not None or _bill_field(item, "price") is not None
        if explicit_price and (qty * price).quantize(Decimal("0.01")) != amt.quantize(Decimal("0.01")):
            raise HTTPException(status_code=400, detail="Amount mismatch")
        item_total = money(amt)
        total += item_total
        line = {
            "name": name[:200],
            "quantity": float(qty),
            "unit_price": float(price),
            "amount": float(item_total),
        }
        category = _bill_field(item, "category")
        if category:
            line["category"] = str(category)[:40]
        item_id = _bill_field(item, "id")
        if item_id:
            line["id"] = str(item_id)[:64]
        serialized.append(line)
    return total.quantize(Decimal("0.01")), serialized


def _bill_field(item: Any, key: str) -> Any:
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def bill_quantity(item: Any) -> Decimal:
    raw = _bill_field(item, "quantity")
    if raw is None:
        raw = _bill_field(item, "qty")
    return Decimal(str(raw if raw is not None else 1))


def bill_unit_price(item: Any) -> Decimal:
    for key in ("unit_price", "price"):
        value = _bill_field(item, key)
        if value is not None:
            return Decimal(str(value))
    amount = _bill_field(item, "amount")
    quantity = bill_quantity(item)
    if amount is None or quantity == 0:
        return Decimal("0.00")
    return (Decimal(str(amount)) / quantity).quantize(Decimal("0.01"))


def bill_line_total(item: Any) -> Decimal:
    for key in ("unit_price", "price"):
        value = _bill_field(item, key)
        if value is not None:
            return (Decimal(str(value)) * bill_quantity(item)).quantize(Decimal("0.01"))
    amount = _bill_field(item, "amount")
    return Decimal(str(amount if amount is not None else 0)).quantize(Decimal("0.01"))


def calculate_appointment_total(appt: Appointment) -> Decimal:
    total = sum((bill_line_total(item) for item in getattr(appt, "bill_items", None) or []), Decimal("0.00"))
    return total.quantize(Decimal("0.01"))


async def get_appointment_paid_amount(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
) -> Decimal:
    try:
        res = await db.scalar(
            select(func.coalesce(func.sum(Payment.amount), Decimal("0.00"))).where(
                Payment.org_id == org_id,
                Payment.appointment_id == appointment_id,
                Payment.status == "paid",
            )
        )
        if isinstance(res, (int, float, Decimal, str)):
            return Decimal(str(res)).quantize(Decimal("0.01"))
    except Exception:
        pass
    return Decimal("0.00")


async def collect_appointment_fee(
    db: AsyncSession,
    appointment_id: UUID,
    req: Any,
    org_id: UUID,
    received_by_id: UUID | None = None,
) -> dict[str, Any]:
    appt = await db.scalar(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.org_id == org_id).with_for_update()
    )
    if not appt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found.",
        )

    if getattr(appt, "status", None) not in ("completed", "arrived", "seen", "scheduled", "booked"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot collect payment for this appointment status.",
        )
    if getattr(appt, "status", None) != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot collect payment before consultation is completed.",
        )

    idempotency_key = (getattr(req, "idempotency_key", None) or "").strip() or None
    if idempotency_key:
        existing = await db.scalar(
            select(Payment).where(
                Payment.org_id == org_id,
                Payment.appointment_id == appointment_id,
                Payment.idempotency_key == idempotency_key,
            )
        )
        if isinstance(existing, Payment):
            total_fee = calculate_appointment_total(appt)
            already_paid = await get_appointment_paid_amount(db, org_id, appointment_id)
            balance_due = max(Decimal("0.00"), total_fee - already_paid)
            return {
                "status": "success",
                "payment_id": str(existing.id),
                "amount": float(existing.amount),
                "method": existing.method,
                "reference": existing.reference,
                "total_fee": float(total_fee),
                "amount_paid": float(already_paid),
                "balance_due": float(balance_due),
                "payment_status": "paid" if balance_due == 0 else "pending",
                "bill_finalized_at": datetime.now(UTC).isoformat(),
            }

    req_bill_items = getattr(req, "bill_items", None)
    already_paid = await get_appointment_paid_amount(db, org_id, appointment_id)
    if req_bill_items:
        new_total, serialized_items = calculate_bill(req_bill_items)
        if new_total < already_paid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"The bill total ({new_total}) cannot be less than what was already paid ({already_paid}).",
            )
        appt.bill_items = serialized_items

    total_fee = calculate_appointment_total(appt)

    amount_val = getattr(req, "amount_received", None)
    if amount_val is None:
        amount_val = getattr(req, "amount", None) or 0.0
    try:
        payment_amt = Decimal(str(amount_val)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=422, detail="Payment amount is not a valid number.") from None
    if not payment_amt.is_finite() or payment_amt < 0:
        raise HTTPException(status_code=422, detail="Payment amount cannot be negative.")
    balance_due = max(Decimal("0.00"), total_fee - already_paid)

    if payment_amt > balance_due:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Payment amount must be no more than the outstanding balance ({balance_due}).",
        )

    method = getattr(req, "payment_method", None) or getattr(req, "method", None) or "Cash"
    ref = getattr(req, "reference", None)

    payment = None
    if payment_amt > 0:
        payment = Payment(
            org_id=org_id,
            appointment_id=appointment_id,
            amount=payment_amt,
            status="paid",
            method=method.strip() if method else "Cash",
            reference=ref.strip() if ref else None,
            idempotency_key=idempotency_key,
            received_by=received_by_id,
        )
        db.add(payment)
    await db.commit()
    if payment is not None:
        await db.refresh(payment)

    new_total_paid = already_paid + payment_amt
    new_balance = max(Decimal("0.00"), total_fee - new_total_paid)
    new_status = "paid" if new_balance == 0 else "pending"

    return {
        "status": "success",
        "payment_id": str(payment.id) if payment else None,
        "amount": float(payment.amount) if payment else 0.0,
        "method": payment.method if payment else method,
        "reference": payment.reference if payment else ref,
        "total_fee": float(total_fee),
        "amount_paid": float(new_total_paid),
        "balance_due": float(new_balance),
        "payment_status": new_status,
        "bill_finalized_at": datetime.now(UTC).isoformat(),
    }


async def list_visit_payments_service(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
) -> list[dict[str, Any]]:
    owned = await db.scalar(
        select(Appointment.id).where(Appointment.id == appointment_id, Appointment.org_id == org_id)
    )
    if owned is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")
    res = await db.execute(
        select(Payment, User.full_name)
        .outerjoin(User, Payment.received_by == User.id)
        .where(Payment.org_id == org_id, Payment.appointment_id == appointment_id)
        .order_by(Payment.received_at.asc())
    )
    receipts = []
    for receipt, cashier_name in res.all():
        receipts.append(
            {
                "id": str(receipt.id),
                "visit_id": str(receipt.appointment_id),
                "appointment_id": str(receipt.appointment_id),
                "amount": float(receipt.amount),
                "method": receipt.method,
                "reference": receipt.reference,
                "received_at": receipt.received_at,
                "received_by": str(receipt.received_by) if receipt.received_by else None,
                "received_by_name": cashier_name,
            }
        )
    return receipts


async def get_clinic_revenue_data(
    db: AsyncSession,
    org_id: UUID,
    period: str = "today",
    target_date: date | None = None,
) -> dict[str, Any]:
    org = await db.get(Organization, org_id)
    tz_str = require_clinic_timezone(org)
    tz = ZoneInfo(tz_str)

    query = (
        select(Appointment, Patient)
        .outerjoin(Patient, Appointment.patient_id == Patient.id)
        .where(
            Appointment.org_id == org_id,
            Appointment.status != "cancelled",
        )
    )

    res = await db.execute(query)
    appts_patients = list(res.all())
    res_receipts = await db.execute(select(Payment).where(Payment.org_id == org_id, Payment.status == "paid"))
    receipts = list(res_receipts.scalars().all())

    today_local = datetime.now(tz).date() if target_date is None else target_date
    billed_today = 0.0
    collected_today = 0.0
    outstanding_today = 0.0
    for r in receipts:
        if r.received_at and r.received_at.astimezone(tz).date() == today_local:
            collected_today += float(r.amount)

    total_settled = 0.0
    total_pending = 0.0
    upi_total = 0.0
    cash_total = 0.0
    transactions = []

    for appt, p in appts_patients:
        appt_fee = float(calculate_appointment_total(appt))
        appt_receipts = [r for r in receipts if r.appointment_id == appt.id]
        amount_paid = sum(float(r.amount) for r in appt_receipts)
        balance_due = max(0.0, appt_fee - amount_paid)
        is_settled = balance_due == 0.0 and appt_fee > 0

        p_name = getattr(p, "full_name", None) or "Anonymous"
        p_phone = getattr(p, "phone", None)

        pay_method = appt_receipts[0].method if appt_receipts else "Cash"

        if is_settled:
            total_settled += appt_fee
            if str(pay_method).upper() == "UPI":
                upi_total += appt_fee
            else:
                cash_total += appt_fee
        else:
            total_pending += balance_due
            for r in appt_receipts:
                total_settled += float(r.amount)
                if str(r.method).upper() == "UPI":
                    upi_total += float(r.amount)
                else:
                    cash_total += float(r.amount)

        billed_on = getattr(appt, "billed_on", None)
        if billed_on == today_local:
            billed_today += appt_fee
            if balance_due > 0:
                outstanding_today += balance_due

        transactions.append(
            {
                "id": str(appt.id),
                "patient_name": p_name,
                "patient_phone": p_phone,
                "fee_amount": appt_fee,
                "amount_paid": amount_paid,
                "balance_due": balance_due,
                "status": "settled" if is_settled else "pending",
                "payment_method": pay_method,
                "billed_on": billed_on.isoformat() if billed_on else None,
                "billed_at": appt.billed_at.isoformat() if getattr(appt, "billed_at", None) else None,
            }
        )

    return {
        "org_id": str(org_id),
        "period": period,
        "total_settled": total_settled,
        "total_pending": total_pending,
        "upi_total": upi_total,
        "cash_total": cash_total,
        "billed_today": billed_today,
        "collected_today": collected_today,
        "outstanding_today": outstanding_today,
        "today": today_local.isoformat(),
        "transactions": transactions,
    }


list_visit_payment_receipts_service = list_visit_payments_service
