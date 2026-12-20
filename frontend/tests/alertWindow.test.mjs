import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_REMINDER_WINDOW_DAYS,
  hydrateReminderWindow,
  validateReminderWindow,
} from '../src/utils/alertWindow.js';

test('hydrateReminderWindow defaults to 30 only when backend preference is missing/invalid', () => {
  assert.equal(DEFAULT_REMINDER_WINDOW_DAYS, 30);
  assert.equal(hydrateReminderWindow(null), '30');
  assert.equal(hydrateReminderWindow(undefined), '30');
  assert.equal(hydrateReminderWindow({}), '30');
  assert.equal(hydrateReminderWindow({ remind_days_before: 0 }), '30');
});

test('hydrateReminderWindow preserves 30, 60, and 90 from backend preferences (including zero/dismissed alert states)', () => {
  assert.equal(hydrateReminderWindow({ remind_days_before: 30, is_default: true }), '30');
  assert.equal(hydrateReminderWindow({ remind_days_before: 60, is_default: false }), '60');
  assert.equal(hydrateReminderWindow({ remind_days_before: 90, is_default: false }), '90');
  assert.equal(hydrateReminderWindow({ remind_days_before: 30, is_default: false }), '30');
});

test('validateReminderWindow enforces whole integers between 1 and 365', () => {
  assert.deepEqual(validateReminderWindow('30'), { valid: true, days: 30, error: null });
  assert.deepEqual(validateReminderWindow('60'), { valid: true, days: 60, error: null });
  assert.deepEqual(validateReminderWindow('90'), { valid: true, days: 90, error: null });

  assert.equal(validateReminderWindow('0').valid, false);
  assert.equal(validateReminderWindow('-5').valid, false);
  assert.equal(validateReminderWindow('366').valid, false);
  assert.equal(validateReminderWindow('60.5').valid, false);
  assert.equal(validateReminderWindow('abc').valid, false);
});
