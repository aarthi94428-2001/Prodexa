import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { HeartPulse, AlertCircle, Lightbulb, ArrowRight } from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import EmptyState from '../components/EmptyState';
import { reportsApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';

export default function HealthInsightsPage() {
  const { addToast } = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    reportsApi
      .healthInsights()
      .then(setData)
      .catch((err) => addToast(getErrorMessage(err), 'error'))
      .finally(() => setLoading(false));
  }, [addToast]);

  return (
    <DashboardLayout
      title="Product Health Insights"
      subtitle="Transparent rule-based lifecycle scoring from age, condition, repairs, and maintenance"
    >
      {loading ? (
        <LoadingSpinner label="Computing health factors..." />
      ) : !data || data.products.length === 0 ? (
        <EmptyState
          icon={HeartPulse}
          title="No products to analyze yet"
          description="Register a product to view its transparent Health Score factors and maintenance recommendations."
          action={
            <Link
              to="/products/new"
              className="px-4 py-2 rounded-xl bg-navy-900 text-white text-sm font-semibold"
            >
              Add Product
            </Link>
          }
        />
      ) : (
        <div className="space-y-6">
          <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 flex items-start gap-3 text-xs text-amber-900">
            <AlertCircle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Rule-Based Scoring Transparency Notice</p>
              <p className="mt-0.5">
                Prodexa Health Scores (portfolio average: <strong>{data.average_score}/100</strong>)
                are deterministic estimates computed strictly from recorded age, reported condition,
                logged repairs, open claims, and maintenance logs. They never claim to diagnose
                actual physical hardware condition.
              </p>
            </div>
          </div>

          <div className="space-y-5">
            {data.products.map((item) => (
              <div
                key={item.product_id}
                className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-100 pb-4">
                  <div>
                    <div className="flex items-center gap-2.5">
                      <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                        {item.product_uid}
                      </span>
                      <StatusBadge status={item.health_grade} />
                    </div>
                    <h2 className="mt-2 text-lg font-display font-bold text-navy-900">
                      {item.brand} {item.name}
                    </h2>
                    <p className="text-xs text-slate-500">{item.breakdown.explanation}</p>
                  </div>
                  <div className="flex items-center gap-4">
                    <div className="text-right">
                      <p className="text-xs text-slate-400">Health Score</p>
                      <p className="text-3xl font-display font-extrabold text-navy-900">
                        {item.health_score}
                        <span className="text-sm font-normal text-slate-400">/100</span>
                      </p>
                    </div>
                    <Link
                      to={`/products/${item.product_id}/passport`}
                      className="p-2.5 rounded-xl bg-brand-50 text-brand-700 hover:bg-brand-100 transition"
                      title="Open Product Passport"
                    >
                      <ArrowRight className="w-4 h-4" />
                    </Link>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-1 lg:grid-cols-2 gap-5">
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2.5">
                      Score Factors (Base {item.breakdown.base_score})
                    </h3>
                    <div className="space-y-2">
                      {item.breakdown.factors.map((f, idx) => (
                        <div
                          key={idx}
                          className="flex items-center justify-between gap-3 p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-xs"
                        >
                          <div>
                            <p className="font-semibold text-navy-900">{f.factor}</p>
                            <p className="text-slate-500">{f.detail}</p>
                          </div>
                          <span
                            className={`font-mono font-bold px-2 py-0.5 rounded ${
                              f.impact > 0
                                ? 'bg-emerald-50 text-emerald-700'
                                : f.impact < 0
                                ? 'bg-rose-50 text-rose-700'
                                : 'bg-slate-200/70 text-slate-600'
                            }`}
                          >
                            {f.impact > 0 ? `+${f.impact}` : f.impact}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2.5 flex items-center gap-1.5">
                      <Lightbulb className="w-3.5 h-3.5 text-amber-500" />
                      Actionable Maintenance Suggestions
                    </h3>
                    <ul className="space-y-2">
                      {item.breakdown.suggestions.map((s, idx) => (
                        <li
                          key={idx}
                          className="p-3 rounded-xl bg-brand-50/50 border border-brand-100 text-xs text-slate-700"
                        >
                          {s}
                        </li>
                      ))}
                    </ul>
                    <p className="mt-3 text-[11px] text-slate-400 italic">
                      {item.breakdown.limitations}
                    </p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
