import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Fingerprint, CheckCircle2, Clock, ShieldCheck, Lock } from 'lucide-react';
import PublicLayout from '../layouts/PublicLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import { passportApi, getErrorMessage } from '../services/api';

export default function PublicPassportPage() {
  const { shareToken } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    passportApi
      .getPublic(shareToken)
      .then(setData)
      .catch((err) => setError(getErrorMessage(err, 'Shared passport not found or disabled.')))
      .finally(() => setLoading(false));
  }, [shareToken]);

  return (
    <PublicLayout>
      <div className="max-w-4xl mx-auto px-4 py-10">
        {loading ? (
          <LoadingSpinner label="Loading shared Digital Product Passport..." />
        ) : error ? (
          <div className="bg-white rounded-2xl border border-slate-200 p-10 text-center shadow-card">
            <Lock className="w-10 h-10 text-slate-400 mx-auto mb-3" />
            <h1 className="text-lg font-display font-bold text-navy-900">Passport Unavailable</h1>
            <p className="mt-2 text-sm text-slate-600">{error}</p>
            <Link
              to="/"
              className="mt-5 inline-block px-5 py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold"
            >
              Return Home
            </Link>
          </div>
        ) : (
          <div className="space-y-6 animate-fade-up">
            <div className="p-3.5 rounded-xl bg-brand-50 border border-brand-200 text-brand-900 text-xs flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-brand-600 shrink-0" />
              <span>{data.privacy_notice}</span>
            </div>

            <div className="bg-gradient-to-br from-navy-900 via-navy-800 to-brand-900 text-white rounded-2xl p-6 shadow-elevated">
              <div className="flex flex-wrap items-center gap-2 mb-3">
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/10 font-mono text-xs text-brand-200">
                  <Fingerprint className="w-3.5 h-3.5" />
                  {data.product.product_uid}
                </span>
                <StatusBadge status={data.product.warranty_status} />
                <StatusBadge status={data.product.health_grade} />
              </div>

              <h1 className="text-2xl sm:text-3xl font-display font-bold">
                {data.product.brand} {data.product.name}
              </h1>

              <div className="mt-5 grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs border-t border-white/15 pt-4">
                <div>
                  <p className="text-slate-300">Model</p>
                  <p className="font-semibold mt-0.5">{data.product.model_number || '—'}</p>
                </div>
                <div>
                  <p className="text-slate-300">Serial (Masked)</p>
                  <p className="font-mono mt-0.5">{data.product.masked_serial_number || '—'}</p>
                </div>
                <div>
                  <p className="text-slate-300">Health Index</p>
                  <p className="font-semibold mt-0.5">{data.product.health_score}/100</p>
                </div>
                <div>
                  <p className="text-slate-300">Ownership Transfers</p>
                  <p className="font-semibold mt-0.5">{data.transfers_count}</p>
                </div>
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-card">
              <h2 className="text-base font-display font-bold text-navy-900 mb-4">
                Public Lifecycle Timeline
              </h2>
              {data.events.length === 0 ? (
                <p className="text-sm text-slate-500">No public non-sensitive events recorded.</p>
              ) : (
                <div className="space-y-4">
                  {data.events.map((ev, i) => (
                    <div key={i} className="relative pl-6 pb-4 border-l-2 border-slate-200 last:pb-0">
                      <span
                        className={`w-3 h-3 rounded-full absolute -left-[7px] top-1.5 ${
                          ev.is_verified ? 'bg-emerald-500' : 'bg-brand-500'
                        }`}
                      />
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-semibold uppercase px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                            {ev.event_type}
                          </span>
                          {ev.is_verified ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                              <CheckCircle2 className="w-3 h-3" /> Verified
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[11px] text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full">
                              <Clock className="w-3 h-3" /> Recorded
                            </span>
                          )}
                        </div>
                        <span className="text-xs text-slate-400">
                          {new Date(ev.event_date).toLocaleDateString()}
                        </span>
                      </div>
                      <h3 className="mt-1.5 text-sm font-semibold text-navy-900">{ev.title}</h3>
                      {ev.description && <p className="mt-1 text-xs text-slate-600">{ev.description}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </PublicLayout>
  );
}
