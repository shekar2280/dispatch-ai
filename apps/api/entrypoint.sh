#!/bin/bash
set -e

if [ "$#" -eq 0 ]; then
    set -- uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --ws wsproto --log-level info --proxy-headers --forwarded-allow-ips "*"
fi
if [ "${ENVIRONMENT:-development}" = "development" ] && [ "${RELOAD:-false}" = "true" ]; then
    if [ "$1" = "uvicorn" ]; then
        set -- "$@" --reload --reload-dir app
    fi
fi
if [ "$1" = "uvicorn" ] && [ "${RUN_VOICE_WORKER_IN_API:-false}" = "true" ]; then
    (
        while true; do
            python -u -m app.services.voice.session.worker start || true
            echo "voice worker exited; restarting in 5s" >&2
            sleep 5
        done
    ) &
fi
exec "$@"
