'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { Legend, StackedBars } from '../_components/charts';
import {
  Button,
  DeltaBadge,
  Drawer,
  Empty,
  ErrorNote,
  Meter,
  PageHeader,
  Panel,
  Pill,
  RangeControl,
  Select,
  Skeleton,
  Td,
  Th,
  inputClass,
} from '../_components/ui';
import {
  useAddPrice,
  useAddStatement,
  useCosts,
  usePriceBook,
  useReprice,
  useStatements,
  useSyncCosts,
} from '../_hooks/useAdminQueries';
import { useAdminRange } from '../_hooks/useAdminRange';
import { formatUnitQuantity, sourceMixPercents, varianceTone } from '../_lib/costs';
import { fmtCount, fmtUsd, pct } from '../_lib/format';

const COST_SERIES = [
  { key: 'telephony', label: 'Telephony', color: '#B98A2C' },
  { key: 'sip', label: 'SIP', color: '#C8433A' },
  { key: 'stt', label: 'Speech-to-text', color: '#3E6FD0' },
  { key: 'tts', label: 'Voice (TTS)', color: '#7C6A58' },
  { key: 'llm', label: 'LLM', color: '#1F8A5F' },
  { key: 'agent', label: 'LiveKit agent', color: '#64748B' },
];

function Unit({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div>
      <dt className="text-[12px] text-neutral-500">{label}</dt>
      <dd className="mt-1 font-display text-[22px] font-semibold tabular-nums text-ink">{value}</dd>
      {note && <p className="text-[11.5px] text-neutral-500">{note}</p>}
    </div>
  );
}

export default function CostsPage() {
  const { range, setRange } = useAdminRange('30d');
  const { data, isLoading, error, refetch } = useCosts(range);
  const priceBook = usePriceBook();
  const statements = useStatements(6);
  const addPrice = useAddPrice();
  const reprice = useReprice();
  const addStatement = useAddStatement();
  const syncCosts = useSyncCosts();

  const [pricesOpen, setPricesOpen] = useState(false);
  const [addPriceOpen, setAddPriceOpen] = useState(false);
  const [addStmtOpen, setAddStmtOpen] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState<string | null>(null);
  const [expandedSku, setExpandedSku] = useState<string | null>(null);
  const [lastSavedFrom, setLastSavedFrom] = useState<string | null>(null);
  const [repriceMsg, setRepriceMsg] = useState<string | null>(null);

  const [priceForm, setPriceForm] = useState({
    provider: 'gemini',
    sku: '',
    unit: 'input_token',
    unit_price_usd: '0.0000001',
    tier: 'paid' as 'free' | 'paid',
    included_per_month: '0',
    effective_from: new Date().toISOString().slice(0, 16),
    source_url: '',
    note: '',
    reason: '',
  });

  const [stmtForm, setStmtForm] = useState({
    provider: 'gemini',
    period_month: new Date().toISOString().slice(0, 7) + '-01',
    amount: '',
    currency: 'USD',
    amount_usd: '',
    note: '',
    reason: '',
  });

  const sourceMix = useMemo(() => {
    if (!data) return { providerReportedPct: 0, meteredPct: 0 };
    return sourceMixPercents(data.by_source);
  }, [data]);

  const prices = priceBook.data?.prices;
  const groupedPrices = useMemo(() => {
    const map = new Map<string, NonNullable<typeof prices>>();
    for (const p of prices ?? []) {
      const key = `${p.provider}::${p.sku}::${p.unit}`;
      const list = map.get(key) ?? [];
      list.push(p);
      map.set(key, list);
    }
    return Array.from(map.entries()).map(([key, rows]) => ({ key, current: rows[0], history: rows.slice(1) }));
  }, [prices]);

  const openPriceDialogFor = (provider: string, sku: string, unit: string) => {
    setPriceForm((f) => ({
      ...f,
      provider,
      sku,
      unit,
      effective_from: new Date().toISOString().slice(0, 16),
      reason: `Add price for ${provider} ${sku}`,
    }));
    setAddPriceOpen(true);
    setPricesOpen(true);
  };

  const handleSavePrice = async (e: React.FormEvent) => {
    e.preventDefault();
    const effIso = new Date(priceForm.effective_from).toISOString();
    await addPrice.mutateAsync({
      provider: priceForm.provider.trim(),
      sku: priceForm.sku.trim(),
      unit: priceForm.unit,
      unit_price_usd: Number(priceForm.unit_price_usd),
      tier: priceForm.tier,
      included_per_month: Number(priceForm.included_per_month || 0),
      effective_from: effIso,
      source_url: priceForm.source_url.trim() || undefined,
      note: priceForm.note.trim() || undefined,
      reason: priceForm.reason.trim(),
    });
    setLastSavedFrom(effIso);
    setAddPriceOpen(false);
  };

  const handleRepriceSince = async () => {
    if (!lastSavedFrom) return;
    const res = await reprice.mutateAsync({
      start_at: lastSavedFrom,
      end_at: new Date().toISOString(),
      reason: 'Re-price affected calls after price book update',
    });
    setRepriceMsg(`Re-priced ${res.repriced} rows (${res.still_unpriced} still unpriced).`);
    setLastSavedFrom(null);
  };

  const handleSaveStatement = async (e: React.FormEvent) => {
    e.preventDefault();
    const amt = Number(stmtForm.amount);
    const amtUsd = stmtForm.amount_usd ? Number(stmtForm.amount_usd) : amt;
    await addStatement.mutateAsync({
      provider: stmtForm.provider.trim(),
      period_month: stmtForm.period_month,
      amount: amt,
      currency: stmtForm.currency.trim().toUpperCase(),
      amount_usd: amtUsd,
      note: stmtForm.note.trim() || undefined,
      reason: stmtForm.reason.trim(),
    });
    setAddStmtOpen(false);
  };

  const unpricedCount = priceBook.data?.unpriced_skus.length ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Costs and limits"
        description="Real provider spend from Twilio, Deepgram, Gemini, Groq, and LiveKit, reconciled against monthly statements."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => syncCosts.mutate({ reason: 'Manual cost sync from Costs page' })}
              disabled={syncCosts.isPending}
            >
              {syncCosts.isPending ? 'Syncing…' : 'Sync now'}
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setPricesOpen(true)}>
              Prices {unpricedCount > 0 ? `(${unpricedCount} unpriced)` : ''}
            </Button>
            <RangeControl value={range} onChange={setRange} />
          </div>
        }
      />

      {error && <ErrorNote error={error} onRetry={() => refetch()} />}
      {syncCosts.error && <ErrorNote error={syncCosts.error} />}

      {isLoading || !data ? (
        <Skeleton className="h-[420px]" />
      ) : (
        <>
          <Panel>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-3 xl:grid-cols-6">
              <div>
                <dt className="text-[12px] text-neutral-500">Actual spend</dt>
                <dd className="mt-1 font-display text-[26px] font-semibold tabular-nums text-ink">{fmtUsd(data.actual_usd)}</dd>
                <div className="flex items-center gap-1.5">
                  <DeltaBadge value={data.actual_usd} previous={data.previous_actual_usd} higherIsBetter={false} />
                  <span className="text-[11.5px] text-neutral-400">vs previous</span>
                </div>
              </div>
              <Unit label="List value (paid tiers)" value={fmtUsd(data.list_value_usd)} note={`Non-call: ${fmtUsd(data.non_call_usd)}`} />
              <Unit
                label="Per call"
                value={data.unit_economics.per_call === null ? '–' : fmtUsd(data.unit_economics.per_call)}
                note={`${fmtCount(data.coverage.calls)} calls`}
              />
              <Unit
                label="Per billed minute"
                value={data.unit_economics.per_billed_minute === null ? '–' : fmtUsd(data.unit_economics.per_billed_minute)}
              />
              <Unit
                label="Per voice booking"
                value={data.unit_economics.per_voice_booking === null ? '–' : fmtUsd(data.unit_economics.per_voice_booking)}
              />
              <Unit
                label="Per active clinic"
                value={data.unit_economics.per_active_clinic === null ? '–' : fmtUsd(data.unit_economics.per_active_clinic)}
              />
            </dl>

            <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-hairline pt-4">
              <div className="min-w-[220px] flex-1">
                <div className="mb-1 flex items-center justify-between text-[11.5px] text-neutral-600">
                  <span>Provider-reported {sourceMix.providerReportedPct}%</span>
                  <span>Metered {sourceMix.meteredPct}%</span>
                </div>
                <div className="flex h-2 w-full overflow-hidden rounded-full bg-neutral-100">
                  <div className="bg-[#1F8A5F]" style={{ width: `${sourceMix.providerReportedPct}%` }} />
                  <div className="bg-[#3E6FD0]" style={{ width: `${sourceMix.meteredPct}%` }} />
                </div>
              </div>
              <Pill tone={data.coverage.pending + data.coverage.partial > 0 ? 'warn' : 'good'}>
                {fmtCount(data.coverage.pending + data.coverage.partial)} calls pending costs
                {data.pending_oldest_minutes !== null ? ` (oldest ${data.pending_oldest_minutes}m)` : ''}
              </Pill>
              {data.by_source.unpriced_quantity_rows > 0 && (
                <button type="button" onClick={() => setPricesOpen(true)}>
                  <Pill tone="warn">
                    {fmtCount(data.by_source.unpriced_quantity_rows)} unpriced rows — open price book
                  </Pill>
                </button>
              )}
            </div>
          </Panel>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
            <Panel title="Spend over time" description={data.bucket === 'hour' ? 'Per hour, UTC' : 'Per day, UTC'}>
              {data.series.length ? (
                <div className="space-y-3">
                  <Legend series={COST_SERIES} />
                  <StackedBars
                    data={data.series.map((s) => ({
                      at: s.at,
                      values: {
                        telephony: s.telephony,
                        sip: s.sip,
                        stt: s.stt,
                        tts: s.tts,
                        llm: s.llm,
                        agent: s.agent,
                      },
                    }))}
                    series={COST_SERIES}
                    bucket={data.bucket}
                    format={(v) => fmtUsd(v)}
                    label="Provider spend over time by component"
                  />
                </div>
              ) : (
                <Empty title="No spend in this window" body="Pick a longer range." />
              )}
            </Panel>

            <Panel title="Free-tier headroom" description="Rolling platform usage today vs configured caps">
              <div className="space-y-3">
                {data.headroom.map((h) => {
                  const ratioPct = pct(h.used, h.limit);
                  return (
                    <div key={h.key} className="space-y-1">
                      <div className="flex items-center justify-between text-[12px]">
                        <span className="text-neutral-700">{h.label}</span>
                        <span className="tabular-nums text-neutral-500">
                          {fmtCount(h.used)} / {fmtCount(h.limit)} ({ratioPct}%)
                        </span>
                      </div>
                      <Meter used={h.used} limit={h.limit} label={h.label} />
                    </div>
                  );
                })}
              </div>
            </Panel>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel
              title="By provider & SKU"
              description={selectedProvider ? `Filtered clinics by ${selectedProvider}` : 'Click a row to filter'}
            >
              {data.by_provider.length === 0 ? (
                <Empty title="No usage rows yet" />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[13px]">
                    <thead>
                      <tr className="border-b border-hairline">
                        <Th>Provider</Th>
                        <Th>Component</Th>
                        <Th>SKU</Th>
                        <Th className="text-right">Quantity</Th>
                        <Th className="text-right">Actual USD</Th>
                        <Th>Source</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.by_provider.map((r) => {
                        const rowKey = `${r.provider}-${r.component}-${r.sku}-${r.unit}`;
                        const active = selectedProvider === r.provider;
                        const primarySource = Object.keys(r.source_mix)[0] ?? 'unpriced';
                        return (
                          <tr
                            key={rowKey}
                            onClick={() => setSelectedProvider(active ? null : r.provider)}
                            className={`cursor-pointer border-b border-hairline last:border-0 hover:bg-neutral-50 ${active ? 'bg-neutral-100/70' : ''}`}
                          >
                            <Td className="font-medium capitalize">{r.provider}</Td>
                            <Td className="text-neutral-600">{r.component}</Td>
                            <Td className="font-mono text-[12px]">{r.sku}</Td>
                            <Td className="text-right tabular-nums">{formatUnitQuantity(r.quantity, r.unit)}</Td>
                            <Td className="text-right font-medium tabular-nums">{fmtUsd(r.actual_usd)}</Td>
                            <Td>
                              <Pill tone={primarySource === 'unpriced' ? 'warn' : primarySource === 'provider_reported' ? 'good' : 'info'}>
                                {primarySource}
                              </Pill>
                            </Td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <Panel
              title="Top clinics by actual spend"
              description="Sorted by recorded usage costs in this window"
            >
              {data.top_clinics.length === 0 ? (
                <Empty title="No clinic spend yet" />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[13px]">
                    <thead>
                      <tr className="border-b border-hairline">
                        <Th>Clinic</Th>
                        <Th>Plan</Th>
                        <Th className="text-right">Calls</Th>
                        <Th className="text-right">Actual USD</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.top_clinics.map((c) => (
                        <tr key={c.org_id} className="border-b border-hairline last:border-0">
                          <Td>
                            <Link href={`/admin/clinics/${c.org_id}`} className="font-medium text-ink hover:underline">
                              {c.org_name}
                            </Link>
                          </Td>
                          <Td className="capitalize text-neutral-600">{c.plan}</Td>
                          <Td className="text-right tabular-nums">{fmtCount(c.calls)}</Td>
                          <Td className="text-right font-medium tabular-nums">{fmtUsd(c.actual_usd)}</Td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>

          <Panel
            title="Monthly statement reconciliation"
            description="Ledger totals vs API-pulled or manually entered provider statements"
            action={
              <Button variant="secondary" size="sm" onClick={() => setAddStmtOpen(true)}>
                Add statement
              </Button>
            }
          >
            {statements.isLoading ? (
              <Skeleton className="h-[140px]" />
            ) : !statements.data?.length ? (
              <Empty title="No statements yet" body="Enter a monthly statement from Gemini, Groq, or LiveKit consoles." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-hairline">
                      <Th>Month</Th>
                      <Th>Provider</Th>
                      <Th className="text-right">Ledger</Th>
                      <Th className="text-right">Statement</Th>
                      <Th>Source</Th>
                      <Th className="text-right">Variance</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {statements.data.map((s) => {
                      const tone = varianceTone(s.variance_pct);
                      return (
                        <tr key={`${s.provider}-${s.period_month}`} className="border-b border-hairline last:border-0">
                          <Td className="tabular-nums">{s.period_month.slice(0, 7)}</Td>
                          <Td className="font-medium capitalize">{s.provider}</Td>
                          <Td className="text-right tabular-nums">{fmtUsd(s.ledger_usd)}</Td>
                          <Td className="text-right tabular-nums">{s.statement_usd === null ? '–' : fmtUsd(s.statement_usd)}</Td>
                          <Td>{s.statement_source ? <Pill tone="muted">{s.statement_source}</Pill> : '–'}</Td>
                          <Td className="text-right tabular-nums">
                            {s.variance_pct === null ? (
                              '–'
                            ) : (
                              <Pill tone={tone}>
                                {s.variance_usd !== null ? `${fmtUsd(s.variance_usd)} (` : ''}
                                {s.variance_pct > 0 ? '+' : ''}
                                {s.variance_pct.toFixed(1)}%
                                {s.variance_usd !== null ? ')' : ''}
                              </Pill>
                            )}
                          </Td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}

      <Drawer open={pricesOpen} onClose={() => setPricesOpen(false)} label="Provider price book">
        <div className="space-y-5 p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-[12.5px] text-neutral-600">
              Dated unit prices. Old calls keep the price in effect when they ran unless you re-price them.
            </p>
            <Button size="sm" onClick={() => setAddPriceOpen((v) => !v)}>
              {addPriceOpen ? 'Cancel' : 'Add price'}
            </Button>
          </div>

          {lastSavedFrom && (
            <div className="flex items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[12.5px]">
              <span>Price saved. Re-price calls since {lastSavedFrom.slice(0, 16)}?</span>
              <Button size="sm" onClick={handleRepriceSince} disabled={reprice.isPending}>
                {reprice.isPending ? 'Re-pricing…' : 'Re-price affected calls'}
              </Button>
            </div>
          )}

          {repriceMsg && <Pill tone="good">{repriceMsg}</Pill>}

          {priceBook.data?.unpriced_skus.length ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3">
              <p className="text-[12px] font-medium text-amber-900">Unpriced SKUs (last 30 days)</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {priceBook.data.unpriced_skus.map((u) => (
                  <button
                    key={`${u.provider}-${u.sku}-${u.unit}`}
                    type="button"
                    onClick={() => openPriceDialogFor(u.provider, u.sku, u.unit)}
                    className="rounded border border-amber-300 bg-white px-2.5 py-1 text-[12px] font-medium text-amber-900 hover:bg-amber-100"
                  >
                    + {u.provider} / {u.sku} ({u.unit}, {u.rows} rows)
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {addPriceOpen && (
            <form onSubmit={handleSavePrice} className="space-y-3 rounded-lg border border-hairline bg-neutral-50/70 p-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-[11.5px] text-neutral-600">Provider</label>
                  <input
                    className={inputClass}
                    value={priceForm.provider}
                    onChange={(e) => setPriceForm({ ...priceForm, provider: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">SKU / Model</label>
                  <input
                    className={inputClass}
                    value={priceForm.sku}
                    onChange={(e) => setPriceForm({ ...priceForm, sku: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">Unit</label>
                  <Select
                    label="Unit"
                    value={priceForm.unit}
                    onChange={(v) => setPriceForm({ ...priceForm, unit: v })}
                    options={[
                      { value: 'input_token', label: 'input_token' },
                      { value: 'cached_input_token', label: 'cached_input_token' },
                      { value: 'output_token', label: 'output_token' },
                      { value: 'thinking_token', label: 'thinking_token' },
                      { value: 'minute', label: 'minute' },
                      { value: 'audio_second', label: 'audio_second' },
                      { value: 'character', label: 'character' },
                    ]}
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">USD per unit</label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className={inputClass}
                    value={priceForm.unit_price_usd}
                    onChange={(e) => setPriceForm({ ...priceForm, unit_price_usd: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">Tier</label>
                  <Select
                    label="Tier"
                    value={priceForm.tier}
                    onChange={(v) => setPriceForm({ ...priceForm, tier: v as 'free' | 'paid' })}
                    options={[
                      { value: 'paid', label: 'paid' },
                      { value: 'free', label: 'free' },
                    ]}
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">Included per month</label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className={inputClass}
                    value={priceForm.included_per_month}
                    onChange={(e) => setPriceForm({ ...priceForm, included_per_month: e.target.value })}
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">Effective from (UTC)</label>
                  <input
                    type="datetime-local"
                    className={inputClass}
                    value={priceForm.effective_from}
                    onChange={(e) => setPriceForm({ ...priceForm, effective_from: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-[11.5px] text-neutral-600">Source URL</label>
                  <input
                    className={inputClass}
                    value={priceForm.source_url}
                    onChange={(e) => setPriceForm({ ...priceForm, source_url: e.target.value })}
                    placeholder="https://..."
                  />
                </div>
              </div>
              <div>
                <label className="text-[11.5px] text-neutral-600">Reason (audit log, min 3 chars)</label>
                <input
                  className={inputClass}
                  value={priceForm.reason}
                  onChange={(e) => setPriceForm({ ...priceForm, reason: e.target.value })}
                  minLength={3}
                  required
                />
              </div>
              <Button type="submit" size="sm" disabled={addPrice.isPending}>
                {addPrice.isPending ? 'Saving…' : 'Save price'}
              </Button>
            </form>
          )}

          <div className="space-y-2">
            {groupedPrices.map(({ key, current, history }) => (
              <div key={key} className="rounded-lg border border-hairline p-3 text-[12.5px]">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="font-medium capitalize">{current.provider}</span>{' '}
                    <span className="font-mono">{current.sku}</span>{' '}
                    <span className="text-neutral-500">({current.unit})</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Pill tone={current.tier === 'free' ? 'info' : 'muted'}>{current.tier}</Pill>
                    <span className="font-mono font-medium">${current.unit_price_usd}</span>
                  </div>
                </div>
                {history.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setExpandedSku(expandedSku === key ? null : key)}
                    className="mt-1 text-[11.5px] text-neutral-500 hover:underline"
                  >
                    {expandedSku === key ? 'Hide history' : `${history.length} previous price(s)`}
                  </button>
                )}
                {expandedSku === key && (
                  <ul className="mt-2 space-y-1 border-t border-hairline pt-2 text-[11.5px] text-neutral-600">
                    {history.map((h) => (
                      <li key={h.id} className="flex justify-between">
                        <span>
                          {h.effective_from.slice(0, 10)} → {h.effective_to ? h.effective_to.slice(0, 10) : 'now'}
                        </span>
                        <span className="font-mono">${h.unit_price_usd}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </div>
      </Drawer>

      <Drawer open={addStmtOpen} onClose={() => setAddStmtOpen(false)} label="Add monthly statement">
        <form onSubmit={handleSaveStatement} className="space-y-3 p-6">
          <div>
            <label className="text-[11.5px] text-neutral-600">Provider</label>
            <Select
              label="Provider"
              value={stmtForm.provider}
              onChange={(v) => setStmtForm({ ...stmtForm, provider: v })}
              options={[
                { value: 'gemini', label: 'gemini' },
                { value: 'groq', label: 'groq' },
                { value: 'livekit', label: 'livekit' },
                { value: 'twilio', label: 'twilio' },
                { value: 'deepgram', label: 'deepgram' },
              ]}
            />
          </div>
          <div>
            <label className="text-[11.5px] text-neutral-600">Month</label>
            <input
              type="date"
              className={inputClass}
              value={stmtForm.period_month}
              onChange={(e) => setStmtForm({ ...stmtForm, period_month: e.target.value })}
              required
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11.5px] text-neutral-600">Amount</label>
              <input
                type="number"
                step="any"
                className={inputClass}
                value={stmtForm.amount}
                onChange={(e) => setStmtForm({ ...stmtForm, amount: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="text-[11.5px] text-neutral-600">Currency</label>
              <input
                className={inputClass}
                value={stmtForm.currency}
                onChange={(e) => setStmtForm({ ...stmtForm, currency: e.target.value })}
                required
              />
            </div>
          </div>
          <div>
            <label className="text-[11.5px] text-neutral-600">Amount USD (if non-USD)</label>
            <input
              type="number"
              step="any"
              className={inputClass}
              value={stmtForm.amount_usd}
              onChange={(e) => setStmtForm({ ...stmtForm, amount_usd: e.target.value })}
              placeholder="Same as amount for USD"
            />
          </div>
          <div>
            <label className="text-[11.5px] text-neutral-600">Note (e.g. FX:EUR=1.08)</label>
            <input
              className={inputClass}
              value={stmtForm.note}
              onChange={(e) => setStmtForm({ ...stmtForm, note: e.target.value })}
            />
          </div>
          <div>
            <label className="text-[11.5px] text-neutral-600">Reason (min 3 chars)</label>
            <input
              className={inputClass}
              value={stmtForm.reason}
              onChange={(e) => setStmtForm({ ...stmtForm, reason: e.target.value })}
              minLength={3}
              required
            />
          </div>
          <Button type="submit" disabled={addStatement.isPending}>
            {addStatement.isPending ? 'Saving…' : 'Save statement'}
          </Button>
        </form>
      </Drawer>
    </div>
  );
}
