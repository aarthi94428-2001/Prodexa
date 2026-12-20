import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Bell, ShieldAlert, Check, Trash2, RefreshCw, Plus, ExternalLink, Info } from 'lucide-react';
import DashboardLayout from '../layouts/DashboardLayout';
import StatusBadge from '../components/StatusBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import EmptyState from '../components/EmptyState';
import { alertsApi, productsApi, getErrorMessage } from '../services/api';
import { useToast } from '../hooks/useToast';
import {
  DEFAULT_REMINDER_WINDOW_DAYS,
  hydrateReminderWindow,
  validateReminderWindow,
} from '../utils/alertWindow';
import { OFFICIAL_SAFETY_RESOURCES } from '../utils/safetyResources';

export default function AlertsPage() {
  const { addToast } = useToast();
  const [alerts, setAlerts] = useState([]);
  const [products, setProducts] = useState([]);
  const [recallInfo, setRecallInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [remindDays, setRemindDays] = useState(String(DEFAULT_REMINDER_WINDOW_DAYS));
  const [syncing, setSyncing] = useState(false);
  const [updatingAlertId, setUpdatingAlertId] = useState(null);
  const initializedWindowRef = useRef(false);

  const [newTitle, setNewTitle] = useState('');
  const [newMessage, setNewMessage] = useState('');
  const [newProductId, setNewProductId] = useState('');
  const [newTriggerDate, setNewTriggerDate] = useState('');

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [al, prefs, rec, prods] = await Promise.all([
        alertsApi.list(),
        alertsApi.getPreferences(),
        alertsApi.checkRecalls(),
        productsApi.list(),
      ]);
      setAlerts(al);
      setRecallInfo(rec);
      setProducts(prods);
      if (!initializedWindowRef.current) {
        setRemindDays(hydrateReminderWindow(prefs));
        initializedWindowRef.current = true;
      }
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSync = async () => {
    const check = validateReminderWindow(remindDays);
    if (!check.valid) {
      addToast(check.error, 'warning');
      return;
    }
    setSyncing(true);
    try {
      const res = await alertsApi.sync(check.days);
      setRemindDays(hydrateReminderWindow(res, check.days));
      addToast(res.message, 'success');
      await loadAll();
    } catch (err) {
      addToast(getErrorMessage(err, 'Failed to synchronize alerts.'), 'error');
    } finally {
      setSyncing(false);
    }
  };

  const handleMarkRead = async (alert) => {
    setUpdatingAlertId(alert.id);
    try {
      await alertsApi.update(alert.id, { is_read: true });
      addToast('Alert marked as read.', 'success');
      await loadAll();
    } catch (err) {
      addToast(getErrorMessage(err, 'Unable to mark alert as read.'), 'error');
    } finally {
      setUpdatingAlertId(null);
    }
  };

  const handleDismiss = async (alert) => {
    setUpdatingAlertId(alert.id);
    try {
      await alertsApi.update(alert.id, { is_dismissed: true });
      addToast('Alert dismissed.', 'success');
      await loadAll();
    } catch (err) {
      addToast(getErrorMessage(err, 'Unable to dismiss alert.'), 'error');
    } finally {
      setUpdatingAlertId(null);
    }
  };

  const handleCreateReminder = async (e) => {
    e.preventDefault();
    try {
      await alertsApi.create({
        product_id: newProductId ? Number(newProductId) : null,
        alert_type: 'maintenance_due',
        severity: 'info',
        title: newTitle,
        message: newMessage,
        trigger_date: newTriggerDate ? new Date(newTriggerDate).toISOString() : null,
        remind_days_before: Number(remindDays || 30),
      });
      addToast('Custom reminder created.', 'success');
      setNewTitle('');
      setNewMessage('');
      loadAll();
    } catch (err) {
      addToast(getErrorMessage(err), 'error');
    }
  };

  return (
    <DashboardLayout
      title="Alerts & Official Recall Checks"
      subtitle="Configurable warranty expiry reminders and verified-source recall status"
    >
      {loading ? (
        <LoadingSpinner label="Loading alerts and recall status..." />
      ) : (
        <div className="space-y-6">
          {/* Verified Official Recall Matches (shown only when a live official feed is active) */}
          {recallInfo?.configured && recallInfo?.status === 'checked' && (
            <div className="rounded-2xl border p-5 flex items-start gap-3 bg-emerald-50 border-emerald-200 text-emerald-900">
              <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5 text-navy-700" />
              <div className="text-xs sm:text-sm">
                <p className="font-bold">Official Recall Verification: Connected</p>
                <p className="mt-1 text-slate-600">{recallInfo.message}</p>
                {recallInfo.alerts?.length > 0 && (
                  <ul className="mt-3 space-y-1.5">
                    {recallInfo.alerts.map((r, i) => (
                      <li key={i} className="p-2 rounded bg-white border border-slate-200 text-xs">
                        <strong>{r.product_name}</strong>: {r.title} ({r.recall_id})
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          {/* Sync & Custom Reminder Controls */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2">
                  <Bell className="w-4 h-4 text-brand-600" />
                  Active Alerts ({alerts.length})
                </h2>
                <div className="flex items-center gap-2">
                  <label className="text-xs text-slate-500">Window (days):</label>
                  <input
                    type="number"
                    min="1"
                    max="365"
                    value={remindDays}
                    onChange={(e) => setRemindDays(e.target.value)}
                    className="w-16 px-2 py-1 rounded-lg border border-slate-300 text-xs"
                  />
                  <button
                    onClick={handleSync}
                    disabled={syncing}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800 disabled:opacity-60"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
                    {syncing ? 'Syncing...' : 'Sync'}
                  </button>
                </div>
              </div>

              {alerts.length === 0 ? (
                <EmptyState
                  icon={Bell}
                  title="No active alerts"
                  description="Your warranties are either healthy outside the reminder window or dismissed."
                />
              ) : (
                <div className="space-y-3">
                  {alerts.map((a) => (
                    <div
                      key={a.id}
                      className={`p-4 rounded-xl border transition ${
                        a.is_read
                          ? 'bg-slate-50 border-slate-200 opacity-80'
                          : 'bg-white border-brand-200 shadow-sm'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2">
                            <StatusBadge status={a.severity} />
                            <span className="text-[11px] font-medium text-slate-400">
                              {a.source_name || a.alert_type}
                            </span>
                          </div>
                          <h3 className="mt-1.5 text-sm font-bold text-navy-900">{a.title}</h3>
                          <p className="mt-1 text-xs text-slate-600">{a.message}</p>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {!a.is_read && (
                            <button
                              type="button"
                              disabled={updatingAlertId === a.id}
                              onClick={() => handleMarkRead(a)}
                              className="p-1.5 rounded-lg text-emerald-600 hover:bg-emerald-50 disabled:opacity-50"
                              title="Mark read"
                            >
                              <Check className="w-4 h-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={updatingAlertId === a.id}
                            onClick={() => handleDismiss(a)}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 disabled:opacity-50"
                            title="Dismiss"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card h-fit">
              <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2 mb-4">
                <Plus className="w-4 h-4 text-brand-600" />
                Create Custom Reminder
              </h2>
              <form onSubmit={handleCreateReminder} className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Product (optional)
                  </label>
                  <select
                    value={newProductId}
                    onChange={(e) => setNewProductId(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm bg-white"
                  >
                    <option value="">General Reminder</option>
                    {products.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.brand} {p.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Title *</label>
                  <input
                    type="text"
                    required
                    value={newTitle}
                    onChange={(e) => setNewTitle(e.target.value)}
                    placeholder="e.g. Descale espresso machine"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Message *</label>
                  <textarea
                    required
                    rows={2}
                    value={newMessage}
                    onChange={(e) => setNewMessage(e.target.value)}
                    placeholder="Reminder notes..."
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Target Date</label>
                  <input
                    type="date"
                    value={newTriggerDate}
                    onChange={(e) => setNewTriggerDate(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="w-full py-2.5 rounded-xl bg-brand-600 text-white text-sm font-semibold hover:bg-brand-700"
                >
                  Save Reminder
                </button>
              </form>
            </div>
          </div>

          {/* Official Product Safety Resources (Informational Only) */}
          <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-card space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
              <div className="min-w-0">
                <h2 className="text-base font-display font-bold text-navy-900 flex items-center gap-2">
                  <Info className="w-4 h-4 text-brand-600 shrink-0" />
                  Official Product Safety Resources
                </h2>
                <p className="text-xs text-slate-500 mt-1">
                  Informational official resources only — provided for manual reference and{' '}
                  <strong className="text-slate-700">not</strong> automated product-specific recall verification.
                </p>
              </div>
              <span className="inline-flex items-center self-start shrink-0 px-2.5 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-[11px] font-medium text-slate-600">
                {recallInfo?.configured && recallInfo?.status === 'checked'
                  ? 'Automated Recall Verification: Connected'
                  : recallInfo?.configured
                  ? 'Automated Recall Verification: Unavailable'
                  : 'Automated Recall Verification: Not Configured'}
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {OFFICIAL_SAFETY_RESOURCES.map((res) => (
                <div
                  key={res.id}
                  className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 flex flex-col justify-between gap-3"
                >
                  <div>
                    <h3 className="text-sm font-bold text-navy-900">{res.organization}</h3>
                    <p className="mt-1 text-xs text-slate-600 leading-relaxed">{res.purpose}</p>
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-200/70">
                    <span className="text-[11px] font-mono text-slate-500 truncate">{res.url}</span>
                    <a
                      href={res.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-slate-300 text-xs font-semibold text-brand-700 hover:bg-brand-50 hover:border-brand-300 transition shrink-0"
                    >
                      Visit {res.shortName}
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
