'use strict';

// Bot Hub — Community Reels review queue, Agent QC display, UX/Bug viewer, and separate reel-qc.md editor.
window.BotReels = (() => {
  const STATUS_META = {
    pending_review: { label: 'Chờ duyệt', tone: 'action' },
    approved: { label: 'Chờ đăng', tone: 'ok' },
    publishing: { label: 'Đang đăng', tone: 'action' },
    published: { label: 'Đã đăng', tone: 'ok' },
    queued: { label: 'Chờ tạo video', tone: 'muted' },
    generating: { label: 'Đang tạo video', tone: 'action' },
    reconcile_required: { label: 'Cần đối chiếu', tone: 'warn' },
    generation_failed: { label: 'Lỗi tạo video', tone: 'error' },
    publish_failed: { label: 'Lỗi đăng', tone: 'error' },
    rejected: { label: 'Đã từ chối', tone: 'muted' },
  };
  const FILTERS = [
    ['pending_review', 'Chờ duyệt'],
    ['approved', 'Chờ đăng'],
    ['reconcile_required', 'Cần đối chiếu'],
    ['published', 'Đã đăng'],
    ['publish_failed', 'Lỗi đăng'],
    ['generation_failed', 'Lỗi tạo'],
    ['rejected', 'Từ chối'],
    ['', 'Tất cả'],
  ];

  const ui = { status: 'pending_review', q: '', selected: '' };

  function styledBadge(el, text, tone) {
    return el('span', { class: 'reel-badge', 'data-tone': tone || 'muted' }, text);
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
        el('span', { class: 'reel-sub-label' }, `Phụ đề (${subLang})`),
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
  let playing = '';
  function videoPlayer(el, detail) {
    const wrap = el('div', { class: 'reel-player-wrap' });
    const show = (src, failed) => {
      const video = el('video', { controls: 'true', playsinline: 'true', preload: 'metadata', poster: detail.poster_url || null, src });
      const cover = skeleton('media', 'Đang tải video…');
      video.addEventListener('loadeddata', () => cover.remove(), { once: true });
      video.addEventListener('loadedmetadata', () => setTimeout(() => cover.remove(), 1500), { once: true });  // some wait for Play
      video.addEventListener('error', failed, { once: true });
      wrap.replaceChildren(video, cover);
    };
    const start = () => show(detail.watch_url, fetched);
    const fetched = async () => {
      if (!wrap.isConnected) return;
      URL.revokeObjectURL(playing);
      try {
        const response = await fetch(detail.video_url, { credentials: 'same-origin' });
        if (!response.ok) throw new Error(response.status === 401 ? 'Phiên đăng nhập đã hết hạn. Hãy tải lại trang.' : `Máy chủ trả lỗi ${response.status}.`);
        const file = await response.blob();
        if (!wrap.isConnected) return;
        playing = URL.createObjectURL(file);
        show(playing, () => fail('Trình duyệt này không phát được video. Hãy bấm Tải video để xem.'));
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

  async function load(host, deps) {
    const { el, panel, apiJson, showToast, askConfirm, showLogin, Unauthorized, when, formatBytes, openVideoTopics } = deps;
    host.replaceChildren(skeleton('list', 'Đang tải danh sách bản nháp Reel…'));

    // Fields the owner types in are built once. Only the parts around them are drawn again.
    const chipsHost = el('div');
    const storageNote = el('span', { class: 'muted' });
    const listHost = el('div', { class: 'reels-list-host' });
    const detailHost = el('div', { class: 'reel-detail-host' });
    let queueCard = null;
    let serial = 0;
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
            const editable = detail.status === 'pending_review';

            const player = detail.video_url
              ? el('div', { class: 'reel-player' }, videoPlayer(el, detail),
                el('a', { class: 'btn sm', href: detail.video_url, download: `${detail.id}.mp4` }, 'Tải video'))
              : el('div', { class: 'reel-player-wrap' }, el('p', { class: 'muted' }, detail.media_pruned ? 'Video đã được dọn tự động (giữ lịch sử).' : 'Chưa có file video.'));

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

            const actions = [];
            if (detail.status === 'pending_review') {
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
                detail.status === 'generation_failed' ? 'Xếp tạo lại video' : 'Xếp đăng lại');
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
              el('div', { class: 'reel-card-top' },
                el('h3', null, `${detail.dna} · ${detail.topic_source}`),
                styledBadge(el, st.label, st.tone),
                detail.topic_id ? styledBadge(el, `Chủ đề #${detail.topic_id}`, 'muted') : null,
                el('span', { class: 'muted' }, `rev ${detail.revision}`)),
              detail.error_reason ? el('p', { class: 'error-text' }, `Lỗi: ${detail.error_reason}`) : null,
              el('div', { class: 'reel-stage' },
                player,
                el('div', { class: 'reel-facts' },
                  el('div', { class: 'reel-kv' },
                    el('div', null, el('span', null, 'Provider / Model'), el('strong', null, `${detail.provider || '—'} · ${detail.model || '—'}`)),
                    el('div', null, el('span', null, 'Thời lượng / Dung lượng'), el('strong', null, `${detail.duration_sec || 0}s · ${formatBytes(detail.video_bytes || 0)}`)),
                    el('div', null, el('span', null, 'Chi phí ước tính'), el('strong', null, detail.estimated_usd != null ? `$${Number(detail.estimated_usd).toFixed(2)}` : '—')),
                    el('div', null, el('span', null, 'Tạo lúc'), el('strong', null, when(detail.created_at)))),
                  detail.published_url ? el('p', null, 'Link đã đăng: ', el('a', { href: detail.published_url, target: '_blank', rel: 'noopener noreferrer' }, detail.published_url)) : null,
                  renderAgentPromptBox(el, detail))),
              el('div', { class: 'modal-form' },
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
          ? el('button', { type: 'button', class: 'btn sm primary' }, 'Chủ đề Video')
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

        queueCard = panel('Duyệt bản nháp Reel (Admin chốt duyệt cuối)', 'reels-queue',
          el('div', { class: 'reels-head' }, chipsHost, storageNote),
          el('div', { class: 'reels-toolbar' }, searchInput, topicsBtn, refreshBtn),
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
