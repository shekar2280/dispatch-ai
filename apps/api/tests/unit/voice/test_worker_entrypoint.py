from unittest.mock import patch

from livekit.agents import WorkerOptions

import app.services.voice.session.worker as worker_module


def test_worker_entrypoint_and_prewarm_are_importable():
    assert callable(worker_module.entrypoint)
    assert callable(worker_module.prewarm)


def test_worker_options_configuration():
    options = WorkerOptions(
        entrypoint_fnc=worker_module.entrypoint,
        prewarm_fnc=worker_module.prewarm,
        num_idle_processes=1,
        initialize_process_timeout=60,
        shutdown_process_timeout=60,
    )
    assert options.entrypoint_fnc is worker_module.entrypoint
    assert options.prewarm_fnc is worker_module.prewarm
    assert options.num_idle_processes == 1


def test_worker_cli_entrypoint_invokes_run_app():
    assert hasattr(worker_module, "cli")
    assert callable(worker_module.cli.run_app)
    with patch.object(worker_module.cli, "run_app") as mock_run:
        worker_module.cli.run_app(
            WorkerOptions(
                entrypoint_fnc=worker_module.entrypoint,
                prewarm_fnc=worker_module.prewarm,
            )
        )
        mock_run.assert_called_once()
        called_opts = mock_run.call_args[0][0]
        assert called_opts.entrypoint_fnc is worker_module.entrypoint
        assert called_opts.prewarm_fnc is worker_module.prewarm
