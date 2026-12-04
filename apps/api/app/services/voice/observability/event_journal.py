import asyncio
from dataclasses import dataclass
from typing import Any


@dataclass
class JournalTurnEvent:
    event_id: str
    session_id: str
    org_id: str
    turn_number: int
    is_critical: bool
    user_transcript: str | None = None
    ai_response_text: str | None = None


class BoundedTurnJournalQueue:
    def __init__(self, *args, **kwargs):
        pass

    def empty(self) -> bool:
        return True

    def qsize(self) -> int:
        return 0

    def put_nowait(self, item: Any) -> bool:
        return True

    def get_nowait(self) -> Any:
        raise asyncio.QueueEmpty()


class EventJournal:
    async def start(self):
        pass

    async def stop(self):
        pass


event_journal = EventJournal()
