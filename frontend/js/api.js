// Pure Vanilla JS Fetch API client for Deal Intelligence Agent
const API_BASE =
  window.location.port === '5173' ? 'http://127.0.0.1:8000' : '';

async function apiRequest(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || err.message || msg;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

window.API = {
  getDashboard: () => apiRequest('/api/dashboard'),
  listDeals: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v && v !== 'All') qs.set(k, v);
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiRequest(`/api/deals${suffix}`);
  },
  getDeal: (id) => apiRequest(`/api/deals/${id}`),
  createDeal: (data) => apiRequest('/api/deals', { method: 'POST', body: JSON.stringify(data) }),
  updateDeal: (id, data) => apiRequest(`/api/deals/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteDeal: (id) => apiRequest(`/api/deals/${id}`, { method: 'DELETE' }),
  analyzeDeal: (id) => apiRequest(`/api/deals/${id}/analyze`, { method: 'POST' }),
  preCallBriefing: (id) => apiRequest(`/api/deals/${id}/pre-call-briefing`, { method: 'POST' }),

  listCustomers: () => apiRequest('/api/customers'),
  getCustomerProfile: (id) => apiRequest(`/api/customers/${id}`),
  createCustomer: (data) => apiRequest('/api/customers', { method: 'POST', body: JSON.stringify(data) }),
  updateCustomer: (id, data) => apiRequest(`/api/customers/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteCustomer: (id) => apiRequest(`/api/customers/${id}`, { method: 'DELETE' }),

  listInteractions: () => apiRequest('/api/interactions'),
  createInteraction: (data) => apiRequest('/api/interactions', { method: 'POST', body: JSON.stringify(data) }),
  deleteInteraction: (id) => apiRequest(`/api/interactions/${id}`, { method: 'DELETE' }),

  listObjections: (status = 'All') =>
    apiRequest(`/api/objections${status && status !== 'All' ? `?status=${encodeURIComponent(status)}` : ''}`),
  getObjectionAnalytics: () => apiRequest('/api/objections/analytics'),
  updateObjection: (id, data) => apiRequest(`/api/objections/${id}`, { method: 'PUT', body: JSON.stringify(data) }),

  createStakeholder: (data) => apiRequest('/api/stakeholders', { method: 'POST', body: JSON.stringify(data) }),
  createFollowUp: (data) => apiRequest('/api/followups', { method: 'POST', body: JSON.stringify(data) }),
  updateFollowUp: (id, data) => apiRequest(`/api/followups/${id}`, { method: 'PUT', body: JSON.stringify(data) }),

  sendChat: (payload) => apiRequest('/api/chat', { method: 'POST', body: JSON.stringify(payload) }),
  sendVoiceQuery: (payload) => apiRequest('/api/voice/query', { method: 'POST', body: JSON.stringify(payload) }),
  listConversations: () => apiRequest('/api/conversations'),
  deleteConversation: (id) => apiRequest(`/api/conversations/${id}`, { method: 'DELETE' }),

  getSettings: () => apiRequest('/api/settings'),
  updateSettings: (data) => apiRequest('/api/settings', { method: 'PUT', body: JSON.stringify(data) }),
  updateUser: (data) => apiRequest('/api/settings/user', { method: 'PUT', body: JSON.stringify(data) }),
  testConnections: () => apiRequest('/api/settings/test', { method: 'POST' }),
};
