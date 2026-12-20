import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  UploadCloud,
  ScanLine,
  CheckCircle2,
  AlertTriangle,
  FileText,
  Sparkles,
  ArrowRight,
  Edit3,
} from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import { documentsApi, productsApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';
import {
  MAX_UPLOAD_SIZE_MB,
  UPLOAD_ACCEPT_ATTR,
  validateSelectedUploadFile,
} from '../utils/fileValidation';

const CATEGORIES = [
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

const WARRANTY_TYPES = ['Manufacturer', 'Extended', 'Seller', 'None'];

const MONTH_MAP = {
  jan: '01',
  feb: '02',
  mar: '03',
  apr: '04',
  may: '05',
  jun: '06',
  jul: '07',
  aug: '08',
  sep: '09',
  oct: '10',
  nov: '11',
  dec: '12',
};

function normalizeDateInput(val) {
  if (!val || typeof val !== 'string') return '';
  const trimmed = val.trim();
  if (/^\d{4}-\d{2}-\d{2}/.test(trimmed)) return trimmed.slice(0, 10);
  const dmy = trimmed.match(/^(\d{2})[-/](\d{2})[-/](\d{4})$/);
  if (dmy) return `${dmy[3]}-${dmy[2]}-${dmy[1]}`;
  const named = trimmed.match(/^(\d{1,2})[-\s]([A-Za-z]{3,9})[-\s](\d{4})$/);
  if (named) {
    const mon = MONTH_MAP[named[2].slice(0, 3).toLowerCase()];
    if (mon) return `${named[3]}-${mon}-${named[1].padStart(2, '0')}`;
  }
  return '';
}

function buildCoverageNotes(terms, exclusions) {
  const parts = [];
  if (terms && String(terms).trim()) parts.push(String(terms).trim());
  if (exclusions && String(exclusions).trim()) {
    const cleanExcl = String(exclusions)
      .trim()
      .replace(/^exclusions?\s*:\s*/i, '');
    parts.push(`Exclusions: ${cleanExcl}`);
  }
  return parts.join(' ');
}

const INITIAL_FORM = {
  name: '',
  brand: '',
  model_number: '',
  serial_number: '',
  category: 'Electronics',
  purchase_date: '',
  purchase_price: '',
  currency: 'USD',
  seller_name: '',
  invoice_number: '',
  condition_status: 'Good',
  notes: '',
  warranty_type: 'Manufacturer',
  warranty_provider: '',
  warranty_duration_months: '',
  warranty_end_date: '',
  coverage_terms: '',
};

export default function AddProductPage() {
  const navigate = useNavigate();
  const { addToast } = useToast();

  const [mode, setMode] = useState('scan'); // 'scan' | 'manual'
  const [selectedFile, setSelectedFile] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState(null);
  const [reviewReady, setReviewReady] = useState(false);
  const [saving, setSaving] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [form, setForm] = useState(INITIAL_FORM);
  const [dirtyFields, setDirtyFields] = useState(() => new Set());

  const updateField = (field, value) => {
    setDirtyFields((prev) => {
      if (prev.has(field)) return prev;
      const next = new Set(prev);
      next.add(field);
      return next;
    });
    setForm((prev) => ({ ...prev, [field]: value }));
  };

  const handleFileChange = (e) => {
    const file = e.target.files?.[0] || null;
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const check = validateSelectedUploadFile(file);
    if (!check.valid) {
      e.target.value = '';
      setSelectedFile(null);
      addToast(check.error, 'error');
      return;
    }
    setSelectedFile(file);
  };

  const handleScanReceipt = async (e) => {
    e.preventDefault();
    const check = validateSelectedUploadFile(selectedFile);
    if (!check.valid) {
      addToast(check.error, 'warning');
      return;
    }
    const previousDocId = !submitted ? scanResult?.document?.id : null;
    setScanning(true);
    try {
      const res = await documentsApi.scanReceipt(selectedFile);
      if (previousDocId && res?.document?.id && previousDocId !== res.document.id) {
        documentsApi.remove(previousDocId).catch(() => {});
      }
      setScanResult(res);
      const ex = res.extracted_fields || {};
      const extractedForm = {
        name: ex.product_name || '',
        brand: ex.brand || '',
        model_number: ex.model_number || '',
        serial_number: ex.serial_number || '',
        category: ex.category && CATEGORIES.includes(ex.category) ? ex.category : 'Electronics',
        purchase_date: normalizeDateInput(ex.purchase_date),
        purchase_price: ex.purchase_price != null ? String(ex.purchase_price) : '',
        currency: ex.currency || 'USD',
        seller_name: ex.seller_name || '',
        invoice_number: ex.invoice_number || '',
        warranty_type:
          ex.warranty_type && WARRANTY_TYPES.includes(ex.warranty_type)
            ? ex.warranty_type
            : 'Manufacturer',
        warranty_provider: ex.warranty_provider || '',
        warranty_duration_months:
          ex.warranty_duration_months != null ? String(ex.warranty_duration_months) : '',
        warranty_end_date: normalizeDateInput(ex.warranty_end_date),
        coverage_terms: buildCoverageNotes(ex.warranty_coverage_terms, ex.warranty_exclusions),
      };

      setForm((prev) => {
        const merged = { ...INITIAL_FORM, ...prev };
        for (const [key, val] of Object.entries(extractedForm)) {
          if (!dirtyFields.has(key)) {
            merged[key] = val;
          }
        }
        return merged;
      });
      setReviewReady(true);
      addToast('Document scanned. Please review and confirm all fields before saving.', 'info');
    } catch (err) {
      addToast(getErrorMessage(err, 'Receipt scan failed. You can enter details manually.'), 'error');
      setReviewReady(true);
    } finally {
      setScanning(false);
    }
  };

  const handleSaveProduct = async (e) => {
    e.preventDefault();
    if (saving || submitted) return;
    if (!form.name.trim() || !form.brand.trim()) {
      addToast('Product Name and Brand are required.', 'warning');
      return;
    }

    setSaving(true);
    try {
      const extractionSource = scanResult
        ? scanResult.ai_status === 'completed'
          ? 'ocr_ai'
          : 'ocr_fallback'
        : 'manual';

      const payload = {
        name: form.name.trim(),
        brand: form.brand.trim(),
        model_number: form.model_number.trim() || null,
        serial_number: form.serial_number.trim() || null,
        category: form.category,
        purchase_date: form.purchase_date || null,
        purchase_price: form.purchase_price !== '' ? Number(form.purchase_price) : null,
        currency: form.currency || 'USD',
        seller_name: form.seller_name.trim() || null,
        invoice_number: form.invoice_number.trim() || null,
        condition_status: form.condition_status,
        notes: form.notes.trim() || null,
        extraction_source: extractionSource,
        document_id: scanResult?.document?.id || null,
        warranty: {
          warranty_type: form.warranty_type,
          provider: form.warranty_provider.trim() || form.brand.trim(),
          duration_months:
            form.warranty_duration_months !== '' ? Number(form.warranty_duration_months) : null,
          start_date: form.purchase_date || null,
          end_date: form.warranty_end_date || null,
          coverage_terms: form.coverage_terms.trim() || null,
        },
      };

      const created = await productsApi.create(payload);
      setSubmitted(true);
      addToast(`Registered ${created.brand} ${created.name} (${created.product_uid})`, 'success');
      navigate(`/products/${created.id}/passport`);
    } catch (err) {
      addToast(getErrorMessage(err, 'Failed to register product.'), err?.response?.status === 409 ? 'warning' : 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardLayout
      title="Register New Product"
      subtitle="Upload a receipt/PDF for AI extraction or enter details manually with full verification"
    >
      {/* Mode Switcher */}
      <div className="flex items-center gap-3 mb-6">
        <button
          type="button"
          onClick={() => {
            setMode('scan');
            setReviewReady(Boolean(scanResult));
          }}
          className={`px-4 py-2.5 rounded-xl text-sm font-semibold flex items-center gap-2 border transition ${
            mode === 'scan'
              ? 'bg-navy-900 text-white border-navy-900 shadow-sm'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          }`}
        >
          <ScanLine className="w-4 h-4" />
          AI Bill & Receipt Scanner
        </button>
        <button
          type="button"
          onClick={() => {
            setMode('manual');
            setReviewReady(true);
          }}
          className={`px-4 py-2.5 rounded-xl text-sm font-semibold flex items-center gap-2 border transition ${
            mode === 'manual'
              ? 'bg-navy-900 text-white border-navy-900 shadow-sm'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          }`}
        >
          <Edit3 className="w-4 h-4" />
          Manual Entry
        </button>
      </div>

      {/* Step 1: Upload & Scan */}
      {mode === 'scan' && (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card mb-6">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-4">
            <div>
              <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-brand-600" />
                Step 1: Upload Receipt Image or PDF
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Supports PNG, JPG, WEBP, and PDF (up to {MAX_UPLOAD_SIZE_MB} MB). Missing fields are never invented.
              </p>
            </div>
          </div>

          <form onSubmit={handleScanReceipt} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
            <label className="flex-1 flex items-center gap-3 px-4 py-3 rounded-xl border-2 border-dashed border-slate-300 hover:border-brand-400 cursor-pointer bg-slate-50/70 transition">
              <UploadCloud className="w-5 h-5 text-brand-600 shrink-0" />
              <span className="text-sm text-slate-700 truncate">
                {selectedFile ? selectedFile.name : 'Choose receipt image or PDF invoice...'}
              </span>
              <input
                type="file"
                accept={UPLOAD_ACCEPT_ATTR}
                onChange={handleFileChange}
                className="hidden"
              />
            </label>
            <button
              type="submit"
              disabled={scanning || !selectedFile}
              className="px-5 py-3 rounded-xl bg-gradient-to-r from-brand-600 to-iris-600 text-white text-sm font-semibold hover:opacity-95 disabled:opacity-50 flex items-center justify-center gap-2 transition"
            >
              <ScanLine className="w-4 h-4" />
              {scanning ? 'Scanning & Extracting...' : 'Scan & Extract'}
            </button>
          </form>

          {scanResult && (
            <div className="mt-5 p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-navy-900 flex items-center gap-1.5">
                  {scanResult.ai_status === 'completed' ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  ) : (
                    <AlertTriangle className="w-4 h-4 text-amber-500" />
                  )}
                  OCR: {scanResult.ocr_status} ({scanResult.ocr_engine}) • AI: {scanResult.ai_status}
                </span>
                <span className="text-[11px] font-mono text-slate-500">
                  Document #{scanResult.document?.id} attached
                </span>
              </div>
              {scanResult.ai_message && (
                <p className="text-xs text-slate-600">{scanResult.ai_message}</p>
              )}
              {scanResult.raw_ocr_text && (
                <details className="text-xs">
                  <summary className="cursor-pointer font-medium text-brand-600 hover:underline flex items-center gap-1">
                    <FileText className="w-3.5 h-3.5" /> View Raw Extracted OCR Text
                  </summary>
                  <pre className="mt-2 p-3 rounded-lg bg-white border border-slate-200 text-[11px] text-slate-700 whitespace-pre-wrap max-h-40 overflow-y-auto">
                    {scanResult.raw_ocr_text}
                  </pre>
                </details>
              )}
            </div>
          )}
        </div>
      )}

      {/* Step 2: Review & Edit Confirmation Form */}
      {(reviewReady || mode === 'manual') && (
        <form
          onSubmit={handleSaveProduct}
          className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card space-y-6"
        >
          <div className="border-b border-slate-100 pb-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-display font-bold text-navy-900">
                {mode === 'scan'
                  ? 'Step 2: Review & Confirm Extracted Product Details'
                  : 'Product & Warranty Details'}
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Blank fields were not found in the document. Verify all information before generating the Digital Product Passport.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Product Name *
              </label>
              <input
                type="text"
                required
                value={form.name}
                onChange={(e) => updateField('name', e.target.value)}
                placeholder="e.g. MacBook Pro 14"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-brand-500/30 focus:border-brand-600 outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Brand *</label>
              <input
                type="text"
                required
                value={form.brand}
                onChange={(e) => updateField('brand', e.target.value)}
                placeholder="e.g. Apple"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-brand-500/30 focus:border-brand-600 outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Category</label>
              <select
                value={form.category}
                onChange={(e) => updateField('category', e.target.value)}
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm bg-white focus:ring-2 focus:ring-brand-500/30 outline-none"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Model Number
              </label>
              <input
                type="text"
                value={form.model_number}
                onChange={(e) => updateField('model_number', e.target.value)}
                placeholder="Optional"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Serial Number
              </label>
              <input
                type="text"
                value={form.serial_number}
                onChange={(e) => updateField('serial_number', e.target.value)}
                placeholder="Optional"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm font-mono outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Condition Status
              </label>
              <select
                value={form.condition_status}
                onChange={(e) => updateField('condition_status', e.target.value)}
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm bg-white outline-none"
              >
                <option value="Excellent">Excellent</option>
                <option value="Good">Good</option>
                <option value="Fair">Fair</option>
                <option value="Needs Repair">Needs Repair</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Purchase Date
              </label>
              <input
                type="date"
                value={form.purchase_date}
                onChange={(e) => updateField('purchase_date', e.target.value)}
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
              />
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div className="col-span-2">
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Purchase Price
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={form.purchase_price}
                  onChange={(e) => updateField('purchase_price', e.target.value)}
                  placeholder="0.00"
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Currency</label>
                <select
                  value={form.currency}
                  onChange={(e) => updateField('currency', e.target.value)}
                  className="w-full px-2 py-2 rounded-xl border border-slate-300 text-sm bg-white outline-none"
                >
                  <option value="USD">USD</option>
                  <option value="EUR">EUR</option>
                  <option value="GBP">GBP</option>
                  <option value="INR">INR</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Seller / Retailer
              </label>
              <input
                type="text"
                value={form.seller_name}
                onChange={(e) => updateField('seller_name', e.target.value)}
                placeholder="e.g. Best Buy"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Invoice / Receipt Number
              </label>
              <input
                type="text"
                value={form.invoice_number}
                onChange={(e) => updateField('invoice_number', e.target.value)}
                placeholder="Private (hidden on public share)"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
              />
            </div>
          </div>

          <div className="pt-4 border-t border-slate-100">
            <h3 className="text-sm font-display font-bold text-navy-900 mb-3">
              Warranty Coverage Details
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Warranty Type
                </label>
                <select
                  value={form.warranty_type}
                  onChange={(e) => updateField('warranty_type', e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm bg-white outline-none"
                >
                  <option value="Manufacturer">Manufacturer</option>
                  <option value="Extended">Extended</option>
                  <option value="Seller">Seller</option>
                  <option value="None">None</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Warranty Provider
                </label>
                <input
                  type="text"
                  value={form.warranty_provider}
                  onChange={(e) => updateField('warranty_provider', e.target.value)}
                  placeholder="Defaults to Brand"
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Duration (Months)
                </label>
                <input
                  type="number"
                  min="0"
                  max="240"
                  value={form.warranty_duration_months}
                  onChange={(e) => updateField('warranty_duration_months', e.target.value)}
                  placeholder="e.g. 12 or 24"
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Explicit End Date (optional)
                </label>
                <input
                  type="date"
                  value={form.warranty_end_date}
                  onChange={(e) => updateField('warranty_end_date', e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
                />
              </div>
            </div>

            <div className="mt-4">
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Coverage Terms / Notes
              </label>
              <textarea
                rows={2}
                value={form.coverage_terms}
                onChange={(e) => updateField('coverage_terms', e.target.value)}
                placeholder="Optional warranty terms, exclusions, or notes..."
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm outline-none"
              />
            </div>
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={() => navigate('/products')}
              className="px-4 py-2.5 rounded-xl border border-slate-300 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-6 py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold hover:bg-navy-800 disabled:opacity-60 flex items-center gap-2 transition"
            >
              {saving ? 'Generating Passport...' : 'Confirm & Create Product Passport'}
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </form>
      )}
    </DashboardLayout>
  );
}
