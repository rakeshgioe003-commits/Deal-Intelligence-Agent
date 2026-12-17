// Deal Intelligence Agent — Pure Vanilla JavaScript Application
(function () {
  const STAGES = ['Lead', 'Qualification', 'Proposal', 'Negotiation', 'Closed Won', 'Closed Lost'];
  const INTERACTION_TYPES = ['Meeting', 'Phone Call', 'Email Summary', 'Customer Feedback', 'Objection', 'Follow-Up', 'Proposal Update'];
  const SUGGESTED_CHAT_QUESTIONS = [
    'Summarize all my active deals.',
    'Which deals are at risk?',
    'What happened in my last customer meeting?',
    'What objections did this customer raise?',
    'Which competitor is the customer considering?',
    'Prepare me for my next meeting.',
    'What pricing did we discuss?',
    'What should I do next?',
    'Which customers need follow-up?',
  ];
  const VOICE_COMMANDS = [
    'Summarize my active deals.',
    'Tell me about ABC Technologies.',
    "What was the customer's last objection?",
    'Prepare me for my next meeting.',
    'Which deals need immediate attention?',
    'What should I discuss with this customer?',
    'What should I do next?',
  ];

  const state = {
    tab: 'dashboard',
    dashboard: null,
    deals: [],
    customers: [],
    interactions: [],
    settings: null,
    selectedDealId: null,
    selectedDealDetail: null,
    selectedCustomerId: null,
    selectedCustomerProfile: null,
    dealFilters: { search: '', stage: 'All', risk: 'All', sort: 'updated' },
    interactionFilters: { search: '', type: 'All', dealId: 'All' },
    customerSearch: '',
    objections: [],
    objectionAnalytics: null,
    objectionStatusFilter: 'All',
    dealAnalysis: null,
    conversations: [],
    activeConvId: null,
    chatMessages: [],
    chatDealId: '',
    chatLoading: false,
    voiceDealId: '',
    voiceLanguage: 'en-US',
    voiceReply: '',
    voiceMeta: {},
    testResults: null,
  };

  const esc = (str) =>
    String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');

  const money = (v) =>
    new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(Number(v) || 0);

  const todayIso = () => new Date().toISOString().slice(0, 10);

  function stagePill(stage) {
    const map = {
      'Closed Won': 'pill-emerald',
      'Closed Lost': 'pill-rose',
      Negotiation: 'pill-sky',
      Proposal: 'pill-indigo',
      Qualification: 'pill-amber',
      Lead: 'pill-slate',
    };
    return `<span class="pill ${map[stage] || 'pill-slate'}">${esc(stage)}</span>`;
  }

  function riskPill(risk, score) {
    const cls = risk === 'High' ? 'pill-rose' : risk === 'Medium' ? 'pill-amber' : 'pill-emerald';
    const suffix = score !== undefined ? ` (${score})` : '';
    return `<span class="pill ${cls}">${esc(risk)} Risk${suffix}</span>`;
  }

  function showToast(msg) {
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(window.__toastTimer);
    window.__toastTimer = setTimeout(() => el.classList.add('hidden'), 2600);
  }

  function openModal(html) {
    const root = document.getElementById('modal-root');
    const card = document.getElementById('modal-card');
    card.innerHTML = html;
    root.classList.remove('hidden');
  }

  function closeModal() {
    document.getElementById('modal-root').classList.add('hidden');
    document.getElementById('modal-card').innerHTML = '';
  }

  async function refreshAll() {
    const [dash, deals, customers, interactions, settings] = await Promise.all([
      API.getDashboard(),
      API.listDeals(),
      API.listCustomers(),
      API.listInteractions(),
      API.getSettings(),
    ]);
    state.dashboard = dash;
    state.deals = deals;
    state.customers = customers;
    state.interactions = interactions;
    state.settings = settings;

    if (state.selectedDealId) {
      try {
        state.selectedDealDetail = await API.getDeal(state.selectedDealId);
      } catch (_) {
        state.selectedDealId = null;
        state.selectedDealDetail = null;
      }
    }
    if (state.selectedCustomerId) {
      try {
        state.selectedCustomerProfile = await API.getCustomerProfile(state.selectedCustomerId);
      } catch (_) {
        state.selectedCustomerId = null;
        state.selectedCustomerProfile = null;
      }
    }

    updateChrome();
    renderPage();
  }

  function updateChrome() {
    const s = state.settings;
    if (s) {
      const aiBadge = document.getElementById('sidebar-ai-badge');
      aiBadge.textContent = s.resolved_provider === 'gemini' ? 'Gemini Live' : 'Demo Mode';
      aiBadge.className = `pill ${s.resolved_provider === 'gemini' ? 'pill-emerald' : 'pill-amber'}`;

      const memBadge = document.getElementById('sidebar-memory-badge');
      memBadge.textContent = s.hindsight_configured ? 'Hindsight + DB' : 'SQLite Fallback';
      memBadge.className = `pill ${s.hindsight_configured ? 'pill-sky' : 'pill-slate'}`;

      document.getElementById('user-initials').textContent = s.user?.avatar_initials || 'AR';
      document.getElementById('user-name-label').textContent = s.user?.name || 'Alex Rivera';
      document.getElementById('user-role-label').textContent = s.user?.role || 'Account Executive';

      const banner = document.getElementById('warning-banner');
      if (s.startup_warnings && s.startup_warnings.length > 0 && state.tab !== 'settings') {
        document.getElementById('warning-banner-text').innerHTML =
          `<strong>Configuration Notice:</strong> ${esc(s.startup_warnings.join(' '))}`;
        banner.classList.remove('hidden');
      } else {
        banner.classList.add('hidden');
      }
    }

    // Notifications count
    const alerts = state.deals.filter(
      (d) =>
        d.stage !== 'Closed Won' &&
        d.stage !== 'Closed Lost' &&
        (d.risk_status === 'High' || d.unresolved_objections > 0)
    );
    const notifCount = document.getElementById('notif-count');
    if (alerts.length > 0) {
      notifCount.textContent = String(Math.min(9, alerts.length));
      notifCount.classList.remove('hidden');
    } else {
      notifCount.classList.add('hidden');
    }

    // Active nav item
    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tab === state.tab);
    });
  }

  function navigate(tab) {
    state.tab = tab;
    document.getElementById('sidebar').classList.remove('open');
    document.getElementById('sidebar-backdrop').classList.add('hidden');
    updateChrome();
    renderPage();
  }

  async function renderPage() {
    const root = document.getElementById('page-content');
    switch (state.tab) {
      case 'dashboard':
        renderDashboard(root);
        break;
      case 'deals':
        renderDeals(root);
        break;
      case 'customers':
        renderCustomers(root);
        break;
      case 'interactions':
        renderInteractions(root);
        break;
      case 'intelligence':
        await renderIntelligence(root);
        break;
      case 'objections':
        await renderObjections(root);
        break;
      case 'chat':
        await renderChat(root);
        break;
      case 'voice':
        await renderVoice(root);
        break;
      case 'settings':
        renderSettings(root);
        break;
    }
  }

  // ==================== 1. DASHBOARD ====================
  function renderDashboard(root) {
    const d = state.dashboard;
    if (!d) {
      root.innerHTML = '<div class="card">Loading dashboard metrics...</div>';
      return;
    }
    const { kpis, charts, recent_interactions, upcoming_followups, ai_insights } = d;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Revenue Command Dashboard</h1>
          <p>Real-time SQLite pipeline metrics, Hindsight deal memories, and AI sales intelligence.</p>
        </div>
        <div style="display:flex;gap:8px;">
          <button class="btn btn-outline" id="dash-deals-btn">Manage Deals</button>
          <button class="btn btn-navy" id="dash-chat-btn">✨ Ask Deal Copilot</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-top"><span>Active Deals</span><span>💼</span></div>
          <div class="kpi-value">${kpis.total_active_deals}</div>
          <div class="kpi-sub">${kpis.unresolved_objections} open objections</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Won Deals</span><span>🏆</span></div>
          <div class="kpi-value">${kpis.won_deals}</div>
          <div class="kpi-sub">Closed Won</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Lost Deals</span><span>📉</span></div>
          <div class="kpi-value">${kpis.lost_deals}</div>
          <div class="kpi-sub">Retained for learning</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Deals at Risk</span><span>⚠️</span></div>
          <div class="kpi-value">${kpis.deals_at_risk}</div>
          <div class="kpi-sub">Medium & High risk</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Pipeline Value</span><span>💰</span></div>
          <div class="kpi-value">${money(kpis.total_pipeline_value)}</div>
          <div class="kpi-sub">${kpis.total_memories} stored memories</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span>Expected Revenue</span><span>📈</span></div>
          <div class="kpi-value">${money(kpis.expected_revenue)}</div>
          <div class="kpi-sub">Stage-weighted + Won</div>
        </div>
      </div>

      <div class="insights-banner">
        <div class="row-between">
          <strong style="font-size:13px;letter-spacing:.04em;text-transform:uppercase;">🧠 AI-Generated Sales Insights</strong>
          <span class="pill pill-sky">${kpis.hindsight_synced_memories}/${kpis.total_memories} Synced to Hindsight</span>
        </div>
        <div class="insights-grid">
          ${
            ai_insights.length
              ? ai_insights
                  .map(
                    (ins) => `
                  <div class="insight-box">
                    <h4>${esc(ins.title)}</h4>
                    <p>${esc(ins.description)}</p>
                  </div>`
                  )
                  .join('')
              : '<p style="font-size:13px;color:#cbd5e1;">Record interactions to surface automated deal patterns.</p>'
          }
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3 style="margin:0 0 4px;font-size:14px;color:var(--navy-900);">Sales Pipeline by Stage</h3>
          <p class="sub-meta" style="margin:0 0 12px;">Total deal value across stages</p>
          <div id="chart-pipeline" class="chart-wrap"></div>
        </div>
        <div class="card">
          <h3 style="margin:0 0 4px;font-size:14px;color:var(--navy-900);">Monthly Revenue & Expected Close</h3>
          <p class="sub-meta" style="margin:0 0 12px;">Closed Won vs Expected Pipeline by target month</p>
          <div id="chart-monthly" class="chart-wrap"></div>
        </div>
      </div>

      <div class="grid-3">
        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">Deal Stage Distribution</h3>
          <div id="chart-stages" class="chart-wrap"></div>
        </div>
        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">Won vs Lost vs Active</h3>
          <div id="chart-wonlost" class="chart-wrap"></div>
        </div>
        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">Deal Risk Distribution</h3>
          <div id="chart-risk" class="chart-wrap"></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="row-between" style="margin-bottom:12px;">
            <h3 style="margin:0;font-size:14px;color:var(--navy-900);">Recent Interactions</h3>
            <button class="link-btn" id="dash-inter-link">View Timeline →</button>
          </div>
          <div class="item-list">
            ${recent_interactions
              .map(
                (i) => `
              <div class="deal-card" data-open-deal="${i.deal_id}" style="padding:12px;">
                <div class="row-between">
                  <strong style="font-size:12.5px;color:var(--navy-900);">${esc(i.company_name)} • ${esc(i.interaction_type)}</strong>
                  <span style="font-size:11px;color:var(--muted);">${esc(i.interaction_date)}</span>
                </div>
                <div style="font-size:12px;color:#334155;margin-top:4px;">${esc(i.summary)}</div>
              </div>`
              )
              .join('')}
          </div>
        </div>

        <div class="card">
          <div class="row-between" style="margin-bottom:12px;">
            <h3 style="margin:0;font-size:14px;color:var(--navy-900);">Upcoming Follow-Ups</h3>
            <button class="link-btn" id="dash-fu-link">Open Deals →</button>
          </div>
          <div class="item-list">
            ${
              upcoming_followups.length
                ? upcoming_followups
                    .map(
                      (f) => `
                  <div class="deal-card" data-open-deal="${f.deal_id}" style="padding:12px;">
                    <div class="row-between">
                      <div>
                        <strong style="font-size:12.5px;color:var(--navy-900);">${esc(f.title)}</strong>
                        <div class="sub-meta">${esc(f.company_name)} — ${esc(f.deal_name)}</div>
                      </div>
                      <span class="pill pill-amber">⏰ ${esc(f.due_date)}</span>
                    </div>
                  </div>`
                    )
                    .join('')
                : '<div class="sub-meta">No pending follow-ups.</div>'
            }
          </div>
        </div>
      </div>
    `;

    Charts.renderBarChart(document.getElementById('chart-pipeline'), charts.sales_pipeline, {
      labelKey: 'stage',
      valueKey: 'value',
      isCurrency: true,
    });
    Charts.renderMonthlyRevenueChart(document.getElementById('chart-monthly'), charts.monthly_revenue);
    Charts.renderDonutChart(document.getElementById('chart-stages'), charts.deal_stage_distribution, {
      labelKey: 'stage',
      valueKey: 'count',
    });
    Charts.renderBarChart(document.getElementById('chart-wonlost'), charts.won_vs_lost, {
      labelKey: 'name',
      valueKey: 'count',
      colors: ['#10b981', '#f43f5e', '#1e3a8a'],
    });
    Charts.renderBarChart(document.getElementById('chart-risk'), charts.deal_risk_distribution, {
      labelKey: 'risk',
      valueKey: 'count',
      colors: (item) => (item.risk === 'High' ? '#f43f5e' : item.risk === 'Medium' ? '#f59e0b' : '#10b981'),
    });

    document.getElementById('dash-deals-btn').onclick = () => navigate('deals');
    document.getElementById('dash-chat-btn').onclick = () => navigate('chat');
    document.getElementById('dash-inter-link').onclick = () => navigate('interactions');
    document.getElementById('dash-fu-link').onclick = () => navigate('deals');
    root.querySelectorAll('[data-open-deal]').forEach((el) => {
      el.onclick = () => openDealDetailTab(Number(el.dataset.openDeal));
    });
  }

  async function openDealDetailTab(dealId) {
    state.selectedDealId = dealId;
    state.selectedDealDetail = await API.getDeal(dealId);
    navigate('deals');
  }

  // ==================== 2. DEALS ====================
  function renderDeals(root) {
    const f = state.dealFilters;
    const q = f.search.trim().toLowerCase();
    const filtered = state.deals
      .filter((d) => {
        if (f.stage !== 'All' && d.stage !== f.stage) return false;
        if (f.risk !== 'All' && d.risk_status !== f.risk) return false;
        if (!q) return true;
        return (
          d.name.toLowerCase().includes(q) ||
          d.company_name.toLowerCase().includes(q) ||
          d.customer_name.toLowerCase().includes(q) ||
          (d.competitors || '').toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        if (f.sort === 'value') return b.value - a.value;
        if (f.sort === 'risk') return b.risk_score - a.risk_score;
        return b.id - a.id;
      });

    const detail = state.selectedDealDetail;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Deals Pipeline</h1>
          <p>Manage deals, log interactions, inspect persistent memories, and prepare for customer calls.</p>
        </div>
        <button class="btn btn-navy" id="new-deal-btn">+ New Deal</button>
      </div>

      <div class="card toolbar">
        <input class="input" id="deal-search" value="${esc(f.search)}" placeholder="Search deal, company, customer, competitor..." />
        <select class="select" id="deal-stage-filter">
          <option value="All">Stage: All</option>
          ${STAGES.map((s) => `<option value="${s}" ${f.stage === s ? 'selected' : ''}>Stage: ${s}</option>`).join('')}
        </select>
        <select class="select" id="deal-risk-filter">
          <option value="All" ${f.risk === 'All' ? 'selected' : ''}>Risk: All</option>
          <option value="High" ${f.risk === 'High' ? 'selected' : ''}>High Risk</option>
          <option value="Medium" ${f.risk === 'Medium' ? 'selected' : ''}>Medium Risk</option>
          <option value="Low" ${f.risk === 'Low' ? 'selected' : ''}>Low Risk</option>
        </select>
        <select class="select" id="deal-sort">
          <option value="updated" ${f.sort === 'updated' ? 'selected' : ''}>Sort: Recent</option>
          <option value="value" ${f.sort === 'value' ? 'selected' : ''}>Sort: Highest Value</option>
          <option value="risk" ${f.sort === 'risk' ? 'selected' : ''}>Sort: Highest Risk</option>
        </select>
      </div>

      <div class="${detail ? 'split-layout' : ''}">
        <div class="item-list">
          ${
            filtered.length
              ? filtered
                  .map(
                    (d) => `
                <div class="deal-card ${state.selectedDealId === d.id ? 'selected' : ''}" data-deal-id="${d.id}">
                  <div class="row-between">
                    <div>
                      <div class="badges-row">
                        <strong style="font-size:15px;color:var(--navy-900);">${esc(d.name)}</strong>
                        ${stagePill(d.stage)}
                        ${riskPill(d.risk_status, d.risk_score)}
                      </div>
                      <div class="sub-meta">
                        ${esc(d.company_name)} • Contact: ${esc(d.customer_name)} • Owner: ${esc(d.sales_rep)}
                        ${d.competitors ? ` • Competitors: ${esc(d.competitors)}` : ''}
                      </div>
                    </div>
                    <div style="text-align:right;">
                      <strong style="font-size:16px;color:var(--navy-900);">${money(d.value)}</strong>
                      <div class="sub-meta">Close: ${esc(d.expected_closing_date || 'TBD')}</div>
                    </div>
                  </div>
                  <div class="card-footer">
                    <span style="color:var(--muted);">${d.interaction_count} interactions • ${d.memory_count} memories • ${d.unresolved_objections} open objections</span>
                    <div style="display:flex;gap:6px;" onclick="event.stopPropagation()">
                      <button class="btn btn-navy btn-sm" data-precall="${d.id}">📞 Prepare Call</button>
                      <button class="btn btn-sky-outline btn-sm" data-log-inter="${d.id}">+ Interaction</button>
                      <button class="btn btn-outline btn-sm" data-edit-deal="${d.id}">Edit</button>
                      <button class="btn btn-danger btn-sm" data-del-deal="${d.id}">Delete</button>
                    </div>
                  </div>
                </div>`
                  )
                  .join('')
              : '<div class="card sub-meta">No deals match your filter.</div>'
          }
        </div>

        ${
          detail
            ? `
          <div class="card" style="position:sticky;top:76px;max-height:82vh;overflow-y:auto;">
            <div class="row-between" style="border-bottom:1px solid var(--border);padding-bottom:12px;margin-bottom:14px;">
              <div>
                <h2 style="margin:0;font-size:18px;color:var(--navy-900);">${esc(detail.name)}</h2>
                <div class="sub-meta">${esc(detail.company_name)} • ${esc(detail.customer_name)} (${esc(detail.customer_email || 'No email')})</div>
              </div>
              <button class="btn btn-outline btn-sm" id="close-deal-detail">Close</button>
            </div>

            <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px;">
              <button class="btn btn-navy btn-sm" id="detail-precall-btn">📞 PREPARE FOR MY CALL</button>
              <button class="btn btn-sky btn-sm" id="detail-intel-btn">✨ AI Deal Intelligence</button>
              <button class="btn btn-sky-outline btn-sm" id="detail-chat-btn">🤖 Ask Copilot</button>
              <button class="btn btn-outline btn-sm" id="detail-inter-btn">+ Log Interaction</button>
            </div>

            <div style="background:#f8fafc;border:1px solid var(--border);border-radius:12px;padding:12px;font-size:12px;margin-bottom:16px;">
              <strong>Risk Assessment: ${esc(detail.risk_status)} (${detail.risk_score}/100)</strong>
              <div style="color:#475569;margin-top:4px;">${esc(detail.risk_reason)}</div>
            </div>

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Persistent AI Memory (${detail.memories.length})</h4>
            <div class="item-list" style="max-height:190px;overflow-y:auto;margin-bottom:16px;">
              ${detail.memories
                .map(
                  (m) => `
                <div style="padding:10px;border-radius:10px;border:1px solid #f1f5f9;background:#f8fafc;font-size:12px;">
                  <div class="row-between">
                    <strong>${esc(m.title)}</strong>
                    <span class="pill ${m.hindsight_synced ? 'pill-sky' : 'pill-slate'}">${m.hindsight_synced ? 'Hindsight + SQLite' : 'SQLite'}</span>
                  </div>
                  <div style="color:#334155;margin-top:4px;">${esc(m.content)}</div>
                </div>`
                )
                .join('')}
            </div>

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Interaction Timeline (${detail.interactions.length})</h4>
            <div class="item-list" style="margin-bottom:16px;">
              ${detail.interactions
                .map(
                  (i) => `
                <div style="padding:10px;border-radius:10px;border:1px solid var(--border);font-size:12px;">
                  <div class="row-between"><strong>${esc(i.interaction_type)} • ${esc(i.sentiment)}</strong><span class="sub-meta" style="margin:0;">${esc(i.interaction_date)}</span></div>
                  <div style="margin-top:4px;">${esc(i.summary)}</div>
                </div>`
                )
                .join('')}
            </div>

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Follow-Ups (${detail.followups.length})</h4>
            <div class="item-list" style="margin-bottom:10px;">
              ${detail.followups
                .map(
                  (fu) => `
                <div style="display:flex;align-items:center;justify-content:space-between;padding:8px 10px;border:1px solid #f1f5f9;border-radius:10px;font-size:12px;">
                  <label style="display:flex;align-items:center;gap:8px;cursor:pointer;">
                    <input type="checkbox" data-toggle-fu="${fu.id}" data-fu-status="${esc(fu.status)}" ${fu.status === 'Completed' ? 'checked' : ''} />
                    <span style="${fu.status === 'Completed' ? 'text-decoration:line-through;color:#94a3b8;' : ''}">${esc(fu.title)}</span>
                  </label>
                  <span class="sub-meta" style="margin:0;">${esc(fu.due_date)}</span>
                </div>`
                )
                .join('')}
            </div>
            <form id="quick-fu-form" style="display:flex;gap:6px;margin-bottom:16px;">
              <input class="input" id="quick-fu-title" placeholder="Add follow-up..." required />
              <input class="input" id="quick-fu-date" type="date" value="${todayIso()}" style="width:140px;" />
              <button class="btn btn-navy btn-sm" type="submit">Add</button>
            </form>

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Stakeholders (${detail.stakeholders.length})</h4>
            <div class="item-list" style="margin-bottom:10px;">
              ${detail.stakeholders
                .map(
                  (st) => `
                <div style="padding:8px 10px;border:1px solid #f1f5f9;border-radius:10px;font-size:12px;">
                  <strong>${esc(st.name)}</strong> ${st.role ? `— ${esc(st.role)}` : ''}
                  ${st.concerns ? `<div class="sub-meta">Concern: ${esc(st.concerns)}</div>` : ''}
                </div>`
                )
                .join('')}
            </div>
            <form id="quick-st-form" style="display:grid;grid-template-columns:1fr 1fr 1fr auto;gap:6px;">
              <input class="input" id="st-name" placeholder="Name" required />
              <input class="input" id="st-role" placeholder="Role (CFO)" />
              <input class="input" id="st-concerns" placeholder="Concerns" />
              <button class="btn btn-navy btn-sm" type="submit">+</button>
            </form>
          </div>`
            : ''
        }
      </div>
    `;

    document.getElementById('new-deal-btn').onclick = () => openDealModal(null);
    document.getElementById('deal-search').oninput = (e) => {
      state.dealFilters.search = e.target.value;
      renderDeals(root);
    };
    document.getElementById('deal-stage-filter').onchange = (e) => {
      state.dealFilters.stage = e.target.value;
      renderDeals(root);
    };
    document.getElementById('deal-risk-filter').onchange = (e) => {
      state.dealFilters.risk = e.target.value;
      renderDeals(root);
    };
    document.getElementById('deal-sort').onchange = (e) => {
      state.dealFilters.sort = e.target.value;
      renderDeals(root);
    };

    root.querySelectorAll('[data-deal-id]').forEach((el) => {
      el.onclick = () => openDealDetailTab(Number(el.dataset.dealId));
    });
    root.querySelectorAll('[data-precall]').forEach((el) => {
      el.onclick = () => openPreCallModal(Number(el.dataset.precall));
    });
    root.querySelectorAll('[data-log-inter]').forEach((el) => {
      el.onclick = () => openInteractionModal(Number(el.dataset.logInter));
    });
    root.querySelectorAll('[data-edit-deal]').forEach((el) => {
      el.onclick = () => {
        const deal = state.deals.find((d) => d.id === Number(el.dataset.editDeal));
        if (deal) openDealModal(deal);
      };
    });
    root.querySelectorAll('[data-del-deal]').forEach((el) => {
      el.onclick = async () => {
        const id = Number(el.dataset.delDeal);
        if (!confirm('Delete this deal and its history?')) return;
        await API.deleteDeal(id);
        if (state.selectedDealId === id) {
          state.selectedDealId = null;
          state.selectedDealDetail = null;
        }
        showToast('Deal deleted');
        await refreshAll();
      };
    });

    if (detail) {
      document.getElementById('close-deal-detail').onclick = () => {
        state.selectedDealId = null;
        state.selectedDealDetail = null;
        renderDeals(root);
      };
      document.getElementById('detail-precall-btn').onclick = () => openPreCallModal(detail.id);
      document.getElementById('detail-intel-btn').onclick = () => {
        state.selectedDealId = detail.id;
        navigate('intelligence');
      };
      document.getElementById('detail-chat-btn').onclick = () => {
        state.chatDealId = String(detail.id);
        navigate('chat');
      };
      document.getElementById('detail-inter-btn').onclick = () => openInteractionModal(detail.id);

      root.querySelectorAll('[data-toggle-fu]').forEach((chk) => {
        chk.onchange = async () => {
          const nextStatus = chk.dataset.fuStatus === 'Completed' ? 'Pending' : 'Completed';
          await API.updateFollowUp(Number(chk.dataset.toggleFu), { status: nextStatus });
          await refreshAll();
        };
      });
      document.getElementById('quick-fu-form').onsubmit = async (e) => {
        e.preventDefault();
        await API.createFollowUp({
          deal_id: detail.id,
          title: document.getElementById('quick-fu-title').value.trim(),
          due_date: document.getElementById('quick-fu-date').value,
          priority: 'High',
          status: 'Pending',
        });
        showToast('Follow-up added');
        await refreshAll();
      };
      document.getElementById('quick-st-form').onsubmit = async (e) => {
        e.preventDefault();
        await API.createStakeholder({
          deal_id: detail.id,
          customer_id: detail.customer_id,
          name: document.getElementById('st-name').value.trim(),
          role: document.getElementById('st-role').value.trim(),
          concerns: document.getElementById('st-concerns').value.trim(),
          influence_level: 'High',
        });
        showToast('Stakeholder added');
        await refreshAll();
      };
    }
  }

  // ==================== 3. CUSTOMERS ====================
  function renderCustomers(root) {
    const q = state.customerSearch.trim().toLowerCase();
    const filtered = state.customers.filter(
      (c) =>
        !q ||
        c.name.toLowerCase().includes(q) ||
        c.company_name.toLowerCase().includes(q) ||
        (c.industry || '').toLowerCase().includes(q)
    );
    const prof = state.selectedCustomerProfile;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Customer Memory Profiles</h1>
          <p>Persistent preferences, stakeholders, connected deals, and conversation history.</p>
        </div>
        <button class="btn btn-navy" id="add-cust-btn">+ Add Customer</button>
      </div>

      <div class="card toolbar">
        <input class="input" id="cust-search" value="${esc(state.customerSearch)}" placeholder="Search customers by name, company, industry..." />
      </div>

      <div class="${prof ? 'split-layout' : ''}">
        <div class="grid-2" style="${prof ? 'grid-template-columns:1fr;' : ''}">
          ${filtered
            .map(
              (c) => `
            <div class="deal-card ${state.selectedCustomerId === c.id ? 'selected' : ''}" data-cust-id="${c.id}">
              <div class="row-between">
                <div>
                  <strong style="font-size:15px;color:var(--navy-900);">${esc(c.name)}</strong>
                  <div style="font-size:12px;font-weight:600;color:var(--sky-600);margin-top:2px;">🏢 ${esc(c.company_name)}</div>
                </div>
                <div style="display:flex;gap:6px;" onclick="event.stopPropagation()">
                  <button class="btn btn-outline btn-sm" data-edit-cust="${c.id}">Edit</button>
                  <button class="btn btn-danger btn-sm" data-del-cust="${c.id}">Delete</button>
                </div>
              </div>
              <div class="sub-meta">${esc(c.email || 'No email')} • ${esc(c.phone || 'No phone')} • ${esc(c.location || '')}</div>
              ${c.preferences ? `<div style="margin-top:8px;padding:8px 10px;border-radius:10px;background:var(--navy-50);font-size:12px;"><strong>Preferences:</strong> ${esc(c.preferences)}</div>` : ''}
              <div class="card-footer">
                <span>${c.deal_count} deal(s) • ${c.interaction_count} interaction(s)</span>
                <strong style="color:var(--navy-900);">${money(c.total_deal_value)}</strong>
              </div>
            </div>`
            )
            .join('')}
        </div>

        ${
          prof
            ? `
          <div class="card" style="position:sticky;top:76px;max-height:82vh;overflow-y:auto;">
            <div class="row-between" style="border-bottom:1px solid var(--border);padding-bottom:12px;margin-bottom:14px;">
              <div>
                <h2 style="margin:0;font-size:18px;color:var(--navy-900);">${esc(prof.name)}</h2>
                <div class="sub-meta">${esc(prof.company_name)} • ${esc(prof.industry || 'Industry N/A')}</div>
              </div>
              <button class="btn btn-outline btn-sm" id="close-cust-prof">Close</button>
            </div>
            ${prof.preferences ? `<div style="padding:10px;border-radius:10px;background:var(--sky-50);border:1px solid #bae6fd;font-size:12px;margin-bottom:14px;"><strong>Preferences:</strong> ${esc(prof.preferences)}</div>` : ''}

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Connected Deals (${(prof.deals || []).length})</h4>
            <div class="item-list" style="margin-bottom:14px;">
              ${(prof.deals || [])
                .map(
                  (d) => `
                <div class="deal-card" data-open-deal="${d.id}" style="padding:10px;">
                  <div class="row-between"><strong>${esc(d.name)}</strong><strong>${money(d.value)}</strong></div>
                  <div class="sub-meta">${esc(d.stage)} • Risk: ${esc(d.risk_status)} (${d.risk_score}/100)</div>
                </div>`
                )
                .join('')}
            </div>

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Stakeholders (${(prof.stakeholders || []).length})</h4>
            <div class="item-list" style="margin-bottom:14px;">
              ${(prof.stakeholders || [])
                .map(
                  (st) => `
                <div style="padding:8px 10px;border:1px solid var(--border);border-radius:10px;font-size:12px;">
                  <strong>${esc(st.name)}</strong> — ${esc(st.role)}
                  ${st.concerns ? `<div class="sub-meta">${esc(st.concerns)}</div>` : ''}
                </div>`
                )
                .join('')}
            </div>

            <h4 style="margin:0 0 8px;font-size:12px;text-transform:uppercase;color:var(--navy-900);">Interaction History (${(prof.interactions || []).length})</h4>
            <div class="item-list">
              ${(prof.interactions || [])
                .map(
                  (i) => `
                <div style="padding:8px 10px;border:1px solid #f1f5f9;border-radius:10px;font-size:12px;">
                  <div class="row-between"><strong>${esc(i.interaction_type)}</strong><span>${esc(i.interaction_date)}</span></div>
                  <div style="margin-top:4px;">${esc(i.summary)}</div>
                </div>`
                )
                .join('')}
            </div>
          </div>`
            : ''
        }
      </div>
    `;

    document.getElementById('add-cust-btn').onclick = () => openCustomerModal(null);
    document.getElementById('cust-search').oninput = (e) => {
      state.customerSearch = e.target.value;
      renderCustomers(root);
    };
    root.querySelectorAll('[data-cust-id]').forEach((el) => {
      el.onclick = async () => {
        state.selectedCustomerId = Number(el.dataset.custId);
        state.selectedCustomerProfile = await API.getCustomerProfile(state.selectedCustomerId);
        renderCustomers(root);
      };
    });
    root.querySelectorAll('[data-edit-cust]').forEach((el) => {
      el.onclick = () => {
        const cust = state.customers.find((c) => c.id === Number(el.dataset.editCust));
        if (cust) openCustomerModal(cust);
      };
    });
    root.querySelectorAll('[data-del-cust]').forEach((el) => {
      el.onclick = async () => {
        const id = Number(el.dataset.delCust);
        if (!confirm('Delete this customer and connected deals?')) return;
        await API.deleteCustomer(id);
        if (state.selectedCustomerId === id) {
          state.selectedCustomerId = null;
          state.selectedCustomerProfile = null;
        }
        showToast('Customer deleted');
        await refreshAll();
      };
    });
    if (prof) {
      document.getElementById('close-cust-prof').onclick = () => {
        state.selectedCustomerId = null;
        state.selectedCustomerProfile = null;
        renderCustomers(root);
      };
      root.querySelectorAll('[data-open-deal]').forEach((el) => {
        el.onclick = () => openDealDetailTab(Number(el.dataset.openDeal));
      });
    }
  }

  // ==================== 4. INTERACTIONS ====================
  function renderInteractions(root) {
    const f = state.interactionFilters;
    const q = f.search.trim().toLowerCase();
    const filtered = state.interactions.filter((i) => {
      if (f.type !== 'All' && i.interaction_type !== f.type) return false;
      if (f.dealId !== 'All' && String(i.deal_id) !== f.dealId) return false;
      if (!q) return true;
      return (
        i.summary.toLowerCase().includes(q) ||
        (i.raw_notes || '').toLowerCase().includes(q) ||
        i.company_name.toLowerCase().includes(q)
      );
    });

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Customer Interaction Timeline</h1>
          <p>Every interaction is analyzed by Gemini and stored in Hindsight AI + SQLite memory.</p>
        </div>
        <button class="btn btn-navy" id="add-inter-btn">+ Record Interaction</button>
      </div>

      <div class="card toolbar">
        <input class="input" id="inter-search" value="${esc(f.search)}" placeholder="Search summaries, notes, companies..." />
        <select class="select" id="inter-type">
          <option value="All">Type: All</option>
          ${INTERACTION_TYPES.map((t) => `<option value="${t}" ${f.type === t ? 'selected' : ''}>${t}</option>`).join('')}
        </select>
        <select class="select" id="inter-deal">
          <option value="All">All Deals</option>
          ${state.deals.map((d) => `<option value="${d.id}" ${f.dealId === String(d.id) ? 'selected' : ''}>${esc(d.company_name)} — ${esc(d.name)}</option>`).join('')}
        </select>
      </div>

      <div class="item-list">
        ${
          filtered.length
            ? filtered
                .map((i) => {
                  const objs = (i.extracted_insights && i.extracted_insights.objections) || [];
                  const comps = (i.extracted_insights && i.extracted_insights.competitors) || [];
                  const sync = i.memory_sync || {};
                  return `
                <div class="card">
                  <div class="row-between">
                    <div class="badges-row">
                      <span class="pill pill-navy">${esc(i.interaction_type)}</span>
                      <button class="link-btn" data-open-deal="${i.deal_id}" style="text-decoration:none;font-size:14px;">${esc(i.company_name)} — ${esc(i.deal_name)}</button>
                      <span class="pill pill-slate">Sentiment: ${esc(i.sentiment)}</span>
                    </div>
                    <div style="display:flex;align-items:center;gap:10px;">
                      <span class="sub-meta" style="margin:0;">📅 ${esc(i.interaction_date)}</span>
                      <button class="btn btn-danger btn-sm" data-del-inter="${i.id}">Delete</button>
                    </div>
                  </div>
                  <p style="margin:10px 0 6px;font-size:14px;font-weight:500;">${esc(i.summary)}</p>
                  ${i.raw_notes ? `<p class="sub-meta" style="margin:0;">${esc(i.raw_notes)}</p>` : ''}
                  <div class="badges-row" style="margin-top:12px;padding-top:10px;border-top:1px solid #f1f5f9;">
                    <span class="pill ${sync.synced ? 'pill-sky' : 'pill-slate'}">🧠 ${sync.synced ? 'Synced to Hindsight + SQLite' : 'Stored in SQLite Memory'}</span>
                    ${comps.map((c) => `<span class="pill pill-indigo">Competitor: ${esc(c)}</span>`).join('')}
                    ${objs.map((o) => `<span class="pill pill-rose">Objection: ${esc(o.category)}</span>`).join('')}
                  </div>
                </div>`;
                })
                .join('')
            : '<div class="card sub-meta">No interactions match your filter.</div>'
        }
      </div>
    `;

    document.getElementById('add-inter-btn').onclick = () => openInteractionModal(state.deals[0]?.id);
    document.getElementById('inter-search').oninput = (e) => {
      state.interactionFilters.search = e.target.value;
      renderInteractions(root);
    };
    document.getElementById('inter-type').onchange = (e) => {
      state.interactionFilters.type = e.target.value;
      renderInteractions(root);
    };
    document.getElementById('inter-deal').onchange = (e) => {
      state.interactionFilters.dealId = e.target.value;
      renderInteractions(root);
    };
    root.querySelectorAll('[data-open-deal]').forEach((el) => {
      el.onclick = () => openDealDetailTab(Number(el.dataset.openDeal));
    });
    root.querySelectorAll('[data-del-inter]').forEach((el) => {
      el.onclick = async () => {
        if (!confirm('Delete this interaction?')) return;
        await API.deleteInteraction(Number(el.dataset.delInter));
        showToast('Interaction deleted');
        await refreshAll();
      };
    });
  }

  // ==================== 5. AI INTELLIGENCE ====================
  async function renderIntelligence(root) {
    const activeId = state.selectedDealId || state.deals[0]?.id;
    if (!activeId) {
      root.innerHTML = '<div class="card">Create a deal first to analyze deal intelligence.</div>';
      return;
    }
    state.selectedDealId = activeId;
    root.innerHTML = '<div class="card">Analyzing Hindsight & SQLite deal history...</div>';
    const a = await API.analyzeDeal(activeId);
    state.dealAnalysis = a;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>AI Deal Intelligence</h1>
          <p>Risk explanations, competitor threats, similar historical deal patterns, and personalized follow-ups.</p>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;">
          <select class="select" id="intel-deal-select">
            ${state.deals.map((d) => `<option value="${d.id}" ${d.id === activeId ? 'selected' : ''}>${esc(d.company_name)} — ${esc(d.name)}</option>`).join('')}
          </select>
          <button class="btn btn-outline" id="intel-refresh-btn">↻ Refresh</button>
          <button class="btn btn-navy" id="intel-precall-btn">📞 PREPARE FOR MY CALL</button>
        </div>
      </div>

      <div class="card" style="margin-bottom:20px;">
        <div class="row-between" style="flex-wrap:wrap;">
          <div style="flex:1;min-width:260px;">
            <div class="badges-row">
              <h2 style="margin:0;font-size:18px;color:var(--navy-900);">${esc(a.deal_name)}</h2>
              ${stagePill(a.stage)}
              ${riskPill(a.risk_status, a.risk_score)}
            </div>
            <div class="sub-meta">${esc(a.company_name)} • ${money(a.value)} • ${esc(a.deal_progress)}</div>
            <p style="margin:10px 0 0;font-size:13.5px;"><strong>Customer Interest:</strong> ${esc(a.customer_interest)}</p>
            <p style="margin:6px 0 0;font-size:12.5px;color:#475569;"><strong>Risk Explanation:</strong> ${esc(a.risk_explanation)}</p>
          </div>
          <div style="background:var(--navy-900);color:#fff;padding:14px 18px;border-radius:14px;min-width:220px;">
            <div style="font-size:11px;color:var(--sky-400);font-weight:700;text-transform:uppercase;">Engine & Memory</div>
            <div style="font-weight:700;margin-top:4px;">${esc(a.mode || 'demo')}</div>
            <div style="font-size:12px;color:#cbd5e1;margin-top:4px;">${a.hindsight_used ? 'Hindsight AI + SQLite' : 'SQLite Persistent Memory'}</div>
          </div>
        </div>
      </div>

      <div class="grid-3">
        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">🛡️ Main Objections (${a.main_objections.length})</h3>
          <div class="item-list">
            ${
              a.main_objections.length
                ? a.main_objections
                    .map(
                      (o) => `
                  <div style="padding:10px;border-radius:10px;background:#fff1f2;font-size:12px;">
                    <strong style="color:#9f1239;">${esc(o.category)} (${esc(o.status)})</strong>
                    <div style="margin-top:3px;">${esc(o.description)}</div>
                  </div>`
                    )
                    .join('')
                : '<div class="sub-meta">No objections recorded.</div>'
            }
          </div>
        </div>

        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">⚔️ Competitor & Pricing Signals</h3>
          <div class="item-list">
            ${a.competitor_threats.map((c) => `<div style="padding:9px;border-radius:10px;background:#fffbeb;font-size:12px;"><strong>Competitor:</strong> ${esc(c)}</div>`).join('')}
            ${a.pricing_concerns.map((p) => `<div style="padding:9px;border-radius:10px;background:#f0f9ff;font-size:12px;"><strong>Pricing:</strong> ${esc(p)}</div>`).join('')}
            ${a.stakeholder_concerns.map((s) => `<div style="padding:9px;border-radius:10px;background:#f8fafc;border:1px solid var(--border);font-size:12px;"><strong>Stakeholder:</strong> ${esc(s)}</div>`).join('')}
          </div>
        </div>

        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">🎯 Strategies & Next Actions</h3>
          <div class="item-list">
            ${a.personalized_strategies.map((s) => `<div style="padding:8px 10px;border-radius:10px;background:var(--navy-50);font-size:12px;">• ${esc(s)}</div>`).join('')}
            ${a.suggested_next_actions.map((n) => `<div style="padding:8px 10px;border-radius:10px;background:#ecfdf5;color:#065f46;font-size:12px;">✓ ${esc(n)}</div>`).join('')}
          </div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="row-between" style="margin-bottom:10px;">
            <h3 style="margin:0;font-size:14px;color:var(--navy-900);">✉️ Smart Follow-Up Message</h3>
            <button class="btn btn-navy btn-sm" id="copy-fu-email-btn">Copy Email</button>
          </div>
          <pre style="white-space:pre-wrap;font-family:inherit;font-size:12.5px;background:#f8fafc;border:1px solid var(--border);border-radius:12px;padding:14px;margin:0;line-height:1.5;">${esc(a.recommended_followup_message)}</pre>
        </div>

        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">🔁 Similar Historical Deals</h3>
          <div class="item-list">
            ${
              a.similar_deals.length
                ? a.similar_deals
                    .map(
                      (sim) => `
                  <div style="padding:12px;border-radius:12px;border:1px solid var(--border);background:#f8fafc;font-size:12px;">
                    <div class="row-between">
                      <strong>${esc(sim.deal_name)} (${esc(sim.company_name)})</strong>
                      ${stagePill(sim.stage)}
                    </div>
                    <div class="sub-meta">${esc(sim.match_reasons.join(' • '))} (${sim.similarity_score}% match)</div>
                    ${sim.winning_strategies.length ? `<div style="margin-top:6px;padding:6px 8px;border-radius:8px;background:#ecfdf5;color:#065f46;"><strong>Worked:</strong> ${esc(sim.winning_strategies[0])}</div>` : ''}
                    ${sim.failed_approaches.length ? `<div style="margin-top:6px;padding:6px 8px;border-radius:8px;background:#fff1f2;color:#9f1239;"><strong>Avoid:</strong> ${esc(sim.failed_approaches[0])}</div>` : ''}
                  </div>`
                    )
                    .join('')
                : '<div class="sub-meta">No similar historical deals found yet.</div>'
            }
          </div>
        </div>
      </div>
    `;

    document.getElementById('intel-deal-select').onchange = (e) => {
      state.selectedDealId = Number(e.target.value);
      renderIntelligence(root);
    };
    document.getElementById('intel-refresh-btn').onclick = () => renderIntelligence(root);
    document.getElementById('intel-precall-btn').onclick = () => openPreCallModal(activeId);
    document.getElementById('copy-fu-email-btn').onclick = async () => {
      await navigator.clipboard.writeText(a.recommended_followup_message);
      showToast('Follow-up email copied');
    };
  }

  // ==================== 6. OBJECTION ANALYSIS ====================
  async function renderObjections(root) {
    const [objs, ana] = await Promise.all([
      API.listObjections(state.objectionStatusFilter),
      API.getObjectionAnalytics(),
    ]);
    state.objections = objs;
    state.objectionAnalytics = ana;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Objection Intelligence & Analytics</h1>
          <p>Analyze recurring customer objections, resolution rates, and winning counter-strategies.</p>
        </div>
        <select class="select" id="obj-status-filter" style="width:auto;">
          <option value="All" ${state.objectionStatusFilter === 'All' ? 'selected' : ''}>Status: All</option>
          <option value="Unresolved" ${state.objectionStatusFilter === 'Unresolved' ? 'selected' : ''}>Unresolved</option>
          <option value="Resolved" ${state.objectionStatusFilter === 'Resolved' ? 'selected' : ''}>Resolved</option>
        </select>
      </div>

      <div class="insights-banner">
        <div class="row-between">
          <strong style="font-size:13px;">✨ AI Objection Pattern Summary (${esc(ana.mode)})</strong>
          <span class="pill pill-sky">${ana.resolved_count} Resolved • ${ana.unresolved_count} Unresolved</span>
        </div>
        <p style="margin:8px 0 0;font-size:13.5px;color:#e2e8f0;line-height:1.5;">${esc(ana.ai_summary)}</p>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">Objections by Category</h3>
          <div id="chart-obj-cats" class="chart-wrap"></div>
        </div>
        <div class="card">
          <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">Recommended Responses</h3>
          <div class="item-list" style="max-height:220px;overflow-y:auto;">
            ${ana.recommendations
              .map(
                (r) => `
              <div style="padding:10px;border-radius:10px;background:#f8fafc;border:1px solid var(--border);font-size:12px;">
                <div class="row-between"><strong>${esc(r.category)}</strong><span style="color:var(--rose);">${r.unresolved} open / ${r.count}</span></div>
                <div style="color:#475569;margin-top:4px;">${esc(r.recommended_response)}</div>
              </div>`
              )
              .join('')}
          </div>
        </div>
      </div>

      <div class="item-list">
        ${objs
          .map(
            (o) => `
          <div class="card">
            <div class="row-between">
              <div>
                <div class="badges-row">
                  <strong style="color:var(--navy-900);">🛡️ ${esc(o.category)}</strong>
                  <span class="pill ${o.resolution_status === 'Resolved' ? 'pill-emerald' : 'pill-rose'}">${esc(o.resolution_status)}</span>
                  <button class="link-btn" data-open-deal="${o.deal_id}">${esc(o.company_name)} — ${esc(o.deal_name)}</button>
                </div>
                <p style="margin:8px 0 0;font-size:13.5px;">${esc(o.description)}</p>
                ${o.successful_approach ? `<div style="margin-top:8px;padding:6px 10px;border-radius:8px;background:#ecfdf5;color:#065f46;font-size:12px;display:inline-block;"><strong>Winning Approach:</strong> ${esc(o.successful_approach)}</div>` : ''}
              </div>
              <div style="display:flex;align-items:center;gap:8px;">
                <span class="sub-meta" style="margin:0;">${esc(o.date_raised)}</span>
                <button class="btn btn-outline btn-sm" data-resolve-obj="${o.id}">${o.resolution_status === 'Resolved' ? 'Reopen' : 'Mark Resolved'}</button>
              </div>
            </div>
          </div>`
          )
          .join('')}
      </div>
    `;

    Charts.renderBarChart(document.getElementById('chart-obj-cats'), ana.by_category, {
      labelKey: 'category',
      valueKey: 'total',
      colors: ['#f43f5e', '#f59e0b', '#1e3a8a', '#0ea5e9'],
    });

    document.getElementById('obj-status-filter').onchange = (e) => {
      state.objectionStatusFilter = e.target.value;
      renderObjections(root);
    };
    root.querySelectorAll('[data-open-deal]').forEach((el) => {
      el.onclick = () => openDealDetailTab(Number(el.dataset.openDeal));
    });
    root.querySelectorAll('[data-resolve-obj]').forEach((el) => {
      el.onclick = async () => {
        const obj = state.objections.find((x) => x.id === Number(el.dataset.resolveObj));
        if (!obj) return;
        const next = obj.resolution_status === 'Resolved' ? 'Unresolved' : 'Resolved';
        let approach = obj.successful_approach;
        if (next === 'Resolved') {
          approach = prompt('What approach resolved this objection?', approach || 'Phased flexible pricing + ROI breakdown') || approach;
        }
        await API.updateObjection(obj.id, { resolution_status: next, successful_approach: approach });
        showToast(`Objection marked ${next}`);
        await refreshAll();
      };
    });
  }

  // ==================== 7. AI CHAT ASSISTANT ====================
  async function renderChat(root) {
    state.conversations = await API.listConversations();
    if (!state.activeConvId && state.conversations.length > 0) {
      state.activeConvId = state.conversations[0].id;
      state.chatMessages = state.conversations[0].messages || [];
      if (!state.chatDealId && state.conversations[0].deal_id) {
        state.chatDealId = String(state.conversations[0].deal_id);
      }
    }

    root.innerHTML = `
      <div class="chat-layout">
        <div class="card chat-sidebar">
          <div class="row-between">
            <strong style="font-size:14px;color:var(--navy-900);">Conversations</strong>
            <button class="btn btn-navy btn-sm" id="new-chat-btn">+ New</button>
          </div>
          <div class="conv-list">
            ${
              state.conversations.length
                ? state.conversations
                    .map(
                      (c) => `
                  <div class="conv-item ${state.activeConvId === c.id ? 'active' : ''}" data-conv-id="${c.id}">
                    <div style="min-width:0;">
                      <div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(c.title)}</div>
                      <div style="font-size:10px;color:var(--muted);text-transform:uppercase;">${esc(c.channel)} • ${(c.messages || []).length} msgs</div>
                    </div>
                    <button class="btn btn-outline btn-sm" data-del-conv="${c.id}" style="padding:3px 7px;">🗑️</button>
                  </div>`
                    )
                    .join('')
                : '<div class="sub-meta" style="text-align:center;margin-top:24px;">No conversations yet.</div>'
            }
          </div>
        </div>

        <div class="card chat-main">
          <div class="chat-header">
            <div>
              <strong style="font-size:14px;">🤖 Deal Intelligence Copilot</strong>
              <div style="font-size:11px;color:var(--sky-400);">Shared Gemini Brain + Hindsight Persistent Memory</div>
            </div>
            <div style="display:flex;gap:8px;align-items:center;">
              <select class="select" id="chat-deal-select" style="width:auto;background:var(--navy-950);color:#fff;border-color:rgba(255,255,255,0.2);font-size:12px;">
                <option value="">Auto-Detect Deal</option>
                ${state.deals.map((d) => `<option value="${d.id}" ${state.chatDealId === String(d.id) ? 'selected' : ''}>${esc(d.company_name)} — ${esc(d.name)}</option>`).join('')}
              </select>
              <button class="btn btn-sm" id="clear-chat-btn" style="background:rgba(255,255,255,0.12);color:#fff;">Clear</button>
            </div>
          </div>

          <div class="chat-messages" id="chat-messages">
            ${
              state.chatMessages.length === 0
                ? `
              <div style="text-align:center;max-width:640px;margin:24px auto;">
                <div style="font-size:32px;">✨</div>
                <h3 style="margin:8px 0 4px;color:var(--navy-900);">Ask anything about your customers, objections, or deals</h3>
                <p class="sub-meta">Memory persists across restarts and is shared directly with the Voice Sales Copilot.</p>
                <div class="suggested-chips">
                  ${SUGGESTED_CHAT_QUESTIONS.map((q) => `<button class="chip-btn" data-suggest-q="${esc(q)}">${esc(q)}</button>`).join('')}
                </div>
              </div>`
                : state.chatMessages
                    .map(
                      (m) => `
                  <div class="msg-row ${m.role}">
                    <div class="msg-bubble">
                      <div>${esc(m.content)}</div>
                      ${
                        m.role === 'assistant'
                          ? `
                        <div class="msg-meta">
                          <div class="badges-row">
                            <span class="pill pill-slate">${esc(m.mode)}</span>
                            ${(m.sources || []).slice(0, 3).map((s) => `<span class="pill pill-sky">${esc(s.source)}: ${esc(s.title)}</span>`).join('')}
                          </div>
                          <button class="link-btn" data-copy-msg="${m.id}">Copy</button>
                        </div>`
                          : ''
                      }
                    </div>
                  </div>`
                    )
                    .join('')
            }
            ${state.chatLoading ? '<div class="msg-row assistant"><div class="msg-bubble">⏳ Retrieving Hindsight memories and generating response...</div></div>' : ''}
          </div>

          <form class="chat-input-bar" id="chat-form">
            <button type="button" class="btn btn-outline" id="chat-mic-btn" title="Microphone shortcut">🎙️</button>
            <input class="input" id="chat-input" placeholder="Ask about a deal, customer concerns, pricing, or next actions..." />
            <button type="submit" class="btn btn-navy" ${state.chatLoading ? 'disabled' : ''}>Send</button>
          </form>
        </div>
      </div>
    `;

    const msgBox = document.getElementById('chat-messages');
    msgBox.scrollTop = msgBox.scrollHeight;

    async function submitChat(text) {
      const clean = (text || '').trim();
      if (!clean || state.chatLoading) return;
      state.chatMessages.push({ id: Date.now(), role: 'user', content: clean, mode: 'user', sources: [] });
      state.chatLoading = true;
      renderChat(root);
      try {
        const res = await API.sendChat({
          message: clean,
          deal_id: state.chatDealId ? Number(state.chatDealId) : null,
          conversation_id: state.activeConvId,
          channel: 'chat',
        });
        state.activeConvId = res.conversation_id;
        if (res.deal_id && !state.chatDealId) state.chatDealId = String(res.deal_id);
        state.chatMessages.push({
          id: res.message_id,
          role: 'assistant',
          content: res.reply,
          mode: `${res.mode} • ${res.memory_backend}`,
          sources: res.sources || [],
        });
      } catch (err) {
        state.chatMessages.push({ id: Date.now() + 1, role: 'assistant', content: `Error: ${err.message}`, mode: 'error', sources: [] });
      } finally {
        state.chatLoading = false;
        renderChat(root);
      }
    }

    document.getElementById('chat-form').onsubmit = (e) => {
      e.preventDefault();
      const inp = document.getElementById('chat-input');
      submitChat(inp.value);
    };
    document.getElementById('new-chat-btn').onclick = () => {
      state.activeConvId = null;
      state.chatMessages = [];
      renderChat(root);
    };
    document.getElementById('clear-chat-btn').onclick = () => {
      state.activeConvId = null;
      state.chatMessages = [];
      renderChat(root);
    };
    document.getElementById('chat-deal-select').onchange = (e) => {
      state.chatDealId = e.target.value;
    };
    document.getElementById('chat-mic-btn').onclick = () => {
      VoiceCopilot.setLanguage('en-US');
      VoiceCopilot.startListening((transcript) => {
        const inp = document.getElementById('chat-input');
        if (inp) inp.value = transcript;
        VoiceCopilot.setStatus('idle');
      });
    };
    root.querySelectorAll('[data-suggest-q]').forEach((btn) => {
      btn.onclick = () => submitChat(btn.dataset.suggestQ);
    });
    root.querySelectorAll('[data-conv-id]').forEach((el) => {
      el.onclick = () => {
        const conv = state.conversations.find((c) => c.id === Number(el.dataset.convId));
        if (!conv) return;
        state.activeConvId = conv.id;
        state.chatMessages = conv.messages || [];
        if (conv.deal_id) state.chatDealId = String(conv.deal_id);
        renderChat(root);
      };
    });
    root.querySelectorAll('[data-del-conv]').forEach((el) => {
      el.onclick = async (e) => {
        e.stopPropagation();
        const id = Number(el.dataset.delConv);
        await API.deleteConversation(id);
        if (state.activeConvId === id) {
          state.activeConvId = null;
          state.chatMessages = [];
        }
        renderChat(root);
      };
    });
    root.querySelectorAll('[data-copy-msg]').forEach((el) => {
      el.onclick = async () => {
        const m = state.chatMessages.find((x) => x.id === Number(el.dataset.copyMsg));
        if (m) {
          await navigator.clipboard.writeText(m.content);
          showToast('Response copied');
        }
      };
    });
  }

  // ==================== 8. VOICE ASSISTANT ====================
  async function renderVoice(root) {
    state.conversations = await API.listConversations();
    if (!state.activeConvId && state.conversations.length > 0) {
      state.activeConvId = state.conversations[0].id;
      state.chatMessages = state.conversations[0].messages || [];
    }

    const vc = VoiceCopilot;
    const statusLabels = {
      idle: 'Ready to Listen',
      listening: 'Listening...',
      processing: 'Retrieving Memory & Thinking...',
      speaking: 'Speaking Response...',
    };

    function paintVoice() {
      const barsActive = vc.status === 'listening' || vc.status === 'speaking';
      root.innerHTML = `
        <div class="page-header">
          <div>
            <h1>Voice Sales Copilot</h1>
            <p>Browser Web Speech API assistant connected to the shared Gemini Brain & Hindsight Memory.</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;">
            <select class="select" id="voice-lang" style="width:auto;">
              <option value="en-IN" ${state.voiceLanguage === 'en-IN' ? 'selected' : ''}>English (India)</option>
              <option value="en-US" ${state.voiceLanguage === 'en-US' ? 'selected' : ''}>English (US)</option>
              <option value="te-IN" ${state.voiceLanguage === 'te-IN' ? 'selected' : ''}>Telugu (India)</option>
            </select>
            <select class="select" id="voice-deal" style="width:auto;">
              <option value="">Auto-Detect Deal</option>
              ${state.deals.map((d) => `<option value="${d.id}" ${state.voiceDealId === String(d.id) ? 'selected' : ''}>${esc(d.company_name)} — ${esc(d.name)}</option>`).join('')}
            </select>
            <select class="select" id="voice-conv" style="width:auto;">
              <option value="">New Shared Session</option>
              ${state.conversations.map((c) => `<option value="${c.id}" ${state.activeConvId === c.id ? 'selected' : ''}>Shared: ${esc(c.title)}</option>`).join('')}
            </select>
          </div>
        </div>

        ${
          !vc.sttSupported || vc.error
            ? `<div class="card" style="background:#fffbeb;border-color:#fde68a;color:#78350f;font-size:12.5px;margin-bottom:16px;">
                <strong>Voice Notice:</strong> ${esc(vc.error || 'SpeechRecognition is unavailable in this browser. Use Chrome or Edge for mic input, or test voice commands below.')}
              </div>`
            : ''
        }

        <div class="voice-grid">
          <div class="voice-console">
            <div class="row-between" style="width:100%;align-items:center;">
              <span class="pill ${vc.status === 'listening' ? 'pill-sky' : vc.status === 'speaking' ? 'pill-emerald' : 'pill-slate'}">${statusLabels[vc.status]}</span>
              <span style="font-size:11.5px;color:#cbd5e1;">${esc(state.voiceMeta.memory || 'Hindsight + SQLite')} • ${esc(state.voiceMeta.mode || 'Shared AI Brain')}</span>
            </div>

            <div class="mic-stage">
              ${barsActive ? '<span class="wave-ring"></span><span class="wave-ring delay"></span>' : ''}
              <button class="mic-btn ${vc.status}" id="voice-mic-btn" ${vc.status === 'processing' ? 'disabled' : ''}>
                ${vc.status === 'listening' ? '⏹' : '🎙️'}
              </button>
            </div>

            <div class="eq-bars ${barsActive ? 'active' : ''}">
              ${Array.from({ length: 9 }).map((_, idx) => `<span class="eq-bar" style="animation-delay:${idx * 0.08}s;"></span>`).join('')}
            </div>

            <div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:center;">
              <button class="btn btn-sky btn-sm" id="voice-start-btn" ${vc.status === 'listening' || vc.status === 'processing' ? 'disabled' : ''}>Start Listening</button>
              <button class="btn btn-sm" id="voice-stop-btn" style="background:rgba(255,255,255,0.14);color:#fff;" ${vc.status !== 'listening' ? 'disabled' : ''}>Stop Listening</button>
              <button class="btn btn-sm" id="voice-mute-btn" style="background:#e11d48;color:#fff;" ${vc.status !== 'speaking' ? 'disabled' : ''}>🔇 Stop Speaking</button>
              ${state.voiceReply && vc.ttsSupported && vc.status !== 'speaking' ? '<button class="btn btn-sm" id="voice-replay-btn" style="background:rgba(255,255,255,0.14);color:#fff;">🔊 Replay</button>' : ''}
            </div>

            <div class="voice-box">
              <div style="font-size:10px;font-weight:700;text-transform:uppercase;color:var(--sky-400);margin-bottom:4px;">Live Transcription</div>
              <div>${esc(vc.interimTranscript || vc.finalTranscript || 'Click the microphone and speak a sales question...')}</div>
            </div>

            ${
              state.voiceReply
                ? `<div class="voice-box" style="border-color:rgba(56,189,248,0.4);">
                    <div style="font-size:10px;font-weight:700;text-transform:uppercase;color:#6ee7b7;margin-bottom:4px;">Copilot Response</div>
                    <div style="white-space:pre-wrap;line-height:1.5;">${esc(state.voiceReply)}</div>
                  </div>`
                : ''
            }

            <form id="voice-manual-form" style="width:100%;display:flex;gap:8px;margin-top:12px;">
              <input class="input" id="voice-manual-input" placeholder="Or type a voice query to test TTS + shared memory..." style="background:var(--navy-950);color:#fff;border-color:rgba(255,255,255,0.2);" />
              <button class="btn btn-sky btn-sm" type="submit">Ask</button>
            </form>
          </div>

          <div class="item-list">
            <div class="card">
              <h3 style="margin:0 0 6px;font-size:14px;color:var(--navy-900);">Suggested Voice Commands</h3>
              <p class="sub-meta" style="margin:0 0 10px;">Speak aloud or click any command to trigger voice synthesis:</p>
              <div class="suggested-chips" style="justify-content:flex-start;">
                ${VOICE_COMMANDS.map((c) => `<button class="chip-btn" data-vcmd="${esc(c)}">“${esc(c)}”</button>`).join('')}
              </div>
            </div>

            <div class="card" style="max-height:380px;overflow-y:auto;">
              <h3 style="margin:0 0 10px;font-size:14px;color:var(--navy-900);">Shared Conversation History (${state.chatMessages.length})</h3>
              <div class="item-list">
                ${
                  state.chatMessages.length
                    ? state.chatMessages
                        .map(
                          (m) => `
                      <div style="padding:10px;border-radius:12px;font-size:12px;${
                        m.role === 'user' ? 'background:var(--navy-900);color:#fff;margin-left:20px;' : 'background:#f8fafc;border:1px solid var(--border);'
                      }">
                        <div style="font-size:10px;opacity:.75;margin-bottom:4px;"><strong>${m.role === 'user' ? 'SALES REP' : 'COPILOT'} (${esc(m.channel)})</strong> • ${esc(m.mode)}</div>
                        <div style="white-space:pre-wrap;">${esc(m.content)}</div>
                      </div>`
                        )
                        .join('')
                    : '<div class="sub-meta">Voice and chat exchanges appear here with shared context.</div>'
                }
              </div>
            </div>
          </div>
        </div>
      `;

      document.getElementById('voice-lang').onchange = (e) => {
        state.voiceLanguage = e.target.value;
        vc.setLanguage(state.voiceLanguage);
      };
      document.getElementById('voice-deal').onchange = (e) => {
        state.voiceDealId = e.target.value;
      };
      document.getElementById('voice-conv').onchange = (e) => {
        const id = e.target.value ? Number(e.target.value) : null;
        state.activeConvId = id;
        const found = state.conversations.find((c) => c.id === id);
        state.chatMessages = found ? found.messages || [] : [];
        paintVoice();
      };
      document.getElementById('voice-mic-btn').onclick = () => {
        if (vc.status === 'listening') vc.stopListening();
        else vc.startListening(submitVoiceTranscript);
      };
      document.getElementById('voice-start-btn').onclick = () => vc.startListening(submitVoiceTranscript);
      document.getElementById('voice-stop-btn').onclick = () => vc.stopListening();
      document.getElementById('voice-mute-btn').onclick = () => vc.stopSpeaking();
      const replay = document.getElementById('voice-replay-btn');
      if (replay) replay.onclick = () => vc.speak(state.voiceReply, state.voiceLanguage);

      document.getElementById('voice-manual-form').onsubmit = (e) => {
        e.preventDefault();
        const txt = document.getElementById('voice-manual-input').value.trim();
        if (txt) submitVoiceTranscript(txt);
      };
      root.querySelectorAll('[data-vcmd]').forEach((btn) => {
        btn.onclick = () => submitVoiceTranscript(btn.dataset.vcmd);
      });
    }

    async function submitVoiceTranscript(transcript) {
      const clean = (transcript || '').trim();
      if (!clean) {
        vc.setStatus('idle');
        return;
      }
      state.chatMessages.push({ id: Date.now(), role: 'user', content: clean, channel: 'voice', mode: 'voice' });
      vc.setStatus('processing');
      paintVoice();
      try {
        const res = await API.sendVoiceQuery({
          transcript: clean,
          deal_id: state.voiceDealId ? Number(state.voiceDealId) : null,
          conversation_id: state.activeConvId,
          language: state.voiceLanguage,
        });
        state.activeConvId = res.conversation_id;
        if (res.deal_id && !state.voiceDealId) state.voiceDealId = String(res.deal_id);
        state.voiceReply = res.reply;
        state.voiceMeta = { mode: res.mode, memory: res.memory_backend };
        state.chatMessages.push({
          id: res.message_id,
          role: 'assistant',
          content: res.reply,
          channel: 'voice',
          mode: res.mode,
          sources: res.sources || [],
        });
        state.conversations = await API.listConversations();
        const toSpeak = res.spoken_summary || res.reply;
        if (vc.ttsSupported) vc.speak(toSpeak, state.voiceLanguage);
        else vc.setStatus('idle');
      } catch (err) {
        vc.error = err.message;
        vc.setStatus('idle');
      }
      paintVoice();
    }

    vc.setLanguage(state.voiceLanguage);
    vc.onStateChange = () => {
      if (state.tab === 'voice') paintVoice();
    };
    paintVoice();
  }

  // ==================== 9. SETTINGS ====================
  function renderSettings(root) {
    const s = state.settings;
    if (!s) return;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Settings & AI Memory Status</h1>
          <p>Credentials are stored securely in <code>backend/.env</code> and never exposed to the browser.</p>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="row-between">
            <strong style="color:var(--navy-900);">⚡ Google Gemini AI Engine</strong>
            <span class="pill ${s.gemini_configured ? 'pill-emerald' : 'pill-amber'}">${s.gemini_configured ? 'Configured' : 'Demo Mode'}</span>
          </div>
          <div class="sub-meta" style="margin-top:10px;">
            <div>Model: <strong>${esc(s.gemini_model)}</strong></div>
            <div>Key: ${esc(s.gemini_configured ? s.gemini_key_masked : 'Not configured in backend/.env')}</div>
            <div>DEMO_MODE: <strong>${s.demo_mode ? 'true' : 'false'}</strong></div>
          </div>
        </div>

        <div class="card">
          <div class="row-between">
            <strong style="color:var(--navy-900);">🧠 Hindsight AI Long-Term Memory</strong>
            <span class="pill ${s.hindsight_configured ? 'pill-sky' : 'pill-slate'}">${s.hindsight_configured ? 'Configured' : 'SQLite Fallback'}</span>
          </div>
          <div class="sub-meta" style="margin-top:10px;">
            <div>Base URL: <strong>${esc(s.hindsight_base_url)}</strong></div>
            <div>Key: ${esc(s.hindsight_configured ? s.hindsight_key_masked : 'Not configured in backend/.env')}</div>
          </div>
        </div>
      </div>

      <div class="card" style="margin-bottom:20px;">
        <div class="row-between">
          <div>
            <h3 style="margin:0;font-size:14px;color:var(--navy-900);">Verify Live Connectivity</h3>
            <p class="sub-meta" style="margin:2px 0 0;">Test backend connections to Gemini API and Hindsight API.</p>
          </div>
          <button class="btn btn-navy" id="test-conn-btn">Test Connections</button>
        </div>
        ${
          state.testResults
            ? `<div class="grid-2" style="margin-top:14px;margin-bottom:0;">
                <div style="padding:10px;border-radius:10px;background:#f8fafc;border:1px solid var(--border);font-size:12px;">
                  <strong>Gemini: ${esc(state.testResults.gemini?.status)}</strong>
                  <div class="sub-meta">${esc(state.testResults.gemini?.message)}</div>
                </div>
                <div style="padding:10px;border-radius:10px;background:#f8fafc;border:1px solid var(--border);font-size:12px;">
                  <strong>Hindsight: ${esc(state.testResults.hindsight?.status)}</strong>
                  <div class="sub-meta">${esc(state.testResults.hindsight?.message)}</div>
                </div>
              </div>`
            : ''
        }
      </div>

      <div class="grid-2">
        <form class="card" id="settings-config-form">
          <h3 style="margin:0 0 14px;font-size:14px;color:var(--navy-900);">AI & Memory Configuration</h3>
          <div class="form-grid">
            <div class="form-field span-2">
              <label>Demo Mode</label>
              <select class="select" id="cfg-demo-mode">
                <option value="false" ${!s.demo_mode ? 'selected' : ''}>Disabled (Use Live Gemini + Hindsight)</option>
                <option value="true" ${s.demo_mode ? 'selected' : ''}>Enabled (Offline Grounded Demo Mode)</option>
              </select>
            </div>
            <div class="form-field span-2">
              <label>Gemini Model</label>
              <input class="input" id="cfg-gemini-model" value="${esc(s.gemini_model)}" />
            </div>
            <div class="form-field span-2">
              <label>Update GEMINI_API_KEY (leave blank to keep existing)</label>
              <input class="input" type="password" id="cfg-gemini-key" placeholder="${esc(s.gemini_configured ? s.gemini_key_masked : 'Paste Gemini API key')}" />
            </div>
            <div class="form-field span-2">
              <label>Hindsight Base URL</label>
              <input class="input" id="cfg-hs-url" value="${esc(s.hindsight_base_url)}" />
            </div>
            <div class="form-field span-2">
              <label>Update HINDSIGHT_API_KEY (leave blank to keep existing)</label>
              <input class="input" type="password" id="cfg-hs-key" placeholder="${esc(s.hindsight_configured ? s.hindsight_key_masked : 'Paste Hindsight API key')}" />
            </div>
          </div>
          <button class="btn btn-navy" type="submit" style="margin-top:14px;">Save Configuration</button>
        </form>

        <form class="card" id="settings-user-form">
          <h3 style="margin:0 0 14px;font-size:14px;color:var(--navy-900);">Sales Representative Profile</h3>
          <div class="form-grid">
            <div class="form-field span-2"><label>Full Name</label><input class="input" id="usr-name" value="${esc(s.user.name)}" /></div>
            <div class="form-field span-2"><label>Email</label><input class="input" id="usr-email" value="${esc(s.user.email)}" /></div>
            <div class="form-field span-2"><label>Role</label><input class="input" id="usr-role" value="${esc(s.user.role)}" /></div>
            <div class="form-field span-2"><label>Workspace</label><input class="input" id="usr-ws" value="${esc(s.user.workspace_name)}" /></div>
          </div>
          <button class="btn btn-navy" type="submit" style="margin-top:14px;">Update Profile</button>
        </form>
      </div>
    `;

    document.getElementById('test-conn-btn').onclick = async () => {
      document.getElementById('test-conn-btn').textContent = 'Testing...';
      state.testResults = await API.testConnections();
      renderSettings(root);
    };
    document.getElementById('settings-config-form').onsubmit = async (e) => {
      e.preventDefault();
      const payload = {
        demo_mode: document.getElementById('cfg-demo-mode').value === 'true',
        gemini_model: document.getElementById('cfg-gemini-model').value.trim(),
        hindsight_base_url: document.getElementById('cfg-hs-url').value.trim(),
      };
      const gk = document.getElementById('cfg-gemini-key').value.trim();
      const hk = document.getElementById('cfg-hs-key').value.trim();
      if (gk) payload.gemini_api_key = gk;
      if (hk) payload.hindsight_api_key = hk;
      await API.updateSettings(payload);
      showToast('Settings saved to backend/.env');
      await refreshAll();
    };
    document.getElementById('settings-user-form').onsubmit = async (e) => {
      e.preventDefault();
      await API.updateUser({
        name: document.getElementById('usr-name').value.trim(),
        email: document.getElementById('usr-email').value.trim(),
        role: document.getElementById('usr-role').value.trim(),
        workspace_name: document.getElementById('usr-ws').value.trim(),
      });
      showToast('Profile updated');
      await refreshAll();
    };
  }

  // ==================== MODALS ====================
  function openDealModal(deal) {
    openModal(`
      <div class="modal-header">
        <strong>${deal ? 'Edit Deal' : 'Create New Deal'}</strong>
        <button class="icon-btn" id="m-close">✕</button>
      </div>
      <form class="modal-body" id="deal-modal-form">
        <div class="form-grid">
          <div class="form-field span-2">
            <label>Deal Name *</label>
            <input class="input" id="dm-name" required value="${esc(deal?.name || '')}" />
          </div>
          <div class="form-field">
            <label>Customer Name *</label>
            <input class="input" id="dm-cust" required value="${esc(deal?.customer_name || '')}" />
          </div>
          <div class="form-field">
            <label>Company Name *</label>
            <input class="input" id="dm-comp" required value="${esc(deal?.company_name || '')}" />
          </div>
          <div class="form-field">
            <label>Email</label>
            <input class="input" id="dm-email" value="${esc(deal?.customer_email || '')}" />
          </div>
          <div class="form-field">
            <label>Phone</label>
            <input class="input" id="dm-phone" value="${esc(deal?.phone_number || '')}" />
          </div>
          <div class="form-field">
            <label>Value ($)</label>
            <input class="input" type="number" id="dm-val" value="${deal?.value ?? 50000}" />
          </div>
          <div class="form-field">
            <label>Stage</label>
            <select class="select" id="dm-stage">
              ${STAGES.map((s) => `<option value="${s}" ${deal?.stage === s ? 'selected' : ''}>${s}</option>`).join('')}
            </select>
          </div>
          <div class="form-field">
            <label>Expected Closing Date</label>
            <input class="input" type="date" id="dm-date" value="${esc(deal?.expected_closing_date || todayIso())}" />
          </div>
          <div class="form-field">
            <label>Deal Owner</label>
            <input class="input" id="dm-rep" value="${esc(deal?.sales_rep || 'Alex Rivera')}" />
          </div>
          <div class="form-field span-2">
            <label>Competitors</label>
            <input class="input" id="dm-comps" value="${esc(deal?.competitors || '')}" placeholder="e.g. Clari, Gong" />
          </div>
          <div class="form-field span-2">
            <label>Notes</label>
            <textarea class="textarea" rows="3" id="dm-notes">${esc(deal?.notes || '')}</textarea>
          </div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:16px;">
          <button type="button" class="btn btn-outline" id="m-cancel">Cancel</button>
          <button type="submit" class="btn btn-navy">${deal ? 'Save Changes' : 'Create Deal'}</button>
        </div>
      </form>
    `);
    document.getElementById('m-close').onclick = closeModal;
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('deal-modal-form').onsubmit = async (e) => {
      e.preventDefault();
      const payload = {
        name: document.getElementById('dm-name').value.trim(),
        customer_name: document.getElementById('dm-cust').value.trim(),
        company_name: document.getElementById('dm-comp').value.trim(),
        customer_email: document.getElementById('dm-email').value.trim(),
        phone_number: document.getElementById('dm-phone').value.trim(),
        value: Number(document.getElementById('dm-val').value) || 0,
        stage: document.getElementById('dm-stage').value,
        expected_closing_date: document.getElementById('dm-date').value,
        sales_rep: document.getElementById('dm-rep').value.trim(),
        competitors: document.getElementById('dm-comps').value.trim(),
        notes: document.getElementById('dm-notes').value.trim(),
      };
      if (deal) {
        await API.updateDeal(deal.id, payload);
        showToast('Deal updated');
      } else {
        const created = await API.createDeal(payload);
        state.selectedDealId = created.id;
        showToast('Deal created');
      }
      closeModal();
      await refreshAll();
    };
  }

  function openCustomerModal(cust) {
    openModal(`
      <div class="modal-header">
        <strong>${cust ? 'Edit Customer' : 'Add Customer'}</strong>
        <button class="icon-btn" id="m-close">✕</button>
      </div>
      <form class="modal-body" id="cust-modal-form">
        <div class="form-grid">
          <div class="form-field"><label>Contact Name *</label><input class="input" id="cm-name" required value="${esc(cust?.name || '')}" /></div>
          <div class="form-field"><label>Company *</label><input class="input" id="cm-comp" required value="${esc(cust?.company_name || '')}" /></div>
          <div class="form-field"><label>Email</label><input class="input" id="cm-email" value="${esc(cust?.email || '')}" /></div>
          <div class="form-field"><label>Phone</label><input class="input" id="cm-phone" value="${esc(cust?.phone || '')}" /></div>
          <div class="form-field"><label>Industry</label><input class="input" id="cm-ind" value="${esc(cust?.industry || '')}" /></div>
          <div class="form-field"><label>Location</label><input class="input" id="cm-loc" value="${esc(cust?.location || '')}" /></div>
          <div class="form-field span-2"><label>Preferences</label><input class="input" id="cm-pref" value="${esc(cust?.preferences || '')}" /></div>
          <div class="form-field span-2"><label>Notes</label><textarea class="textarea" rows="2" id="cm-notes">${esc(cust?.notes || '')}</textarea></div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:16px;">
          <button type="button" class="btn btn-outline" id="m-cancel">Cancel</button>
          <button type="submit" class="btn btn-navy">Save Customer</button>
        </div>
      </form>
    `);
    document.getElementById('m-close').onclick = closeModal;
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('cust-modal-form').onsubmit = async (e) => {
      e.preventDefault();
      const payload = {
        name: document.getElementById('cm-name').value.trim(),
        company_name: document.getElementById('cm-comp').value.trim(),
        email: document.getElementById('cm-email').value.trim(),
        phone: document.getElementById('cm-phone').value.trim(),
        industry: document.getElementById('cm-ind').value.trim(),
        location: document.getElementById('cm-loc').value.trim(),
        preferences: document.getElementById('cm-pref').value.trim(),
        notes: document.getElementById('cm-notes').value.trim(),
      };
      if (cust) await API.updateCustomer(cust.id, payload);
      else await API.createCustomer(payload);
      closeModal();
      showToast('Customer saved');
      await refreshAll();
    };
  }

  function openInteractionModal(defaultDealId) {
    if (!state.deals.length) {
      showToast('Create a deal first');
      return;
    }
    const targetId = defaultDealId || state.deals[0].id;
    openModal(`
      <div class="modal-header">
        <div>
          <strong>Record Customer Interaction</strong>
          <div style="font-size:11px;color:var(--sky-400);">Auto-analyzed by Gemini & stored in Hindsight + SQLite Memory</div>
        </div>
        <button class="icon-btn" id="m-close">✕</button>
      </div>
      <form class="modal-body" id="inter-modal-form">
        <div class="form-grid">
          <div class="form-field span-2">
            <label>Deal *</label>
            <select class="select" id="im-deal">
              ${state.deals.map((d) => `<option value="${d.id}" ${d.id === targetId ? 'selected' : ''}>${esc(d.company_name)} — ${esc(d.name)}</option>`).join('')}
            </select>
          </div>
          <div class="form-field">
            <label>Type</label>
            <select class="select" id="im-type">
              ${INTERACTION_TYPES.map((t) => `<option value="${t}">${t}</option>`).join('')}
            </select>
          </div>
          <div class="form-field">
            <label>Date</label>
            <input class="input" type="date" id="im-date" value="${todayIso()}" />
          </div>
          <div class="form-field span-2">
            <label>Interaction Summary *</label>
            <textarea class="textarea" rows="3" id="im-summary" required placeholder='e.g. "The customer thinks our product is too expensive compared with a competitor."'></textarea>
          </div>
          <div class="form-field span-2">
            <label>Detailed Notes</label>
            <textarea class="textarea" rows="2" id="im-notes" placeholder="Optional competitor, pricing, or stakeholder context..."></textarea>
          </div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:16px;">
          <button type="button" class="btn btn-outline" id="m-cancel">Cancel</button>
          <button type="submit" class="btn btn-navy" id="im-submit">Save & Update AI Memory</button>
        </div>
      </form>
    `);
    document.getElementById('m-close').onclick = closeModal;
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('inter-modal-form').onsubmit = async (e) => {
      e.preventDefault();
      document.getElementById('im-submit').disabled = true;
      document.getElementById('im-submit').textContent = 'Analyzing & Syncing...';
      const created = await API.createInteraction({
        deal_id: Number(document.getElementById('im-deal').value),
        interaction_type: document.getElementById('im-type').value,
        interaction_date: document.getElementById('im-date').value,
        summary: document.getElementById('im-summary').value.trim(),
        raw_notes: document.getElementById('im-notes').value.trim(),
        sentiment: 'Neutral',
      });
      closeModal();
      const synced = created.memory_sync && created.memory_sync.synced;
      showToast(synced ? 'Saved & synced to Hindsight AI!' : 'Saved to SQLite memory');
      await refreshAll();
    };
  }

  async function openPreCallModal(dealId) {
    openModal(`
      <div class="modal-header">
        <strong>📞 PREPARE FOR MY CALL</strong>
        <button class="icon-btn" id="m-close">✕</button>
      </div>
      <div class="modal-body" style="text-align:center;padding:48px;">Retrieving Hindsight memories & generating briefing...</div>
    `);
    document.getElementById('m-close').onclick = closeModal;
    const b = await API.preCallBriefing(dealId);

    const section = (title, items) => `
      <div style="padding:12px;border-radius:12px;border:1px solid var(--border);background:#f8fafc;">
        <h4 style="margin:0 0 6px;font-size:11.5px;text-transform:uppercase;color:var(--navy-900);">${esc(title)}</h4>
        <ul style="margin:0;padding-left:18px;font-size:12.5px;color:#334155;line-height:1.5;">
          ${items.map((x) => `<li>${esc(x)}</li>`).join('')}
        </ul>
      </div>
    `;

    openModal(`
      <div class="modal-header">
        <div>
          <strong>📞 PREPARE FOR MY CALL</strong>
          <div style="font-size:11px;color:var(--sky-400);">${esc(b.deal_name)}</div>
        </div>
        <div style="display:flex;gap:8px;">
          <button class="btn btn-sm" id="pc-regen" style="background:rgba(255,255,255,0.14);color:#fff;">↻ Regenerate</button>
          <button class="btn btn-sky btn-sm" id="pc-copy">Copy Brief</button>
          <button class="icon-btn" id="m-close">✕</button>
        </div>
      </div>
      <div class="modal-body">
        <div style="padding:14px;border-radius:12px;background:var(--navy-50);border:1px solid var(--navy-100);margin-bottom:14px;font-size:13px;">
          <div class="row-between" style="margin-bottom:4px;">
            <strong style="color:var(--navy-700);">EXECUTIVE SUMMARY</strong>
            <span class="pill pill-sky">${b.hindsight_used ? 'Hindsight + SQLite' : 'SQLite'} • ${esc(b.mode || 'demo')}</span>
          </div>
          <div>${esc(b.meeting_preparation_summary)}</div>
        </div>
        <div class="form-grid">
          ${section('1. Customer Background', [b.customer_background])}
          ${section('2. Company & Deal Context', [b.company_information])}
          ${section('3. Previous Conversations', b.previous_conversations)}
          ${section('4. Previously Raised Objections', b.previously_raised_objections)}
          ${section('5. Competitors Mentioned', b.competitors_mentioned)}
          ${section('6. Pricing Discussions', b.pricing_discussions)}
          ${section('7. Unresolved Concerns', b.unresolved_customer_concerns)}
          ${section('8. Successful Approaches', b.successful_previous_approaches)}
          ${section('9. Failed Approaches to Avoid', b.unsuccessful_previous_approaches)}
          ${section('10. Suggested Talking Points', b.suggested_talking_points)}
          <div class="span-2">${section('11. Recommended Next Actions', b.recommended_next_actions)}</div>
        </div>
      </div>
    `);
    document.getElementById('m-close').onclick = closeModal;
    document.getElementById('pc-regen').onclick = () => openPreCallModal(dealId);
    document.getElementById('pc-copy').onclick = async () => {
      await navigator.clipboard.writeText(b.formatted_markdown);
      showToast('Pre-call briefing copied');
    };
  }

  // ==================== INITIALIZATION ====================
  function bindShellEvents() {
    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.onclick = () => navigate(btn.dataset.tab);
    });
    document.getElementById('open-sidebar-btn').onclick = () => {
      document.getElementById('sidebar').classList.add('open');
      document.getElementById('sidebar-backdrop').classList.remove('hidden');
    };
    const closeMenu = () => {
      document.getElementById('sidebar').classList.remove('open');
      document.getElementById('sidebar-backdrop').classList.add('hidden');
    };
    document.getElementById('close-sidebar-btn').onclick = closeMenu;
    document.getElementById('sidebar-backdrop').onclick = closeMenu;

    document.getElementById('quick-chat-btn').onclick = () => navigate('chat');
    document.getElementById('quick-voice-btn').onclick = () => navigate('voice');
    document.getElementById('profile-btn').onclick = () => navigate('settings');
    document.getElementById('warning-settings-link').onclick = () => navigate('settings');

    // Global Search
    const searchInput = document.getElementById('global-search-input');
    const searchDrop = document.getElementById('global-search-dropdown');
    const clearBtn = document.getElementById('clear-search-btn');

    searchInput.oninput = () => {
      const q = searchInput.value.trim().toLowerCase();
      clearBtn.classList.toggle('hidden', !q);
      if (!q) {
        searchDrop.classList.add('hidden');
        return;
      }
      const dMatches = state.deals
        .filter((d) => d.name.toLowerCase().includes(q) || d.company_name.toLowerCase().includes(q))
        .slice(0, 5);
      const cMatches = state.customers
        .filter((c) => c.name.toLowerCase().includes(q) || c.company_name.toLowerCase().includes(q))
        .slice(0, 4);

      if (!dMatches.length && !cMatches.length) {
        searchDrop.innerHTML = '<div class="sub-meta" style="text-align:center;padding:12px;">No matches found.</div>';
      } else {
        searchDrop.innerHTML = `
          ${dMatches.map((d) => `<div class="conv-item" data-gs-deal="${d.id}"><div><strong>${esc(d.name)}</strong><div class="sub-meta" style="margin:0;">${esc(d.company_name)} • ${esc(d.stage)}</div></div><strong>${money(d.value)}</strong></div>`).join('')}
          ${cMatches.map((c) => `<div class="conv-item" data-gs-cust="${c.id}"><div><strong>${esc(c.name)}</strong><div class="sub-meta" style="margin:0;">${esc(c.company_name)}</div></div><span class="sub-meta">${esc(c.industry)}</span></div>`).join('')}
        `;
        searchDrop.querySelectorAll('[data-gs-deal]').forEach((el) => {
          el.onclick = () => {
            searchInput.value = '';
            searchDrop.classList.add('hidden');
            openDealDetailTab(Number(el.dataset.gsDeal));
          };
        });
        searchDrop.querySelectorAll('[data-gs-cust]').forEach((el) => {
          el.onclick = async () => {
            searchInput.value = '';
            searchDrop.classList.add('hidden');
            state.selectedCustomerId = Number(el.dataset.gsCust);
            state.selectedCustomerProfile = await API.getCustomerProfile(state.selectedCustomerId);
            navigate('customers');
          };
        });
      }
      searchDrop.classList.remove('hidden');
    };
    clearBtn.onclick = () => {
      searchInput.value = '';
      clearBtn.classList.add('hidden');
      searchDrop.classList.add('hidden');
    };

    // Notifications dropdown
    const notifBtn = document.getElementById('notif-btn');
    const notifDrop = document.getElementById('notif-dropdown');
    notifBtn.onclick = () => {
      const alerts = state.deals
        .filter((d) => d.stage !== 'Closed Won' && d.stage !== 'Closed Lost' && (d.risk_status === 'High' || d.unresolved_objections > 0))
        .slice(0, 6);
      notifDrop.innerHTML = alerts.length
        ? alerts
            .map(
              (a) => `
          <div class="conv-item" data-notif-deal="${a.id}">
            <div>
              <strong>${a.risk_status === 'High' ? '⚠️ High Risk' : '🛡️ Open Objection'}: ${esc(a.company_name)}</strong>
              <div class="sub-meta" style="margin:2px 0 0;">${esc(a.name)} (${a.risk_score}/100)</div>
            </div>
          </div>`
            )
            .join('')
        : '<div class="sub-meta" style="text-align:center;padding:12px;">All active deals look healthy.</div>';
      notifDrop.querySelectorAll('[data-notif-deal]').forEach((el) => {
        el.onclick = () => {
          notifDrop.classList.add('hidden');
          openDealDetailTab(Number(el.dataset.notifDeal));
        };
      });
      notifDrop.classList.toggle('hidden');
    };

    document.getElementById('modal-root').onclick = (e) => {
      if (e.target.id === 'modal-root') closeModal();
    };
  }

  window.addEventListener('DOMContentLoaded', async () => {
    bindShellEvents();
    await refreshAll();
  });
})();
