export const DEFAULT_REMINDER_WINDOW_DAYS = 30;

export function validateReminderWindow(value) {
  const days = Number(value);
  if (!Number.isInteger(days) || days < 1 || days > 365) {
    return {
      valid: false,
      days: null,
      error: 'Reminder window must be a whole number between 1 and 365 days.',
    };
  }
  return { valid: true, days, error: null };
}

export function hydrateReminderWindow(preferences, fallback = DEFAULT_REMINDER_WINDOW_DAYS) {
  const days = Number(preferences?.remind_days_before);
  if (Number.isInteger(days) && days >= 1 && days <= 365) {
    return String(days);
  }
  return String(fallback);
}
