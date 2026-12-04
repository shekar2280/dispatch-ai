import { describe, expect, it } from 'vitest';
import { keysForEvent } from '@/app/clinic/_hooks/useClinicQueries';

describe('keysForEvent', () => {
  it('refreshes only call data and minutes when a call starts', () => {
    expect(keysForEvent('CALL_CONNECTING')).toEqual(['calls', 'dashboard', 'voice-allowance']);
    expect(keysForEvent('CALL_ANSWERED')).not.toContain('slots');
  });

  it('refreshes schedule, calls and minutes when a call ends', () => {
    const keys = keysForEvent('CALL_ENDED');
    for (const key of ['appointments', 'queue', 'slots', 'patients', 'calls', 'voice-allowance']) {
      expect(keys).toContain(key);
    }
  });

  it('refreshes the schedule but not minutes on appointment changes', () => {
    const keys = keysForEvent('APPOINTMENT_RESCHEDULED');
    expect(keys).toContain('appointments');
    expect(keys).toContain('slots');
    expect(keys).not.toContain('voice-allowance');
  });

  it('keeps alerts from refetching the schedule', () => {
    expect(keysForEvent('EMERGENCY_SOS_ALERT')).toEqual(['calls', 'dashboard']);
  });
});
