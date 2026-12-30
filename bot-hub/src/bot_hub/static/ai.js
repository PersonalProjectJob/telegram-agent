'use strict';

// Listener Admin v2.1.1 • Bot AI v1. All dynamic labels go through text nodes.
const spendMoney = (value,currency) => (currency==='CNY'?'¥':'$')+value.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}); // also for agents.js
const BotAI = (() => {
  const tabs = ['ai', 'costs', 'keys'];
  const labels = {community:'Community', deals:'Deals', draft:'Soạn nháp', plan:'Điều phối', trends:'Tìm xu hướng', reel:'Kịch bản Reel', video:'Tạo video', image:'Vẽ hình minh họa', review:'Duyệt nhóm',
    similarity:'Kiểm tra trùng', research:'Grand Opening', default:'Mặc định chung',
    error:'Áp dụng lỗi', applied:'Đã áp dụng', pending:'Chờ áp dụng', unassigned:'Chưa gán'};
  const filters = {scope:'Phạm vi', service:'Dịch vụ', dna:'DNA', task:'Tác vụ', provider:'Provider',
    account:'Tài khoản', model:'Model', result:'Kết quả', run_id:'Lượt chạy'};
  const names = {shared:'Dùng chung', service:'Dịch vụ', dna:'Riêng DNA', ok:'Thành công', timeout:'Hết giờ', error:'Lỗi'};
  const stamp = ts => ts ? when(ts * 1000) : 'Chưa có';
  const usd = n => n == null ? 'Chưa đủ dữ liệu' : '$' + n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:8});
  const text = value => el('small',{class:'muted'},value);
  const block = (...kids) => el('div',{class:'ai-block'},...kids);
  const line = (...kids) => el('div',{class:'ai-line'},...kids);
  const strong = value => el('strong',null,value);
  const pill = (value,tone='') => el('span',{class:'ai-pill '+tone},value);
  const section = (title,rows,action) => el('section',{class:'card ai-section'},
    el('div',{class:'ai-head'},el('h2',null,title),action),rows);
  const btn = (title,click,kind='') => {
    const node = el('button',{type:'button',class:'btn '+kind},title);
    node.addEventListener('click',click);
    return node;
  };
  const stats = items => el('div',{class:'ai-stats'},items.map(([label,value,note]) =>
    el('div',null,text(label),strong(value),text(note))));
  let serial=0, draft={}, version=null, saving=false, scope=null, epoch=0;
  const reports=new WeakMap();
  function clear() {
    serial++;
    epoch++;
    scope=null;
    draft={};
    version=null;
    $('ai-picker').close();
    if (tabs.includes(state.admin)) {
      $('confirm-dialog').close();
      $('confirm-text').textContent='';
      $('admin-panel').replaceChildren();
    }
    $('ai-picker').replaceChildren();
    $('ai-overview')?.replaceChildren();
    if (overview && reports.has(overview)) {
      overview.report=reports.get(overview);
      $('report-text').value=overview.report;
    }
  }
  function checkScope(data) {
    if (!data?.scope_id || data.stale) throw new Error('Không xác nhận được quyền truy cập Listener.');
    const changed=scope!==null && scope!==data.scope_id;
    if (changed) clear();
    scope=data.scope_id;
    return changed;
  }
  const managedLink = () => el('a',{href:'#admin=ai'},'Đổi model trong AI & Provider');
  function href(query,admin='costs') {
    const params=new URLSearchParams({admin});
    for (const [key,value] of Object.entries(state)) {
      if (value && key!=='admin') params.set(key,value);
    }
    for (const [key,value] of Object.entries(query)) if (value) params.set('ai_'+key,value);
    return '#'+params;
  }
  function navigate(query) {
    history.pushState(null,'',href(query));
    state.admin='costs';
    loadAdminTab();
    window.scrollTo(0,0);
    $('page-title').focus({preventScroll:true});
  }
  function runLink(bot,id) {
    const service=bot.dna || bot.id===overview.management.community_bot ? 'community' :
      bot.id===overview.management.deals_bot || bot.id==='nexora-deals' ? 'deals' : '';
    if (!service && bot.id!=='nexora-community') return null;
    return el('a',{href:href({day:overview.day,dna:bot.dna,service:service||'community',run_id:id}),'data-run':id},
      id ? 'Chi phí · '+id : 'Chi phí của '+bot.dna);
  }
  function focusRun() {
    const id = new URLSearchParams(location.hash.slice(1)).get('run');
    const target = id && [...document.querySelectorAll('a[data-run]')].find(a=>a.dataset.run===id);
    if (target && document.activeElement!==target) target.focus();
  }
  function logLink(row) {
    if (overview.listenerHost) return text("Nhật ký tại Bot Hub");
    const params = new URLSearchParams(location.hash.slice(1));
    for (const key of [...params.keys()]) if (key.startsWith('ai_') || key==='admin') params.delete(key);
    const bot = overview.bots.find(b=>row.dna && b.dna===row.dna);
    const same = bot || state.bot && state.scope==='dna' && detail?.dna===row.dna;
    params.set('bot',bot?.id || (same ? state.bot : overview.management[row.service+'_bot'] || 'nexora-'+row.service));
    params.set('scope',same?'dna':'services');
    params.set('day',row.day);
    params.set('run',row.run_id);
    params.set('tab','overview');
    return el('a',{href:'#'+params},'Nhật ký');
  }
  async function summary(snapshot) {
    const generation=epoch;
    reports.set(snapshot,snapshot.report);
    const host=$('ai-overview');
    host.hidden=true;
    host.replaceChildren();
    if (!snapshot.ai_costs && !snapshot.demo) return;
    try {
      const data=await apiJson('/api/ai/costs?day='+snapshot.day);
      if (overview!==snapshot || generation!==epoch) return;
      if (checkScope(data)) {
        if (tabs.includes(state.admin)) load();
        return;
      }
      const label='AI · '+data.calls+' lượt · '+(data.local?usd(data.paid_usd)+' trả theo token':usd(data.cost_usd)+' ước tính')+' · '+data.unknown+' chưa tính'+(data.stale?' · Dữ liệu cũ':'');
      snapshot.report+='\n'+label+' · '+stamp(data.updated);
      if ($('report').open) $('report-text').value=snapshot.report;
      host.replaceChildren(el('a',{href:href({day:snapshot.day}),class:'btn'},label));
      host.hidden=false;
      if (data.local) return; // limits are shown with the agent accounts
      const resources=await apiJson('/api/ai/resources');
      if (overview!==snapshot || generation!==epoch) return;
      if (checkScope(resources)) {
        if (tabs.includes(state.admin)) load();
        return;
      }
      const alerts=resources.providers.flatMap(p=>p.accounts.filter(a=>a.windows.some(w=>w.used>=80)));
      const note=alerts.length ? alerts.length+' tài khoản dùng từ 80% hạn mức' : 'Xem hạn mức AI';
      host.append(el('a',{href:href({},'ai'),class:'btn'},note+(resources.stale?' · Dữ liệu cũ':'')));
    } catch (error) {
      if (overview!==snapshot || generation!==epoch) return;
      if (error instanceof Unauthorized) return showLogin();
      clear();
      if (tabs.includes(state.admin)) load();
    }
  }
  function quota(account) {
    const money=account.money;
    if (money) return [strong((money.kind==='spent'?'Đã dùng ':'Số dư ')+money.amount+' '+money.currency)];
    return account.windows.length ? account.windows.map(w=>{
      if (w.used==null) return text(w.left ? (w.group || '')+' · Còn '+w.left : 'Chưa có hạn mức');
      const tone=w.used>=95?'bad':w.used>=80?'warn':'good';
      return block(line(text([w.group,w.label].filter(Boolean).join(' · ') || (w.minutes ? w.minutes+' phút':'Hạn mức')),
        pill(w.used+'% đã dùng',tone),text(w.resets?'Đặt lại '+stamp(w.resets):'Chưa rõ giờ đặt lại')),
        el('progress',{class:tone,value:w.used,max:100,'aria-label':'Hạn mức đã dùng'}));
    }) : [text(account.state==='failed'?'Lần đọc thất bại':'Hãng chưa cung cấp hạn mức')];
  }
  function picker(data,key,index,onPick) {
    const modal=$('ai-picker');
    const search=el('input',{type:'search',placeholder:'Tìm hãng, tài khoản hoặc model','aria-label':'Tìm model'});
    const list=block();
    function choose(id) { modal.close(); onPick(id); }
    function filter() {
      const options=data.options.filter(o=>o.connected && (key.startsWith('deals') || o.vendor==='agy')
        && o.id.toLowerCase().includes(search.value.trim().toLowerCase()));
      list.replaceChildren(...options.map(o=>{
        const account=data.providers.find(p=>p.id===o.provider).accounts.find(a=>a.id===o.account);
        const rates=o.rates?.map(usd).join(' / ') || 'Chưa có giá';
        return btn(block(strong(o.model),text(o.provider+' · '+o.account+' · '+rates+' / 1M token'),...quota(account)),
          ()=>choose(o.id),'ai-choice');
      }));
      if (!options.length) list.append(text('Không có model phù hợp đã kết nối.'));
    }
    search.oninput=filter;
    modal.onkeydown=event=>{
      if (event.key==='Escape') {
        event.preventDefault();
        modal.close();
      }
    };
    modal.replaceChildren(line(el('h2',{id:'picker-title'},index?'Model dự phòng':'Chọn model'),btn('Đóng',()=>modal.close())),
      search,text('Giá USD theo đầu vào / cache / đầu ra. Hạn mức hiện tại.'),
      btn(index?'Không dự phòng':key==='default'?'Xóa mặc định':'Dùng mặc định',()=>choose(null)),list);
    filter();
    modal.showModal();
    search.focus();
  }
  async function save(data,op,payload) {
    if (saving || data.scope_id!==scope) return;
    saving=true;
    try {
      const response=await apiJson('/api/ai/'+op,{method:'POST',body:JSON.stringify({revision:data.revision,...payload})});
      if (data.scope_id!==scope) return;
      checkScope(response);
      draft={}; version=null;
      showToast('Đã lưu v'+response.revision+' · Theo dõi lần chạy tiếp theo');
      if (state.admin==='ai') await load();
    } catch(error) {
      if (error instanceof Unauthorized) return showLogin();
      if (![400,409,428].includes(error.status)) clear();
      showToast(error.message,'error');
      if (error.status===409 && state.admin==='ai') await load();
    } finally { saving=false; }
  }
  function renderResources(data) {
    const host=$('admin-panel');
    const config={...data.config,...draft};
    const draftKeys=Object.keys(draft);
    const clash=draftKeys.length && version!==data.revision;
    const dna=data.dna_count==null?'mọi DNA':data.dna_count+' DNA';
    const label=key=>key.split('.').map(k=>labels[k]).join(' · ');
    const describe=refs=>refs?.join(' → ') || 'Dùng mặc định';
    const change=(key,index,id)=>{
      if (!draftKeys.length) version=data.revision;
      const refs=[...(config[key] || [])];
      if (!id) refs.splice(index);
      else refs[index]=id;
      if (new Set(refs).size!==refs.length) return showToast('Model dự phòng trùng model chính.','error');
      draft[key]=refs.length?refs:null;
      if (JSON.stringify(data.config[key] || null)===JSON.stringify(draft[key])) delete draft[key];
      renderResources(data);
      document.querySelector('[data-pick="'+key+'"]')?.focus();
    };
    const keys=['default',...new Set(data.assignments.map(a=>a.service)),...data.assignments.map(a=>a.service+'.'+a.task)];
    const table=keys.map(key=>{
      const [service,task]=key.split('.');
      const current=data.assignments.find(a=>a.service===service && a.task===task);
      const from=[key,service,'default'].find(k=>config[k]?.length);
      const refs=config[from] || [];
      const option=data.options.find(o=>o.id===refs[0]);
      const pick=(index,title)=>{
        if (!data.can_manage) return strong(title);
        const button=btn(title,()=>picker(data,key,index,id=>change(key,index,id)),'ai-select');
        button.dataset.pick=key;
        button.setAttribute('aria-label',label(key)+' · '+title);
        return button;
      };
      const last=current?.last;
      return el('div',{class:'ai-grid'},
        block(strong(label(key)),text(service==='community'&&!task?dna:from?('Nguồn · '+label(from)):'Chưa cấu hình')),
        block(pick(0,option?.model || refs[0] || 'Chọn model'),text(option ? option.provider+' · '+option.account:'Chưa có tài khoản')),
        block(service==='deals' && config[key]?.length ? pick(1,refs[1]?.split(':').slice(2).join(':') || 'Thêm dự phòng') :
          text(refs[1] || '—')),
        block(current ? pill(labels[current.state],current.state==='applied'?'good':current.state==='error'?'bad':'warn') :
          pill(key in draft?'Bản nháp':config[key]?'Đã lưu':'Kế thừa'),
          current && text('Thực dùng · '+(last?.model || 'Chưa xác định')),last && text(stamp(last.ts))));
    });
    const effective=(map,a)=>map[a.service+'.'+a.task] || map[a.service] || map.default || [];
    const covered=map=>data.assignments.every(a=>effective(map,a).length);
    function preview(target) {
      const old=data.config, next=target?.config || config;
      const differences=[...new Set([...Object.keys(old),...Object.keys(next)])].filter(k=>JSON.stringify(old[k]||null)!==JSON.stringify(next[k]||null));
      const lines=differences.map(k=>label(k)+' · '+describe(old[k])+' → '+describe(next[k]));
      if (!covered(next)) return showToast('Mỗi tác vụ cần có model chính.','error');
      const impact=data.assignments.filter(a=>JSON.stringify(effective(old,a))!==JSON.stringify(effective(next,a)))
        .map(a=>label(a.service+'.'+a.task)+(a.service==='community'?' ('+dna+')':''));
      askConfirm(target?'Hoàn tác về v'+target.revision:'Xác nhận phân bổ',lines.join('\n')+'\nLần chạy tiếp theo · '+
        (impact.join(', ') || 'Không đổi model đang dùng')+'\nTạo v'+(data.revision+1)+'.',
        'Xác nhận',false,()=>target ? save(data,'rollback',{target:target.revision}) :
          save(data,'assignments',{changes:draftKeys.map(key=>({key,refs:draft[key]}))}));
    }
    const bar=line(text('Phiên bản '+data.revision+' · '+stamp(data.updated)),!data.can_manage && pill('Chỉ đọc'));
    if (data.listener) bar.append(el('a',{href:data.listener+'#secrets/models',rel:'noreferrer',target:'_blank'},'Quản lý tại Listener ↗'));
    if (state.admin==='keys') {
      host.replaceChildren(section('Key & Secrets',block(text('Khóa và phiên đăng nhập được lưu tại Listener.'),
        data.listener ? el('a',{href:data.listener+'#secrets/keys',rel:'noreferrer',target:'_blank'},'Mở Listener ↗') :
          text('Chưa cấp quyền hoặc chưa cấu hình liên kết.'))));
      return;
    }
    const refresh=btn('Cập nhật hạn mức',async()=>{
      if (refresh.ariaDisabled==='true') return;
      refresh.ariaDisabled='true';
      try {
        const response=await apiJson('/api/ai/refresh',{method:'POST',body:'{}'});
        if (data.scope_id!==scope || state.admin!=='ai') return;
        checkScope(response);
        showToast('Đã yêu cầu đọc lại. Xem giờ đọc bên dưới.');
        await load();
      } catch(e) {
        if (e instanceof Unauthorized) return showLogin();
        if (![400,409].includes(e.status)) clear();
        showToast(e.message,'error');
      } finally { refresh.ariaDisabled='false'; }
    });
    const providers=section('Nhà cung cấp',data.providers.length ? data.providers.map(p=>
      el('article',{class:'ai-provider'},strong(p.id),p.accounts.map(a=>el('div',{class:'ai-account'},
        block(strong(a.id),text('Đọc '+stamp(a.read_at))),pill(a.connected?'Đã kết nối':'Chưa sẵn sàng',a.connected?'good':'warn'),
        block(...quota(a)),text(a.vendor==='agy'?'Community · Deals':'Deals'))))) : block(text('Chưa có tài khoản được cấp quyền.')),
      data.can_refresh && refresh);
    const assignments=section('Phân bổ model',[
      el('div',{class:'ai-grid ai-labels'},['Phạm vi','Model chính','Dự phòng','Áp dụng'].map(strong)),
      ...table,block(text('Ollama dùng cấu hình roster riêng. Triage xem tại Listener.'))],bar);
    const audit=section('Lịch sử phân bổ',data.history.map(item=>line(strong('v'+item.revision),
      text(item.actor+' · '+stamp(item.at)+' · '+item.action),text(Object.entries(item.config).map(([k,v])=>label(k)+' · '+describe(v)).join(' / ')),
      item.revision>0 && item.revision<data.revision && data.can_manage && !draftKeys.length &&
        covered(item.config) && btn('Hoàn tác',()=>preview(item)))));
    host.replaceChildren(providers,assignments,audit);
    if (draftKeys.length) {
      const saveBar=el('div',{class:'ai-save card'},strong(draftKeys.length+' thay đổi'),
        btn('Bỏ bản nháp',()=>{draft={};renderResources(data);}));
      if (!covered(config)) saveBar.append(pill('Mỗi tác vụ cần có model chính.','warn'));
      else if (clash && data.can_manage) saveBar.append(text('Bản nháp v'+version+' · Nguồn đã đổi sang v'+data.revision),
        btn('Đối chiếu phiên bản',()=>{version=data.revision;renderResources(data);preview();}));
      else if (data.can_manage) saveBar.append(btn('Xem trước và lưu',()=>preview(),'primary'));
      host.append(saveBar);
    }
    if (data.stale) host.prepend(pill('Dữ liệu cũ · '+stamp(data.updated),'warn'));
  }
  function renderCosts(data,query) {
    const form=el('form',{class:'ai-filters'});
    const day=el('input',{type:'date','aria-label':'Ngày Việt Nam',value:query.day,max:overview.today});
    const range=line(...[['1','24 giờ'],['7','7 ngày'],['30','30 ngày'],['0','Toàn bộ']].map(([days,title])=>{
      const button=btn(title,()=>navigate({...query,day:null,days}));
      button.setAttribute('aria-pressed',String(!query.day && (query.days||'7')===days));
      return button;
    }),day);
    day.onchange=()=>navigate({...query,days:null,day:day.value});
    for (const [key,label] of Object.entries(filters)) {
      const select=el('select',{'aria-label':label},el('option',{value:''},'Tất cả'),
        [...new Set([...data.facets[key],query[key]].filter(Boolean))].map(value=>
          el('option',{value,selected:query[key]===value},['result','scope'].includes(key)?names[value]||value:
            ['service','task'].includes(key)?labels[value]||value:value)));
      select.onchange=()=>navigate({...query,[key]:select.value});
      form.append(el('label',null,text(label),select));
    }
    form.append(btn('Xóa bộ lọc',()=>navigate({days:'7'})));
    const used=name=>!data.month[name] ? 'Không đọc được sổ chi phí' : 'Tháng này '+spendMoney(data.month[name].used,data.month[name].currency)+' / trần '+spendMoney(data.month[name].cap,data.month[name].currency);
    const dashboard=stats(data.local ? [
      ['Tiền DeepSeek',usd(data.paid.deepseek),used('deepseek')+(data.balance?' · Còn '+data.balance:'')],
      ['Gemini API',usd(data.paid.gemini),used('gemini')],
      ['Gói đăng ký quy đổi',usd(data.plan_usd),'agy, Codex, Claude · không phải trả thêm'],
      ['Lượt gọi',data.calls,'Token '+(data.tokens?.toLocaleString('vi-VN') ?? 'chưa có')+' · '+data.unknown+' lượt chưa tính được giá']] : [['Ước tính API',usd(data.cost_usd),'Quy đổi gói · chưa có chứng từ'],
      ['Lượt gọi',data.calls,'Gồm cả thử lại'],['Token',data.tokens?.toLocaleString('vi-VN') ?? 'Chưa có','Thiếu '+data.missing_tokens+' lượt'],
      ['Chưa tính',data.unknown,'Đủ giá và token '+(data.calls-data.unknown)+' / '+data.calls]]);
    const groups=(title,fn)=>{
      const groups=new Map();
      for (const row of data.rows) {
        const key=fn(row);
        const group=groups.get(key) || {count:0,cost:null};
        group.count++;
        if (row.cost_usd!=null) group.cost=(group.cost||0)+row.cost_usd;
        groups.set(key,group);
      }
      const max=Math.max(...[...groups.values()].map(v=>v.cost||0),0.000001);
      return section(title,[...groups].map(([label,g])=>block(line(strong(label),text(g.count+' lượt'),strong(usd(g.cost))),
        g.cost!=null && el('progress',{max,value:g.cost,'aria-label':label}))));
    };
    const shown=data.rows.slice(0,200);
    const rows=shown.map(row=>el('article',{class:'ai-call'},
      block(strong(row.dna || (row.scope==='shared'?'Dùng chung':labels[row.service])),text(labels[row.task]+' · '+stamp(row.ts)),
        el('a',{href:href({...query,run_id:row.run_id})},row.run_id)),
      block(strong(row.model || 'Chưa xác định'),text(row.provider+' · '+row.account),
        el('a',{href:href({},'ai')},'Hạn mức hiện tại')),
      block(pill(names[row.result],row.result==='ok'?'good':'bad'),text(row.ms+' ms'+(data.local?'':' · v'+row.revision))),
      block(strong(usd(row.cost_usd)),data.local && text(row.billing_mode==='api'?'Tiền thật':'Quy đổi gói'),text('Vào / cache / ra · '+[row.input,row.cache,row.output].map(n=>n??'—').join(' / ')),
        text('Giá · '+(row.price_version || 'Chưa đủ dữ liệu'))),logLink(row)));
    const host=$('admin-panel');
    host.replaceChildren(line(range,text((data.start?stamp(data.start):'Từ đầu')+' – '+stamp(data.end)+' · Giờ Việt Nam')),
      dashboard,form,line(text('Cập nhật '+stamp(data.updated)+(data.local?(data.since?' · Ghi từ '+stamp(data.since)+', các lượt trước đó không có số liệu.':' · Chưa ghi lượt nào.'):' · Chỉ tính sự kiện Deals và Community. Không cộng tổng Triage.')),
        el('a',{href:href({},'ai')},'AI & Provider')));
    if (data.stale) host.prepend(pill('Dữ liệu cũ · '+stamp(data.updated),'warn'));
    if (data.shared) host.append(el('a',{href:href({...query,dna:null,scope:'shared'})},data.shared+' lượt dùng chung ngoài tổng DNA'));
    if (rows.length) host.append(el('div',{class:'ai-charts'},groups('Xu hướng',r=>r.day),
      groups('Theo bot',r=>r.dna || (r.scope==='shared'?'Dùng chung':labels[r.service])),groups('Theo model',r=>r.model || 'Chưa xác định')));
    host.append(section(rows.length<data.rows.length?'Chi tiết 200 lần gọi mới nhất':'Chi tiết từng lần gọi',rows.length?rows:block(text('Chưa có dữ liệu cho bộ lọc này.'))));
  }
  async function load() {
    const tab=state.admin, request=++serial, host=$('admin-panel');
    const query={};
    for (const [key,value] of new URLSearchParams(location.hash.slice(1))) if (key.startsWith('ai_')) query[key.slice(3)]=value;
    const costs=tab==='costs';
    // Without a Listener the models are chosen in BotModels above.
    if (tab==='ai' && !overview.ai_enabled) return host.replaceChildren();
    host.replaceChildren(el('section',{class:'card ai-section'},skeleton(costs?'cards':'list','Đang tải…')));
    try {
      const data=await apiJson('/api/ai/'+(costs?'costs?'+new URLSearchParams(query):'resources'));
      if (request!==serial || tab!==state.admin || !overview) return;
      checkScope(data);
      if (!costs && !data.stale && !data.can_manage) { draft={}; version=null; }
      if (costs) renderCosts(data,query);
      else renderResources(data);
    } catch(error) {
      if (request!==serial || tab!==state.admin) return;
      if (error instanceof Unauthorized) return showLogin();
      if (error.status!==400) clear();
      host.replaceChildren(section(overview.ai_enabled||overview.listenerHost?'Nguồn Listener':'Chi phí',block(error.message,btn('Thử lại',load))));
    }
  }
  return {tabs,load,summary,clear,navigate,focusRun,runLink,managedLink};
})();
