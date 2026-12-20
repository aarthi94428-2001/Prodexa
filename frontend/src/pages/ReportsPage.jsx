import React, { useEffect, useState } from 'react';
import { Download, BarChart3 } from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from 'recharts';
import DashboardLayout from '../layouts/DashboardLayout';
import StatCard from '../components/StatCard';
import LoadingSpinner from '../components/LoadingSpinner';
import { reportsApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';

export default function ReportsPage() {
  const { addToast } = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    reportsApi
      .dashboard()
      .then(setData)
      .catch((err) => addToast(getErrorMessage(err), 'error'))
      .finally(() => setLoading(false));
  }, [addToast]);

  const handleExportCsv = async () => {
    try {
      const blob = await reportsApi.exportCsv();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'prodexa_lifecycle_report.csv';
      a.click();
      URL.revokeObjectURL(url);
      addToast('Lifecycle CSV report downloaded.', 'success');
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  return (
    <DashboardLayout
      title="Lifecycle Reports & Exports"
      subtitle="Asset valuation, repair & maintenance spend, and downloadable portfolio records"
    >
      {loading ? (
        <LoadingSpinner label="Generating portfolio report..." />
      ) : !data ? null : (
        <div className="space-y-6">
          <div className="flex justify-end">
            <button
              onClick={handleExportCsv}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-navy-900 text-white text-xs sm:text-sm font-semibold hover:bg-navy-800 shadow-sm"
            >
              <Download className="w-4 h-4" />
              Export Portfolio CSV
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              title="Total Asset Value"
              value={`$${data.total_asset_value.toLocaleString()}`}
              subtitle="Sum of recorded purchase prices"
              icon={BarChart3}
              accent="brand"
            />
            <StatCard
              title="Cumulative Repair Spend"
              value={`$${data.total_repair_spend.toLocaleString()}`}
              subtitle={`Across ${data.total_repairs} logged repair(s)`}
              accent="amber"
            />
            <StatCard
              title="Warranty Coverage"
              value={`${data.active_warranties} Active`}
              subtitle={`${data.expired_warranties} expired • ${data.unknown_warranties} unspecified`}
              accent="emerald"
            />
            <StatCard
              title="Total Claims"
              value={data.total_claims}
              subtitle={`${data.open_claims} currently open`}
              accent="iris"
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <h2 className="text-base font-display font-bold text-navy-900 mb-1">
                Asset Value by Category
              </h2>
              <p className="text-xs text-slate-500 mb-4">Recorded purchase value distribution</p>
              {data.category_breakdown.length === 0 ? (
                <p className="text-sm text-slate-500 py-10 text-center">No category data yet.</p>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.category_breakdown}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="category" tick={{ fontSize: 12 }} />
                      <YAxis tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="total_value" name="Value ($)" fill="#4F46E5" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <h2 className="text-base font-display font-bold text-navy-900 mb-1">
                Monthly Repair vs. Maintenance Spend
              </h2>
              <p className="text-xs text-slate-500 mb-4">Historical service expenses</p>
              {data.monthly_service_costs.length === 0 ? (
                <p className="text-sm text-slate-500 py-10 text-center">
                  No repair or maintenance costs logged yet.
                </p>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.monthly_service_costs}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                      <YAxis tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Legend />
                      <Bar dataKey="repairs" name="Repairs ($)" fill="#F59E0B" radius={[6, 6, 0, 0]} />
                      <Bar dataKey="maintenance" name="Maintenance ($)" fill="#10B981" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
