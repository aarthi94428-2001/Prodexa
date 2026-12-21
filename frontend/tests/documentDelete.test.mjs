import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { executeDocumentDelete } from '../src/utils/documentDelete.js';

test('PassportPage wires confirmation modal with filename, Cancel, and Delete Document actions', () => {
  const source = fs.readFileSync(new URL('../src/pages/PassportPage.jsx', import.meta.url), 'utf8');
  assert.match(source, /setDeleteDocTarget\(doc\)/);
  assert.match(source, /title="Delete Document"/);
  assert.match(source, /cannot be undone/i);
  assert.match(source, />\s*Cancel\s*</);
  assert.match(source, /'Delete Document'/);
  assert.match(source, /deleteDocTarget\.original_filename/);
});

test('Cancel or missing target does not call delete API', async () => {
  let called = 0;
  const res = await executeDocumentDelete({
    targetDoc: null,
    isDeleting: false,
    removeFn: async () => {
      called += 1;
    },
  });
  assert.deepEqual(res, { executed: false, ok: false });
  assert.equal(called, 0);
});

test('Confirm calls delete API once and ignores duplicate submissions while deleting', async () => {
  let called = 0;
  let refreshed = 0;
  let toastArgs = null;

  const duplicate = await executeDocumentDelete({
    targetDoc: { id: 42, original_filename: 'invoice.pdf' },
    isDeleting: true,
    removeFn: async () => {
      called += 1;
    },
  });
  assert.equal(duplicate.executed, false);
  assert.equal(called, 0);

  const ok = await executeDocumentDelete({
    targetDoc: { id: 42, original_filename: 'invoice.pdf' },
    isDeleting: false,
    removeFn: async (id) => {
      called += 1;
      assert.equal(id, 42);
      return { message: 'Document deleted.', file_deleted: true, cleanup_status: 'deleted' };
    },
    refreshFn: async () => {
      refreshed += 1;
    },
    onSuccess: (msg, tone) => {
      toastArgs = { msg, tone };
    },
  });
  assert.equal(ok.executed, true);
  assert.equal(ok.ok, true);
  assert.equal(called, 1);
  assert.equal(refreshed, 1);
  assert.equal(toastArgs.tone, 'success');
});

test('Failed deletion reports error and does not refresh/falsely remove document', async () => {
  let refreshed = 0;
  let capturedError = null;
  let finished = false;
  let successCalled = false;

  const res = await executeDocumentDelete({
    targetDoc: { id: 99, original_filename: 'locked.pdf' },
    isDeleting: false,
    removeFn: async () => {
      throw new Error('Server error 500');
    },
    refreshFn: async () => {
      refreshed += 1;
    },
    onSuccess: () => {
      successCalled = true;
    },
    onError: (err) => {
      capturedError = err;
    },
    onFinish: () => {
      finished = true;
    },
  });

  assert.equal(res.executed, true);
  assert.equal(res.ok, false);
  assert.equal(refreshed, 0);
  assert.equal(successCalled, false);
  assert.equal(capturedError.message, 'Server error 500');
  assert.equal(finished, true);
});
