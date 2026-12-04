export function sourceMixPercents(bySource: { provider_reported: number; metered: number }): {
  providerReportedPct: number;
  meteredPct: number;
} {
  const total = Math.max(0, bySource.provider_reported) + Math.max(0, bySource.metered);
  if (total <= 0) return { providerReportedPct: 0, meteredPct: 0 };
  const providerReportedPct = Math.round((Math.max(0, bySource.provider_reported) / total) * 1000) / 10;
  const meteredPct = Math.round((100 - providerReportedPct) * 10) / 10;
  return { providerReportedPct, meteredPct };
}

export function varianceTone(variancePct: number | null | undefined): 'good' | 'warn' | 'bad' | 'muted' {
  if (variancePct === null || variancePct === undefined || Number.isNaN(variancePct)) return 'muted';
  const abs = Math.abs(variancePct);
  if (abs > 15) return 'bad';
  if (abs > 5) return 'warn';
  return 'good';
}

export function formatUnitQuantity(quantity: number, unit: string): string {
  if (!Number.isFinite(quantity)) return '0';
  if (unit.includes('token')) {
    if (quantity >= 1_000_000) return `${(quantity / 1_000_000).toFixed(2)}M tokens`;
    if (quantity >= 1_000) return `${(quantity / 1_000).toFixed(1)}K tokens`;
    return `${Math.round(quantity)} tokens`;
  }
  if (unit === 'audio_second') {
    return `${quantity.toFixed(1)} s`;
  }
  if (unit === 'character') {
    if (quantity >= 1_000) return `${(quantity / 1_000).toFixed(1)}K chars`;
    return `${Math.round(quantity)} chars`;
  }
  if (unit === 'minute') {
    return `${quantity.toFixed(2)} min`;
  }
  return `${quantity} ${unit}`;
}
