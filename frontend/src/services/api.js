import axios from 'axios';

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('prodexa_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      const path = window.location.pathname;
      if (!['/login', '/register', '/'].includes(path) && !path.startsWith('/passport/')) {
        localStorage.removeItem('prodexa_token');
        localStorage.removeItem('prodexa_user');
      }
    }
    return Promise.reject(error);
  }
);

export const getErrorMessage = (err, fallback = 'Something went wrong. Please try again.') => {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => `${d.loc?.slice(-1)[0] || 'field'}: ${d.msg}`).join(', ');
  }
  return err?.message || fallback;
};

export const authApi = {
  register: (payload) => api.post('/auth/register', payload).then((r) => r.data),
  login: (payload) => api.post('/auth/login', payload).then((r) => r.data),
  me: () => api.get('/auth/me').then((r) => r.data),
  changePassword: (payload) => api.post('/auth/change-password', payload).then((r) => r.data),
};

export const productsApi = {
  list: (params) => api.get('/products', { params }).then((r) => r.data),
  get: (id) => api.get(`/products/${id}`).then((r) => r.data),
  create: (payload) => api.post('/products', payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/products/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/products/${id}`).then((r) => r.data),
};

export const documentsApi = {
  scanReceipt: (file) => {
    const form = new FormData();
    form.append('file', file);
    return api
      .post('/documents/scan-receipt', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 60000,
      })
      .then((r) => r.data);
  },
  upload: (productId, docType, file) => {
    const form = new FormData();
    form.append('product_id', String(productId));
    form.append('doc_type', docType);
    form.append('file', file);
    return api
      .post('/documents/upload', form, { headers: { 'Content-Type': 'multipart/form-data' } })
      .then((r) => r.data);
  },
  listForProduct: (productId) => api.get(`/documents/product/${productId}`).then((r) => r.data),
  downloadBlob: (docId) =>
    api.get(`/documents/${docId}/download`, { responseType: 'blob' }).then((r) => r.data),
  remove: (docId) => api.delete(`/documents/${docId}`).then((r) => r.data),
};

export const passportApi = {
  get: (productId) => api.get(`/passport/product/${productId}`).then((r) => r.data),
  addEvent: (productId, payload) =>
    api.post(`/passport/product/${productId}/events`, payload).then((r) => r.data),
  toggleShare: (productId, shareEnabled) =>
    api.post(`/passport/product/${productId}/share`, { share_enabled: shareEnabled }).then((r) => r.data),
  transfer: (productId, payload) =>
    api.post(`/passport/product/${productId}/transfer`, payload).then((r) => r.data),
  pendingTransfers: () => api.get('/passport/transfers/pending').then((r) => r.data),
  acceptTransfer: (transferId) =>
    api.post(`/passport/transfers/${transferId}/accept`).then((r) => r.data),
  rejectTransfer: (transferId) =>
    api.post(`/passport/transfers/${transferId}/reject`).then((r) => r.data),
  cancelTransfer: (transferId) =>
    api.post(`/passport/transfers/${transferId}/cancel`).then((r) => r.data),
  getPublic: (shareToken) => api.get(`/passport/public/${shareToken}`).then((r) => r.data),
};

export const maintenanceApi = {
  list: (productId) => api.get(`/maintenance/product/${productId}`).then((r) => r.data),
  create: (productId, payload) =>
    api.post(`/maintenance/product/${productId}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/maintenance/${id}`).then((r) => r.data),
};

export const repairsApi = {
  list: (productId) => api.get(`/repairs/product/${productId}`).then((r) => r.data),
  create: (productId, payload) =>
    api.post(`/repairs/product/${productId}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/repairs/${id}`).then((r) => r.data),
};

export const claimsApi = {
  analyze: (payload) => api.post('/claims/analyze', payload).then((r) => r.data),
  list: () => api.get('/claims').then((r) => r.data),
  get: (id) => api.get(`/claims/${id}`).then((r) => r.data),
  history: (id) => api.get(`/claims/${id}/history`).then((r) => r.data),
  create: (payload) => api.post('/claims', payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/claims/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/claims/${id}`).then((r) => r.data),
};

export const advisorApi = {
  repairVsReplace: (payload) => api.post('/advisor/repair-vs-replace', payload).then((r) => r.data),
  resaleEstimate: (payload) => api.post('/advisor/resale-estimate', payload).then((r) => r.data),
};

export const alertsApi = {
  list: (includeDismissed = false) =>
    api.get('/alerts', { params: { include_dismissed: includeDismissed } }).then((r) => r.data),
  getPreferences: () => api.get('/alerts/preferences').then((r) => r.data),
  create: (payload) => api.post('/alerts', payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/alerts/${id}`, payload).then((r) => r.data),
  sync: (remindDaysBefore = 30) =>
    api.post('/alerts/sync', null, { params: { remind_days_before: remindDaysBefore } }).then((r) => r.data),
  checkRecalls: () => api.get('/alerts/recalls').then((r) => r.data),
};

export const reportsApi = {
  dashboard: () => api.get('/reports/dashboard').then((r) => r.data),
  healthInsights: () => api.get('/reports/health-insights').then((r) => r.data),
  exportCsv: () => api.get('/reports/export/csv', { responseType: 'blob' }).then((r) => r.data),
};

export const adminApi = {
  stats: () => api.get('/admin/stats').then((r) => r.data),
  users: () => api.get('/admin/users').then((r) => r.data),
  updateUser: (id, payload) => api.patch(`/admin/users/${id}`, payload).then((r) => r.data),
  products: () => api.get('/admin/products').then((r) => r.data),
  productInspection: (productId) =>
    api.get(`/admin/products/${productId}/inspection`).then((r) => r.data),
  verifyEvent: (eventId, payload) =>
    api.post(`/admin/events/${eventId}/verify`, payload).then((r) => r.data),
  revokeEvent: (eventId, payload) =>
    api.post(`/admin/events/${eventId}/revoke`, payload).then((r) => r.data),
  verifyDocument: (documentId, payload) =>
    api.post(`/admin/documents/${documentId}/verify`, payload).then((r) => r.data),
  revokeDocument: (documentId, payload) =>
    api.post(`/admin/documents/${documentId}/revoke`, payload).then((r) => r.data),
  claims: () => api.get('/admin/claims').then((r) => r.data),
  moderateClaim: (id, payload) => api.patch(`/admin/claims/${id}`, payload).then((r) => r.data),
  auditLogs: () => api.get('/admin/audit-logs').then((r) => r.data),
};

export default api;
