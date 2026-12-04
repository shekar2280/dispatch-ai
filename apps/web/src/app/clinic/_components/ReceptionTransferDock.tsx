'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Headphones, Loader2, Mic, MicOff, PhoneForwarded, Undo2 } from 'lucide-react';
import { createLocalAudioTrack, LocalAudioTrack, RemoteTrack, Room, RoomEvent, Track } from 'livekit-client';

import { httpClient } from '@/lib/api/httpClient';
import { useVoiceTransfersQuery, VoiceTransferRequest } from '../_hooks/useClinicQueries';
import { pushToast } from './toast';

const LANGUAGE_LABELS: Record<string, string> = {
  en: 'English',
  hi: 'Hindi',
  mr: 'Marathi',
  bn: 'Bengali',
  ta: 'Tamil',
  te: 'Telugu',
  kn: 'Kannada',
  gu: 'Gujarati',
};

interface JoinResponse {
  token: string;
  server_url: string;
  room_name: string;
  transfer: VoiceTransferRequest;
}

interface ActiveCall {
  callId: string;
  transfer: VoiceTransferRequest;
}

function secondsLeft(transfer: VoiceTransferRequest, now: number): number {
  return Math.max(0, Math.round(transfer.requested_at + transfer.expires_in - now / 1000));
}

function callerLabel(transfer: VoiceTransferRequest): string {
  return transfer.caller_name?.trim() || transfer.caller_phone || 'Unknown caller';
}

const encoder = new TextEncoder();

export function ReceptionTransferDock({ orgId }: { orgId?: string | null }) {
  const queryClient = useQueryClient();
  const { data: transfers = [] } = useVoiceTransfersQuery(orgId);
  const [now, setNow] = useState(() => Date.now());
  const [joiningId, setJoiningId] = useState<string | null>(null);
  const [active, setActive] = useState<ActiveCall | null>(null);
  const [muted, setMuted] = useState(false);
  const roomRef = useRef<Room | null>(null);
  const micRef = useRef<LocalAudioTrack | null>(null);
  const seenRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (!transfers.length) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [transfers.length]);

  useEffect(() => {
    for (const transfer of transfers) {
      if (seenRef.current.has(transfer.call_id)) continue;
      seenRef.current.add(transfer.call_id);
      pushToast(`${callerLabel(transfer)} is waiting for reception`, 'pending', {
        id: `transfer-${transfer.call_id}`,
        autoDismissMs: 6000,
      });
    }
  }, [transfers]);

  const cleanup = useCallback(() => {
    micRef.current?.stop();
    micRef.current = null;
    roomRef.current = null;
    document.querySelectorAll('[id^="reception-audio-"]').forEach((el) => el.remove());
    setActive(null);
    setMuted(false);
  }, []);

  useEffect(() => () => {
    void roomRef.current?.disconnect();
  }, []);

  const join = useCallback(
    async (transfer: VoiceTransferRequest) => {
      if (!orgId || roomRef.current) return;
      setJoiningId(transfer.call_id);
      try {
        const data = await httpClient.post<JoinResponse>(`/api/v1/calls/${transfer.call_id}/join`, {}, { orgId });
        const room = new Room();
        roomRef.current = room;
        room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
          if (track.kind !== Track.Kind.Audio) return;
          const element = track.attach() as HTMLAudioElement;
          element.id = `reception-audio-${track.sid || Date.now()}`;
          element.autoplay = true;
          document.body.appendChild(element);
          void element.play().catch(() => undefined);
        });
        room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
          track.detach().forEach((el) => el.remove());
        });
        room.on(RoomEvent.Disconnected, () => {
          cleanup();
          pushToast('Call ended', 'success');
        });
        await room.connect(data.server_url, data.token);
        await room.startAudio();
        const mic = await createLocalAudioTrack({ echoCancellation: true, noiseSuppression: true, autoGainControl: true });
        micRef.current = mic;
        await room.localParticipant.publishTrack(mic);
        await room.localParticipant.publishData(
          encoder.encode(JSON.stringify({ type: 'takeover_claim', call_id: transfer.call_id })),
          { reliable: true },
        );
        setActive({ callId: transfer.call_id, transfer: data.transfer ?? transfer });
      } catch (error) {
        await roomRef.current?.disconnect();
        cleanup();
        pushToast(error instanceof Error ? error.message : 'Could not join the call', 'error');
      } finally {
        setJoiningId(null);
        void queryClient.invalidateQueries({ queryKey: ['clinic', 'voice-transfers', orgId] });
      }
    },
    [cleanup, orgId, queryClient],
  );

  const toggleMute = useCallback(async () => {
    const mic = micRef.current;
    if (!mic) return;
    if (muted) await mic.unmute();
    else await mic.mute();
    setMuted(!muted);
  }, [muted]);

  const handBack = useCallback(async () => {
    const room = roomRef.current;
    if (!room || !active) return;
    try {
      await room.localParticipant.publishData(
        encoder.encode(JSON.stringify({ type: 'takeover_release', call_id: active.callId })),
        { reliable: true },
      );
    } finally {
      await room.disconnect();
    }
  }, [active]);

  const waiting = transfers.filter((t) => t.call_id !== active?.callId && secondsLeft(t, now) > 0);
  if (!active && !waiting.length) return null;

  return (
    <div className="fixed bottom-24 right-3 z-[55] flex w-[min(92vw,380px)] flex-col gap-3 lg:bottom-6 lg:right-6">
      {active && (
        <section className="rounded-2xl border border-emerald-200 bg-white p-4 shadow-pop" aria-live="polite">
          <div className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
            <Headphones className="h-4 w-4" />
            On call with {callerLabel(active.transfer)}
          </div>
          <ul className="mt-2 space-y-1 text-xs leading-relaxed text-ink/80">
            {active.transfer.summary.map((point) => (
              <li key={point}>• {point}</li>
            ))}
          </ul>
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              onClick={toggleMute}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-neutral-200 px-3 py-2 text-xs font-semibold text-ink hover:bg-neutral-50"
            >
              {muted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
              {muted ? 'Unmute' : 'Mute'}
            </button>
            <button
              type="button"
              onClick={handBack}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-ink px-3 py-2 text-xs font-semibold text-white hover:bg-ink/90"
            >
              <Undo2 className="h-3.5 w-3.5" />
              Hand back to AI
            </button>
          </div>
        </section>
      )}
      {waiting.map((transfer) => {
        const left = secondsLeft(transfer, now);
        const language = transfer.language ? LANGUAGE_LABELS[transfer.language] ?? transfer.language : null;
        return (
          <section
            key={transfer.call_id}
            className="rounded-2xl border border-amber-200 bg-amber-50/95 p-4 shadow-pop backdrop-blur"
            role="alert"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 text-sm font-semibold text-amber-900">
                  <PhoneForwarded className="h-4 w-4 shrink-0" />
                  Caller needs reception
                </p>
                <p className="mt-0.5 truncate text-xs text-amber-900/80">
                  {callerLabel(transfer)}
                  {transfer.caller_name && transfer.caller_phone ? ` · ${transfer.caller_phone}` : ''}
                  {language ? ` · ${language}` : ''}
                </p>
              </div>
              <span className="shrink-0 rounded-full bg-white px-2 py-0.5 text-[11px] font-semibold tabular-nums text-amber-900">
                {left}s
              </span>
            </div>
            <ol className="mt-2 list-decimal space-y-1 pl-4 text-xs leading-relaxed text-ink/80">
              {transfer.summary.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ol>
            <button
              type="button"
              disabled={Boolean(joiningId) || Boolean(active)}
              onClick={() => join(transfer)}
              className="mt-3 flex w-full items-center justify-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-sm font-semibold text-white hover:bg-amber-700 disabled:opacity-60"
            >
              {joiningId === transfer.call_id ? <Loader2 className="h-4 w-4 animate-spin" /> : <Headphones className="h-4 w-4" />}
              {active ? 'Finish your current call first' : 'Join call'}
            </button>
          </section>
        );
      })}
    </div>
  );
}
