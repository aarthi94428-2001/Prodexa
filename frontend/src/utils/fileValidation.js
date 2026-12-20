export const MAX_UPLOAD_SIZE_MB = 10;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024;

export const ALLOWED_UPLOAD_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.pdf'];
export const ALLOWED_UPLOAD_MIME_TYPES = [
  'image/png',
  'image/jpeg',
  'image/jpg',
  'image/webp',
  'application/pdf',
];

export const UPLOAD_ACCEPT_ATTR = '.png,.jpg,.jpeg,.webp,.pdf,image/png,image/jpeg,image/webp,application/pdf';

/**
 * Validate a browser File-like object consistently with backend limits before uploading.
 * Returns { valid: true } or { valid: false, error: string }.
 */
export function validateSelectedUploadFile(file) {
  if (!file) {
    return { valid: false, error: 'Please select a receipt image or PDF first.' };
  }

  const name = String(file.name || '').trim();
  const dotIdx = name.lastIndexOf('.');
  const ext = dotIdx >= 0 ? name.slice(dotIdx).toLowerCase() : '';

  if (!ALLOWED_UPLOAD_EXTENSIONS.includes(ext)) {
    return {
      valid: false,
      error: 'Unsupported file format. Please choose a PNG, JPG, JPEG, WEBP, or PDF file.',
    };
  }

  const mime = String(file.type || '').split(';')[0].trim().toLowerCase();
  if (mime && mime !== 'application/octet-stream' && !ALLOWED_UPLOAD_MIME_TYPES.includes(mime)) {
    return {
      valid: false,
      error: 'Unsupported file content type. Please choose a genuine PNG, JPG, WEBP, or PDF file.',
    };
  }

  const size = Number(file.size ?? 0);
  if (!Number.isFinite(size) || size <= 0) {
    return {
      valid: false,
      error: 'Selected file is empty (0 bytes). Please choose a valid document.',
    };
  }

  if (size > MAX_UPLOAD_BYTES) {
    return {
      valid: false,
      error: `File exceeds the ${MAX_UPLOAD_SIZE_MB} MB upload limit. Please select a smaller file.`,
    };
  }

  return { valid: true };
}
