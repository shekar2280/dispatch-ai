import {
  isValidPhoneNumber,
  validatePhoneNumberLength,
  getExampleNumber,
  type CountryCode,
} from 'libphonenumber-js/max';
import examples from 'libphonenumber-js/mobile/examples';

export const CLINIC_NAME_MAX = 80;
export const EMERGENCY_PHONE_MAX = 15;

const CLINIC_NAME_DISALLOWED = new RegExp("[^\\p{L}\\p{M}\\p{N} &'.,\\-()/]", 'gu');
const CLINIC_NAME_VALID = new RegExp("^[\\p{L}\\p{M}\\p{N}][\\p{L}\\p{M}\\p{N} &'.,\\-()/]*$", 'u');

export function sanitizeClinicName(value: string): string {
  return value.replace(CLINIC_NAME_DISALLOWED, '').replace(/\s{2,}/g, ' ').slice(0, CLINIC_NAME_MAX);
}

export function clinicNameError(value: string): string | null {
  const name = value.trim();
  if (!name) return 'Clinic name is required.';
  if (name.length < 2) return 'Clinic name must be at least 2 characters.';
  if (name.length > CLINIC_NAME_MAX) return `Clinic name must be at most ${CLINIC_NAME_MAX} characters.`;
  if (!CLINIC_NAME_VALID.test(name)) {
    return "Clinic name can only use letters, numbers, spaces and & ' . , - ( ) /";
  }
  return null;
}

function asCountry(countryCode: string): CountryCode | undefined {
  return countryCode && /^[A-Z]{2}$/.test(countryCode) ? (countryCode as CountryCode) : undefined;
}

export function sanitizeNationalPhone(value: string, countryCode: string): string {
  const digits = value.replace(/\D/g, '').replace(/^0+/, '');
  const country = asCountry(countryCode);
  if (!country) return digits.slice(0, 15);
  let out = digits;
  while (out && validatePhoneNumberLength(out, country) === 'TOO_LONG') {
    out = out.slice(0, -1);
  }
  return out;
}

export function phoneError(national: string, countryCode: string): string | null {
  const digits = national.replace(/\D/g, '');
  if (!digits) return null;
  const country = asCountry(countryCode);
  if (!country) return 'Select a country for this phone number.';
  if (!isValidPhoneNumber(digits, country)) {
    const example = phonePlaceholder(countryCode);
    return example
      ? `Enter a valid ${countryCode} phone number, e.g. ${example}.`
      : `Enter a valid ${countryCode} phone number.`;
  }
  return null;
}

export function phonePlaceholder(countryCode: string): string {
  const country = asCountry(countryCode);
  if (!country) return '';
  try {
    return getExampleNumber(country, examples)?.formatNational() ?? '';
  } catch {
    return '';
  }
}

export function sanitizeEmergencyPhone(value: string): string {
  const plus = value.trimStart().startsWith('+') ? '+' : '';
  return (plus + value.replace(/\D/g, '')).slice(0, EMERGENCY_PHONE_MAX + plus.length);
}

export function emergencyPhoneError(value: string): string | null {
  const v = value.trim();
  if (!v) return 'Emergency hotline is required.';
  if (!/^\+?\d{2,15}$/.test(v)) return 'Emergency hotline must be 2–15 digits, optionally starting with +.';
  return null;
}

export const PERSON_NAME_MAX = 120;
const PERSON_NAME_DISALLOWED = new RegExp("[^\\p{L}\\p{M} .'\\-]", 'gu');
const PERSON_NAME_VALID = new RegExp("^[\\p{L}][\\p{L}\\p{M} .'\\-]*$", 'u');

export function sanitizePersonName(value: string): string {
  return value.replace(PERSON_NAME_DISALLOWED, '').replace(/\s{2,}/g, ' ').slice(0, PERSON_NAME_MAX);
}

export function personNameError(value: string): string | null {
  const name = value.trim();
  if (name.length < 2) return 'Name must be at least 2 characters.';
  if (!PERSON_NAME_VALID.test(name)) return "Name can only use letters, spaces and . ' -";
  return null;
}
