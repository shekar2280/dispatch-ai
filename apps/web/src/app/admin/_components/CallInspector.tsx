'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { Check, Copy, Robot, User } from '@phosphor-icons/react';
import { useAdminCall, type CallDetail, type LatencyTurn } from '../_hooks/useAdminQueries';
import { useSearchParam } from '../_hooks/useAdminRange';
import { fmtDateTime, fmtDuration, fmtMs, fmtUsd } from '../_lib/format';
import { FLAG_LABEL, STAGE_LABEL, endReasonLabel, outcomeGroup, outcomeLabel } from '../_lib/labels';
import { Drawer, ErrorNote, KeyValue, Pill, Skeleton, Td, Th, cx } from './ui';

const WATERFALL = [
  { key: 'eou_delay_ms', color: '#B98A2C' },
  { key: 'llm_latency_ms', color: '#3E6FD0' },
  { key: 'tts_latency_ms', color: '#1F8A5F' },
] as const;

function outcomeTone(outcome: string | null) {
  const group = outcomeGroup(outcome);
  return group === 'booked' ? 'good' : group === 'failed' ? 'bad' : group === 'transferred' ? 'warn' : 'muted';
}

function CopyId({ id }: { id: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        await navigator.clipboard?.writeText(id);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-[11.5px] text-neutral-500 hover:bg-[#F4F1EB] hover:text-ink"
    >
      {copied ? <Check size={12} /> : <Copy size={12} />}
      {copied ? 'Copied' : id.slice(0, 8)}
    </button>
  );
}

function Waterfall({ turns, targets }: { turns: LatencyTurn[]; targets: Record<string, number> }) {
  const target = targets.total_latency_ms ?? 1100;
  const max = Math.max(target * 1.25, ...turns.map((t) => t.total_latency_ms ?? 0));
  if (!turns.length) {
    return <p className="text-[13px] text-neutral-500">No turn timings were recorded for this call.</p>;
  }
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-neutral-600">
        {WATERFALL.map((w) => (
          <span key={w.key} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: w.color }} />
            {STAGE_LABEL[w.key]}
          </span>
        ))}
        <span className="inline-flex items-center gap-1.5">
          <span className="h-3 border-l-2 border-dashed border-[#9A7B3F]" />
          Target {fmtMs(target)}
        </span>
      </div>
      <ol className="space-y-1.5">
        {turns.map((turn, index) => {
          const slow = (turn.total_latency_ms ?? 0) > target;
          return (
            <li key={turn.speech_id} className="grid grid-cols-[42px_1fr_64px] items-center gap-2">
              <span className="text-[11.5px] tabular-nums text-neutral-500">Turn {index + 1}</span>
              <div className="relative h-4 rounded-[3px] bg-[#F4F1EB]">
                <div className="absolute inset-0 flex gap-[2px]">
                  {WATERFALL.map((w) => {
                    const v = turn[w.key];
                    if (!v) return null;
                    return (
                      <span
                        key={w.key}
                        title={`${STAGE_LABEL[w.key]}: ${fmtMs(v)}`}
                        className="h-full flex-none first:rounded-l-[3px] last:rounded-r-[3px]"
                        style={{ width: `${(v / max) * 100}%`, minWidth: 2, background: w.color }}
                      />
                    );
                  })}
                </div>
                <span
                  aria-hidden="true"
                  className="absolute inset-y-[-3px] border-l-2 border-dashed border-[#9A7B3F]"
                  style={{ left: `${(target / max) * 100}%` }}
                />
              </div>
              <span className={cx('text-right text-[12px] tabular-nums', slow ? 'font-medium text-[#9E3128]' : 'text-ink')}>
                {fmtMs(turn.total_latency_ms)}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-[#EFECE6] px-6 py-5">
      <h3 className="mb-3 text-[13px] font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

function Body({ call }: { call: CallDetail }) {
  const outcome = call.live ? null : outcomeGroup(call.outcome) === 'failed' ? 'failed' : call.outcome;
  return (
    <div className="flex-1 overflow-y-auto">
      <header className="px-6 pb-5 pt-6 pr-14">
        <div className="flex flex-wrap items-center gap-2">
          <Link href={`/admin/clinics/${call.org_id}`} className="text-[13px] font-medium text-[#7F5E1C] hover:underline">
            {call.org_name}
          </Link>
          <CopyId id={call.id} />
        </div>
        <h2 className="mt-1 font-mono text-[20px] font-medium tracking-tight text-ink">{call.caller_phone}</h2>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {call.live ? <Pill tone="info">Live now</Pill> : <Pill tone={outcomeTone(outcome)}>{outcomeLabel(outcome)}</Pill>}
          <Pill tone="muted">{call.channel === 'phone' ? 'Phone call' : 'Web simulator'}</Pill>
          {call.flags.map((f) => (
            <Pill key={f} tone={f === 'system_failure' || f === 'task_failed' ? 'bad' : 'warn'}>
              {FLAG_LABEL[f] ?? f}
            </Pill>
          ))}
        </div>
        <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
          <KeyValue label="Started">{fmtDateTime(call.started_at)}</KeyValue>
          <KeyValue label="Ended because">{call.live ? 'Still on the line' : endReasonLabel(call.end_reason)}</KeyValue>
          <KeyValue label="Duration">{fmtDuration(call.duration_seconds)}</KeyValue>
          <KeyValue label="Billed of reserved">
            {call.billed_seconds ?? '–'}s of {call.reserved_seconds ?? '–'}s
          </KeyValue>
          <KeyValue label="Cost">
            <span className="tabular-nums">{fmtUsd(call.total_cost_usd)}</span>{' '}
            <Pill tone={call.cost_status === 'final' ? 'good' : call.cost_status === 'not_applicable' ? 'muted' : 'warn'}>
              {call.cost_status}
            </Pill>
          </KeyValue>
          <KeyValue label="Tokens">
            {call.prompt_tokens.toLocaleString('en-US')} in, {call.completion_tokens.toLocaleString('en-US')} out
          </KeyValue>
          <KeyValue label="Transferred">{call.transferred_at ? fmtDateTime(call.transferred_at) : 'No'}</KeyValue>
          <KeyValue label="Appointment">
            {call.appointment_id ? <span className="font-mono text-[12px]">{call.appointment_id.slice(0, 8)}</span> : 'None'}
          </KeyValue>
        </dl>
        {call.summary && <p className="mt-4 rounded-lg bg-[#F7F5F0] px-3 py-2 text-[13px] text-neutral-700">{call.summary}</p>}
      </header>

      {call.cost_lines.length > 0 && (
        <Section title={`Cost breakdown (${call.cost_status})`}>
          <div className="-mx-3 overflow-x-auto">
            <table className="w-full text-[12.5px]">
              <thead>
                <tr className="border-b border-[#EFECE6]">
                  <Th>Component</Th>
                  <Th>SKU</Th>
                  <Th className="text-right">Quantity</Th>
                  <Th className="text-right">Unit price</Th>
                  <Th className="text-right">Amount</Th>
                  <Th>Source</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody>
                {call.cost_lines.map((line) => (
                  <tr key={line.id} className="border-b border-[#F4F1EB] last:border-0">
                    <Td className="capitalize">{line.component}</Td>
                    <Td className="font-mono text-[11.5px]">{line.sku}</Td>
                    <Td className="text-right tabular-nums">
                      {line.quantity} {line.unit}
                    </Td>
                    <Td className="text-right tabular-nums">
                      {line.unit_price_usd !== null ? `$${line.unit_price_usd}` : '–'}
                    </Td>
                    <Td className="text-right font-medium tabular-nums">
                      {line.amount_usd !== null ? fmtUsd(line.amount_usd) : '–'}
                    </Td>
                    <Td>
                      <Pill tone={line.source === 'unpriced' ? 'warn' : line.source === 'provider_reported' ? 'good' : 'info'}>
                        {line.source}
                      </Pill>
                    </Td>
                    <Td>
                      {line.status === 'pending' ? (
                        <Pill tone="warn">
                          Waiting for {line.provider === 'twilio' ? 'Twilio' : line.provider === 'deepgram' ? 'Deepgram' : line.provider}
                        </Pill>
                      ) : (
                        <Pill tone={line.status === 'final' ? 'good' : 'muted'}>{line.status}</Pill>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {(call.recording_url || call.audio_purged) && (
        <Section title="Recording">
          {call.recording_url ? (
            <audio controls preload="none" src={call.recording_url} className="w-full" />
          ) : (
            <p className="text-[13px] text-neutral-500">The recording was deleted by the retention policy.</p>
          )}
        </Section>
      )}

      <Section title="Response time per turn">
        {call.has_telemetry ? (
          <Waterfall turns={call.latency_turns} targets={call.latency_targets_ms} />
        ) : (
          <p className="text-[13px] text-neutral-500">
            No telemetry was stored for this call. It ended before the voice agent reported, or it predates telemetry
            storage.
          </p>
        )}
      </Section>

      {(call.provider_errors.length > 0 || call.disconnect_reason || call.quality_events.length > 0) && (
        <Section title="Errors and events">
          <ul className="space-y-2 text-[13px]">
            {call.disconnect_reason && (
              <li className="text-neutral-700">
                Disconnect reason: <span className="font-mono text-[12px]">{call.disconnect_reason}</span>
              </li>
            )}
            {call.provider_errors.map((e, i) => (
              <li key={i} className="rounded-lg border border-[#EBC9C3] bg-[#FBF1EF] px-3 py-2 text-[#8A2B23]">
                <span className="font-medium">{e.category ?? 'error'}</span>
                {e.status_code ? ` (HTTP ${e.status_code})` : ''}
                {e.recoverable ? ', recovered' : ''}: {e.sanitized_message}
              </li>
            ))}
            {call.quality_events.map((e, i) => (
              <li key={`q${i}`} className="font-mono text-[12px] text-neutral-700">
                {JSON.stringify(e)}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {call.llm_requests.length > 0 && (
        <Section title={`LLM requests (${call.llm_requests.length})`}>
          <div className="-mx-3 overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#EFECE6]">
                  <Th>Model</Th>
                  <Th>Stage</Th>
                  <Th className="text-right">Tokens</Th>
                  <Th className="text-right">Latency</Th>
                  <Th>Result</Th>
                </tr>
              </thead>
              <tbody>
                {call.llm_requests.map((r, i) => (
                  <tr key={r.request_id ?? i} className="border-b border-[#F4F1EB] last:border-0">
                    <Td className="font-mono text-[12px]">
                      {r.provider}/{r.model}
                    </Td>
                    <Td className="text-neutral-600">
                      {r.workflow_stage ?? '–'}
                      {r.tool_names.length ? ` (${r.tool_names.join(', ')})` : ''}
                    </Td>
                    <Td className="text-right tabular-nums">
                      {r.prompt_tokens} / {r.completion_tokens}
                    </Td>
                    <Td className="text-right tabular-nums">{fmtMs(r.latency_ms)}</Td>
                    <Td>
                      <Pill tone={r.status === 'cancelled' ? 'warn' : 'good'}>{r.status ?? 'ok'}</Pill>
                      {r.is_retry && <Pill tone="warn" className="ml-1">retry</Pill>}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      <Section title="Transcript">
        {call.transcript.length ? (
          <ol className="space-y-3">
            {call.transcript.map((t, i) => {
              const agent = t.role === 'assistant' || t.role === 'agent';
              return (
                <li key={i} className="flex gap-3">
                  <span
                    className={cx(
                      'mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full',
                      agent ? 'bg-[#F4F1EB] text-ink' : 'bg-[#E8EEFA] text-[#2F57A8]',
                    )}
                    aria-hidden="true"
                  >
                    {agent ? <Robot size={13} /> : <User size={13} />}
                  </span>
                  <div className="min-w-0">
                    <p className="text-[12px] text-neutral-500">
                      {agent ? 'Receptionist' : 'Caller'}
                      {t.at ? `, ${new Date(t.at).toLocaleTimeString('en-GB')}` : ''}
                    </p>
                    <p className="text-[13.5px] leading-relaxed text-ink">{t.text}</p>
                  </div>
                </li>
              );
            })}
          </ol>
        ) : (
          <p className="text-[13px] text-neutral-500">No transcript is stored. It may have been cleared by the retention policy.</p>
        )}
      </Section>
    </div>
  );
}

export function CallInspector() {
  const { params, set } = useSearchParam();
  const id = params.get('call');
  const { data, isLoading, error, refetch } = useAdminCall(id);
  const close = React.useCallback(() => set({ call: null }), [set]);

  return (
    <Drawer open={Boolean(id)} onClose={close} label="Call inspector">
      {isLoading && (
        <div className="space-y-3 p-6">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="h-7 w-64" />
          <Skeleton className="h-32 w-full" />
        </div>
      )}
      {error && (
        <div className="p-6 pt-14">
          <ErrorNote error={error} onRetry={() => refetch()} />
        </div>
      )}
      {data && <Body call={data} />}
    </Drawer>
  );
}
