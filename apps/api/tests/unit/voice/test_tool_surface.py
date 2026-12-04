"""Regression tests for the LLM-facing tool surface.

These tests pin two production invariants:

1. `prepare_appointment_booking` is a server-side helper only — the LLM must
   never be able to invoke it. Exposing both `prepare_*` and `confirm_*` with
   identical signatures wasted ~350 input tokens per turn and caused
   "which one do I call?" ambiguity, especially on multilingual calls where
   the model would sometimes call `prepare` after readback and never commit.

2. `_tools_for_stage` returns a STABLE tool allowlist across every
   booking-flow stage (INTAKE, AVAILABILITY, SLOT_SELECTION, BOOKING_DETAILS,
   BOOKING_CONFIRMATION, IDENTITY_VERIFIED). A per-stage tool slice:
       - busts the LLM provider's prompt cache every stage transition, and
       - produces incorrect 400s when a human naturally completes multiple
         steps (name + slot + confirm) in one utterance while the FSM is
         still mid-stage.
   Only IDENTITY_LOOKUP narrows the surface (identity + escape hatches only),
   because we must verify the caller before exposing cancel/reschedule.
"""

from types import SimpleNamespace

import pytest

from app.services.voice.session import tools as tools_module
from app.services.voice.workflow.state import WorkflowStage


def _agent_class():
    """Find the ClinicVoiceAgent class dynamically so a future rename
    doesn't silently invalidate these tests."""
    for name in dir(tools_module):
        obj = getattr(tools_module, name)
        if isinstance(obj, type) and hasattr(obj, "_tools_for_stage"):
            return obj
    raise AssertionError("No agent class exposes _tools_for_stage")


def _fake_tool(name: str):
    """Mimic the shape of a livekit.agents.llm.function_tool return value.

    We only need `info.name` for `_tools_for_stage` to filter correctly.
    """
    return SimpleNamespace(info=SimpleNamespace(name=name), __name__=name)


def test_prepare_appointment_booking_is_not_an_llm_tool():
    """prepare_appointment_booking is a Python method but must NOT carry the
    @llm.function_tool() marker that would expose it to the model."""
    target_cls = _agent_class()
    prepare = target_cls.prepare_appointment_booking
    confirm = target_cls.confirm_appointment_booking

    def _wraps_an_llm_tool(fn) -> bool:
        # livekit.agents.llm.function_tool returns a FunctionTool object whose
        # repr starts with 'FunctionTool'; a plain async method does not. We
        # also look for a few plausible attribute markers for forward-compat.
        if type(fn).__name__ == "FunctionTool":
            return True
        for attr in (
            "__livekit_agents_tool_info__",
            "__function_tool__",
            "_livekit_tool_info",
            "livekit_tool_info",
            "tool_info",
            "_tool_info",
        ):
            if hasattr(fn, attr):
                return True
        return False

    # Sanity: confirm_* must still be a tool, otherwise our negative check
    # on prepare_* is meaningless.
    assert _wraps_an_llm_tool(confirm), (
        "confirm_appointment_booking lost its function_tool decorator. "
        "If livekit-agents changed how it marks tools, update the probe."
    )
    assert not _wraps_an_llm_tool(prepare), (
        "prepare_appointment_booking must remain a server-side helper. "
        "If you re-exposed it to the LLM, the two-tool booking anti-pattern "
        "returns and so does the ~350-token/turn overhead."
    )


def _agent_with_stage(stage: WorkflowStage, *, patient_verified=False, booking_confirmed=False):
    cls = _agent_class()
    agent = cls.__new__(cls)
    agent.workflow = SimpleNamespace(
        stage=stage,
        patient_verified=patient_verified,
        booking_confirmed=booking_confirmed,
    )
    return agent


FULL_TOOL_LIST = [
    _fake_tool(n)
    for n in (
        "search_doctor_slots",
        "prepare_appointment_booking",
        "confirm_appointment_booking",
        "reschedule_appointment",
        "cancel_appointment",
        "lookup_clinic_faq",
        "check_doctor_live_status",
        "verify_patient_identity",
        "transfer_to_reception",
        "deflect_emergency",
        "end_call",
    )
]


def _names(tool_list):
    return {t.info.name for t in tool_list}


@pytest.mark.parametrize(
    "stage",
    [
        WorkflowStage.INTAKE,
        WorkflowStage.AVAILABILITY,
        WorkflowStage.SLOT_SELECTION,
        WorkflowStage.BOOKING_DETAILS,
        WorkflowStage.BOOKING_CONFIRMATION,
        WorkflowStage.IDENTITY_VERIFIED,
    ],
)
def test_prepare_is_never_exposed_to_llm(stage):
    """No booking-flow stage should ever leak prepare_appointment_booking
    into the tool list sent to the LLM — it is a server-side helper only."""
    agent = _agent_with_stage(stage, patient_verified=True)
    exposed = _names(agent._tools_for_stage(FULL_TOOL_LIST))
    assert "prepare_appointment_booking" not in exposed


def test_tool_surface_is_byte_stable_across_booking_stages():
    """The LLM tool JSON schema is the prompt-cache key for Gemini/OpenAI.
    Every booking-flow stage after INTAKE must present the SAME tool set
    (ignoring the reschedule/cancel bump, which is gated on a persistent
    server flag — not a stage transition)."""
    stable_stages = [
        WorkflowStage.AVAILABILITY,
        WorkflowStage.SLOT_SELECTION,
        WorkflowStage.BOOKING_DETAILS,
        WorkflowStage.BOOKING_CONFIRMATION,
    ]
    surfaces = [_names(_agent_with_stage(stage)._tools_for_stage(FULL_TOOL_LIST)) for stage in stable_stages]
    for s in surfaces[1:]:
        assert s == surfaces[0], (
            "Tool surface differs between booking stages — this busts the "
            "LLM prompt cache every state transition. Keep _OPERATIONAL_TOOLS "
            "shared across stages and enforce invariants server-side."
        )


def test_confirm_appointment_booking_is_always_exposed_in_booking_flow():
    """A human caller can complete 'name + slot + please book' in one turn.
    The LLM MUST be able to call confirm_appointment_booking regardless of
    which internal stage we think we are in, or we hard-fail those callers."""
    for stage in (
        WorkflowStage.INTAKE,
        WorkflowStage.AVAILABILITY,
        WorkflowStage.SLOT_SELECTION,
        WorkflowStage.BOOKING_DETAILS,
        WorkflowStage.BOOKING_CONFIRMATION,
        WorkflowStage.IDENTITY_VERIFIED,
    ):
        agent = _agent_with_stage(stage)
        assert "confirm_appointment_booking" in _names(agent._tools_for_stage(FULL_TOOL_LIST)), (
            f"confirm_appointment_booking disappeared in stage {stage.value}. "
            "Business invariants (readback consent, identity) must be enforced "
            "server-side via ConfirmationGate and authorize_booking, not by "
            "hiding the tool from the model."
        )


def test_identity_lookup_narrows_surface_to_identity_and_escape_hatches_only():
    """Mid cancel/reschedule, before we know who is calling, the only
    allowed actions are: confirm identity, transfer, deflect emergency, hang up.
    Booking and FAQ tools would let the caller bypass identity verification."""
    agent = _agent_with_stage(WorkflowStage.IDENTITY_LOOKUP)
    exposed = _names(agent._tools_for_stage(FULL_TOOL_LIST))
    assert exposed == {
        "verify_patient_identity",
        "transfer_to_reception",
        "deflect_emergency",
        "end_call",
    }


def test_reschedule_and_cancel_require_verification_or_prior_booking():
    """reschedule / cancel must not appear until we have persistent evidence
    the caller controls a record: either we just booked (booking_confirmed)
    or we explicitly verified them (patient_verified). This is one flag check
    instead of a per-stage override list."""
    unverified = _agent_with_stage(WorkflowStage.INTAKE)
    assert "reschedule_appointment" not in _names(unverified._tools_for_stage(FULL_TOOL_LIST))
    assert "cancel_appointment" not in _names(unverified._tools_for_stage(FULL_TOOL_LIST))

    verified = _agent_with_stage(WorkflowStage.INTAKE, patient_verified=True)
    assert "reschedule_appointment" in _names(verified._tools_for_stage(FULL_TOOL_LIST))
    assert "cancel_appointment" in _names(verified._tools_for_stage(FULL_TOOL_LIST))

    booked = _agent_with_stage(WorkflowStage.INTAKE, booking_confirmed=True)
    assert "reschedule_appointment" in _names(booked._tools_for_stage(FULL_TOOL_LIST))
    assert "cancel_appointment" in _names(booked._tools_for_stage(FULL_TOOL_LIST))
