'use client';

import { useState, useRef, useEffect, useCallback } from 'react';
import {
  X,
  AlertCircle,
  Check,
  Plus,
  Languages,
} from 'lucide-react';
import {
  PhoneCall,
  PhoneDisconnect,
  Microphone,
  MicrophoneSlash,
  SpeakerHigh,
  ArrowClockwise,
  ChatText,
  CaretDown,
  UserCircle,
  ShieldCheck,
  Clock,
  MagnifyingGlass,
} from '@phosphor-icons/react';
import {
  Room,
  RoomEvent,
  TranscriptionSegment,
  Participant,
  ParticipantKind,
  RemoteTrack,
  Track,
  setLogLevel,
  createLocalAudioTrack,
  LocalAudioTrack,
} from 'livekit-client';
import { VoiceSimulatorModalProps, ChatTurn } from '@/types';
import { API_BASE_URL } from '@/lib/constants';
import { useOrgId } from '@/components/providers/OrgContext';
import {
  useClinicPatientsQuery,
  useVoiceAllowanceQuery,
  voiceAllowanceQueryKey,
} from '../../_hooks/useClinicQueries';
import { createClient } from '@/lib/supabase/client';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { fetchSimulatorClinicDetails } from './voiceSimulatorApi';
import {
  advanceLanguageTracker,
  applyCorrectedTranscriptToSegmentMap,
  applyLiveKitTranscriptSegment,
  buildChatTurnsFromSegments,
  flushQueuedSimulatorFailures,
  INITIAL_LANGUAGE_TRACKER,
  normalizeCallerNumber,
  parseSimulatorDataPacket,
  queueSimulatorFailure,
  sanitizeErrorMessage,
  type DetectedLanguageState,
  type LanguageDetectionStatus,
  type LanguageDetectionTracker,
  type PendingSimulatorFailure,
  type SimulatorFailureSyncDeps,
  type SimulatorMode,
  type TranscriptSegmentEntry,
} from './voiceSimulatorUtils';

type WindowWithWebkitAudioContext = Window & {
  webkitAudioContext?: typeof AudioContext;
};

interface SimulatorStartResponse {
  room_name: string;
  server_url: string;
  token: string;
  call_id?: string;
  call_budget_seconds?: number;
  call_mode?: SimulatorMode;
}

interface SimulatorErrorResponse {
  detail?: string | { code?: string; message?: string };
}

const STATUS_BADGE_THEMES: Record<LanguageDetectionStatus, { container: string; icon: string; chip: string; label: string }> = {
  detecting: {
    container: 'border-neutral-200 bg-neutral-50 text-neutral-700',
    icon: 'text-neutral-500 motion-safe:animate-pulse',
    chip: 'bg-neutral-200 text-neutral-700',
    label: 'Confirming',
  },
  locked: {
    container: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    icon: 'text-emerald-600',
    chip: 'bg-emerald-100 text-emerald-800',
    label: 'Locked',
  },
  switched: {
    container: 'border-sky-200 bg-sky-50 text-sky-800',
    icon: 'text-sky-600',
    chip: 'bg-sky-100 text-sky-800',
    label: 'Switched',
  },
  unsupported: {
    container: 'border-amber-200 bg-amber-50 text-amber-800',
    icon: 'text-amber-600',
    chip: 'bg-amber-100 text-amber-800',
    label: 'Unsupported',
  },
  low_confidence: {
    container: 'border-amber-200 bg-amber-50 text-amber-800',
    icon: 'text-amber-600',
    chip: 'bg-amber-100 text-amber-800',
    label: 'Fallback',
  },
};

function LanguageStatusBadge({
  detection,
  isDetectingPlaceholder,
}: {
  detection: DetectedLanguageState | null;
  isDetectingPlaceholder: boolean;
}) {
  if (!detection) {
    if (!isDetectingPlaceholder) return null;
    return (
      <div
        role="status"
        aria-label="Language detection status"
        className="flex items-center gap-1.5 rounded-full border border-neutral-200 bg-neutral-50 px-3 py-1 text-xs text-neutral-600"
      >
        <Languages className="h-3.5 w-3.5 text-neutral-400 motion-safe:animate-pulse" aria-hidden="true" />
        <span>Detecting language…</span>
      </div>
    );
  }

  const theme = STATUS_BADGE_THEMES[detection.status];
  const candidateLabel = detection.candidateName && detection.candidateName !== 'Unknown'
    ? detection.candidateName
    : detection.candidateCode
      ? detection.candidateCode.toUpperCase()
      : null;

  return (
    <div
      role="status"
      aria-label="Language detection status"
      className={`flex flex-wrap items-center justify-center gap-1.5 rounded-full border px-3 py-1 text-xs ${theme.container}`}
    >
      <Languages className={`h-3.5 w-3.5 ${theme.icon}`} aria-hidden="true" />
      <span>
        {detection.status === 'detecting' ? (
          candidateLabel
            ? <>Detecting <strong className="text-ink">{candidateLabel}</strong>…</>
            : 'Detecting language…'
        ) : detection.status === 'unsupported' ? (
          <>
            <strong className="text-ink">{candidateLabel || 'Language'}</strong>
            {detection.candidateCode ? ` (${detection.candidateCode})` : ''}
            {` · Using ${detection.name}`}
          </>
        ) : detection.status === 'low_confidence' ? (
          candidateLabel
            ? <>Low confidence ({candidateLabel}) · Using <strong className="text-ink">{detection.name}</strong></>
            : <>Unclear speech · Using <strong className="text-ink">{detection.name}</strong></>
        ) : (
          <>
            Language: <strong className="text-ink">{detection.name}</strong> ({detection.code})
          </>
        )}
      </span>
      {detection.confidence > 0 && (
        <span className="rounded-full bg-neutral-200 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums">
          {detection.confidence}%
        </span>
      )}
      <span className={`rounded-full px-1.5 py-0.5 text-[11px] font-semibold ${theme.chip}`}>
        {theme.label}
      </span>
    </div>
  );
}

if (typeof window !== 'undefined') {
  setLogLevel('warn');
}

function getSimulatorFailureSyncDeps(): SimulatorFailureSyncDeps {
  return {
    apiBaseUrl: API_BASE_URL,
    getAccessToken: async () => {
      const supabase = createClient();
      const { data: { session } } = await supabase.auth.getSession();
      return session?.access_token;
    },
  };
}

export function VoiceSimulatorModal({ isOpen, onClose, orgId: propOrgId }: VoiceSimulatorModalProps) {
  const activeOrgId = useOrgId();
  const orgId = propOrgId || activeOrgId;
  const queryClient = useQueryClient();
  const { data: clinicPatients = [] } = useClinicPatientsQuery(orgId, isOpen);
  const [callerPhone, setCallerPhone] = useState('+91 98765 43210');
  const [callerName, setCallerName] = useState('');
  const [selectedCallerId, setSelectedCallerId] = useState<string | null>(null);
  const [isCallerPickerOpen, setIsCallerPickerOpen] = useState(false);
  const [callerSearch, setCallerSearch] = useState('');
  const [activeCallerIndex, setActiveCallerIndex] = useState(0);
  const [callerPickerPlacement, setCallerPickerPlacement] = useState<'above' | 'below'>('below');
  const [callerOptionsHeight, setCallerOptionsHeight] = useState(168);
  const callerPickerRef = useRef<HTMLDivElement | null>(null);
  const callerPickerButtonRef = useRef<HTMLButtonElement | null>(null);
  const callerSearchRef = useRef<HTMLInputElement | null>(null);
  const { data: clinicDetails = null } = useQuery({
    queryKey: ['clinic', 'simulator-org', orgId],
    queryFn: () => fetchSimulatorClinicDetails(orgId as string),
    enabled: Boolean(isOpen && orgId),
    staleTime: 10 * 60_000,
  });
  const allowanceQuery = useVoiceAllowanceQuery(isOpen ? orgId : null);
  const voiceAllowance = allowanceQuery.data ?? null;
  const allowanceStatus: 'loading' | 'ready' | 'error' = voiceAllowance
    ? 'ready'
    : allowanceQuery.isError ? 'error' : 'loading';
  const allowanceErrorMsg = allowanceQuery.error
    ? sanitizeErrorMessage(allowanceQuery.error instanceof Error ? allowanceQuery.error.message : null)
    : null;
  const refreshAllowance = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: voiceAllowanceQueryKey(orgId) });
  }, [orgId, queryClient]);
  const [sessionLimit, setSessionLimit] = useState(300);
  const [limitReached, setLimitReached] = useState(false);
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const callStartedAtRef = useRef<number | null>(null);

  const [callState, setCallState] = useState<'idle' | 'dialing' | 'ringing' | 'connected' | 'ended'>('idle');
  const [isAiSpeaking, setIsAiSpeaking] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [chatLog, setChatLog] = useState<ChatTurn[]>([]);
  const [callSeconds, setCallSeconds] = useState(0);
  const [languageTracker, setLanguageTracker] = useState<LanguageDetectionTracker>(INITIAL_LANGUAGE_TRACKER);
  const detectedLanguage = languageTracker.current;
  const simulatorMode: SimulatorMode = 'receptionist';
  const [autoDetectActive, setAutoDetectActive] = useState(true);

  const roomRef = useRef<Room | null>(null);
  const microphoneRef = useRef<LocalAudioTrack | null>(null);
  const callAttemptRef = useRef(0);
  const connectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const callerIdentityEditedRef = useRef(false);
  const roomNameRef = useRef<string | null>(null);
  const callIdRef = useRef<string | null>(null);
  const callConnectedRef = useRef(false);
  const previousOrgIdRef = useRef<string | undefined>(orgId);
  const simulatorEndReasonRef = useRef<PendingSimulatorFailure['call_outcome']>('caller_abandoned');
  const ringAudioCtxRef = useRef<AudioContext | null>(null);
  const ringOscillatorRef = useRef<{ stop: () => void } | null>(null);
  const segmentMapRef = useRef<Map<string, TranscriptSegmentEntry>>(new Map());
  const supersededSegmentIdsRef = useRef<Set<string>>(new Set());
  const chatScrollRef = useRef<HTMLDivElement | null>(null);
  const phoneMatches = clinicPatients.filter(
    (patient) => normalizeCallerNumber(patient.phone) === normalizeCallerNumber(callerPhone)
  );
  const matchedPatient = phoneMatches.find((patient) => patient.id === selectedCallerId)
    ?? (phoneMatches.length === 1 ? phoneMatches[0] : undefined);
  const needsCallerSelection = phoneMatches.length > 1 && !matchedPatient;
  const savedCallerProfiles = Array.from(
    new Map(
      clinicPatients.map((patient) => [patient.id, patient] as const)
    ).values()
  );
  const filteredCallerProfiles = savedCallerProfiles.filter((patient) => {
    const query = callerSearch.trim().toLowerCase();
    return patient.name.toLowerCase().includes(query)
      || (normalizeCallerNumber(query).length > 0 && normalizeCallerNumber(patient.phone).includes(normalizeCallerNumber(query)));
  });
  const simulatorCallerName = callerName.trim() || matchedPatient?.name || 'Incoming Caller';
  const isCalling = callState === 'dialing' || callState === 'ringing' || callState === 'connected';
  const configuredCallLimit = Math.min(300, Math.max(1, voiceAllowance?.max_call_seconds ?? 300));
  const maxCallSeconds = callState === 'idle' ? configuredCallLimit : sessionLimit;
  const remainingCallSeconds = Math.max(0, maxCallSeconds - callSeconds);
  const isNearCallLimit = callState === 'connected' && remainingCallSeconds <= 30;
  const quotaExhausted = voiceAllowance !== null && voiceAllowance.max_call_seconds <= 0;
  const canStartCall = Boolean(orgId) && normalizeCallerNumber(callerPhone).length >= 10
    && allowanceStatus === 'ready' && !quotaExhausted && !isCalling && !needsCallerSelection;

  function chooseCaller(patient?: (typeof clinicPatients)[number]) {
    setSelectedCallerId(patient?.id ?? null);
    setCallerPhone(patient?.phone ?? '');
    setCallerName(patient?.name ?? '');
    setIsCallerPickerOpen(false);
    setCallerSearch('');
    callerPickerButtonRef.current?.focus();
  }

  useEffect(() => {
    if (!isCallerPickerOpen) return;
    callerSearchRef.current?.focus();
    const positionPicker = () => {
      const trigger = callerPickerButtonRef.current?.getBoundingClientRect();
      const dialog = dialogRef.current?.getBoundingClientRect();
      if (!trigger || !dialog) return;
      const below = Math.min(dialog.bottom, window.innerHeight) - trigger.bottom;
      const above = trigger.top - Math.max(dialog.top, 0);
      const openAbove = below < 220 && above > below;
      setCallerPickerPlacement(openAbove ? 'above' : 'below');
      setCallerOptionsHeight(Math.max(64, Math.min(210, window.innerHeight * 0.28, (openAbove ? above : below) - 104)));
    };
    positionPicker();
    window.addEventListener('resize', positionPicker);
    const dialog = dialogRef.current;
    dialog?.addEventListener('scroll', positionPicker);
    const dismiss = (event: PointerEvent) => {
      if (!callerPickerRef.current?.contains(event.target as Node)) setIsCallerPickerOpen(false);
    };
    document.addEventListener('pointerdown', dismiss);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      window.removeEventListener('resize', positionPicker);
      dialog?.removeEventListener('scroll', positionPicker);
    };
  }, [isCallerPickerOpen]);

  useEffect(() => {
    document.getElementById(`simulator-caller-option-${activeCallerIndex}`)?.scrollIntoView({ block: 'nearest' });
  }, [activeCallerIndex]);

  const endLiveCallRef = useRef<((showSummary?: boolean) => Promise<void>) | null>(null);

  const resetSimulatorSessionState = useCallback(() => {
    setCallState('idle');
    setCallSeconds(0);
    setLimitReached(false);
    setChatLog([]);
    setLanguageTracker(INITIAL_LANGUAGE_TRACKER);
    setAutoDetectActive(true);
    setErrorMsg(null);
    setIsMuted(false);
    setAudioBlocked(false);
    setIsAiSpeaking(false);
    segmentMapRef.current.clear();
    supersededSegmentIdsRef.current.clear();
    callStartedAtRef.current = null;
    callConnectedRef.current = false;
    callIdRef.current = null;
  }, []);

  useEffect(() => {
    if (!isOpen) {
      previousOrgIdRef.current = orgId;
      if (roomRef.current || roomNameRef.current) {
        void endLiveCallRef.current?.(false);
      }
      resetSimulatorSessionState();
      return;
    }

    if (previousOrgIdRef.current !== orgId) {
      previousOrgIdRef.current = orgId;
      if (roomRef.current || roomNameRef.current) {
        void endLiveCallRef.current?.(false);
      }
      resetSimulatorSessionState();
    }

    if (dialogRef.current && !dialogRef.current.open) dialogRef.current.showModal();
    void flushQueuedSimulatorFailures(getSimulatorFailureSyncDeps());
  }, [isOpen, orgId, resetSimulatorSessionState]);

  useEffect(() => {
    let timer: NodeJS.Timeout | null = null;
    if (callState === 'connected') {
      timer = setInterval(() => {
        const elapsed = Math.floor((Date.now() - (callStartedAtRef.current ?? Date.now())) / 1000);
        setCallSeconds(Math.min(elapsed, sessionLimit));
        if (elapsed >= sessionLimit) {
          setLimitReached(true);
          void endLiveCallRef.current?.(true);
        }
      }, 1000);
    }

    return () => {
      if (timer) clearInterval(timer);
    };
  }, [callState, sessionLimit]);

  useEffect(() => {
    const flushPendingFailures = () => { void flushQueuedSimulatorFailures(getSimulatorFailureSyncDeps()); };
    window.addEventListener('online', flushPendingFailures);
    return () => window.removeEventListener('online', flushPendingFailures);
  }, []);

  useEffect(() => {
    const endOnExit = () => { void endLiveCallRef.current?.(false); };
    window.addEventListener('pagehide', endOnExit);
    return () => {
      window.removeEventListener('pagehide', endOnExit);
      endOnExit();
    };
  }, []);

  useEffect(() => {
    if (chatScrollRef.current) {
      chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
    }
  }, [chatLog]);


  function startRingingSound() {
    try {
      stopRingingSound();
      const AudioCtx = window.AudioContext || (window as WindowWithWebkitAudioContext).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      ringAudioCtxRef.current = ctx;

      let isRunning = true;
      let timeoutId: ReturnType<typeof setTimeout> | null = null;

      const playBurst = () => {
        if (!isRunning || ctx.state === 'closed') return;
        try {
          const osc1 = ctx.createOscillator();
          const osc2 = ctx.createOscillator();
          const gain = ctx.createGain();

          osc1.type = 'sine';
          osc2.type = 'sine';
          osc1.frequency.value = 440;
          osc2.frequency.value = 480;

          gain.gain.setValueAtTime(0.03, ctx.currentTime);
          gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 1.6);

          osc1.connect(gain);
          osc2.connect(gain);
          gain.connect(ctx.destination);

          osc1.start();
          osc2.start();
          osc1.stop(ctx.currentTime + 1.6);
          osc2.stop(ctx.currentTime + 1.6);
        } catch { }

        timeoutId = setTimeout(playBurst, 3500);
      };

      playBurst();

      ringOscillatorRef.current = {
        stop: () => {
          isRunning = false;
          if (timeoutId) clearTimeout(timeoutId);
          try {
            ctx.close();
          } catch { }
        },
      };
    } catch { }
  }

  function stopRingingSound() {
    if (ringOscillatorRef.current) {
      ringOscillatorRef.current.stop();
      ringOscillatorRef.current = null;
    }
    ringAudioCtxRef.current = null;
  }

  async function startLiveCall() {
    if (roomRef.current || !orgId || !canStartCall) return;
    const activeMode = simulatorMode;
    const attempt = ++callAttemptRef.current;
    setErrorMsg(null);
    setLanguageTracker(INITIAL_LANGUAGE_TRACKER);
    setAutoDetectActive(clinicDetails?.autoDetectEnabled ?? true);
    setChatLog([]);
    segmentMapRef.current.clear();
    supersededSegmentIdsRef.current.clear();
    setCallSeconds(0);
    setLimitReached(false);
    setSessionLimit(Math.min(configuredCallLimit, voiceAllowance?.remaining_seconds ?? configuredCallLimit));
    callStartedAtRef.current = null;
    callConnectedRef.current = false;
    callIdRef.current = null;
    setIsMuted(false);
    setAudioBlocked(false);
    setIsAiSpeaking(false);
    setCallState('dialing');
    roomNameRef.current = null;
    simulatorEndReasonRef.current = 'caller_abandoned';

    try {
      const room = new Room();
      roomRef.current = room;
      const markCallConnected = () => {
        if (attempt !== callAttemptRef.current || roomRef.current !== room) return;
        stopRingingSound();
        if (!callConnectedRef.current) {
          callConnectedRef.current = true;
          if (callStartedAtRef.current === null) callStartedAtRef.current = Date.now();
        }
        setCallState('connected');
      };
      room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
        if (roomRef.current === room) setAudioBlocked(!room.canPlaybackAudio);
      });
      await room.startAudio();
      const microphone = await createLocalAudioTrack({
        echoCancellation: true, noiseSuppression: true, autoGainControl: true,
      });
      if (attempt !== callAttemptRef.current) {
        microphone.stop();
        return;
      }
      microphoneRef.current = microphone;

      room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (attempt !== callAttemptRef.current || roomRef.current !== room) return;
        if (track.kind === Track.Kind.Audio) {
          const element = track.attach() as HTMLAudioElement;
          element.id = `livekit-audio-${track.sid || Date.now()}`;
          element.autoplay = true;
          element.muted = false;
          element.volume = 1;
          document.body.appendChild(element);
          setAudioBlocked(!room.canPlaybackAudio);
          void element.play().catch(() => {
            if (roomRef.current === room) setAudioBlocked(true);
          });
        }
        markCallConnected();
      });

      room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
        if (track.kind === Track.Kind.Audio) {
          track.detach().forEach((el) => el.remove());
        }
      });

      room.on(RoomEvent.ActiveSpeakersChanged, (speakers: Participant[]) => {
        if (attempt !== callAttemptRef.current || roomRef.current !== room) return;
        const isAgent = speakers.some((speaker) => (
          !speaker.isLocal && (
            speaker.isAgent
            || speaker.kind === ParticipantKind.AGENT
            || speaker.identity.includes('agent')
          )
        ));
        setIsAiSpeaking(isAgent);
      });

      room.on(RoomEvent.TranscriptionReceived, (segments: TranscriptionSegment[], participant?: Participant) => {
        if (attempt !== callAttemptRef.current || roomRef.current !== room) return;
        const isLocalUser = Boolean(
          participant?.isLocal || (room.localParticipant && participant?.identity === room.localParticipant.identity),
        );
        const isAgent = !isLocalUser && Boolean(
          participant && (
            participant.isAgent
            || participant.kind === ParticipantKind.AGENT
            || participant.identity.includes('agent')
          ),
        );
        const sender: 'ai' | 'user' = isAgent ? 'ai' : 'user';
        const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        let updated = false;

        for (const seg of segments) {
          if (
            applyLiveKitTranscriptSegment(
              segmentMapRef.current,
              seg.id,
              sender,
              seg.text ?? '',
              seg.final,
              nowTime,
              supersededSegmentIdsRef.current,
            )
          ) {
            updated = true;
          }
        }

        if (updated) {
          setChatLog(buildChatTurnsFromSegments(segmentMapRef.current));
        }
      });

      room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
        if (attempt !== callAttemptRef.current || roomRef.current !== room) return;
        const event = parseSimulatorDataPacket(payload, callIdRef.current);
        if (!event) return;
        if (event.type === 'call_state') {
          if (typeof event.autoDetect === 'boolean') {
            setAutoDetectActive(event.autoDetect);
          }
          if (event.state === 'connected') {
            markCallConnected();
          }
          return;
        }
        if (event.type === 'language_detected') {
          setLanguageTracker((previous) => advanceLanguageTracker(previous, event.detection, activeMode));
          return;
        }
        if (event.type === 'transcript' && event.corrected && event.role === 'guest') {
          const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
          if (
            applyCorrectedTranscriptToSegmentMap(
              segmentMapRef.current,
              event.text,
              event.previousText,
              event.eventId,
              nowTime,
              supersededSegmentIdsRef.current,
            )
          ) {
            setChatLog(buildChatTurnsFromSegments(segmentMapRef.current));
          }
          return;
        }
        if (event.type === 'line_busy') {
          stopRingingSound();
          setErrorMsg(sanitizeErrorMessage('line_busy'));
          simulatorEndReasonRef.current = 'line_busy';
          void endLiveCall(false);
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        if (attempt !== callAttemptRef.current || roomRef.current !== room) return;
        callAttemptRef.current += 1;
        if (connectTimerRef.current) clearTimeout(connectTimerRef.current);
        roomRef.current = null;
        roomNameRef.current = null;
        callIdRef.current = null;
        callConnectedRef.current = false;
        stopRingingSound();
        setIsAiSpeaking(false);
        document.querySelectorAll('[id^="livekit-audio-"]').forEach((el) => el.remove());
        setCallState((current) => (current === 'connected' ? 'ended' : 'idle'));
        microphoneRef.current?.stop();
        microphoneRef.current = null;
      });

      const supabase = createClient();
      const { data: { session } } = await supabase.auth.getSession();
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (session?.access_token) {
        headers['Authorization'] = `Bearer ${session.access_token}`;
      }
      if (orgId) {
        headers['X-Org-Id'] = orgId;
      }

      const res = await fetch(`${API_BASE_URL}/api/v1/calls/simulator/start`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          caller_phone: callerPhone,
          caller_name: simulatorCallerName,
          call_mode: activeMode,
        }),
      });

      if (!res.ok) {
        const failure = (await res.json().catch(() => null)) as SimulatorErrorResponse | null;
        const detailStr = typeof failure?.detail === 'string' ? failure.detail : (failure?.detail?.message || '');
        const detailCode = typeof failure?.detail === 'object' && failure.detail !== null ? failure.detail.code : undefined;
        if (res.status === 402) {
          refreshAllowance();
          throw new Error(detailStr || 'This clinic has used its available voice minutes.');
        }
        if (res.status === 409) {
          throw new Error('This clinic already has a call connecting or in progress.');
        }
        if (res.status === 429) {
          throw new Error('The voice line is busy. Please try again in a moment.');
        }
        if (res.status === 503) {
          throw new Error('Someone else is talking to the AI right now. This free demo handles a couple of calls at a time, so please try again in a minute.');
        }
        throw new Error(detailStr || 'Unable to reach the voice AI. The server may be waking up, so please try again in about a minute.');
      }

      const data = (await res.json()) as SimulatorStartResponse;
      if (attempt !== callAttemptRef.current) {
        if (typeof data.call_id === 'string' && data.call_id) {
          void queueSimulatorFailure({
            org_id: orgId, call_id: data.call_id, room_name: data.room_name,
            caller_phone: callerPhone, caller_name: simulatorCallerName, call_outcome: 'caller_abandoned'
          }, getSimulatorFailureSyncDeps());
        }
        return;
      }
      roomNameRef.current = data.room_name || null;
      callIdRef.current = typeof data.call_id === 'string' ? data.call_id : null;
      if (typeof data.call_budget_seconds === 'number' && data.call_budget_seconds > 0) {
        setSessionLimit(Math.min(configuredCallLimit, data.call_budget_seconds));
      }
      const connectPromise = room.connect(data.server_url, data.token);
      const timeoutPromise = new Promise<never>((_, reject) =>
        connectTimerRef.current = setTimeout(() => reject(new Error('Connection timed out. The voice assistant took too long to answer.')), 15000)
      );

      await Promise.race([connectPromise, timeoutPromise]);
      if (connectTimerRef.current) clearTimeout(connectTimerRef.current);
      if (attempt !== callAttemptRef.current) return;

      setCallState((current) => (current === 'connected' ? current : 'ringing'));
      const hasSubscribedAudio = Array.from(room.remoteParticipants.values()).some((participant) =>
        Array.from(participant.audioTrackPublications.values()).some((publication) => publication.isSubscribed)
      );
      if (hasSubscribedAudio) {
        markCallConnected();
      } else if (!callConnectedRef.current) {
        startRingingSound();
      }

      if (microphoneRef.current) await room.localParticipant.publishTrack(microphoneRef.current);
    } catch (err: unknown) {
      if (attempt !== callAttemptRef.current) return;
      callAttemptRef.current += 1;
      stopRingingSound();
      if (connectTimerRef.current) clearTimeout(connectTimerRef.current);
      microphoneRef.current?.stop();
      microphoneRef.current = null;
      if (orgId && callIdRef.current) {
        void queueSimulatorFailure({
          org_id: orgId,
          call_id: callIdRef.current,
          room_name: roomNameRef.current ?? '',
          caller_phone: callerPhone,
          caller_name: simulatorCallerName,
          call_outcome: 'service_unavailable',
        }, getSimulatorFailureSyncDeps());
      }
      roomNameRef.current = null;
      callIdRef.current = null;
      callConnectedRef.current = false;
      if (roomRef.current) {
        const failedRoom = roomRef.current;
        roomRef.current = null;
        void failedRoom.disconnect().catch(() => { });
      }
      document.querySelectorAll('[id^="livekit-audio-"]').forEach((el) => el.remove());
      setErrorMsg(sanitizeErrorMessage(err instanceof Error ? err.message : null));
      setCallState('idle');
    }
  }

  async function toggleMute() {
    if (!microphoneRef.current) return;
    try {
      const nextMuted = !isMuted;
      if (nextMuted) {
        await microphoneRef.current.mute();
      } else {
        await microphoneRef.current.unmute();
      }
      setIsMuted(nextMuted);
    } catch { }
  }

  async function endLiveCall(showSummary = true) {
    callAttemptRef.current += 1;
    if (connectTimerRef.current) clearTimeout(connectTimerRef.current);
    microphoneRef.current?.stop();
    microphoneRef.current = null;
    stopRingingSound();

    let settlement: Promise<void> | undefined;
    if (callIdRef.current && orgId) {
      settlement = queueSimulatorFailure({
        org_id: orgId,
        call_id: callIdRef.current,
        room_name: roomNameRef.current ?? '',
        caller_phone: callerPhone,
        caller_name: simulatorCallerName,
        call_outcome: simulatorEndReasonRef.current,
      }, getSimulatorFailureSyncDeps());
      simulatorEndReasonRef.current = 'caller_abandoned';
    }

    if (roomRef.current) {
      const endingRoom = roomRef.current;
      roomRef.current = null;
      void endingRoom.disconnect().catch(() => { });
    }
    roomNameRef.current = null;
    callIdRef.current = null;
    callConnectedRef.current = false;

    document.querySelectorAll('[id^="livekit-audio-"]').forEach((el) => el.remove());

    setIsAiSpeaking(false);
    if (settlement) void settlement.then(refreshAllowance);
    setCallState((current) => (showSummary && current === 'connected' ? 'ended' : 'idle'));
  }

  endLiveCallRef.current = endLiveCall;

  function formatTimer(totalSeconds: number) {
    const mins = Math.floor(totalSeconds / 60).toString().padStart(2, '0');
    const secs = (totalSeconds % 60).toString().padStart(2, '0');
    return `${mins}:${secs}`;
  }

  if (!isOpen) return null;

  const quotaPercent = voiceAllowance && voiceAllowance.limit_seconds > 0
    ? Math.min(100, Math.max(0, voiceAllowance.remaining_seconds / voiceAllowance.limit_seconds * 100)) : 0;
  const focusRing = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink/20 focus-visible:ring-offset-2";
  const closeSimulator = () => {
    if (roomRef.current || roomNameRef.current) {
      void endLiveCall(false);
    }
    resetSimulatorSessionState();
    onClose();
  };
  const orbStateClass = callState !== 'connected'
    ? 'border-line bg-gradient-to-b from-wash to-canvas text-neutral-400'
    : isAiSpeaking
    ? 'border-signal-deep/40 bg-gradient-to-b from-signal to-signal-deep text-white shadow-[0_8px_32px_rgba(154,123,63,0.3)]'
    : isMuted
    ? 'border-amber-300/60 bg-gradient-to-b from-amber-50 to-amber-100 text-amber-600'
    : 'border-signal/30 bg-gradient-to-b from-signal-soft to-canvas text-ink';

  const statusLabel = callState !== 'connected'
    ? (callState === 'dialing' ? 'Initializing…' : 'Ringing…')
    : isAiSpeaking ? 'Voice agent speaking' : isMuted ? 'Microphone muted' : 'Listening to user';

  const statusDotClass = callState !== 'connected'
    ? 'bg-amber-400 motion-safe:animate-pulse'
    : isAiSpeaking ? 'bg-signal-deep motion-safe:animate-pulse' : isMuted ? 'bg-amber-500' : 'bg-forest-500 motion-safe:animate-pulse';

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="voice-simulator-title"
      aria-describedby="voice-simulator-description"
      onCancel={(event) => { event.preventDefault(); closeSimulator(); }}
      className="m-auto w-[calc(100%-24px)] max-w-[520px] max-h-[94dvh] overflow-y-auto rounded-3xl border border-neutral-200/80 bg-white p-0 text-ink shadow-[0_32px_80px_rgba(0,0,0,0.18)] backdrop:bg-ink/60 backdrop:backdrop-blur-sm"
    >
      {/* Header */}
      <header className="flex items-center justify-between shrink-0 gap-3 px-5 py-3.5 sm:px-6">
        <div className="flex items-center gap-2.5">
          <h2 id="voice-simulator-title" className="text-sm font-semibold tracking-tight text-ink">Voice AI</h2>
          {allowanceStatus === 'ready' && voiceAllowance && (
            <span className="ml-1 flex items-center gap-1.5 rounded-full border border-neutral-200 bg-neutral-50 px-2 py-0.5 text-[11px] font-medium tabular-nums text-neutral-600">
              <Clock size={11} weight="regular" className="text-neutral-400" />
              {formatTimer(voiceAllowance.remaining_seconds)}
            </span>
          )}
        </div>
        <button type="button" onClick={closeSimulator} aria-label="Close voice simulator" className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-neutral-400 transition hover:bg-neutral-100 hover:text-ink ${focusRing}`}>
          <X className="h-4 w-4" />
        </button>
      </header>
      <p id="voice-simulator-description" className="sr-only">Experience your AI receptionist, live.</p>

      <div className="flex min-h-0 flex-col px-5 pb-5 sm:px-6 sm:pb-6">
        {/* Error toast */}
        {errorMsg && (
          <div role="alert" className="mb-4 shrink-0 flex items-start gap-2.5 rounded-2xl border border-rose-200/80 bg-gradient-to-r from-rose-50 to-rose-50/60 p-3.5 text-xs leading-relaxed text-rose-900">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />
            <div className="min-w-0 flex-1">
              <p className="font-semibold">Call failed</p>
              <p className="mt-0.5 text-rose-700">{errorMsg}</p>
            </div>
            <button type="button" onClick={() => setErrorMsg(null)} className="shrink-0 rounded-md p-0.5 text-rose-400 hover:text-rose-600"><X className="h-3.5 w-3.5" /></button>
          </div>
        )}

        {/* IDLE STATE */}
        {callState === 'idle' && (
          <div className="flex flex-col gap-4">
            {/* Caller picker */}
            <div
              ref={callerPickerRef}
              className="relative"
              onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setIsCallerPickerOpen(false); }}
              onKeyDown={(event) => {
                if (event.key === 'Escape' && isCallerPickerOpen) {
                  event.preventDefault();
                  event.stopPropagation();
                  setIsCallerPickerOpen(false);
                  callerPickerButtonRef.current?.focus();
                }
              }}
            >
              <button
                ref={callerPickerButtonRef}
                type="button"
                aria-labelledby="simulator-caller-label simulator-caller-value"
                aria-haspopup="listbox"
                aria-expanded={isCallerPickerOpen}
                aria-controls="simulator-caller-options"
                onClick={() => { setIsCallerPickerOpen(!isCallerPickerOpen); setCallerSearch(''); setActiveCallerIndex(0); }}
                className={`flex min-h-[52px] w-full items-center gap-3 rounded-2xl border bg-white px-3.5 py-2.5 text-left transition hover:border-neutral-300 ${isCallerPickerOpen ? 'border-ink/30 ring-2 ring-ink/10' : 'border-neutral-200'} ${focusRing}`}
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-neutral-100 text-neutral-500"><UserCircle size={20} weight="duotone" /></span>
                <span id="simulator-caller-value" className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] font-semibold text-ink">{needsCallerSelection ? 'Choose patient' : matchedPatient?.name || callerName || 'Select or add a caller'}</span>
                  <span className="block truncate text-xs text-neutral-500">{needsCallerSelection ? `${phoneMatches.length} patients share this number` : matchedPatient ? matchedPatient.phone : 'Saved patient or new number'}</span>
                </span>
                <CaretDown size={14} weight="bold" className={`shrink-0 text-neutral-400 transition-transform ${isCallerPickerOpen ? 'rotate-180' : ''}`} />
              </button>
              {isCallerPickerOpen && (
                <div className={`absolute inset-x-0 z-20 overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-[0_16px_48px_rgba(0,0,0,0.12)] ${callerPickerPlacement === 'above' ? 'bottom-full mb-2' : 'top-full mt-2'}`}>
                  <div className="relative m-2">
                    <MagnifyingGlass size={16} weight="regular" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400" />
                    <input
                      ref={callerSearchRef}
                      type="text"
                      role="combobox"
                      aria-label="Search saved callers"
                      aria-expanded="true"
                      aria-autocomplete="list"
                      aria-controls="simulator-caller-options"
                      aria-activedescendant={`simulator-caller-option-${activeCallerIndex}`}
                      value={callerSearch}
                      onChange={(event) => { setCallerSearch(event.target.value); setActiveCallerIndex(0); }}
                      onKeyDown={(event) => {
                        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                          event.preventDefault();
                          setActiveCallerIndex((index) => (index + (event.key === 'ArrowDown' ? 1 : -1) + filteredCallerProfiles.length + 1) % (filteredCallerProfiles.length + 1));
                        } else if (event.key === 'Enter') {
                          event.preventDefault();
                          chooseCaller(activeCallerIndex === 0 ? undefined : filteredCallerProfiles[activeCallerIndex - 1]);
                        } else if (event.key === 'Tab') setIsCallerPickerOpen(false);
                      }}
                      placeholder="Search by name or phone"
                      className={`h-10 w-full rounded-xl border border-neutral-200 bg-neutral-50 pl-9 pr-3 text-xs text-ink placeholder:text-neutral-400 ${focusRing}`}
                    />
                  </div>
                  <div id="simulator-caller-options" role="listbox" aria-label="Caller profiles" style={{ maxHeight: callerOptionsHeight }} className="overflow-y-auto overscroll-contain p-1.5 pt-0">
                    <button id="simulator-caller-option-0" type="button" role="option" tabIndex={-1} aria-selected={!matchedPatient} onClick={() => chooseCaller()} className={`flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left ${activeCallerIndex === 0 ? 'bg-neutral-100' : 'hover:bg-neutral-50'}`}>
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-dashed border-neutral-300 text-neutral-400"><Plus className="h-4 w-4" /></span>
                      <span className="min-w-0 flex-1"><span className="block text-xs font-semibold text-ink">New caller</span><span className="block text-[11px] text-neutral-500">First-time patient</span></span>
                      {!matchedPatient && <Check className="h-4 w-4 shrink-0 text-ink" />}
                    </button>
                    {filteredCallerProfiles.map((patient, index) => (
                      <button key={patient.id} id={`simulator-caller-option-${index + 1}`} type="button" role="option" tabIndex={-1} aria-selected={matchedPatient?.id === patient.id} onClick={() => chooseCaller(patient)} className={`mt-1 flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left ${activeCallerIndex === index + 1 ? 'bg-neutral-100' : 'hover:bg-neutral-50'}`}>
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-xs font-semibold text-ink">{patient.name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join('')}</span>
                        <span className="min-w-0 flex-1"><span className="block truncate text-xs font-semibold text-ink">{patient.name}</span><span className="mt-0.5 block truncate text-[11px] text-neutral-500">{patient.phone} {'·'} {patient.total_visits} {patient.total_visits === 1 ? 'visit' : 'visits'}</span></span>
                        {matchedPatient?.id === patient.id && <Check className="h-4 w-4 shrink-0 text-ink" />}
                      </button>
                    ))}
                  </div>
                  <p role="status" className="border-t border-neutral-100 px-3 py-2 text-[11px] text-neutral-500">{savedCallerProfiles.length === 0 ? 'No saved patients. Use a new caller.' : filteredCallerProfiles.length === 0 ? 'No match. Try another name.' : `${filteredCallerProfiles.length} saved ${'·'} ${'↑↓'} browse ${'·'} Enter select`}</p>
                </div>
              )}
            </div>

            {/* Phone + Name row */}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label htmlFor="voice-simulator-phone" className="text-[11px] font-semibold uppercase tracking-wider text-neutral-400 block">Phone</label>
                <input
                  id="voice-simulator-phone"
                  type="tel"
                  autoComplete="tel"
                  value={callerPhone}
                  onChange={(event) => {
                    const nextPhone = event.target.value;
                    callerIdentityEditedRef.current = true;
                    setSelectedCallerId(null);
                    setCallerPhone(nextPhone);
                    setCallerName('');
                  }}
                  placeholder="+91 98765 43210"
                  className={`ds-input font-mono text-[13px] ${focusRing}`}
                />
              </div>

              {matchedPatient ? (
                <div className="flex items-center gap-2.5 self-end rounded-xl bg-emerald-50/80 border border-emerald-200/60 px-3 py-2.5">
                  <ShieldCheck size={16} weight="fill" className="text-emerald-600 shrink-0" />
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-emerald-800 truncate">{matchedPatient.name}</p>
                    <p className="text-[11px] text-emerald-600">{matchedPatient.total_visits} {matchedPatient.total_visits === 1 ? 'visit' : 'visits'} {'·'} Last {matchedPatient.last_visit}</p>
                  </div>
                </div>
              ) : (
                <div className="space-y-1.5">
                  <label htmlFor="voice-simulator-name" className="text-[11px] font-semibold uppercase tracking-wider text-neutral-400 block">Name</label>
                  <input
                    id="voice-simulator-name"
                    type="text"
                    autoComplete="name"
                    value={callerName}
                    onChange={(event) => {
                      callerIdentityEditedRef.current = true;
                      setCallerName(event.target.value);
                    }}
                    placeholder="Optional"
                    className={`ds-input text-[13px] ${focusRing}`}
                  />
                </div>
              )}
            </div>

            {allowanceStatus === 'ready' && voiceAllowance && (
              <div className="flex items-center gap-3 text-xs text-neutral-500">
                <div className="h-1 flex-1 overflow-hidden rounded-full bg-neutral-100">
                  <div className={`h-full rounded-full transition-[width] ${quotaExhausted ? 'bg-rose-400' : quotaPercent < 25 ? 'bg-amber-400' : 'bg-ink/70'}`} style={{ width: `${quotaPercent}%` }} />
                </div>
                <span className="shrink-0 tabular-nums">{formatTimer(voiceAllowance.remaining_seconds)} left</span>
              </div>
            )}

            {allowanceStatus === 'error' && (
              <button type="button" onClick={refreshAllowance} className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 transition hover:bg-amber-100">
                <ArrowClockwise size={14} weight="regular" />
                <span>{allowanceErrorMsg || 'Connection failed'} {'—'} tap to retry</span>
              </button>
            )}

            <button
              type="button"
              onClick={allowanceStatus === 'error' && orgId ? refreshAllowance : startLiveCall}
              disabled={!canStartCall && (allowanceStatus !== 'error' || !orgId)}
              className={`group relative flex min-h-[52px] w-full items-center justify-center gap-2.5 overflow-hidden rounded-2xl bg-ink px-5 py-3.5 text-sm font-semibold text-white shadow-[0_2px_12px_rgba(26,26,23,0.25)] transition-all hover:shadow-[0_4px_20px_rgba(26,26,23,0.3)] disabled:opacity-50 disabled:shadow-none ${focusRing}`}
            >
              <PhoneCall size={18} weight="bold" />
              <span>{!orgId ? 'Choose a clinic first' : quotaExhausted ? 'No minutes left' : allowanceStatus === 'loading' ? 'Checking…' : allowanceStatus === 'error' ? 'Retry connection' : needsCallerSelection ? 'Choose a patient' : normalizeCallerNumber(callerPhone).length < 10 ? 'Enter phone number' : 'Call Reception'}</span>
            </button>
            <p className="text-center text-[11px] text-neutral-400">Microphone required {'·'} Calls are recorded.</p>
          </div>
        )}

        {audioBlocked && isCalling && (
          <button type="button" onClick={() => {
            void roomRef.current?.startAudio()
              .then(() => setAudioBlocked(false))
              .catch(() => setAudioBlocked(true));
          }} className="mb-3 rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-sm text-amber-900 font-medium w-full">
            <SpeakerHigh size={16} weight="bold" className="inline mr-2" />Enable call audio
          </button>
        )}

        {/* CALLING STATE */}
        {isCalling && (
          <div className="flex min-h-0 flex-1 flex-col items-center gap-4">
            {/* Orb — single center indicator for voice agent / user activity */}
            <div className="relative flex h-40 w-40 items-center justify-center py-2">
              {callState === 'connected' && isAiSpeaking && (
                <>
                  <div className="absolute h-32 w-32 rounded-full border border-signal/30" style={{ animation: 'orb-ring 2s ease-out infinite' }} />
                  <div className="absolute h-32 w-32 rounded-full border border-signal/20" style={{ animation: 'orb-ring-slow 3s ease-out infinite 0.5s' }} />
                </>
              )}
              {callState === 'connected' && !isAiSpeaking && !isMuted && (
                <div className="absolute h-32 w-32 rounded-full bg-signal-soft" style={{ animation: 'orb-breathe 3s ease-in-out infinite' }} />
              )}
              {/* Core orb */}
              <div
                className={`relative flex h-32 w-32 items-center justify-center overflow-hidden rounded-full border-2 transition-all duration-500 ${orbStateClass}`}
                style={isAiSpeaking ? { animation: 'orb-speak 1.5s ease-in-out infinite' } : undefined}
                aria-live="polite"
                aria-label={statusLabel}
              >
                {callState !== 'connected' ? (
                  <PhoneCall size={42} weight="regular" className="motion-safe:animate-pulse" />
                ) : isAiSpeaking ? (
                  <SpeakerHigh size={42} weight="fill" />
                ) : isMuted ? (
                  <MicrophoneSlash size={42} weight="regular" />
                ) : (
                  <Microphone size={42} weight="regular" />
                )}
              </div>
            </div>

            {/* Status heading */}
            <div className="text-center">
              <h3 className="text-base font-semibold text-ink">{clinicDetails?.name || 'Voice agent'}</h3>
              <p className="mt-1 inline-flex items-center gap-1.5 text-xs text-neutral-600">
                <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass}`} aria-hidden="true" />
                {statusLabel}
              </p>
            </div>

            {/* Meta strip: timer + language */}
            {callState === 'connected' && (
              <div className="flex flex-wrap items-center justify-center gap-2">
                <span className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-xs font-bold tabular-nums ${isNearCallLimit ? 'border-amber-200 bg-amber-50 text-amber-700' : 'border-line bg-canvas text-ink shadow-sm'}`}>
                  <Clock size={12} weight="bold" className={isNearCallLimit ? 'text-amber-500' : 'text-signal-deep'} />
                  {formatTimer(remainingCallSeconds)}
                </span>
                <LanguageStatusBadge detection={detectedLanguage} isDetectingPlaceholder={autoDetectActive} />
              </div>
            )}

            <p className="text-[11px] text-neutral-500">Calling as {simulatorCallerName}</p>

            {/* Transcript */}
            {callState === 'connected' && (
              <section className="flex w-full min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-line bg-canvas">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-wash px-3.5 py-2">
                  <span className="flex items-center gap-2 text-xs font-semibold text-ink">
                    <ChatText size={14} weight="bold" className="text-signal-deep" /> Live transcript
                  </span>
                  <span className="text-[10px] font-medium uppercase tracking-wider text-neutral-500">
                    {chatLog.length} {chatLog.length === 1 ? 'turn' : 'turns'}
                  </span>
                </header>
                <div
                  id="simulator-transcript"
                  ref={chatScrollRef}
                  role="log"
                  aria-label="Call transcript"
                  aria-live="polite"
                  className="min-h-[200px] max-h-72 flex-1 space-y-2.5 overflow-y-auto bg-canvas p-3"
                >
                  {chatLog.length === 0 ? (
                    <p className="py-6 text-center text-[11px] text-neutral-500">Conversation will appear here{'…'}</p>
                  ) : chatLog.map((turn, i) => {
                    const isAi = turn.sender === 'ai';
                    return (
                      <div key={i} className={`flex gap-2 ${isAi ? 'justify-start' : 'justify-end'}`}>
                        {isAi && (
                          <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-signal-soft text-signal-deep text-[9px] font-bold uppercase tracking-wider">
                            AI
                          </span>
                        )}
                        <div className={`max-w-[78%] rounded-2xl px-3 py-2 shadow-sm ${isAi ? 'rounded-tl-sm border border-signal/25 bg-signal-soft' : 'rounded-tr-sm border border-line bg-ink text-canvas'}`}>
                          <div className={`mb-0.5 flex items-center justify-between gap-2 text-[9.5px] uppercase tracking-wider ${isAi ? 'text-signal-deep' : 'text-canvas/70'}`}>
                            <span className="font-bold">{isAi ? 'Voice agent' : 'User'}</span>
                            <span>{turn.timestamp}</span>
                          </div>
                          <p className={`text-[12.5px] leading-relaxed ${isAi ? 'text-ink' : 'text-canvas'}`}>{turn.text}</p>
                        </div>
                        {!isAi && (
                          <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-mist text-ink text-[9px] font-bold uppercase tracking-wider">
                            You
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {/* Controls */}
            <div className="flex w-full shrink-0 items-center justify-center gap-3 pt-1">
              {callState === 'connected' && (
                <button type="button" onClick={toggleMute} aria-label={isMuted ? 'Unmute' : 'Mute'} aria-pressed={isMuted}
                  className={`flex h-12 w-12 items-center justify-center rounded-full border-2 transition-all ${focusRing} ${isMuted ? 'border-amber-300 bg-amber-50 text-amber-600 hover:bg-amber-100' : 'border-neutral-200 bg-white text-neutral-600 hover:bg-neutral-50 hover:text-ink shadow-sm'}`}>
                  {isMuted ? <MicrophoneSlash size={20} weight="regular" /> : <Microphone size={20} weight="regular" />}
                </button>
              )}
              <button type="button" onClick={() => void endLiveCall(true)} aria-label="End Call"
                className={`flex h-12 items-center justify-center gap-2 rounded-full bg-rose-500 px-6 text-sm font-semibold text-white shadow-[0_2px_12px_rgba(225,29,72,0.3)] transition hover:bg-rose-600 hover:shadow-[0_4px_20px_rgba(225,29,72,0.35)] ${focusRing}`}>
                <PhoneDisconnect size={18} weight="bold" />
                {callState === 'connected' ? 'End' : 'Cancel'}
              </button>
            </div>
          </div>
        )}

        {/* ENDED STATE */}
        {callState === 'ended' && (
          <div className="flex flex-1 flex-col items-center justify-center gap-5 py-8 text-center">
            <div className="relative">
              <div className="absolute inset-0 rounded-full bg-emerald-200/40 blur-xl" style={{ animation: 'orb-breathe 3s ease-in-out infinite' }} />
              <span className="relative flex h-20 w-20 items-center justify-center rounded-full bg-gradient-to-b from-emerald-50 to-emerald-100 border border-emerald-200/60 text-emerald-600 shadow-[0_4px_24px_rgba(16,185,129,0.15)]">
                <Check className="h-8 w-8" />
              </span>
            </div>
            <div>
              <h3 className="text-xl font-semibold text-ink">Call complete</h3>
              <p className="mt-1.5 text-sm text-neutral-500">{limitReached || callSeconds >= sessionLimit ? `${formatTimer(sessionLimit)} limit reached.` : 'Thanks for trying your AI receptionist.'}</p>
            </div>
            <div className="flex items-center gap-4">
              <div className="rounded-2xl border border-neutral-200 bg-canvas px-5 py-3 text-center">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-neutral-400">Duration</p>
                <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-ink">{formatTimer(callSeconds)}</p>
              </div>
            </div>
            {detectedLanguage && <LanguageStatusBadge detection={detectedLanguage} isDetectingPlaceholder={false} />}
            <p className="max-w-xs text-xs leading-relaxed text-neutral-500">Bookings and patient updates appear on your dashboard.</p>
            <div className="flex w-full flex-wrap justify-center gap-3">
              <button type="button" onClick={resetSimulatorSessionState} className={`ds-btn ds-btn-secondary flex min-h-11 items-center gap-2 px-4 text-sm ${focusRing}`}><ArrowClockwise size={16} weight="regular" /> New call</button>
              <button type="button" onClick={closeSimulator} className={`ds-btn ds-btn-primary min-h-11 px-6 text-sm ${focusRing}`}>Done</button>
            </div>
          </div>
        )}
      </div>
    </dialog>
  );
}
