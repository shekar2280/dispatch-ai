export function parseTimeToMinutes(timeStr?: string | null): number | null {
  if (!timeStr) return null;
  const s = timeStr.trim();
  const withAmPm = s.match(/^(\d{1,2}):(\d{2})\s*(AM|PM)$/i);
  if (withAmPm) {
    let h = parseInt(withAmPm[1], 10);
    const m = parseInt(withAmPm[2], 10);
    const ampm = withAmPm[3].toUpperCase();
    if (ampm === 'PM' && h < 12) h += 12;
    if (ampm === 'AM' && h === 12) h = 0;
    return h * 60 + m;
  }
  const h24 = s.match(/^(\d{1,2}):(\d{2})(?::\d{2})?$/);
  if (h24) {
    const h = parseInt(h24[1], 10);
    const m = parseInt(h24[2], 10);
    if (h >= 0 && h < 24 && m >= 0 && m < 60) return h * 60 + m;
  }
  return null;
}

export function formatClinicTime(isoString: string | null | undefined, clinicTz: string): string {
  if (!isoString || !clinicTz) return '';
  const d = new Date(isoString);
  if (isNaN(d.getTime())) return '';
  return d.toLocaleTimeString(undefined, {
    timeZone: clinicTz,
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatTime12h(timeStr?: string | null): string {
  const minutes = parseTimeToMinutes(timeStr);
  if (minutes === null) return timeStr ?? '';
  const h24 = Math.floor(minutes / 60);
  const m = minutes % 60;
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${h24 < 12 ? 'AM' : 'PM'}`;
}
