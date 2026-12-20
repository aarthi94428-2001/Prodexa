import React, { useEffect, useState, useCallback } from 'react';
import { Link } from 'react-router-dom';
import {
  Search,
  PlusCircle,
  Package,
  Trash2,
  Fingerprint,
  Filter,
  ArrowRightLeft,
  Check,
  X,
} from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import EmptyState from '../components/EmptyState';
import Modal from '../components/Modal';
import { productsApi, passportApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';

const CATEGORIES = [
  'All',
  'Computing',
  'Electronics',
  'Mobile',
  'Audio',
  'Home & Kitchen',
  'Appliances',
  'Tools',
  'Automotive',
  'Other',
];

const WARRANTY_FILTERS = ['All', 'Active', 'Expiring Soon', 'Expired', 'Unknown'];

export default function ProductsPage() {
  const { addToast } = useToast();
  const [products, setProducts] = useState([]);
  const [pendingTransfers, setPendingTransfers] = useState([]);
  const [transferDecision, setTransferDecision] = useState(null); // { transfer, action: 'accept' | 'reject' }
  const [submittingTransfer, setSubmittingTransfer] = useState(false);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('All');
  const [warrantyStatus, setWarrantyStatus] = useState('All');

  const fetchProducts = useCallback(async () => {
    setLoading(true);
    try {
      const [list, pending] = await Promise.all([
        productsApi.list({
          search: search || undefined,
          category: category !== 'All' ? category : undefined,
          warranty_status: warrantyStatus !== 'All' ? warrantyStatus : undefined,
        }),
        passportApi.pendingTransfers().catch(() => []),
      ]);
      setProducts(list);
      setPendingTransfers(pending);
    } catch (err) {
      addToast(getErrorMessage(err, 'Failed to load products.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [search, category, warrantyStatus, addToast]);

  const handleConfirmTransferDecision = async () => {
    if (!transferDecision) return;
    setSubmittingTransfer(true);
    const { transfer, action } = transferDecision;
    try {
      if (action === 'accept') {
        await passportApi.acceptTransfer(transfer.id);
        addToast(
          `Accepted ownership transfer for ${transfer.brand} ${transfer.product_name}.`,
          'success'
        );
      } else {
        await passportApi.rejectTransfer(transfer.id);
        addToast(
          `Rejected ownership transfer for ${transfer.brand} ${transfer.product_name}.`,
          'info'
        );
      }
      setTransferDecision(null);
      fetchProducts();
    } catch (err) {
      addToast(getErrorMessage(err, 'Unable to process transfer decision.'), 'error');
    } finally {
      setSubmittingTransfer(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(fetchProducts, 200);
    return () => clearTimeout(timer);
  }, [fetchProducts]);

  const handleDelete = async (product) => {
    if (!window.confirm(`Delete ${product.brand} ${product.name} (${product.product_uid})?`)) return;
    try {
      await productsApi.remove(product.id);
      addToast('Product deleted.', 'success');
      fetchProducts();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  return (
    <DashboardLayout
      title="My Products"
      subtitle="Manage registered assets, warranty coverage, and Digital Product Passports"
    >
      {/* Filters */}
      <div className="bg-white rounded-2xl border border-slate-200/80 p-4 shadow-card mb-6 flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name, brand, serial, or PRX ID..."
            className="w-full pl-10 pr-4 py-2 rounded-xl border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-600"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 text-xs text-slate-500">
            <Filter className="w-3.5 h-3.5" />
            <span>Filters:</span>
          </div>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            aria-label="Filter by category"
            className="px-3 py-2 rounded-xl border border-slate-300 text-xs font-medium bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c === 'All' ? 'All Categories' : c}
              </option>
            ))}
          </select>

          <select
            value={warrantyStatus}
            onChange={(e) => setWarrantyStatus(e.target.value)}
            aria-label="Filter by warranty status"
            className="px-3 py-2 rounded-xl border border-slate-300 text-xs font-medium bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/30"
          >
            {WARRANTY_FILTERS.map((w) => (
              <option key={w} value={w}>
                {w === 'All' ? 'All Warranties' : w}
              </option>
            ))}
          </select>

          <Link
            to="/products/new"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-600 text-white text-xs font-semibold hover:bg-brand-700 transition"
          >
            <PlusCircle className="w-4 h-4" />
            Add Product
          </Link>
        </div>
      </div>

      {loading ? (
        <LoadingSpinner label="Loading products..." />
      ) : (
        <div className="space-y-6">
          {/* Recipient-Side Pending Ownership Transfers */}
          <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h2 className="text-sm font-display font-bold text-navy-900 flex items-center gap-2">
                <ArrowRightLeft className="w-4 h-4 text-iris-600" />
                Pending Transfers ({pendingTransfers.length})
              </h2>
              <span className="text-[11px] text-slate-500">
                Ownership changes only after you explicitly accept a transfer request.
              </span>
            </div>

            {pendingTransfers.length === 0 ? (
              <p className="text-xs text-slate-500">
                No pending ownership transfer requests awaiting your response.
              </p>
            ) : (
              <div className="space-y-3">
                {pendingTransfers.map((t) => (
                  <div
                    key={t.id}
                    className="p-4 rounded-xl border border-amber-200 bg-amber-50/50 flex flex-col md:flex-row md:items-center justify-between gap-4"
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-700">
                          {t.product_uid}
                        </span>
                        <StatusBadge status={t.status} />
                        <StatusBadge status={t.warranty_status} />
                        {t.is_sample_or_demo && (
                          <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 text-[10px] font-semibold">
                            Sample/Demo • Testing Only
                          </span>
                        )}
                      </div>
                      <p className="text-sm font-bold text-navy-900">
                        {t.brand} {t.product_name}
                        {t.model_number ? ` (${t.model_number})` : ''}
                      </p>
                      <p className="text-xs text-slate-600">
                        Offered by <strong>{t.from_owner_name}</strong> • Requested{' '}
                        {new Date(t.created_at).toLocaleString()}
                      </p>
                      {t.transfer_notes && (
                        <p className="text-xs text-slate-600 italic">“{t.transfer_notes}”</p>
                      )}
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => setTransferDecision({ transfer: t, action: 'reject' })}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-rose-200 bg-white text-rose-700 text-xs font-semibold hover:bg-rose-50 transition"
                      >
                        <X className="w-3.5 h-3.5" />
                        Reject
                      </button>
                      <button
                        type="button"
                        onClick={() => setTransferDecision({ transfer: t, action: 'accept' })}
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 transition"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Accept Transfer
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {products.length === 0 ? (
            <EmptyState
              icon={Package}
              title="No matching products found"
              description="Try clearing your search filters or register a new product via receipt upload or manual entry."
              action={
                <Link
                  to="/products/new"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-navy-900 text-white text-sm font-medium hover:bg-navy-800 transition"
                >
                  <PlusCircle className="w-4 h-4" />
                  Register Product
                </Link>
              }
            />
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {products.map((p) => (
            <div
              key={p.id}
              className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card hover:shadow-elevated transition flex flex-col justify-between"
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <span className="inline-block font-mono text-[11px] font-medium px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                      {p.product_uid}
                    </span>
                    <h3 className="mt-2 text-base font-display font-bold text-navy-900 truncate">
                      {p.brand} {p.name}
                    </h3>
                    <p className="text-xs text-slate-500">
                      {p.category} {p.model_number ? `• ${p.model_number}` : ''}
                    </p>
                  </div>
                  <StatusBadge status={p.warranty?.status || 'Unknown'} />
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 p-3 rounded-xl bg-slate-50 border border-slate-100 text-xs">
                  <div>
                    <p className="text-slate-400">Purchase Price</p>
                    <p className="font-semibold text-navy-900 mt-0.5">
                      {p.purchase_price != null
                        ? `${p.currency} ${Number(p.purchase_price).toLocaleString()}`
                        : 'Not recorded'}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-400">Health Score</p>
                    <p className="font-semibold text-navy-900 mt-0.5">
                      {p.health_score}/100 ({p.health_grade})
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-400">Warranty Ends</p>
                    <p className="font-medium text-slate-700 mt-0.5">
                      {p.warranty?.end_date || 'Not set'}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-400">Serial</p>
                    <p className="font-mono text-slate-700 mt-0.5 truncate">
                      {p.serial_number || '—'}
                    </p>
                  </div>
                </div>
              </div>

              <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
                <Link
                  to={`/products/${p.id}/passport`}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-brand-50 text-brand-700 text-xs font-semibold hover:bg-brand-100 transition"
                >
                  <Fingerprint className="w-3.5 h-3.5" />
                  Open Passport
                </Link>
                <button
                  onClick={() => handleDelete(p)}
                  className="p-2 rounded-xl text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition"
                  title="Delete product"
                  aria-label={`Delete ${p.name}`}
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
            </div>
          )}
        </div>
      )}

      <Modal
        open={Boolean(transferDecision)}
        onClose={() => !submittingTransfer && setTransferDecision(null)}
        title={
          transferDecision?.action === 'accept'
            ? 'Confirm Ownership Acceptance'
            : 'Confirm Transfer Rejection'
        }
        maxWidth="max-w-md"
      >
        {transferDecision && (
          <div className="space-y-4">
            <div
              className={`p-3.5 rounded-xl border text-xs ${
                transferDecision.action === 'accept'
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-950'
                  : 'bg-rose-50 border-rose-200 text-rose-950'
              }`}
            >
              <p className="font-bold">
                {transferDecision.action === 'accept'
                  ? `Accept ownership of ${transferDecision.transfer.brand} ${transferDecision.transfer.product_name}?`
                  : `Reject ownership transfer for ${transferDecision.transfer.brand} ${transferDecision.transfer.product_name}?`}
              </p>
              <p className="mt-1">
                {transferDecision.action === 'accept'
                  ? `Product ${transferDecision.transfer.product_uid} and its Digital Product Passport will move to your account, and ${transferDecision.transfer.from_owner_name} will lose owner access.`
                  : `Ownership will remain with ${transferDecision.transfer.from_owner_name}, and this request will be marked Rejected.`}
              </p>
            </div>
            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                disabled={submittingTransfer}
                onClick={() => setTransferDecision(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={submittingTransfer}
                onClick={handleConfirmTransferDecision}
                className={`px-4 py-2 rounded-xl text-xs font-semibold text-white disabled:opacity-60 ${
                  transferDecision.action === 'accept'
                    ? 'bg-emerald-600 hover:bg-emerald-700'
                    : 'bg-rose-600 hover:bg-rose-700'
                }`}
              >
                {submittingTransfer
                  ? 'Processing...'
                  : transferDecision.action === 'accept'
                  ? 'Confirm Accept'
                  : 'Confirm Reject'}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </DashboardLayout>
  );
}
