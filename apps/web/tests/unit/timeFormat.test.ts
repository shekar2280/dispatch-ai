import { describe, expect, it } from 'vitest';
import { formatTime12h } from '@/app/clinic/schedule/_utils/timeUtils';

describe('formatTime12h', () => {
  it('converts 24-hour times to the slot grid format', () => {
    expect(formatTime12h('19:30')).toBe('7:30 PM');
    expect(formatTime12h('09:05')).toBe('9:05 AM');
    expect(formatTime12h('00:15')).toBe('12:15 AM');
    expect(formatTime12h('12:00')).toBe('12:00 PM');
    expect(formatTime12h('19:30:00')).toBe('7:30 PM');
  });

  it('normalises existing 12-hour values and leaves unknown text alone', () => {
    expect(formatTime12h('07:30 PM')).toBe('7:30 PM');
    expect(formatTime12h('Walk-in')).toBe('Walk-in');
    expect(formatTime12h(null)).toBe('');
  });
});
