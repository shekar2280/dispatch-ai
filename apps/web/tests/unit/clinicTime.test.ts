import { describe, expect, it } from 'vitest';
import { clinicLocalDateTime, parseTimeToHHmm } from '@/lib/clinic-time';

describe('clinic time parsing', () => {
  it.each([
    ['09:05 AM', '09:05'],
    ['9:05 am', '09:05'],
    ['12:00 AM', '00:00'],
    ['12:30 PM', '12:30'],
    ['11:59 PM', '23:59'],
    ['7:45', '07:45'],
    ['18:20', '18:20'],
  ])('reads %s as %s', (input, expected) => {
    expect(parseTimeToHHmm(input)).toBe(expected);
  });

  it('builds a timestamp without an offset so the API applies the clinic timezone', () => {
    expect(clinicLocalDateTime('2026-12-05', '02:30 PM')).toBe('2026-12-05T14:30:00');
    expect(clinicLocalDateTime('2026-12-05', '02:30 PM')).not.toMatch(/Z|[+-]\d{2}:\d{2}$/);
  });
});
