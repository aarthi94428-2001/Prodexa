/**
 * Reusable guarded document deletion helper used by PassportPage and unit tests.
 * Prevents duplicate requests, refreshes only on success, and reports cleanup warnings or errors clearly.
 */
export async function executeDocumentDelete({
  targetDoc,
  isDeleting,
  removeFn,
  refreshFn,
  onStart,
  onSuccess,
  onError,
  onFinish,
}) {
  if (!targetDoc || isDeleting) {
    return { executed: false, ok: false };
  }

  onStart?.();
  try {
    const res = await removeFn(targetDoc.id);
    if (refreshFn) {
      await refreshFn();
    }
    const isCleanupWarning = res && res.cleanup_status === 'failed';
    onSuccess?.(
      isCleanupWarning
        ? res.message || 'Document record deleted, but physical file cleanup failed.'
        : 'Document deleted successfully.',
      isCleanupWarning ? 'warning' : 'success',
      res
    );
    return { executed: true, ok: true, response: res };
  } catch (err) {
    onError?.(err);
    return { executed: true, ok: false, error: err };
  } finally {
    onFinish?.();
  }
}
