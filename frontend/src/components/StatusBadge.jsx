import React from 'react';

const STYLES = {
  Active: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Healthy: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Approved: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Resolved: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Verified: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Accepted: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Completed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Repair: 'bg-emerald-50 text-emerald-700 border-emerald-200',

  'Expiring Soon': 'bg-amber-50 text-amber-700 border-amber-200',
  Monitor: 'bg-amber-50 text-amber-700 border-amber-200',
  'Under Review': 'bg-amber-50 text-amber-700 border-amber-200',
  Pending: 'bg-amber-50 text-amber-700 border-amber-200',
  'Evaluate Carefully': 'bg-amber-50 text-amber-700 border-amber-200',
  warning: 'bg-amber-50 text-amber-700 border-amber-200',

  Expired: 'bg-rose-50 text-rose-700 border-rose-200',
  'Attention Needed': 'bg-rose-50 text-rose-700 border-rose-200',
  Rejected: 'bg-rose-50 text-rose-700 border-rose-200',
  Replace: 'bg-rose-50 text-rose-700 border-rose-200',
  urgent: 'bg-rose-50 text-rose-700 border-rose-200',

  Submitted: 'bg-brand-50 text-brand-700 border-brand-200',
  Draft: 'bg-slate-100 text-slate-700 border-slate-200',
  Cancelled: 'bg-slate-100 text-slate-600 border-slate-200',
  Unknown: 'bg-slate-100 text-slate-600 border-slate-200',
  Unverified: 'bg-slate-100 text-slate-600 border-slate-200',
  info: 'bg-brand-50 text-brand-700 border-brand-200',
};

export default function StatusBadge({ status, className = '' }) {
  const style = STYLES[status] || 'bg-slate-100 text-slate-700 border-slate-200';
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${style} ${className}`}
    >
      {status}
    </span>
  );
}
