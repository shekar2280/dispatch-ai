# Voice agent package

Everything in this directory is owned by the voice / telephony flow:
LiveKit session lifecycle, Deepgram / Groq / Gemini provider routing,
language detection, workflow state, acoustic probes, observability,
booking consent, and the LLM-facing tool definitions.

## Rules of engagement

These rules apply inside `app/services/voice/**` and `app/services/audio/**`.
They are the project's contract between the voice team and the clinic team —
breaking one of them is likely to cause a silent production regression that
won't show up until a real call.

### 1. Voice may call clinic ONLY through declared adapters

Allowed cross-domain imports from this package:

- `app.services.voice.handlers.clinic_tool_handler` — the single adapter
  that calls into clinic services. All clinic business logic (appointments,
  patients, billing) that the LLM invokes goes through this one module.
- `app.services.clinic.config` (via `app.core.clinic_config` currently) —
  pure config lookups (timezone, booking integer). No side effects.
- `app.models.*` — SQLAlchemy models are shared.
- `app.schemas.*` — Pydantic DTOs are shared.
- `app.core.*` — security, database, phone utilities.

**Not allowed**: importing `app.services.appointments.*`, `app.services.patients.*`,
`app.services.billing.*`, or `app.services.clinic.*` directly from anywhere
in `voice/` *other than* `clinic_tool_handler.py`. That handler is the
chokepoint; if a tool needs clinic data, extend the handler, don't bypass it.

### 2. Server-side invariants, not model-side invariants

The LLM is UNTRUSTED. It will hallucinate arguments, skip steps, retry on
network errors, and occasionally completely misunderstand the caller.
Every business invariant must live server-side:

- `ConfirmationGate.permits()` enforces readback-before-commit.
- `authorize_booking()` enforces caller-is-on-call-and-not-ended.
- `record_mutation_operation()` enforces idempotency across LLM retries.
- `duplicate_active_visit` enforces no-double-booking across call recalls.

Do NOT enforce any of these by filtering the tool list sent to the LLM. See
`_tools_for_stage` in `session/tools.py` — it is intentionally a stable,
near-constant allowlist. Narrowing tools per stage busts the prompt cache
and causes human callers who finish multiple workflow steps in one utterance
to hit tool-call errors instead of being served.

### 3. Language once locked stays locked

After two confident native-script finals, `LanguageController.is_hard_locked`
is true and the acoustic probe is suppressed for the rest of the call. Mid-call
language flips are rare and almost always STT jitter, not caller intent. The
only legitimate way to change language mid-call is `switch_explicit_choice()`,
which resets the streak.

## Package map

```
voice/
  session/      LiveKit agent class, LLM node, TTS node, tool definitions
  language/     Detection, controller, acoustic probe, localization
  workflow/     State machine, router, handlers, responses, checkpoints
  providers/    Budget, circuit breaker, cost ledger, provider router
  observability/ Call logger, event journal, metrics, telemetry
  handlers/     Clinic tool adapter (THE boundary), emergency tools
  booking_consent.py
  lifecycle.py
  retention.py
  country_emergency.py
  triage.py
  tool_execution.py
```

## Known Phase 2 work (not yet done)

- `session/tools.py` is 1,347 lines — needs splitting into `agent.py` /
  `llm_node.py` / `tools.py`.
- `language/controller.py` is 1,513 lines — needs splitting into
  `controller.py` / `scripts.py` / `romanization.py` / `region_fsm.py`.
- The voice/audio split is still implicit; audio services should probably
  move under `voice/audio/` since clinic consumers of audio are only for
  reading TTS voice catalogs (which can be a thin read-model).
