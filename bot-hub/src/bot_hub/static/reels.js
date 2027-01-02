'use strict';

// Bot Hub — Community Reels review queue, Agent QC display, UX/Bug viewer, and separate reel-qc.md editor.
window.BotReels = (() => {
  const STATUS_META = {
    script_review: { label: 'Chờ duyệt kịch bản', tone: 'action' },
    ready: { label: 'Kịch bản đã duyệt, chờ tạo clip', tone: 'ok' },
    pending_review: { label: 'Chờ duyệt clip', tone: 'action' },
    approved: { label: 'Chờ đăng', tone: 'ok' },
    publishing: { label: 'Đang đăng', tone: 'action' },
    published: { label: 'Đã đăng', tone: 'ok' },
    queued: { label: 'Chờ viết kịch bản', tone: 'muted' },
    generating: { label: 'Bot đang làm', tone: 'action' },
    reconcile_required: { label: 'Cần đối chiếu', tone: 'warn' },
    generation_failed: { label: 'Bị lỗi khi làm', tone: 'error' },
    publish_failed: { label: 'Lỗi đăng', tone: 'error' },
    rejected: { label: 'Đã từ chối', tone: 'muted' },
  };
  const FILTERS = [
    ['', 'Tất cả'],
    ['script_review', 'Duyệt kịch bản'],
    ['pending_review', 'Duyệt clip'],
    ['approved', 'Chờ đăng'],
    ['reconcile_required', 'Cần đối chiếu'],
    ['published', 'Đã đăng'],
    ['publish_failed', 'Lỗi đăng'],
    ['generation_failed', 'Lỗi tạo'],
    ['rejected', 'Từ chối'],
  ];

  const FLOW_URL = 'https://labs.google/fx/tools/flow';
  const WORKING = ['queued', 'ready', 'generating'];
  const REQUEST_LONGEST = 2000;
  const usd = (value) => (value == null ? '' : ` · khoảng $${Number(value).toFixed(2)}`);

  const ui = { status: '', q: '', selected: '' };

  async function copyText(text, showToast) {
    if (!text) {
      showToast('Chưa có prompt để sao chép.', 'error');
      return;
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        showToast('Đã sao chép prompt cho Google Flow.');
        return;
      }
    } catch {
      // Fall back to textarea copy below.
    }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.append(ta);
    ta.select();
    try {
      document.execCommand('copy');
      showToast('Đã sao chép prompt cho Google Flow.');
    } catch {
      showToast('Không thể tự sao chép. Hãy bôi đen prompt bên dưới.', 'error');
    } finally {
      ta.remove();
    }
  }

  function styledBadge(el, text, tone) {
    return el('span', { class: 'reel-badge', 'data-tone': tone || 'muted' }, text);
  }

  /* What the owner agrees to before anything is paid for, in their own language. */
  function renderScript(el, detail) {
    const script = detail.script || {};
    const block = (label, ...nodes) => el('div', { class: 'reel-prompt-block' }, el('span', { class: 'reel-sub-label' }, label), nodes);
    const scenes = script.scenes || [];
    const checks = script.checks || [];
    return el('div', { class: 'reel-qc-box' },
      detail.request ? block('Yêu cầu của bạn cho clip này', el('p', { class: 'reel-request' }, detail.request)) : null,
      block(`Clip sẽ quay · ${script.duration_sec || '?'} giây`, scenes.length
        ? el('ol', { class: 'reel-scenes' }, scenes.map((scene) => el('li', null, el('b', null, `${scene.start}–${scene.end} giây`), el('span', null, scene.what))))
        : el('p', { class: 'muted' }, 'Bản cũ, chưa có mô tả từng cảnh bằng tiếng Việt.')),
      script.prompt_edited ? el('p', { class: 'reel-warn' }, 'Prompt đã được sửa tay, nên mô tả cảnh ở trên có thể không còn khớp.') : null,
      checks.length ? block('Agent đáp ứng yêu cầu thế nào', el('ul', null, checks.map((row) => el('li', null, el('b', null, row.ask), ` → ${row.how}`)))) : null);
  }

  function renderAgentPromptBox(el, detail) {
    const script = detail.script || {};
    const lang = script.language || 'vi';
    const subLang = script.subtitle_language || lang;
    const thinkingLines = [];
    if (detail.plan_reason) thinkingLines.push(`Lý do chọn DNA & chủ đề: ${detail.plan_reason}`);
    if (detail.angle) thinkingLines.push(`Góc nhìn planner: ${detail.angle}`);
    if (script.thinking) thinkingLines.push(`Tư duy đạo diễn video: ${script.thinking}`);

    const subs = Array.isArray(script.subtitles) && script.subtitles.length
      ? el('div', { class: 'reel-prompt-block' },
        el('span', { class: 'reel-sub-label' }, `Phụ đề Agent soạn (${subLang}, chưa in lên clip)`),
        el('ul', null, script.subtitles.map((c) => el('li', null, `[${c.start ?? 0}s–${c.end ?? 0}s] ${c.text || ''}`))))
      : null;

    const thinkingNode = thinkingLines.length
      ? el('div', { class: 'reel-prompt-block' },
        el('span', { class: 'reel-sub-label' }, 'Thinking của Agent'),
        thinkingLines.map((line) => el('p', null, line)))
      : el('p', { class: 'muted' }, 'Chưa có ghi chú thinking cho bản nháp này.');

    const promptNode = script.video_prompt
      ? el('div', { class: 'reel-prompt-block' },
        el('span', { class: 'reel-sub-label' }, 'Prompt gửi tạo video'),
        el('pre', { class: 'reel-prompt-pre' }, script.video_prompt),
        script.negative_prompt
          ? el('p', { class: 'muted' }, `Tránh (negative): ${script.negative_prompt}`)
          : null)
      : null;

    const ownerBriefNode = script.owner_brief
      ? el('div', { class: 'reel-prompt-block' },
        el('span', { class: 'reel-sub-label' }, 'Yêu cầu của Owner (Chủ đề Video)'),
        el('pre', { class: 'reel-prompt-pre' }, script.owner_brief))
      : null;

    const factsNode = Array.isArray(script.facts) && script.facts.length
      ? el('div', { class: 'reel-prompt-block' },
        el('span', { class: 'reel-sub-label' }, `Nguồn dữ kiện kiểm chứng (${script.facts.length})`),
        el('ul', null, script.facts.map((fact) => {
          let hostLink = null;
          if (fact?.url) {
            try {
              const host = new URL(fact.url).hostname.replace(/^www\./, '');
              hostLink = el('a', { href: fact.url, target: '_blank', rel: 'noopener noreferrer nofollow' }, host);
            } catch {
              hostLink = null;
            }
          }
          return el('li', { dir: 'auto' }, fact?.text || '', hostLink ? ' ' : null, hostLink,
            fact && fact.checked === false ? ' (chưa kiểm chứng)' : null);
        })))
      : null;

    return el('div', { class: 'reel-qc-box' },
      el('div', { class: 'reel-card-top' },
        el('strong', null, 'Prompt & Thinking của Agent'),
        styledBadge(el, `Ngôn ngữ: ${lang}`, 'ok'),
        styledBadge(el, `Phụ đề: ${subLang}`, 'muted')),
      ownerBriefNode,
      factsNode,
      thinkingNode,
      promptNode,
      subs);
  }

  function renderUxBox(el, detail) {
    const ux = detail.ux_report;
    if (!ux && !detail.proof_url && !detail.error_screenshot_url) return null;
    const tone = ux?.status === 'ok' ? 'ok' : ux?.status ? 'error' : 'muted';
    const steps = Array.isArray(ux?.steps) && ux.steps.length
      ? el('ul', null, ux.steps.map((s) => el('li', null, `${s.name}: ${s.status || 'ok'} (${s.duration_ms ?? 0} ms)`)))
      : null;
    const consoleErrs = Array.isArray(ux?.console_errors) && ux.console_errors.length
      ? el('p', { class: 'error-text' }, `Console errors (${ux.console_errors.length}): ${ux.console_errors.slice(0, 3).join(' · ')}`)
      : null;
    const failedReqs = Array.isArray(ux?.failed_requests) && ux.failed_requests.length
      ? el('p', { class: 'error-text' }, `Failed requests: ${ux.failed_requests.length}`)
      : null;
    const imgUrl = detail.error_screenshot_url || detail.proof_url;
    const imgNode = imgUrl
      ? el('img', {
        class: 'reel-proof-img',
        src: imgUrl,
        alt: detail.error_screenshot_url ? 'Ảnh chụp lỗi UX khi đăng Reel' : 'Ảnh chụp xác minh đã đăng Reel',
      })
      : null;
    return el('div', { class: 'reel-ux-box' },
      el('div', { class: 'reel-card-top' },
        el('strong', null, 'Báo cáo End-User Playwright (UX & Bug)'),
        ux?.status ? styledBadge(el, ux.status, tone) : null),
      steps,
      consoleErrs,
      failedReqs,
      imgNode);
  }

  /* A player may fetch for itself, without the sign-in of the page, so its link carries a pass of its own.
     When even that fails, the page fetches the file and hands it over. */
  function videoPlayer(el, detail) {
    let playing = '';
    let trouble = '';
    const wrap = el('div', { class: 'reel-player-wrap' });
    const show = (src, failed) => {
      const video = el('video', { controls: 'true', playsinline: 'true', preload: 'metadata', poster: detail.poster_url || null, src });
      const cover = skeleton('media', 'Đang tải video…');
      video.addEventListener('loadeddata', () => cover.remove(), { once: true });
      video.addEventListener('loadedmetadata', () => setTimeout(() => cover.remove(), 1500), { once: true });  // some wait for Play
      video.addEventListener('error', () => { trouble = `${video.error?.code || 0} ${video.error?.message || ''}`.slice(0, 40); failed(); }, { once: true });
      // Safari may wait for ever without calling it an error.
      setTimeout(() => { if (src !== playing && wrap.isConnected && video.isConnected && !video.readyState && !video.error) { trouble = 'stalled'; failed(); } }, 7000);
      wrap.replaceChildren(video, cover);
    };
    const start = () => show(detail.watch_url, fetched);
    const fetched = async () => {
      if (!wrap.isConnected) return;
      URL.revokeObjectURL(playing);
      try {
        const response = await fetch(`${detail.video_url}?after=${encodeURIComponent(trouble || 'retry')}`, { credentials: 'same-origin' });
        if (!response.ok) throw new Error(response.status === 401 ? 'Phiên đăng nhập đã hết hạn. Hãy tải lại trang.' : `Máy chủ trả lỗi ${response.status}.`);
        const file = await response.blob();
        if (!wrap.isConnected) return;
        playing = URL.createObjectURL(file);
        show(playing, () => fail(`Trình duyệt này không phát được video (mã ${trouble}). Hãy bấm Tải video để xem.`));
      } catch (error) { fail(error instanceof TypeError ? 'Mất kết nối khi tải video.' : error.message); }
    };
    const fail = (reason) => {
      const again = el('button', { type: 'button', class: 'btn sm' }, 'Thử lại');
      again.addEventListener('click', fetched);
      wrap.replaceChildren(el('div', { class: 'reel-player-problem', role: 'alert' }, el('p', null, reason), again));
    };
    start();
    return wrap;
  }

  /* The same player moves into the dialog and back: two of them on one file hold each other up in Safari. */
  function watchLarge(el, detail, player) {
    const place = document.createComment('player');
    player.replaceWith(place);
    const close = el('button', { type: 'button', class: 'btn' }, 'Đóng');
    const dialog = el('dialog', { class: 'reel-viewer', 'aria-label': `Xem clip ${detail.title || detail.topic_source}` },
      player,
      el('div', { class: 'dialog-actions' }, el('a', { class: 'btn', href: detail.video_url, download: `${detail.id}.mp4` }, 'Tải video'), close));
    close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => {
      player.querySelector('video')?.pause();
      place.replaceWith(player);
      dialog.remove();
    });
    document.body.append(dialog);
    dialog.showModal();
    player.querySelector('video')?.play().catch(() => {}); // the controls are there when the browser wants a press
  }

  async function load(host, deps) {
    const { el, panel, apiJson, showToast, askConfirm, showLogin, Unauthorized, confirmAdmin, when, formatBytes, openVideoTopics, dialogOf } = deps;
    host.replaceChildren(skeleton('list', 'Đang tải danh sách bản nháp Reel…'));

    const uploadVideoFile = async (reelId, revision, file) => {
      const url = `/api/community/reels/${encodeURIComponent(reelId)}/upload-video?revision=${encodeURIComponent(String(revision))}`;
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'video/mp4' },
        body: file,
        cache: 'no-store',
      });
      if (response.status === 401) throw new Unauthorized();
      if (response.status === 428 && typeof confirmAdmin === 'function') {
        await confirmAdmin();
        return uploadVideoFile(reelId, revision, file);
      }
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw Object.assign(new Error(data.error || `HTTP ${response.status}`), { status: response.status });
      return data;
    };

    // Fields the owner types in are built once. Only the parts around them are drawn again.
    const chipsHost = el('div');
    const storageNote = el('span', { class: 'muted' });
    const listHost = el('div', { class: 'reels-list-host' });
    const detailHost = el('div', { class: 'reel-detail-host' });
    let queueCard = null;
    let serial = 0;
    let polling = 0;
    let asked = {}; // topics and DNA the owner may ask a Reel for
    let shown = null; // the draft in detailHost, with its revision

    const renderAll = async () => {
      const run = ++serial;
      try {
        const params = new URLSearchParams();
        if (ui.status) params.set('status', ui.status);
        if (ui.q.trim()) params.set('q', ui.q.trim());
        const [listing, qcRules] = await Promise.all([
          apiJson(`/api/community/reels?${params.toString()}`),
          queueCard ? null : apiJson('/api/community/reels/qc-rules'),
        ]);
        if (run !== serial || !listing || (!queueCard && !qcRules)) return;

        const items = listing.items || [];
        asked = { topics: listing.topics || [], dnas: listing.dnas || [] };
        clearTimeout(polling);
        if (items.some((item) => WORKING.includes(item.status))) polling = setTimeout(() => host.isConnected && queueCard?.isConnected && renderAll(), 5000);
        if (items.length && !items.some((r) => r.id === ui.selected)) {
          ui.selected = items[0].id;
        } else if (!items.length) {
          ui.selected = '';
        }

        // Filter chips
        const totalCount = Object.values(listing.counts || {}).reduce((acc, n) => acc + Number(n || 0), 0);
        const chips = el('div', { class: 'reels-chips', role: 'group', 'aria-label': 'Lọc trạng thái Reel' },
          FILTERS.map(([key, label]) => {
            const count = key ? (listing.counts?.[key] || 0) : totalCount;
            const btn = el('button', {
              type: 'button',
              class: 'reel-chip',
              'aria-pressed': String(ui.status === key),
            }, label, el('span', { class: 'cnt' }, String(count)));
            btn.addEventListener('click', () => { ui.status = key; ui.selected = ''; renderAll(); });
            return btn;
          }));

        storageNote.textContent = `Lưu trữ local: ${formatBytes(listing.storage?.video_bytes || 0)} · ${listing.storage?.total_items || 0} mục`;

        // Left column list
        const listEl = el('ul', { class: 'reels-list' },
          items.length
            ? items.map((item) => {
              const st = STATUS_META[item.status] || { label: item.status, tone: 'muted' };
              const qc = item.qc_summary;
              const qcTone = qc ? (qc.verdict === 'pass' ? 'ok' : qc.verdict === 'warn' ? 'warn' : 'error') : 'muted';
              const thumb = el('div', { class: 'reel-thumb' },
                item.poster_url
                  ? el('img', { src: item.poster_url, alt: `Ảnh bìa ${item.dna}` })
                  : el('span', null, '9:16'));
              const btn = el('button', {
                type: 'button',
                class: 'reel-card-btn',
                'aria-current': ui.selected === item.id ? 'true' : null,
              },
              thumb,
              el('div', { class: 'reel-card-meta' },
                el('div', { class: 'reel-card-top' },
                  el('strong', null, item.dna),
                  styledBadge(el, st.label, st.tone),
                  qc ? styledBadge(el, `QC ${qc.score ?? '—'}/10`, qcTone) : null),
                el('span', { class: 'reel-card-topic' }, item.topic_source || item.title || item.id),
                el('span', { class: 'muted' }, `${when(item.created_at)} · ${item.provider || '—'}`)));
              btn.addEventListener('click', () => {
                ui.selected = item.id;
                for (const other of listEl.querySelectorAll('.reel-card-btn')) {
                  other.removeAttribute('aria-current');
                }
                btn.setAttribute('aria-current', 'true');
                shown = `${item.id}:${item.revision}:${item.status}`;
                loadDetail(item.id, detailHost);
              });
              return el('li', null, btn);
            })
            : [el('li', { class: 'muted' }, 'Chưa có bản nháp Reel nào khớp bộ lọc.')]);

        const loadDetail = async (reelId, target) => {
          if (!reelId) {
            target.replaceChildren(el('div', { class: 'reel-detail' },
              el('p', { class: 'muted' }, 'Chọn một bản nháp Reel ở danh sách bên trái để xem trước video và duyệt.')));
            return;
          }
          target.replaceChildren(el('div', { class: 'reel-detail' }, skeleton('detail', 'Đang tải chi tiết Reel…')));
          try {
            const detail = await apiJson(`/api/community/reels/${encodeURIComponent(reelId)}`);
            if (!detail || ui.selected !== reelId) return;
            const st = STATUS_META[detail.status] || { label: detail.status, tone: 'muted' };
            const editable = detail.status === 'pending_review' || detail.status === 'script_review';

            const large = el('button', { type: 'button', class: 'btn sm primary' }, '▶ Xem clip');
            large.addEventListener('click', () => watchLarge(el, detail, screen));
            const isScript = detail.status === 'script_review';
            const working = WORKING.includes(detail.status);
            const old = detail.video_url && (isScript || working);
            const screen = detail.video_url ? videoPlayer(el, detail) : null;
            const player = detail.video_url
              ? el('div', { class: 'reel-player' }, old ? el('span', { class: 'muted' }, 'Clip cũ, sẽ được thay') : null, screen, large,
                el('a', { class: 'btn sm', href: detail.video_url, download: `${detail.id}.mp4` }, 'Tải video'))
              : el('div', { class: 'reel-player-wrap' }, el('p', { class: 'muted' }, detail.media_pruned ? 'Video đã được dọn tự động (giữ lịch sử).' : isScript ? 'Clip chỉ được tạo sau khi bạn duyệt kịch bản.' : 'Chưa có clip.'));

            const titleIn = el('input', { type: 'text', maxlength: '150', value: detail.title || '', disabled: editable ? null : 'true' });
            const capIn = el('textarea', { rows: '4', maxlength: '2000', disabled: editable ? null : 'true' });
            capIn.value = detail.caption || '';
            const hashIn = el('input', { type: 'text', maxlength: '300', value: detail.hashtags || '', disabled: editable ? null : 'true' });
            const noteIn = el('input', { type: 'text', maxlength: '500', value: detail.review_note || '', placeholder: 'Ghi chú khi duyệt / từ chối / đối chiếu' });

            const runOp = async (method, endpoint, label, buildBody) => {
              try {
                await apiJson(endpoint, { method, body: JSON.stringify(buildBody()) });
                showToast(`Đã thực hiện: ${label}.`);
                renderAll();
              } catch (err) {
                if (err instanceof Unauthorized) return showLogin();
                showToast(err.message || `${label} thất bại.`, 'error');
              }
            };

            const reelPath = `/api/community/reels/${encodeURIComponent(detail.id)}`;
            const promptIn = el('textarea', { rows: '7', maxlength: '1250', spellcheck: 'false', id: 'reel-prompt-in' });
            promptIn.value = detail.script?.video_prompt || '';

            const canUpload = isScript || detail.status === 'pending_review' || detail.status === 'generation_failed';
            let flowBox = null;
            if (canUpload) {
              const fileInputId = `reel-file-${detail.id.replace(/[^a-z0-9-]/gi, '')}`;
              const fileInput = el('input', {
                id: fileInputId,
                type: 'file',
                class: 'sr',
                accept: 'video/mp4,.mp4',
                'aria-label': 'Chọn tệp video MP4 từ Google Flow',
              });
              const fileNameSpan = el('span', { class: 'reel-file-name' }, 'Chọn tệp .mp4 từ Google Flow…');
              const fileHintSpan = el('span', { class: 'reel-file-hint' }, 'MP4 ≤ 100 MB');
              let droppedFile = null;

              const updateSelectedFile = (file) => {
                droppedFile = file || null;
                if (file) {
                  fileNameSpan.textContent = file.name;
                  fileNameSpan.classList.add('has-file');
                  fileHintSpan.textContent = formatBytes(file.size);
                } else {
                  fileNameSpan.textContent = 'Chọn tệp .mp4 từ Google Flow…';
                  fileNameSpan.classList.remove('has-file');
                  fileHintSpan.textContent = 'MP4 ≤ 100 MB';
                }
              };
              fileInput.addEventListener('change', () => updateSelectedFile(fileInput.files && fileInput.files[0]));

              const fileLabel = el('label', { class: 'reel-file-picker', for: fileInputId },
                el('span', { class: 'reel-file-btn', 'aria-hidden': 'true' }, 'Chọn tệp'),
                fileNameSpan,
                fileHintSpan);
              fileLabel.addEventListener('dragover', (e) => { e.preventDefault(); fileLabel.classList.add('dragover'); });
              fileLabel.addEventListener('dragleave', () => fileLabel.classList.remove('dragover'));
              fileLabel.addEventListener('drop', (e) => {
                e.preventDefault();
                fileLabel.classList.remove('dragover');
                const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
                if (f) updateSelectedFile(f);
              });

              const isFreshUpload = isScript || detail.status === 'generation_failed';
              const uploadBtn = el('button', {
                type: 'button',
                class: isFreshUpload ? 'btn sm primary' : 'btn sm',
              }, isFreshUpload ? 'Nạp video .mp4' : 'Thay video .mp4');
              const uploadStatus = el('span', { class: 'muted reel-upload-status' });
              uploadBtn.addEventListener('click', async () => {
                const file = (fileInput.files && fileInput.files[0]) || droppedFile;
                if (!file) {
                  showToast('Hãy chọn một tệp .mp4 xuất từ Google Flow trước.', 'error');
                  fileLabel.click();
                  return;
                }
                uploadBtn.disabled = true;
                uploadStatus.textContent = `Đang tải lên (${formatBytes(file.size)})…`;
                try {
                  await uploadVideoFile(detail.id, detail.revision, file);
                  showToast('Đã nạp video .mp4 thành công — chuyển sang Duyệt clip.');
                  shown = null;
                  ui.selected = detail.id;
                  if (ui.status && ui.status !== 'pending_review') ui.status = 'pending_review';
                  renderAll();
                } catch (err) {
                  if (err instanceof Unauthorized) return showLogin();
                  uploadStatus.textContent = '';
                  showToast(err.message || 'Tải video thất bại.', 'error');
                } finally {
                  uploadBtn.disabled = false;
                }
              });

              const copyBtn = el('button', { type: 'button', class: 'btn sm' }, 'Copy Prompt');
              copyBtn.addEventListener('click', () => copyText((isScript ? promptIn.value : detail.script?.video_prompt) || '', showToast));
              const openFlowLink = el('a', {
                class: 'btn sm',
                href: FLOW_URL,
                target: '_blank',
                rel: 'noopener noreferrer',
              }, 'Mở Google Flow ↗');

              flowBox = el('div', { class: 'reel-flow-box', 'data-mode': detail.status },
                el('div', { class: 'reel-flow-head' },
                  el('div', { class: 'reel-card-top' },
                    el('strong', null, isFreshUpload
                      ? 'Google Flow (Gói OAuth — $0 API)'
                      : 'Thay video .mp4 (Google Flow)'),
                    styledBadge(el, 'Flow A', 'ok')),
                  el('div', { class: 'reel-flow-actions' }, copyBtn, openFlowLink)),
                el('p', { class: 'muted' }, isFreshUpload
                  ? 'Copy Prompt → tạo video 9:16 trên Google Flow bằng tài khoản OAuth của bạn → chọn hoặc kéo thả file .mp4 vào bên dưới (không tốn phí API).'
                  : 'Nếu bạn chỉnh lại cảnh trên Google Flow, chọn hoặc kéo thả file .mp4 mới trước khi bấm Duyệt.'),
                el('div', { class: 'reel-upload-row' }, fileInput, fileLabel, uploadBtn),
                uploadStatus);
            }
            const wishIn = el('textarea', { rows: '3', maxlength: String(REQUEST_LONGEST), id: 'reel-wish', placeholder: 'Ví dụ: bỏ tiệm nail, quay pháo hoa trên sông Sài Gòn lúc giao thừa, cuối clip có chữ Chúc mừng năm mới 2027' });
            const wishBtn = el('button', { type: 'button', class: 'btn' }, 'Viết lại kịch bản');
            wishBtn.addEventListener('click', () => {
              if (!wishIn.value.trim()) { showToast('Hãy ghi bạn muốn đổi gì.', 'error'); wishIn.focus(); return; }
              runOp('POST', `${reelPath}/revise`, 'Gửi yêu cầu viết lại kịch bản', () => ({ revision: detail.revision, request: wishIn.value }));
            });
            const wish = isScript || detail.status === 'pending_review' || detail.status === 'generation_failed'
              ? el('div', { class: 'reel-wish field' },
                el('label', { for: 'reel-wish' }, isScript ? 'Chưa đúng ý? Ghi bằng tiếng Việt bạn muốn đổi gì' : 'Muốn đổi nội dung clip? Ghi bằng tiếng Việt'),
                wishIn,
                el('span', { class: 'hint' }, detail.status === 'pending_review'
                  ? `Agent viết lại kịch bản cho bạn duyệt trước. Clip mới chỉ được tạo khi bạn duyệt${usd(detail.clip_usd)}, và thay clip này.`
                  : 'Agent viết lại kịch bản, bạn duyệt lại. Bước này chưa tạo clip.'),
                wishBtn)
              : null;

            const placeIn = el('select', { id: 'reel-place' },
              el('option', { value: 'story' }, 'Story: hiện 24 giờ, không kèm caption'),
              el('option', { value: 'reel' }, 'Reels: hiện lâu dài, kèm caption'));
            placeIn.value = detail.place || 'story';
            const place = detail.status === 'pending_review'
              ? el('div', { class: 'field' }, el('label', { for: 'reel-place' }, 'Đăng lên'), placeIn)
              : detail.approved_at ? el('p', { class: 'muted' }, `Đăng lên: ${detail.place === 'story' ? 'Story' : 'Reels'}`) : null;

            const actions = [];
            if (isScript) {
              const okBtn = el('button', { type: 'button', class: 'btn primary' }, `Duyệt kịch bản & tạo clip${usd(detail.clip_usd)}`);
              okBtn.addEventListener('click', () => {
                if (wishIn.value.trim()) { showToast('Bạn đang ghi yêu cầu sửa. Hãy bấm Viết lại kịch bản, hoặc xóa phần đó rồi duyệt.', 'error'); return; }
                runOp('POST', `${reelPath}/script`, 'Duyệt kịch bản', () => ({
                  revision: detail.revision, title: titleIn.value, caption: capIn.value, hashtags: hashIn.value, video_prompt: promptIn.value,
                }));
              });
              const noBtn = el('button', { type: 'button', class: 'btn danger' }, 'Từ chối');
              noBtn.addEventListener('click', () => runOp('POST', `${reelPath}/reject`, 'Từ chối kịch bản', () => ({ revision: detail.revision, review_note: noteIn.value })));
              actions.push(okBtn, noBtn);
            } else if (detail.status === 'pending_review') {
              const approveBtn = el('button', { type: 'button', class: 'btn primary' }, 'Duyệt & xếp hàng đăng');
              approveBtn.addEventListener('click', () => runOp(
                'POST',
                `/api/community/reels/${encodeURIComponent(detail.id)}/approve`,
                'Duyệt & xếp hàng đăng Reel',
                () => ({
                  revision: detail.revision,
                  title: titleIn.value,
                  caption: capIn.value,
                  hashtags: hashIn.value,
                  place: placeIn.value,
                  review_note: noteIn.value,
                })));
              const rejectBtn = el('button', { type: 'button', class: 'btn danger' }, 'Từ chối');
              rejectBtn.addEventListener('click', () => runOp(
                'POST',
                `/api/community/reels/${encodeURIComponent(detail.id)}/reject`,
                'Từ chối bản nháp Reel',
                () => ({ revision: detail.revision, review_note: noteIn.value })));
              actions.push(approveBtn, rejectBtn);
            } else if (detail.status === 'approved') {
              const cancelBtn = el('button', { type: 'button', class: 'btn' }, 'Hủy duyệt (về chờ duyệt)');
              cancelBtn.addEventListener('click', () => runOp(
                'POST',
                `/api/community/reels/${encodeURIComponent(detail.id)}/cancel`,
                'Hủy duyệt Reel',
                () => ({ revision: detail.revision })));
              actions.push(cancelBtn);
            } else if (detail.status === 'generation_failed' || detail.status === 'publish_failed') {
              const retryBtn = el('button', { type: 'button', class: 'btn primary' },
                detail.status === 'generation_failed' ? 'Thử lại' : 'Xếp đăng lại');
              retryBtn.addEventListener('click', () => runOp(
                'POST',
                `/api/community/reels/${encodeURIComponent(detail.id)}/retry`,
                'Thử lại Reel',
                () => ({ revision: detail.revision })));
              actions.push(retryBtn);
            } else if (detail.status === 'reconcile_required') {
              const pubUrlIn = el('input', { type: 'text', placeholder: 'Link Reel trên Nexora (nếu đã lên bài)', value: detail.published_url || '' });
              const pubOkBtn = el('button', { type: 'button', class: 'btn primary' }, 'Xác nhận ĐÃ đăng');
              pubOkBtn.addEventListener('click', () => runOp(
                'POST',
                `/api/community/reels/${encodeURIComponent(detail.id)}/reconcile`,
                'Xác nhận Reel đã đăng',
                () => ({ revision: detail.revision, outcome: 'published', published_url: pubUrlIn.value, review_note: noteIn.value })));
              const pubNoBtn = el('button', { type: 'button', class: 'btn danger' }, 'Xác nhận CHƯA đăng');
              pubNoBtn.addEventListener('click', () => runOp(
                'POST',
                `/api/community/reels/${encodeURIComponent(detail.id)}/reconcile`,
                'Xác nhận Reel chưa đăng',
                () => ({ revision: detail.revision, outcome: 'publish_failed', review_note: noteIn.value })));
              actions.push(pubUrlIn, pubOkBtn, pubNoBtn);
            }

            if (detail.status !== 'generating' && detail.status !== 'publishing') {
              const delBtn = el('button', { type: 'button', class: 'btn danger sm' }, 'Xoá bản nháp');
              delBtn.addEventListener('click', () => {
                askConfirm('Xoá bản nháp Reel', `Xoá hoàn toàn thư mục và bản ghi của ${detail.id}?`, 'Xoá', true, () => {
                  runOp('DELETE', `/api/community/reels/${encodeURIComponent(detail.id)}`, 'Xoá bản nháp Reel', () => ({ revision: detail.revision }));
                });
              });
              actions.push(delBtn);
            }

            const detailCard = el('div', { class: 'reel-detail' },
              el('div', { class: 'reel-detail-head' },
                el('h4', { class: 'reel-detail-title' }, `${detail.dna} · ${detail.topic_source}`),
                el('div', { class: 'reel-card-top' },
                  styledBadge(el, st.label, st.tone),
                  detail.topic_id ? styledBadge(el, `Chủ đề #${detail.topic_id}`, 'muted') : null,
                  el('span', { class: 'muted' }, `rev ${detail.revision}`))),
              working ? el('p', { class: 'reel-warn', role: 'status' }, detail.status === 'ready' || detail.script_ok ? 'Kịch bản đã duyệt. Bot đang tạo clip, thường mất 1 đến 3 phút.' : 'Agent đang viết kịch bản. Bạn sẽ duyệt trước khi clip được tạo.') : null,
              detail.error_reason ? el('p', { class: 'error-text' }, `Lỗi: ${detail.error_reason}`) : null,
              flowBox,
              el('div', { class: 'reel-stage' },
                player,
                el('div', { class: 'reel-facts' },
                  detail.video_url ? el('div', { class: 'reel-kv' },
                    el('div', null, el('span', null, 'Provider / Model'), el('strong', null, `${detail.provider || '—'} · ${detail.model || '—'}`)),
                    el('div', null, el('span', null, 'Thời lượng / Dung lượng'), el('strong', null, `${detail.duration_sec || 0}s · ${formatBytes(detail.video_bytes || 0)}`)),
                    el('div', null, el('span', null, 'Chi phí ước tính'), el('strong', null, detail.estimated_usd != null ? `$${Number(detail.estimated_usd).toFixed(2)}` : '—')),
                    el('div', null, el('span', null, 'Tạo lúc'), el('strong', null, when(detail.created_at)))) : null,
                  detail.published_url ? el('p', null, 'Link đã đăng: ', el('a', { href: detail.published_url, target: '_blank', rel: 'noopener noreferrer' }, detail.published_url)) : null,
                  renderScript(el, detail),
                  isScript ? wish : null,
                  el('details', { class: 'reel-more' }, el('summary', null, 'Chi tiết kỹ thuật: prompt, nguồn, suy luận của Agent'),
                    isScript ? el('div', { class: 'field' }, el('label', { for: 'reel-prompt-in' }, 'Sửa thẳng prompt gửi máy tạo clip (tiếng Anh)'), promptIn) : null,
                    renderAgentPromptBox(el, detail)))),
              isScript ? null : wish,
              el('div', { class: 'modal-form' },
                place,
                el('div', { class: 'field' }, el('label', null, 'Tiêu đề (chỉ dùng trong Bot Hub)'), titleIn),
                el('div', { class: 'field' }, el('label', null, 'Caption đăng lên Nexora'), capIn),
                el('div', { class: 'field' }, el('label', null, 'Hashtags'), hashIn),
                el('div', { class: 'field' }, el('label', null, 'Ghi chú quản trị'), noteIn)),
              el('div', { class: 'reel-actions-bar' }, actions),
              renderUxBox(el, detail));
            target.replaceChildren(detailCard);
          } catch (err) {
            if (err instanceof Unauthorized) return showLogin();
            target.replaceChildren(el('div', { class: 'reel-detail' },
              el('p', { class: 'error-text' }, err.message || 'Không tải được chi tiết Reel.')));
          }
        };

        const focused = chipsHost.contains(document.activeElement);
        chipsHost.replaceChildren(chips);
        if (focused) chips.querySelector('[aria-pressed="true"]')?.focus();
        listHost.replaceChildren(listEl);
        const current = items.find((item) => item.id === ui.selected);
        const version = current ? `${current.id}:${current.revision}:${current.status}` : '';
        if (version !== shown) { // the same draft keeps what is typed in it
          shown = version;
          loadDetail(ui.selected, detailHost);
        }
        if (queueCard) return;

        const newBtn = el('button', { type: 'button', class: 'btn sm primary' }, 'Viết kịch bản mới');
        newBtn.addEventListener('click', () => {
          if (!asked.topics.length) { showToast('Chưa có chủ đề Video nào đã duyệt còn số Reel. Hãy thêm ở Chủ đề Video.', 'error'); return; }
          const topicIn = el('select', { id: 'reel-new-topic' }, asked.topics.map((topic) => el('option', { value: String(topic.id) }, topic.title)));
          const dnaIn = el('select', { id: 'reel-new-dna' });
          const requestIn = el('textarea', { id: 'reel-new-request', rows: '5', maxlength: String(REQUEST_LONGEST), placeholder: 'Clip quay gì, ở đâu, có người không, lời thoại hoặc chữ gì, không khí thế nào, điều cần tránh' });
          const fit = () => {
            const topic = asked.topics.find((row) => String(row.id) === topicIn.value);
            dnaIn.replaceChildren(...(topic.dnas.length ? topic.dnas : asked.dnas).map((dna) => el('option', { value: dna }, dna)));
          };
          topicIn.addEventListener('change', fit); fit();
          dialogOf('Viết kịch bản Reel mới', [
            el('div', { class: 'field' }, el('label', { for: 'reel-new-topic' }, 'Chủ đề Video đã duyệt'), topicIn),
            el('div', { class: 'field' }, el('label', { for: 'reel-new-dna' }, 'DNA đăng clip'), dnaIn),
            el('div', { class: 'field' }, el('label', { for: 'reel-new-request' }, 'Yêu cầu của bạn cho clip'), requestIn,
              el('span', { class: 'hint' }, 'Agent viết kịch bản trước. Clip chỉ được tạo khi bạn duyệt kịch bản đó.')),
          ], [['Viết kịch bản', 'primary', async () => {
            const made = await apiJson('/api/community/reels/draft', { method: 'POST', body: JSON.stringify({ topic_id: Number(topicIn.value), dna: dnaIn.value, request: requestIn.value }) });
            ui.status = ''; ui.q = ''; ui.selected = made.id;
            showToast('Agent đang viết kịch bản.');
            renderAll();
          }]]);
        });

        const searchInput = el('input', {
          type: 'search',
          placeholder: 'Tìm theo chủ đề, DNA, caption…',
          value: ui.q,
          'aria-label': 'Tìm bản nháp Reel',
        });
        let searchTimer = 0;
        searchInput.addEventListener('input', () => {
          ui.q = searchInput.value;
          clearTimeout(searchTimer);
          searchTimer = setTimeout(renderAll, 250);
        });
        const refreshBtn = el('button', { type: 'button', class: 'btn sm' }, 'Làm mới');
        refreshBtn.addEventListener('click', () => { shown = null; renderAll(); });
        const topicsBtn = typeof openVideoTopics === 'function'
          ? el('button', { type: 'button', class: 'btn sm' }, 'Chủ đề Video')
          : null;
        if (topicsBtn) topicsBtn.addEventListener('click', openVideoTopics);

        // Separate Markdown editor panel for reel-qc.md (distinct from decision.md)
        const qcArea = el('textarea', { id: 'reel-qc-md', rows: '14', maxlength: String(qcRules.longest || 8000), spellcheck: 'false', required: 'true' });
        qcArea.value = qcRules.text || '';
        const qcResetBtn = el('button', { type: 'button', class: 'btn' }, 'Nạp bản mặc định');
        qcResetBtn.addEventListener('click', () => {
          qcArea.value = qcRules.default || '';
          showToast('Đã nạp bản mặc định reel-qc.md vào ô soạn. Bấm Lưu để áp dụng.');
        });
        const qcForm = el('form', { class: 'modal-form' },
          el('p', { class: 'muted' }, 'File Markdown riêng biệt với decision.md — được nhúng ngay từ đầu vào prompt tạo video & phụ đề đa ngôn ngữ (không tốn thêm lượt gọi Gemini QC).'),
          el('div', { class: 'field' },
            el('label', { for: 'reel-qc-md' }, 'Tiêu chuẩn tạo & kiểm soát chất lượng video (reel-qc.md)'),
            qcArea),
          el('div', { class: 'dialog-actions' }, qcResetBtn, el('button', { type: 'submit', class: 'btn primary' }, 'Lưu tiêu chuẩn')));
        qcForm.addEventListener('submit', async (event) => {
          event.preventDefault();
          try {
            await apiJson('/api/community/reels/qc-rules', {
              method: 'PUT',
              body: JSON.stringify({ text: qcArea.value }),
            });
            showToast('Đã lưu reel-qc.md.');
          } catch (err) {
            if (err instanceof Unauthorized) return showLogin();
            showToast(err.message || 'Lưu reel-qc.md thất bại.', 'error');
          }
        });

        queueCard = panel('Reels: duyệt kịch bản, rồi duyệt clip', 'reels-queue',
          el('div', { class: 'reels-head' }, chipsHost, storageNote),
          el('div', { class: 'reels-toolbar' }, searchInput, newBtn, topicsBtn, refreshBtn),
          el('div', { class: 'reels-grid' }, listHost, detailHost));
        const qcCard = panel('Tiêu chí kiểm duyệt video (reel-qc.md)', 'reels-qc-editor', qcForm);

        host.replaceChildren(queueCard, qcCard);
      } catch (err) {
        if (run !== serial) return;
        if (err instanceof Unauthorized) return showLogin();
        if (queueCard) return showToast(err.message || 'Không tải được danh sách Reel.', 'error');
        host.replaceChildren(el('p', { class: 'error-text' }, err.message || 'Không tải được mục Reels.'));
      }
    };

    renderAll();
  }

  return { load };
})();
