export function formatNumber(amount: number | null | undefined): string {
  const value = typeof amount === 'number' && Number.isFinite(amount) ? amount : 0;
  return new Intl.NumberFormat(undefined).format(value);
}

export function formatMoney(amount: number | null | undefined, currencyCode?: string | null): string {
  const value = typeof amount === 'number' && Number.isFinite(amount) ? amount : 0;
  const code = (currencyCode || '').trim().toUpperCase();
  if (code) {
    try {
      return new Intl.NumberFormat(undefined, { style: 'currency', currency: code }).format(value);
    } catch {
      return `${formatNumber(value)} ${code}`;
    }
  }
  return formatNumber(value);
}
