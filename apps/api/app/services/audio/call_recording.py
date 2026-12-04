import logging
import time
from uuid import UUID

from app.core.database import AsyncSessionLocal
from app.models.call import Call
from app.services.infra.storage import upload_call_recording

logger = logging.getLogger(__name__)


class CallRecorder:
    def __init__(self, room, org_id: UUID, call_id: UUID):
        self.room = room
        self.org_id = org_id
        self.call_id = call_id
        self.audio_frames = []
        self.started_at = time.monotonic()

    def start(self):
        pass

    async def finalize(self, wav_bytes: bytes | None = None) -> str | None:
        if not wav_bytes:
            return None

        try:
            storage_path = f"recordings/{self.org_id}/{self.call_id}.wav"
            uploaded_path = await upload_call_recording(self.org_id, self.call_id, wav_bytes)
            final_path = uploaded_path or storage_path

            async with AsyncSessionLocal() as db:
                call = await db.get(Call, self.call_id)
                if call and call.org_id == self.org_id:
                    call.recording_path = final_path
                    await db.commit()

            return final_path
        except Exception as exc:
            logger.error(f"Failed to finalize recording for call {self.call_id}: {exc}")
            return None
