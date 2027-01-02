'use strict';

// Every value from a bot or API reaches the page through textContent or safe attributes only.
const REFRESH_MS = 30000;
const TZ = 'Asia/Ho_Chi_Minh';
const ICONS = { error: '✕', action: '!', stale: '◷', stopped: '■', warning: '▲', ok: '✓', unknown: '?' };
const RUN_ICONS = { unknown: '?', ok: '✓', warning: '!', failed: '✕', running: '›', unreadable: '?', none: '·' };
const RUN_LABELS = { unknown: 'chưa rõ', ok: 'thành công', warning: 'cảnh báo', failed: 'lỗi', running: 'đang chạy', unreadable: 'không đọc được', none: 'không chạy' };
const LEVELS = { action: 'Cần xử lý', warning: 'Cảnh báo', info: 'Ghi chú' };
const LEVEL_STATUS = { action: 'action', warning: 'warning', info: 'unknown' };
const TAB_LABELS = {
  overview: 'Tổng quan',
  logs: 'Nhật ký',
  batches: 'File xuất',
  config: 'Cấu hình Crawl',
  schedule: 'Lịch chạy',
  personas: 'Personas',
  topics: 'Chủ đề và yêu cầu',
  reels: 'Reels',
  community_runtime: 'Cài đặt hoạt động',
};
const ACTIVATIONS = { verified_on_prod: 'Đang hoạt động', pilot: 'Thử nghiệm', pending: 'Chờ bật, không đăng', disabled: 'Đã tắt, không đăng' };
const VALID_TABS = new Set(Object.keys(TAB_LABELS));
const VALID_ADMIN_TABS = new Set(['ai', 'costs', 'keys', 'health', 'schedules', 'audit', 'password']);
const SCHEDULE_PRESETS = [
  ['', 'Chọn nhanh mẫu lịch…'],
  ['*-*-* 06:00:00 Asia/Ho_Chi_Minh', 'Hằng ngày 06:00'],
  ['*-*-* 06,18:00:00 Asia/Ho_Chi_Minh', '2 lần/ngày (06:00, 18:00)'],
  ['*-*-* *:01/5:00 Asia/Ho_Chi_Minh', 'Mỗi 5 phút'],
  ['*-*-* *:00/15:00 Asia/Ho_Chi_Minh', 'Mỗi 15 phút'],
  ['*-*-* *:00/30:00 Asia/Ho_Chi_Minh', 'Mỗi 30 phút'],
  ['*-*-* *:00:00 Asia/Ho_Chi_Minh', 'Mỗi giờ'],
  ['*-*-* 00,02,04,06,09,10,13,14,17,18,21,22:01:00 Asia/Ho_Chi_Minh', 'Lịch Draft cũ (12 lần/ngày)'],
];

const $ = (id) => document.getElementById(id);
const state = { scope: '', day: '', q: '', s: '', bot: '', tab: 'overview', admin: '' };
let overview = null;
let detail = null;
let lastOk = 0;
let failed = false;
let sequence = 0;
let timer = 0;
let toastTimer = 0;
let listScroll = 0;
let notice = '';
let logLines = 100;
let communityLogKind = 'dryrun';
let confirmAction = null;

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

/** The shape of what is coming. Screen readers get `label` instead of the bars. */
function skeleton(kind, label) {
  const bar = (name) => el('span', { class: `sk sk-${name}` });
  const row = () => el('div', { class: 'sk-row' }, bar('title'), bar('line'), bar('short'));
  const parts = {
    list: () => [row(), row(), row(), row()],
    cards: () => [bar('title'), el('div', { class: 'sk-cards' }, [1, 2, 3, 4].map(() => el('div', { class: 'sk-card' }, bar('title'), bar('line'), bar('line'), bar('short'))))],
    form: () => [1, 2, 3, 4].map(() => el('div', { class: 'sk-field' }, bar('short'), bar('input'))),
    detail: () => [bar('title'), bar('line'), bar('line'), bar('short'), bar('block')],
    media: () => [bar('media')],
  };
  return el('div', { class: `skeleton skeleton-${kind}`, role: 'status' }, el('span', { class: 'sr' }, label), el('div', { class: 'sk-parts', 'aria-hidden': 'true' }, parts[kind]()));
}

/** The logo of the vendor, or of the maker of the model: agy also runs models of Claude and OpenAI. */
function vendorLogo(vendor, model = '') {
  const maker = vendor === 'agy' && /^(gemini|claude|gpt)/.exec(model)?.[1];
  const name = { gemini: 'gemini', claude: 'claude', gpt: 'openai' }[maker]
    || { codex: 'openai', claude: 'claude', agy: 'antigravity', deepseek: 'deepseek', gemini: 'gemini' }[vendor];
  return el('img', { class: 'vendor-logo', src: `/static/vendor-${name}.svg`, alt: '', width: '20', height: '20', 'data-logo': name });
}

function morph(current, next) {
  const keyed = new Map();
  for (const node of current.children) if (node.dataset.key) keyed.set(node.dataset.key, node);
  const wanted = [...next.childNodes];
  wanted.forEach((fresh, index) => {
    const key = fresh.nodeType === 1 ? fresh.dataset.key : undefined;
    const old = key ? keyed.get(key) : current.childNodes[index];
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

function showToast(message, kind = 'ok') {
  clearTimeout(toastTimer);
  const node = $('toast');
  node.textContent = message;
  node.className = `toast ${kind}`;
  node.hidden = false;
  toastTimer = setTimeout(() => { node.hidden = true; }, 4500);
}

function askConfirm(title, text, label, danger, onOk) {
  $('confirm-title').textContent = title;
  $('confirm-text').textContent = text;
  $('confirm-ok').textContent = label || 'Xác nhận';
  $('confirm-ok').className = danger ? 'btn danger' : 'btn primary';
  confirmAction = onOk;
  $('confirm-dialog').showModal();
}

const format = (options) => new Intl.DateTimeFormat('vi-VN', { timeZone: TZ, ...options });
const eventTime = format({ hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
const timeFormat = format({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const dayFormat = format({ day: '2-digit', month: '2-digit' });
const dayMonth = (moment) => {
  const parts = Object.fromEntries(dayFormat.formatToParts(moment).map((p) => [p.type, p.value]));
  return `${parts.day}/${parts.month}`;
};

function when(value) {
  if (!value) return 'chưa có';
  const moment = new Date(value);
  if (Number.isNaN(moment.getTime())) return 'chưa có';
  return `${timeFormat.format(moment)} ${dayMonth(moment)}`;
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

const shortDay = (day) => `${day.slice(8, 10)}/${day.slice(5, 7)}`;
const statusNode = (status, label, icon) => el('span', { class: 'status', 'data-status': status },
  el('span', { class: 'ico', 'aria-hidden': 'true' }, icon || ICONS[status] || '?'), label);

function stripNode(history) {
  const summary = history.filter((h) => h.status !== 'none').map((h) => `${shortDay(h.day)} ${RUN_LABELS[h.status]}`).join(', ');
  return el('span', { class: 'strip', role: 'img', 'aria-label': `${history.length} ngày: ${summary || 'không có lần chạy'}` },
    history.map((h) => el('span', { class: 'cell', 'data-run': h.status, title: `${shortDay(h.day)}: ${RUN_LABELS[h.status]}` }, RUN_ICONS[h.status])));
}

const metricText = (metric) => `${metric.value}${metric.unit && metric.unit !== '%' ? ' ' : ''}${metric.unit}`;
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function availableTabs(bot) {
  const caps = new Set(bot.capabilities || []);
  const tabs = ['overview'];
  if (caps.has('logs') || bot.can_logs) tabs.push('logs');
  if (caps.has('deals_batches')) tabs.push('batches');
  if (caps.has('deals_config')) tabs.push('config');
  if (caps.has('schedule')) tabs.push('schedule');
  if (caps.has('community_roster')) tabs.push('personas');
  if (caps.has('community_runtime')) tabs.push('topics');
  if (caps.has('community_reels')) tabs.push('reels');
  if (caps.has('community_runtime')) tabs.push('community_runtime');
  return tabs;
}

function rowNode(bot) {
  return el('li', { 'data-key': bot.id },
    el('button', { type: 'button', class: 'row', 'data-bot': bot.id, 'data-focus': bot.id, 'aria-current': state.bot === bot.id ? 'true' : null },
      el('span', { class: 'name' }, bot.name),
      statusNode(bot.status, bot.status_label),
      el('span', { class: 'reason' }, bot.reason),
      el('span', { class: 'times' },
        el('span', null, `${bot.dna ? 'Gần nhất' : 'Chạy'}: ${when(bot.last_run?.started_at)}`),
        el('span', null, bot.dna ? bot.account_type : bot.next_run ? `Tiếp: ${when(bot.next_run)}` : bot.schedule || 'Tiếp: chưa rõ')),
      el('span', { class: 'metrics' }, bot.metrics.slice(0, 5).map((m) => el('span', null, `${m.label} `, el('b', null, metricText(m))))),
      stripNode(bot.history)));
}

function renderList() {
  if (!overview) return;
  const dna = overview.scope === 'dna';
  const services = !dna && overview.management?.community_bot;
  $('demo').hidden = !overview.demo;
  $('scope').hidden = !overview.management?.community_bot;
  for (const button of $('scope').children) {
    button.setAttribute('aria-pressed', String(button.dataset.scope === overview.scope));
  }
  $('total-count').previousElementSibling.textContent = services ? 'Tổng dịch vụ' : 'Tổng số bot';
  $('error-count').previousElementSibling.textContent = services ? 'Dịch vụ lỗi' : 'Bot lỗi';
  $('total-count').textContent = overview.bots.length;
  for (const status of ['ok', 'error']) {
    $(status + '-count').textContent = overview.bots.filter(bot => bot.status === status).length;
  }
  for (const tile of document.querySelectorAll('[data-filter]')) {
    tile.setAttribute('aria-pressed', String(!state.q && tile.dataset.filter === state.s));
  }
  $('todo-title').textContent = `Cần xử lý (${overview.todo.length})`;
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
  const title = services ? 'Dịch vụ' : 'Bot';
  const count = shown.length === overview.bots.length ? shown.length : `${shown.length}/${overview.bots.length}`;
  $('bots-title').textContent = `${title} (${count})`;
  $('banner').hidden = !overview.scope_warning && overview.activity_readable;
  $('banner').textContent = overview.scope_warning || (dna
    ? 'Không đọc được nhật ký Community. Kiểm tra events_path trong cấu hình.'
    : 'Không đọc được thư mục hoạt động. Kiểm tra activity_dir trong config.');
}

function panel(title, key, ...children) {
  return el('section', { class: 'card panel', 'data-key': key }, el('h3', null, title), el('div', { class: 'c' }, ...children));
}

function controlBar(bot) {
  if (!bot.controllable) return null;
  const isTimer = Boolean(bot.unit && bot.unit.endsWith('.timer'));
  const enabled = bot.unit_enabled === true;
  const buttons = [
    el('button', { type: 'button', class: 'btn primary sm', 'data-ctrl': 'run_now', 'data-focus': 'ctrl:run' }, 'Chạy ngay'),
  ];
  if (isTimer) {
    buttons.push(enabled
      ? el('button', { type: 'button', class: 'btn sm', 'data-ctrl': 'disable', 'data-focus': 'ctrl:disable' }, 'Tắt lịch')
      : el('button', { type: 'button', class: 'btn success sm', 'data-ctrl': 'enable', 'data-focus': 'ctrl:enable' }, 'Bật lịch'));
  }
  buttons.push(el('button', { type: 'button', class: 'btn danger sm', 'data-ctrl': 'stop', 'data-focus': 'ctrl:stop' }, 'Dừng'));
  return el('div', { class: 'ctrl-bar', 'data-key': 'ctrl' }, ...buttons);
}

function tabBar(bot) {
  const tabs = availableTabs(bot);
  if (!tabs.includes(state.tab)) state.tab = 'overview';
  if (tabs.length <= 1) return null;
  return el('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Chức năng bot', 'data-key': 'tabs' },
    tabs.map((tab) => el('button', {
      type: 'button',
      role: 'tab',
      class: 'tab',
      'data-tab': tab,
      'data-focus': `tab:${tab}`,
      'aria-selected': String(state.tab === tab),
    }, TAB_LABELS[tab])));
}

function headerNodes(bot) {
  const past = overview && overview.day !== overview.today;
  const link = /^https?:\/\//i.test(bot.link) ? el('a', { class: 'ext', href: bot.link, target: '_blank', rel: 'noopener noreferrer', 'data-focus': 'link' }, 'Mở trang của bot') : null;
  return el('div', { 'data-key': 'head' },
    el('div', { class: 'head' }, el('h2', { id: 'detail-title', tabindex: '-1', 'data-focus': 'title' }, bot.name), statusNode(bot.status, bot.status_label)),
    el('p', null, bot.reason),
    bot.next_step ? el('p', { class: 'muted' }, `Việc tiếp theo: ${bot.next_step}`) : null,
    bot.description ? el('p', { class: 'muted' }, [bot.description, bot.account_type].filter(Boolean).join(' · ')) : null,
    el('ul', { class: 'meta' },
      el('li', null, `Ngày ${shortDay(bot.day)}${past ? ' (xem lại)' : ''}`),
      bot.schedule ? el('li', null, `Lịch: ${bot.schedule}`) : null,
      bot.next_run ? el('li', null, `Chạy tiếp: ${when(bot.next_run)}`) : null,
      bot.unit ? el('li', null, `Unit: ${bot.unit}${bot.unit_enabled === true ? ' (bật)' : bot.unit_enabled === false ? ' (tắt)' : ''}`) : null),
    link,
    controlBar(bot),
    tabBar(bot));
}

const CONTENT_LABELS = { post: 'Bài viết', reply: 'Câu trả lời', comment: 'Bình luận' };
const CONTENT_STATES = {
  pending: 'Đang chờ xử lý', processing: 'Đang xử lý', edited: 'Đã chỉnh sửa',
  withdrawn: 'Đã thu hồi', failed: 'Yêu cầu không thành công',
};

function contentActions(event) {
  const control = event.control;
  if (!control) return null;
  const action = (operation, label) => el('button', {
    type: 'button', class: 'btn sm', 'aria-haspopup': 'dialog',
    'data-content-action': operation, 'data-slot': event.slot, 'data-version': control.version,
    'data-focus': `content:${event.slot}:${operation}`,
  }, label);
  const buttons = [];
  if (control.state === 'pending') {
    buttons.push(action('cancel', 'Hủy yêu cầu'));
  } else if (!['processing', 'withdrawn'].includes(control.state)) {
    if (control.editable) buttons.push(action('edit', 'Chỉnh sửa'));
    if (control.withdrawable) buttons.push(action('withdraw', 'Thu hồi'));
  }
  const message = control.message || CONTENT_STATES[control.state]
    || (!control.editable && event.content?.includes('[ẩn]') ? 'Không thể sửa nội dung có thông tin đã ẩn.' : '');
  return el('div', { class: 'content-actions', 'data-state': control.state },
    buttons, message ? el('span', null, message) : null);
}

function eventContent(event) {
  if (event.status === 'draft_error') {
    return el('p', { class: 'muted' }, 'Chưa tạo được nội dung cho lượt này.');
  }
  if (event.content === undefined && !event.control) return null;
  if (!event.content && !event.control) return el('p', { class: 'muted' }, 'Không tìm thấy nội dung đã lưu cho lượt này.');
  const label = ['verified', 'already_present'].includes(event.status)
    ? CONTENT_LABELS[event.action_key] : 'Bản nháp';
  const withdrawn = event.control?.state === 'withdrawn';
  return el('div', { class: 'event-content' },
    el('strong', null, label),
    !withdrawn && event.content ? el('blockquote', { dir: 'auto' }, event.content) : null,
    contentActions(event));
}

function blockedDetail(event) {
  const d = event.detail;
  if (!d) return event.reason ? el('p', { class: 'muted' }, event.reason) : null;
  const row = (label, ...value) => el('div', null, el('dt', null, label), el('dd', { dir: 'auto' }, ...value));
  return el('dl', { class: 'event-why' },
    row('Lý do chặn', event.reason),
    d.quote ? row('Trùng với', d.source + (d.title ? ` · ${d.title}` : ''), el('q', null, d.quote)) : null,
    d.excerpt ? row('Đoạn vi phạm', el('q', null, d.excerpt)) : null,
    d.fix ? row('Cách khắc phục', d.fix) : null);
}

function eventPanel(bot) {
  const rows = bot.events.map((event, index) => {
    const refs = [event.slot && `Lượt ${event.slot}`, event.target && `Bài ${event.target}`,
      event.related && `Liên quan ${event.related}`].filter(Boolean);
    return el('article', { class: 'run event', 'data-key': `${event.time}:${event.status}:${index}` },
      el('div', { class: 'top' },
        el('time', { datetime: event.time }, eventTime.format(new Date(event.time))),
        event.action ? el('b', null, event.action) : null,
        statusNode(event.level, event.result, event.level === 'unknown' ? '·' : null)),
      event.title ? el('p', null, event.title) : null,
      eventContent(event),
      blockedDetail(event),
      refs.length ? el('p', { class: 'event-meta' }, refs.join(' · ')) : null,
      event.run_id && BotAI.runLink(bot, event.run_id));
  });
  return panel(`Nhật ký hoạt động (${bot.event_count})`, 'activity',
    rows.length ? rows : el('p', { class: 'muted' }, bot.reason),
    bot.event_count > rows.length ? el('p', { class: 'muted' }, `Hiển thị ${rows.length} sự kiện mới nhất trong ngày.`) : null);
}

function overviewNodes(bot) {
  if (bot.dna && !overview.activity_readable) return [panel('Nhật ký hoạt động', 'activity', $('banner').textContent)];
  const metrics = bot.metrics.length ? panel('Số liệu trong ngày', 'metrics',
    el('dl', { class: 'kv' }, bot.metrics.map((m) => el('div', null, el('dt', null, m.label), el('dd', null, metricText(m)))))) : null;
  if (bot.dna) return [BotAI.runLink(bot), eventPanel(bot), metrics];
  const runs = panel(`Lần chạy trong ngày (${bot.runs.length})`, 'runs', bot.runs.length ? bot.runs.map((run, index) => el('div', { class: 'run', 'data-key': `${run.id}:${run.started_at}:${bot.runs.length - index}` },
    el('div', { class: 'top' },
      statusNode(run.status === 'failed' ? 'error' : run.status === 'running' ? 'unknown' : run.status, capital(RUN_LABELS[run.status]), RUN_ICONS[run.status]),
      el('span', null, `${when(run.started_at)}${run.finished_at ? ` đến ${when(run.finished_at)}` : ''}`)),
    run.summary ? el('p', null, run.summary) : null,
    run.id && BotAI.runLink(bot, run.id),
    el('p', { class: 'muted' }, run.agent ? `Agent: ${[run.agent.vendor, run.agent.model].filter(Boolean).join(' · ')}` : 'Không dùng agent')))
    : el('p', { class: 'muted' }, 'Không có lần chạy được ghi trong ngày này.'));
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
  const community = bot.id === overview.management?.community_bot
    ? el('button', { class: 'btn', 'data-scope': 'dna', type: 'button' }, 'Xem bot Community và nhật ký từng DNA') : null;
  return [community, runs, attention, metrics, ...sections];
}

function renderDetailHeader() {
  const open = Boolean(state.bot);
  $('detail').hidden = !open;
  $('main').classList.toggle('has-detail', open);
  if (!open) {
    patch($('detail-body'));
    $('tab-panel').hidden = true;
    $('tab-panel').replaceChildren();
    return;
  }
  if (detail && detail.id === state.bot) {
    const tabs = availableTabs(detail);
    if (!tabs.includes(state.tab)) state.tab = 'overview';
    if (state.tab === 'overview') {
      patch($('detail-body'), headerNodes(detail), ...overviewNodes(detail));
      $('tab-panel').hidden = true;
    } else {
      patch($('detail-body'), headerNodes(detail));
      $('tab-panel').hidden = false;
    }
  } else if (detail && detail.missing === state.bot) {
    patch($('detail-body'), el('p', null, 'Không tìm thấy bot này.'));
    $('tab-panel').hidden = true;
  } else {
    patch($('detail-body'), skeleton('detail', 'Đang tải…'));
    $('tab-panel').hidden = true;
  }
}

class Unauthorized extends Error {}

let confirming = null;

/** Asks for the admin password. One dialog, also when several requests need it at once. */
function confirmAdmin() {
  confirming ||= new Promise((resolve, reject) => {
    let result = Object.assign(new Error('Chưa xác nhận mật khẩu quản trị nên chưa có gì thay đổi.'), { status: 428 });
    const input = el('input', { id: 'admin-confirm', type: 'password', autocomplete: 'current-password', required: 'true' });
    const errorBox = el('p', { class: 'error-text', role: 'alert' });
    const submit = el('button', { type: 'submit', class: 'btn primary' }, 'Xác nhận');
    const cancel = el('button', { type: 'button', class: 'btn' }, 'Huỷ');
    const form = el('form', { class: 'modal-form' },
      el('h2', { id: 'admin-confirm-title' }, 'Nhập mật khẩu quản trị'),
      el('p', { class: 'muted' }, 'Cần khi sửa, thay hoặc xoá thông tin đang có. Nhập một lần, dùng được trong 15 phút.'),
      el('div', { class: 'field' }, el('label', { for: 'admin-confirm' }, 'Mật khẩu quản trị'), input),
      errorBox, el('div', { class: 'dialog-actions' }, cancel, submit));
    const dialog = el('dialog', { 'aria-labelledby': 'admin-confirm-title' }, form);
    cancel.addEventListener('click', () => dialog.close());
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      submit.disabled = true;
      errorBox.textContent = '';
      try {
        await apiJson('/api/admin/confirm', { method: 'POST', body: JSON.stringify({ password: input.value }) });
        result = null;
        dialog.close();
      } catch (error) {
        if (error instanceof Unauthorized) { result = error; dialog.close(); return; }
        errorBox.textContent = error.status ? error.message : 'Chưa gửi được yêu cầu. Hãy thử lại.';
        submit.disabled = false;
        input.select();
      }
    });
    dialog.addEventListener('close', () => {
      input.value = '';
      dialog.remove();
      confirming = null;
      if (result) reject(result); else resolve();
    });
    document.body.append(dialog);
    dialog.showModal();
    input.focus();
  });
  return confirming;
}

async function apiJson(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
  const response = await fetch(url, {
    ...options,
    headers,
    cache: 'no-store',
    signal: AbortSignal.timeout(20000),
  });
  if (response.status === 401) throw new Unauthorized();
  if (response.status === 404 && !options.method) return null;
  if (response.status === 428) {
    await confirmAdmin();
    return apiJson(url, options);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || `HTTP ${response.status}`), {status:response.status});
  return data;
}

function openContentDialog(bot, event, operation) {
  const dialog = $('content-dialog');
  const form = $('content-form');
  const input = $('content-text');
  const submit = $('content-submit');
  const cancel = $('content-cancel');
  const errorBox = $('content-error');
  const editing = operation === 'edit';
  const withdrawing = operation === 'withdraw';
  const label = CONTENT_LABELS[event.action_key].toLowerCase();
  const { minimum = 1, limit, version } = event.control;
  const confirmLabel = editing ? 'Lưu thay đổi' : withdrawing ? 'Thu hồi' : 'Hủy yêu cầu';
  $('content-title').textContent = editing ? `Chỉnh sửa ${label}`
    : withdrawing ? `Thu hồi ${label}?` : 'Hủy yêu cầu đang chờ?';
  $('content-context').textContent = `${bot.name} · Lượt ${event.slot}`;
  $('content-note').textContent = overview.demo
    ? 'Chế độ demo áp dụng thay đổi ngay tại đây. Nội dung trên Community không thay đổi.'
    : editing ? 'Bot sẽ cập nhật nội dung trên Community ở lượt chạy tiếp theo.'
      : withdrawing ? 'Bot sẽ gỡ nội dung này khỏi Community ở lượt chạy tiếp theo. Nhật ký vẫn giữ thông tin về lượt đăng.'
        : 'Bot sẽ bỏ qua yêu cầu này và giữ nguyên nội dung trên Community.';
  $('content-preview').hidden = editing || !event.content;
  $('content-preview').textContent = editing ? '' : event.content;
  $('content-field').hidden = !editing;
  input.value = editing ? event.content : '';
  cancel.textContent = editing ? 'Hủy' : 'Quay lại';
  submit.className = withdrawing ? 'btn danger' : 'btn primary';
  errorBox.textContent = '';
  let busy = false;
  let stale = false;

  function updateForm(validate = false) {
    const text = input.value.trim();
    const length = Array.from(input.value).length;
    const tooShort = Array.from(text).length < minimum;
    if (validate) {
      errorBox.textContent = !text ? 'Hãy nhập nội dung.'
        : tooShort ? `Nội dung cần ít nhất ${minimum} ký tự.`
        : length > limit ? `Vui lòng bớt ${length - limit} ký tự.` : '';
    }
    $('content-count').textContent = `${length}/${limit} ký tự`;
    input.setAttribute('aria-invalid', String(editing && (tooShort || length > limit)));
    input.readOnly = busy || stale;
    cancel.disabled = busy;
    submit.textContent = busy ? 'Đang gửi…' : confirmLabel;
    submit.disabled = busy || stale || (editing && (tooShort || length > limit || text === event.content.trim()));
  }
  input.oninput = () => updateForm(true);
  cancel.onclick = () => dialog.close();
  dialog.oncancel = (e) => { if (busy) e.preventDefault(); };
  dialog.onclose = () => {
    if (dialog.open) return;
    input.value = $('content-preview').textContent = '';
    form.onsubmit = input.oninput = dialog.oncancel = dialog.onclose = null;
  };
  form.onsubmit = async function sendChange(e) {
    e.preventDefault();
    if (submit.disabled) return;
    const payload = {
      bot: bot.id, day: bot.day, slot: event.slot, version, operation,
      text: editing ? input.value.trim() : '',
    };
    busy = true;
    errorBox.textContent = '';
    updateForm();
    try {
      const result = await apiJson('/api/community/content', { method: 'POST', body: JSON.stringify(payload) });
      if (form.onsubmit === sendChange) dialog.close();
      showToast(result.message || 'Đã ghi nhận yêu cầu.');
      await load();
    } catch (error) {
      if (error instanceof Unauthorized) return showLogin();
      if (form.onsubmit !== sendChange) return;
      busy = false;
      stale = error.status === 409;
      errorBox.textContent = stale
        ? 'Nội dung hoặc yêu cầu đã thay đổi. Hãy đóng hộp thoại và kiểm tra lại nhật ký.'
        : error.status ? error.message : 'Không nhận được phản hồi. Hãy kiểm tra nhật ký trước khi thử lại.';
      updateForm();
      if (stale || !error.status) load();
    }
  };
  updateForm();
  dialog.showModal();
  (editing ? input : cancel).focus();
}

async function runControl(bot, action) {
  const exec = async () => {
    try {
      const res = await apiJson(`/api/bots/${encodeURIComponent(bot.id)}/control`, {
        method: 'POST',
        body: JSON.stringify({ action }),
      });
      showToast(res.message || 'Đã thực thi.', res.ok ? 'ok' : 'error');
      await load();
    } catch (error) {
      if (error instanceof Unauthorized) return showLogin();
      showToast(error.message || 'Thao tác thất bại.', 'error');
    }
  };
  if (action === 'stop') {
    askConfirm('Dừng bot', `Bạn có chắc muốn dừng ${bot.name} (${bot.unit})?`, 'Dừng', true, exec);
    return;
  }
  if (action === 'disable') {
    askConfirm('Tắt lịch tự động', `Tắt lịch ${bot.unit}? Bot sẽ không tự chạy nữa cho tới khi bật lại.`, 'Tắt lịch', false, exec);
    return;
  }
  if (action === 'enable' && bot.id === 'nexora-community') {
    askConfirm(
      'Bật lịch Nexora Community',
      'Lưu ý: lần chạy gần nhất ngày 22/12 có lỗi timeout Playwright ở Feed/Inbox. Bạn chắc chắn muốn bật lịch chạy mỗi 5 phút ngay lúc này?',
      'Bật lịch',
      false,
      exec,
    );
    return;
  }
  await exec();
}

async function loadLogsTab(botId) {
  const host = $('tab-panel');
  host.replaceChildren(skeleton('list', 'Đang tải nhật ký…'));
  try {
    const data = await apiJson(`/api/bots/${encodeURIComponent(botId)}/logs?lines=${logLines}`);
    if (state.bot !== botId || state.tab !== 'logs') return;
    if (!data) {
      host.replaceChildren(el('p', { class: 'muted' }, 'Không tìm thấy nguồn nhật ký.'));
      return;
    }
    const select = el('select', { id: 'log-lines', 'aria-label': 'Số dòng nhật ký' },
      [50, 100, 200].map((n) => el('option', { value: String(n), selected: logLines === n ? 'true' : null }, `${n} dòng`)));
    select.addEventListener('change', () => { logLines = Number(select.value); loadLogsTab(botId); });
    const refresh = el('button', { type: 'button', class: 'btn sm' }, 'Làm mới');
    refresh.addEventListener('click', () => loadLogsTab(botId));
    const linesText = data.lines && data.lines.length ? data.lines.join('\n') : '(Chưa có dòng nhật ký nào)';
    host.replaceChildren(
      el('section', { class: 'card panel' },
        el('div', { class: 'panel-head' },
          el('h3', null, `Nhật ký ${data.unit || ''}`),
          el('div', { class: 'toolbar' }, select, refresh)),
        el('div', { class: 'c' },
          !data.ok ? el('p', { class: 'muted' }, 'Không thể đọc journalctl đầy đủ:') : null,
          el('pre', { class: 'logbox' }, linesText))),
    );
  } catch (error) {
    if (error instanceof Unauthorized) return showLogin();
    host.replaceChildren(el('p', { class: 'error-text' }, error.message || 'Không tải được nhật ký.'));
  }
}

async function loadBatchesTab() {
  const host = $('tab-panel');
  host.replaceChildren(skeleton('list', 'Đang tải danh sách file xuất…'));
  try {
    const data = await apiJson('/api/deals/batches');
    if (state.tab !== 'batches') return;
    const refresh = el('button', { type: 'button', class: 'btn sm' }, 'Làm mới');
    refresh.addEventListener('click', loadBatchesTab);
    const rows = (data?.batches || []).map((b) => el('tr', null,
      el('td', null, b.group),
      el('td', null, b.name),
      el('td', null, `${b.rows}`),
      el('td', null, b.pending > 0
        ? el('span', { class: 'badge warn' }, `${b.pending} chờ`)
        : el('span', { class: 'badge ok' }, 'Đã import')),
      el('td', null, formatBytes(b.bytes)),
      el('td', null, when(b.modified_at)),
      el('td', null,
        el('div', { class: 'batch-actions' },
          el('a', { class: 'btn sm primary', href: `/api/deals/batches/${encodeURIComponent(b.name)}`, download: b.name }, 'Tải JSON'),
          b.csv ? el('a', { class: 'btn sm', href: `/api/deals/batches/${encodeURIComponent(b.csv.name)}`, download: b.csv.name }, 'Tải CSV') : null))));
    host.replaceChildren(
      el('section', { class: 'card panel' },
        el('div', { class: 'panel-head' },
          el('h3', null, `File xuất Deals (${data?.total_files || 0})`),
          el('div', { class: 'toolbar' },
            el('span', { class: 'badge action' }, `${data?.pending_batches || 0} batch còn dòng chờ`),
            refresh)),
        el('div', { class: 'c' },
          rows.length
            ? el('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': 'Danh sách batch' },
              el('table', null,
                el('thead', null, el('tr', null, ['Nhóm', 'File', 'Số dòng', 'Trạng thái', 'Dung lượng', 'Cập nhật', 'Tải về'].map((h) => el('th', { scope: 'col' }, h)))),
                el('tbody', null, rows)))
            : el('p', { class: 'muted' }, 'Chưa có file batch nào trong thư mục batches.'))),
    );
  } catch (error) {
    if (error instanceof Unauthorized) return showLogin();
    host.replaceChildren(el('p', { class: 'error-text' }, error.message || 'Không tải được danh sách file.'));
  }
}

async function loadDealsConfigTab() {
  const host = $('tab-panel');
  host.replaceChildren(skeleton('form', 'Đang tải cấu hình crawl…'));
  try {
    const cfg = await apiJson('/api/deals/config');
    if (state.tab !== 'config' || !cfg) return;
    const form = el('form', { id: 'deals-config-form', class: 'modal-form' });

    const marketChecks = ['US', 'VN'].map((m) => {
      const box = el('input', { type: 'checkbox', name: `market_${m}`, checked: cfg.crawl.markets[m] ? 'true' : null });
      return el('label', { class: 'check-item' }, box, m === 'US' ? 'Bật thị trường Mỹ (US)' : 'Bật thị trường Việt Nam (VN)');
    });
    const sourceBlocks = ['US', 'VN'].map((m) => el('div', { class: 'field' },
      el('label', null, m === 'US' ? 'Nguồn Mỹ (US)' : 'Nguồn Việt Nam (VN)'),
      el('div', { class: 'check-grid' },
        (cfg.available_sources[m] || []).map((src) => {
          const box = el('input', {
            type: 'checkbox',
            name: `src_${m}`,
            value: src.key,
            checked: cfg.crawl.sources[m].includes(src.key) ? 'true' : null,
          });
          return el('label', { class: 'check-item' }, box, src.label);
        }))));

    const policyInputs = cfg.policy_specs.map((spec) => el('div', { class: 'field' },
      el('label', { for: `pol-${spec.key}` }, spec.key),
      el('input', {
        id: `pol-${spec.key}`,
        name: `pol_${spec.key}`,
        type: 'number',
        min: String(spec.min),
        max: String(spec.max),
        value: String(cfg.policy[spec.key]),
        required: 'true',
      }),
      el('span', { class: 'hint' }, `${spec.meaning} (mặc định: ${spec.default}, ${spec.min}–${spec.max})`)));

    const resetBtn = el('button', { type: 'button', class: 'btn' }, 'Khôi phục mặc định');
    resetBtn.addEventListener('click', () => {
      askConfirm('Khôi phục mặc định', 'Xoá policy-override.json và quay về ngưỡng mặc định trong policy.md?', 'Khôi phục', false, async () => {
        try {
          await apiJson('/api/deals/config/reset', { method: 'POST', body: '{}' });
          showToast('Đã khôi phục policy mặc định.');
          loadDealsConfigTab();
        } catch (err) {
          showToast(err.message || 'Khôi phục thất bại.', 'error');
        }
      });
    });

    form.append(
      panel('Thị trường & Nguồn crawl', 'dc-sources',
        el('div', { class: 'check-grid' }, marketChecks),
        ...sourceBlocks),
      panel('Ngưỡng chính sách (Policy)', 'dc-policy',
        cfg.has_policy_override ? el('p', { class: 'muted' }, 'Đang dùng giá trị tuỳ chỉnh (policy-override.json).') : null,
        el('div', { class: 'form-grid' }, policyInputs)),
      panel('Agent OAuth (Grand Opening)', 'dc-agent',
        el('div', { class: 'form-grid' },
          el('div', { class: 'field' },
            el('label', { for: 'ag-timeout' }, 'timeout_seconds (30–3600)'),
            el('input', { id: 'ag-timeout', name: 'ag_timeout', type: 'number', min: '30', max: '3600', value: String(cfg.agent.timeout_seconds) })),
          el('div', { class: 'field' },
            el('label', { for: 'ag-total' }, 'total_seconds (60–14400)'),
            el('input', { id: 'ag-total', name: 'ag_total', type: 'number', min: '60', max: '14400', value: String(cfg.agent.total_seconds) }))),
        BotAI.managedLink()),
      el('div', { class: 'dialog-actions' },
        resetBtn,
        el('button', { type: 'submit', class: 'btn primary' }, 'Lưu cấu hình')),
    );

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const policy = {};
      for (const spec of cfg.policy_specs) {
        policy[spec.key] = Number(form.elements[`pol_${spec.key}`].value);
      }
      const crawl = {
        markets: {
          US: Boolean(form.elements.market_US.checked),
          VN: Boolean(form.elements.market_VN.checked),
        },
        sources: {
          US: [...form.querySelectorAll('input[name="src_US"]:checked')].map((n) => n.value),
          VN: [...form.querySelectorAll('input[name="src_VN"]:checked')].map((n) => n.value),
        },
      };
      const agent = {
        timeout_seconds: Number(form.elements.ag_timeout.value),
        total_seconds: Number(form.elements.ag_total.value),
      };
      try {
        await apiJson('/api/deals/config', { method: 'PUT', body: JSON.stringify({ policy, crawl, agent: cfg.managed ? undefined : agent }) });
        showToast('Đã lưu cấu hình Nexora Deals.');
        loadDealsConfigTab();
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        showToast(err.message || 'Lưu cấu hình thất bại.', 'error');
      }
    });
    if (cfg.managed) {
      for (const input of form.querySelectorAll('[name^="ag_"]')) input.disabled = true;
    }
    host.replaceChildren(form);
  } catch (error) {
    if (error instanceof Unauthorized) return showLogin();
    host.replaceChildren(el('p', { class: 'error-text' }, error.message || 'Không tải được cấu hình.'));
  }
}

function openPersonaDialog(persona = null) {
  const form = $('persona-form');
  form.dataset.mode = persona ? 'edit' : 'add';
  form.dataset.originalDna = persona ? persona.dna : '';
  $('persona-dialog-title').textContent = persona ? `Sửa Persona: ${persona.dna}` : 'Thêm Persona';
  $('pf-dna').value = persona?.dna || '';
  $('pf-display-name').value = persona?.display_name || '';
  $('pf-email').value = persona?.email || '';
  $('pf-type').value = persona?.type || 'Personal';
  $('pf-handle').value = persona?.page_handle || '';
  $('pf-activation').value = persona?.activation || 'pending';
  $('pf-disclosure').value = persona?.identity_disclosure || 'needs_recheck';
  $('pf-former').value = (persona?.former_display_names || []).join(', ');
  $('pf-motivation').value = persona?.profile?.motivation || '';
  $('pf-voice').value = persona?.profile?.voice || '';
  $('pf-skip').value = persona?.profile?.when_to_skip || '';
  $('pf-image-style').value = persona?.profile?.image_style || '';
  $('persona-error').textContent = '';
  $('persona-dialog').showModal();
  $('pf-dna').focus();
}

async function loadPersonasTab() {
  const host = $('tab-panel');
  host.replaceChildren(skeleton('cards', 'Đang tải danh sách AI Personas…'));
  try {
    const data = await apiJson('/api/community/roster');
    if (state.tab !== 'personas' || !data) return;

    const addBtn = el('button', { type: 'button', class: 'btn primary sm' }, '+ Thêm Persona');
    addBtn.addEventListener('click', () => openPersonaDialog(null));
    const syncBtn = el('button', { type: 'button', class: 'btn sm' }, 'Đồng bộ báo cáo');
    syncBtn.addEventListener('click', async () => {
      try {
        const res = await apiJson('/api/community/sync-activity', { method: 'POST', body: '{}' });
        showToast(`Đã đồng bộ ${res.personas} persona (${res.days_written.length} ngày).`);
        await load();
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        showToast(err.message || 'Đồng bộ thất bại.', 'error');
      }
    });

    const loginBtn = data.logins ? el('button', { type: 'button', class: 'btn sm' }, 'Đăng nhập Nexora') : null;
    loginBtn?.addEventListener('click', PersonaLogins.open);

    const cards = data.accounts.map((acc) => {
      const editBtn = el('button', { type: 'button', class: 'btn sm' }, 'Sửa');
      editBtn.addEventListener('click', () => openPersonaDialog(acc));
      const delBtn = el('button', { type: 'button', class: 'btn danger sm' }, 'Xoá');
      delBtn.addEventListener('click', () => {
        askConfirm(
          `Xoá Persona ${acc.dna}`,
          `Xoá ${acc.display_name} (${acc.dna}) khỏi roster.json? Hệ thống sẽ tự backup bản cũ trước khi xoá.`,
          'Xoá',
          true,
          async () => {
            try {
              await apiJson(`/api/community/personas/${encodeURIComponent(acc.dna)}`, { method: 'DELETE' });
              showToast(`Đã xoá persona ${acc.dna}.`);
              await Promise.all([load(), loadPersonasTab()]);
            } catch (err) {
              if (err instanceof Unauthorized) return showLogin();
              showToast(err.message || 'Xoá thất bại.', 'error');
            }
          },
        );
      });
      return el('article', { class: 'persona-card', 'data-persona': acc.dna },
        el('div', { class: 'persona-top' },
          el('div', null,
            el('div', { class: 'persona-title' },
              el('strong', null, `${acc.dna} · ${acc.display_name}`),
              el('span', { class: 'badge' }, acc.type),
              acc.session_state === 'ready'
                ? el('span', { class: 'badge ok' }, 'Session sẵn sàng')
                : acc.session_state === 'expired'
                  ? el('span', { class: 'badge error' }, 'Phiên hết hạn')
                  : el('span', { class: 'badge warn' }, 'Chưa có session'),
              el('span', { class: ['pending', 'disabled'].includes(acc.activation) ? 'badge warn' : 'badge' }, ACTIVATIONS[acc.activation] || acc.activation)),
            el('div', { class: 'persona-meta' },
              el('span', null, acc.email),
              acc.page_handle ? el('span', null, `Handle: ${acc.page_handle}`) : null,
              acc.last_event ? el('span', null, `Gần nhất: ${acc.last_event.status} (${when(acc.last_event.time)})`) : null)),
          el('div', { class: 'persona-actions' }, editBtn, delBtn)),
        el('div', { class: 'persona-profile' },
          el('span', null, el('b', null, 'Động cơ: '), acc.profile?.motivation || '—'),
          el('span', null, el('b', null, 'Giọng viết: '), acc.profile?.voice || '—'),
          el('span', null, el('b', null, 'Bỏ lượt: '), acc.profile?.when_to_skip || '—'),
          el('span', null, el('b', null, 'Hình: '), acc.profile?.image_style || 'Theo style chung')));
    });

    host.replaceChildren(
      el('section', { class: 'card panel' },
        el('div', { class: 'panel-head' },
          el('h3', null, `Quản lý AI Personas (${data.summary.total})`),
          el('div', { class: 'toolbar' }, addBtn, loginBtn, syncBtn)),
        el('div', { class: 'c' },
          el('dl', { class: 'kv' },
            el('div', null, el('dt', null, 'Tổng'), el('dd', null, String(data.summary.total))),
            el('div', null, el('dt', null, 'Business'), el('dd', null, String(data.summary.business))),
            el('div', null, el('dt', null, 'Personal'), el('dd', null, String(data.summary.personal))),
            el('div', null, el('dt', null, 'Session sẵn sàng'), el('dd', null, String(data.summary.sessions_ready)))),
          el('div', { class: 'persona-list' }, cards))),
    );
  } catch (error) {
    if (error instanceof Unauthorized) return showLogin();
    host.replaceChildren(el('p', { class: 'error-text' }, error.message || 'Không tải được roster.'));
  }
}

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return '—';
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d} ngày ${h} giờ`;
  if (h > 0) return `${h} giờ ${m} phút`;
  return `${m} phút`;
}

function scheduleCard(timer, onChanged) {
  const isCommunity = timer.unit.startsWith('nexora-community-');
  const statusBadge = timer.enabled === true
    ? el('span', { class: 'badge ok' }, timer.active ? 'Đang bật' : 'Đã enable')
    : el('span', { class: 'badge warn' }, 'Đang tắt');
  const preset = el('select', { 'aria-label': `Mẫu lịch ${timer.unit}` },
    SCHEDULE_PRESETS.map(([val, label]) => el('option', { value: val }, label)));
  const exprInput = el('input', { type: 'text', 'aria-label': `Biểu thức lịch ${timer.unit}`, value: timer.on_calendar, maxlength: '160', placeholder: 'vd: *-*-* 06:00:00 Asia/Ho_Chi_Minh' });
  preset.addEventListener('change', () => { if (preset.value) exprInput.value = preset.value; });
  const persistBox = el('input', { type: 'checkbox', checked: timer.persistent ? 'true' : null });
  const previewBox = el('div', { class: 'preview-box', hidden: 'true' });

  const previewBtn = el('button', { type: 'button', class: 'btn sm' }, 'Kiểm tra lịch');
  previewBtn.addEventListener('click', async () => {
    try {
      const res = await apiJson('/api/schedules/preview', {
        method: 'POST',
        body: JSON.stringify({ on_calendar: exprInput.value.trim() }),
      });
      previewBox.hidden = false;
      if (res.valid) {
        previewBox.className = 'preview-box ok';
        const lines = [`Chuẩn hoá: ${res.normalized}`];
        if (res.next_runs?.length) lines.push(`Lần chạy kế tiếp: ${res.next_runs.join(' · ')}`);
        previewBox.textContent = lines.join(' | ');
      } else {
        previewBox.className = 'preview-box error';
        previewBox.textContent = res.error || 'Biểu thức lịch không hợp lệ.';
      }
    } catch (err) {
      if (err instanceof Unauthorized) return showLogin();
      showToast(err.message || 'Không kiểm tra được lịch.', 'error');
    }
  });

  const saveBtn = el('button', { type: 'button', class: 'btn primary sm' }, 'Lưu lịch');
  saveBtn.addEventListener('click', async () => {
    try {
      await apiJson(`/api/schedules/${encodeURIComponent(timer.unit)}`, {
        method: 'PUT',
        body: JSON.stringify({ on_calendar: exprInput.value.trim(), persistent: Boolean(persistBox.checked) }),
      });
      showToast(`Đã lưu lịch ${timer.unit} (không tự bật timer nếu đang tắt).`);
      if (onChanged) await onChanged();
    } catch (err) {
      if (err instanceof Unauthorized) return showLogin();
      showToast(err.message || 'Lưu lịch thất bại.', 'error');
    }
  });

  const resetBtn = el('button', { type: 'button', class: 'btn sm' }, 'Mặc định');
  resetBtn.addEventListener('click', () => {
    askConfirm('Khôi phục lịch mặc định', `Xoá override lịch của ${timer.unit} và quay về file gốc?`, 'Khôi phục', false, async () => {
      try {
        await apiJson(`/api/schedules/${encodeURIComponent(timer.unit)}/reset`, { method: 'POST', body: '{}' });
        showToast(`Đã khôi phục lịch mặc định cho ${timer.unit}.`);
        if (onChanged) await onChanged();
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        showToast(err.message || 'Khôi phục thất bại.', 'error');
      }
    });
  });

  const toggleEnabled = timer.enabled === true;
  const toggleBtn = el('button', {
    type: 'button',
    class: toggleEnabled ? 'btn sm' : 'btn success sm',
  }, toggleEnabled ? 'Tắt lịch' : 'Bật lịch');
  toggleBtn.addEventListener('click', () => {
    const exec = async () => {
      try {
        const res = await apiJson(`/api/schedules/${encodeURIComponent(timer.unit)}/toggle`, {
          method: 'POST',
          body: JSON.stringify({ enabled: !toggleEnabled }),
        });
        showToast(res.message || 'Đã cập nhật trạng thái lịch.', res.ok ? 'ok' : 'error');
        await load();
        if (onChanged) await onChanged();
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        showToast(err.message || 'Thao tác thất bại.', 'error');
      }
    };
    if (toggleEnabled) {
      askConfirm('Tắt lịch tự động', `Tắt lịch ${timer.unit}?`, 'Tắt lịch', false, exec);
    } else if (isCommunity) {
      askConfirm(
        `Bật lịch ${timer.unit}`,
        'Lưu ý: Nexora Community từng gặp lỗi timeout Playwright ở Feed/Inbox. Bạn chắc chắn muốn bật lịch này?',
        'Bật lịch',
        false,
        exec,
      );
    } else {
      exec();
    }
  });

  return el('article', { class: 'schedule-card', 'data-schedule': timer.unit },
    el('div', { class: 'schedule-head' },
      el('div', null,
        el('strong', null, timer.label || timer.unit),
        ' ',
        el('span', { class: 'muted' }, `(${timer.unit})`)),
      el('div', { class: 'toolbar' },
        statusBadge,
        timer.has_override ? el('span', { class: 'badge action' }, 'Tuỳ chỉnh') : null)),
    el('p', { class: 'muted' },
      `Lần chạy kế tiếp: ${timer.next_run ? when(timer.next_run) : 'chưa có'} · Mặc định: ${timer.default_on_calendar || '—'}`),
    el('div', { class: 'preset-row' }, preset, exprInput),
    el('div', { class: 'toolbar' },
      el('label', { class: 'check-item' }, persistBox, 'Persistent (chạy bù nếu lỡ lịch)'),
      previewBtn,
      saveBtn,
      resetBtn,
      toggleBtn),
    previewBox);
}

async function loadBotScheduleTab(botId, unitName) {
  const host = $('tab-panel');
  host.replaceChildren(skeleton('list', 'Đang tải lịch chạy…'));
  try {
    const data = await apiJson('/api/schedules');
    if (state.bot !== botId || state.tab !== 'schedule') return;
    const item = (data?.timers || []).find((t) => t.unit === unitName);
    if (!item) {
      host.replaceChildren(el('p', { class: 'muted' }, 'Timer này chưa được cấu hình cho chỉnh lịch.'));
      return;
    }
    host.replaceChildren(el('div', { class: 'schedule-list' }, scheduleCard(item, () => loadBotScheduleTab(botId, unitName))));
  } catch (err) {
    if (err instanceof Unauthorized) return showLogin();
    if (state.admin !== 'schedules') return;
    host.replaceChildren(el('p', { class: 'error-text' }, err.message || 'Không tải được lịch chạy.'));
  }
}

async function loadCommunityRuntimeTab() {
  const host = $('tab-panel');
  host.replaceChildren(skeleton('form', 'Đang tải cài đặt hoạt động…'));
  try {
    const [rt, sched] = await Promise.all([
      apiJson('/api/community/runtime'),
      apiJson('/api/schedules'),
    ]);
    if (state.tab !== 'community_runtime' || !rt) return;

    // 1. Safe manual checks + inline log viewer
    const logPre = el('pre', { class: 'logbox' }, 'Chọn loại log hoặc bấm "Làm mới log".');
    const logKindSel = el('select', { 'aria-label': 'Loại nhật ký tác vụ' }, [
      el('option', { value: 'dryrun', selected: communityLogKind === 'dryrun' ? 'true' : null }, 'Dry-run'),
      el('option', { value: 'audit', selected: communityLogKind === 'audit' ? 'true' : null }, 'Audit session'),
    ]);
    const loadActionLogs = async () => {
      try {
        const res = await apiJson(`/api/community/actions/logs?kind=${encodeURIComponent(communityLogKind)}&lines=80`);
        logPre.textContent = res?.lines?.length ? res.lines.join('\n') : `(Chưa có log cho ${res?.unit || communityLogKind})`;
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        logPre.textContent = err.message || 'Không đọc được log.';
      }
    };
    logKindSel.addEventListener('change', () => { communityLogKind = logKindSel.value; loadActionLogs(); });
    const refreshLogBtn = el('button', { type: 'button', class: 'btn sm' }, 'Làm mới log');
    refreshLogBtn.addEventListener('click', loadActionLogs);

    const makeActionBtn = (label, action, logKind, cls) => {
      const btn = el('button', { type: 'button', class: cls }, label);
      btn.addEventListener('click', async () => {
        try {
          const res = await apiJson('/api/community/actions', {
            method: 'POST',
            body: JSON.stringify({ action }),
          });
          showToast(res.message || 'Đã kích hoạt.', res.ok ? 'ok' : 'error');
          communityLogKind = logKind;
          logKindSel.value = logKind;
          setTimeout(loadActionLogs, 800);
        } catch (err) {
          if (err instanceof Unauthorized) return showLogin();
          showToast(err.message || 'Không kích hoạt được.', 'error');
        }
      });
      return btn;
    };

    const actionsCard = panel('Chạy kiểm tra an toàn (systemd tách biệt)', 'cr-actions',
      el('p', { class: 'muted' }, 'Chạy qua unit systemd riêng (không ảnh hưởng bộ nhớ Bot Hub) và không tự bật lịch chạy.'),
      el('div', { class: 'action-bar' },
        makeActionBtn('Chạy Dry-run ngay', 'dry_run', 'dryrun', 'btn primary sm'),
        makeActionBtn('Kiểm tra Session (Audit)', 'audit', 'audit', 'btn sm')),
      el('div', { class: 'sub-log' },
        el('div', { class: 'toolbar' }, logKindSel, refreshLogBtn),
        logPre));

    // 2. Runtime config form
    const cfg = rt.config;
    const b = rt.bounds;
    const d = rt.defaults;
    const numFields = [
      ['parallel', 'Số luồng AI song song (parallel)'],
      ['post_cooldown_minutes', 'Cooldown cùng bài (phút)'],
      ['reply_cooldown_minutes', 'Cooldown Reply (phút)'],
      ['activity_lookback_hours', 'Cửa sổ cân bằng lượt (giờ)'],
      ['feed_pages', 'Số trang Feed tối đa (feed_pages)'],
    ].map(([key, label]) => el('div', { class: 'field' },
      el('label', { for: `rt-${key}` }, label),
      el('input', {
        id: `rt-${key}`,
        name: key,
        type: 'number',
        min: String(b[key].min),
        max: String(b[key].max),
        value: String(cfg[key]),
        required: 'true',
      }),
      el('span', { class: 'hint' }, `Mặc định: ${d[key]} (${b[key].min}–${b[key].max})`)));

    const reelNumFields = [
      ['reel_max_pending', 'Tối đa Reel chờ duyệt'],
      ['reel_max_per_day', 'Tối đa Reel tạo/ngày'],
      ['reel_storage_limit_mb', 'Giới hạn lưu trữ reels/ (MB)'],
    ].map(([key, label]) => el('div', { class: 'field' },
      el('label', { for: `rt-${key}` }, label),
      el('input', {
        id: `rt-${key}`,
        name: key,
        type: 'number',
        min: String(b[key].min),
        max: String(b[key].max),
        value: String(cfg[key]),
        required: 'true',
      }),
      el('span', { class: 'hint' }, `Mặc định: ${d[key]} (${b[key].min}–${b[key].max})`)));

    const reelEnabledBox = el('input', { type: 'checkbox', name: 'reel_enabled', id: 'rt-reel-enabled' });
    reelEnabledBox.checked = Boolean(cfg.reel_enabled);

    const dnaChoices = [...new Set([...(rt.dnas || []), ...(cfg.priority_dnas || [])])];
    const priorityChecks = dnaChoices.map((dna) => el('label', { class: 'check-item' },
      el('input', { type: 'checkbox', name: 'priority_dna', value: dna, checked: cfg.priority_dnas.includes(dna) ? 'true' : null }),
      dna));

    const blockedWrap = el('div', { class: 'blocked-list' });
    const addBlockedRow = (postId = '', label = '') => {
      const idInput = el('input', { type: 'text', placeholder: 'UUID bài viết (vd: 7accba8f-...)', value: postId, 'data-role': 'bid' });
      const lblInput = el('input', { type: 'text', placeholder: 'Ghi chú / tiêu đề bài', value: label, 'data-role': 'blabel', maxlength: '200' });
      const rmBtn = el('button', { type: 'button', class: 'btn danger sm' }, 'Xoá');
      const row = el('div', { class: 'blocked-row' }, idInput, lblInput, rmBtn);
      rmBtn.addEventListener('click', () => row.remove());
      blockedWrap.append(row);
    };
    for (const [uid, label] of Object.entries(cfg.comment_disabled_posts || {})) addBlockedRow(uid, label);
    const addBlockedBtn = el('button', { type: 'button', class: 'btn sm' }, '+ Thêm bài chặn');
    addBlockedBtn.addEventListener('click', () => addBlockedRow('', ''));

    const resetRtBtn = el('button', { type: 'button', class: 'btn' }, 'Khôi phục mặc định');
    resetRtBtn.addEventListener('click', () => {
      askConfirm('Khôi phục cài đặt mặc định', 'Xoá runtime-config.json và dùng tham số mặc định trong code?', 'Khôi phục', false, async () => {
        try {
          await apiJson('/api/community/runtime/reset', { method: 'POST', body: '{}' });
          showToast('Đã khôi phục cài đặt hoạt động mặc định.');
          loadCommunityRuntimeTab();
        } catch (err) {
          if (err instanceof Unauthorized) return showLogin();
          showToast(err.message || 'Khôi phục thất bại.', 'error');
        }
      });
    });

    const rtForm = el('form', { id: 'community-runtime-form', class: 'modal-form' },
      rt.has_override ? el('p', { class: 'muted' }, 'Đang dùng cấu hình tuỳ chỉnh (runtime-config.json).') : null,
      el('div', { class: 'form-grid' },
        ...numFields,
        el('div', { class: 'field' }, el('span', null, 'Model AI'), BotAI.managedLink())),
      el('div', { class: 'field' },
        el('label', null, 'Priority DNA (ưu tiên trong fair_order)'),
        el('div', { class: 'check-grid' }, priorityChecks)),
      el('div', { class: 'field' },
        el('div', { class: 'toolbar' },
          el('label', null, 'Bài chặn comment/Reply (UUID)'),
          addBlockedBtn),
        blockedWrap),
      el('div', { class: 'field' },
        el('label', null, 'Tạo bản nháp Reel (Video theo chủ đề đã duyệt ở tab Chủ đề và yêu cầu)'),
        el('label', { class: 'check-item' }, reelEnabledBox, 'Bật tự động tạo bản nháp Reel (dừng chờ duyệt ở tab Reels)'),
        el('p', { class: 'hint' }, 'Chọn model viết kịch bản và model tạo video ở ', el('a', { href: '#admin=ai' }, 'AI & Provider'), '.'),
        el('div', { class: 'form-grid' }, ...reelNumFields)),
      el('div', { class: 'dialog-actions' },
        resetRtBtn,
        el('button', { type: 'submit', class: 'btn primary' }, 'Lưu cài đặt')));

    rtForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const disabled = {};
      for (const row of blockedWrap.querySelectorAll('.blocked-row')) {
        const uid = row.querySelector('[data-role="bid"]').value.trim();
        const label = row.querySelector('[data-role="blabel"]').value.trim();
        if (uid) disabled[uid] = label;
      }
      const payload = {
        parallel: Number(rtForm.elements.parallel.value),
        post_cooldown_minutes: Number(rtForm.elements.post_cooldown_minutes.value),
        reply_cooldown_minutes: Number(rtForm.elements.reply_cooldown_minutes.value),
        activity_lookback_hours: Number(rtForm.elements.activity_lookback_hours.value),
        feed_pages: Number(rtForm.elements.feed_pages.value),
        priority_dnas: [...rtForm.querySelectorAll('input[name="priority_dna"]:checked')].map((n) => n.value),
        comment_disabled_posts: disabled,
        reel_enabled: Boolean(reelEnabledBox.checked),
        reel_max_pending: Number(rtForm.elements.reel_max_pending.value),
        reel_max_per_day: Number(rtForm.elements.reel_max_per_day.value),
        reel_storage_limit_mb: Number(rtForm.elements.reel_storage_limit_mb.value),
      };
      try {
        await apiJson('/api/community/runtime', { method: 'PUT', body: JSON.stringify(payload) });
        showToast('Đã lưu cài đặt hoạt động Nexora Community.');
        loadCommunityRuntimeTab();
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        showToast(err.message || 'Lưu cài đặt thất bại.', 'error');
      }
    });

    if (rt.managed) resetRtBtn.disabled = true;
    const rtCard = panel('Tham số hoạt động (runtime-config.json)', 'cr-form', rtForm);

    // 3. The agent that decides, and its Markdown
    const dc = await apiJson('/api/community/decision');
    const dcText = el('textarea', { id: 'dc-text', rows: '18', maxlength: String(dc.longest), spellcheck: 'false', required: 'true' });
    dcText.value = dc.text;
    const dcOn = el('input', { type: 'checkbox', id: 'dc-on' });
    dcOn.checked = dc.enabled;
    const dcReset = el('button', { type: 'button', class: 'btn' }, 'Nạp lại bản mặc định');
    dcReset.addEventListener('click', () => { dcText.value = dc.default; showToast('Đã nạp bản mặc định vào ô soạn. Bấm Lưu để áp dụng.'); });
    const dcForm = el('form', { class: 'modal-form' },
      el('label', { class: 'check-item' }, dcOn, 'Dùng Agent điều phối'),
      el('p', { class: 'muted' }, dc.enabled
        ? 'Agent đang chọn DNA nào làm gì, với bài nào, theo hướng dẫn bên dưới. Danh sách Priority DNA chỉ còn quyết định DNA nào vào nhóm chạy trước.'
        : 'Đang tắt: code chia bài lần lượt cho các DNA. Bật lên để Agent quyết định theo hướng dẫn bên dưới.'),
      el('div', { class: 'field' }, el('label', { for: 'dc-text' }, 'Hướng dẫn cho Agent (Markdown)'), dcText,
        el('span', { class: 'hint' }, 'Áp dụng từ nhóm DNA kế tiếp. Thời gian chờ, bài chặn, duyệt nội dung và kiểm tra trùng ý vẫn do hệ thống giữ. Agent lỗi thì code chia bài như cũ.')),
      el('div', { class: 'dialog-actions' }, dcReset, el('button', { type: 'submit', class: 'btn primary' }, 'Lưu')));
    dcForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      try {
        await apiJson('/api/community/decision', { method: 'PUT', body: JSON.stringify({ text: dcText.value, enabled: dcOn.checked }) });
        showToast(dcOn.checked ? 'Đã lưu. Agent điều phối đang bật.' : 'Đã lưu. Agent điều phối đang tắt.');
        loadCommunityRuntimeTab();
      } catch (err) {
        if (err instanceof Unauthorized) return showLogin();
        showToast(err.message || 'Lưu thất bại.', 'error');
      }
    });
    const dcCard = panel('Agent điều phối (decision.md)', 'cr-decision', dcForm);

    // 4. Community timers
    const commTimers = (sched?.timers || []).filter((t) => t.unit.startsWith('nexora-community-'));
    const schedCard = panel('Lịch chạy Community', 'cr-schedules',
      commTimers.length
        ? el('div', { class: 'schedule-list' }, commTimers.map((t) => scheduleCard(t, loadCommunityRuntimeTab)))
        : el('p', { class: 'muted' }, 'Chưa tìm thấy timer Community nào.'));

    host.replaceChildren(actionsCard, dcCard, rtCard, schedCard);
    loadActionLogs();
  } catch (err) {
    if (err instanceof Unauthorized) return showLogin();
    host.replaceChildren(el('p', { class: 'error-text' }, err.message || 'Không tải được cài đặt hoạt động.'));
  }
}

function openBotTab(tabName) {
  if (!detail || !availableTabs(detail).includes(tabName)) return;
  switchTab(tabName);
}

function loadActiveTab(bot) {
  if (!bot) return;
  if (state.tab === 'logs') loadLogsTab(bot.id);
  else if (state.tab === 'batches') loadBatchesTab();
  else if (state.tab === 'config') loadDealsConfigTab();
  else if (state.tab === 'schedule') loadBotScheduleTab(bot.id, bot.unit);
  else if (state.tab === 'personas') loadPersonasTab();
  else if (state.tab === 'topics') TopicsTab.load();
  else if (state.tab === 'reels' && window.BotReels) {
    window.BotReels.load($('tab-panel'), {
      el, panel, apiJson, showToast, askConfirm, showLogin, Unauthorized, confirmAdmin, when, formatBytes, dialogOf: TopicsTab.dialogOf,
      openVideoTopics: () => {
        if (typeof TopicsTab !== 'undefined' && TopicsTab.setKind) TopicsTab.setKind('video');
        openBotTab('topics');
      },
    });
  } else if (state.tab === 'community_runtime') loadCommunityRuntimeTab();
}

function meterNode(percent, label) {
  const cls = percent >= 90 ? 'meter-bar error' : percent >= 75 ? 'meter-bar warn' : 'meter-bar';
  const bar = el('div', { class: cls });
  bar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  return el('div', { class: 'meter', role: 'progressbar', 'aria-label': label, 'aria-valuenow': String(Math.round(percent)), 'aria-valuemin': '0', 'aria-valuemax': '100' }, bar);
}

async function loadAdminHealth() {
  const host = $('admin-panel');
  host.replaceChildren(skeleton('cards', 'Đang tải tình trạng hệ thống…'));
  try {
    const h = await apiJson('/api/admin/health');
    if (state.admin !== 'health') return;
    if (!h) throw new Error('Không có dữ liệu hệ thống.');
    const smBadge = h.source_mirror.state === 'idle'
      ? el('span', { class: 'badge ok' }, 'Rảnh')
      : h.source_mirror.state === 'busy'
        ? el('span', { class: 'badge warn' }, 'Đang bận')
        : el('span', { class: 'badge' }, 'Chưa rõ');
    const pauseBtn = el('button', { type: 'button', class: 'btn danger' }, 'Tạm dừng tất cả bot');
    pauseBtn.addEventListener('click', () => {
      askConfirm(
        'Tạm dừng tất cả bot',
        'Các bot và lịch chạy được phép điều khiển sẽ dừng và bị vô hiệu hóa cho đến khi bạn bật lại. Bot Hub và dịch vụ hệ thống vẫn hoạt động. Tiếp tục?',
        'Tạm dừng tất cả',
        true,
        async () => {
          try {
            const res = await apiJson('/api/admin/emergency-pause', { method: 'POST', body: '{}' });
            showToast(res.summary || 'Đã tạm dừng.', res.ok ? 'ok' : 'error');
            await Promise.all([load(), loadAdminHealth()]);
          } catch (err) {
            if (err instanceof Unauthorized) return showLogin();
            showToast(err.message || 'Tạm dừng khẩn cấp thất bại.', 'error');
          }
        },
      );
    });
    host.replaceChildren(
      el('div', { class: 'health-grid' },
        el('div', { class: 'health-card' },
          el('span', { class: 'k' }, 'Máy chủ'),
          el('span', { class: 'v' }, h.hostname),
          el('span', { class: 'muted' }, `${h.platform} · ${h.bind}`),
          el('span', { class: 'muted' }, `Thời gian hoạt động: ${formatDuration(h.uptime_seconds)} · Bot Hub: ${formatDuration(h.hub_uptime_seconds)}`)),
        el('div', { class: 'health-card' },
          el('span', { class: 'k' }, `CPU (${h.cpu.cores} luồng)`),
          el('span', { class: 'v' }, `${h.cpu.load_1m}`),
          el('span', { class: 'muted' }, `Load 1m / 5m / 15m: ${h.cpu.load_1m} / ${h.cpu.load_5m} / ${h.cpu.load_15m}`)),
        el('div', { class: 'health-card' },
          el('span', { class: 'k' }, 'RAM'),
          el('span', { class: 'v' }, h.memory.total_mb ? `${h.memory.used_percent}%` : '—'),
          h.memory.total_mb ? meterNode(h.memory.used_percent, 'RAM đã dùng') : null,
          el('span', { class: 'muted' }, h.memory.total_mb ? `Đã dùng ${h.memory.used_mb} / ${h.memory.total_mb} MB (còn ${h.memory.available_mb} MB)` : 'Không đọc được /proc/meminfo')),
        el('div', { class: 'health-card' },
          el('span', { class: 'k' }, `Ổ đĩa (${h.disk.path})`),
          el('span', { class: 'v' }, `${h.disk.used_percent}%`),
          meterNode(h.disk.used_percent, 'Ổ đĩa đã dùng'),
          el('span', { class: 'muted' }, `Còn trống ${h.disk.free_gb} / ${h.disk.total_gb} GB`)),
        el('div', { class: 'health-card' },
          el('span', { class: 'k' }, 'NailHub Source Mirror'),
          el('div', null, smBadge),
          el('span', { class: 'muted' }, h.source_mirror.reason)),
        el('div', { class: 'health-card' },
          el('span', { class: 'k' }, 'Bảo mật & Lịch'),
          el('span', { class: 'v' }, h.auth_enabled ? 'Đã bật mật khẩu' : 'Loopback'),
          el('span', { class: 'muted' }, `${h.controllable_timers || 0} lịch chạy có thể quản lý`))),
      el('div', { class: 'danger-zone' },
        el('h3', null, 'Tạm dừng khẩn cấp'),
        el('p', { class: 'muted' }, 'Dừng các bot và tắt lịch chạy thuộc tài khoản đang quản lý. Bot Hub và các dịch vụ hệ thống vẫn hoạt động.'),
        el('div', null, pauseBtn)));
  } catch (err) {
    if (err instanceof Unauthorized) return showLogin();
    if (state.admin !== 'health') return;
    host.replaceChildren(el('p', { class: 'error-text' }, err.message || 'Không tải được tình trạng máy chủ.'));
  }
}

async function loadAdminSchedules() {
  const host = $('admin-panel');
  host.replaceChildren(skeleton('list', 'Đang tải danh sách lịch chạy…'));
  try {
    const data = await apiJson('/api/schedules');
    if (state.admin !== 'schedules') return;
    const timers = data?.timers || [];
    host.replaceChildren(
      timers.length
        ? el('div', { class: 'schedule-list' }, timers.map((t) => scheduleCard(t, loadAdminSchedules)))
        : el('p', { class: 'muted' }, 'Chưa có timer nào được phép quản lý.'));
  } catch (err) {
    if (err instanceof Unauthorized) return showLogin();
    if (state.admin !== 'schedules') return;
    host.replaceChildren(el('p', { class: 'error-text' }, err.message || 'Không tải được lịch chạy.'));
  }
}

async function loadAdminAudit() {
  const host = $('admin-panel');
  const query = $('audit-search')?.value || '';
  host.replaceChildren(skeleton('list', 'Đang tải nhật ký thao tác…'));
  try {
    const data = await apiJson('/api/admin/audit?limit=150');
    if (state.admin !== 'audit') return;
    const entries = data?.entries || [];
    const searchInput = el('input', { type: 'search', placeholder: 'Lọc theo hành động, IP, đối tượng…', 'aria-label': 'Lọc nhật ký thao tác' });
    searchInput.id = 'audit-search';
    searchInput.value = query;
    const columns = ['Thời gian', 'IP', 'Hành động', 'Đối tượng', 'Kết quả', 'Chi tiết'];
    const tbody = el('tbody');
    const renderRows = () => {
      const q = searchInput.value.trim().toLocaleLowerCase('vi');
      const shown = entries.filter((e) => !q || `${e.client} ${e.action} ${e.target} ${e.summary}`.toLocaleLowerCase('vi').includes(q));
      if (!shown.length) {
        tbody.replaceChildren(el('tr', null, el('td', { colspan: 6 }, 'Không có thao tác phù hợp.')));
        return;
      }
      tbody.replaceChildren(...shown.map((e) => {
        const result = e.ok ? el('span', { class: 'badge ok' }, 'OK') : el('span', { class: 'badge error' }, 'Lỗi');
        const values = [when(e.time), e.client, e.action, e.target, result, e.summary];
        return el('tr', null, values.map((value, i) => el('td', { 'data-label': columns[i] }, value || '—')));
      }));
    };
    searchInput.addEventListener('input', renderRows);
    renderRows();
    host.replaceChildren(
      panel(`Nhật ký thao tác (${entries.length})`, 'audit-panel',
        el('div', { class: 'tools' }, searchInput),
        entries.length
          ? el('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': 'Nhật ký thao tác' },
            el('table', null,
              el('thead', null, el('tr', null, columns.map((h) => el('th', { scope: 'col' }, h)))),
              tbody))
          : el('p', { class: 'muted' }, 'Chưa có thao tác nào được ghi nhận.')));
  } catch (err) {
    if (err instanceof Unauthorized) return showLogin();
    if (state.admin !== 'audit') return;
    host.replaceChildren(el('p', { class: 'error-text' }, err.message || 'Không tải được nhật ký thao tác.'));
  }
}

function loadAdminPassword() {
  const host = $('admin-panel');
  const errBox = el('p', { class: 'error-text', role: 'alert' });
  const okBox = el('p', { class: 'ok-text', role: 'status' });
  const curInput = el('input', { id: 'pw-current', type: 'password', autocomplete: 'current-password', required: 'true' });
  const newInput = el('input', { id: 'pw-new', type: 'password', autocomplete: 'new-password', minlength: '8', required: 'true' });
  const repInput = el('input', { id: 'pw-repeat', type: 'password', autocomplete: 'new-password', minlength: '8', required: 'true' });
  const form = el('form', { id: 'admin-password-form', class: 'modal-form' },
    el('p', { class: 'muted' }, 'Đổi mật khẩu áp dụng ngay lập tức (không cần khởi động lại Bot Hub) và sẽ đăng xuất mọi phiên cũ khác.'),
    el('div', { class: 'field' }, el('label', { for: 'pw-current' }, 'Mật khẩu hiện tại'), curInput),
    el('div', { class: 'field' }, el('label', { for: 'pw-new' }, 'Mật khẩu mới (tối thiểu 8 ký tự)'), newInput),
    el('div', { class: 'field' }, el('label', { for: 'pw-repeat' }, 'Nhập lại mật khẩu mới'), repInput),
    errBox,
    okBox,
    el('div', { class: 'dialog-actions' }, el('button', { type: 'submit', class: 'btn primary' }, 'Đổi mật khẩu')));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errBox.textContent = '';
    okBox.textContent = '';
    if (newInput.value !== repInput.value) {
      errBox.textContent = 'Hai lần nhập mật khẩu mới không khớp.';
      return;
    }
    try {
      const res = await apiJson('/api/admin/password', {
        method: 'POST',
        body: JSON.stringify({ current_password: curInput.value, new_password: newInput.value }),
      });
      curInput.value = newInput.value = repInput.value = '';
      okBox.textContent = res.message || 'Đã đổi mật khẩu.';
      showToast('Đã đổi mật khẩu thành công.');
    } catch (err) {
      if (err instanceof Unauthorized) return showLogin();
      errBox.textContent = err.message || 'Đổi mật khẩu thất bại.';
    }
  });
  host.replaceChildren(panel('Đổi mật khẩu Bot Hub', 'pw-panel', form));
}

const drawer = matchMedia('(max-width: 1099px)');
let collapsed = preference('sidebar') === 'closed';
let menuOpen = false;

function preference(key) {
  try { return localStorage.getItem('bot-hub.' + key); }
  catch { return null; }
}

function remember(key, value) {
  try { localStorage.setItem('bot-hub.' + key, value); }
  catch { /* Settings still work for this session without storage. */ }
}

function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $('theme').title = dark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối';
  $('theme').setAttribute('aria-label', $('theme').title);
}

function renderNavigation() {
  const modal = Boolean(overview && drawer.matches && menuOpen);
  document.querySelector('.skip').inert = modal;
  const visible = Boolean(overview && (drawer.matches ? menuOpen : !collapsed));
  $('sidebar').hidden = !visible;
  $('scrim').hidden = !modal;
  $('workspace').inert = modal;
  $('nav-toggle').hidden = !overview;
  $('nav-toggle').setAttribute('aria-expanded', String(visible));
  $('nav-toggle').title = visible ? 'Thu gọn thanh điều hướng' : 'Mở thanh điều hướng';
  document.body.classList.toggle('with-sidebar', visible && !modal);
  document.body.classList.toggle('menu-open', modal);
}

function closeMenu() {
  if (!menuOpen) return;
  menuOpen = false;
  renderNavigation();
  $('nav-toggle').focus();
}

function renderAdminView() {
  if (!overview) return;
  const enabled = Boolean(overview.management?.enabled);
  if (!enabled && state.admin && !BotAI.tabs.includes(state.admin)) {
    state.admin = '';
    writeHash(false);
  }
  const open = Boolean(state.admin);
  $('admin-nav').hidden = $('manage-nav').hidden = !enabled;
  $('admin-view').hidden = !open;
  $('main').hidden = open;
  $('daybar').hidden = open;
  $('refresh').hidden = open;
  $('reload').hidden = ['schedules', 'password'].includes(state.admin);
  for (const btn of document.querySelectorAll('[data-admin-tab]')) {
    if (btn.dataset.adminTab === state.admin) {
      btn.setAttribute('aria-current', 'page');
      $('location').textContent = $('page-title').textContent = btn.textContent;
    } else btn.removeAttribute('aria-current');
  }
  if (!open) $('admin-panel').replaceChildren();
  if (state.admin !== 'ai') { BotAgents.clear(); BotModels.clear(); }
  renderNavigation();
}

function loadAdminTab() {
  if (!overview) return;
  renderAdminView();
  if (state.admin === 'ai') { BotAgents.load(); BotModels.load(); }
  if (BotAI.tabs.includes(state.admin)) BotAI.load();
  else if (state.admin === 'health') loadAdminHealth();
  else if (state.admin === 'schedules') loadAdminSchedules();
  else if (state.admin === 'audit') loadAdminAudit();
  else if (state.admin === 'password') loadAdminPassword();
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
  BotAgents.clear();
  BotModels.clear();
  PersonaLogins.close();
  BotAI.clear();
  clearTimeout(timer);
  sequence += 1;
  overview = detail = null;
  menuOpen = false;
  renderNavigation();
  $('location').textContent = 'Đăng nhập';
  for (const id of ['main', 'admin-view', 'startup', 'page-head', 'logout']) $(id).hidden = true;
  for (const id of ['todo', 'rows', 'detail-body', 'tab-panel', 'admin-panel']) $(id).replaceChildren();
  $('report-text').value = '';
  for (const id of ['total-count', 'ok-count', 'error-count']) $(id).textContent = '';
  $('refresh').textContent = '';
  for (const id of ['report', 'persona-dialog', 'confirm-dialog', 'content-dialog']) {
    if ($(id).open) $(id).close();
  }
  if ($('login').hidden) {
    $('login').hidden = false;
    $('password').focus();
  }
}

async function load() {
  clearTimeout(timer);
  const run = ++sequence;
  const query = state.day ? `?day=${encodeURIComponent(state.day)}` : '';
  const bot = state.bot;
  try {
    const dna = state.scope === 'dna';
    const params = new URLSearchParams(query);
    if (dna) {
      params.set('scope', 'dna');
      if (bot) params.set('persona', bot);
    }
    const [next, one] = await Promise.all([
      apiJson('/api/overview' + (params.size ? `?${params}` : '')),
      bot && !dna ? apiJson(`/api/bots/${encodeURIComponent(bot)}${query}`) : null,
    ]);
    if (run !== sequence) return;
    const firstLoad = !overview;
    overview = next;
    BotAI.summary(next);
    if (dna && next.scope !== 'dna') {
      state.scope = 'services';
      state.bot = '';
      writeHash(false);
    }
    const selected = dna ? next.bots.find(item => item.id === bot) : one;
    detail = state.bot ? selected || { missing: bot } : null;
    lastOk = Date.now();
    notice = '';
    setFailed(false);
    $('page-head').hidden = false;
    renderAdminView();
    $('login').hidden = true;
    $('startup').hidden = true;
    $('logout').hidden = !overview.auth;
    renderDay();
    renderList();
    renderDetailHeader();
    if (firstLoad && state.admin) loadAdminTab();
    if (firstLoad && !state.admin) BotAI.focusRun();
    if (firstLoad && !state.admin && detail?.id === state.bot && state.tab !== 'overview') loadActiveTab(detail);
    if ($('report').open && $('report-text').value !== overview.report && document.activeElement !== $('report-text')) {
      $('report-text').value = overview.report;
    }
  } catch (error) {
    if (run !== sequence) return;
    if (error instanceof Unauthorized) return showLogin();
    if (String(error.message).includes('400') && state.day) {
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
    if (!overview) {
      $('startup').hidden = false;
      $('startup').textContent = 'Chưa kết nối được. Đang thử lại…';
    }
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
  state.scope = params.get('scope') === 'dna' || (!state.bot && params.get('scope') !== 'services') ? 'dna' : 'services';
  const tab = params.get('tab') || 'overview';
  state.tab = VALID_TABS.has(tab) ? tab : 'overview';
  const adm = params.get('admin') || '';
  state.admin = VALID_ADMIN_TABS.has(adm) ? adm : '';
  if ($('search').value !== state.q) $('search').value = state.q;
  $('filter').value = state.s;
}

function writeHash(push, entry = null) {
  const clean = Object.entries(state).filter(([key, value]) => value && !(key === 'tab' && value === 'overview'));
  const params = new URLSearchParams(clean);
  const url = params.size ? `#${params}` : location.pathname;
  history[push ? 'pushState' : 'replaceState'](entry, '', url);
}

const narrow = window.matchMedia('(max-width: 899px)');

function select(id) {
  if (narrow.matches && !state.bot) listScroll = window.scrollY;
  const entry = { fromList: !state.bot };
  state.bot = id;
  state.tab = 'overview';
  detail = null;
  writeHash(true, entry);
  renderList();
  renderDetailHeader();
  if (narrow.matches) window.scrollTo(0, 0);
  else $('detail').scrollTop = 0;
  const from = document.activeElement;
  load().then(() => {
    const moved = document.activeElement !== from && document.activeElement !== document.body;
    if (!state.admin && state.bot === id && !moved) $('detail-title')?.focus({ preventScroll: true });
  });
}

function switchTab(tab) {
  if (!detail || !VALID_TABS.has(tab)) return;
  state.tab = tab;
  writeHash(false);
  renderDetailHeader();
  if (tab !== 'overview') loadActiveTab(detail);
}

function restoreList(id) {
  renderList();
  renderDetailHeader();
  if (!narrow.matches) return $('rows').querySelector(`[data-bot="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
  window.scrollTo(0, listScroll);
  $('rows').querySelector(`[data-bot="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
}

function back() {
  if (history.state?.fromList) return history.back();
  const id = state.bot;
  state.bot = '';
  state.tab = 'overview';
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

$('main').addEventListener('click', event => {
  const button = event.target.closest('button[data-scope]');
  if (!button || button.dataset.scope === state.scope) return;
  state.scope = button.dataset.scope;
  state.bot = '';
  state.q = $('search').value = '';
  state.s = $('filter').value = '';
  state.tab = 'overview';
  detail = null;
  writeHash(true);
  renderDetailHeader();
  load();
  window.scrollTo(0, 0);
});
for (const id of ['todo', 'rows']) {
  $(id).addEventListener('click', (event) => {
    const button = event.target.closest('button[data-bot]');
    if (button) select(button.dataset.bot);
  });
}
$('detail-body').addEventListener('click', (event) => {
  const contentBtn = event.target.closest('button[data-content-action]');
  if (contentBtn && detail?.id === state.bot) {
    const { slot, version, contentAction } = contentBtn.dataset;
    const row = detail.events.find(item => item.slot === slot && item.control?.version === version);
    if (row) return openContentDialog(detail, row, contentAction);
  }
  const tabBtn = event.target.closest('button[data-tab]');
  if (tabBtn) return switchTab(tabBtn.dataset.tab);
  const ctrlBtn = event.target.closest('button[data-ctrl]');
  if (ctrlBtn && detail && detail.id === state.bot) return runControl(detail, ctrlBtn.dataset.ctrl);
});
$('back').addEventListener('click', back);
setTheme(preference('theme') === 'dark');
$('theme').addEventListener('click', () => {
  setTheme(document.documentElement.dataset.theme !== 'dark');
  remember('theme', document.documentElement.dataset.theme);
});
$('nav-toggle').addEventListener('click', () => {
  if (drawer.matches) menuOpen = true;
  else {
    collapsed = !collapsed;
    remember('sidebar', collapsed ? 'closed' : 'open');
  }
  renderNavigation();
  if (menuOpen) $('nav-close').focus();
});
drawer.addEventListener('change', () => {
  menuOpen = false;
  renderNavigation();
});
$('scrim').addEventListener('click', closeMenu);
$('nav-close').addEventListener('click', closeMenu);
$('sidebar').addEventListener('click', event => {
  const btn = event.target.closest('[data-admin-tab]');
  if (!btn) return;
  closeMenu();
  const next = btn.dataset.adminTab;
  if (state.admin === next && (next || !state.bot)) return;
  state.admin = next;
  if (next === 'costs') return BotAI.navigate({days:'7'});
  if (!next) {
    state.bot = '';
    state.tab = 'overview';
    detail = null;
    renderDetailHeader();
  }
  writeHash(true);
  loadAdminTab();
  if (!next) load();
  window.scrollTo(0, 0);
  $('page-title').focus({ preventScroll: true });
});
$('reload').addEventListener('click', async () => {
  $('reload').disabled = true;
  try {
    if (state.admin === 'ai') { BotAgents.load(true); BotModels.load(); }
    if (BotAI.tabs.includes(state.admin)) await BotAI.load();
    else if (state.admin === 'health') await loadAdminHealth();
    else if (state.admin === 'audit') await loadAdminAudit();
    else await load();
  } finally {
    $('reload').disabled = false;
  }
});
for (const tile of document.querySelectorAll('[data-filter]')) {
  tile.addEventListener('click', () => {
    state.q = $('search').value = '';
    state.s = $('filter').value = tile.dataset.filter;
    writeHash(false);
    renderList();
    $('bots-title').scrollIntoView({ block: 'nearest' });
  });
}
document.querySelector('.skip').addEventListener('click', event => {
  event.preventDefault();
  $(overview ? 'page-title' : 'workspace').focus();
});
$('search').addEventListener('input', () => { state.q = $('search').value; writeHash(false); renderList(); });
$('filter').addEventListener('change', () => { state.s = $('filter').value; writeHash(false); renderList(); });
$('day-prev').addEventListener('click', () => shiftDay(-1));
$('day-next').addEventListener('click', () => shiftDay(1));
$('day-today').addEventListener('click', () => setDay(''));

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
  if (menuOpen) {
    if (event.key === 'Tab') {
      const last = [...$('sidebar').querySelectorAll('button')].filter(button => button.getClientRects().length).at(-1);
      if (event.shiftKey && event.target === $('nav-close') || !event.shiftKey && event.target === last) {
        event.preventDefault();
        (event.shiftKey ? last : $('nav-close')).focus();
      }
    }
    if (event.key === 'Escape') closeMenu();
    return;
  }
  const anyDialog = document.querySelector('dialog[open]');
  if (event.key === 'Escape' && state.bot && !state.admin && !anyDialog && !event.target.matches('input, select, option, textarea')) back();
});
window.addEventListener('popstate', () => {
  if ($('content-dialog').open) $('content-dialog').close();
  closeMenu();
  const previous = { ...state };
  readHash();
  if (state.admin) {
    loadAdminTab();
    return;
  }
  renderAdminView();
  if (previous.bot && !state.bot) restoreList(previous.bot);
  if (previous.scope !== state.scope || previous.bot !== state.bot || previous.day !== state.day) {
    detail = null;
    renderDetailHeader();
    load().then(() => { if (detail && state.tab !== 'overview') loadActiveTab(detail); BotAI.focusRun(); });
  } else if (previous.tab !== state.tab && detail) {
    renderDetailHeader();
    loadActiveTab(detail);
  } else BotAI.focusRun();
  renderList();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(timer);
  else if ($('login').hidden) load();
});
setInterval(() => { if (failed && !document.hidden) renderRefresh(); }, 5000);

$('report-open').addEventListener('click', () => {
  closeMenu();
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
    text.select();
    copied = document.execCommand('copy');
  }
  $('copy-state').textContent = copied ? 'Đã sao chép.' : 'Không sao chép được. Hãy chọn và chép tay.';
});

$('confirm-cancel').addEventListener('click', () => {
  confirmAction = null;
  $('confirm-dialog').close();
});
$('confirm-ok').addEventListener('click', async () => {
  const action = confirmAction;
  confirmAction = null;
  $('confirm-dialog').close();
  if (action) await action();
});

$('persona-cancel').addEventListener('click', () => $('persona-dialog').close());
$('persona-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  $('persona-error').textContent = '';
  const form = $('persona-form');
  const payload = {
    dna: $('pf-dna').value.trim(),
    display_name: $('pf-display-name').value.trim(),
    email: $('pf-email').value.trim(),
    type: $('pf-type').value,
    page_handle: $('pf-handle').value.trim() || null,
    activation: $('pf-activation').value,
    identity_disclosure: $('pf-disclosure').value,
    former_display_names: $('pf-former').value.split(',').map((s) => s.trim()).filter(Boolean),
    profile: {
      motivation: $('pf-motivation').value.trim(),
      voice: $('pf-voice').value.trim(),
      when_to_skip: $('pf-skip').value.trim(),
      image_style: $('pf-image-style').value.trim(),
    },
  };
  try {
    if (form.dataset.mode === 'edit') {
      await apiJson(`/api/community/personas/${encodeURIComponent(form.dataset.originalDna)}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
      showToast(`Đã cập nhật persona ${payload.dna}.`);
    } else {
      await apiJson('/api/community/personas', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      showToast(`Đã thêm persona ${payload.dna}.`);
    }
    $('persona-dialog').close();
    await Promise.all([load(), loadPersonasTab()]);
  } catch (error) {
    if (error instanceof Unauthorized) return showLogin();
    $('persona-error').textContent = error.message || 'Không lưu được persona.';
  }
});

$('login').addEventListener('submit', async (event) => {
  event.preventDefault();
  $('login-error').textContent = '';
  try {
    const response = await fetch('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: $('password').value }),
    });
    if (!response.ok) {
      $('login-error').textContent = (await response.json()).error;
      return;
    }
    $('password').value = '';
    $('login').hidden = true;
    await load();
  } catch {
    $('login-error').textContent = 'Không kết nối được máy chủ.';
  }
});
$('logout').addEventListener('click', async () => {
  closeMenu();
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
