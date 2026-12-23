'use strict';

// Every value from a bot reaches the page through textContent or setAttribute on data-/aria- names only.
const REFRESH_MS = 30000;
const TZ = 'Asia/Ho_Chi_Minh';
const ICONS = { error: '✕', action: '!', stale: '◷', stopped: '■', warning: '▲', ok: '✓', unknown: '?' };
const RUN_ICONS = { ok: '✓', warning: '!', failed: '✕', running: '›', unreadable: '?', none: '·' };
const RUN_LABELS = { ok: 'thành công', warning: 'cảnh báo', failed: 'lỗi', running: 'đang chạy', unreadable: 'không đọc được', none: 'không chạy' };
const LEVELS = { action: 'Cần xử lý', warning: 'Cảnh báo', info: 'Ghi chú' };
const LEVEL_STATUS = { action: 'action', warning: 'warning', info: 'unknown' };

const $ = (id) => document.getElementById(id);
const state = { day: '', q: '', s: '', bot: '' }; // day '' means today
let overview = null;
let detail = null;
let lastOk = 0;
let failed = false;
let sequence = 0;
let timer = 0;
let listScroll = 0;
let notice = ''; // why the page still shows another day than the one asked for

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value !== undefined && value !== null && value !== false) node.setAttribute(name, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false && child !== '') node.append(child.nodeType ? child : String(child));
  }
  return node;
}

// Patch the live DOM in place so focus, scroll and selection survive a refresh.
function morph(current, next) {
  const keyed = new Map();
  for (const node of current.children) if (node.dataset.key) keyed.set(node.dataset.key, node);
  const wanted = [...next.childNodes];
  wanted.forEach((fresh, index) => {
    const key = fresh.nodeType === 1 ? fresh.dataset.key : undefined;
    let old = key ? keyed.get(key) : current.childNodes[index];
    const same = old && old.nodeType === fresh.nodeType && old.nodeName === fresh.nodeName && (old.nodeType !== 1 || old.dataset.key === key);
    if (!same) {
      current.insertBefore(fresh, current.childNodes[index] || null);
      return;
    }
    if (current.childNodes[index] !== old) current.insertBefore(old, current.childNodes[index] || null);
    if (old.nodeType === 3) {
      if (old.data !== fresh.data) old.data = fresh.data;
      return;
    }
    for (const attr of [...old.attributes]) if (!fresh.hasAttribute(attr.name) && attr.name !== 'open') old.removeAttribute(attr.name);
    for (const attr of fresh.attributes) if (old.getAttribute(attr.name) !== attr.value) old.setAttribute(attr.name, attr.value);
    morph(old, fresh);
  });
  while (current.childNodes.length > wanted.length) current.lastChild.remove();
}

function patch(container, ...children) {
  const active = document.activeElement;
  const key = active && container.contains(active) ? active.closest('[data-focus]')?.dataset.focus : null;
  morph(container, el('div', null, ...children));
  if (key && !container.contains(document.activeElement)) {
    container.querySelector(`[data-focus="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
  }
}

const format = (options) => new Intl.DateTimeFormat('vi-VN', { timeZone: TZ, ...options });
const timeFormat = format({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const dayFormat = format({ day: '2-digit', month: '2-digit' });
const dayMonth = (moment) => {
  const parts = Object.fromEntries(dayFormat.formatToParts(moment).map((p) => [p.type, p.value]));
  return `${parts.day}/${parts.month}`;
};

function when(value) {
  if (!value) return 'chưa có';
  const moment = new Date(value);
  return `${timeFormat.format(moment)} ${dayMonth(moment)}`;
}

const shortDay = (day) => `${day.slice(8, 10)}/${day.slice(5, 7)}`;
const statusNode = (status, label, icon) => el('span', { class: 'status', 'data-status': status },
  el('span', { class: 'ico', 'aria-hidden': 'true' }, icon || ICONS[status] || '?'), label);

function stripNode(history) {
  const summary = history.filter((h) => h.status !== 'none').map((h) => `${shortDay(h.day)} ${RUN_LABELS[h.status]}`).join(', ');
  return el('span', { class: 'strip', role: 'img', 'aria-label': `14 ngày: ${summary || 'không có lần chạy'}` },
    history.map((h) => el('span', { class: 'cell', 'data-run': h.status, title: `${shortDay(h.day)}: ${RUN_LABELS[h.status]}` }, RUN_ICONS[h.status])));
}

const metricText = (metric) => `${metric.value}${metric.unit && metric.unit !== '%' ? ' ' : ''}${metric.unit}`;
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function rowNode(bot) {
  return el('li', { 'data-key': bot.id },
    el('button', { type: 'button', class: 'row', 'data-bot': bot.id, 'data-focus': bot.id, 'aria-current': state.bot === bot.id ? 'true' : null },
      el('span', { class: 'name' }, bot.name),
      statusNode(bot.status, bot.status_label),
      el('span', { class: 'reason' }, bot.reason),
      el('span', { class: 'times' },
        el('span', null, `Chạy: ${when(bot.last_run?.started_at)}`),
        el('span', null, bot.next_run ? `Tiếp: ${when(bot.next_run)}` : bot.schedule || 'Tiếp: chưa rõ')),
      el('span', { class: 'metrics' }, bot.metrics.slice(0, 4).map((m) => el('span', null, `${m.label} `, el('b', null, metricText(m))))),
      stripNode(bot.history)));
}

function renderList() {
  if (!overview) return;
  const todo = overview.todo.length
    ? overview.todo.map((item, index) => el('li', { 'data-key': `${item.bot}:${item.kind}:${index}` },
      el('button', { type: 'button', 'data-bot': item.bot, 'data-focus': `todo:${item.bot}:${index}` },
        statusNode(item.kind, item.label),
        el('span', null, el('b', null, item.name), `: ${item.text}`),
        el('span', { class: 'step' }, `Việc tiếp theo: ${item.step}`))))
    : [el('li', { class: 'none' }, 'Không có việc nào cần xử lý.')];
  patch($('todo'), todo);

  const needle = state.q.trim().toLocaleLowerCase('vi');
  const shown = overview.bots.filter((bot) => (!state.s || bot.status === state.s)
    && (!needle || `${bot.name} ${bot.id} ${bot.description} ${bot.reason}`.toLocaleLowerCase('vi').includes(needle)));
  patch($('rows'), shown.map(rowNode));
  $('empty').hidden = shown.length > 0;
  $('empty').textContent = overview.bots.length ? 'Không có bot khớp bộ lọc.' : 'Chưa có bot nào. Thêm bot theo hướng dẫn trong README.';
  $('bots-title').textContent = shown.length === overview.bots.length ? `Bot (${shown.length})` : `Bot (${shown.length}/${overview.bots.length})`;
  $('banner').hidden = overview.activity_readable;
  $('banner').textContent = 'Không đọc được thư mục hoạt động. Kiểm tra activity_dir trong config.';
}

function panel(title, key, ...children) {
  return el('section', { class: 'card panel', 'data-key': key }, el('h3', null, title), el('div', { class: 'c' }, ...children));
}

function detailNodes(bot) {
  const past = overview && overview.day !== overview.today;
  const link = /^https?:\/\//i.test(bot.link) ? el('a', { class: 'ext', href: bot.link, target: '_blank', rel: 'noopener noreferrer', 'data-focus': 'link' }, 'Mở trang của bot') : null;
  const head = el('div', { 'data-key': 'head' },
    el('div', { class: 'head' }, el('h2', { id: 'detail-title', tabindex: '-1', 'data-focus': 'title' }, bot.name), statusNode(bot.status, bot.status_label)),
    el('p', null, bot.reason),
    bot.next_step ? el('p', { class: 'muted' }, `Việc tiếp theo: ${bot.next_step}`) : null,
    bot.description ? el('p', { class: 'muted' }, bot.description) : null,
    el('ul', { class: 'meta' },
      el('li', null, `Ngày ${shortDay(bot.day)}${past ? ' (xem lại)' : ''}`),
      bot.schedule ? el('li', null, `Lịch: ${bot.schedule}`) : null,
      bot.next_run ? el('li', null, `Chạy tiếp: ${when(bot.next_run)}`) : null,
      bot.unit ? el('li', null, `Unit: ${bot.unit}`) : null),
    link);
  const runs = panel(`Lần chạy trong ngày (${bot.runs.length})`, 'runs', bot.runs.length ? bot.runs.map((run, index) => el('div', { class: 'run', 'data-key': `${run.id}:${run.started_at}:${bot.runs.length - index}` },
    el('div', { class: 'top' },
      statusNode(run.status === 'failed' ? 'error' : run.status === 'running' ? 'unknown' : run.status, capital(RUN_LABELS[run.status]), RUN_ICONS[run.status]),
      el('span', null, `${when(run.started_at)}${run.finished_at ? ` đến ${when(run.finished_at)}` : ''}`)),
    run.summary ? el('p', null, run.summary) : null,
    el('p', { class: 'muted' }, run.agent ? `Agent: ${[run.agent.vendor, run.agent.model].filter(Boolean).join(' · ')}` : 'Không dùng agent')))
    : el('p', { class: 'muted' }, 'Không có lần chạy được ghi trong ngày này.'));
  const metrics = bot.metrics.length ? panel('Số liệu trong ngày', 'metrics',
    el('dl', { class: 'kv' }, bot.metrics.map((m) => el('div', null, el('dt', null, m.label), el('dd', null, metricText(m)))))) : null;
  const attention = bot.attention.length ? panel(
    bot.attention_day && bot.attention_day !== bot.day ? `Lưu ý (từ ngày ${shortDay(bot.attention_day)})` : 'Lưu ý', 'attention',
    bot.attention.map((a) => el('div', null, statusNode(LEVEL_STATUS[a.level], LEVELS[a.level], a.level === 'info' ? 'i' : null), el('p', null, a.text),
      a.hint ? el('p', { class: 'muted' }, a.hint) : null))) : null;
  const sections = bot.sections.map((s, index) => panel(s.title || 'Bảng', `section:${index}`,
    el('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': s.title || 'Bảng', 'data-focus': `table:${index}` },
      el('table', null,
        el('thead', null, el('tr', null, s.columns.map((c) => el('th', { scope: 'col' }, c)))),
        el('tbody', null, s.rows.map((row) => el('tr', null, row.map((cell) => el('td', null, cell))))))),
    s.hidden_rows ? el('p', { class: 'muted' }, `Còn ${s.hidden_rows} dòng không hiển thị.`) : null));
  return [head, runs, attention, metrics, ...sections];
}

function renderDetail() {
  const open = Boolean(state.bot);
  $('detail').hidden = !open;
  $('main').classList.toggle('has-detail', open);
  if (!open) return patch($('detail-body'));
  if (detail && detail.id === state.bot) patch($('detail-body'), detailNodes(detail));
  else if (detail && detail.missing === state.bot) patch($('detail-body'), el('p', null, 'Không tìm thấy bot này.'));
  else patch($('detail-body'), el('p', { class: 'muted' }, 'Đang tải…'));
}

function renderDay() {
  const today = overview.today;
  const day = state.day || today;
  if (document.activeElement !== $('day')) $('day').value = day;
  if ($('day').max !== today && document.activeElement !== $('day')) $('day').max = today;
  $('day-next').disabled = day >= today;
  $('day-today').disabled = day === today;
}

function renderRefresh() {
  const node = $('refresh');
  if (!overview) { node.textContent = failed ? 'Không tải được dữ liệu.' : ''; return; }
  const seconds = Math.max(0, Math.round((Date.now() - lastOk) / 1000));
  const age = seconds < 60 ? `${seconds} giây` : seconds < 3600 ? `${Math.floor(seconds / 60)} phút` : `${Math.floor(seconds / 3600)} giờ`;
  const wanted = state.day || overview.today;
  const loading = wanted !== overview.day;
  $('main').setAttribute('aria-busy', String(loading));
  node.classList.toggle('stale', failed || Boolean(notice));
  if (loading) node.textContent = `Đang tải ngày ${shortDay(wanted)}…`;
  else node.textContent = notice ? notice : failed ? `Mất kết nối. Dữ liệu cũ ${age}.` : `Cập nhật lúc ${format({ hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(lastOk)}`;
}

function setFailed(value) {
  if (value !== failed) $('announce').textContent = value ? 'Mất kết nối, đang giữ dữ liệu cũ.' : 'Đã kết nối lại.';
  failed = value;
}

function showLogin() {
  clearTimeout(timer);
  sequence += 1; // a reply still on its way must not bring the data back
  overview = detail = null;
  for (const id of ['main', 'startup', 'daybar', 'report-open', 'logout']) $(id).hidden = true;
  for (const id of ['todo', 'rows', 'detail-body']) $(id).replaceChildren();
  $('report-text').value = '';
  $('refresh').textContent = '';
  if ($('report').open) $('report').close();
  if ($('login').hidden) {
    $('login').hidden = false;
    $('password').focus();
  }
}

class Unauthorized extends Error {}

async function getJson(url) {
  const response = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(20000) });
  if (response.status === 401) throw new Unauthorized();
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

async function load() {
  clearTimeout(timer);
  const run = ++sequence;
  const query = state.day ? `?day=${encodeURIComponent(state.day)}` : '';
  const bot = state.bot;
  try {
    const [next, one] = await Promise.all([
      getJson(`/api/overview${query}`),
      bot ? getJson(`/api/bots/${encodeURIComponent(bot)}${query}`) : null,
    ]);
    if (run !== sequence) return;
    overview = next;
    detail = bot ? one || { missing: bot } : null;
    lastOk = Date.now();
    notice = '';
    setFailed(false);
    for (const id of ['main', 'daybar', 'report-open']) $(id).hidden = false;
    $('login').hidden = true;
    $('startup').hidden = true;
    $('logout').hidden = !overview.auth;
    renderDay();
    renderList();
    renderDetail();
    if ($('report').open && $('report-text').value !== overview.report && document.activeElement !== $('report-text')) {
      $('report-text').value = overview.report;
    }
  } catch (error) {
    if (run !== sequence) return;
    if (error instanceof Unauthorized) return showLogin();
    if (error.message === '400' && state.day) { // an impossible day in the address
      state.day = '';
      writeHash(false);
      return load();
    }
    setFailed(true);
    if (overview && (state.day || overview.today) !== overview.day) {
      notice = `Không tải được ngày ${shortDay(state.day || overview.today)}. Vẫn đang xem ngày ${shortDay(overview.day)}.`;
      state.day = overview.day === overview.today ? '' : overview.day;
      writeHash(false);
      renderDay();
    }
    if (!overview) $('startup').textContent = 'Chưa kết nối được. Đang thử lại…';
  }
  renderRefresh();
  if (!document.hidden) timer = setTimeout(load, REFRESH_MS);
}

function readHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  const day = params.get('day') || '';
  state.day = /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : '';
  state.q = params.get('q') || '';
  state.s = Object.hasOwn(ICONS, params.get('s') || '') ? params.get('s') : '';
  state.bot = /^[a-z0-9][a-z0-9-]{0,47}$/.test(params.get('bot') || '') ? params.get('bot') : '';
  if ($('search').value !== state.q) $('search').value = state.q;
  $('filter').value = state.s;
}

function writeHash(push, entry = null) {
  const params = new URLSearchParams(Object.entries(state).filter(([, value]) => value));
  const url = params.size ? `#${params}` : location.pathname;
  history[push ? 'pushState' : 'replaceState'](entry, '', url);
}

const narrow = window.matchMedia('(max-width: 899px)');

function select(id) {
  if (narrow.matches && !state.bot) listScroll = window.scrollY;
  const entry = { fromList: !state.bot };
  state.bot = id;
  detail = null;
  writeHash(true, entry);
  renderList();
  renderDetail();
  if (narrow.matches) window.scrollTo(0, 0);
  else $('detail').scrollTop = 0;
  const from = document.activeElement;
  load().then(() => {
    const moved = document.activeElement !== from && document.activeElement !== document.body;
    if (state.bot === id && !moved) $('detail-title')?.focus({ preventScroll: true });
  });
}

function restoreList(id) {
  renderList();
  renderDetail();
  if (!narrow.matches) return $('rows').querySelector(`[data-bot="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
  window.scrollTo(0, listScroll);
  $('rows').querySelector(`[data-bot="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
}

function back() {
  if (history.state?.fromList) return history.back(); // popstate shows the list again
  const id = state.bot;
  state.bot = '';
  detail = null;
  writeHash(true);
  restoreList(id);
}

function setDay(day) {
  state.day = overview && day >= overview.today ? '' : day;
  notice = '';
  writeHash(false);
  if (overview) {
    renderDay();
    renderRefresh();
  }
  load();
}

function shiftDay(step) {
  const date = new Date(`${state.day || overview.today}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + step);
  setDay(date.toISOString().slice(0, 10));
}

for (const id of ['todo', 'rows']) {
  $(id).addEventListener('click', (event) => {
    const button = event.target.closest('button[data-bot]');
    if (button) select(button.dataset.bot);
  });
}
$('back').addEventListener('click', back);
$('search').addEventListener('input', () => { state.q = $('search').value; writeHash(false); renderList(); });
$('filter').addEventListener('change', () => { state.s = $('filter').value; writeHash(false); renderList(); });
$('day-prev').addEventListener('click', () => shiftDay(-1));
$('day-next').addEventListener('click', () => shiftDay(1));
$('day-today').addEventListener('click', () => setDay(''));
// Typing a date passes through other valid dates, so keys only count once the field is left.
let typing = false;
const pickDay = () => {
  typing = false;
  const day = $('day').value;
  if (day >= '2000-01-01' && day !== (state.day || overview.today)) setDay(day);
  else renderDay();
};
$('day').addEventListener('keydown', (event) => {
  if (event.key === 'Enter') pickDay();
  else if (event.key !== 'Tab') typing = true;
});
$('day').addEventListener('change', () => { if (!typing) pickDay(); });
$('day').addEventListener('blur', () => { if (typing && overview) pickDay(); });
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && state.bot && !$('report').open && !event.target.matches('input, select')) back();
});
window.addEventListener('popstate', () => {
  const previous = { ...state };
  readHash();
  if (previous.bot && !state.bot) restoreList(previous.bot);
  if (previous.bot !== state.bot || previous.day !== state.day) { detail = null; renderDetail(); load(); }
  renderList();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(timer);
  else if ($('login').hidden) load();
});
setInterval(() => { if (failed && !document.hidden) renderRefresh(); }, 5000);

$('report-open').addEventListener('click', () => {
  $('report-text').value = overview.report;
  $('copy-state').textContent = '';
  $('report').showModal();
  $('report-text').scrollTop = 0;
});
$('report-close').addEventListener('click', () => $('report').close());
$('report-copy').addEventListener('click', async () => {
  const text = $('report-text');
  let copied = false;
  try {
    await navigator.clipboard.writeText(text.value);
    copied = true;
  } catch {
    // Plain http over Tailscale is not a secure context, so there is no async clipboard.
    text.select();
    copied = document.execCommand('copy');
  }
  $('copy-state').textContent = copied ? 'Đã sao chép.' : 'Không sao chép được. Hãy chọn và chép tay.';
});

$('login').addEventListener('submit', async (event) => {
  event.preventDefault();
  $('login-error').textContent = '';
  try {
    const response = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: $('password').value }) });
    if (!response.ok) {
      $('login-error').textContent = (await response.json()).error;
      return;
    }
    $('password').value = '';
    $('login').hidden = true;
    load();
  } catch {
    $('login-error').textContent = 'Không kết nối được máy chủ.';
  }
});
$('logout').addEventListener('click', async () => {
  try {
    await fetch('/api/logout', { method: 'POST' });
    showLogin();
  } catch {
    setFailed(true);
    renderRefresh();
  }
});

readHash();
load();
