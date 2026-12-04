'use client';

import React from 'react';
import { Phone } from 'lucide-react';
import { CallRecordCard } from './CallRecordCard';

interface CallSession {
  id: string;
  org_id: string;
  caller_phone: string;
  patient_id?: string | null;
  patient_name?: string | null;
  appointment_id?: string | null;
  started_at: string;
  ended_at?: string | null;
  duration_seconds: number | null;
  transcript: { role: string; text: string; at?: string }[];
  summary: string | null;
  recording_path?: string | null;
  audio_purged_at?: string | null;
  outcome?: string | null;
  transferred_to_user_id?: string | null;
  transferred_at?: string | null;
}

interface CallGroup {
  dateLabel: string;
  items: CallSession[];
}

interface CallsListProps {
  groups: CallGroup[];
  searchQuery: string;
  expandedId: string | null;
  activePlayingId: string | null;
  copiedId: string | null;
  onToggleExpand: (id: string) => void;
  onTogglePlay: (e: React.MouseEvent, id: string) => void;
  onCopy: (e: React.MouseEvent, id: string, text: string) => void;
  formatTime: (iso: string) => string;
  formatDate: (iso: string) => string;
  formatDuration: (seconds: number) => string;
  isMissedCall: (call: CallSession) => boolean;
}

export function CallsList({
  groups,
  searchQuery,
  expandedId,
  activePlayingId,
  copiedId,
  onToggleExpand,
  onTogglePlay,
  onCopy,
  formatTime,
  formatDate,
  formatDuration,
  isMissedCall,
}: CallsListProps) {
  if (groups.length === 0) {
    return (
      <div className="ds-empty py-16">
        <div className="ds-empty-icon">
          <Phone className="w-4 h-4" />
        </div>
        <div>
          <p className="font-display text-base font-semibold tracking-[-0.01em] text-ink">No Call Records Found</p>
          <p className="text-[13px] text-neutral-500 max-w-sm mt-1">
            {searchQuery
              ? `No calls match "${searchQuery}". Clear your search query.`
              : 'Inbound calls connecting to your clinic will automatically appear here.'}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {groups.map((group) => (
        <div key={group.dateLabel} className="space-y-1.5">
          <div className="flex items-center gap-2 px-1 pt-1">
            <span className="ds-eyebrow text-neutral-700">
              {group.dateLabel}
            </span>
            <span className="rounded-full bg-neutral-200/70 px-2 py-0.5 font-mono text-[11px] font-medium text-neutral-600">
              {group.items.length} {group.items.length === 1 ? 'call' : 'calls'}
            </span>
            <span aria-hidden="true" className="h-px flex-1 bg-line" />
          </div>

          <div className="ds-card divide-y divide-neutral-100 overflow-hidden">
            {group.items.map((call) => (
              <CallRecordCard
                key={call.id}
                call={call}
                isExpanded={expandedId === call.id}
                isPlaying={activePlayingId === call.id}
                copiedId={copiedId}
                onToggleExpand={() => onToggleExpand(call.id)}
                onTogglePlay={onTogglePlay}
                onCopy={onCopy}
                formatTime={formatTime}
                formatDate={formatDate}
                formatDuration={formatDuration}
                isMissedCall={isMissedCall}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
