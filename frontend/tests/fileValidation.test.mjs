import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_UPLOAD_BYTES,
  MAX_UPLOAD_SIZE_MB,
  validateSelectedUploadFile,
} from '../src/utils/fileValidation.js';

test('accepts supported non-empty receipt images and PDFs within size limit', () => {
  assert.equal(MAX_UPLOAD_SIZE_MB, 10);
  const validFiles = [
    { name: 'invoice.pdf', type: 'application/pdf', size: 24576 },
    { name: 'bill.png', type: 'image/png', size: 102400 },
    { name: 'photo.jpg', type: 'image/jpeg', size: 500000 },
    { name: 'photo2.jpeg', type: 'image/jpeg', size: 500000 },
    { name: 'scan.webp', type: 'image/webp', size: MAX_UPLOAD_BYTES },
  ];
  for (const f of validFiles) {
    assert.deepEqual(validateSelectedUploadFile(f), { valid: true });
  }
});

test('rejects unsupported extensions, spoofed MIME types, empty files, and oversized files', () => {
  assert.equal(validateSelectedUploadFile(null).valid, false);
  assert.equal(validateSelectedUploadFile({ name: 'malware.exe', type: 'application/octet-stream', size: 200 }).valid, false);
  assert.equal(validateSelectedUploadFile({ name: 'xss.svg', type: 'image/svg+xml', size: 200 }).valid, false);
  assert.equal(validateSelectedUploadFile({ name: 'badmime.png', type: 'text/html', size: 200 }).valid, false);
  assert.equal(validateSelectedUploadFile({ name: 'empty.pdf', type: 'application/pdf', size: 0 }).valid, false);
  assert.equal(
    validateSelectedUploadFile({ name: 'huge.pdf', type: 'application/pdf', size: MAX_UPLOAD_BYTES + 1 }).valid,
    false
  );
});
