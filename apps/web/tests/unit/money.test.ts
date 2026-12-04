import { describe, expect, it } from 'vitest';
import { formatMoney, formatNumber } from '@/lib/money';

describe('money formatting', () => {
  it('formats the clinic currency', () => {
    expect(formatMoney(1500, 'INR')).toContain('1,500');
    expect(formatMoney(1500, 'inr')).toMatch(/₹|INR/);
    expect(formatMoney(12.5, 'USD')).toMatch(/12\.50/);
  });

  it('never shows NaN or undefined to staff', () => {
    for (const bad of [undefined, null, Number.NaN, Number.POSITIVE_INFINITY]) {
      expect(formatMoney(bad, 'INR')).not.toMatch(/NaN|undefined|∞/);
      expect(formatNumber(bad)).toBe('0');
    }
  });

  it('falls back gracefully for an unknown currency code', () => {
    expect(formatMoney(10, 'ZZZZ')).toContain('ZZZZ');
  });

  it('formats a plain number when the clinic has no currency yet', () => {
    expect(formatMoney(2000, '')).toBe(formatNumber(2000));
  });
});
