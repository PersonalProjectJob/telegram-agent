'use strict';

/* The owner's topics for new Community posts, the approval switch and the posts waiting for a decision. */
const TopicsTab = (() => {
  const KIND = { post: 'Bài viết', video: 'Video' };
  const STATE = { proposed: ['Chờ duyệt', 'action'], draft: ['Nháp', ''], approved: ['Đã duyệt', 'ok'], paused: ['Tạm dừng', 'warn'] };
  const POST = {
    waiting: ['Chờ duyệt', 'action'], approved: ['Đã duyệt, chờ tới lượt', 'ok'], sending: ['Đang gửi', ''], published: ['Đã đăng', 'ok'],
    uncertain: ['Cần kiểm tra trên Nexora', 'warn'], rejected: ['Đã từ chối', ''], failed: ['Không gửi được', 'error'],
  };
  const SOURCE = { google: 'Google Trends', x: 'X.com', instagram: 'Instagram', tiktok: 'TikTok', web: 'Web' };
  const PROBLEM = {
    cap: 'đã chạm trần chi phí tháng', quota: 'hết hạn mức', auth: 'khóa API hoặc tài khoản bị từ chối', timeout: 'quá thời gian chờ', busy: 'hãng đang quá tải',
    no_model: 'chưa có model tìm được web, hãy chọn ở AI & Provider → Tìm xu hướng và nguồn', no_source: 'không có nguồn đáng tin', bad_answer: 'model trả lời sai định dạng', cli_failure: 'hãng từ chối yêu cầu', no_image: 'model không trả về hình',
  };
  let data = null;
  let timer;
  let kind = '';
  let country = '';

  const badge = ([label, tone]) => el('span', { class: `badge ${tone}`.trim() }, label);
  const button = (label, onClick, tone = '') => {
    const node = el('button', { type: 'button', class: `btn sm ${tone}`.trim() }, label);
    node.addEventListener('click', onClick);
    return node;
  };
  const day = (value) => value.split('-').reverse().join('/');
  const field = (id, label, input, hint) => {
    input.id = id;
    return el('div', { class: 'field' }, el('label', { for: id }, label), input, hint ? el('span', { class: 'hint' }, hint) : null);
  };

  async function send(path, method, body, done) {
    const fresh = await apiJson(`/api/community/${path}`, { method, body: JSON.stringify(body) });
    showToast(done);
    if (state.tab === 'topics') { data = fresh; render(); }
  }
  const attempt = async (...args) => {
    try { await send(...args); } catch (error) {
      if (error instanceof Unauthorized) return showLogin();
      showToast(error.message || 'Chưa lưu được.', 'error');
    }
  };

  /* A dialog whose text survives a failed save. `actions`: label, tone, and what to send for the form. */
  function dialogOf(title, fields, actions) {
    const problem = el('p', { class: 'error-text', role: 'alert' });
    const close = button('Hủy', () => dialog.close());
    const buttons = actions.map(([label, tone, run]) => {
      const node = el('button', { type: 'button', class: `btn ${tone}`.trim() }, label);
      node.addEventListener('click', async () => {
        problem.textContent = '';
        buttons.forEach((item) => { item.disabled = true; });
        try { await run(); dialog.close(); } catch (error) {
          if (error instanceof Unauthorized) { dialog.close(); showLogin(); return; }
          problem.textContent = error.message || 'Chưa lưu được.';
        } finally { buttons.forEach((item) => { item.disabled = false; }); }
      });
      return node;
    });
    close.className = 'btn';
    const heading = el('h2', { id: 'topic-dialog-title' }, title);
    const dialog = el('dialog', { 'aria-labelledby': 'topic-dialog-title' },
      el('div', { class: 'modal-form' }, heading, ...fields, problem, el('div', { class: 'dialog-actions' }, close, ...buttons)));
    dialog.addEventListener('close', () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
    dialog.querySelector('input, textarea, select')?.focus();
  }

  function editTopic(topic, trend) {
    // A suggestion fills the form; nothing is approved until the owner saves it.
    if (trend) topic = { title: trend.title, kind: trend.kind, brief: `${trend.brief}\n\nBối cảnh: ${trend.why}\nNguồn: ${trend.urls.join(' ')}`.slice(0, data.limits.brief), dnas: [], quota: 1, until: '' };
    const title = el('input', { type: 'text', maxlength: String(data.limits.title) });
    title.value = topic?.title || '';
    const type = el('select', null, Object.entries(KIND).map(([value, label]) => el('option', { value }, label)));
    type.value = topic?.kind || kind || 'post';
    const brief = el('textarea', { rows: '6', maxlength: String(data.limits.brief), placeholder: 'Có thể để trống, Agent sẽ tự tìm nguồn.\n- Ý bắt buộc có\n- Điều không được nói\n- Link nên dùng' });
    brief.value = topic?.brief || '';
    const quota = el('input', { type: 'number', min: '1', max: '50' });
    quota.value = String(topic?.quota || 1);
    const until = el('input', { type: 'date' });
    until.value = topic?.until || '';
    const boxes = [...new Set([...data.dnas, ...(topic?.dnas || [])])].map((name) => {
      const box = el('input', { type: 'checkbox', value: name });
      box.checked = Boolean(topic?.dnas.includes(name));
      return el('label', { class: 'check-item' }, box, name);
    });
    const values = (status) => ({
      kind: type.value, title: title.value, brief: brief.value, quota: Number(quota.value), until: until.value, state: status,
      dnas: boxes.map((label) => label.firstChild).filter((box) => box.checked).map((box) => box.value),
    });
    const save = (status, done) => async () => {
      await send(topic?.id ? `topics/${topic.id}` : 'topics', topic?.id ? 'PUT' : 'POST', values(status), done);
      if (trend) await attempt(`trends/${trend.id}`, 'POST', { action: 'used' }, done);
    };
    const actions = !topic?.id || topic.state === 'approved'  // what the owner adds needs no second approval
      ? [['Lưu', 'primary', save('approved', topic?.id ? 'Đã lưu chủ đề.' : 'Đã thêm và duyệt chủ đề.')]]
      : [['Lưu', '', save(topic.state, 'Đã lưu chủ đề.')], ['Lưu và duyệt', 'primary', save('approved', 'Đã duyệt chủ đề.')]];
    dialogOf(topic?.id ? 'Sửa chủ đề' : 'Thêm chủ đề', [
      field('tp-title', 'Chủ đề *', title),
      field('tp-kind', 'Loại', type, 'Bài viết đăng dạng text. Video tạo bản nháp Reel 9:16 theo yêu cầu + nguồn kiểm chứng và chờ bạn duyệt ở tab Reels.'),
      field('tp-brief', 'Yêu cầu (Markdown)', brief, 'Ghi rõ ý bắt buộc có, điều cấm, link nguồn, ngôn ngữ nói và phụ đề (với Video).'),
      el('div', { class: 'form-grid' }, field('tp-quota', 'Số bài / video', quota), field('tp-until', 'Hạn đăng', until, 'Để trống nếu không giới hạn.')),
      el('div', { class: 'field', role: 'group', 'aria-label': 'DNA được đăng' }, el('b', null, 'DNA được đăng'),
        el('span', { class: 'hint' }, 'Không chọn ai thì Agent tự chọn.'), el('div', { class: 'check-grid' }, boxes)),
    ], actions);
  }

  function reviewPost(post) {
    const title = el('input', { type: 'text', maxlength: String(data.limits.post_title) });
    title.value = post.title;
    const text = el('textarea', { rows: '10', maxlength: String(data.limits.post_text) });
    text.value = post.text;
    dialogOf('Sửa và duyệt bài', [field('tp-post-title', 'Tiêu đề', title), field('tp-post-text', 'Nội dung', text)],
      [['Duyệt bài này', 'primary', () => send(`topic-posts/${post.id}`, 'PUT', { action: 'approve', title: title.value, text: text.value, note: '' }, 'Đã duyệt bài.')]]);
  }

  function rejectPost(post) {
    const note = el('textarea', { rows: '3', maxlength: String(data.limits.note) });
    dialogOf('Từ chối bài', [el('p', null, post.title), field('tp-note', 'Lý do', note, 'Bot đọc lý do này khi viết bài khác cho cùng chủ đề.')],
      [['Từ chối', 'danger', () => send(`topic-posts/${post.id}`, 'PUT', { action: 'reject', title: '', text: '', note: note.value }, 'Đã từ chối bài.')]]);
  }

  function postCard(post) {
    const open = ['waiting', 'approved'].includes(post.state);
    const facts = data.topics.find((topic) => topic.id === post.topic)?.facts || [];
    const change = (body, done) => () => attempt(`topic-posts/${post.id}`, 'PUT', body, done);
    const approve = { action: 'approve', title: post.title, text: post.text, note: '' };
    return el('article', { class: 'persona-card', 'data-post': String(post.id) },
      el('div', { class: 'persona-top' },
        el('div', null,
          el('div', { class: 'persona-title' }, el('strong', null, post.title), badge(POST[post.state]), el('span', { class: 'muted' }, post.category === 'Other' ? 'Bài thường' : 'Trade tip')),
          el('div', { class: 'persona-meta' }, el('span', null, post.dna), el('span', null, `Chủ đề: ${post.topic_title}`),
            el('span', null, when(new Date((post.sent || post.created) * 1000).toISOString())))),
        open || post.state === 'failed' ? el('div', { class: 'persona-actions' },
          post.state === 'approved' || !post.images.length ? null : button(post.state === 'failed' ? 'Thử lại' : 'Duyệt', () => attempt(`topic-posts/${post.id}`, 'PUT', approve, 'Đã duyệt bài.'), 'primary'),
          button('Sửa', () => reviewPost(post)),
          open ? button('Từ chối', () => rejectPost(post), 'danger') : null) : null),
      el('p', { class: 'topic-text', dir: 'auto' }, post.text),
      post.images.length ? el('div', { class: 'post-images' }, post.images.map((image) => {
        const src = `/api/community/post-images/${post.id}/${image.file}`;
        return el('figure', null, el('a', { href: src, target: '_blank', rel: 'noopener' }, el('img', { src, alt: image.caption, loading: 'lazy' })),
          el('figcaption', { dir: 'auto' }, image.caption),
          open && post.images.length > 1 ? button('Bỏ hình', change({ action: 'drop', file: image.file }, 'Đã bỏ hình.')) : null);
      })) : null,
      open && post.state !== 'sending' ? el('div', { class: 'toolbar' },
        drawing(post) ? el('span', { class: 'muted' }, 'Đang tạo hình minh họa… Duyệt được khi có ít nhất 1 hình.')
          : post.images.length ? null : el('span', { class: 'error-text' }, `Chưa tạo được hình: ${PROBLEM[post.draw_trouble] || 'lỗi không rõ'}.`),
        drawing(post) ? null : button('Tạo lại hình', change({ action: 'redraw' }, 'Đang tạo hình mới, thường mất dưới 1 phút.'))) : null,
      open && facts.length ? factList(facts) : null,
      post.note ? el('p', { class: 'muted' }, `Lý do: ${post.note}`) : null);
  }

  const link = (url) => el('a', { href: url, target: '_blank', rel: 'noopener noreferrer nofollow' }, new URL(url).hostname.replace(/^www\./, ''));
  /* The little Markdown a brief uses: bold, bullets and links. Everything else stays text. */
  const inline = (line) => line.split(/(\*\*[^*]+\*\*|https?:\/\/[^\s<>")]+)/).map((part) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) return el('strong', null, part.slice(2, -2));
    return /^https?:/.test(part) && URL.canParse(part) ? link(part) : part;
  });
  function markdown(text) {
    const blocks = [];
    for (const line of text.split('\n')) {
      const item = /^\s*[-*]\s+(.*)/.exec(line);
      if (item) {
        if (blocks.at(-1)?.nodeName !== 'UL') blocks.push(el('ul'));
        blocks.at(-1).append(el('li', null, inline(item[1])));
      } else if (line.trim()) blocks.push(el('p', null, inline(line.replace(/^#+\s+/, ''))));
    }
    return blocks;
  }
  /* The owner's topics (post or video) that still wait for the first search. */
  const seeking = (topic) => ['post', 'video'].includes(topic.kind) && topic.state === 'approved' && !topic.trend && !topic.full && !topic.expired
    && !topic.facts.length && !topic.trouble;
  /* A post whose pictures are still to come; after three failures the owner decides. */
  const drawing = (post) => ['waiting', 'approved'].includes(post.state) && !post.images.length && post.draws < 3;
  const awaited = (from) => from.topics.filter(seeking).length + from.posts.filter(drawing).length;
  const factList = (facts) => el('details', { class: 'facts' },
    el('summary', null, `${facts.length} dữ kiện từ ${new Set(facts.map((fact) => new URL(fact.url).hostname)).size} nguồn`),
    el('ul', null, facts.map((fact) => el('li', { dir: 'auto' }, fact.text, ' ', link(fact.url), fact.checked ? null : ' (link do AI đưa ra, chưa kiểm chứng)'))));

  function sources(topic) {
    if (!['post', 'video'].includes(topic.kind) || topic.state !== 'approved' || topic.trend) return null;
    const again = () => button('Tìm lại nguồn', () => attempt(`topics/${topic.id}`, 'POST', { action: 'research' }, 'Đang tìm nguồn.'));
    if (topic.facts.length) return factList(topic.facts);
    if (topic.full || topic.expired) return null;
    if (!topic.trouble) {
      return el('p', { class: 'muted' }, topic.kind === 'video'
        ? 'Đang tìm nguồn… Agent chỉ tạo video khi đã có nguồn.'
        : 'Đang tìm nguồn… Agent chỉ viết bài khi đã có nguồn.');
    }
    return el('div', { class: 'toolbar' }, el('span', { class: 'error-text' }, `Chưa tìm được nguồn: ${PROBLEM[topic.trouble] || 'lỗi không rõ'}. `
      + (topic.gave_up ? 'Hãy thêm link hoặc viết rõ hơn trong yêu cầu.' : 'Bot sẽ thử lại trong giờ tới.')), again());
  }

  function topicCard(topic) {
    const proposed = topic.state === 'proposed';
    const isVideo = topic.kind === 'video';
    const from = data.trending.countries[data.trending.origin[topic.trend]];
    const set = (status, done) => () => attempt(`topics/${topic.id}`, 'PUT',
      { kind: topic.kind, title: topic.title, brief: topic.brief, dnas: topic.dnas, quota: topic.quota, until: topic.until, state: status }, done);
    return el('article', { class: 'persona-card', 'data-topic': String(topic.id) },
      el('div', { class: 'persona-top' },
        el('div', null,
          el('div', { class: 'persona-title' }, el('strong', null, topic.title), el('span', { class: 'badge' }, KIND[topic.kind]), badge(STATE[topic.state]),
            topic.full ? badge(['Đã đăng đủ', 'ok']) : topic.expired ? badge(['Hết hạn', 'warn']) : null),
          el('div', { class: 'persona-meta' },
            from ? el('span', null, `Từ xu hướng tại ${from}`) : null,
            proposed ? null : el('span', null, `Đã đăng ${topic.published}/${topic.quota}`),
            topic.waiting ? el('span', null, `${topic.waiting} ${isVideo ? 'video' : 'bài'} chờ duyệt`) : null,
            isVideo && topic.approved ? el('span', null, `${topic.approved} chờ đăng`) : null,
            el('span', null, topic.dnas.length ? `DNA: ${topic.dnas.join(', ')}` : 'DNA: Agent tự chọn'),
            el('span', null, topic.until ? `Đến ${day(topic.until)}` : 'Không giới hạn thời gian'))),
        el('div', { class: 'persona-actions' },
          isVideo && typeof openBotTab === 'function' ? button('Xem Reels', () => openBotTab('reels')) : null,
          topic.state === 'approved' ? button('Tạm dừng', set('paused', 'Đã tạm dừng chủ đề.')) : button('Duyệt', set('approved', 'Đã duyệt chủ đề.'), 'primary'),
          button('Sửa', () => editTopic(topic)),
          proposed ? button('Từ chối', refuseTopic(topic), 'danger') : button('Xóa', () => askConfirm('Xóa chủ đề', `Xóa "${topic.title}"? Các ${isVideo ? 'video Reel' : 'bài'} đang chờ của chủ đề này sẽ bị hủy. Nội dung đã đăng vẫn còn trên Nexora.`, 'Xóa', true,
            () => attempt(`topics/${topic.id}`, 'DELETE', {}, 'Đã xóa chủ đề.')), 'danger'))),
      topic.brief ? el('div', { class: 'topic-brief', dir: 'auto' },
        el('b', null, 'Yêu cầu giao cho Agent'), el('span', { class: 'hint' }, ' (không phải bài sẽ đăng)'), markdown(topic.brief)) : null,
      sources(topic));
  }

  /* The server puts the next suggestion in its place, or starts a search when none is left. */
  const refuseTopic = (topic) => async () => {
    const since = data.trending.settings.finished;
    await attempt(`topics/${topic.id}`, 'DELETE', {}, 'Đã từ chối. Chủ đề khác sẽ được bổ sung.');
    if (data.trending.taken < data.trending.slots) follow(since);
  };

  function settingsForm() {
    const review = el('input', { type: 'checkbox', role: 'switch', id: 'tp-review' });
    review.checked = data.settings.review;
    const daily = el('input', { type: 'number', min: '1', max: '24', required: 'true' });
    daily.value = String(data.settings.daily);
    const gap = el('input', { type: 'number', min: '0', max: '72', required: 'true' });
    gap.value = String(data.settings.gap);
    const body = () => ({ review: review.checked, daily: Number(daily.value), gap: Number(gap.value) });
    // The switch works at once with the limits as saved; the numbers have their own button.
    review.addEventListener('change', async () => {
      await attempt('topic-settings', 'PUT', { ...data.settings, review: review.checked },
        review.checked ? 'Từ giờ mỗi bài chờ bạn duyệt.' : 'Từ giờ bài theo chủ đề đã duyệt được đăng luôn.');
      review.checked = data.settings.review;
    });
    const form = el('form', { class: 'modal-form' },
      el('label', { class: 'switch' }, review, 'Duyệt từng bài trước khi đăng'),
      el('p', { class: 'muted' }, data.settings.review
        ? 'Đang bật: bot viết xong thì chờ bạn duyệt. Bài đã duyệt được đăng ở lượt kế tiếp còn trong giới hạn.'
        : 'Đang tắt: bài theo chủ đề đã duyệt được đăng luôn sau khi qua kiểm tra nội dung và trùng ý. Bài đang chờ duyệt vẫn chờ.'),
      el('div', { class: 'topic-settings' }, field('tp-daily', 'Tối đa mỗi ngày', daily), field('tp-gap', 'Cách nhau (giờ)', gap),
        el('button', { type: 'submit', class: 'btn' }, 'Lưu giới hạn')),
      data.wait ? el('p', { class: 'muted' }, `Lúc này chưa đăng bài mới: ${data.wait}.`) : null,
      data.deciding ? null : el('p', { class: 'error-text' }, 'Agent điều phối đang tắt nên bot không viết bài mới. Bật ở tab Cài đặt hoạt động.'));
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      attempt('topic-settings', 'PUT', { ...body(), review: data.settings.review }, 'Đã lưu giới hạn đăng bài.');
    });
    return form;
  }

  function editImageStyle() {
    const style = data.image_style;
    const text = el('textarea', { rows: '16', maxlength: String(style.longest), spellcheck: 'false' });
    text.value = style.text;
    dialogOf('Style hình minh họa', [
      field('tp-image-style', 'Hướng dẫn cho Agent (Markdown)', text, 'Áp dụng cho hình vẽ sau khi lưu. Muốn đổi hình đã có, bấm Tạo lại hình ở bài đó. Phong cách riêng của từng DNA sửa ở tab Personas.'),
      el('p', { class: 'muted' }, 'Luôn giữ, dù hướng dẫn ghi gì: 1 đến 4 hình mỗi bài; tin tức và sự kiện có thật chỉ dùng tranh vẽ; không người thật, chữ, số, logo, cờ, cảnh bạo lực.'),
      el('div', null, button('Nạp lại bản mặc định', () => { text.value = style.default; })),
    ], [['Lưu', 'primary', () => send('image-style', 'PUT', { text: text.value }, 'Đã lưu style hình.')]]);
  }

  function trendCard(trend) {
    return el('article', { class: 'persona-card', 'data-trend': String(trend.id) },
      el('div', { class: 'persona-top' },
        el('div', null,
          el('div', { class: 'persona-title' }, el('strong', null, trend.title),
            el('span', { class: 'badge ok' }, data.trending.countries[trend.country]), el('span', { class: 'badge' }, SOURCE[trend.source]),
            trend.kind === 'video' ? el('span', { class: 'badge' }, KIND.video) : null),
          el('div', { class: 'persona-meta' }, el('span', null, when(new Date(trend.found * 1000).toISOString())),
            el('span', null, trend.checked ? 'Có nguồn từ Google' : 'Link do AI đưa ra, chưa kiểm chứng'))),
        el('div', { class: 'persona-actions' }, button('Tạo chủ đề', () => editTopic(null, trend), 'primary'),
          button('Bỏ qua', () => attempt(`trends/${trend.id}`, 'POST', { action: 'dismissed' }, 'Đã bỏ qua gợi ý.')))),
      el('p', { class: 'topic-text', dir: 'auto' }, trend.why),
      el('div', { class: 'persona-meta' }, trend.urls.map(link)));
  }

  function editTrendSettings() {
    const now = data.trending.settings;
    const active = el('input', { type: 'checkbox', role: 'switch' });
    active.checked = now.active;
    const hours = el('input', { type: 'number', min: '6', max: '168' });
    hours.value = String(now.hours);
    const focus = el('textarea', { rows: '5', maxlength: '1000' });
    focus.value = now.focus;
    const { countries, most, each } = data.trending;
    let chosen = [...now.countries];
    const chips = el('div', { class: 'chips' });
    const add = el('select', { 'aria-label': 'Thêm quốc gia' });
    const count = el('span', { class: 'hint', 'aria-live': 'polite' });
    const names = Object.entries(countries).sort((one, two) => one[1].localeCompare(two[1], 'vi'));
    function draw() {
      chips.replaceChildren(...chosen.map((code) => {
        const remove = el('button', { type: 'button', 'aria-label': `Bỏ ${countries[code]}` }, '×');
        remove.addEventListener('click', () => { chosen = chosen.filter((item) => item !== code); draw(); add.focus(); });
        return el('span', { class: 'chip', 'data-country': code }, countries[code], remove);
      }));
      const full = chosen.length >= most;
      add.replaceChildren(el('option', { value: '' }, full ? `Đã đủ ${most} quốc gia` : '+ Thêm quốc gia'),
        ...names.filter(([code]) => !chosen.includes(code)).map(([value, label]) => el('option', { value }, label)));
      add.disabled = full;
      count.textContent = `Đã chọn ${chosen.length}/${most}, mỗi quốc gia tối đa ${each} chủ đề. Mỗi quốc gia là một lần gọi model có tìm web, tính vào trần chi phí tháng.`;
    }
    add.addEventListener('change', () => { if (add.value) { chosen.push(add.value); draw(); } });
    draw();
    const same = () => [...chosen].sort().join() === [...now.countries].sort().join();
    dialogOf('Cài đặt xu hướng', [
      el('label', { class: 'switch' }, active, 'Tự cập nhật xu hướng'),
      el('div', { class: 'field', role: 'group', 'aria-label': 'Quốc gia' }, el('b', null, 'Quốc gia'),
        chips, add, count),
      field('tp-tr-hours', 'Cập nhật mỗi (giờ)', hours),
      field('tp-tr-focus', 'Lĩnh vực quan tâm', focus, 'Chỉ gợi ý xu hướng hợp với mô tả này.'),
    ], [['Lưu', 'primary', () => send('trend-settings', 'PUT', { active: active.checked, hours: Number(hours.value), focus: focus.value,
      countries: chosen }, same() ? 'Đã lưu cài đặt xu hướng.' : 'Đã lưu. Bấm "Cập nhật ngay" để tìm theo quốc gia mới chọn.')]]);
  }

  /* Reads only the state of the update, so that nothing the owner is typing is lost. `since` null: waits for sources instead. */
  function follow(since, left = 60) {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (state.tab !== 'topics' || left <= 0) return;
      // Drawing the page again would take the field away from under the owner's hands.
      if ($('tab-panel').contains(document.activeElement) && document.activeElement.matches('input:not([type="checkbox"]), select, textarea')) return follow(since, left);
      try {
        const fresh = await apiJson('/api/community/topics');
        if (state.tab !== 'topics' || !fresh) return;
        if (since === null ? awaited(fresh) < awaited(data) : fresh.trending.settings.finished > since) {
          data = fresh;
          render();
          return;
        }
      } catch (error) { if (error instanceof Unauthorized) return showLogin(); }
      follow(since, left - 1);
    }, 5000);
  }

  /* "VN:timeout US:cap" -> "Việt Nam: quá thời gian chờ; Mỹ: ..." */
  const problems = (text) => text.split(' ').map((part) => {
    const [code, problem] = part.split(':');
    return `${data.trending.countries[code] || code}: ${PROBLEM[problem] || 'lỗi không rõ'}`;
  }).join('; ');

  function trendPanel() {
    const { settings, trends, running, countries } = data.trending;
    if (!settings.countries.includes(country)) country = '';
    const shown = trends.filter((trend) => !country || trend.country === country);
    const filter = el('select', { 'aria-label': 'Lọc theo quốc gia' }, [['', 'Mọi quốc gia'], ...settings.countries.map((code) => [code, countries[code]])]
      .map(([value, label]) => el('option', { value }, label)));
    filter.value = country;
    filter.addEventListener('change', () => { country = filter.value; render(); });
    const refresh = button(running ? 'Đang cập nhật…' : 'Cập nhật ngay', async () => {
      refresh.disabled = true;
      try {
        await apiJson('/api/community/actions', { method: 'POST', body: JSON.stringify({ action: 'trends' }) });
        refresh.textContent = 'Đang cập nhật…';
        showToast('Đang tìm xu hướng, thường mất 1 đến 2 phút.');
        follow(settings.finished);
      } catch (error) {
        refresh.disabled = false;
        if (error instanceof Unauthorized) return showLogin();
        showToast(error.message || 'Chưa chạy được.', 'error');
      }
    });
    refresh.disabled = running;
    if (running) follow(settings.finished);
    const last = settings.updated ? `Cập nhật lúc ${when(new Date(settings.updated * 1000).toISOString())}.` : 'Chưa cập nhật lần nào.';
    return el('section', { class: 'card panel', 'data-key': 'tp-trends' },
      el('div', { class: 'panel-head' }, el('h3', null, `Gợi ý từ xu hướng (${shown.length})`),
        el('div', { class: 'toolbar' }, settings.countries.length > 1 ? filter : null, refresh, button('Cài đặt', editTrendSettings))),
      el('div', { class: 'c' },
        el('p', { class: 'muted' }, `Quốc gia: ${settings.countries.map((code) => countries[code]).join(', ')}. ${last} ${settings.active ? `Tự cập nhật mỗi ${settings.hours} giờ.` : 'Tự cập nhật đang tắt.'} Nội dung do AI tóm tắt, hãy mở nguồn trước khi duyệt. Gợi ý chỉ thành bài khi bạn tạo và duyệt chủ đề.`),
        settings.problem ? el('p', { class: 'error-text' }, `Lần gần nhất chưa tìm được ở ${problems(settings.problem)}.`) : null,
        shown.length ? el('div', { class: 'persona-list' }, shown.map(trendCard)) : null));
  }

  function render() {
    const open = data.posts.filter((post) => ['waiting', 'approved', 'sending'].includes(post.state));
    const past = data.posts.filter((post) => !open.includes(post));
    const shown = data.topics.filter((topic) => !kind || topic.kind === kind)
      .sort((one, two) => (two.state === 'proposed') - (one.state === 'proposed'));
    const { taken, slots, running, settings } = data.trending;
    const proposed = data.topics.filter((topic) => topic.state === 'proposed').length;
    const filling = !settings.active ? `Tự bổ sung đang tắt (bật ở Gợi ý từ xu hướng → Cài đặt).`
      : taken >= slots ? 'Khi bạn từ chối hoặc một chủ đề đăng xong, chủ đề mới sẽ được bổ sung.'
        : running ? 'Đang tìm thêm chủ đề…' : 'Hết gợi ý phù hợp, bot sẽ tự tìm tiếp trong vài giờ tới. Bấm "Cập nhật ngay" để tìm luôn.';
    const filter = el('select', { 'aria-label': 'Lọc theo loại' }, [['', 'Mọi loại'], ...Object.entries(KIND)].map(([value, label]) => el('option', { value }, label)));
    filter.value = kind;
    filter.addEventListener('change', () => { kind = filter.value; render(); });
    const waiting = open.filter((post) => post.state === 'waiting').length;
    if (!running && awaited(data)) follow(null);
    $('tab-panel').replaceChildren(
      panel('Cách duyệt và nhịp đăng', 'tp-settings', settingsForm()),
      el('section', { class: 'card panel', 'data-key': 'tp-posts' },
        el('div', { class: 'panel-head' }, el('h3', null, `Bài chờ duyệt (${waiting})`),
          el('div', { class: 'toolbar' }, button('Style hình', editImageStyle))),
        el('div', { class: 'c' }, open.length ? el('div', { class: 'persona-list' }, open.map(postCard)) : el('p', { class: 'muted' }, 'Chưa có bài nào đang chờ.'))),
      el('section', { class: 'card panel' },
        el('div', { class: 'panel-head' }, el('h3', null, `Chủ đề (${shown.length})`),
          el('div', { class: 'toolbar' }, filter, button('+ Thêm chủ đề', () => editTopic(null), 'primary'))),
        el('div', { class: 'c' }, el('p', { class: 'muted' }, `Đang có ${taken}/${slots} chủ đề bài viết${proposed ? `, ${proposed} chờ bạn duyệt` : ''}. ${filling} Chủ đề bạn tự thêm được duyệt luôn, Agent tìm nguồn rồi viết bài.`), shown.length ? el('div', { class: 'persona-list' }, shown.map(topicCard))
          : el('p', { class: 'muted' }, 'Chưa có chủ đề. Bot chỉ đăng bài mới khi có chủ đề đã duyệt.'))),
      trendPanel(),
      past.length ? panel('Bài gần đây', 'tp-past', el('div', { class: 'persona-list' }, past.map(postCard))) : '');
  }

  async function load() {
    const host = $('tab-panel');
    host.replaceChildren(skeleton('cards', 'Đang tải chủ đề…'));
    try {
      const fresh = await apiJson('/api/community/topics');
      if (state.tab !== 'topics' || !fresh) return;
      data = fresh;
      render();
    } catch (error) {
      if (error instanceof Unauthorized) return showLogin();
      host.replaceChildren(el('p', { class: 'error-text' }, error.message || 'Không tải được chủ đề.'));
    }
  }

  function setKind(nextKind) {
    kind = Object.prototype.hasOwnProperty.call(KIND, nextKind) ? nextKind : '';
  }

  return { load, setKind, dialogOf };
})();
