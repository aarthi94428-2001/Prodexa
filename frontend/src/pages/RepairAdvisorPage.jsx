import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Scale,
  DollarSign,
  Info,
  AlertCircle,
  AlertTriangle,
  ShieldAlert,
  Wrench,
  HeartPulse,
  CheckCircle2,
  Plus,
} from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import { productsApi, advisorApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';
import { formatCurrency, getCurrencySymbol, normalizeCurrency } from '../utils/currency';

export default function RepairAdvisorPage() {
  const { addToast } = useToast();
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);

  const [productId, setProductId] = useState('');
  const [selectedDetail, setSelectedDetail] = useState(null);
  const [repairEstimate, setRepairEstimate] = useState('');
  const [replacementPrice, setReplacementPrice] = useState('');
  const [extraYears, setExtraYears] = useState('2');
  const [warrantyCovers, setWarrantyCovers] = useState(false);
  const [advisorResult, setAdvisorResult] = useState(null);
  const [evaluating, setEvaluating] = useState(false);

  // Resale estimator
  const [resaleCondition, setResaleCondition] = useState('Good');
  const [referenceMarketPrice, setReferenceMarketPrice] = useState('');
  const [includeAccessories, setIncludeAccessories] = useState(true);
  const [resaleResult, setResaleResult] = useState(null);
  const [estimatingResale, setEstimatingResale] = useState(false);

  useEffect(() => {
    productsApi
      .list()
      .then((list) => {
        setProducts(list);
        if (list.length > 0) {
          setProductId(String(list[0].id));
          setResaleCondition(list[0].condition_status || 'Good');
        }
      })
      .catch((err) => addToast(getErrorMessage(err), 'error'))
      .finally(() => setLoading(false));
  }, [addToast]);

  useEffect(() => {
    if (!productId) {
      setSelectedDetail(null);
      return;
    }
    let active = true;
    productsApi
      .get(productId)
      .then((detail) => {
        if (active) setSelectedDetail(detail);
      })
      .catch(() => {
        if (active) setSelectedDetail(null);
      });
    return () => {
      active = false;
    };
  }, [productId]);

  const selectedProduct =
    selectedDetail && String(selectedDetail.id) === String(productId)
      ? selectedDetail
      : products.find((p) => String(p.id) === String(productId)) || null;

  const productCurrency = normalizeCurrency(selectedProduct?.currency);
  const currencySymbol = getCurrencySymbol(productCurrency);
  const recordedWarrantyStatus = selectedProduct?.warranty?.status || 'Unknown';
  const recordedWarrantySupports = ['Active', 'Expiring Soon'].includes(recordedWarrantyStatus);
  const allowZeroRepairQuote = warrantyCovers && recordedWarrantySupports;

  const handleProductChange = (nextId) => {
    setProductId(nextId);
    setAdvisorResult(null);
    setResaleResult(null);
    const nextProd = products.find((p) => String(p.id) === String(nextId));
    setResaleCondition(nextProd?.condition_status || 'Good');
  };

  const handleAnalyzeRepair = async (e) => {
    e.preventDefault();
    if (!productId) return;

    const repairVal = Number(repairEstimate);
    const replaceVal = Number(replacementPrice);
    const yearsVal = Number(extraYears);

    if (!Number.isFinite(repairVal) || repairVal < 0) {
      addToast('Please enter a valid non-negative repair estimate.', 'warning');
      return;
    }
    if (repairVal === 0 && !warrantyCovers) {
      addToast(
        'Repair estimate must be greater than 0 unless covered by an active warranty.',
        'warning'
      );
      return;
    }
    if (repairVal === 0 && warrantyCovers && !recordedWarrantySupports) {
      addToast(
        `A zero (${formatCurrency(0, productCurrency)}) quote is only allowed when the product's recorded warranty is Active or Expiring Soon (current: ${recordedWarrantyStatus}).`,
        'warning'
      );
      return;
    }
    if (!Number.isFinite(replaceVal) || replaceVal <= 0) {
      addToast('Replacement price must be greater than 0.', 'warning');
      return;
    }
    if (!Number.isFinite(yearsVal) || yearsVal <= 0 || yearsVal > 15) {
      addToast('Expected extra years after repair must be between 0.5 and 15.', 'warning');
      return;
    }

    setEvaluating(true);
    try {
      const res = await advisorApi.repairVsReplace({
        product_id: Number(productId),
        repair_estimate: repairVal,
        replacement_price: replaceVal,
        expected_extra_years_after_repair: yearsVal,
        warranty_covers_repair: warrantyCovers,
        currency: productCurrency,
      });
      setAdvisorResult(res);
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setEvaluating(false);
    }
  };

  const handleResaleEstimate = async (e) => {
    e.preventDefault();
    if (!productId) return;

    let refPrice = null;
    if (referenceMarketPrice !== '') {
      refPrice = Number(referenceMarketPrice);
      if (!Number.isFinite(refPrice) || refPrice <= 0) {
        addToast('Reference new price must be a positive number.', 'warning');
        return;
      }
    }

    setEstimatingResale(true);
    try {
      const res = await advisorApi.resaleEstimate({
        product_id: Number(productId),
        user_condition: resaleCondition,
        user_reference_market_price: refPrice,
        include_accessories: includeAccessories,
        currency: productCurrency,
      });
      setResaleResult(res);
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setEstimatingResale(false);
    }
  };

  return (
    <DashboardLayout
      title="Repair vs. Replace Advisor & Resale Estimator"
      subtitle="Transparent cost-lifecycle analysis using your quotes and recorded ownership history"
    >
      {loading ? (
        <LoadingSpinner label="Loading products..." />
      ) : products.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center space-y-3">
          <p className="text-sm text-slate-600">
            Register at least one product to run Repair vs. Replace or Indicative Resale calculations.
          </p>
          <Link
            to="/products/new"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800"
          >
            <Plus className="w-4 h-4" />
            Add Product
          </Link>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Selected Product Context Summary */}
          {selectedProduct && (
            <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-card space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Recorded Lifecycle Context
                  </p>
                  <h2 className="text-base font-display font-bold text-navy-900">
                    {selectedProduct.brand} {selectedProduct.name}{' '}
                    <span className="font-mono text-xs font-normal text-slate-500">
                      ({selectedProduct.product_uid})
                    </span>
                  </h2>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="px-2.5 py-0.5 rounded-full bg-slate-100 text-navy-900 text-xs font-semibold">
                    Currency: {productCurrency} ({currencySymbol})
                  </span>
                  <StatusBadge status={recordedWarrantyStatus} />
                  {selectedProduct.is_sample_or_demo && (
                    <span className="px-2.5 py-0.5 rounded-full bg-indigo-100 text-indigo-800 text-xs font-semibold">
                      Sample / Demo • Testing Only
                    </span>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                  <p className="text-slate-400">Purchase Price</p>
                  <p className="font-semibold text-navy-900 mt-0.5">
                    {selectedProduct.purchase_price != null
                      ? formatCurrency(selectedProduct.purchase_price, productCurrency)
                      : 'Not recorded'}
                  </p>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                  <p className="text-slate-400">Purchase Date</p>
                  <p className="font-semibold text-navy-900 mt-0.5">
                    {selectedProduct.purchase_date || 'Unknown (not recorded)'}
                  </p>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                  <p className="text-slate-400">Warranty Ends</p>
                  <p className="font-semibold text-navy-900 mt-0.5">
                    {selectedProduct.warranty?.end_date || 'Not recorded'}
                  </p>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                  <p className="text-slate-400 flex items-center gap-1">
                    <HeartPulse className="w-3 h-3" /> Health Score
                  </p>
                  <p className="font-semibold text-navy-900 mt-0.5">
                    {selectedProduct.health_score}/100 ({selectedProduct.health_grade})
                  </p>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                  <p className="text-slate-400 flex items-center gap-1">
                    <Wrench className="w-3 h-3" /> Logged Repairs
                  </p>
                  <p className="font-semibold text-navy-900 mt-0.5">
                    {selectedDetail ? selectedDetail.repairs_count : '—'}
                  </p>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                  <p className="text-slate-400 flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3" /> Maintenance Logs
                  </p>
                  <p className="font-semibold text-navy-900 mt-0.5">
                    {selectedDetail ? selectedDetail.maintenance_count : '—'}
                  </p>
                </div>
              </div>

              {selectedProduct.is_sample_or_demo && (
                <div className="p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-950 flex items-start gap-2">
                  <ShieldAlert className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-bold">Testing Only — Sample / Demo Product</p>
                    <p className="mt-0.5">
                      Results generated for this product use sample/demo data for workflow testing only and must not be treated as genuine financial advice or verified market valuations.
                    </p>
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Repair vs Replace */}
            <div className="space-y-5">
              <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
                <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2 mb-4">
                  <Scale className="w-4 h-4 text-brand-600" />
                  Repair vs. Replace Calculator
                </h2>

                <form onSubmit={handleAnalyzeRepair} className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Product
                    </label>
                    <select
                      value={productId}
                      onChange={(e) => handleProductChange(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 text-sm bg-white"
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.brand} {p.name} ({p.product_uid}) — {normalizeCurrency(p.currency)}
                          {p.is_sample_or_demo ? ' [Sample/Demo]' : ''}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Quoted Repair Cost ({currencySymbol} {productCurrency}) *
                      </label>
                      <input
                        type="number"
                        required
                        min={allowZeroRepairQuote ? '0' : '0.01'}
                        step="0.01"
                        value={repairEstimate}
                        onChange={(e) => setRepairEstimate(e.target.value)}
                        placeholder={productCurrency === 'INR' ? 'e.g. 4500' : 'e.g. 240'}
                        className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Replacement Price ({currencySymbol} {productCurrency}) *
                      </label>
                      <input
                        type="number"
                        required
                        min="0.01"
                        step="0.01"
                        value={replacementPrice}
                        onChange={(e) => setReplacementPrice(e.target.value)}
                        placeholder={productCurrency === 'INR' ? 'e.g. 28490' : 'e.g. 999'}
                        className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Expected Extra Years After Repair *
                      </label>
                      <input
                        type="number"
                        required
                        min="0.5"
                        max="15"
                        step="0.5"
                        value={extraYears}
                        onChange={(e) => setExtraYears(e.target.value)}
                        className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm"
                      />
                    </div>
                    <label className="flex items-center gap-2 text-xs font-medium text-slate-700 pt-4">
                      <input
                        type="checkbox"
                        checked={warrantyCovers}
                        onChange={(e) => setWarrantyCovers(e.target.checked)}
                        className="rounded border-slate-300"
                      />
                      Covered by warranty
                    </label>
                  </div>

                  {warrantyCovers && !recordedWarrantySupports && (
                    <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      <p>
                        Recorded warranty status is <strong>{recordedWarrantyStatus}</strong>. Checking warranty coverage will not override an expired or missing warranty record.
                      </p>
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={evaluating}
                    className="w-full py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold hover:bg-navy-800 disabled:opacity-60"
                  >
                    {evaluating ? 'Calculating...' : 'Calculate Recommendation'}
                  </button>
                </form>
              </div>

              {advisorResult && (
                <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card space-y-4 animate-fade-up">
                  {advisorResult.is_sample_or_demo && (
                    <div className="p-3.5 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-950 flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                      <div>
                        <p className="font-bold">Testing Only — Sample / Demo Record</p>
                        <p className="mt-0.5">
                          {advisorResult.sample_or_demo_reason || 'Sample product data.'} Not a genuine financial recommendation.
                        </p>
                      </div>
                    </div>
                  )}

                  {advisorResult.warranty_mismatch && (
                    <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      <div>
                        <p className="font-bold">Warranty Coverage Mismatch Detected</p>
                        <p className="mt-0.5">{advisorResult.warranty_check_note}</p>
                      </div>
                    </div>
                  )}

                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="text-xs text-slate-500">
                        Transparent Recommendation ({advisorResult.currency})
                      </p>
                      <h3 className="text-xl font-display font-bold text-navy-900 mt-0.5">
                        {advisorResult.recommendation}
                      </h3>
                      <p className="text-xs font-medium text-slate-600 mt-0.5">
                        {advisorResult.confidence_note}
                      </p>
                    </div>
                    <StatusBadge status={advisorResult.recommendation} />
                  </div>

                  <p className="text-sm text-slate-700">{advisorResult.explanation}</p>

                  <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-2">
                    <p className="font-bold text-navy-900">
                      Triggered Rule: <span className="font-medium text-slate-700">{advisorResult.decision_rule}</span>
                    </p>
                    {Array.isArray(advisorResult.signals_used) && advisorResult.signals_used.length > 0 && (
                      <div>
                        <p className="font-semibold text-slate-600 mb-1">Recorded Signals Evaluated:</p>
                        <ul className="list-disc pl-4 space-y-0.5 text-slate-600">
                          {advisorResult.signals_used.map((sig, i) => (
                            <li key={i}>{sig}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    {advisorResult.factors.map((f, idx) => (
                      <div
                        key={idx}
                        className="p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-xs flex justify-between gap-2"
                      >
                        <div>
                          <p className="font-semibold text-navy-900">{f.label}</p>
                          <p className="text-slate-500">{f.weight_note}</p>
                        </div>
                        <span className="font-mono font-semibold text-navy-900 shrink-0 text-right">
                          {f.value}
                        </span>
                      </div>
                    ))}
                  </div>

                  <p className="text-[11px] text-slate-500 flex items-start gap-1.5">
                    <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>{advisorResult.disclaimer}</span>
                  </p>
                </div>
              )}
            </div>

            {/* Indicative Resale Estimator */}
            <div className="space-y-5">
              <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
                <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2 mb-4">
                  <DollarSign className="w-4 h-4 text-iris-600" />
                  Indicative Resale Estimator
                </h2>
                <p className="text-xs text-slate-500 mb-4">
                  Computes an indicative range in <strong>{productCurrency}</strong> ONLY when purchase/reference price and a valid purchase date exist. Never presents mathematical depreciation as a live market price.
                </p>

                <form onSubmit={handleResaleEstimate} className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Current Condition
                      </label>
                      <select
                        value={resaleCondition}
                        onChange={(e) => setResaleCondition(e.target.value)}
                        className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm bg-white"
                      >
                        <option value="Excellent">Excellent</option>
                        <option value="Good">Good</option>
                        <option value="Fair">Fair</option>
                        <option value="Needs Repair">Needs Repair</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Reference New Price ({currencySymbol} {productCurrency}, optional)
                      </label>
                      <input
                        type="number"
                        min="0.01"
                        step="0.01"
                        value={referenceMarketPrice}
                        onChange={(e) => setReferenceMarketPrice(e.target.value)}
                        placeholder={
                          selectedProduct?.purchase_price != null
                            ? `Uses ${formatCurrency(selectedProduct.purchase_price, productCurrency)}`
                            : 'Uses recorded purchase price'
                        }
                        className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm"
                      />
                    </div>
                  </div>

                  <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
                    <input
                      type="checkbox"
                      checked={includeAccessories}
                      onChange={(e) => setIncludeAccessories(e.target.checked)}
                      className="rounded border-slate-300"
                    />
                    Original box & accessories included
                  </label>

                  <button
                    type="submit"
                    disabled={estimatingResale}
                    className="w-full py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-iris-600 text-white text-sm font-semibold hover:opacity-95 disabled:opacity-60"
                  >
                    {estimatingResale ? 'Estimating...' : 'Compute Indicative Range'}
                  </button>
                </form>
              </div>

              {resaleResult && (
                <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card space-y-4 animate-fade-up">
                  {resaleResult.is_sample_or_demo && (
                    <div className="p-3.5 rounded-xl bg-indigo-50 border border-indigo-200 text-xs text-indigo-950 flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                      <div>
                        <p className="font-bold">Testing Only — Sample / Demo Valuation</p>
                        <p className="mt-0.5">
                          Generated from sample/demo records; not a verified or live market valuation.
                        </p>
                      </div>
                    </div>
                  )}

                  {!resaleResult.sufficient_data ? (
                    <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                      <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      <div>
                        <p className="font-bold">Insufficient Data for Resale Estimate</p>
                        <p className="mt-1">
                          Missing: {resaleResult.missing_fields.join(', ')}. {resaleResult.disclaimer}
                        </p>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="p-4 rounded-xl bg-indigo-50/70 border border-indigo-200 text-center">
                        <p className="text-xs font-semibold text-indigo-700 uppercase tracking-wider">
                          Indicative Resale Range ({resaleResult.currency})
                        </p>
                        <p className="mt-1 text-2xl font-display font-extrabold text-navy-900">
                          {formatCurrency(resaleResult.indicative_low, resaleResult.currency)} –{' '}
                          {formatCurrency(resaleResult.indicative_high, resaleResult.currency)}
                        </p>
                        <p className="text-xs text-slate-500 mt-0.5">
                          Midpoint: {formatCurrency(resaleResult.indicative_midpoint, resaleResult.currency)}
                        </p>
                      </div>

                      <div>
                        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                          Calculation Assumptions
                        </h4>
                        <ul className="space-y-1.5 text-xs text-slate-600 list-disc pl-4">
                          {resaleResult.assumptions.map((a, i) => (
                            <li key={i}>{a}</li>
                          ))}
                        </ul>
                      </div>

                      <p className="text-[11px] text-slate-500 italic">{resaleResult.disclaimer}</p>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
