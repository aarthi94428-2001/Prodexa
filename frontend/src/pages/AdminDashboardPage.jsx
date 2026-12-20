import React, { useEffect, useState, useCallback, useMemo } from 'react';
import {
  Users,
  Package,
  FileCheck2,
  ShieldAlert,
  Activity,
  ShieldCheck,
  CheckCircle2,
  Clock,
  FileText,
  Download,
  ArrowRightLeft,
  AlertTriangle,
  XCircle,
  Fingerprint,
} from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatCard from '../components/StatCard';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import Modal from '../components/Modal';
import { adminApi, documentsApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';

const CLAIM_STATUSES = ['Draft', 'Submitted', 'Under Review', 'Approved', 'Rejected', 'Resolved'];

const EVIDENCE_CHECKLIST_BY_TYPE = {
  purchase: [
    'Genuine tax invoice or official retailer receipt is attached (not a sample/demo invoice).',
    'Seller name, invoice number, purchase date, brand, model, and price match the product record.',
  ],
  warranty: [
    'Official manufacturer warranty card, invoice warranty clause, or extended contract is attached.',
    'Warranty type, provider, start date, duration/end date, and terms match the supporting document.',
  ],
  repair: [
    'Authorized service center job sheet or itemized repair invoice is available.',
    'Repair date, service provider, cost, and warranty-coverage flag match the evidence.',
  ],
  maintenance: [
    'Service invoice, inspection certificate, or authorized technician log is attached.',
    'Maintenance date, provider, and action performed match the supporting record.',
  ],
  ownership_transfer: [
    'Signed bill of sale, transfer receipt, or manufacturer transfer confirmation is attached.',
    'Prior owner, new owner name, and transfer date match the supporting transfer record.',
  ],
  document: [
    'Uploaded document is legible, complete, and matches the product model/serial number.',
    'Document represents a genuine transaction or service record (not a fictional sample/test PDF).',
  ],
};

function isSampleOrDemoContext(inspection, targetType, targetItem) {
  if (inspection?.is_sample_or_demo) return true;
  if (targetType === 'document' && targetItem?.is_sample_or_demo) return true;

  const product = inspection?.product;
  const productFlags =
    product &&
    (/^PRX-\d{4}-DEMO/i.test(product.product_uid || '') ||
      /^SAMPLE-/i.test(product.serial_number || '') ||
      /^SAMPLE-/i.test(product.invoice_number || '') ||
      /(sample\s+retailer|demo\s+home\s+appliances)/i.test(product.seller_name || ''));

  if (productFlags) return true;

  if (targetType === 'document' && targetItem) {
    if (/(sample|demo)/i.test(targetItem.original_filename || '')) return true;
  }

  if (targetType === 'event' && targetItem) {
    const text = `${targetItem.title || ''} ${targetItem.description || ''}`;
    if (/(sample|demo)/i.test(text)) return true;
  }

  return false;
}

export default function AdminDashboardPage() {
  const { addToast } = useToast();
  const [stats, setStats] = useState(null);
  const [users, setUsers] = useState([]);
  const [claims, setClaims] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [products, setProducts] = useState([]);
  const [inspectionSummaries, setInspectionSummaries] = useState({});
  const [selectedProductId, setSelectedProductId] = useState(null);
  const [inspection, setInspection] = useState(null);
  const [loadingInspection, setLoadingInspection] = useState(false);

  const [tab, setTab] = useState('users'); // 'users' | 'products' | 'claims' | 'audit'
  const [loading, setLoading] = useState(true);

  // Verification / Revocation Modal state
  const [modalState, setModalState] = useState({
    open: false,
    mode: 'verify', // 'verify' | 'revoke'
    targetType: 'event', // 'event' | 'document'
    target: null,
  });
  const [modalReason, setModalReason] = useState('');
  const [modalSource, setModalSource] = useState('');
  const [modalEvidenceDocId, setModalEvidenceDocId] = useState('');
  const [claimNoteModal, setClaimNoteModal] = useState({ open: false, claim: null, notes: '' });
  const [savingClaimNote, setSavingClaimNote] = useState(false);
  const [confirmedGenuine, setConfirmedGenuine] = useState(false);
  const [modalError, setModalError] = useState('');
  const [submittingModal, setSubmittingModal] = useState(false);

  const usersById = useMemo(() => {
    const map = {};
    for (const u of users) map[u.id] = u;
    return map;
  }, [users]);

  const loadAdmin = useCallback(async () => {
    setLoading(true);
    try {
      const [s, u, p, c, l] = await Promise.all([
        adminApi.stats(),
        adminApi.users(),
        adminApi.products(),
        adminApi.claims(),
        adminApi.auditLogs(),
      ]);
      setStats(s);
      setUsers(u);
      setProducts(p);
      setClaims(c);
      setAuditLogs(l);

      const summaries = {};
      await Promise.all(
        p.map(async (prod) => {
          try {
            const ov = await adminApi.productInspection(prod.id);
            summaries[prod.id] = {
              owner_display_name: ov.owner_display_name,
              verified_events_count: ov.verified_events_count,
              total_events_count: ov.total_events_count,
              verified_documents_count: ov.verified_documents_count,
              total_documents_count: ov.total_documents_count,
            };
          } catch {
            // Skip failed summary without breaking table
          }
        })
      );
      setInspectionSummaries(summaries);
    } catch (err) {
      addToast(getErrorMessage(err, 'Failed to load admin console.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    loadAdmin();
  }, [loadAdmin]);

  const loadProductInspection = useCallback(
    async (productId) => {
      setSelectedProductId(productId);
      setLoadingInspection(true);
      try {
        const ov = await adminApi.productInspection(productId);
        setInspection(ov);
        setInspectionSummaries((prev) => ({
          ...prev,
          [productId]: {
            owner_display_name: ov.owner_display_name,
            verified_events_count: ov.verified_events_count,
            total_events_count: ov.total_events_count,
            verified_documents_count: ov.verified_documents_count,
            total_documents_count: ov.total_documents_count,
          },
        }));
      } catch (err) {
        addToast(getErrorMessage(err, 'Failed to load product passport inspection.'), 'error');
      } finally {
        setLoadingInspection(false);
      }
    },
    [addToast]
  );

  const toggleUserActive = async (u) => {
    try {
      await adminApi.updateUser(u.id, { is_active: !u.is_active });
      addToast(`User ${u.email} ${u.is_active ? 'deactivated' : 'activated'}.`, 'success');
      loadAdmin();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const toggleUserRole = async (u) => {
    const nextRole = u.role === 'admin' ? 'user' : 'admin';
    try {
      await adminApi.updateUser(u.id, { role: nextRole });
      addToast(`Updated ${u.email} role to ${nextRole}.`, 'success');
      loadAdmin();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const moderateClaim = async (claim, status, isFlagged) => {
    if (claim.is_sample_or_demo && status !== 'Draft') {
      addToast(
        'Sample/demo claims must remain in Draft status. You can still add notes or update the flag.',
        'warning'
      );
      return;
    }
    try {
      await adminApi.moderateClaim(claim.id, {
        status,
        is_flagged: isFlagged,
        admin_notes: claim.admin_notes || 'Reviewed by platform administrator.',
      });
      addToast(`Claim ${claim.claim_number} updated.`, 'success');
      loadAdmin();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  const handleSaveClaimNote = async (e) => {
    e.preventDefault();
    if (!claimNoteModal.claim) return;
    setSavingClaimNote(true);
    try {
      await adminApi.moderateClaim(claimNoteModal.claim.id, {
        status: claimNoteModal.claim.status,
        is_flagged: claimNoteModal.claim.is_flagged,
        admin_notes: claimNoteModal.notes.trim() || null,
      });
      addToast(`Moderator note saved for ${claimNoteModal.claim.claim_number}.`, 'success');
      setClaimNoteModal({ open: false, claim: null, notes: '' });
      loadAdmin();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setSavingClaimNote(false);
    }
  };

  const handleDownloadDocument = async (doc) => {
    try {
      const blob = await documentsApi.downloadBlob(doc.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = doc.original_filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      addToast(getErrorMessage(err, 'Unable to download document.'), 'error');
    }
  };

  const openVerificationModal = (mode, targetType, target) => {
    setModalState({ open: true, mode, targetType, target });
    setModalReason('');
    setModalSource(mode === 'verify' ? 'Admin Verified — Supporting Evidence Reviewed' : '');
    setModalEvidenceDocId('');
    setConfirmedGenuine(false); // Never pre-checked
    setModalError('');
  };

  const closeVerificationModal = () => {
    if (submittingModal) return;
    setModalState((prev) => ({ ...prev, open: false, target: null }));
    setModalError('');
  };

  const isModalSampleBlocked =
    modalState.open &&
    modalState.mode === 'verify' &&
    isSampleOrDemoContext(inspection, modalState.targetType, modalState.target);

  const handleModalSubmit = async (e) => {
    e.preventDefault();
    setModalError('');

    const trimmedReason = modalReason.trim();
    if (trimmedReason.length < 3) {
      setModalError('Please enter a reason of at least 3 characters.');
      return;
    }

    if (modalState.mode === 'verify') {
      if (isModalSampleBlocked) {
        setModalError('Fictional sample invoices and demo records cannot be verified as genuine.');
        return;
      }
      if (!confirmedGenuine) {
        setModalError('You must explicitly confirm genuine supporting evidence before verifying.');
        return;
      }
    }

    setSubmittingModal(true);
    try {
      const { mode, targetType, target } = modalState;
      const payload = {
        reason: trimmedReason,
        verification_source: modalSource.trim() || null,
        evidence_document_id:
          targetType === 'event' && modalEvidenceDocId ? Number(modalEvidenceDocId) : null,
        confirmed_genuine: mode === 'verify',
      };

      if (targetType === 'document' && mode === 'verify') {
        await adminApi.verifyDocument(target.id, payload);
        addToast('Document marked verified (timeline events left unchanged).', 'success');
      } else if (targetType === 'document' && mode === 'revoke') {
        await adminApi.revokeDocument(target.id, payload);
        addToast('Document verification revoked.', 'success');
      } else if (targetType === 'event' && mode === 'verify') {
        await adminApi.verifyEvent(target.id, payload);
        addToast('Passport event verified.', 'success');
      } else if (targetType === 'event' && mode === 'revoke') {
        await adminApi.revokeEvent(target.id, payload);
        addToast('Passport event verification revoked.', 'success');
      }

      setModalState((prev) => ({ ...prev, open: false, target: null }));

      if (selectedProductId) {
        await loadProductInspection(selectedProductId);
      }
      const [s, l] = await Promise.all([adminApi.stats(), adminApi.auditLogs()]);
      setStats(s);
      setAuditLogs(l);
    } catch (err) {
      const msg = getErrorMessage(err, 'Verification action failed.');
      setModalError(msg);
      addToast(msg, 'error');
    } finally {
      setSubmittingModal(false);
    }
  };

  const inspectionIsSample = inspection
    ? isSampleOrDemoContext(inspection, 'product', inspection.product)
    : false;

  const activeChecklist =
    EVIDENCE_CHECKLIST_BY_TYPE[
      modalState.targetType === 'document'
        ? 'document'
        : modalState.target?.event_type || 'document'
    ] || EVIDENCE_CHECKLIST_BY_TYPE.document;

  return (
    <DashboardLayout
      title="Admin Governance Console"
      subtitle="Role-protected user management, passport verification, claim moderation, and audit history"
    >
      {loading ? (
        <LoadingSpinner label="Loading platform governance metrics..." />
      ) : !stats ? null : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              title="Total Users"
              value={stats.total_users}
              subtitle={`${stats.active_users} active accounts`}
              icon={Users}
              accent="brand"
            />
            <StatCard
              title="Registered Products"
              value={stats.total_products}
              subtitle={`${stats.total_documents} stored documents`}
              icon={Package}
              accent="iris"
            />
            <StatCard
              title="Warranty Claims"
              value={stats.total_claims}
              subtitle={`${stats.total_repairs} logged repairs`}
              icon={FileCheck2}
              accent="amber"
            />
            <StatCard
              title="System Avg Health"
              value={`${stats.average_health_score}/100`}
              subtitle={`${stats.total_alerts} alerts generated`}
              icon={Activity}
              accent="emerald"
            />
          </div>

          <div className="flex flex-wrap gap-2">
            {[
              { id: 'users', label: `Users (${users.length})` },
              { id: 'products', label: `Products & Passport Verification (${products.length})` },
              { id: 'claims', label: `Claims Moderation (${claims.length})` },
              { id: 'audit', label: `Audit Logs (${auditLogs.length})` },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`px-4 py-2 rounded-xl text-xs font-semibold border transition ${
                  tab === t.id
                    ? 'bg-navy-900 text-white border-navy-900'
                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {tab === 'users' && (
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-3">User</th>
                    <th className="px-4 py-3">Role</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Created</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {users.map((u) => (
                    <tr key={u.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-navy-900">{u.full_name}</p>
                        <p className="text-slate-500">{u.email}</p>
                      </td>
                      <td className="px-4 py-3">
                        <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 font-semibold uppercase">
                          {u.role}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={u.is_active ? 'Active' : 'Expired'} />
                      </td>
                      <td className="px-4 py-3 text-slate-500">
                        {new Date(u.created_at).toLocaleDateString()}
                      </td>
                      <td className="px-4 py-3 text-right space-x-2">
                        <button
                          onClick={() => toggleUserRole(u)}
                          className="px-2.5 py-1 rounded-lg border border-slate-300 hover:bg-slate-100 font-medium"
                        >
                          Switch Role
                        </button>
                        <button
                          onClick={() => toggleUserActive(u)}
                          className="px-2.5 py-1 rounded-lg border border-slate-300 hover:bg-slate-100 font-medium"
                        >
                          {u.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'products' && (
            <div className="space-y-6">
              <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                    <tr>
                      <th className="px-4 py-3">Product ID</th>
                      <th className="px-4 py-3">Product</th>
                      <th className="px-4 py-3">Owner</th>
                      <th className="px-4 py-3">Warranty</th>
                      <th className="px-4 py-3">Verified Events</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {products.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                          No registered products found.
                        </td>
                      </tr>
                    ) : (
                      products.map((p) => {
                        const summary = inspectionSummaries[p.id];
                        const ownerName =
                          summary?.owner_display_name || usersById[p.user_id]?.full_name || `User #${p.user_id}`;
                        const verifiedText = summary
                          ? `${summary.verified_events_count} / ${summary.total_events_count}`
                          : '—';
                        const isSelected = selectedProductId === p.id;
                        return (
                          <tr
                            key={p.id}
                            className={`transition ${isSelected ? 'bg-brand-50/50' : 'hover:bg-slate-50'}`}
                          >
                            <td className="px-4 py-3 font-mono font-semibold text-navy-900">
                              {p.product_uid}
                            </td>
                            <td className="px-4 py-3">
                              <p className="font-semibold text-navy-900">
                                {p.brand} {p.name}
                              </p>
                              <p className="text-slate-500">{p.category}</p>
                            </td>
                            <td className="px-4 py-3 text-slate-700">{ownerName}</td>
                            <td className="px-4 py-3">
                              <StatusBadge status={p.warranty?.status || 'Unknown'} />
                            </td>
                            <td className="px-4 py-3 font-mono text-slate-700">{verifiedText}</td>
                            <td className="px-4 py-3 text-right">
                              <button
                                type="button"
                                onClick={() => loadProductInspection(p.id)}
                                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                                  isSelected
                                    ? 'bg-navy-900 text-white border-navy-900'
                                    : 'bg-white text-brand-700 border-brand-200 hover:bg-brand-50'
                                }`}
                              >
                                {isSelected ? 'Inspecting' : 'Inspect Passport'}
                              </button>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>

              {selectedProductId && (
                <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card space-y-6">
                  {loadingInspection ? (
                    <LoadingSpinner label="Loading product passport inspection..." />
                  ) : !inspection ? (
                    <p className="text-sm text-slate-500 text-center py-6">
                      Unable to load inspection details.
                    </p>
                  ) : (
                    <>
                      {inspectionIsSample && (
                        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-start gap-2.5">
                          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                          <div>
                            <p className="font-bold">Sample / Demo Record Detected</p>
                            <p className="mt-0.5">
                              {inspection.sample_or_demo_reason ||
                                'This product or its attached documentation is marked as fictional sample/demo data.'}{' '}
                              Verification as genuine is disabled on both client and server.
                            </p>
                          </div>
                        </div>
                      )}

                      {/* Product Summary Header */}
                      <div className="border-b border-slate-100 pb-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 text-navy-900 font-mono text-xs font-semibold">
                              <Fingerprint className="w-3.5 h-3.5 text-brand-600" />
                              {inspection.product.product_uid}
                            </span>
                            <StatusBadge status={inspection.product.warranty?.status || 'Unknown'} />
                            <StatusBadge status={inspection.product.health_grade} />
                          </div>
                          <h3 className="mt-2 text-lg font-display font-bold text-navy-900">
                            {inspection.product.brand} {inspection.product.name}
                          </h3>
                          <p className="text-xs text-slate-500 mt-0.5">
                            Owner: <strong className="text-slate-700">{inspection.owner_display_name}</strong> • Model:{' '}
                            {inspection.product.model_number || '—'} • Serial:{' '}
                            <span className="font-mono">{inspection.product.serial_number || '—'}</span> • Condition:{' '}
                            {inspection.product.condition_status}
                          </p>
                        </div>

                        <div className="flex flex-wrap gap-3 text-xs">
                          <div className="px-3.5 py-2 rounded-xl bg-slate-50 border border-slate-200">
                            <p className="text-slate-400">Events Verified</p>
                            <p className="font-mono font-bold text-navy-900 text-sm">
                              {inspection.verified_events_count} / {inspection.total_events_count}
                            </p>
                          </div>
                          <div className="px-3.5 py-2 rounded-xl bg-slate-50 border border-slate-200">
                            <p className="text-slate-400">Documents Verified</p>
                            <p className="font-mono font-bold text-navy-900 text-sm">
                              {inspection.verified_documents_count} / {inspection.total_documents_count}
                            </p>
                          </div>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                        {/* Linked Documents (Independent Verification) */}
                        <div className="lg:col-span-5 space-y-4">
                          <h4 className="text-sm font-display font-bold text-navy-900 flex items-center gap-2">
                            <FileText className="w-4 h-4 text-brand-600" />
                            Linked Documents ({inspection.documents.length})
                          </h4>
                          {inspection.documents.length === 0 ? (
                            <p className="text-xs text-slate-500 p-4 rounded-xl bg-slate-50 border border-slate-100">
                              No documents attached to this product.
                            </p>
                          ) : (
                            <div className="space-y-3">
                              {inspection.documents.map((doc) => {
                                const docSampleBlocked = isSampleOrDemoContext(
                                  inspection,
                                  'document',
                                  doc
                                );
                                return (
                                  <div
                                    key={doc.id}
                                    className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2.5"
                                  >
                                    <div className="flex items-start justify-between gap-2">
                                      <div className="min-w-0">
                                        <p className="text-xs font-semibold text-navy-900 truncate">
                                          {doc.original_filename}
                                        </p>
                                        <p className="text-[11px] text-slate-500">
                                          {doc.doc_type} • OCR: {doc.ocr_status} •{' '}
                                          {(doc.file_size_bytes / 1024).toFixed(1)} KB
                                        </p>
                                      </div>
                                      <StatusBadge
                                        status={doc.is_verified ? 'Verified' : 'Unverified'}
                                      />
                                    </div>

                                    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200/70">
                                      <button
                                        type="button"
                                        onClick={() => handleDownloadDocument(doc)}
                                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-300 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                                      >
                                        <Download className="w-3 h-3" />
                                        Inspect File
                                      </button>

                                      {doc.is_verified ? (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            openVerificationModal('revoke', 'document', doc)
                                          }
                                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-50 border border-rose-200 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                                        >
                                          <XCircle className="w-3 h-3" />
                                          Revoke Document
                                        </button>
                                      ) : (
                                        <button
                                          type="button"
                                          disabled={docSampleBlocked}
                                          title={
                                            docSampleBlocked
                                              ? 'Sample/demo documents cannot be verified as genuine'
                                              : 'Verify document independently'
                                          }
                                          onClick={() =>
                                            openVerificationModal('verify', 'document', doc)
                                          }
                                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-[11px] font-semibold hover:bg-emerald-700 disabled:opacity-40 disabled:cursor-not-allowed"
                                        >
                                          <ShieldCheck className="w-3 h-3" />
                                          Verify Document
                                        </button>
                                      )}
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}

                          {/* Ownership Transfers */}
                          <div className="pt-2">
                            <h4 className="text-sm font-display font-bold text-navy-900 flex items-center gap-2 mb-3">
                              <ArrowRightLeft className="w-4 h-4 text-iris-600" />
                              Ownership Transfers ({inspection.transfers.length})
                            </h4>
                            {inspection.transfers.length === 0 ? (
                              <p className="text-xs text-slate-500 p-4 rounded-xl bg-slate-50 border border-slate-100">
                                No ownership transfer records logged.
                              </p>
                            ) : (
                              <div className="space-y-2.5">
                                {inspection.transfers.map((tr) => (
                                  <div
                                    key={tr.id}
                                    className="p-3 rounded-xl border border-slate-200 bg-slate-50/70 text-xs"
                                  >
                                    <div className="flex items-center justify-between gap-2 font-semibold text-navy-900">
                                      <span>
                                        {tr.from_owner_name} → {tr.to_owner_name}
                                      </span>
                                      <StatusBadge status={tr.status} />
                                    </div>
                                    <p className="text-[11px] text-slate-500 mt-1">
                                      {new Date(tr.transfer_date).toLocaleDateString()}
                                    </p>
                                    {tr.transfer_notes && (
                                      <p className="text-slate-600 mt-1">{tr.transfer_notes}</p>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>

                        {/* Lifecycle Timeline Events */}
                        <div className="lg:col-span-7 space-y-4">
                          <h4 className="text-sm font-display font-bold text-navy-900">
                            Lifecycle Timeline Events ({inspection.events.length})
                          </h4>
                          {inspection.events.length === 0 ? (
                            <p className="text-xs text-slate-500">No lifecycle events recorded.</p>
                          ) : (
                            <div className="space-y-3">
                              {inspection.events.map((ev) => {
                                const eventSampleBlocked = isSampleOrDemoContext(
                                  inspection,
                                  'event',
                                  ev
                                );
                                return (
                                  <div
                                    key={ev.id}
                                    className="p-4 rounded-xl border border-slate-200 bg-white space-y-2"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <div className="flex flex-wrap items-center gap-2">
                                        <span className="text-[11px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                                          {ev.event_type}
                                        </span>
                                        {ev.is_verified ? (
                                          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                                            <CheckCircle2 className="w-3 h-3" /> Verified
                                          </span>
                                        ) : (
                                          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full">
                                            <Clock className="w-3 h-3" /> Unverified
                                          </span>
                                        )}
                                      </div>
                                      <span className="text-xs text-slate-400">
                                        {new Date(ev.event_date).toLocaleDateString()}
                                      </span>
                                    </div>

                                    <div>
                                      <p className="text-sm font-semibold text-navy-900">{ev.title}</p>
                                      {ev.description && (
                                        <p className="text-xs text-slate-600 mt-0.5">{ev.description}</p>
                                      )}
                                      {ev.verification_source && (
                                        <p className="text-[11px] text-emerald-700 mt-1 font-medium">
                                          Verification Source: {ev.verification_source}
                                        </p>
                                      )}
                                    </div>

                                    <div className="pt-2 border-t border-slate-100 flex justify-end">
                                      {ev.is_verified ? (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            openVerificationModal('revoke', 'event', ev)
                                          }
                                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                                        >
                                          <XCircle className="w-3.5 h-3.5" />
                                          Revoke Event
                                        </button>
                                      ) : (
                                        <button
                                          type="button"
                                          disabled={eventSampleBlocked}
                                          title={
                                            eventSampleBlocked
                                              ? 'Sample/demo lifecycle records cannot be verified as genuine'
                                              : 'Verify event after inspecting evidence'
                                          }
                                          onClick={() =>
                                            openVerificationModal('verify', 'event', ev)
                                          }
                                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800 disabled:opacity-40 disabled:cursor-not-allowed"
                                        >
                                          <ShieldCheck className="w-3.5 h-3.5" />
                                          Verify Event
                                        </button>
                                      )}
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          )}

          {tab === 'claims' && (
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-3">Claim</th>
                    <th className="px-4 py-3">Product</th>
                    <th className="px-4 py-3">Preliminary Check</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Moderation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {claims.map((c) => (
                    <tr key={c.id}>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <p className="font-mono font-semibold text-navy-900">{c.claim_number}</p>
                          {c.is_sample_or_demo && (
                            <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 text-[10px] font-semibold">
                              Sample/Demo
                            </span>
                          )}
                        </div>
                        <p className="text-slate-600">{c.issue_summary}</p>
                        {c.admin_notes && (
                          <p className="text-[11px] text-indigo-700 mt-0.5">Note: {c.admin_notes}</p>
                        )}
                      </td>
                      <td className="px-4 py-3 text-slate-700">{c.product_name}</td>
                      <td className="px-4 py-3 text-slate-600">
                        {c.is_sample_or_demo
                          ? 'Sample/Demo Record – Eligibility Not Assessed'
                          : c.preliminary_eligibility}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={c.status} />
                      </td>
                      <td className="px-4 py-3 text-right flex items-center justify-end gap-2">
                        <select
                          value={c.status}
                          onChange={(e) => moderateClaim(c, e.target.value, c.is_flagged)}
                          className="px-2 py-1 rounded-lg border border-slate-300 bg-white"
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
                          onClick={() =>
                            setClaimNoteModal({
                              open: true,
                              claim: c,
                              notes: c.admin_notes || '',
                            })
                          }
                          className="px-2.5 py-1 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50"
                        >
                          Note
                        </button>
                        <button
                          onClick={() => moderateClaim(c, c.status, !c.is_flagged)}
                          className={`px-2.5 py-1 rounded-lg border flex items-center gap-1 ${
                            c.is_flagged
                              ? 'bg-rose-50 border-rose-200 text-rose-700'
                              : 'border-slate-300 text-slate-600'
                          }`}
                        >
                          <ShieldAlert className="w-3.5 h-3.5" />
                          {c.is_flagged ? 'Flagged' : 'Flag'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'audit' && (
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-3">Timestamp</th>
                    <th className="px-4 py-3">Action</th>
                    <th className="px-4 py-3">Actor</th>
                    <th className="px-4 py-3">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="px-4 py-3 text-slate-500 whitespace-nowrap">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 font-mono font-semibold text-navy-900">
                        {log.action}
                      </td>
                      <td className="px-4 py-3 text-slate-600">{log.actor_email || 'system'}</td>
                      <td className="px-4 py-3 text-slate-600">{log.details}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Confirmation Modal for Verify / Revoke */}
      <Modal
        open={modalState.open}
        onClose={closeVerificationModal}
        title={
          modalState.mode === 'verify'
            ? `Verify ${modalState.targetType === 'document' ? 'Document' : 'Passport Event'}`
            : `Revoke ${modalState.targetType === 'document' ? 'Document' : 'Event'} Verification`
        }
      >
        <form onSubmit={handleModalSubmit} className="space-y-4">
          {modalError && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs">
              {modalError}
            </div>
          )}

          {modalState.target && (
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs">
              <p className="font-semibold text-navy-900">
                {modalState.targetType === 'document'
                  ? modalState.target.original_filename
                  : modalState.target.title}
              </p>
              <p className="text-slate-500 mt-0.5">
                {modalState.targetType === 'document'
                  ? `Document #${modalState.target.id} • ${modalState.target.doc_type}`
                  : `Event #${modalState.target.id} • ${modalState.target.event_type}`}
              </p>
            </div>
          )}

          {modalState.mode === 'verify' && (
            <>
              {isModalSampleBlocked && (
                <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs">
                  Fictional sample invoices and demo records cannot be verified as genuine.
                </div>
              )}

              <div>
                <p className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                  Required Evidence Checklist
                </p>
                <ul className="space-y-1.5 text-xs text-slate-700 list-disc pl-4">
                  {activeChecklist.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>

              {modalState.targetType === 'event' && inspection?.documents?.length > 0 && (
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Supporting Evidence Document (optional)
                  </label>
                  <select
                    value={modalEvidenceDocId}
                    onChange={(e) => setModalEvidenceDocId(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm bg-white"
                  >
                    <option value="">No specific document linked</option>
                    {inspection.documents.map((d) => (
                      <option key={d.id} value={d.id}>
                        #{d.id} — {d.original_filename} ({d.doc_type})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Verification Source Label
                </label>
                <input
                  type="text"
                  maxLength={150}
                  value={modalSource}
                  onChange={(e) => setModalSource(e.target.value)}
                  placeholder="e.g. Admin Verified — Official Tax Invoice"
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              {modalState.mode === 'verify' ? 'Verification Notes / Reason *' : 'Revocation Reason *'}
            </label>
            <textarea
              required
              minLength={3}
              rows={3}
              value={modalReason}
              onChange={(e) => setModalReason(e.target.value)}
              placeholder={
                modalState.mode === 'verify'
                  ? 'Describe what evidence was inspected and confirmed...'
                  : 'Explain why verification is being revoked...'
              }
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
          </div>

          {modalState.mode === 'verify' && (
            <label className="flex items-start gap-2.5 p-3 rounded-xl bg-brand-50/60 border border-brand-200 text-xs text-navy-900 cursor-pointer">
              <input
                type="checkbox"
                checked={confirmedGenuine}
                onChange={(e) => setConfirmedGenuine(e.target.checked)}
                className="mt-0.5 rounded border-slate-300"
              />
              <span>
                I confirm that I have inspected genuine supporting evidence and this record is not a fictional sample or demo entry.
              </span>
            </label>
          )}

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={closeVerificationModal}
              disabled={submittingModal}
              className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={
                submittingModal ||
                (modalState.mode === 'verify' && (isModalSampleBlocked || !confirmedGenuine))
              }
              className={`px-4 py-2 rounded-xl text-xs font-semibold text-white disabled:opacity-50 ${
                modalState.mode === 'verify'
                  ? 'bg-emerald-600 hover:bg-emerald-700'
                  : 'bg-rose-600 hover:bg-rose-700'
              }`}
            >
              {submittingModal
                ? 'Saving...'
                : modalState.mode === 'verify'
                ? 'Confirm Verification'
                : 'Confirm Revocation'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={claimNoteModal.open}
        onClose={() => !savingClaimNote && setClaimNoteModal({ open: false, claim: null, notes: '' })}
        title={
          claimNoteModal.claim
            ? `Moderator Note — ${claimNoteModal.claim.claim_number}`
            : 'Moderator Note'
        }
        maxWidth="max-w-md"
      >
        <form onSubmit={handleSaveClaimNote} className="space-y-4">
          {claimNoteModal.claim?.is_sample_or_demo && (
            <div className="p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-900">
              Sample/demo claim: moderator notes can be updated while status remains <span className="font-semibold">Draft</span>.
            </div>
          )}
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Administrator Note
            </label>
            <textarea
              rows={4}
              value={claimNoteModal.notes}
              onChange={(e) => setClaimNoteModal((prev) => ({ ...prev, notes: e.target.value }))}
              placeholder="Enter moderation notes..."
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
            />
          </div>
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              disabled={savingClaimNote}
              onClick={() => setClaimNoteModal({ open: false, claim: null, notes: '' })}
              className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={savingClaimNote}
              className="px-4 py-2 rounded-xl bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800 disabled:opacity-60"
            >
              {savingClaimNote ? 'Saving...' : 'Save Note'}
            </button>
          </div>
        </form>
      </Modal>
    </DashboardLayout>
  );
}
