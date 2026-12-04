'use client';

import { useEffect, useState } from 'react';
import { Bot, Calendar, CheckCircle2, Loader2, LogIn, RotateCcw, UserX, X } from 'lucide-react';
import { httpClient } from '@/lib/api/httpClient';

interface AppointmentEvent {
  id: string;
  event_type: 'booked' | 'rescheduled' | 'arrived' | 'completed' | 'cancelled' | 'no_show';
  actor_user_id: string | null;
  actor_user_name: string | null;
  actor_call_id: string | null;
  reason: string | null;
  metadata: Record<string, any>;
  created_at: string | null;
  actor_label: string;
}

const EVENT_ICON: Record<AppointmentEvent['event_type'], React.ComponentType<any>> = {
  booked: Calendar,
  rescheduled: RotateCcw,
  arrived: LogIn,
  completed: CheckCircle2,
  cancelled: X,
  no_show: UserX,
};

const EVENT_LABEL: Record<AppointmentEvent['event_type'], string> = {
  booked: 'Booked',
  rescheduled: 'Rescheduled',
  arrived: 'Arrived',
  completed: 'Completed',
  cancelled: 'Cancelled',
  no_show: 'No-show',
};

function formatWhen(iso: string | null): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    return d.toLocaleString(undefined, {
      day: 'numeric',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

interface Props {
  appointmentId: string;
  orgId?: string | null;
  compact?: boolean;
}

export function AppointmentTimeline({ appointmentId, orgId, compact = false }: Props) {
  const [events, setEvents] = useState<AppointmentEvent[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        setLoading(true);
        setError(null);
        const data = await httpClient.get<AppointmentEvent[]>(
          `/api/v1/appointments/${appointmentId}/events`,
          orgId ? { orgId } : undefined,
        );
        if (active) setEvents(data || []);
      } catch (err: any) {
        if (active) setError(err?.message || 'Could not load timeline.');
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [appointmentId, orgId]);

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-[11px] text-neutral-400 py-1.5">
        <Loader2 className="w-3 h-3 animate-spin" />
        <span>Loading activity…</span>
      </div>
    );
  }

  if (error) {
    return <div className="text-[11px] text-rose-600">{error}</div>;
  }

  if (!events || events.length === 0) {
    return <div className="text-[11px] text-neutral-400">No activity recorded for this visit.</div>;
  }

  return (
    <ol className={`space-y-${compact ? '1.5' : '2.5'} text-xs`}>
      {events.map((event) => {
        const Icon = EVENT_ICON[event.event_type] || Calendar;
        const isVoice = !!event.actor_call_id && !event.actor_user_id;
        return (
          <li key={event.id} className="flex items-start gap-2.5">
            <span
              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full mt-0.5 ${
                event.event_type === 'cancelled'
                  ? 'bg-rose-100 text-rose-700'
                  : event.event_type === 'completed'
                  ? 'bg-emerald-100 text-emerald-700'
                  : event.event_type === 'arrived'
                  ? 'bg-sky-100 text-sky-700'
                  : 'bg-neutral-100 text-neutral-600'
              }`}
            >
              <Icon className="w-2.5 h-2.5" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                <span className="font-semibold text-neutral-900">
                  {EVENT_LABEL[event.event_type] || event.event_type}
                </span>
                <span className="text-neutral-400">·</span>
                <span className="inline-flex items-center gap-1 text-neutral-600">
                  {isVoice && <Bot className="w-3 h-3 text-brand-600" />}
                  {isVoice ? 'Voice agent' : (event.actor_user_name || event.actor_label || 'System')}
                </span>
                <span className="text-neutral-400">·</span>
                <span className="font-mono text-[11px] text-neutral-500 tabular-nums">
                  {formatWhen(event.created_at)}
                </span>
              </div>
              {event.reason && (
                <div className="mt-0.5 text-[11px] text-neutral-600 italic">
                  Reason: {event.reason}
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
