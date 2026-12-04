import { describe, expect, it } from 'vitest';
import {
  clinicNameError,
  emergencyPhoneError,
  phoneError,
  sanitizeClinicName,
  sanitizeEmergencyPhone,
  sanitizeNationalPhone,
} from '@/lib/profile-validation';

describe('profile validation', () => {
  it('strips disallowed characters from clinic names', () => {
    expect(sanitizeClinicName('City <Care>; Clinic$$ @home')).toBe('City Care Clinic home');
    expect(sanitizeClinicName("Dr. Rao's Clinic & Lab (Main)")).toBe("Dr. Rao's Clinic & Lab (Main)");
    expect(sanitizeClinicName('श्री क्लिनिक')).toBe('श्री क्लिनिक');
  });

  it('rejects bad clinic names', () => {
    expect(clinicNameError('')).not.toBeNull();
    expect(clinicNameError('A')).not.toBeNull();
    expect(clinicNameError('-Clinic')).not.toBeNull();
    expect(clinicNameError('City Care Clinic')).toBeNull();
  });

  it('validates phones per country', () => {
    expect(phoneError('9876543210', 'IN')).toBeNull();
    expect(phoneError('12345', 'IN')).not.toBeNull();
    expect(phoneError('2025550123', 'US')).toBeNull();
    expect(phoneError('9876543210', 'US')).not.toBeNull();
    expect(phoneError('', 'IN')).toBeNull();
  });

  it('keeps phone input to digits within the country length', () => {
    expect(sanitizeNationalPhone('098765-43210abc', 'IN')).toBe('9876543210');
    expect(sanitizeNationalPhone('(202) 555-0123 4567', 'US')).toBe('2025550123');
  });

  it('validates the emergency hotline', () => {
    expect(sanitizeEmergencyPhone('+1 (911) x')).toBe('+1911');
    expect(emergencyPhoneError('102')).toBeNull();
    expect(emergencyPhoneError('1')).not.toBeNull();
    expect(emergencyPhoneError('')).not.toBeNull();
  });
});
