import React, { useEffect, useState, useCallback, useRef } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  Fingerprint,
  CheckCircle2,
  Clock,
  Share2,
  Copy,
  Check,
  ExternalLink,
  FileText,
  Download,
  Wrench,
  Sparkles,
  ArrowRightLeft,
  Upload,
  Trash2,
  ShieldCheck,
  AlertCircle,
} from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import Modal from '../components/Modal';
import {
  productsApi,
  passportApi,
  documentsApi,
  repairsApi,
  maintenanceApi,
  getErrorMessage,
} from '../services/api';
import { useToast } from '../hooks/useToast';
import { formatCurrency } from '../utils/currency';
import { executeDocumentDelete } from '../utils/documentDelete';
import { UPLOAD_ACCEPT_ATTR, validateSelectedUploadFile } from '../utils/fileValidation';

export default function PassportPage() {
  const { id } = useParams();
  const { addToast } = useToast();

  const [detail, setDetail] = useState(null);
  const [passport, setPassport] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [repairs, setRepairs] = useState([]);
  const [maintenance, setMaintenance] = useState([]);
  const [loading, setLoading] = useState(true);

  const [repairModal, setRepairModal] = useState(false);
  const [maintModal, setMaintModal] = useState(false);
  const [transferModal, setTransferModal] = useState(false);
  const [cancelTransferTarget, setCancelTransferTarget] = useState(null);
  const [cancellingTransfer, setCancellingTransfer] = useState(false);
  const [deleteDocTarget, setDeleteDocTarget] = useState(null);
  const [deletingDoc, setDeletingDoc] = useState(false);
  const [uploadingDoc, setUploadingDoc] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const [showShareFallback, setShowShareFallback] = useState(false);
  const shareInputRef = useRef(null);

  const [repairForm, setRepairForm] = useState({
    issue_description: '',
    repair_action: '',
    repair_date: new Date().toISOString().slice(0, 10),
    service_provider: '',
    cost: '0',
    covered_by_warranty: false,
    severity: 'Moderate',
    outcome: 'Resolved',
  });

  const [maintForm, setMaintForm] = useState({
    title: '',
    maintenance_type: 'Routine',
    performed_at: new Date().toISOString().slice(0, 10),
    provider: '',
    cost: '',
    notes: '',
  });

  const [transferForm, setTransferForm] = useState({
    to_owner_name: '',
    to_owner_email: '',
    transfer_notes: '',
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setDetail(null);
    setPassport(null);
    try {
      const [d, p, docs, reps, maints] = await Promise.all([
        productsApi.get(id),
        passportApi.get(id),
        documentsApi.listForProduct(id),
        repairsApi.list(id),
        maintenanceApi.list(id),
      ]);
      setDetail(d);
      setPassport(p);
      setDocuments(docs);
      setRepairs(reps);
      setMaintenance(maints);
    } catch (err) {
      addToast(getErrorMessage(err, 'Unable to load Digital Product Passport.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [id, addToast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleToggleShare = async () => {
    try {
      const next = !detail.share_enabled;
      const res = await passportApi.toggleShare(id, next);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              share_enabled: res.share_enabled,
              share_token: res.share_token,
            }
          : prev
      );
      if (!res.share_enabled) {
        setShowShareFallback(false);
        setCopiedLink(false);
      }
      addToast(
        res.share_enabled
          ? 'Public passport sharing enabled (private invoice data stays hidden).'
          : 'Public passport sharing disabled.',
        'success'
      );
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const shareToken = detail?.share_token || passport?.product?.share_token || '';
  const publicShareUrl =
    detail?.share_enabled && shareToken
      ? `${window.location.origin}/passport/${shareToken}`
      : '';

  const copyShareUrl = async () => {
    if (!publicShareUrl) {
      addToast('Public share link is unavailable. Please toggle sharing off and on again.', 'error');
      return;
    }

    setShowShareFallback(true);
    let copied = false;

    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(publicShareUrl);
        copied = true;
      } catch {
        copied = false;
      }
    }

    if (!copied) {
      try {
        const textarea = document.createElement('textarea');
        textarea.value = publicShareUrl;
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
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 2500);
      addToast('Public passport URL copied to clipboard.', 'success');
    } else {
      setTimeout(() => {
        shareInputRef.current?.focus();
        shareInputRef.current?.select();
      }, 0);
      addToast(
        'Clipboard access is blocked in this browser context. Select and copy the link shown below.',
        'warning'
      );
    }
  };

  const handleDocUpload = async (e) => {
    const inputEl = e.target;
    const file = inputEl.files?.[0];
    if (!file) return;
    const check = validateSelectedUploadFile(file);
    if (!check.valid) {
      inputEl.value = '';
      addToast(check.error, 'error');
      return;
    }
    setUploadingDoc(true);
    try {
      await documentsApi.upload(id, 'receipt', file);
      addToast('Document uploaded securely.', 'success');
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      inputEl.value = '';
      setUploadingDoc(false);
    }
  };

  const handleDownloadDoc = async (doc) => {
    try {
      const blob = await documentsApi.downloadBlob(doc.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = doc.original_filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      addToast(getErrorMessage(err, 'Download failed.'), 'error');
    }
  };

  const handleConfirmDeleteDoc = async () => {
    await executeDocumentDelete({
      targetDoc: deleteDocTarget,
      isDeleting: deletingDoc,
      removeFn: (docId) => documentsApi.remove(docId),
      refreshFn: () => loadAll(),
      onStart: () => setDeletingDoc(true),
      onSuccess: (message, tone) => {
        setDeleteDocTarget(null);
        addToast(message, tone);
      },
      onError: (err) => {
        addToast(getErrorMessage(err, 'Failed to delete document. Please try again.'), 'error');
      },
      onFinish: () => setDeletingDoc(false),
    });
  };

  const handleCreateRepair = async (e) => {
    e.preventDefault();
    try {
      await repairsApi.create(id, {
        ...repairForm,
        cost: Number(repairForm.cost || 0),
      });
      addToast('Repair record added and Health Score updated.', 'success');
      setRepairModal(false);
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const handleCreateMaint = async (e) => {
    e.preventDefault();
    try {
      await maintenanceApi.create(id, {
        ...maintForm,
        cost: maintForm.cost !== '' ? Number(maintForm.cost) : null,
      });
      addToast('Maintenance log added and Health Score updated.', 'success');
      setMaintModal(false);
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const handleTransfer = async (e) => {
    e.preventDefault();
    try {
      await passportApi.transfer(id, {
        to_owner_name: transferForm.to_owner_name.trim() || null,
        to_owner_email: transferForm.to_owner_email.trim(),
        transfer_notes: transferForm.transfer_notes.trim() || null,
      });
      addToast('Transfer request sent (Pending recipient acceptance).', 'success');
      setTransferModal(false);
      setTransferForm({ to_owner_name: '', to_owner_email: '', transfer_notes: '' });
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const handleConfirmCancelTransfer = async () => {
    if (!cancelTransferTarget) return;
    setCancellingTransfer(true);
    try {
      await passportApi.cancelTransfer(cancelTransferTarget.id);
      addToast('Pending ownership transfer cancelled.', 'info');
      setCancelTransferTarget(null);
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setCancellingTransfer(false);
    }
  };

  if (loading) {
    return (
      <DashboardLayout title="Digital Product Passport">
        <LoadingSpinner label="Loading passport timeline..." />
      </DashboardLayout>
    );
  }

  if (!detail || !passport) {
    return (
      <DashboardLayout title="Digital Product Passport">
        <div className="p-6 bg-white rounded-2xl border border-slate-200 text-center">
          <p className="text-sm text-slate-600">Product passport not found.</p>
          <Link to="/products" className="text-sm font-semibold text-brand-600 mt-2 inline-block">
            Back to My Products
          </Link>
        </div>
      </DashboardLayout>
    );
  }

  const canonicalUid = passport?.product?.product_uid || detail.product_uid;
  const transfers = passport?.transfers || [];
  const pendingTransfer = transfers.find((t) => t.status === 'Pending') || null;

  return (
    <DashboardLayout
      title={`${detail.brand} ${detail.name}`}
      subtitle={`Digital Product Passport • ${canonicalUid}`}
    >
      {/* Top Passport Hero Card */}
      <div className="bg-gradient-to-br from-navy-900 via-navy-800 to-brand-900 text-white rounded-2xl p-6 shadow-elevated mb-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/10 text-brand-200 font-mono text-xs">
                <Fingerprint className="w-3.5 h-3.5" />
                {canonicalUid}
              </span>
              <StatusBadge status={detail.warranty?.status || 'Unknown'} />
              <StatusBadge status={detail.health_grade} />
            </div>
            <h2 className="mt-3 text-2xl font-display font-bold">
              {detail.brand} {detail.name}
            </h2>
            <p className="text-xs text-slate-300 mt-1">
              Model: {detail.model_number || '—'} • Serial:{' '}
              <span className="font-mono">{detail.serial_number || 'Not recorded'}</span> • Seller:{' '}
              {detail.seller_name || 'Not recorded'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="px-4 py-2.5 rounded-xl bg-white/10 border border-white/10 text-center">
              <p className="text-[10px] uppercase tracking-wider text-slate-300">Health Score</p>
              <p className="text-xl font-display font-bold">{detail.health_score}/100</p>
            </div>
            <button
              onClick={handleToggleShare}
              className={`px-4 py-2.5 rounded-xl text-xs font-semibold flex items-center gap-2 transition ${
                detail.share_enabled
                  ? 'bg-emerald-500 text-white hover:bg-emerald-600'
                  : 'bg-white text-navy-900 hover:bg-slate-100'
              }`}
            >
              <Share2 className="w-4 h-4" />
              {detail.share_enabled ? 'Public Share Active' : 'Enable Public Share'}
            </button>
            {detail.share_enabled && shareToken && (
              <button
                type="button"
                onClick={copyShareUrl}
                className="px-3.5 py-2.5 rounded-xl bg-white/10 border border-white/20 text-white text-xs font-semibold hover:bg-white/20 flex items-center gap-1.5 transition"
              >
                {copiedLink ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                {copiedLink ? 'Copied!' : 'Copy Public Link'}
              </button>
            )}
          </div>
        </div>

        {(showShareFallback || detail.share_enabled) && publicShareUrl && (
          <div className="mt-4 pt-4 border-t border-white/15 flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
            <span className="text-[11px] font-medium text-slate-300 shrink-0">
              Shareable Passport URL:
            </span>
            <input
              ref={shareInputRef}
              type="text"
              readOnly
              value={publicShareUrl}
              onClick={(e) => e.target.select()}
              aria-label="Shareable public passport URL"
              className="flex-1 px-3 py-1.5 rounded-lg bg-navy-950/60 border border-white/20 text-xs font-mono text-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-400"
            />
            <a
              href={publicShareUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-semibold text-white border border-white/20 transition shrink-0"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              Open Public View
            </a>
          </div>
        )}
      </div>

      {/* Action Buttons Row */}
      <div className="flex flex-wrap gap-3 mb-6">
        <button
          onClick={() => setMaintModal(true)}
          className="px-4 py-2 rounded-xl bg-white border border-slate-200 text-xs font-semibold text-navy-900 hover:border-brand-400 flex items-center gap-1.5 shadow-card"
        >
          <Sparkles className="w-4 h-4 text-emerald-600" />
          Log Maintenance
        </button>
        <button
          onClick={() => setRepairModal(true)}
          className="px-4 py-2 rounded-xl bg-white border border-slate-200 text-xs font-semibold text-navy-900 hover:border-brand-400 flex items-center gap-1.5 shadow-card"
        >
          <Wrench className="w-4 h-4 text-amber-600" />
          Log Repair
        </button>
        <button
          onClick={() => setTransferModal(true)}
          disabled={Boolean(pendingTransfer)}
          className="px-4 py-2 rounded-xl bg-white border border-slate-200 text-xs font-semibold text-navy-900 hover:border-brand-400 disabled:opacity-50 flex items-center gap-1.5 shadow-card"
        >
          <ArrowRightLeft className="w-4 h-4 text-iris-600" />
          {pendingTransfer ? 'Transfer Pending' : 'Initiate Ownership Transfer'}
        </button>
        <label className="px-4 py-2 rounded-xl bg-white border border-slate-200 text-xs font-semibold text-navy-900 hover:border-brand-400 flex items-center gap-1.5 shadow-card cursor-pointer">
          <Upload className="w-4 h-4 text-brand-600" />
          {uploadingDoc ? 'Uploading...' : 'Attach Document'}
          <input
            type="file"
            accept={UPLOAD_ACCEPT_ATTR}
            onChange={handleDocUpload}
            className="hidden"
          />
        </label>
      </div>

      {pendingTransfer && (
        <div className="mb-6 p-4 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-amber-950 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <span className="font-bold">Pending Ownership Transfer</span>
              <StatusBadge status={pendingTransfer.status} />
            </div>
            <p>
              Waiting for <strong>{pendingTransfer.to_owner_name}</strong> ({pendingTransfer.to_owner_email}) to accept or reject this request. You retain ownership until accepted.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setCancelTransferTarget(pendingTransfer)}
            className="px-3.5 py-2 rounded-xl border border-amber-300 bg-white text-amber-900 font-semibold hover:bg-amber-100 shrink-0"
          >
            Cancel Request
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Timeline Column */}
        <div className="lg:col-span-2 space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
            <div className="flex items-center justify-between mb-5">
              <div>
                <h3 className="text-base font-display font-bold text-navy-900">
                  Lifecycle Passport Timeline
                </h3>
                <p className="text-xs text-slate-500">
                  {passport.verified_events_count} verified of {passport.total_events_count} recorded events
                </p>
              </div>
            </div>

            <div className="space-y-4">
              {passport.events.map((ev) => (
                <div
                  key={ev.id}
                  className="relative pl-6 pb-4 border-l-2 border-slate-200 last:pb-0"
                >
                  <span
                    className={`w-3 h-3 rounded-full absolute -left-[7px] top-1.5 ${
                      ev.is_verified ? 'bg-emerald-500' : 'bg-brand-500'
                    }`}
                  />
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                        {ev.event_type}
                      </span>
                      {ev.is_verified ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                          <CheckCircle2 className="w-3 h-3" /> Verified
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full">
                          <Clock className="w-3 h-3" /> Owner Recorded
                        </span>
                      )}
                    </div>
                    <span className="text-xs text-slate-400">
                      {new Date(ev.event_date).toLocaleDateString()}
                    </span>
                  </div>
                  <h4 className="mt-1.5 text-sm font-semibold text-navy-900">{ev.title}</h4>
                  {ev.description && <p className="mt-1 text-xs text-slate-600">{ev.description}</p>}
                </div>
              ))}
            </div>
          </div>

          {/* Repairs & Maintenance Tables */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card">
              <h3 className="text-sm font-display font-bold text-navy-900 mb-3">
                Repairs ({repairs.length})
              </h3>
              {repairs.length === 0 ? (
                <p className="text-xs text-slate-500">No repair history logged.</p>
              ) : (
                <div className="space-y-3">
                  {repairs.map((r) => (
                    <div key={r.id} className="p-3 rounded-xl bg-slate-50 border border-slate-100 text-xs">
                      <div className="flex justify-between font-semibold text-navy-900">
                        <span>{r.severity} • {r.outcome}</span>
                        <span>{formatCurrency(r.cost, detail.currency)}</span>
                      </div>
                      <p className="mt-1 text-slate-600">{r.issue_description}</p>
                      <p className="mt-1 text-[11px] text-slate-400">{r.repair_date}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card">
              <h3 className="text-sm font-display font-bold text-navy-900 mb-3">
                Maintenance ({maintenance.length})
              </h3>
              {maintenance.length === 0 ? (
                <p className="text-xs text-slate-500">No maintenance logs yet.</p>
              ) : (
                <div className="space-y-3">
                  {maintenance.map((m) => (
                    <div key={m.id} className="p-3 rounded-xl bg-slate-50 border border-slate-100 text-xs">
                      <div className="flex justify-between font-semibold text-navy-900">
                        <span>{m.title}</span>
                        <span>{m.performed_at}</span>
                      </div>
                      {m.notes && <p className="mt-1 text-slate-600">{m.notes}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Ownership Transfer History */}
          <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card">
            <h3 className="text-sm font-display font-bold text-navy-900 mb-3 flex items-center gap-2">
              <ArrowRightLeft className="w-4 h-4 text-iris-600" />
              Ownership Transfer History ({transfers.length})
            </h3>
            {transfers.length === 0 ? (
              <p className="text-xs text-slate-500">No ownership transfer history recorded.</p>
            ) : (
              <div className="space-y-3">
                {transfers.map((t) => (
                  <div
                    key={t.id}
                    className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/70 text-xs space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-navy-900">
                          {t.from_owner_name} → {t.to_owner_name}
                        </span>
                        <StatusBadge status={t.status} />
                      </div>
                      <span className="text-[11px] text-slate-400">
                        Requested {new Date(t.created_at).toLocaleString()}
                      </span>
                    </div>
                    {t.to_owner_email && (
                      <p className="text-[11px] text-slate-500">Recipient: {t.to_owner_email}</p>
                    )}
                    {t.accepted_at && (
                      <p className="text-[11px] text-emerald-700">
                        Accepted: {new Date(t.accepted_at).toLocaleString()}
                      </p>
                    )}
                    {!t.accepted_at && t.responded_at && (
                      <p className="text-[11px] text-slate-500">
                        {t.status}: {new Date(t.responded_at).toLocaleString()}
                      </p>
                    )}
                    {t.transfer_notes && <p className="text-slate-600">{t.transfer_notes}</p>}
                    {t.status === 'Pending' && (
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={() => setCancelTransferTarget(t)}
                          className="text-[11px] font-semibold text-rose-700 hover:underline"
                        >
                          Cancel Pending Transfer
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right Sidebar: Health Transparency + Documents */}
        <div className="space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card">
            <h3 className="text-sm font-display font-bold text-navy-900 flex items-center gap-2 mb-3">
              <ShieldCheck className="w-4 h-4 text-brand-600" />
              Health Score Breakdown
            </h3>
            <p className="text-xs text-slate-600 mb-3">{detail.health_breakdown.explanation}</p>
            <div className="space-y-2 mb-3">
              {detail.health_breakdown.factors.map((f, idx) => (
                <div
                  key={idx}
                  className="flex items-start justify-between gap-2 text-xs p-2 rounded-lg bg-slate-50"
                >
                  <div>
                    <p className="font-semibold text-navy-900">{f.factor}</p>
                    <p className="text-[11px] text-slate-500">{f.detail}</p>
                  </div>
                  <span
                    className={`font-mono font-bold ${
                      f.impact > 0
                        ? 'text-emerald-600'
                        : f.impact < 0
                        ? 'text-rose-600'
                        : 'text-slate-500'
                    }`}
                  >
                    {f.impact > 0 ? `+${f.impact}` : f.impact}
                  </span>
                </div>
              ))}
            </div>
            <div className="p-3 rounded-xl bg-amber-50/70 border border-amber-200/70 text-[11px] text-amber-900 flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-amber-600 mt-0.5" />
              <span>{detail.health_breakdown.limitations}</span>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card">
            <h3 className="text-sm font-display font-bold text-navy-900 mb-3">
              Stored Documents ({documents.length})
            </h3>
            {documents.length === 0 ? (
              <p className="text-xs text-slate-500">No documents attached yet.</p>
            ) : (
              <div className="space-y-2.5">
                {documents.map((doc) => (
                  <div
                    key={doc.id}
                    className="p-3 rounded-xl border border-slate-200 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-navy-900 truncate flex items-center gap-1.5">
                        <FileText className="w-3.5 h-3.5 text-brand-600 shrink-0" />
                        {doc.original_filename}
                      </p>
                      <p className="text-[11px] text-slate-400">
                        {doc.doc_type} • {(doc.file_size_bytes / 1024).toFixed(1)} KB
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleDownloadDoc(doc)}
                        className="p-1.5 rounded-lg text-slate-500 hover:text-brand-600 hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-brand-500"
                        title="Download document"
                        aria-label={`Download ${doc.original_filename}`}
                      >
                        <Download className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteDocTarget(doc)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 focus:outline-none focus:ring-2 focus:ring-rose-500"
                        title="Delete document"
                        aria-label={`Delete ${doc.original_filename}`}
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

      {/* Repair Modal */}
      <Modal open={repairModal} onClose={() => setRepairModal(false)} title="Log Repair Record">
        <form onSubmit={handleCreateRepair} className="space-y-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Issue *</label>
            <textarea
              required
              rows={2}
              value={repairForm.issue_description}
              onChange={(e) => setRepairForm({ ...repairForm, issue_description: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Date</label>
              <input
                type="date"
                required
                value={repairForm.repair_date}
                onChange={(e) => setRepairForm({ ...repairForm, repair_date: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Cost</label>
              <input
                type="number"
                min="0"
                step="0.01"
                value={repairForm.cost}
                onChange={(e) => setRepairForm({ ...repairForm, cost: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Severity</label>
              <select
                value={repairForm.severity}
                onChange={(e) => setRepairForm({ ...repairForm, severity: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm bg-white"
              >
                <option value="Minor">Minor</option>
                <option value="Moderate">Moderate</option>
                <option value="Major">Major</option>
                <option value="Critical">Critical</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Outcome</label>
              <select
                value={repairForm.outcome}
                onChange={(e) => setRepairForm({ ...repairForm, outcome: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm bg-white"
              >
                <option value="Resolved">Resolved</option>
                <option value="Ongoing">Ongoing</option>
                <option value="Unresolved">Unresolved</option>
              </select>
            </div>
          </div>
          <button
            type="submit"
            className="w-full py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold hover:bg-navy-800"
          >
            Save Repair Log
          </button>
        </form>
      </Modal>

      {/* Maintenance Modal */}
      <Modal open={maintModal} onClose={() => setMaintModal(false)} title="Log Maintenance">
        <form onSubmit={handleCreateMaint} className="space-y-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Title *</label>
            <input
              type="text"
              required
              value={maintForm.title}
              onChange={(e) => setMaintForm({ ...maintForm, title: e.target.value })}
              placeholder="e.g. Filter replacement & descaling"
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Type</label>
              <select
                value={maintForm.maintenance_type}
                onChange={(e) => setMaintForm({ ...maintForm, maintenance_type: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm bg-white"
              >
                <option value="Routine">Routine</option>
                <option value="Cleaning">Cleaning</option>
                <option value="Calibration">Calibration</option>
                <option value="Firmware">Firmware</option>
                <option value="Inspection">Inspection</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Date</label>
              <input
                type="date"
                required
                value={maintForm.performed_at}
                onChange={(e) => setMaintForm({ ...maintForm, performed_at: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Notes</label>
            <textarea
              rows={2}
              value={maintForm.notes}
              onChange={(e) => setMaintForm({ ...maintForm, notes: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>
          <button
            type="submit"
            className="w-full py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold hover:bg-navy-800"
          >
            Save Maintenance Record
          </button>
        </form>
      </Modal>

      {/* Ownership Transfer Modal */}
      <Modal open={transferModal} onClose={() => setTransferModal(false)} title="Initiate Ownership Transfer">
        <form onSubmit={handleTransfer} className="space-y-3">
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600">
            The recipient must have an active Prodexa account and explicitly accept this request before ownership transfers.
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Recipient Account Email *</label>
            <input
              type="email"
              required
              value={transferForm.to_owner_email}
              onChange={(e) => setTransferForm({ ...transferForm, to_owner_email: e.target.value })}
              placeholder="recipient@example.com"
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Recipient Display Name (optional)</label>
            <input
              type="text"
              value={transferForm.to_owner_name}
              onChange={(e) => setTransferForm({ ...transferForm, to_owner_name: e.target.value })}
              placeholder="Uses recipient account name if omitted"
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Transfer Notes</label>
            <textarea
              rows={2}
              value={transferForm.transfer_notes}
              onChange={(e) => setTransferForm({ ...transferForm, transfer_notes: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>
          <button
            type="submit"
            className="w-full py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold hover:bg-navy-800"
          >
            Send Transfer Request
          </button>
        </form>
      </Modal>

      {/* Delete Document Confirmation Modal */}
      <Modal
        open={Boolean(deleteDocTarget)}
        onClose={() => !deletingDoc && setDeleteDocTarget(null)}
        title="Delete Document"
        maxWidth="max-w-md"
      >
        {deleteDocTarget && (
          <div className="space-y-4">
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-950 space-y-1.5">
              <p className="font-bold">
                Permanently delete <span className="font-mono break-all">{deleteDocTarget.original_filename}</span>?
              </p>
              <p>
                This action cannot be undone. The document record and its stored file (unless shared by another record) will be permanently removed.
              </p>
            </div>
            <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
              <button
                type="button"
                disabled={deletingDoc}
                onClick={() => setDeleteDocTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingDoc}
                onClick={handleConfirmDeleteDoc}
                className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 focus:outline-none focus:ring-2 focus:ring-rose-500 disabled:opacity-60"
              >
                {deletingDoc ? 'Deleting...' : 'Delete Document'}
              </button>
            </div>
          </div>
        )}
      </Modal>

      {/* Cancel Pending Transfer Confirmation Modal */}
      <Modal
        open={Boolean(cancelTransferTarget)}
        onClose={() => !cancellingTransfer && setCancelTransferTarget(null)}
        title="Cancel Pending Ownership Transfer"
        maxWidth="max-w-md"
      >
        {cancelTransferTarget && (
          <div className="space-y-4">
            <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-950">
              <p className="font-bold">Cancel transfer request to {cancelTransferTarget.to_owner_name}?</p>
              <p className="mt-1">
                The request will be marked Cancelled and ownership will remain with your account.
              </p>
            </div>
            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                disabled={cancellingTransfer}
                onClick={() => setCancelTransferTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Keep Pending
              </button>
              <button
                type="button"
                disabled={cancellingTransfer}
                onClick={handleConfirmCancelTransfer}
                className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 disabled:opacity-60"
              >
                {cancellingTransfer ? 'Cancelling...' : 'Confirm Cancel'}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </DashboardLayout>
  );
}
