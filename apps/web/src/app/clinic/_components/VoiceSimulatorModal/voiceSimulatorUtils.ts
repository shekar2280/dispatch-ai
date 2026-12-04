export type PendingSimulatorFailure = {
  org_id: string;
  call_id: string;
  room_name: string;
  caller_phone: string;
  caller_name: string;
  call_outcome: 'caller_abandoned' | 'service_unavailable' | 'line_busy';
  queued_at?: number;
};

export const PENDING_SIMULATOR_FAILURES_KEY = 'dispatch_pending_simulator_missed_calls';

interface SimulatorFailureStorage {
  getItem: (key: string) => string | null;
  setItem: (key: string, value: string) => void;
}

export interface SimulatorFailureSyncDeps {
  apiBaseUrl: string;
  getAccessToken: () => Promise<string | undefined>;
  fetchImpl?: typeof fetch;
  storage?: SimulatorFailureStorage;
}

export async function syncSimulatorFailure(
  failure: PendingSimulatorFailure,
  deps: SimulatorFailureSyncDeps,
): Promise<boolean> {
  if (!failure.call_id) {
    return true;
  }
  try {
    const accessToken = await deps.getAccessToken();
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    headers['X-Org-Id'] = failure.org_id;
    if (accessToken) {
      headers['Authorization'] = `Bearer ${accessToken}`;
    }

    const fetchFn = deps.fetchImpl ?? fetch;
    const response = await fetchFn(
      `${deps.apiBaseUrl}/api/v1/calls/${encodeURIComponent(failure.call_id)}/simulator-end`,
      {
        method: 'POST',
        headers,
        body: JSON.stringify(failure),
        keepalive: true,
      },
    );
    return response.ok;
  } catch {
    return false;
  }
}

export async function queueSimulatorFailure(
  failure: PendingSimulatorFailure,
  deps: SimulatorFailureSyncDeps,
): Promise<void> {
  const storage = deps.storage ?? localStorage;
  try {
    const pending: PendingSimulatorFailure[] = JSON.parse(
      storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]',
    );
    if (!pending.some((item) => item.call_id === failure.call_id)) {
      pending.push({ ...failure, queued_at: Date.now() });
      storage.setItem(PENDING_SIMULATOR_FAILURES_KEY, JSON.stringify(pending));
    }
  } catch { }

  try {
    if (await syncSimulatorFailure(failure, deps)) {
      const pending: PendingSimulatorFailure[] = JSON.parse(
        storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]',
      );
      storage.setItem(
        PENDING_SIMULATOR_FAILURES_KEY,
        JSON.stringify(pending.filter((item) => item.call_id !== failure.call_id)),
      );
    }
  } catch { }
}

export async function flushQueuedSimulatorFailures(
  deps: SimulatorFailureSyncDeps,
): Promise<void> {
  const storage = deps.storage ?? localStorage;
  try {
    const pending: PendingSimulatorFailure[] = JSON.parse(
      storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]',
    );
    const remaining: PendingSimulatorFailure[] = [];
    for (const failure of pending.slice(-25)) {
      if (!failure.queued_at || Date.now() - failure.queued_at > 86400000) continue;
      try {
        if (!(await syncSimulatorFailure(failure, deps))) remaining.push(failure);
      } catch {
        remaining.push(failure);
      }
    }
    storage.setItem(PENDING_SIMULATOR_FAILURES_KEY, JSON.stringify(remaining));
  } catch { }
}

export function sanitizeErrorMessage(rawError?: string | null): string {
  if (!rawError) return 'The clinic reception line is temporarily unavailable. Please try your call again in a moment.';
  const lower = rawError.toLowerCase();
  if (lower.includes('voice minutes') || lower.includes('30 minute')) return 'This clinic has used its available voice minutes. Ask the administrator for extra minutes.';
  if (lower.includes('already has a call')) return 'This clinic already has a call connecting or in progress.';
  if (lower.includes('permission') || lower.includes('notallowed')) return 'Allow microphone access to test a call.';
  if (['429', 'quota', 'rate', 'busy', 'capacity', 'limit', 'concurrent', 'line_busy'].some((word) => lower.includes(word))) {
    return 'All automated reception lines are busy right now. Please wait a moment and try again.';
  }
  if (['timeout', 'took too long', 'failed to fetch', 'network', 'connection'].some((word) => lower.includes(word))) {
    return 'We couldn’t connect. Check your internet connection and try again.';
  }
  return 'The clinic phone line is temporarily busy. Please try again in a moment.';
}

export function normalizeCallerNumber(value: string) {
  const digits = value.replace(/\D/g, '');
  if (digits.length === 12 && digits.startsWith('91')) return digits.slice(2);
  if (digits.length === 11 && digits.startsWith('0')) return digits.slice(1);
  return digits;
}

export type SimulatorMode = 'receptionist';

export type LanguageDetectionStatus =
  | 'detecting'
  | 'locked'
  | 'switched'
  | 'unsupported'
  | 'low_confidence';

export interface DetectedLanguageState {
  status: LanguageDetectionStatus;
  code: string;
  name: string;
  candidateCode: string | null;
  candidateName: string | null;
  confidence: number;
  locked: boolean;
  provisional: boolean;
  reason: string;
}

export interface TranscriptSegmentEntry {
  sender: 'ai' | 'user';
  text: string;
  final: boolean;
  timestamp: string;
  correctedFrom?: string;
}

interface SimulatorChatTurn {
  sender: 'user' | 'ai';
  text: string;
  timestamp: string;
}

type SimulatorDataEvent =
  | {
      type: 'call_state';
      callId: string | null;
      state: string;
      callMode?: SimulatorMode;
      autoDetect?: boolean;
    }
  | {
      type: 'language_detected';
      callId: string | null;
      detection: DetectedLanguageState;
    }
  | {
      type: 'transcript';
      callId: string | null;
      role: 'guest' | 'agent';
      text: string;
      eventId: string | null;
      corrected: boolean;
      previousText: string | null;
      language: string | null;
    }
  | {
      type: 'line_busy';
      callId: string | null;
    };

const DEFAULT_LANGUAGE_CODE = 'en';
const MIN_CONFIDENCE_PERCENT = 0;
const MAX_CONFIDENCE_PERCENT = 100;
const MAX_UNIT_CONFIDENCE = 1;

const LANGUAGE_DISPLAY_NAMES: Record<string, string> = {
  en: 'English',
  hi: 'Hindi',
  mr: 'Marathi',
  bn: 'Bengali',
  ta: 'Tamil',
  te: 'Telugu',
  kn: 'Kannada',
  gu: 'Gujarati',
  ml: 'Malayalam',
  pa: 'Punjabi',
  od: 'Odia',
  or: 'Odia',
  es: 'Spanish',
  fr: 'French',
  de: 'German',
  ar: 'Arabic',
  ja: 'Japanese',
  zh: 'Chinese',
  pt: 'Portuguese',
  ru: 'Russian',
  ko: 'Korean',
  it: 'Italian',
  nl: 'Dutch',
  ur: 'Urdu',
};

const VALID_DETECTION_STATUSES = new Set<LanguageDetectionStatus>([
  'detecting',
  'locked',
  'switched',
  'unsupported',
  'low_confidence',
]);

const DETECTING_REASONS = new Set([
  'awaiting_more_speech',
  'provisional_opener',
]);

const LOW_CONFIDENCE_REASONS = new Set([
  'low_confidence',
  'unidentified_candidate',
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function readNonEmptyString(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

function normalizeCode(value: unknown): string | null {
  const raw = readNonEmptyString(value);
  if (!raw) return null;
  return raw.toLowerCase().replace(/_/g, '-');
}

export function normalizeConfidencePercent(raw: unknown, fallback = MIN_CONFIDENCE_PERCENT): number {
  if (typeof raw !== 'number' && typeof raw !== 'string') return fallback;
  const numeric = typeof raw === 'string' && raw.trim() === '' ? Number.NaN : Number(raw);
  if (!Number.isFinite(numeric)) return fallback;
  const scaled = numeric > MIN_CONFIDENCE_PERCENT && numeric < MAX_UNIT_CONFIDENCE
    ? numeric * MAX_CONFIDENCE_PERCENT
    : numeric;
  return Math.min(MAX_CONFIDENCE_PERCENT, Math.max(MIN_CONFIDENCE_PERCENT, Math.round(scaled)));
}

export function formatLanguageDisplayName(code: string | null | undefined, explicitName?: unknown): string {
  const provided = readNonEmptyString(explicitName);
  if (provided) return provided;
  if (!code) return 'Unknown';
  const normalized = code.trim().toLowerCase().replace(/_/g, '-');
  const primary = normalized.split('-')[0];
  return LANGUAGE_DISPLAY_NAMES[normalized] || LANGUAGE_DISPLAY_NAMES[primary] || code.toUpperCase();
}

export function resolveDetectionStatus(
  rawStatus: unknown,
  reason: string,
  locked: boolean,
  provisional: boolean,
): LanguageDetectionStatus {
  const statusCandidate = readNonEmptyString(rawStatus);
  if (statusCandidate && VALID_DETECTION_STATUSES.has(statusCandidate as LanguageDetectionStatus)) {
    return statusCandidate as LanguageDetectionStatus;
  }
  if (reason === 'unsupported_language') return 'unsupported';
  if (LOW_CONFIDENCE_REASONS.has(reason)) return 'low_confidence';
  if (DETECTING_REASONS.has(reason) || provisional) return 'detecting';
  if (reason === 'explicit_language_switch') return 'switched';
  if (locked) return 'locked';
  return 'detecting';
}

export function parseSimulatorDataPacket(
  payload: Uint8Array,
  activeCallId: string | null,
): SimulatorDataEvent | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(new TextDecoder().decode(payload));
  } catch {
    return null;
  }
  if (!isRecord(parsed)) return null;

  const eventType = readNonEmptyString(parsed.type);
  if (!eventType) return null;

  const callId = readNonEmptyString(parsed.call_id);
  if (callId && activeCallId && callId !== activeCallId) {
    return null;
  }

  if (eventType === 'line_busy') {
    return { type: 'line_busy', callId };
  }

  if (eventType === 'call_state') {
    const state = readNonEmptyString(parsed.state);
    if (!state) return null;
    const rawMode = readNonEmptyString(parsed.call_mode);
    const callMode: SimulatorMode | undefined =
      rawMode === 'receptionist' ? rawMode : undefined;
    const autoDetect = typeof parsed.auto_detect === 'boolean' ? parsed.auto_detect : undefined;
    return { type: 'call_state', callId, state, callMode, autoDetect };
  }

  if (eventType === 'language_detected') {
    const reason = readNonEmptyString(parsed.reason) ?? '';
    const locked = Boolean(parsed.locked);
    const provisional = Boolean(parsed.provisional);
    const status = resolveDetectionStatus(parsed.status, reason, locked, provisional);
    const code = normalizeCode(parsed.language) ?? DEFAULT_LANGUAGE_CODE;
    const name = formatLanguageDisplayName(code, parsed.language_name);
    const candidateCode = normalizeCode(parsed.candidate_language);
    const explicitCandidateName = readNonEmptyString(parsed.candidate_language_name);
    const candidateName = candidateCode || explicitCandidateName
      ? formatLanguageDisplayName(candidateCode, explicitCandidateName)
      : null;
    const confidence = normalizeConfidencePercent(
      parsed.confidence,
      locked ? MAX_CONFIDENCE_PERCENT : MIN_CONFIDENCE_PERCENT,
    );

    return {
      type: 'language_detected',
      callId,
      detection: {
        status,
        code,
        name,
        candidateCode,
        candidateName,
        confidence,
        locked,
        provisional,
        reason,
      },
    };
  }

  if (eventType === 'transcript') {
    const role = readNonEmptyString(parsed.role);
    const text = readNonEmptyString(parsed.text);
    if (!text || (role !== 'guest' && role !== 'agent')) return null;
    return {
      type: 'transcript',
      callId,
      role,
      text,
      eventId: readNonEmptyString(parsed.event_id),
      corrected: Boolean(parsed.corrected),
      previousText: readNonEmptyString(parsed.previous_text),
      language: normalizeCode(parsed.language),
    };
  }

  return null;
}

export interface LanguageDetectionTracker {
  current: DetectedLanguageState | null;
  lastLockedCode: string | null;
}

export const INITIAL_LANGUAGE_TRACKER: LanguageDetectionTracker = {
  current: null,
  lastLockedCode: null,
};

export function mergeLanguageDetectionState(
  previous: DetectedLanguageState | null,
  incoming: DetectedLanguageState,
  mode: SimulatorMode,
  lastConfirmedCode?: string | null,
): DetectedLanguageState {
  if (mode === 'receptionist' && previous?.locked && incoming.status === 'detecting' && !incoming.locked) {
    return previous;
  }
  const priorConfirmed = lastConfirmedCode ?? (previous?.locked ? previous.code : null);
  if (incoming.status === 'locked' && priorConfirmed && priorConfirmed !== incoming.code) {
    return {
      ...incoming,
      status: 'switched',
    };
  }
  return incoming;
}

export function advanceLanguageTracker(
  tracker: LanguageDetectionTracker,
  incoming: DetectedLanguageState,
  mode: SimulatorMode,
): LanguageDetectionTracker {
  const next = mergeLanguageDetectionState(tracker.current, incoming, mode, tracker.lastLockedCode);
  return {
    current: next,
    lastLockedCode: next.locked ? next.code : tracker.lastLockedCode,
  };
}

function normalizeTranscriptTokens(value: string): string {
  return value.trim().toLowerCase().replace(/\s+/g, ' ');
}

function stripBoundaryPunctuation(value: string): string {
  return value.replace(/^[.,!?;:"'()[\]]+|[.,!?;:"'()[\]]+$/g, '').trim();
}

function isTextCoveredByCorrection(candidateText: string, correctedFrom: string): boolean {
  const normCandidate = normalizeTranscriptTokens(candidateText);
  const normCorrected = normalizeTranscriptTokens(correctedFrom);
  if (!normCandidate || !normCorrected) return false;
  if (
    normCandidate === normCorrected
    || normCorrected.startsWith(`${normCandidate} `)
    || normCorrected.endsWith(` ${normCandidate}`)
    || normCorrected.includes(` ${normCandidate} `)
  ) {
    return true;
  }
  const cleanCandidate = stripBoundaryPunctuation(normCandidate);
  const cleanCorrected = stripBoundaryPunctuation(normCorrected);
  if (!cleanCandidate || !cleanCorrected) return false;
  return (
    cleanCandidate === cleanCorrected
    || cleanCorrected.startsWith(`${cleanCandidate} `)
    || cleanCorrected.endsWith(` ${cleanCandidate}`)
    || cleanCorrected.includes(` ${cleanCandidate} `)
  );
}

export function applyLiveKitTranscriptSegment(
  segmentMap: Map<string, TranscriptSegmentEntry>,
  segmentId: string,
  sender: 'ai' | 'user',
  text: string,
  isFinal: boolean,
  timestamp: string,
  supersededSegmentIds?: Set<string>,
): boolean {
  const cleanText = text.trim();
  if (!cleanText) return false;
  if (supersededSegmentIds?.has(segmentId)) return false;

  const existing = segmentMap.get(segmentId);
  if (sender === 'user' && existing?.correctedFrom && isTextCoveredByCorrection(cleanText, existing.correctedFrom)) {
    return false;
  }

  if (sender === 'user' && !existing) {
    const entries = Array.from(segmentMap.entries());
    for (let index = entries.length - 1; index >= 0; index -= 1) {
      const [, entry] = entries[index];
      if (entry.sender === 'ai') break;
      if (entry.correctedFrom && isTextCoveredByCorrection(cleanText, entry.correctedFrom)) {
        supersededSegmentIds?.add(segmentId);
        return false;
      }
    }
  }

  segmentMap.set(segmentId, {
    sender,
    text: cleanText,
    final: isFinal,
    timestamp: existing?.timestamp ?? timestamp,
  });
  return true;
}

export function buildChatTurnsFromSegments(
  segmentMap: Map<string, TranscriptSegmentEntry>,
): SimulatorChatTurn[] {
  const turns: SimulatorChatTurn[] = [];
  segmentMap.forEach((val) => {
    const lastTurn = turns[turns.length - 1];
    if (lastTurn && lastTurn.sender === val.sender) {
      lastTurn.text = `${lastTurn.text} ${val.text}`.trim();
    } else {
      turns.push({
        sender: val.sender,
        text: val.text,
        timestamp: val.timestamp,
      });
    }
  });
  return turns;
}

export function applyCorrectedTranscriptToSegmentMap(
  segmentMap: Map<string, TranscriptSegmentEntry>,
  correctedText: string,
  previousText: string | null,
  eventId: string | null,
  timestamp: string,
  supersededSegmentIds?: Set<string>,
): boolean {
  const cleanText = correctedText.trim();
  if (!cleanText) return false;

  if (eventId && segmentMap.has(eventId)) {
    const existing = segmentMap.get(eventId);
    if (existing && existing.sender === 'user') {
      segmentMap.set(eventId, {
        ...existing,
        text: cleanText,
        final: true,
        correctedFrom: previousText ?? existing.text,
      });
      return true;
    }
  }

  const entries = Array.from(segmentMap.entries());
  let currentTurnStart = entries.length;
  while (currentTurnStart > 0 && entries[currentTurnStart - 1][1].sender === 'user') {
    currentTurnStart -= 1;
  }

  const cleanPrevious = previousText?.trim() ?? '';
  const normalizedPrev = cleanPrevious.toLowerCase();
  if (normalizedPrev && currentTurnStart < entries.length) {
    for (let index = entries.length - 1; index >= currentTurnStart; index -= 1) {
      const [key, entry] = entries[index];
      if (entry.text.trim().toLowerCase() === normalizedPrev) {
        segmentMap.set(key, {
          ...entry,
          text: cleanText,
          final: true,
          correctedFrom: entry.text,
        });
        return true;
      }
    }

    const combinedRunText = entries
      .slice(currentTurnStart)
      .map(([, entry]) => entry.text.trim())
      .join(' ');
    if (combinedRunText.toLowerCase() === normalizedPrev) {
      const [firstKey, firstEntry] = entries[currentTurnStart];
      segmentMap.set(firstKey, {
        ...firstEntry,
        text: cleanText,
        final: true,
        correctedFrom: combinedRunText,
      });
      for (let idx = currentTurnStart + 1; idx < entries.length; idx += 1) {
        const deletedKey = entries[idx][0];
        segmentMap.delete(deletedKey);
        supersededSegmentIds?.add(deletedKey);
      }
      return true;
    }
  }

  if (currentTurnStart < entries.length) {
    const [lastKey, lastEntry] = entries[entries.length - 1];
    segmentMap.set(lastKey, {
      ...lastEntry,
      text: cleanText,
      final: true,
      correctedFrom: cleanPrevious || lastEntry.text,
    });
    return true;
  }

  segmentMap.set(eventId ?? `corrected-user-${segmentMap.size + 1}`, {
    sender: 'user',
    text: cleanText,
    final: true,
    timestamp,
    correctedFrom: cleanPrevious || undefined,
  });
  return true;
}
