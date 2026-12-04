import emergencyData from '../data/emergency_numbers.json';

interface EmergencyEntry {
  ambulance?: string;
  police?: string;
  fire?: string;
}

const table = emergencyData as Record<string, EmergencyEntry>;

export const DEPENDENCY_SOVEREIGN: Record<string, string> = {
  AC: 'GB', AI: 'GB', BM: 'GB', FK: 'GB', GG: 'GB', GI: 'GB',
  GS: 'GB', IM: 'GB', IO: 'GB', JE: 'GB', KY: 'GB', MS: 'GB',
  PN: 'GB', SH: 'GB', TA: 'GB', TC: 'GB', VG: 'GB',
  AS: 'US', GU: 'US', MP: 'US', PR: 'US', UM: 'US', VI: 'US',
  BL: 'FR', GF: 'FR', GP: 'FR', MF: 'FR', MQ: 'FR', NC: 'FR',
  PF: 'FR', PM: 'FR', RE: 'FR', TF: 'FR', WF: 'FR', YT: 'FR',
  AW: 'NL', BQ: 'NL', CW: 'NL', SX: 'NL',
  FO: 'DK', GL: 'DK',
  AX: 'FI',
  BV: 'NO', SJ: 'NO',
  CC: 'AU', CX: 'AU', HM: 'AU', NF: 'AU',
  CK: 'NZ', NU: 'NZ', TK: 'NZ',
  EH: 'MA',
  VA: 'IT',
};

function lookupInTable(countryCode: string): string {
  const entry = table[countryCode];
  if (!entry) return '';
  return entry.ambulance || entry.police || entry.fire || '';
}

export function getEmergencyNumberByCountry(countryCode: string): string {
  const code = (countryCode || '').trim().toUpperCase();
  const direct = lookupInTable(code);
  if (direct) return direct;
  const sovereign = DEPENDENCY_SOVEREIGN[code];
  if (sovereign) return lookupInTable(sovereign);
  return '';
}
