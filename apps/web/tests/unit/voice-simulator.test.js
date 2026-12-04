import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'vitest';

import * as voiceSimulatorUtils from '../../src/app/clinic/_components/VoiceSimulatorModal/voiceSimulatorUtils';
import {
  advanceLanguageTracker,
  applyCorrectedTranscriptToSegmentMap,
  applyLiveKitTranscriptSegment,
  buildChatTurnsFromSegments,
  formatLanguageDisplayName,
  INITIAL_LANGUAGE_TRACKER,
  mergeLanguageDetectionState,
  normalizeCallerNumber,
  normalizeConfidencePercent,
  parseSimulatorDataPacket,
  PENDING_SIMULATOR_FAILURES_KEY,
  resolveDetectionStatus,
  sanitizeErrorMessage,
} from '../../src/app/clinic/_components/VoiceSimulatorModal/voiceSimulatorUtils';

function encodePacket(payload) {
  return new TextEncoder().encode(JSON.stringify(payload));
}

test('parseSimulatorDataPacket rejects malformed JSON, non-objects, and stale call IDs', () => {
  assert.equal(parseSimulatorDataPacket(new TextEncoder().encode('{bad json'), 'call-1'), null);
  assert.equal(parseSimulatorDataPacket(encodePacket(['not-an-object']), 'call-1'), null);
  assert.equal(parseSimulatorDataPacket(encodePacket({ call_id: 'call-1' }), 'call-1'), null);
  assert.equal(
    parseSimulatorDataPacket(
      encodePacket({ type: 'call_state', call_id: 'old-call', state: 'connected' }),
      'active-call',
    ),
    null,
  );
  assert.deepEqual(
    parseSimulatorDataPacket(
      encodePacket({ type: 'line_busy', call_id: 'active-call' }),
      'active-call',
    ),
    { type: 'line_busy', callId: 'active-call' },
  );
  assert.deepEqual(
    parseSimulatorDataPacket(
      encodePacket({ type: 'line_busy' }),
      'active-call',
    ),
    { type: 'line_busy', callId: null },
  );
});

test('parseSimulatorDataPacket parses call_state events accurately', () => {
  assert.equal(
    parseSimulatorDataPacket(encodePacket({ type: 'call_state', call_id: 'c1' }), 'c1'),
    null,
  );

  const event = parseSimulatorDataPacket(
    encodePacket({
      type: 'call_state',
      call_id: 'c1',
      state: 'connected',
      call_mode: 'receptionist',
      auto_detect: true,
    }),
    'c1',
  );

  assert.deepEqual(event, {
    type: 'call_state',
    callId: 'c1',
    state: 'connected',
    callMode: 'receptionist',
    autoDetect: true,
  });
});

test('parseSimulatorDataPacket parses all language_detected statuses and unsupported candidates', () => {
  const awaitingSpeech = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      call_id: 'c1',
      status: 'detecting',
      language: 'en',
      language_name: 'English',
      candidate_language: 'ta',
      candidate_language_name: 'Tamil',
      confidence: 0.42,
      locked: false,
      provisional: true,
      reason: 'awaiting_more_speech',
    }),
    'c1',
  );

  assert.deepEqual(awaitingSpeech, {
    type: 'language_detected',
    callId: 'c1',
    detection: {
      status: 'detecting',
      code: 'en',
      name: 'English',
      candidateCode: 'ta',
      candidateName: 'Tamil',
      confidence: 42,
      locked: false,
      provisional: true,
      reason: 'awaiting_more_speech',
    },
  });

  const provisionalOpener = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      call_id: 'c1',
      status: 'detecting',
      language: 'en',
      candidate_language: 'hi',
      confidence: 65,
      locked: false,
      provisional: true,
      reason: 'provisional_opener',
    }),
    'c1',
  );
  assert.equal(provisionalOpener?.type, 'language_detected');
  assert.equal(provisionalOpener?.detection.status, 'detecting');
  assert.equal(provisionalOpener?.detection.candidateName, 'Hindi');
  assert.equal(provisionalOpener?.detection.confidence, 65);

  const locked = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      call_id: 'c1',
      status: 'locked',
      language: 'ta',
      language_name: 'Tamil',
      candidate_language: null,
      candidate_language_name: null,
      confidence: 94,
      locked: true,
      provisional: false,
      reason: 'confirmed',
    }),
    'c1',
  );
  assert.equal(locked?.type, 'language_detected');
  assert.equal(locked?.detection.status, 'locked');
  assert.equal(locked?.detection.locked, true);
  assert.equal(locked?.detection.code, 'ta');

  const switched = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      call_id: 'c1',
      status: 'switched',
      language: 'hi',
      language_name: 'Hindi',
      confidence: 91,
      locked: true,
      provisional: false,
      reason: 'explicit_language_switch',
    }),
    'c1',
  );
  assert.equal(switched?.type, 'language_detected');
  assert.equal(switched?.detection.status, 'switched');
  assert.equal(switched?.detection.name, 'Hindi');

  const unsupported = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      call_id: 'c1',
      status: 'unsupported',
      language: 'en',
      language_name: 'English',
      candidate_language: 'ja',
      candidate_language_name: 'Japanese',
      confidence: 89,
      locked: false,
      provisional: false,
      reason: 'unsupported_language',
    }),
    'c1',
  );
  assert.deepEqual(unsupported, {
    type: 'language_detected',
    callId: 'c1',
    detection: {
      status: 'unsupported',
      code: 'en',
      name: 'English',
      candidateCode: 'ja',
      candidateName: 'Japanese',
      confidence: 89,
      locked: false,
      provisional: false,
      reason: 'unsupported_language',
    },
  });

  const lowConfidence = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      call_id: 'c1',
      status: 'low_confidence',
      language: 'en',
      candidate_language: 'mr',
      confidence: 38,
      locked: false,
      provisional: false,
      reason: 'unidentified_candidate',
    }),
    'c1',
  );
  assert.equal(lowConfidence?.type, 'language_detected');
  assert.equal(lowConfidence?.detection.status, 'low_confidence');
  assert.equal(lowConfidence?.detection.candidateCode, 'mr');
});

test('normalizeConfidencePercent and resolveDetectionStatus handle scaling and legacy payloads', () => {
  assert.equal(normalizeConfidencePercent(0.92), 92);
  assert.equal(normalizeConfidencePercent(88), 88);
  assert.equal(normalizeConfidencePercent(150), 100);
  assert.equal(normalizeConfidencePercent(-5), 0);
  assert.equal(normalizeConfidencePercent('invalid', 50), 50);
  assert.equal(normalizeConfidencePercent('', 25), 25);

  assert.equal(resolveDetectionStatus(undefined, 'awaiting_more_speech', false, true), 'detecting');
  assert.equal(resolveDetectionStatus(undefined, 'provisional_opener', false, false), 'detecting');
  assert.equal(resolveDetectionStatus(undefined, 'unsupported_language', false, false), 'unsupported');
  assert.equal(resolveDetectionStatus(undefined, 'low_confidence', false, false), 'low_confidence');
  assert.equal(resolveDetectionStatus(undefined, 'unidentified_candidate', false, false), 'low_confidence');
  assert.equal(resolveDetectionStatus(undefined, 'explicit_language_switch', true, false), 'switched');
  assert.equal(resolveDetectionStatus(undefined, 'confirmed', true, false), 'locked');

  const legacyPacket = parseSimulatorDataPacket(
    encodePacket({
      type: 'language_detected',
      language: 'kn',
      locked: true,
    }),
    null,
  );
  assert.equal(legacyPacket?.type, 'language_detected');
  assert.equal(legacyPacket?.detection.status, 'locked');
  assert.equal(legacyPacket?.detection.name, 'Kannada');
  assert.equal(legacyPacket?.detection.confidence, 100);
});

test('parseSimulatorDataPacket parses transcript events cleanly', () => {
  const corrected = parseSimulatorDataPacket(
    encodePacket({
      type: 'transcript',
      call_id: 'c1',
      role: 'guest',
      text: 'வணக்கம்',
      event_id: 'evt-1',
      corrected: true,
      previous_text: 'One come',
      language: 'ta',
    }),
    'c1',
  );

  assert.deepEqual(corrected, {
    type: 'transcript',
    callId: 'c1',
    role: 'guest',
    text: 'வணக்கம்',
    eventId: 'evt-1',
    corrected: true,
    previousText: 'One come',
    language: 'ta',
  });

  const uncorrected = parseSimulatorDataPacket(
    encodePacket({
      type: 'transcript',
      role: 'agent',
      text: 'Hello there',
      corrected: false,
    }),
    'c1',
  );
  assert.equal(uncorrected?.type, 'transcript');
  assert.equal(uncorrected?.corrected, false);

  assert.equal(
    parseSimulatorDataPacket(encodePacket({ type: 'transcript', role: 'system', text: 'hi' }), 'c1'),
    null,
  );
  assert.equal(
    parseSimulatorDataPacket(encodePacket({ type: 'transcript', role: 'guest', text: '   ' }), 'c1'),
    null,
  );
});

test('mergeLanguageDetectionState enforces receptionist lock protection vs language_test updates', () => {
  const lockedTamil = {
    status: 'locked',
    code: 'ta',
    name: 'Tamil',
    candidateCode: null,
    candidateName: null,
    confidence: 95,
    locked: true,
    provisional: false,
    reason: 'confirmed',
  };

  const incomingDetecting = {
    status: 'detecting',
    code: 'en',
    name: 'English',
    candidateCode: 'hi',
    candidateName: 'Hindi',
    confidence: 51,
    locked: false,
    provisional: true,
    reason: 'awaiting_more_speech',
  };

  const incomingLockedHindi = {
    status: 'locked',
    code: 'hi',
    name: 'Hindi',
    candidateCode: null,
    candidateName: null,
    confidence: 92,
    locked: true,
    provisional: false,
    reason: 'confirmed',
  };

  assert.equal(
    mergeLanguageDetectionState(lockedTamil, incomingDetecting, 'receptionist'),
    lockedTamil,
  );

  assert.deepEqual(
    mergeLanguageDetectionState(lockedTamil, incomingLockedHindi, 'receptionist'),
    {
      ...incomingLockedHindi,
      status: 'switched',
    },
  );

  assert.equal(
    mergeLanguageDetectionState(lockedTamil, incomingDetecting, 'language_test'),
    incomingDetecting,
  );

  assert.deepEqual(
    mergeLanguageDetectionState(lockedTamil, incomingLockedHindi, 'language_test'),
    {
      ...incomingLockedHindi,
      status: 'switched',
    },
  );
});

test('applyCorrectedTranscriptToSegmentMap replaces segments by eventId, previousText, multi-segment run, and fallback', () => {
  const byEventId = new Map([
    ['seg-ai', { sender: 'ai', text: 'Hello', final: true, timestamp: '10:00' }],
    ['evt-9', { sender: 'user', text: 'One come', final: true, timestamp: '10:01' }],
  ]);
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(byEventId, 'வணக்கம்', 'One come', 'evt-9', '10:01'),
    true,
  );
  assert.deepEqual(buildChatTurnsFromSegments(byEventId), [
    { sender: 'ai', text: 'Hello', timestamp: '10:00' },
    { sender: 'user', text: 'வணக்கம்', timestamp: '10:01' },
  ]);
  assert.equal(byEventId.get('evt-9')?.correctedFrom, 'One come');

  const byPreviousText = new Map([
    ['seg-1', { sender: 'user', text: 'Vanakkam', final: true, timestamp: '10:00' }],
    ['seg-2', { sender: 'user', text: 'One come', final: true, timestamp: '10:01' }],
  ]);
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(byPreviousText, 'வணக்கம்', 'one come', 'missing-id', '10:01'),
    true,
  );
  assert.equal(byPreviousText.get('seg-2')?.text, 'வணக்கம்');
  assert.equal(byPreviousText.get('seg-1')?.text, 'Vanakkam');

  const multiSegmentRun = new Map([
    ['seg-ai', { sender: 'ai', text: 'How can I help?', final: true, timestamp: '10:00' }],
    ['seg-u1', { sender: 'user', text: 'One', final: true, timestamp: '10:01' }],
    ['seg-u2', { sender: 'user', text: 'come', final: true, timestamp: '10:01' }],
  ]);
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(multiSegmentRun, 'வணக்கம்', 'One come', null, '10:01'),
    true,
  );
  assert.equal(multiSegmentRun.has('seg-u2'), false);
  assert.deepEqual(buildChatTurnsFromSegments(multiSegmentRun), [
    { sender: 'ai', text: 'How can I help?', timestamp: '10:00' },
    { sender: 'user', text: 'வணக்கம்', timestamp: '10:01' },
  ]);

  const multiTurnEarlyCorrection = new Map([
    ['seg-u1', { sender: 'user', text: 'One come', final: true, timestamp: '10:00' }],
    ['seg-ai1', { sender: 'ai', text: 'How can I help you today?', final: true, timestamp: '10:01' }],
  ]);
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(multiTurnEarlyCorrection, 'வணக்கம்', 'One come', null, '10:02'),
    true,
  );
  assert.deepEqual(buildChatTurnsFromSegments(multiTurnEarlyCorrection), [
    { sender: 'user', text: 'One come', timestamp: '10:00' },
    { sender: 'ai', text: 'How can I help you today?', timestamp: '10:01' },
    { sender: 'user', text: 'வணக்கம்', timestamp: '10:02' },
  ]);

  const multiTurnEmptyPrevious = new Map([
    ['seg-u1', { sender: 'user', text: 'Hello clinic', final: true, timestamp: '10:00' }],
    ['seg-ai1', { sender: 'ai', text: 'Please go ahead.', final: true, timestamp: '10:01' }],
  ]);
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(multiTurnEmptyPrevious, 'நன்றி', '', null, '10:02'),
    true,
  );
  assert.deepEqual(buildChatTurnsFromSegments(multiTurnEmptyPrevious), [
    { sender: 'user', text: 'Hello clinic', timestamp: '10:00' },
    { sender: 'ai', text: 'Please go ahead.', timestamp: '10:01' },
    { sender: 'user', text: 'நன்றி', timestamp: '10:02' },
  ]);

  const emptySegments = new Map();
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(emptySegments, 'வணக்கம்', 'One come', 'evt-new', '10:02'),
    true,
  );
  assert.deepEqual(buildChatTurnsFromSegments(emptySegments), [
    { sender: 'user', text: 'வணக்கம்', timestamp: '10:02' },
  ]);

  assert.equal(
    applyCorrectedTranscriptToSegmentMap(emptySegments, '   ', 'ignored', null, '10:02'),
    false,
  );
});

test('normalizeCallerNumber, sanitizeErrorMessage, and formatLanguageDisplayName normalize inputs', () => {
  assert.equal(normalizeCallerNumber('+91 98765 43210'), '9876543210');
  assert.equal(normalizeCallerNumber('09876543210'), '9876543210');
  assert.equal(normalizeCallerNumber('abc'), '');

  assert.equal(
    sanitizeErrorMessage(null),
    'The clinic reception line is temporarily unavailable. Please try your call again in a moment.',
  );
  assert.equal(
    sanitizeErrorMessage('line_busy'),
    'All automated reception lines are busy right now. Please wait a moment and try again.',
  );
  assert.equal(
    sanitizeErrorMessage('unexpected'),
    'The clinic phone line is temporarily busy. Please try again in a moment.',
  );

  assert.equal(formatLanguageDisplayName('ta', 'Tamil'), 'Tamil');
  assert.equal(formatLanguageDisplayName('hi_IN'), 'Hindi');
  assert.equal(formatLanguageDisplayName('en-US'), 'English');
  assert.equal(formatLanguageDisplayName('zz'), 'ZZ');
  assert.equal(formatLanguageDisplayName(null), 'Unknown');
});

test('advanceLanguageTracker tracks rapid Telugu -> English -> Hindi -> Telugu switches across detecting frames', () => {
  const makeState = (status, code, name, confidence, locked, candidateCode = null) => ({
    status,
    code,
    name,
    candidateCode,
    candidateName: candidateCode ? formatLanguageDisplayName(candidateCode) : null,
    confidence,
    locked,
    provisional: !locked && status === 'detecting',
    reason: locked ? 'confirmed' : 'awaiting_more_speech',
  });

  let tracker = INITIAL_LANGUAGE_TRACKER;

  tracker = advanceLanguageTracker(tracker, makeState('detecting', 'en', 'English', 0, false, 'te'), 'language_test');
  assert.equal(tracker.current?.status, 'detecting');
  assert.equal(tracker.lastLockedCode, null);

  tracker = advanceLanguageTracker(tracker, makeState('locked', 'te', 'Telugu', 91, true), 'language_test');
  assert.equal(tracker.current?.status, 'locked');
  assert.equal(tracker.current?.code, 'te');
  assert.equal(tracker.current?.confidence, 91);
  assert.equal(tracker.lastLockedCode, 'te');

  tracker = advanceLanguageTracker(tracker, makeState('detecting', 'en', 'English', 45, false, 'en'), 'language_test');
  assert.equal(tracker.current?.status, 'detecting');
  assert.equal(tracker.lastLockedCode, 'te');

  tracker = advanceLanguageTracker(tracker, makeState('locked', 'en', 'English', 94, true), 'language_test');
  assert.equal(tracker.current?.status, 'switched');
  assert.equal(tracker.current?.code, 'en');
  assert.equal(tracker.current?.confidence, 94);
  assert.equal(tracker.lastLockedCode, 'en');

  tracker = advanceLanguageTracker(tracker, makeState('locked', 'en', 'English', 97, true), 'language_test');
  assert.equal(tracker.current?.status, 'locked');
  assert.equal(tracker.current?.confidence, 97);

  tracker = advanceLanguageTracker(tracker, makeState('detecting', 'en', 'English', 50, false, 'hi'), 'language_test');
  assert.equal(tracker.current?.status, 'detecting');

  tracker = advanceLanguageTracker(tracker, makeState('locked', 'hi', 'Hindi', 93, true), 'language_test');
  assert.equal(tracker.current?.status, 'switched');
  assert.equal(tracker.current?.code, 'hi');
  assert.equal(tracker.lastLockedCode, 'hi');

  tracker = advanceLanguageTracker(tracker, makeState('detecting', 'en', 'English', 60, false, 'te'), 'language_test');
  tracker = advanceLanguageTracker(tracker, makeState('locked', 'te', 'Telugu', 95, true), 'language_test');
  assert.equal(tracker.current?.status, 'switched');
  assert.equal(tracker.current?.code, 'te');
  assert.equal(tracker.current?.confidence, 95);
  assert.equal(tracker.lastLockedCode, 'te');
});

test('applyLiveKitTranscriptSegment avoids duplicating or reverting corrected guest transcripts across turn races', () => {
  const segmentMap = new Map();
  const superseded = new Set();

  assert.equal(
    applyCorrectedTranscriptToSegmentMap(
      segmentMap,
      'నమస్కారం, అపాయింట్‌మెంట్ కావాలి.',
      'Namaskaram. Viroj Clinic tersignal.',
      'item-1',
      '10:00',
      superseded,
    ),
    true,
  );
  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'sg-1', 'user', 'Namaskaram.', true, '10:00', superseded),
    false,
  );
  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'sg-2', 'user', 'Viroj Clinic tersignal.', true, '10:00', superseded),
    false,
  );
  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'ai-1', 'ai', 'మీ తెలుగు భాష గుర్తించబడింది.', true, '10:00', superseded),
    true,
  );

  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'sg-3', 'user', 'Namaskaram.', true, '10:01', superseded),
    true,
  );
  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'sg-4', 'user', 'Can I book?', true, '10:01', superseded),
    true,
  );
  assert.equal(
    applyCorrectedTranscriptToSegmentMap(
      segmentMap,
      'क्या मैं बुक कर सकता हूँ?',
      'Namaskaram. Can I book?',
      null,
      '10:01',
      superseded,
    ),
    true,
  );
  assert.equal(superseded.has('sg-4'), true);
  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'sg-4', 'user', 'Can I book?', true, '10:01', superseded),
    false,
  );
  assert.equal(
    applyLiveKitTranscriptSegment(segmentMap, 'sg-3', 'user', 'Namaskaram.', true, '10:01', superseded),
    false,
  );

  assert.deepEqual(buildChatTurnsFromSegments(segmentMap), [
    { sender: 'user', text: 'నమస్కారం, అపాయింట్‌మెంట్ కావాలి.', timestamp: '10:00' },
    { sender: 'ai', text: 'మీ తెలుగు భాష గుర్తించబడింది.', timestamp: '10:00' },
    { sender: 'user', text: 'क्या मैं बुक कर सकता हूँ?', timestamp: '10:01' },
  ]);
});

function createMemoryStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
  };
}

test('syncSimulatorFailure calls /api/v1/calls/{call_id}/simulator-end and does not mask 404', async () => {
  const { syncSimulatorFailure } = voiceSimulatorUtils;
  assert.equal(typeof syncSimulatorFailure, 'function');

  const requests = [];
  const failure = {
    org_id: 'org-1',
    call_id: 'call-uuid-123',
    room_name: 'call_room_abc',
    caller_phone: '+919876543210',
    caller_name: 'Test Caller',
    call_outcome: 'caller_abandoned',
  };

  const okFetch = async (url, init) => {
    requests.push({ url, init });
    return { ok: true, status: 200 };
  };

  const okResult = await syncSimulatorFailure(failure, {
    apiBaseUrl: 'http://localhost:8000',
    getAccessToken: async () => 'jwt-token',
    fetchImpl: okFetch,
  });

  assert.equal(okResult, true);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].url, 'http://localhost:8000/api/v1/calls/call-uuid-123/simulator-end');
  assert.equal(requests[0].init.method, 'POST');
  assert.equal(requests[0].init.headers['X-Org-Id'], 'org-1');
  assert.equal(requests[0].init.headers['Authorization'], 'Bearer jwt-token');

  const notFoundResult = await syncSimulatorFailure(failure, {
    apiBaseUrl: 'http://localhost:8000',
    getAccessToken: async () => 'jwt-token',
    fetchImpl: async () => ({ ok: false, status: 404 }),
  });

  assert.equal(notFoundResult, false);

  const legacyMissingCallIdResult = await syncSimulatorFailure(
    {
      org_id: 'org-1',
      room_name: 'call_legacy_room',
      caller_phone: '+919876543210',
      caller_name: 'Legacy Caller',
      call_outcome: 'caller_abandoned',
    },
    {
      apiBaseUrl: 'http://localhost:8000',
      getAccessToken: async () => 'jwt-token',
      fetchImpl: async () => {
        throw new Error('should not fetch legacy item without call_id');
      },
    },
  );

  assert.equal(legacyMissingCallIdResult, true);
});

test('queueSimulatorFailure and flushQueuedSimulatorFailures dedupe, retain on 404, and remove on 200 by call_id', async () => {
  const { queueSimulatorFailure, flushQueuedSimulatorFailures } = voiceSimulatorUtils;
  assert.equal(typeof queueSimulatorFailure, 'function');
  assert.equal(typeof flushQueuedSimulatorFailures, 'function');

  const storage = createMemoryStorage();
  const failure = {
    org_id: 'org-1',
    call_id: 'call-uuid-456',
    room_name: 'call_shared_room',
    caller_phone: '+919876543210',
    caller_name: 'Test Caller',
    call_outcome: 'service_unavailable',
  };

  await queueSimulatorFailure(failure, {
    apiBaseUrl: 'http://localhost:8000',
    getAccessToken: async () => 'jwt-token',
    fetchImpl: async () => ({ ok: false, status: 404 }),
    storage,
  });

  const queuedAfter404 = JSON.parse(storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]');
  assert.equal(queuedAfter404.length, 1);
  assert.equal(queuedAfter404[0].call_id, 'call-uuid-456');

  await queueSimulatorFailure(failure, {
    apiBaseUrl: 'http://localhost:8000',
    getAccessToken: async () => 'jwt-token',
    fetchImpl: async () => ({ ok: false, status: 500 }),
    storage,
  });

  const queuedAfterDuplicate = JSON.parse(storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]');
  assert.equal(queuedAfterDuplicate.length, 1);

  await queueSimulatorFailure(
    { ...failure, call_id: 'call-uuid-789' },
    {
      apiBaseUrl: 'http://localhost:8000',
      getAccessToken: async () => 'jwt-token',
      fetchImpl: async () => ({ ok: false, status: 500 }),
      storage,
    },
  );

  const queuedTwoDistinctCallIds = JSON.parse(storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]');
  assert.equal(queuedTwoDistinctCallIds.length, 2);

  await flushQueuedSimulatorFailures({
    apiBaseUrl: 'http://localhost:8000',
    getAccessToken: async () => 'jwt-token',
    fetchImpl: async (url) => ({
      ok: url.includes('call-uuid-456'),
      status: url.includes('call-uuid-456') ? 200 : 404,
    }),
    storage,
  });

  const remaining = JSON.parse(storage.getItem(PENDING_SIMULATOR_FAILURES_KEY) || '[]');
  assert.equal(remaining.length, 1);
  assert.equal(remaining[0].call_id, 'call-uuid-789');
});

test('VoiceSimulatorModal uses /api/v1/calls/{call_id}/simulator-end and does not mask 404', () => {
  const modalPath = path.resolve('src/app/clinic/_components/VoiceSimulatorModal/index.tsx');
  const source = fs.readFileSync(modalPath, 'utf8');
  assert.equal(source.includes('/api/v1/voice/'), false);
  assert.equal(source.includes('response.status === 404'), false);
});
