FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PATH=/opt/venv/bin:$PATH
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN pip install --timeout 120 --retries 5 -r requirements.txt \
    && python -m pip uninstall -y pip setuptools wheel \
    && find /opt/venv -depth -type d \( -name tests -o -name test \) -path "*/site-packages/*" -exec rm -rf {} + \
    && find /opt/venv -type f \( -name "*.pyi" -o -name "*.c" -o -name "*.h" -o -name "*.pxd" -o -name "*.pyx" \) -delete
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN python -c "import tiktoken; tiktoken.get_encoding('o200k_harmony')" \
    && python -c "import numpy, av, onnxruntime, livekit.agents, livekit.plugins.silero, livekit.plugins.groq, livekit.plugins.google, livekit.plugins.deepgram, sqlalchemy, asyncpg, reportlab, twilio.request_validator"

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN addgroup --system app && adduser --system --ingroup app app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/tiktoken /opt/tiktoken
COPY --chown=app:app . .
RUN sed -i 's/\r$//' entrypoint.sh && chmod +x entrypoint.sh

EXPOSE 8000

USER app
ENTRYPOINT ["./entrypoint.sh"]
