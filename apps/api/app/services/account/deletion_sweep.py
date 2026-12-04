import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.security import delete_auth_user
from app.models.appointment import Appointment
from app.models.appointment_event import AppointmentEvent
from app.models.call import Call
from app.models.clinic_exception import ClinicException
from app.models.invitation import Invitation
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.subscription import Subscription
from app.models.user import User

logger = logging.getLogger(__name__)

SWEEP_INTERVAL_SECONDS = 6 * 3600


async def restore_scheduled_org(db: AsyncSession, org: Organization) -> None:
    org.deleted_at = None
    org.purge_after = None
    await db.execute(update(User).where(User.org_id == org.id).values(deleted_at=None))
    sub = await db.get(Subscription, org.id)
    if sub:
        sub.status = "active"


async def _hard_delete_org(org_id) -> None:
    async with AsyncSessionLocal() as db:
        user_ids = (await db.scalars(select(User.id).where(User.org_id == org_id))).all()

        await db.execute(delete(AppointmentEvent).where(AppointmentEvent.org_id == org_id))
        await db.execute(delete(Payment).where(Payment.org_id == org_id))
        await db.execute(delete(Appointment).where(Appointment.org_id == org_id))
        await db.execute(delete(Call).where(Call.org_id == org_id))
        await db.execute(delete(Patient).where(Patient.org_id == org_id))
        await db.execute(delete(ClinicException).where(ClinicException.org_id == org_id))
        await db.execute(delete(Invitation).where(Invitation.org_id == org_id))
        await db.execute(delete(Subscription).where(Subscription.org_id == org_id))
        await db.execute(delete(User).where(User.org_id == org_id))
        await db.execute(delete(Organization).where(Organization.id == org_id))
        await db.commit()

    for uid in user_ids:
        await delete_auth_user(uid)

    logger.info("account_hard_delete org=%s users=%d", org_id, len(user_ids))


async def run_deletion_sweep() -> int:
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        due_orgs = (
            await db.scalars(
                select(Organization.id).where(
                    Organization.purge_after.is_not(None),
                    Organization.purge_after <= now,
                )
            )
        ).all()

    for org_id in due_orgs:
        try:
            await _hard_delete_org(org_id)
        except Exception as exc:
            logger.exception("hard_delete_failed org=%s err=%s", org_id, exc)
    return len(due_orgs)


async def purge_scheduled_deletions_loop() -> None:
    from app.services.infra.job_heartbeat import run_with_heartbeat

    await asyncio.sleep(120)
    while True:
        try:
            count = await run_with_heartbeat("deletion_sweep", run_deletion_sweep)
            if count:
                logger.info("deletion_sweep_complete purged_orgs=%d", count)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("deletion_sweep_failed: %s", exc)
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
