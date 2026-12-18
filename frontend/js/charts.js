// Pure Vanilla JS SVG charts (zero external libraries)
(function () {
  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function formatShort(val, isCurrency) {
    if (!isCurrency) return String(val);
    if (val >= 1000) return `$${Math.round(val / 1000)}k`;
    return `$${Math.round(val)}`;
  }

  function renderBarChart(container, items, opts = {}) {
    if (!container) return;
    if (!items || !items.length) {
      container.innerHTML = '<div style="color:#4D7270;font-size:12px;padding:40px 0;text-align:center;">No data available</div>';
      return;
    }
    const {
      labelKey = 'label',
      valueKey = 'value',
      colors = ['#103638', '#0D9488', '#14B8A6', '#2DD4BF', '#10B981', '#F43F5E'],
      isCurrency = false,
      height = 220,
    } = opts;

    const width = 480;
    const padL = 48;
    const padB = 34;
    const padT = 18;
    const padR = 12;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const maxVal = Math.max(1, ...items.map((i) => Number(i[valueKey]) || 0));
    const slotW = plotW / items.length;
    const barW = Math.min(44, slotW * 0.58);

    const bars = items
      .map((item, idx) => {
        const v = Number(item[valueKey]) || 0;
        const barH = (v / maxVal) * plotH;
        const x = padL + idx * slotW + (slotW - barW) / 2;
        const y = padT + plotH - barH;
        const color = typeof colors === 'function' ? colors(item, idx) : colors[idx % colors.length];
        const lbl = String(item[labelKey] || '').slice(0, 12);
        return `
          <g>
            <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(2, barH).toFixed(1)}" rx="6" fill="${color}">
              <title>${esc(item[labelKey])}: ${isCurrency ? '$' + v.toLocaleString() : v}</title>
            </rect>
            <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 4).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="600" fill="#103638">${formatShort(v, isCurrency)}</text>
            <text x="${(x + barW / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10" fill="#4D7270">${esc(lbl)}</text>
          </g>
        `;
      })
      .join('');

    container.innerHTML = `
      <svg viewBox="0 0 ${width} ${height}" width="100%" height="${height}" role="img">
        <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#B8D8D4" />
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#D5E8E4" />
        <text x="${padL - 6}" y="${padT + 8}" text-anchor="end" font-size="10" fill="#4D7270">${formatShort(maxVal, isCurrency)}</text>
        <text x="${padL - 6}" y="${padT + plotH}" text-anchor="end" font-size="10" fill="#4D7270">0</text>
        ${bars}
      </svg>
    `;
  }

  function renderMonthlyRevenueChart(container, items) {
    if (!container) return;
    if (!items || !items.length) {
      container.innerHTML = '<div style="color:#4D7270;font-size:12px;padding:40px 0;text-align:center;">No monthly revenue data</div>';
      return;
    }
    const width = 480;
    const height = 220;
    const padL = 48;
    const padB = 34;
    const padT = 18;
    const padR = 12;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const maxVal = Math.max(1, ...items.map((i) => Math.max(Number(i.won) || 0, Number(i.expected) || 0)));
    const slotW = plotW / items.length;
    const barW = Math.min(20, slotW * 0.34);

    const groups = items
      .map((item, idx) => {
        const won = Number(item.won) || 0;
        const exp = Number(item.expected) || 0;
        const wonH = (won / maxVal) * plotH;
        const expH = (exp / maxVal) * plotH;
        const cx = padL + idx * slotW + slotW / 2;
        return `
          <g>
            <rect x="${(cx - barW - 2).toFixed(1)}" y="${(padT + plotH - expH).toFixed(1)}" width="${barW}" height="${Math.max(2, expH).toFixed(1)}" rx="4" fill="#2DD4BF">
              <title>${esc(item.month)} Expected: $${exp.toLocaleString()}</title>
            </rect>
            <rect x="${(cx + 2).toFixed(1)}" y="${(padT + plotH - wonH).toFixed(1)}" width="${barW}" height="${Math.max(2, wonH).toFixed(1)}" rx="4" fill="#103638">
              <title>${esc(item.month)} Closed Won: $${won.toLocaleString()}</title>
            </rect>
            <text x="${cx.toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10" fill="#4D7270">${esc(item.month)}</text>
          </g>
        `;
      })
      .join('');

    container.innerHTML = `
      <svg viewBox="0 0 ${width} ${height}" width="100%" height="${height}">
        <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#B8D8D4" />
        <text x="${padL - 6}" y="${padT + 8}" text-anchor="end" font-size="10" fill="#4D7270">${formatShort(maxVal, true)}</text>
        ${groups}
      </svg>
      <div style="display:flex;gap:16px;justify-content:center;font-size:11px;color:#4D7270;margin-top:4px;">
        <span><span style="display:inline-block;width:10px;height:10px;background:#2DD4BF;border-radius:3px;margin-right:4px;"></span>Expected Pipeline</span>
        <span><span style="display:inline-block;width:10px;height:10px;background:#103638;border-radius:3px;margin-right:4px;"></span>Closed Won</span>
      </div>
    `;
  }

  function renderDonutChart(container, items, opts = {}) {
    if (!container) return;
    const total = (items || []).reduce((acc, it) => acc + (Number(it[opts.valueKey || 'count']) || 0), 0);
    if (!total) {
      container.innerHTML = '<div style="color:#4D7270;font-size:12px;padding:40px 0;text-align:center;">No deals yet</div>';
      return;
    }
    const colors = opts.colors || ['#103638', '#0D9488', '#14B8A6', '#2DD4BF', '#10B981', '#F43F5E'];
    const labelKey = opts.labelKey || 'stage';
    const valueKey = opts.valueKey || 'count';
    const r = 56;
    const c = 2 * Math.PI * r;
    let offset = 0;

    const segments = items
      .map((item, idx) => {
        const val = Number(item[valueKey]) || 0;
        const dash = (val / total) * c;
        const seg = `
          <circle cx="80" cy="80" r="${r}" fill="transparent"
            stroke="${colors[idx % colors.length]}" stroke-width="24"
            stroke-dasharray="${dash.toFixed(2)} ${(c - dash).toFixed(2)}"
            stroke-dashoffset="${(-offset).toFixed(2)}"
            transform="rotate(-90 80 80)">
            <title>${esc(item[labelKey])}: ${val}</title>
          </circle>
        `;
        offset += dash;
        return seg;
      })
      .join('');

    const legend = items
      .map(
        (item, idx) => `
        <div style="display:flex;align-items:center;justify-content:space-between;font-size:11.5px;gap:8px;color:#103638;">
          <span style="display:flex;align-items:center;gap:6px;">
            <span style="width:10px;height:10px;border-radius:3px;background:${colors[idx % colors.length]};display:inline-block;"></span>
            ${esc(item[labelKey])}
          </span>
          <strong>${item[valueKey]}</strong>
        </div>
      `
      )
      .join('');

    container.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-around;gap:12px;flex-wrap:wrap;">
        <svg width="160" height="160" viewBox="0 0 160 160">
          ${segments}
          <text x="80" y="78" text-anchor="middle" font-size="20" font-weight="800" fill="#103638">${total}</text>
          <text x="80" y="94" text-anchor="middle" font-size="10" fill="#4D7270">Deals</text>
        </svg>
        <div style="flex:1;min-width:120px;display:flex;flex-direction:column;gap:6px;">${legend}</div>
      </div>
    `;
  }

  window.Charts = {
    renderBarChart,
    renderMonthlyRevenueChart,
    renderDonutChart,
  };
})();
