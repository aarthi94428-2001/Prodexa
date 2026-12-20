const CURRENCY_SYMBOLS = {
  USD: '$',
  INR: '₹',
  EUR: '€',
  GBP: '£',
};

export function normalizeCurrency(currency) {
  const code = String(currency || 'USD').trim().toUpperCase();
  return code || 'USD';
}

export function getCurrencySymbol(currency) {
  const code = normalizeCurrency(currency);
  return CURRENCY_SYMBOLS[code] || code;
}

export function formatCurrency(amount, currency) {
  if (amount == null || Number.isNaN(Number(amount))) {
    return 'Not recorded';
  }
  const code = normalizeCurrency(currency);
  const locale = code === 'INR' ? 'en-IN' : 'en-US';
  try {
    return new Intl.NumberFormat(locale, {
      style: 'currency',
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(amount));
  } catch {
    return `${getCurrencySymbol(code)}${Number(amount).toLocaleString(locale, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`;
  }
}
