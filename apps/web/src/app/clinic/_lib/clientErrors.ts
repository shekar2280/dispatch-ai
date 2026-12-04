export interface ClientErrorEntry {
  message: string;
  at: string;
}

const MAX_ERRORS = 5;
const buffer: ClientErrorEntry[] = [];
let installed = false;

export function pushClientError(rawMessage: unknown) {
  const text = String(rawMessage || 'Unknown error').slice(0, 240);
  buffer.push({ message: text, at: new Date().toISOString() });
  while (buffer.length > MAX_ERRORS) {
    buffer.shift();
  }
}

export function getRecentClientErrors(): ClientErrorEntry[] {
  return [...buffer];
}

export function installClientErrorBuffer() {
  if (installed || typeof window === 'undefined') return;
  installed = true;
  window.addEventListener('error', (event) => {
    pushClientError(event.message || event.error?.message || 'Script error');
  });
  window.addEventListener('unhandledrejection', (event) => {
    const reason = event.reason;
    pushClientError(typeof reason === 'string' ? reason : reason?.message || 'Unhandled promise rejection');
  });
}
