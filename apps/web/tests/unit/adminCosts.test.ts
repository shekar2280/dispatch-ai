import { describe, expect, it } from 'vitest';
import { formatUnitQuantity, sourceMixPercents, varianceTone } from '../../src/app/admin/_lib/costs';

describe('adminCosts helpers', () => {
  it('computes source-mix percentages', () => {
    expect(sourceMixPercents({ provider_reported: 75, metered: 25 })).toEqual({
      providerReportedPct: 75,
      meteredPct: 25,
    });
    expect(sourceMixPercents({ provider_reported: 0, metered: 0 })).toEqual({
      providerReportedPct: 0,
      meteredPct: 0,
    });
  });

  it('applies variance color thresholds (amber > 5%, red > 15%)', () => {
    expect(varianceTone(null)).toBe('muted');
    expect(varianceTone(2.4)).toBe('good');
    expect(varianceTone(5.0)).toBe('good');
    expect(varianceTone(5.1)).toBe('warn');
    expect(varianceTone(-8.5)).toBe('warn');
    expect(varianceTone(15.1)).toBe('bad');
    expect(varianceTone(-20)).toBe('bad');
  });

  it('formats tokens, audio seconds, characters, and minutes', () => {
    expect(formatUnitQuantity(500, 'input_token')).toBe('500 tokens');
    expect(formatUnitQuantity(12500, 'output_token')).toBe('12.5K tokens');
    expect(formatUnitQuantity(2500000, 'cached_input_token')).toBe('2.50M tokens');
    expect(formatUnitQuantity(32.4, 'audio_second')).toBe('32.4 s');
    expect(formatUnitQuantity(1400, 'character')).toBe('1.4K chars');
    expect(formatUnitQuantity(2.5, 'minute')).toBe('2.50 min');
  });
});
