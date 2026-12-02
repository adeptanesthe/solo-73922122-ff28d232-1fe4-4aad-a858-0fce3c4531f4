/* 票据自动赎回组合备款试算 —— 前端逻辑（原生 JS，无外部依赖） */
(function () {
  "use strict";

  const MAX_DATES = 60;
  const MAX_NOTES = 12;
  const STORAGE_KEY = "ticket-reserve-state-v1";

  const SAMPLE = JSON.parse(document.getElementById("sample-data").textContent);

  const dayList = document.getElementById("dayList");
  const noteList = document.getElementById("noteList");
  const dayCountPill = document.getElementById("dayCountPill");
  const noteCountPill = document.getElementById("noteCountPill");
  const formErrors = document.getElementById("formErrors");
  const resultEl = document.getElementById("result");
  const solveBtn = document.getElementById("solveBtn");

  let state = loadState();
  let lastResult = null;

  /* ---------------- 工具 ---------------- */
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function uid(prefix) {
    return prefix + Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-3);
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }
  function fmtCents(v) {
    const n = Number(v) || 0;
    const neg = n < 0;
    const a = Math.abs(n);
    return (neg ? "-" : "") + a.toLocaleString("en-US");
  }
  function yuanFromCents(v) {
    const n = Number(v) || 0;
    const neg = n < 0;
    const a = Math.abs(n);
    return (neg ? "-" : "") + Math.floor(a / 100).toLocaleString("en-US") +
      "." + String(a % 100).padStart(2, "0");
  }
  function addDays(dateStr, days) {
    const d = new Date(dateStr + "T00:00:00");
    if (isNaN(d.getTime())) return dateStr;
    d.setDate(d.getDate() + days);
    return d.toISOString().slice(0, 10);
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.days) && Array.isArray(parsed.notes)) {
          parsed.days.forEach((d) => { if (!d.uid) d.uid = uid("d-"); });
          return parsed;
        }
      }
    } catch (e) { /* 忽略损坏的本地缓存 */ }
    const s = clone(SAMPLE);
    s.days.forEach((d) => { d.uid = uid("d-"); });
    return s;
  }
  function saveState() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (e) { /* 隐私模式等 */ }
  }

  function findDay(uidValue) { return state.days.find((d) => d.uid === uidValue); }
  function findNote(id) { return state.notes.find((n) => n.id === id); }
  function canonicalDates() {
    const seen = new Set();
    const out = [];
    for (const d of state.days) {
      if (d.date && !seen.has(d.date)) { seen.add(d.date); out.push(d.date); }
    }
    return out.sort();
  }

  /* ---------------- 渲染 ---------------- */
  function renderAll() { renderDays(); renderNotes(); updatePills(); }

  function updatePills() {
    dayCountPill.textContent = `去重后 ${canonicalDates().length} / ${MAX_DATES} 天（录入 ${state.days.length} 行）`;
    noteCountPill.textContent = `${state.notes.length} / ${MAX_NOTES} 张`;
  }

  function setDayError(uidValue, msg) {
    const el = document.querySelector(`[data-day-error="${uidValue}"]`);
    const card = document.querySelector(`.day-card[data-day-uid="${uidValue}"]`);
    if (el) el.textContent = msg || "";
    if (card) card.classList.toggle("invalid", !!msg);
  }

  function renderDays() {
    const sorted = [...state.days].sort((a, b) =>
      (a.date || "￿").localeCompare(b.date || "￿"));
    dayList.innerHTML = sorted.map((d) => `
      <div class="day-card" data-day-uid="${esc(d.uid)}">
        <div class="day-card-head">
          <label>观察日期</label>
          <button type="button" class="btn-danger-mini" data-action="remove-day"
                  data-day-uid="${esc(d.uid)}">删除该日</button>
        </div>
        <input type="date" data-day-date="${esc(d.uid)}" value="${esc(d.date || "")}"
               aria-label="观察日期">
        <div>
          <span class="field-label">共用收盘价（整数分 / 闭区间）</span>
          <input type="text" inputmode="numeric" data-day-price="${esc(d.uid)}"
                 value="${esc(d.price == null ? "" : d.price)}"
                 placeholder="10000 或 9000~11000" aria-label="共用收盘价约束">
        </div>
        <div class="field-error" data-day-error="${esc(d.uid)}"></div>
      </div>`).join("");
  }

  function termCell(note, date, field) {
    const cell = (note.terms && note.terms[date]) || {};
    const val = cell[field] == null ? "" : cell[field];
    return `<td><input type="text" inputmode="numeric"
              data-note-id="${esc(note.id)}" data-date="${esc(date)}"
              data-term-field="${field}" value="${esc(val)}"
              aria-label="${esc(note.name)} ${esc(date)} ${field === "koPrice" ? "敲出价" : "敲出兑付额"}">
            </td>`;
  }

  function renderNotes() {
    const dates = canonicalDates();
    noteList.innerHTML = state.notes.map((n) => {
      const isReceipt = !!n.receiptDate;
      const cols = dates.map((dt) => `<th class="date-col">${esc(dt)}</th>`).join("");
      return `
      <article class="note-card${isReceipt ? " receipt" : ""}" data-note-id="${esc(n.id)}">
        <div class="note-meta">
          <div class="meta-field meta-name">
            <label>票据名称${isReceipt ? '<span class="receipt-tag">已录入回执 · 不计备款</span>' : ""}</label>
            <input type="text" data-note-field="name" data-note-id="${esc(n.id)}"
                   value="${esc(n.name || "")}" placeholder="例如：票据甲" aria-label="票据名称">
          </div>
          <div class="meta-field">
            <label>未敲出时到期日</label>
            <input type="date" data-note-field="maturityDate" data-note-id="${esc(n.id)}"
                   value="${esc(n.maturityDate || "")}" aria-label="到期日">
          </div>
          <div class="meta-field">
            <label>到期兑付额（分）</label>
            <input type="text" inputmode="numeric" data-note-field="maturityAmount"
                   data-note-id="${esc(n.id)}" value="${esc(n.maturityAmount == null ? "" : n.maturityAmount)}"
                   placeholder="如 1000000" aria-label="到期兑付额">
          </div>
          <div class="meta-field">
            <label>回执敲出日（可选）</label>
            <input type="date" data-note-field="receiptDate" data-note-id="${esc(n.id)}"
                   value="${esc(n.receiptDate || "")}" aria-label="回执敲出日">
          </div>
          <div class="meta-actions">
            <button type="button" class="btn-danger-mini" data-action="remove-note"
                    data-note-id="${esc(n.id)}">删除票据</button>
          </div>
        </div>
        <div class="matrix-scroll">
          <table class="term-table">
            <thead>
              <tr><th class="corner">条款 ＼ 观察日</th>${cols}</tr>
            </thead>
            <tbody>
              <tr>
                <th class="row-head">敲出价（分）</th>
                ${dates.map((dt) => termCell(n, dt, "koPrice")).join("")}
              </tr>
              <tr>
                <th class="row-head">敲出兑付额（分）</th>
                ${dates.map((dt) => termCell(n, dt, "koAmount")).join("")}
              </tr>
            </tbody>
          </table>
        </div>
      </article>`;
    }).join("");
  }

  /* ---------------- 结构编辑 ---------------- */
  function suggestDate() {
    const dates = canonicalDates();
    let base = dates.length ? dates[dates.length - 1] : "2026-01-15";
    let candidate = addDays(base, 31);
    const seen = new Set(state.days.map((d) => d.date));
    let guard = 0;
    while (seen.has(candidate) && guard++ < 400) candidate = addDays(candidate, 1);
    return candidate;
  }

  function addDay() {
    if (state.days.length >= MAX_DATES) {
      showErrors([`观察日最多 ${MAX_DATES} 天（按录入行数计），请先删除多余日期。`]);
      return;
    }
    clearErrors();
    const date = suggestDate();
    const d = { uid: uid("d-"), date, price: "" };
    state.days.push(d);
    state.notes.forEach((n) => {
      n.terms = n.terms || {};
      n.terms[date] = { koPrice: "", koAmount: "" };
    });
    saveState();
    renderAll();
    const el = document.querySelector(`[data-day-price="${d.uid}"]`);
    if (el) el.focus();
  }

  function removeDay(uidValue) {
    const d = findDay(uidValue);
    if (!d) return;
    if (!window.confirm(`删除观察日 ${d.date || "（未选择日期）"}？各票据在该日的条款将一并删除。`)) return;
    state.days = state.days.filter((x) => x.uid !== uidValue);
    state.notes.forEach((n) => { if (n.terms) delete n.terms[d.date]; });
    saveState();
    renderAll();
  }

  function handleDayDateChange(input) {
    const d = findDay(input.dataset.dayDate);
    if (!d) return;
    const newDate = input.value;
    if (!newDate) {
      setDayError(d.uid, "请选择日期");
      input.value = d.date || "";
      return;
    }
    const dup = state.days.some((o) => o.uid !== d.uid && o.date === newDate);
    if (dup) {
      setDayError(d.uid, `日期 ${newDate} 与另一观察日重复；观察日会去重，请改选。`);
      input.value = d.date || "";
      return;
    }
    const oldDate = d.date;
    d.date = newDate;
    if (oldDate && oldDate !== newDate) {
      state.notes.forEach((n) => {
        if (n.terms && Object.prototype.hasOwnProperty.call(n.terms, oldDate)) {
          n.terms[newDate] = n.terms[oldDate];
          delete n.terms[oldDate];
        }
      });
    }
    setDayError(d.uid, "");
    saveState();
    renderAll();
  }

  function addNote() {
    if (state.notes.length >= MAX_NOTES) {
      showErrors([`票据最多 ${MAX_NOTES} 张，请先删除多余票据。`]);
      return;
    }
    clearErrors();
    const dates = canonicalDates();
    const id = uid("n-");
    const n = {
      id,
      name: `新票据 ${state.notes.length + 1}`,
      maturityDate: dates.length ? addDays(dates[dates.length - 1], 30) : "2026-12-31",
      maturityAmount: "",
      receiptDate: "",
      terms: {},
    };
    dates.forEach((dt) => { n.terms[dt] = { koPrice: "", koAmount: "" }; });
    state.notes.push(n);
    saveState();
    renderAll();
    const card = noteList.querySelector(`[data-note-id="${id}"]`);
    if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function removeNote(id) {
    const n = findNote(id);
    if (!n) return;
    if (!window.confirm(`删除票据「${n.name || id}」及其全部条款？`)) return;
    state.notes = state.notes.filter((x) => x.id !== id);
    saveState();
    renderAll();
  }

  function resetSample() {
    if (!window.confirm("恢复内置样例会覆盖当前浏览器中的全部编辑，确定继续？")) return;
    state = clone(SAMPLE);
    state.days.forEach((d) => { d.uid = uid("d-"); });
    saveState();
    clearErrors();
    resultEl.innerHTML = "";
    lastResult = null;
    renderAll();
  }

  function loadConflictDemo() {
    const preset = clone(SAMPLE);
    // 回执票据 C 声称 2026-03-16 以 9900 分敲出，但当日行情区间被改成 [9000,9500]
    const day = preset.days.find((d) => d.date === "2026-03-16");
    day.price = "9000~9500";
    state = preset;
    state.days.forEach((d) => { d.uid = uid("d-"); });
    saveState();
    clearErrors();
    renderAll();
    solve();
  }

  /* ---------------- 收集与请求 ---------------- */
  function collectPayload() {
    const dates = canonicalDates();
    const dayPayload = state.days
      .filter((d) => d.date && dates.includes(d.date))
      .slice()
      .sort((a, b) => a.date.localeCompare(b.date))
      .map((d) => ({ date: d.date, price: d.price == null ? "" : String(d.price) }));

    const notes = state.notes.map((n) => ({
      id: n.id,
      name: n.name || "",
      maturityDate: n.maturityDate || "",
      maturityAmount: n.maturityAmount == null ? "" : n.maturityAmount,
      receiptDate: n.receiptDate || "",
      terms: Object.fromEntries(dates.map((dt) => {
        const c = (n.terms && n.terms[dt]) || {};
        return [dt, {
          koPrice: c.koPrice == null ? "" : c.koPrice,
          koAmount: c.koAmount == null ? "" : c.koAmount,
        }];
      })),
    }));
    return { days: dayPayload, notes };
  }

  function setLoading(loading) {
    solveBtn.disabled = loading;
    solveBtn.querySelector(".btn-label").textContent = loading ? "计算中…" : "计算备款上下界";
  }

  async function solve() {
    clearErrors();
    setLoading(true);
    let data;
    try {
      const resp = await fetch("/api/solve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(collectPayload()),
      });
      data = await resp.json();
    } catch (err) {
      setLoading(false);
      showErrors([`请求失败：${err.message}。请确认通过 Flask（docker compose 或 python server.py）打开本页，而不是直接双击 HTML 文件。`]);
      return;
    }
    setLoading(false);

    if (data.status === "invalid") {
      lastResult = null;
      resultEl.innerHTML = "";
      showErrors(data.errors && data.errors.length ? data.errors : ["录入数据有误，请检查后重试。"]);
      return;
    }
    lastResult = data;
    if (data.status === "conflict") {
      renderConflict(data);
    } else {
      renderResult(data);
    }
    resultEl.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /* ---------------- 错误 / 冲突渲染 ---------------- */
  function showErrors(errors) {
    formErrors.hidden = false;
    formErrors.innerHTML =
      `<strong>发现 ${errors.length} 个录入问题：</strong>
       <ul>${errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>`;
    formErrors.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  function clearErrors() {
    formErrors.hidden = true;
    formErrors.innerHTML = "";
  }

  function renderConflict(data) {
    resultEl.innerHTML = `
      <div class="alert alert-conflict" role="alert">
        <h3>⚠ 无相容行情 —— 只报告冲突，不计算备款界</h3>
        <p>下列约束无法同时满足（共用收盘价与回执首次敲出条件相互矛盾）。请调整观察日行情区间或回执日期后重新计算：</p>
        <ul>${(data.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      </div>`;
  }

  /* ---------------- 结果渲染 ---------------- */
  function scheduleRows(bound) {
    return bound.schedule.map((s) => {
      const kindPill = s.kind === "ko"
        ? '<span class="pill pill-ko">观察日敲出</span>'
        : '<span class="pill pill-maturity">到期兑付</span>';
      const trigger = s.kind === "ko"
        ? `<span class="close-hit">${fmtCents(s.close)}</span> ≥ 敲出 ${fmtCents(s.koPrice)}`
        : "—";
      return `<tr>
        <td>${esc(s.name)}<div style="color:#9aa4bd;font-size:11.5px;font-family:var(--mono)">${esc(s.noteId)}</div></td>
        <td>${kindPill}</td>
        <td style="font-family:var(--mono)">${esc(s.date)}</td>
        <td class="num">${fmtCents(s.amount)}</td>
        <td class="num">¥${yuanFromCents(s.amount)}</td>
        <td>${trigger}</td>
      </tr>`;
    }).join("");
  }

  function rangeText(lo, hi) {
    return Number(lo) === Number(hi) ? fmtCents(lo) : `${fmtCents(lo)} ~ ${fmtCents(hi)}`;
  }

  function priceRows(bound) {
    return bound.prices.map((p) => `
      <tr>
        <td style="font-family:var(--mono)">${esc(p.date)}</td>
        <td class="num">${rangeText(p.specLo, p.specHi)}</td>
        <td class="num">${rangeText(p.effectiveLo, p.effectiveHi)}</td>
        <td class="num"><span class="close-hit">${fmtCents(p.close)}</span></td>
      </tr>`).join("");
  }

  function renderBoundCard(bound, mode) {
    const isMin = mode === "min";
    const title = isMin ? "下界 · 最少需要备款" : "上界 · 最多可能备款";
    const note = isMin
      ? "下列收盘价情景使未付票据待付总额达到全局最小值（整数精确最优）。"
      : "下列收盘价情景使未付票据待付总额达到全局最大值（整数精确最优）。";
    return `
      <article class="bound-card ${mode}">
        <div class="bound-head">
          <h3>${title}</h3>
          <div class="bound-total">
            <span class="cents">${fmtCents(bound.total)}</span><span>分</span>
            <span class="yuan">≈ ¥${yuanFromCents(bound.total)}</span>
          </div>
        </div>
        <div class="bound-body">
          <p style="margin:0 0 6px;color:var(--ink-soft);font-size:12.5px">${esc(note)}</p>
          <h4>该界的一组共用收盘价（整数分）</h4>
          <div class="data-table-wrap">
            <table class="data">
              <thead><tr>
                <th>观察日</th><th class="num">录入区间</th>
                <th class="num">回执收紧后区间</th><th class="num">达到该界采用价</th>
              </tr></thead>
              <tbody>${priceRows(bound)}</tbody>
            </table>
          </div>
          <h4>逐单待付日期与金额（仅未付票据）</h4>
          <div class="data-table-wrap">
            <table class="data">
              <thead><tr>
                <th>票据</th><th>兑付方式</th><th>待付日期</th>
                <th class="num">兑付额（分）</th><th class="num">折合人民币</th><th>当日行情/敲出价</th>
              </tr></thead>
              <tbody>${scheduleRows(bound)}</tbody>
            </table>
          </div>
        </div>
      </article>`;
  }

  function renderReceiptPanel(data) {
    if (!data.receipts || !data.receipts.length) return "";
    const rows = data.receipts.map((r) => `
      <tr>
        <td>${esc(r.name)}</td>
        <td><span class="pill pill-receipt">已兑付回执</span></td>
        <td style="font-family:var(--mono)">${esc(r.receiptDate)}</td>
        <td class="num">${r.koPriceAtReceipt == null ? "—" : fmtCents(r.koPriceAtReceipt)}</td>
        <td class="num">${r.koAmountAtReceipt == null ? "—" : fmtCents(r.koAmountAtReceipt)}</td>
        <td style="color:#8a6d3b">不计入备款；其首次敲出条件已用于约束共用行情</td>
      </tr>`).join("");
    return `
      <div class="receipt-panel">
        <h3>已兑付回执票据（${data.receiptCount} 张）</h3>
        <p>这些票据的款项已付，不进入待付总额；系统已核验录入行情在其回执日满足首次敲出条件。</p>
        <div class="data-table-wrap">
          <table class="data">
            <thead><tr>
              <th>票据</th><th>状态</th><th>回执敲出日</th>
              <th class="num">当日敲出价（分）</th><th class="num">当日合同兑付额（分）</th><th>处理口径</th>
            </tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </div>`;
  }

  function renderResult(data) {
    const chips = [
      `<span class="stat-chip">观察日 <b>${data.dateCount ?? data.dates.length}</b> 天（去重）</span>`,
      `<span class="stat-chip">票据 <b>${data.noteCount}</b> 张</span>`,
      `<span class="stat-chip">未付计入备款 <b>${data.unpaidCount}</b> 张</span>`,
      `<span class="stat-chip">回执已兑 <b>${data.receiptCount}</b> 张</span>`,
      `<span class="stat-chip">待付总额区间 <b>${fmtCents(data.bounds.min.total)} ~ ${fmtCents(data.bounds.max.total)}</b> 分</span>`,
    ].join("");

    resultEl.innerHTML = `
      <div class="result-stats">${chips}</div>
      <div class="result-actions">
        <button type="button" class="btn btn-small" data-action="download-result">下载本次结果 JSON</button>
      </div>
      <div class="bound-grid">
        ${renderBoundCard(data.bounds.min, "min")}
        ${renderBoundCard(data.bounds.max, "max")}
      </div>
      ${renderReceiptPanel(data)}`;
  }

  function downloadResult() {
    if (!lastResult) return;
    const blob = new Blob([JSON.stringify(lastResult, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ticket-reserve-result-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  /* ---------------- 事件绑定 ---------------- */
  document.getElementById("addDayBtn").addEventListener("click", addDay);
  document.getElementById("addNoteBtn").addEventListener("click", addNote);
  document.getElementById("resetSampleBtn").addEventListener("click", resetSample);
  document.getElementById("conflictDemoBtn").addEventListener("click", loadConflictDemo);
  document.getElementById("calcForm").addEventListener("submit", (e) => { e.preventDefault(); solve(); });

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    if (btn.dataset.action === "remove-day") removeDay(btn.dataset.dayUid);
    else if (btn.dataset.action === "remove-note") removeNote(btn.dataset.noteId);
    else if (btn.dataset.action === "download-result") downloadResult();
  });

  document.addEventListener("input", (e) => {
    const t = e.target;
    if (t.matches("[data-day-price]")) {
      const d = findDay(t.dataset.dayPrice);
      if (d) { d.price = t.value; saveState(); }
    } else if (t.matches("[data-note-field]")) {
      const n = findNote(t.dataset.noteId);
      if (n) { n[t.dataset.noteField] = t.value; saveState(); }
    } else if (t.matches("[data-term-field]")) {
      const n = findNote(t.dataset.noteId);
      if (n) {
        n.terms = n.terms || {};
        n.terms[t.dataset.date] = n.terms[t.dataset.date] || {};
        n.terms[t.dataset.date][t.dataset.termField] = t.value;
        saveState();
      }
    }
  });

  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches("[data-day-date]")) handleDayDateChange(t);
  });

  renderAll();
})();
