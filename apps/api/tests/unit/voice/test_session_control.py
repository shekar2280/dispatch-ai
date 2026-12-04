import asyncio

import pytest

from app.services.voice.session.session_control import until_stopped


def test_deadline_cancels_stalled_playback():
    async def run():
        cancelled = asyncio.Event()

        async def stalled():
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        with pytest.raises(TimeoutError):
            await until_stopped(stalled(), asyncio.Event(), 0.01)
        assert cancelled.is_set()

    asyncio.run(run())


def test_connection_and_playback_complete_within_shared_deadline():
    async def run():
        async def playback():
            await asyncio.sleep(0)
            await asyncio.sleep(0)

        assert await until_stopped(playback(), asyncio.Event(), 1)

    asyncio.run(run())
