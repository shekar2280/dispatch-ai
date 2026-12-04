import { describe, expect, it } from 'vitest';
import { ageInfo, isTypingTarget } from '../../src/app/admin/_lib/inbox';

describe('adminInbox helpers', () => {
  it('applies age color thresholds for open bugs and help requests', () => {
    const now = new Date('2026-12-03T12:00:00Z').getTime();
    const h3 = new Date('2026-12-03T09:00:00Z').toISOString();
    const h30 = new Date('2026-12-02T06:00:00Z').toISOString();
    const h80 = new Date('2026-11-30T04:00:00Z').toISOString();

    expect(ageInfo(h3, 'bug', 'open', now)).toEqual({ label: '3 h waiting', tone: 'muted', hours: 3 });
    expect(ageInfo(h30, 'bug', 'open', now).tone).toBe('warn');
    expect(ageInfo(h80, 'help', 'new', now).tone).toBe('bad');
    expect(ageInfo(h80, 'bug', 'resolved', now).tone).toBe('muted');
    expect(ageInfo(h80, 'review', 'open', now).tone).toBe('muted');
  });

  it('ignores keyboard shortcuts while typing in a field', () => {
    expect(isTypingTarget({ tagName: 'INPUT' } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: 'TEXTAREA' } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: 'SELECT' } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: 'DIV', isContentEditable: true } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: 'BUTTON', isContentEditable: false } as unknown as EventTarget)).toBe(false);
    expect(isTypingTarget(null)).toBe(false);
  });
});
