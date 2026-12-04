export const CHIEF_COMPLAINT_OPTIONS = [
  'General Consultation',
  'General checkup',
  'Fever',
  'Cough / cold',
  'Throat pain / sore throat',
  'Headache',
  'Stomach pain',
  'Loose motion / vomiting',
  'Body pain / weakness',
  'BP / Diabetes follow-up',
  'Skin problem',
  'Vaccination',
  'Follow-up / report review',
  'Other',
] as const;

export const MIN_PHONE_DIGITS = 6;
export const MAX_PHONE_DIGITS = 15;

export function hasPlausiblePhoneDigits(raw: string): boolean {
  const count = (raw || '').replace(/\D/g, '').length;
  return count >= MIN_PHONE_DIGITS && count <= MAX_PHONE_DIGITS;
}

export function validatePhoneInput(
  raw: string,
  dialCode = '',
): { ok: true; normalized: string } | { ok: false; error: string } {
  const trimmed = (raw || '').trim();
  if (!trimmed) return { ok: false, error: 'Phone number is required.' };
  const digits = trimmed.replace(/\D/g, '');
  if (!hasPlausiblePhoneDigits(digits)) {
    return { ok: false, error: 'Enter a valid phone number including the area or mobile code.' };
  }
  if (trimmed.startsWith('+')) return { ok: true, normalized: `+${digits}` };
  const prefix = dialCode.trim().replace(/\s+/g, '');
  if (!prefix) return { ok: true, normalized: digits };
  return { ok: true, normalized: `${prefix}${digits.replace(/^0+/, '')}` };
}
