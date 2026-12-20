import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Package,
  ShieldCheck,
  AlertTriangle,
  HeartPulse,
  Wrench,
  FileCheck2,
  ArrowRight,
  Clock,
  CheckCircle2,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  PieChart,
  Pie,
  Cell,
  CartesianGrid,
} from 'recharts';
import DashboardLayout from '../layouts/DashboardLayout';
import StatCard from '../components/StatCard';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import EmptyState from '../components/EmptyState';
import { reportsApi, getErrorMessage } from '../services/api';

const PIE_COLORS = ['#10B981', '#F59E0B', '#EF4444'];

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    reportsApi
      .dashboard()
      .then((res) => active && setData(res))
      .catch((err) => active && setError(getErrorMessage(err)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, []);

  return (
    <DashboardLayout
      title="Lifecycle Overview"
      subtitle="Live portfolio metrics, warranty status, and recent passport activity"
    >
      {loading ? (
        <LoadingSpinner label="Loading workspace analytics..." />
      ) : error ? (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-sm">
          {error}
        </div>
      ) : !data || data.total_products === 0 ? (
        <EmptyState
          icon={Package}
          title="No products registered yet"
          description="Scan a receipt or enter your first product manually to generate its Digital Product Passport, Health Score, and warranty reminders."
          action={
            <Link
              to="/products/new"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-navy-900 text-white text-sm font-semibold hover:bg-navy-800 transition"
            >
              Add Your First Product
              <ArrowRight className="w-4 h-4" />
            </Link>
          }
        />
      ) : (
        <div className="space-y-6">
          {/* KPI Row */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <StatCard
              title="Tracked Products"
              value={data.total_products}
              subtitle={`Portfolio value: $${data.total_asset_value.toLocaleString()}`}
              icon={Package}
              accent="brand"
            />
            <StatCard
              title="Active Warranties"
              value={data.active_warranties}
              subtitle={`${data.expiring_soon_warranties} expiring ≤30d • ${data.expired_warranties} expired`}
              icon={ShieldCheck}
              accent="emerald"
            />
            <StatCard
              title="Avg Health Score"
              value={`${data.average_health_score}/100`}
              subtitle={`${data.total_repairs} repairs • ${data.total_maintenance} maintenance`}
              icon={HeartPulse}
              accent="iris"
            />
            <StatCard
              title="Claims & Alerts"
              value={`${data.open_claims} / ${data.unread_alerts}`}
              subtitle="Open claims / unread alerts"
              icon={AlertTriangle}
              accent={data.unread_alerts > 0 ? 'amber' : 'brand'}
            />
          </div>

          {/* Charts Row */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-base font-display font-bold text-navy-900">
                    Products by Category
                  </h2>
                  <p className="text-xs text-slate-500">Asset distribution from recorded inventory</p>
                </div>
                <Link to="/reports" className="text-xs font-semibold text-brand-600 hover:text-brand-700">
                  View Full Reports →
                </Link>
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.category_breakdown}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="category" tick={{ fontSize: 12, fill: '#475569' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: '#475569' }} />
                    <Tooltip
                      contentStyle={{ borderRadius: 12, borderColor: '#cbd5e1', fontSize: 12 }}
                    />
                    <Bar dataKey="count" name="Products" fill="#3B82F6" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <h2 className="text-base font-display font-bold text-navy-900">Health Distribution</h2>
              <p className="text-xs text-slate-500 mb-3">Rule-based lifecycle status</p>
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.health_distribution}
                      dataKey="count"
                      nameKey="grade"
                      cx="50%"
                      cy="50%"
                      innerRadius={45}
                      outerRadius={75}
                      paddingAngle={4}
                    >
                      {data.health_distribution.map((entry, idx) => (
                        <Cell key={entry.grade} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="flex flex-wrap justify-center gap-3 text-xs">
                {data.health_distribution.map((item, idx) => (
                  <span key={item.grade} className="flex items-center gap-1.5 text-slate-600">
                    <span
                      className="w-2.5 h-2.5 rounded-full"
                      style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
                    />
                    {item.grade}: <strong>{item.count}</strong>
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* Upcoming Expiries & Recent Activity */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2">
                  <Clock className="w-4 h-4 text-amber-500" />
                  Upcoming Warranty Expiries (≤90 Days)
                </h2>
                <Link to="/alerts" className="text-xs font-semibold text-brand-600 hover:underline">
                  Manage Alerts
                </Link>
              </div>
              {data.upcoming_expiries.length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">
                  No warranties expiring in the next 90 days.
                </p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {data.upcoming_expiries.map((item) => (
                    <Link
                      key={item.product_id}
                      to={`/products/${item.product_id}/passport`}
                      className="py-3 flex items-center justify-between hover:bg-slate-50 px-2 rounded-lg transition"
                    >
                      <div>
                        <p className="text-sm font-semibold text-navy-900">
                          {item.brand} {item.product_name}
                        </p>
                        <p className="text-xs text-slate-500 font-mono">{item.product_uid}</p>
                      </div>
                      <div className="text-right">
                        <StatusBadge status={item.days_remaining <= 30 ? 'Expiring Soon' : 'Active'} />
                        <p className="text-xs text-slate-500 mt-1">
                          {item.days_remaining}d left ({item.end_date})
                        </p>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2">
                  <FileCheck2 className="w-4 h-4 text-brand-600" />
                  Recent Passport Activity
                </h2>
                <Link to="/products" className="text-xs font-semibold text-brand-600 hover:underline">
                  All Products
                </Link>
              </div>
              {data.recent_activities.length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">No recent passport events.</p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {data.recent_activities.map((ev) => (
                    <Link
                      key={ev.id}
                      to={`/products/${ev.product_id}/passport`}
                      className="py-3 flex items-start justify-between gap-3 hover:bg-slate-50 px-2 rounded-lg transition"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-navy-900 truncate">{ev.title}</p>
                        <p className="text-xs text-slate-500 truncate">
                          {ev.product_name} • {new Date(ev.event_date).toLocaleDateString()}
                        </p>
                      </div>
                      <span className="shrink-0">
                        {ev.is_verified ? (
                          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                            <CheckCircle2 className="w-3 h-3" /> Verified
                          </span>
                        ) : (
                          <StatusBadge status="Unverified" />
                        )}
                      </span>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Quick Actions */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Link
              to="/products/new"
              className="p-4 rounded-2xl bg-navy-900 text-white flex items-center justify-between hover:bg-navy-800 transition"
            >
              <div>
                <p className="text-sm font-semibold">Scan Receipt / Add Product</p>
                <p className="text-xs text-slate-300 mt-0.5">OCR + AI extraction with review</p>
              </div>
              <ArrowRight className="w-4 h-4 text-brand-400" />
            </Link>
            <Link
              to="/claims"
              className="p-4 rounded-2xl bg-white border border-slate-200 flex items-center justify-between hover:border-brand-300 transition"
            >
              <div>
                <p className="text-sm font-semibold text-navy-900">Start Warranty Claim</p>
                <p className="text-xs text-slate-500 mt-0.5">Preliminary check & draft email</p>
              </div>
              <FileCheck2 className="w-4 h-4 text-brand-600" />
            </Link>
            <Link
              to="/repair-advisor"
              className="p-4 rounded-2xl bg-white border border-slate-200 flex items-center justify-between hover:border-brand-300 transition"
            >
              <div>
                <p className="text-sm font-semibold text-navy-900">Repair vs. Replace</p>
                <p className="text-xs text-slate-500 mt-0.5">Compare repair quote & age</p>
              </div>
              <Wrench className="w-4 h-4 text-iris-600" />
            </Link>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
