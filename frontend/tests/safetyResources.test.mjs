import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { OFFICIAL_SAFETY_RESOURCES } from '../src/utils/safetyResources.js';

test('OFFICIAL_SAFETY_RESOURCES contains exact required official HTTPS URLs and metadata', () => {
  const byUrl = new Map(OFFICIAL_SAFETY_RESOURCES.map((r) => [r.url, r]));

  assert.equal(OFFICIAL_SAFETY_RESOURCES.length, 4);
  assert.ok(byUrl.has('https://ccpa.doca.gov.in/'));
  assert.ok(byUrl.has('https://www.bis.gov.in/'));
  assert.ok(byUrl.has('https://www.samsung.com/in/support/'));
  assert.ok(byUrl.has('https://www.pib.gov.in/'));

  for (const res of OFFICIAL_SAFETY_RESOURCES) {
    assert.ok(res.organization && res.organization.trim().length > 0);
    assert.ok(res.purpose && res.purpose.trim().length > 0);
    assert.ok(res.url.startsWith('https://'));
  }
});

test('AlertsPage renders Official Product Safety Resources as informational-only with safe external links', () => {
  const pagePath = path.resolve(import.meta.dirname, '../src/pages/AlertsPage.jsx');
  const source = fs.readFileSync(pagePath, 'utf-8');

  assert.match(source, /Official Product Safety Resources/);
  assert.match(source, /not<\/strong>\s*automated product-specific recall verification/i);
  assert.match(source, /target="_blank"/);
  assert.match(source, /rel="noopener noreferrer"/);
  assert.match(source, /Automated Recall Verification: Not Configured/);
  assert.doesNotMatch(source, /Unavailable \(No Live Source Configured\)/);
});
