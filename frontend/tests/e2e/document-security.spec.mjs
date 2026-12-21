import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test, expect } from '@playwright/test';

const API_BASE = 'http://127.0.0.1:8019/api/v1';
const E2E_ROOT = process.env.PRODEXA_E2E_DIR || path.join(os.tmpdir(), 'prodexa_playwright_e2e');
const E2E_UPLOAD_DIR = path.join(E2E_ROOT, 'uploads');

function makeValidPdfBuffer(labelText) {
  const escaped = labelText.replace(/[()\\]/g, '');
  const stream = `BT /F1 12 Tf 40 160 Td (${escaped}) Tj ET`;
  const objs = [
    '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n',
    '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n',
    '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n',
    '4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
    `5 0 obj\n<< /Length ${Buffer.byteLength(stream, 'utf8')} >>\nstream\n${stream}\nendstream\nendobj\n`,
  ];

  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  for (const obj of objs) {
    offsets.push(Buffer.byteLength(pdf, 'utf8'));
    pdf += obj;
  }
  const xrefStart = Buffer.byteLength(pdf, 'utf8');
  pdf += `xref\n0 ${objs.length + 1}\n`;
  pdf += '0000000000 65535 f \n';
  for (let i = 1; i <= objs.length; i++) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`;
  return Buffer.from(pdf, 'utf8');
}

function listFilesRecursive(dir) {
  if (!fs.existsSync(dir)) return [];
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listFilesRecursive(full));
    } else if (entry.isFile()) {
      results.push(full);
    }
  }
  return results;
}

function attachMonitors(page, { allowStatuses = [] } = {}) {
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const loc = msg.location()?.url || '';
      consoleErrors.push(loc ? `${msg.text()} (${loc})` : msg.text());
    }
  });
  page.on('pageerror', (err) => {
    pageErrors.push(err.message);
  });
  page.on('response', (res) => {
    if (res.status() >= 400 && !allowStatuses.includes(res.status())) {
      failedRequests.push(`${res.status()} ${res.request().method()} ${res.url()}`);
    }
  });

  return { consoleErrors, pageErrors, failedRequests };
}

async function registerViaApi(request, { email, password, fullName }) {
  const res = await request.post(`${API_BASE}/auth/register`, {
    data: { email, password, full_name: fullName },
  });
  expect(res.status(), await res.text()).toBe(201);
  return res.json();
}

async function seedBrowserSession(page, authPayload) {
  await page.goto('/login');
  await page.evaluate(({ token, user }) => {
    localStorage.setItem('prodexa_token', token);
    localStorage.setItem('prodexa_user', JSON.stringify(user));
  }, { token: authPayload.access_token, user: authPayload.user });
}

test.describe.serial('Prodexa Document Security & Ownership E2E (Real Browser)', () => {
  const userAEmail = 'e2e.owner@example.com';
  const userBEmail = 'e2e.other@example.com';
  const password = 'E2EPassword@123';

  let userAAuth;
  let userBAuth;
  let userAProductId;
  let userAPersistentDocId;

  test.beforeAll(async ({ request }) => {
    userAAuth = await registerViaApi(request, {
      email: userAEmail,
      password,
      fullName: 'Owner E2E',
    });
    userBAuth = await registerViaApi(request, {
      email: userBEmail,
      password,
      fullName: 'Other User E2E',
    });

    const prodRes = await request.post(`${API_BASE}/products`, {
      headers: { Authorization: `Bearer ${userAAuth.access_token}` },
      data: {
        name: 'E2E Test Dishwasher',
        brand: 'Bosch',
        serial_number: 'E2E-BOSCH-9001',
        purchase_date: '2026-01-10',
        purchase_price: 45000,
        currency: 'INR',
      },
    });
    expect(prodRes.status(), await prodRes.text()).toBe(201);
    const prod = await prodRes.json();
    userAProductId = prod.id;
  });

  test('Authorized owner uploads, downloads, and deletes disposable Passport document', async ({ page }) => {
    const monitors = attachMonitors(page);
    await seedBrowserSession(page, userAAuth);

    await page.goto(`/products/${userAProductId}/passport`);
    await expect(page.getByRole('heading', { level: 1, name: /E2E Test Dishwasher/ })).toBeVisible();
    await expect(page.getByText('Stored Documents (0)')).toBeVisible();

    const disposablePdf = makeValidPdfBuffer('Prodexa E2E Disposable Document');
    const fileInput = page.locator('label:has-text("Attach Document") input[type="file"]');
    const uploadPromise = page.waitForResponse(
      (r) => r.url().includes('/documents/upload') && r.request().method() === 'POST'
    );
    await fileInput.setInputFiles({
      name: 'disposable_e2e.pdf',
      mimeType: 'application/pdf',
      buffer: disposablePdf,
    });
    const uploadRes = await uploadPromise;
    expect(uploadRes.status()).toBe(201);
    const uploadedDoc = await uploadRes.json();

    await expect(page.getByText('Stored Documents (1)')).toBeVisible();
    await expect(page.getByText('disposable_e2e.pdf', { exact: true })).toBeVisible();

    const filesBeforeDelete = listFilesRecursive(E2E_UPLOAD_DIR);
    expect(filesBeforeDelete.length).toBeGreaterThanOrEqual(1);

    // Real browser download trigger
    const downloadPromise = page.waitForEvent('download');
    await page.locator('button[title="Download document"]').first().click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toBe('disposable_e2e.pdf');
    const dlPath = await download.path();
    const dlBytes = fs.readFileSync(dlPath);
    expect(dlBytes.subarray(0, 5).toString('ascii')).toBe('%PDF-');

    // Verify favicon assets return HTTP 200 (no 404 console noise)
    const icoRes = await page.request.get('/favicon.ico');
    expect(icoRes.status()).toBe(200);
    expect((await icoRes.body()).length).toBeGreaterThan(0);
    const svgRes = await page.request.get('/favicon.svg');
    expect(svgRes.status()).toBe(200);

    // Authorized delete confirmation flow: Cancel must NOT call DELETE API
    let deleteApiHits = 0;
    const deleteCounter = (req) => {
      if (req.method() === 'DELETE' && req.url().includes(`/documents/${uploadedDoc.id}`)) {
        deleteApiHits += 1;
      }
    };
    page.on('request', deleteCounter);

    await page.locator('button[title="Delete document"]').first().click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText('disposable_e2e.pdf')).toBeVisible();
    await expect(dialog.getByText(/cannot be undone/i)).toBeVisible();
    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(dialog).toBeHidden();
    expect(deleteApiHits).toBe(0);
    await expect(page.getByText('Stored Documents (1)')).toBeVisible();

    // Confirm delete calls DELETE exactly once and removes record + physical file
    const deletePromise = page.waitForResponse(
      (r) => r.url().includes(`/documents/${uploadedDoc.id}`) && r.request().method() === 'DELETE'
    );
    await page.locator('button[title="Delete document"]').first().click();
    await expect(dialog).toBeVisible();
    await dialog.getByRole('button', { name: 'Delete Document' }).click();
    const deleteRes = await deletePromise;
    page.off('request', deleteCounter);
    expect(deleteApiHits).toBe(1);
    expect(deleteRes.status()).toBe(200);
    const deleteBody = await deleteRes.json();
    expect(deleteBody.file_deleted).toBe(true);
    expect(deleteBody.cleanup_status).toBe('deleted');

    await expect(dialog).toBeHidden();
    await expect(page.getByText('Stored Documents (0)')).toBeVisible();
    await page.reload();
    await expect(page.getByText('Stored Documents (0)')).toBeVisible();

    const filesAfterDelete = listFilesRecursive(E2E_UPLOAD_DIR);
    expect(filesAfterDelete.length).toBe(filesBeforeDelete.length - 1);

    // Attach one fresh document to keep for cross-user isolation tests below
    const keepUploadPromise = page.waitForResponse(
      (r) => r.url().includes('/documents/upload') && r.request().method() === 'POST'
    );
    await fileInput.setInputFiles({
      name: 'owner_private_invoice.pdf',
      mimeType: 'application/pdf',
      buffer: makeValidPdfBuffer('Owner Private Invoice E2E'),
    });
    const keepRes = await keepUploadPromise;
    expect(keepRes.status()).toBe(201);
    userAPersistentDocId = (await keepRes.json()).id;
    await expect(page.getByText('Stored Documents (1)')).toBeVisible();

    expect(monitors.consoleErrors, `Console errors: ${monitors.consoleErrors.join('; ')}`).toEqual([]);
    expect(monitors.pageErrors, `Page errors: ${monitors.pageErrors.join('; ')}`).toEqual([]);
    expect(monitors.failedRequests, `Failed requests: ${monitors.failedRequests.join('; ')}`).toEqual([]);
  });

  test('Receipt re-scan supersedes File A with File B and removes physical File A', async ({ page }) => {
    const monitors = attachMonitors(page);
    await seedBrowserSession(page, userAAuth);

    await page.goto('/products/new');
    await expect(page.getByText('Step 1: Upload Receipt Image or PDF')).toBeVisible();

    const filesBefore = new Set(listFilesRecursive(E2E_UPLOAD_DIR));

    // Scan File A
    const fileInput = page.locator('input[type="file"]');
    const scanAPromise = page.waitForResponse(
      (r) => r.url().includes('/documents/scan-receipt') && r.request().method() === 'POST'
    );
    await fileInput.setInputFiles({
      name: 'Prodexa_E2E_File_A.pdf',
      mimeType: 'application/pdf',
      buffer: makeValidPdfBuffer('Invoice E2E File A Serial SN-E2E-A'),
    });
    await page.getByRole('button', { name: /Scan & Extract/i }).click();
    const scanARes = await scanAPromise;
    expect(scanARes.status()).toBe(200);
    const docAId = (await scanARes.json()).document.id;
    await expect(page.getByText(`Document #${docAId} attached`)).toBeVisible();

    const filesAfterA = new Set(listFilesRecursive(E2E_UPLOAD_DIR));
    const addedForA = [...filesAfterA].filter((f) => !filesBefore.has(f));
    expect(addedForA.length).toBe(1);
    const pathA = addedForA[0];
    expect(fs.existsSync(pathA)).toBe(true);

    // Re-scan with File B (triggers superseding DELETE for File A)
    const scanBPromise = page.waitForResponse(
      (r) => r.url().includes('/documents/scan-receipt') && r.request().method() === 'POST'
    );
    const deleteAPromise = page.waitForResponse(
      (r) => r.url().includes(`/documents/${docAId}`) && r.request().method() === 'DELETE'
    );
    await fileInput.setInputFiles({
      name: 'Prodexa_E2E_File_B.pdf',
      mimeType: 'application/pdf',
      buffer: makeValidPdfBuffer('Invoice E2E File B Serial SN-E2E-B'),
    });
    await page.getByRole('button', { name: /Scan & Extract/i }).click();

    const [scanBRes, deleteARes] = await Promise.all([scanBPromise, deleteAPromise]);
    expect(scanBRes.status()).toBe(200);
    const docBId = (await scanBRes.json()).document.id;
    expect(deleteARes.status()).toBe(200);
    const deleteABody = await deleteARes.json();
    expect(deleteABody.file_deleted).toBe(true);
    expect(deleteABody.cleanup_status).toBe('deleted');

    await expect(page.getByText(`Document #${docBId} attached`)).toBeVisible();

    // Verify File A physical file is deleted while File B physical file remains
    expect(fs.existsSync(pathA)).toBe(false);
    const filesAfterB = new Set(listFilesRecursive(E2E_UPLOAD_DIR));
    const addedForB = [...filesAfterB].filter((f) => !filesBefore.has(f));
    expect(addedForB.length).toBe(1);
    expect(addedForB[0]).not.toBe(pathA);

    expect(monitors.consoleErrors, `Console errors: ${monitors.consoleErrors.join('; ')}`).toEqual([]);
    expect(monitors.pageErrors, `Page errors: ${monitors.pageErrors.join('; ')}`).toEqual([]);
    expect(monitors.failedRequests, `Failed requests: ${monitors.failedRequests.join('; ')}`).toEqual([]);
  });

  test('Cross-user direct download/delete denied and unauthenticated access redirected', async ({ browser, request }) => {
    // 1. Unauthenticated context redirects protected passport route to /login
    const anonCtx = await browser.newContext();
    const anonPage = await anonCtx.newPage();
    await anonPage.goto(`/products/${userAProductId}/passport`);
    await expect(anonPage).toHaveURL(/\/login$/);
    await anonCtx.close();

    // 2. Separate authenticated User B browser context
    const userBCtx = await browser.newContext();
    const userBPage = await userBCtx.newPage();
    const monitors = attachMonitors(userBPage, { allowStatuses: [403] });
    await seedBrowserSession(userBPage, userBAuth);

    // Direct cross-user navigation to User A's passport must not expose User A's product/docs
    await userBPage.goto(`/products/${userAProductId}/passport`);
    await expect(userBPage.getByText('E2E Test Dishwasher')).toHaveCount(0);
    await expect(userBPage.getByText('owner_private_invoice.pdf')).toHaveCount(0);

    // Direct browser fetch using User B's JWT against User A's document ID must return 403
    const attackStatuses = await userBPage.evaluate(async ({ apiBase, docId }) => {
      const token = localStorage.getItem('prodexa_token');
      const headers = { Authorization: `Bearer ${token}` };
      const dl = await fetch(`${apiBase}/documents/${docId}/download`, { headers });
      const del = await fetch(`${apiBase}/documents/${docId}`, { method: 'DELETE', headers });
      return { download: dl.status, remove: del.status };
    }, { apiBase: API_BASE, docId: userAPersistentDocId });

    expect(attackStatuses.download).toBe(403);
    expect(attackStatuses.remove).toBe(403);
    await userBCtx.close();

    // Confirm User A's document is still intact and downloadable
    const ownerCheck = await request.get(`${API_BASE}/documents/${userAPersistentDocId}/download`, {
      headers: { Authorization: `Bearer ${userAAuth.access_token}` },
    });
    expect(ownerCheck.status()).toBe(200);

    // Only expected 403 console noise from intentional cross-user probe; zero uncaught JS errors
    expect(monitors.pageErrors, `Page errors: ${monitors.pageErrors.join('; ')}`).toEqual([]);
  });

  test('Responsive viewports (desktop, tablet, mobile) render key pages without horizontal overflow', async ({ page }) => {
    const monitors = attachMonitors(page);
    await seedBrowserSession(page, userAAuth);

    const viewports = [
      { name: 'desktop', width: 1280, height: 800 },
      { name: 'tablet', width: 768, height: 1024 },
      { name: 'mobile', width: 390, height: 844 },
    ];
    const routes = [
      '/dashboard',
      '/products',
      '/products/new',
      `/products/${userAProductId}/passport`,
      '/claims',
      '/repair-advisor',
      '/alerts',
    ];

    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      for (const route of routes) {
        await page.goto(route);
        await page.waitForLoadState('networkidle');
        const overflow = await page.evaluate(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
        }));
        expect(
          overflow.scrollWidth,
          `${vp.name} (${vp.width}px) overflow on ${route}: scrollWidth=${overflow.scrollWidth} innerWidth=${overflow.innerWidth}`
        ).toBeLessThanOrEqual(overflow.innerWidth + 1);
      }
    }

    expect(monitors.consoleErrors, `Console errors: ${monitors.consoleErrors.join('; ')}`).toEqual([]);
    expect(monitors.pageErrors, `Page errors: ${monitors.pageErrors.join('; ')}`).toEqual([]);
    expect(monitors.failedRequests, `Failed requests: ${monitors.failedRequests.join('; ')}`).toEqual([]);
  });
});
