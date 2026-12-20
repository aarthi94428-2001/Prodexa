import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import {
  FileCheck2,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Sparkles,
  Trash2,
  Send,
  Copy,
  Check,
  Edit3,
  Eye,
  Clock,
  Save,
  ShieldAlert,
} from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import EmptyState from '../components/EmptyState';
import Modal from '../components/Modal';
import { productsApi, claimsApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';

const CLAIM_STATUSES = ['Draft', 'Submitted', 'Under Review', 'Approved', 'Rejected', 'Resolved'];

const PRELIMINARY_DISCLAIMER =
  'Preliminary Assessment Only: This check evaluates recorded dates and attached documents in Prodexa. Final warranty coverage and claim approval are determined solely by the manufacturer, seller, or warranty provider.';

const SAMPLE_DEMO_DISCLAIMER =
  'Sample/Demo Notice: The sample invoice, serial number, and product details on this record are for testing only and do not establish actual purchase or warranty proof. This record cannot be submitted as a genuine manufacturer claim.';

function formatDateTime(val) {
  if (!val) return null;
  try {
    return new Date(val).toLocaleString();
  } catch {
    return String(val);
  }
}

export default function ClaimsPage() {
  const { addToast } = useToast();
  const [products, setProducts] = useState([]);
  const [claims, setClaims] = useState([]);
  const [loading, setLoading] = useState(true);

  const [productId, setProductId] = useState('');
  const [issueSummary, setIssueSummary] = useState('');
  const [issueDescription, setIssueDescription] = useState('');
  const [analyzing, setAnalyzing] = useState(false);
  const [draftResult, setDraftResult] = useState(null);
  const [analyzedContext, setAnalyzedContext] = useState(null);
  const [analysisToken, setAnalysisToken] = useState('');
  const [editableDraft, setEditableDraft] = useState('');
  const [saving, setSaving] = useState(false);

  // Claim detail / edit / history / delete confirmation modal state
  const [selectedClaim, setSelectedClaim] = useState(null);
  const [claimHistory, setClaimHistory] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [editingDraft, setEditingDraft] = useState(false);
  const [editSummary, setEditSummary] = useState('');
  const [editDescription, setEditDescription] = useState('');
  const [editEmailDraft, setEditEmailDraft] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);
  const [copiedEmail, setCopiedEmail] = useState(false);
  const [claimToDelete, setClaimToDelete] = useState(null);
  const [deletingClaim, setDeletingClaim] = useState(false);
  const draftTextareaRef = useRef(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [prods, clms] = await Promise.all([productsApi.list(), claimsApi.list()]);
      setProducts(prods);
      setClaims(clms);
      setProductId((prev) => prev || (prods.length > 0 ? String(prods[0].id) : ''));
      setSelectedClaim((prev) =>
        prev ? clms.find((item) => item.id === prev.id) || null : null
      );
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const runAnalyzeForSelectedProduct = async () => {
    if (!productId) return;
    setAnalyzing(true);
    try {
      const targetProd = products.find((p) => String(p.id) === String(productId));
      const res = await claimsApi.analyze({
        product_id: Number(productId),
        issue_summary: issueSummary,
        issue_description: issueDescription,
      });
      setDraftResult(res);
      setAnalysisToken(res.analysis_token || '');
      setAnalyzedContext({
        productId: String(productId),
        issueSummary: issueSummary.trim(),
        issueDescription: issueDescription.trim(),
        productLabel: targetProd
          ? `${targetProd.brand} ${targetProd.name} (${targetProd.product_uid})`
          : `Product #${productId}`,
      });
      setEditableDraft(res.claim_email_draft);
      addToast(
        res.is_sample_or_demo
          ? 'Sample/demo record detected — eligibility not assessed. Only a demo Draft may be saved.'
          : 'Preliminary eligibility checked & draft prepared.',
        res.is_sample_or_demo ? 'warning' : 'success'
      );
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleAnalyze = async (e) => {
    e.preventDefault();
    await runAnalyzeForSelectedProduct();
  };

  const selectedProduct = products.find((p) => String(p.id) === String(productId)) || null;
  const isSelectedSample = Boolean(selectedProduct?.is_sample_or_demo);
  const isDraftSample = Boolean(draftResult?.is_sample_or_demo || isSelectedSample);

  const hasProductMismatch = Boolean(
    draftResult && analyzedContext && String(productId) !== String(analyzedContext.productId)
  );
  const hasIssueMismatch = Boolean(
    draftResult &&
      analyzedContext &&
      (issueSummary.trim() !== analyzedContext.issueSummary ||
        issueDescription.trim() !== analyzedContext.issueDescription)
  );
  const hasAnalysisMismatch = Boolean(
    draftResult && (!analysisToken || hasProductMismatch || hasIssueMismatch)
  );

  const handleSaveClaim = async (statusValue) => {
    if (!analysisToken || hasAnalysisMismatch) {
      addToast(
        'Analysis context changed or token expired. Please re-evaluate eligibility for the current product and issue before saving.',
        'warning'
      );
      return;
    }
    if (isDraftSample && statusValue !== 'Draft') {
      addToast(
        'Sample or demo products cannot be submitted as genuine manufacturer claims. You may only save a demo Draft.',
        'warning'
      );
      return;
    }
    setSaving(true);
    try {
      await claimsApi.create({
        product_id: Number(productId),
        issue_summary: issueSummary,
        issue_description: issueDescription,
        claim_email_draft: editableDraft,
        analysis_token: analysisToken,
        status: statusValue,
      });
      addToast(`Claim saved as ${statusValue}.`, 'success');
      setIssueSummary('');
      setIssueDescription('');
      setDraftResult(null);
      setAnalyzedContext(null);
      setAnalysisToken('');
      setEditableDraft('');
      loadData();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const fetchClaimHistory = useCallback(
    async (claimId) => {
      setLoadingHistory(true);
      try {
        const rows = await claimsApi.history(claimId);
        setClaimHistory(rows);
      } catch (err) {
        addToast(getErrorMessage(err, 'Unable to load claim status history.'), 'error');
        setClaimHistory([]);
      } finally {
        setLoadingHistory(false);
      }
    },
    [addToast]
  );

  const handleStatusChange = async (claim, nextStatus) => {
    if (claim.is_sample_or_demo && nextStatus !== 'Draft') {
      addToast(
        'Sample/demo claims must remain in Draft status and cannot be submitted as genuine manufacturer claims.',
        'warning'
      );
      return;
    }
    try {
      const updated = await claimsApi.update(claim.id, { status: nextStatus });
      addToast(`Claim status updated to ${nextStatus}.`, 'success');
      if (selectedClaim?.id === claim.id) {
        setSelectedClaim(updated);
        if (updated.status !== 'Draft') {
          setEditingDraft(false);
        }
        fetchClaimHistory(claim.id);
      }
      loadData();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const confirmDeleteClaim = async () => {
    if (!claimToDelete) return;
    setDeletingClaim(true);
    try {
      await claimsApi.remove(claimToDelete.id);
      addToast(`Claim ${claimToDelete.claim_number} deleted.`, 'success');
      if (selectedClaim?.id === claimToDelete.id) {
        setSelectedClaim(null);
        setClaimHistory([]);
        setEditingDraft(false);
      }
      setClaimToDelete(null);
      loadData();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setDeletingClaim(false);
    }
  };

  const openClaimModal = (claim) => {
    setSelectedClaim(claim);
    setClaimHistory([]);
    setEditingDraft(false);
    setEditSummary(claim.issue_summary || '');
    setEditDescription(claim.issue_description || '');
    setEditEmailDraft(claim.claim_email_draft || '');
    setCopiedEmail(false);
    fetchClaimHistory(claim.id);
  };

  const closeClaimModal = () => {
    if (savingEdit) return;
    setSelectedClaim(null);
    setClaimHistory([]);
    setEditingDraft(false);
    setCopiedEmail(false);
  };

  const startEditingDraft = () => {
    if (!selectedClaim || selectedClaim.status !== 'Draft') return;
    setEditSummary(selectedClaim.issue_summary || '');
    setEditDescription(selectedClaim.issue_description || '');
    setEditEmailDraft(selectedClaim.claim_email_draft || '');
    setEditingDraft(true);
  };

  const handleSaveDraftEdit = async (e) => {
    e.preventDefault();
    if (!selectedClaim || selectedClaim.status !== 'Draft') return;

    const cleanSummary = editSummary.trim();
    const cleanDescription = editDescription.trim();
    if (cleanSummary.length < 3) {
      addToast('Issue summary must be at least 3 characters.', 'warning');
      return;
    }
    if (cleanDescription.length < 10) {
      addToast('Issue description must be at least 10 characters.', 'warning');
      return;
    }

    setSavingEdit(true);
    try {
      const updated = await claimsApi.update(selectedClaim.id, {
        issue_summary: cleanSummary,
        issue_description: cleanDescription,
        claim_email_draft: editEmailDraft,
      });
      setSelectedClaim(updated);
      setEditEmailDraft(updated.claim_email_draft || '');
      setEditingDraft(false);
      addToast('Draft claim updated (status remains Draft).', 'success');
      loadData();
    } catch (err) {
      addToast(getErrorMessage(err, 'Failed to save draft changes.'), 'error');
    } finally {
      setSavingEdit(false);
    }
  };

  const handleCopyEmailDraft = async () => {
    const text = editingDraft ? editEmailDraft : selectedClaim?.claim_email_draft || '';
    if (!text) {
      addToast('No email draft content available to copy.', 'warning');
      return;
    }

    let copied = false;
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch {
        copied = false;
      }
    }

    if (!copied) {
      try {
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.setAttribute('readonly', '');
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        copied = document.execCommand('copy');
        document.body.removeChild(textarea);
      } catch {
        copied = false;
      }
    }

    if (copied) {
      setCopiedEmail(true);
      setTimeout(() => setCopiedEmail(false), 2500);
      addToast('Claim email draft copied to clipboard.', 'success');
    } else {
      draftTextareaRef.current?.focus();
      draftTextareaRef.current?.select();
      addToast(
        'Automatic clipboard copy is unavailable here. The email draft text has been selected for manual copying.',
        'warning'
      );
    }
  };

  return (
    <DashboardLayout
      title="Warranty Claim Assistant"
      subtitle="Preliminary warranty date evaluation, document readiness checklist, and claim tracking"
    >
      {loading ? (
        <LoadingSpinner label="Loading warranty claim assistant..." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left: Claim Builder */}
          <div className="lg:col-span-7 space-y-6">
            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2 mb-4">
                <Sparkles className="w-4 h-4 text-brand-600" />
                Evaluate Issue & Draft Claim
              </h2>

              {products.length === 0 ? (
                <p className="text-sm text-slate-500">
                  Register at least one product before starting a warranty claim.
                </p>
              ) : (
                <form onSubmit={handleAnalyze} className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Select Product
                    </label>
                    <select
                      value={productId}
                      onChange={(e) => {
                        setProductId(e.target.value);
                        setAnalysisToken('');
                      }}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 text-sm bg-white"
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.brand} {p.name} ({p.product_uid}) — Warranty: {p.warranty?.status || 'Unknown'}
                          {p.is_sample_or_demo ? ' [Sample/Demo]' : ''}
                        </option>
                      ))}
                    </select>
                    {isSelectedSample && (
                      <div className="mt-2.5 p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-950 flex items-start gap-2">
                        <ShieldAlert className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                        <div>
                          <p className="font-bold">Sample / Demo Product Selected (Testing Only)</p>
                          <p className="mt-0.5">
                            Sample invoice and product details do not establish genuine purchase or warranty proof. You can generate and save a clearly labelled demo Draft, but manufacturer submission is disabled.
                          </p>
                        </div>
                      </div>
                    )}
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Issue Summary *
                    </label>
                    <input
                      type="text"
                      required
                      minLength={3}
                      value={issueSummary}
                      onChange={(e) => {
                        setIssueSummary(e.target.value);
                        setAnalysisToken('');
                      }}
                      placeholder="e.g. Display flicker or battery not charging"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 text-sm"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Detailed Issue Description *
                    </label>
                    <textarea
                      required
                      minLength={10}
                      rows={3}
                      value={issueDescription}
                      onChange={(e) => {
                        setIssueDescription(e.target.value);
                        setAnalysisToken('');
                      }}
                      placeholder="Describe symptoms, when it started, and troubleshooting already tried..."
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 text-sm"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={analyzing}
                    className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-iris-600 text-white text-sm font-semibold hover:opacity-95 disabled:opacity-60"
                  >
                    {analyzing ? 'Evaluating Coverage...' : 'Check Preliminary Eligibility & Draft Email'}
                  </button>
                </form>
              )}
            </div>

            {draftResult && (
              <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card space-y-4 animate-fade-up">
                {hasAnalysisMismatch && (
                  <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-900 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                      <div>
                        <p className="font-bold">
                          {hasProductMismatch ? 'Product Selection Changed' : 'Claim Inputs Changed'}
                        </p>
                        <p className="mt-0.5">
                          This draft was generated for <strong>{analyzedContext?.productLabel}</strong>. Re-evaluate eligibility for the current product and issue details before saving.
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={analyzing}
                      onClick={runAnalyzeForSelectedProduct}
                      className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold hover:bg-rose-700 shrink-0"
                    >
                      {analyzing ? 'Re-evaluating...' : 'Re-evaluate'}
                    </button>
                  </div>
                )}

                {draftResult.is_sample_or_demo ? (
                  <div className="p-4 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-950 flex items-start gap-2.5">
                    <ShieldAlert className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <p className="font-bold">{draftResult.preliminary_eligibility}</p>
                      <p>{draftResult.eligibility_reason}</p>
                      {draftResult.sample_or_demo_reason && (
                        <p className="text-[11px] font-medium text-indigo-800">
                          Detection reason: {draftResult.sample_or_demo_reason}
                        </p>
                      )}
                      <p className="text-[11px] opacity-85">{draftResult.disclaimer}</p>
                    </div>
                  </div>
                ) : (
                  <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                    <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                    <div>
                      <p className="font-bold">{draftResult.preliminary_eligibility}</p>
                      <p className="mt-0.5">{draftResult.eligibility_reason}</p>
                      <p className="mt-1 text-[11px] opacity-85">{draftResult.disclaimer}</p>
                    </div>
                  </div>
                )}

                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                    Document Readiness Checklist
                  </h3>
                  <div className="space-y-2">
                    {draftResult.document_checklist.map((item, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-xs"
                      >
                        <div className="flex items-center gap-2">
                          {item.present ? (
                            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                          ) : (
                            <XCircle className="w-4 h-4 text-rose-500 shrink-0" />
                          )}
                          <div>
                            <p className="font-semibold text-navy-900">{item.item}</p>
                            <p className="text-slate-500">{item.detail}</p>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold uppercase tracking-wider text-slate-500 mb-1.5">
                    Editable Claim Email Draft
                  </label>
                  <textarea
                    rows={10}
                    value={editableDraft}
                    onChange={(e) => setEditableDraft(e.target.value)}
                    className="w-full p-3.5 rounded-xl border border-slate-300 font-mono text-xs text-slate-800"
                  />
                  {isDraftSample && (
                    <p className="mt-1 text-[11px] text-indigo-700">
                      Demo Drafts automatically retain the{' '}
                      <span className="font-mono font-semibold">TESTING ONLY – NOT FOR MANUFACTURER SUBMISSION</span>{' '}
                      label when saved.
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap gap-3 justify-end">
                  <button
                    type="button"
                    disabled={saving || !analysisToken || hasAnalysisMismatch}
                    onClick={() => handleSaveClaim('Draft')}
                    className="px-4 py-2.5 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    {isDraftSample ? 'Save Demo Draft (Testing Only)' : 'Save as Draft'}
                  </button>
                  <button
                    type="button"
                    disabled={saving || !analysisToken || hasAnalysisMismatch || isDraftSample}
                    title={
                      isDraftSample
                        ? 'Disabled for sample/demo records: cannot be submitted as a genuine manufacturer claim.'
                        : undefined
                    }
                    onClick={() => handleSaveClaim('Submitted')}
                    className="px-5 py-2.5 rounded-xl bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800 disabled:opacity-50 flex items-center gap-1.5"
                  >
                    <Send className="w-3.5 h-3.5" />
                    Log as Submitted Claim
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Right: Claim Tracker */}
          <div className="lg:col-span-5">
            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <h2 className="text-base font-display font-bold text-navy-900 mb-4 flex items-center gap-2">
                <FileCheck2 className="w-4 h-4 text-brand-600" />
                Tracked Warranty Claims ({claims.length})
              </h2>

              {claims.length === 0 ? (
                <EmptyState
                  icon={FileCheck2}
                  title="No claims tracked"
                  description="Analyze an issue on the left to save a claim draft and monitor its lifecycle."
                />
              ) : (
                <div className="space-y-4">
                  {claims.map((c) => (
                    <div
                      key={c.id}
                      role="button"
                      tabIndex={0}
                      onClick={() => openClaimModal(c)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          openClaimModal(c);
                        }
                      }}
                      className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 hover:bg-white hover:border-brand-300 hover:shadow-sm transition cursor-pointer space-y-2.5 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-mono text-[11px] text-slate-500">
                              {c.claim_number}
                            </span>
                            {c.is_sample_or_demo && (
                              <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 text-[10px] font-semibold">
                                Demo Draft • Testing Only
                              </span>
                            )}
                          </div>
                          <h3 className="text-sm font-bold text-navy-900">{c.issue_summary}</h3>
                          <p className="text-xs text-slate-500">
                            {c.product_name} {c.product_uid ? `• ${c.product_uid}` : ''}
                          </p>
                        </div>
                        <StatusBadge status={c.status} />
                      </div>

                      <p className="text-xs text-slate-600">
                        {c.is_sample_or_demo
                          ? 'Sample/Demo Record – Eligibility Not Assessed'
                          : c.preliminary_eligibility}
                      </p>

                      {c.admin_notes && (
                        <p className="text-xs p-2 rounded bg-indigo-50 text-indigo-900 border border-indigo-100">
                          <strong>Moderator Note:</strong> {c.admin_notes}
                        </p>
                      )}

                      <div
                        className="flex items-center justify-between gap-2 pt-2 border-t border-slate-200/70"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center gap-2">
                          <select
                            value={c.status}
                            onChange={(e) => handleStatusChange(c, e.target.value)}
                            aria-label={`Update status for ${c.claim_number}`}
                            className="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white font-medium"
                          >
                            {CLAIM_STATUSES.map((st) => (
                              <option
                                key={st}
                                value={st}
                                disabled={Boolean(c.is_sample_or_demo && st !== 'Draft')}
                              >
                                {st}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            onClick={() => openClaimModal(c)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-medium text-brand-700 hover:bg-brand-50"
                          >
                            <Eye className="w-3.5 h-3.5" />
                            View Details
                          </button>
                        </div>
                        <button
                          type="button"
                          onClick={() => setClaimToDelete(c)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                          title="Delete claim"
                          aria-label={`Delete ${c.claim_number}`}
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Interactive Claim Detail & Draft Editor Modal */}
      <Modal
        open={Boolean(selectedClaim)}
        onClose={closeClaimModal}
        title={selectedClaim ? `${selectedClaim.claim_number} — Claim Details` : 'Claim Details'}
        maxWidth="max-w-3xl"
      >
        {selectedClaim && (
          <div className="space-y-5">
            {/* Header Summary */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-100">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs px-2.5 py-0.5 rounded-full bg-slate-100 text-navy-900 font-semibold">
                    {selectedClaim.claim_number}
                  </span>
                  <StatusBadge status={selectedClaim.status} />
                  {selectedClaim.is_sample_or_demo && (
                    <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-indigo-100 text-indigo-800 font-semibold">
                      Demo Draft • Testing Only
                    </span>
                  )}
                </div>
                <p className="mt-2 text-sm font-semibold text-navy-900">
                  {selectedClaim.product_name}{' '}
                  {selectedClaim.product_uid && (
                    <span className="font-mono text-xs text-slate-500">
                      ({selectedClaim.product_uid})
                    </span>
                  )}
                </p>
                {selectedClaim.product_id && (
                  <Link
                    to={`/products/${selectedClaim.product_id}/passport`}
                    className="text-xs font-medium text-brand-600 hover:underline"
                  >
                    Open Product Passport →
                  </Link>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {selectedClaim.status === 'Draft' && !editingDraft && (
                  <button
                    type="button"
                    onClick={startEditingDraft}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-brand-200 bg-brand-50 text-brand-700 text-xs font-semibold hover:bg-brand-100 transition"
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                    Edit Draft
                  </button>
                )}
                <button
                  type="button"
                  onClick={handleCopyEmailDraft}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800 transition"
                >
                  {copiedEmail ? (
                    <Check className="w-3.5 h-3.5 text-emerald-300" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  {copiedEmail ? 'Copied!' : 'Copy Email Draft'}
                </button>
              </div>
            </div>

            {/* Timestamps */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                <p className="text-slate-400 flex items-center gap-1">
                  <Clock className="w-3 h-3" /> Created
                </p>
                <p className="font-medium text-navy-900 mt-1">
                  {formatDateTime(selectedClaim.created_at) || '—'}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                <p className="text-slate-400">Last Updated</p>
                <p className="font-medium text-navy-900 mt-1">
                  {formatDateTime(selectedClaim.updated_at) || '—'}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                <p className="text-slate-400">Submitted</p>
                <p className="font-medium text-navy-900 mt-1">
                  {formatDateTime(selectedClaim.submitted_at) || 'Not submitted'}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                <p className="text-slate-400">Resolved</p>
                <p className="font-medium text-navy-900 mt-1">
                  {formatDateTime(selectedClaim.resolved_at) || 'Pending'}
                </p>
              </div>
            </div>

            {/* Preliminary Eligibility & Disclaimer */}
            {selectedClaim.is_sample_or_demo ? (
              <div className="p-4 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-950 flex items-start gap-2.5">
                <ShieldAlert className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="font-bold">Sample/Demo Record – Eligibility Not Assessed</p>
                  <p>
                    {selectedClaim.sample_or_demo_reason ||
                      'This claim references a sample or demo product record and is restricted to Draft status for testing only.'}
                  </p>
                  <p className="text-[11px] opacity-85">{SAMPLE_DEMO_DISCLAIMER}</p>
                </div>
              </div>
            ) : (
              <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2.5">
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="font-bold">{selectedClaim.preliminary_eligibility}</p>
                  {selectedClaim.eligibility_reason && <p>{selectedClaim.eligibility_reason}</p>}
                  <p className="text-[11px] opacity-85">{PRELIMINARY_DISCLAIMER}</p>
                </div>
              </div>
            )}

            {selectedClaim.admin_notes && (
              <div className="p-3.5 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-900">
                <p className="font-semibold">Moderator Note</p>
                <p className="mt-0.5">{selectedClaim.admin_notes}</p>
              </div>
            )}

            {/* Issue & Email Draft (Read-only View vs Draft Editor) */}
            {editingDraft ? (
              <form onSubmit={handleSaveDraftEdit} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Issue Summary *
                  </label>
                  <input
                    type="text"
                    required
                    minLength={3}
                    maxLength={255}
                    value={editSummary}
                    onChange={(e) => setEditSummary(e.target.value)}
                    className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Full Issue Description *
                  </label>
                  <textarea
                    required
                    minLength={10}
                    rows={3}
                    value={editDescription}
                    onChange={(e) => setEditDescription(e.target.value)}
                    className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Editable Claim Email Draft
                  </label>
                  <textarea
                    ref={draftTextareaRef}
                    rows={9}
                    value={editEmailDraft}
                    onChange={(e) => setEditEmailDraft(e.target.value)}
                    className="w-full p-3.5 rounded-xl border border-slate-300 font-mono text-xs text-slate-800"
                  />
                  {selectedClaim.is_sample_or_demo && (
                    <p className="mt-1 text-[11px] text-indigo-700">
                      Saving keeps the{' '}
                      <span className="font-mono font-semibold">TESTING ONLY – NOT FOR MANUFACTURER SUBMISSION</span>{' '}
                      label in the draft email.
                    </p>
                  )}
                </div>

                <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-slate-100">
                  <button
                    type="button"
                    disabled={savingEdit}
                    onClick={() => setEditingDraft(false)}
                    className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={savingEdit}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-600 text-white text-xs font-semibold hover:bg-brand-700 disabled:opacity-60"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {savingEdit ? 'Saving Draft...' : 'Save Draft Changes'}
                  </button>
                </div>
              </form>
            ) : (
              <div className="space-y-4">
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      Issue Summary
                    </p>
                    <p className="text-sm font-semibold text-navy-900 mt-0.5">
                      {selectedClaim.issue_summary}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      Full Issue Description
                    </p>
                    <p className="text-xs text-slate-700 mt-0.5 whitespace-pre-wrap">
                      {selectedClaim.issue_description}
                    </p>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold uppercase tracking-wider text-slate-500 mb-1.5">
                    Saved Claim Email Draft
                  </label>
                  <textarea
                    ref={draftTextareaRef}
                    readOnly
                    rows={9}
                    value={selectedClaim.claim_email_draft || ''}
                    onClick={(e) => e.target.select()}
                    className="w-full p-3.5 rounded-xl border border-slate-200 bg-slate-50 font-mono text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                  />
                </div>
              </div>
            )}

            {/* Complete Document Readiness Checklist */}
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                Document Readiness Checklist
              </h4>
              {Array.isArray(selectedClaim.document_checklist) &&
              selectedClaim.document_checklist.length > 0 ? (
                <div className="space-y-2">
                  {selectedClaim.document_checklist.map((item, idx) => (
                    <div
                      key={idx}
                      className="flex items-start gap-2.5 p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-xs"
                    >
                      {item.present ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                      ) : (
                        <XCircle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" />
                      )}
                      <div>
                        <p className="font-semibold text-navy-900">{item.item}</p>
                        <p className="text-slate-500">{item.detail}</p>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500">No checklist items recorded for this claim.</p>
              )}
            </div>

            {/* Chronological Claim Status History Timeline */}
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                Claim Status History
              </h4>
              {loadingHistory ? (
                <LoadingSpinner label="Loading status timeline..." size="sm" />
              ) : claimHistory.length > 0 ? (
                <div className="space-y-3 pl-2">
                  {claimHistory.map((h) => (
                    <div key={h.id} className="relative pl-5 pb-3 border-l-2 border-slate-200 last:pb-0 text-xs">
                      <span className="w-2.5 h-2.5 rounded-full bg-brand-500 absolute -left-[6px] top-1" />
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-navy-900">
                          {h.previous_status
                            ? `${h.previous_status} → ${h.new_status}`
                            : `Created (${h.new_status})`}
                        </span>
                        <span className="text-[11px] text-slate-400">
                          {formatDateTime(h.created_at)}
                        </span>
                      </div>
                      {h.changed_by_name && (
                        <p className="text-[11px] text-slate-500 mt-0.5">
                          Updated by {h.changed_by_name}
                        </p>
                      )}
                      {h.notes && <p className="text-slate-600 mt-0.5">{h.notes}</p>}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="relative pl-5 border-l-2 border-slate-200 text-xs">
                  <span className="w-2.5 h-2.5 rounded-full bg-slate-400 absolute -left-[6px] top-1" />
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-navy-900">
                      Initial Status ({selectedClaim.status})
                    </span>
                    <span className="text-[11px] text-slate-400">
                      {formatDateTime(selectedClaim.created_at)}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-500 mt-0.5">
                    Claim recorded prior to transition-history tracking. Future status updates will appear here.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>

      {/* Delete Confirmation Modal */}
      <Modal
        open={Boolean(claimToDelete)}
        onClose={() => !deletingClaim && setClaimToDelete(null)}
        title="Confirm Claim Deletion"
        maxWidth="max-w-md"
      >
        {claimToDelete && (
          <div className="space-y-4">
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-900">
              <p className="font-semibold">
                Delete warranty claim <span className="font-mono">{claimToDelete.claim_number}</span>?
              </p>
              <p className="mt-1">
                {claimToDelete.issue_summary} ({claimToDelete.product_name})
              </p>
              <p className="mt-1.5 text-[11px] opacity-85">
                This action permanently removes the claim record and recalculates the product health score.
              </p>
            </div>
            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                disabled={deletingClaim}
                onClick={() => setClaimToDelete(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingClaim}
                onClick={confirmDeleteClaim}
                className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 disabled:opacity-60"
              >
                {deletingClaim ? 'Deleting...' : 'Delete Claim'}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </DashboardLayout>
  );
}
