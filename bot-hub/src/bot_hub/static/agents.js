'use strict';

// Sign-in of the Agent CLIs on the Hub's own machine. Works without Listener. Labels go through text nodes.
const BotAgents = (() => {
  const states = {on:['Đã kết nối','good'], off:['Chưa kết nối',''], missing:['Chưa cài trên máy chủ','warn'],
    unknown:['Chưa rõ trạng thái','warn'], invalid:['Khóa bị từ chối','bad']};
  let request=0, timer, data=null, form=null, shownRows='', shownJob='', watching=null, notice=null;
  let rows, tools;
  const keyed={deepseek:['DeepSeek','https://platform.deepseek.com/api_keys','Tạo khóa tại DeepSeek ↗'],
    gemini:['Gemini','https://aistudio.google.com/api-keys','Tạo khóa tại Google AI Studio ↗']};
  const names={USD:'USD ($)',CNY:'CNY (¥)'}, highest={USD:1000,CNY:7000};
  const spending=now=>now ? 'Tháng này '+spendMoney(now.used,now.currency)+' / trần '+spendMoney(now.cap,now.currency) : 'Không đọc được sổ chi phí, bot tạm ngừng dùng khóa API';
  const own=now=>now && (now.cap===null ? 'Tháng này '+spendMoney(now.used,now.currency)+', chưa có trần riêng' : spending(now));
  const full=now=>Boolean(now) && now.cap!==null && now.used>=now.cap*.95; // a call is refused when its highest cost no longer fits
  const running = () => Boolean(data?.job && !['done','failed','cancelled'].includes(data.job.phase));
  const text = value => el('small',{class:'muted'},value);
  const button = (title,click,kind='') => {
    const node=el('button',{type:'button',class:'btn sm '+kind},title);
    node.addEventListener('click',click);
    return node;
  };

  function clear() {
    request++;
    clearTimeout(timer);
    data=form=watching=notice=null;
    shownRows=shownJob='';
    $('agent-panel').hidden=true;
    $('agent-panel').replaceChildren();
  }

  function build() {
    rows=el('div');
    tools=el('div',{class:'agent-tools',hidden:'true'});
    $('agent-panel').replaceChildren(el('section',{class:'card ai-section'},
      el('div',{class:'ai-head'},el('h2',null,'Tài khoản Agent'),button('Kiểm tra lại',()=>load(true))),
      el('div',null,text('Codex, Claude và agy đăng nhập bằng gói thuê bao. DeepSeek và Gemini API dùng khóa, tính tiền theo lượng dùng. Mỗi hãng thêm được nhiều tài khoản hoặc khóa: bot dùng cái đứng đầu, hết hạn mức hoặc chạm trần riêng thì tự chuyển sang cái kế tiếp.')),
      rows,tools));
    $('agent-panel').hidden=false;
  }

  function closeForm() {
    form=null;
    shownJob='';
    renderJob();
  }

  const clock = at => {
    const at7=new Date((at+7*3600)*1000).toISOString(); // the time of Vietnam, like everywhere on this Hub
    return at7.slice(11,16)+' ngày '+at7.slice(8,10)+'/'+at7.slice(5,7);
  };
  const called = account => account.key ? 'Khóa '+(account.account || 'chưa đọc được') : account.account || (account.id==='main' ? 'Tài khoản mặc định' : 'Tài khoản '+account.id.slice(0,4));
  const spent = account => account.rest.some(r=>r.why==='quota') || account.usage?.length>0 && account.usage.every(u=>!u.left);
  const usable = account => account.state==='on' && !account.rest.length && !spent(account) && !full(account.spend);

  function openForm(action,vendor,account=null) { // account: one of the list, 'new', or null for the vendor as a whole
    form={action,vendor};
    const adding=account==='new' && (vendor.state==='on' || vendor.key && vendor.accounts.some(a=>a.state!=='off')), several=vendor.accounts?.length>1, whose=account && account!=='new' ? ' · '+called(account) : '';
    const connect=action==='connect', limit=action==='cap', [maker,site,link]=keyed[vendor.id]||[];
    const single=vendor.key && (adding || (limit ? account : several)), now=single ? account.spend : vendor.spend; // the cap of one key, or of all
    const key=connect && vendor.key && el('input',{id:'agent-key',type:'password',autocomplete:'off',maxlength:'210',required:'true'});
    const cap=(limit || key) && el('input',{id:'agent-cap',type:'number',min:'0',max:'1000',step:'0.01',required:'true',value:String(now ? now.cap ?? '' : single ? '' : 10)});
    const currencies=vendor.currencies||['USD'], current=now?.currency||vendor.spend?.currency||'USD';
    const currency=cap && currencies.length>1 && el('select',{id:'agent-currency','aria-label':'Loại tiền'},...currencies.map(id=>el('option',{value:id},names[id])));
    if (currency) {
      currency.value=current;
      cap.max=String(highest[current]);
      currency.addEventListener('change',()=>{ cap.max=String(highest[currency.value]); cap.value=''; cap.focus(); }); // 10 USD is not 10 CNY
    }
    const error=el('p',{class:'error-text',role:'alert'});
    const submit=el('button',{type:'submit',class:'btn '+(connect||limit?'primary':'danger')},limit?'Lưu trần':connect?(adding?(vendor.key?'Thêm khóa':'Thêm tài khoản'):'Kết nối'):vendor.key?'Gỡ khóa':'Gỡ tài khoản');
    const verb=limit?(single?'Trần riêng · ':'Trần tổng · '):adding?(vendor.key?'Thêm khóa ':'Thêm tài khoản '):connect?'Kết nối ':'Gỡ ';
    const node=el('form',{class:'modal-form','aria-label':verb+vendor.label+whose},
      el('strong',null,verb+vendor.label+whose),
      el('p',null,limit
        ? (single?'Tổng tiền của riêng khóa này trong một tháng. Chạm trần riêng thì bot chuyển sang khóa kế tiếp. Trần tổng của '+vendor.label+' vẫn áp dụng.'
          :'Tổng tiền của tất cả khóa '+vendor.label+' trong một tháng, cộng dồn mọi lần gọi của tất cả bot. Chạm trần tổng thì bot không gọi hãng này nữa và chuyển sang model dự phòng cho tới đầu tháng sau.')
        : vendor.key
        ? (connect?'Khóa được kiểm tra với '+maker+' trước khi lưu trên máy chủ. '+(adding?'Khóa mới đứng cuối danh sách, trần tổng '+(vendor.spend?spendMoney(vendor.spend.cap,vendor.spend.currency)+' ':'')+'giữ nguyên.':'Khóa đang dùng giữ nguyên nếu khóa mới bị từ chối.')
            +(vendor.id==='gemini'?' Hãy tạo khóa trong đúng dự án được nhận khoản tín dụng hằng tháng.':'')
          :'Xóa khóa khỏi máy chủ.'+(several?' Bot dùng các khóa còn lại, tiền đã tiêu vẫn tính vào trần tổng.':'')+' Khóa vẫn còn hiệu lực tại '+maker+' cho tới khi bạn xóa ở đó.')
        : connect
        ? (adding?'Tài khoản mới đứng cuối danh sách, các tài khoản đang có giữ nguyên. ':account?.state==='on'?'Đăng nhập mới sẽ thay tài khoản này khi hoàn tất. ':'')+'Áp dụng cho lần chạy tiếp theo của '+vendor.used_by+'.'
        : 'Xóa đăng nhập này khỏi máy chủ. '+(several?'Bot dùng các tài khoản còn lại.':vendor.used_by+' sẽ không gọi được hãng này cho tới khi kết nối lại.')),
      adding && vendor.key && el('p',null,vendor.id==='gemini'
        ? 'Khóa cùng dự án Google dùng chung hạn mức, khóa cùng tài khoản thanh toán dùng chung tiền. Hãy dùng khóa của một tài khoản khác bạn được phép dùng.'
        : 'Khóa cùng tài khoản DeepSeek dùng chung số dư. Hãy dùng khóa của một tài khoản khác.'),
      adding && !vendor.key && el('p',null,'Trình duyệt có thể tự chọn tài khoản cũ. Hãy sao chép đường dẫn và mở trong cửa sổ ẩn danh, rồi đăng nhập bằng tài khoản khác. Điều khoản của hãng có thể hạn chế việc dùng nhiều tài khoản để tăng hạn mức.'),
      !vendor.key && data.managed.length>0 && el('p',null,'Listener đang quản lý phân bổ model. Khi đổi tài khoản, hãy đối chiếu lại tài khoản tại Listener trước khi chạy bot.'),
      key && el('div',{class:'field'},el('label',{for:'agent-key'},'Khóa API '+maker),key,
        el('a',{href:site,target:'_blank',rel:'noopener noreferrer'},link)),
      cap && el('div',{class:'field'},el('label',{for:'agent-cap'},(single?'Trần riêng của khóa này mỗi tháng':'Trần tổng chi phí mỗi tháng')+(currency?'':' (USD)')),currency?el('div',{class:'agent-answer'},cap,currency):cap,
        currency && text('Chọn đúng loại tiền của tài khoản '+maker+'. Tiền đã dùng được tính lại theo bảng giá của loại tiền đó.'),
        !limit && text(single?'Chạm trần riêng thì bot chuyển sang khóa kế tiếp.':'Cộng dồn mọi lần gọi của tất cả bot. Chạm trần thì bot ngừng gọi hãng này tới đầu tháng sau.')),
      error,el('div',{class:'ai-line'},submit,button('Đóng',closeForm)));
    node.addEventListener('submit',async event=>{
      event.preventDefault();
      submit.disabled=true;
      error.textContent='';
      notice=null;
      const body={vendor:vendor.id,...(account?{account:account.id||'new'}:{}),...(key?{key:key.value}:{}),...(cap?{cap:cap.valueAsNumber,currency:currency?currency.value:'USD'}:{})};
      const failure=await send(action,body);
      if (failure===null) return;
      submit.disabled=false;
      if (failure) { error.textContent=failure; (key || submit).focus(); return; }
      if (connect && !vendor.key) watching='new'; // it may end before the first reading
      else showToast((limit?'Đã lưu trần chi phí ':connect?'Đã kết nối ':'Đã gỡ ')+vendor.label+'.');
      form=null;
      shownJob='';
      await load();
    });
    tools.replaceChildren(node);
    tools.hidden=false;
    (key || cap || submit).focus();
  }

  /** '' when accepted, the reason when refused, null when this page no longer shows the panel. */
  async function send(operation,body) {
    const seq=++request; // drops a reading from before this change
    clearTimeout(timer);
    try {
      await apiJson('/api/agents/'+operation,{method:'POST',body:JSON.stringify(body)});
      return seq===request?'':null;
    } catch(error) {
      if (seq!==request) return null;
      if (error instanceof Unauthorized) { showLogin(); return null; }
      return error.status?error.message:'Chưa gửi được yêu cầu. Hãy thử lại.';
    }
  }

  function accountRow(vendor,account,index,working) {
    const several=vendor.accounts.length>1, resting=account.rest[0], first=vendor.accounts.find(usable);
    const [label,tone]=account.state!=='on' ? states[account.state]
      : resting?.why==='auth' ? [vendor.key?'Khóa bị từ chối':'Bị từ chối đăng nhập','bad'] : spent(account) ? ['Hết hạn mức','warn'] : full(account.spend) ? ['Sắp chạm trần','warn']
      : account.id===first?.id ? ['Đang dùng','good'] : ['Dự phòng',''];
    const back=resting?.reset, said=account.usage?.some(u=>u.reset);
    const details=[...(account.usage||[]).map(u=>u.name.replace(/ Models$/,'')+' còn '+u.left+'%'+(u.reset?', làm mới '+clock(u.reset):'')),
      back && !said && 'Mở lại '+clock(back), resting && 'Bot thử lại lúc '+clock(Math.min(...account.rest.map(r=>r.until))), !account.usage?.length && (vendor.key ? account.method.replace('Khóa API · ','').replace('Khóa API','') : account.method), vendor.key && (several || account.spend?.cap!=null) && own(account.spend)];
    const actions=[
      several && index>0 && button('Ưu tiên',()=>act('prefer',{vendor:vendor.id,account:account.id},actions[0])),
      resting && button('Dùng lại ngay',()=>act('wake',{vendor:vendor.id,account:account.id},actions[1])),
      vendor.key && (several || account.spend?.cap!=null) && button('Trần',()=>openForm('cap',vendor,account)),
      (vendor.key || account.state!=='on' || resting?.why==='auth') && button(vendor.key ? 'Thay khóa' : 'Kết nối lại',()=>openForm('connect',vendor,account)),
      (account.state==='on' || several || vendor.key) && button('Gỡ',()=>openForm('logout',vendor,account))];
    for (const node of actions) if (node) {
      node.disabled=working;
      node.setAttribute('aria-label',node.textContent+' '+vendor.label+' '+called(account));
    }
    return el('li',{class:'agent-row agent-account'},el('div',{class:'agent-name'},(several?(index+1)+'. ':'')+called(account)),
      el('span',{class:'ai-pill '+tone},label),text(details.filter(Boolean).join(' · ')),el('div',{class:'agent-actions'},...actions));
  }

  function renderRows() {
    const working=running();
    const signature=JSON.stringify([data.vendors,working && data.job.vendor]);
    if (signature===shownRows) return;
    shownRows=signature;
    rows.replaceChildren(...data.vendors.flatMap(vendor=>{
      const accounts=vendor.accounts.map(a=>({...a,key:vendor.key})), on=vendor.state==='on', has=on || vendor.key && vendor.state!=='off', listed=accounts.length>1 || has || vendor.state==='unknown';
      const [label,tone]=on && accounts.length && !accounts.some(usable) ? ['Hết hạn mức','warn'] : on && vendor.key && full(vendor.spend) ? ['Sắp chạm trần','warn'] : states[vendor.state];
      const busy=working && data.job.vendor===vendor.id;
      const actions=vendor.state==='missing' || vendor.outdated || busy ? [] : [
        button(has?(vendor.key?'Thêm khóa':'Thêm tài khoản'):'Kết nối',()=>openForm('connect',vendor,'new'),has?'':'primary'),
        has && vendor.key && button('Trần tổng',()=>openForm('cap',vendor))];
      for (const node of actions) if (node) {
        node.disabled=working;
        node.setAttribute('aria-label',node.textContent+' '+vendor.label);
      }
      const kind=vendor.key?'khóa':'tài khoản';
      const told=[vendor.damaged ? 'Danh sách '+kind+' bị hỏng, bot chỉ dùng '+kind+' đầu tiên' : listed && accounts.length+' '+kind+(accounts.length>1?', tự chuyển khi hết hạn mức':''),
        has && vendor.key && spending(vendor.spend)];
      return [el('div',{class:'agent-row'},
        el('div',{class:'agent-who'},vendorLogo(vendor.id),el('div',{class:'ai-block'},el('strong',null,vendor.label),text(vendor.used_by?'Dùng cho '+vendor.used_by:'Chưa có bot nào dùng'))),
        el('span',{class:'ai-pill '+(busy?'warn':tone)},busy?'Đang kết nối':label),
        text([...told,vendor.outdated && 'CLI bản cũ, chưa đăng nhập được từ Bot Hub'].filter(Boolean).join(' · ')),
        el('div',{class:'agent-actions'},...actions)),
        ...(listed && accounts.length && !vendor.outdated ? [el('ol',{class:'agent-accounts','aria-label':(vendor.key?'Khóa ':'Tài khoản ')+vendor.label},
          ...accounts.map((account,index)=>accountRow(vendor,account,index,working)))] : [])];
    }));
  }

  async function act(operation,body,node) {
    node.disabled=true;
    const failure=await send(operation,body);
    if (failure===null) return;
    if (failure) { showToast(failure,'error'); node.disabled=false; }
    await load();
  }

  function renderJob() {
    if (form) return;
    const job=data?.job;
    if (!running()) {
      const signature=notice || '';
      if (signature===shownJob && !tools.hidden===Boolean(notice)) return;
      shownJob=signature;
      tools.hidden=!notice;
      tools.replaceChildren(...(notice?[el('p',{role:'status'},notice)]:[]));
      return;
    }
    const minutes=Math.ceil(job.seconds/60);
    const progress={starting:'Đang mở phiên đăng nhập '+job.label+'…',checking:'Đang kiểm tra đăng nhập '+job.label+'…',
      stopping:'Đang hủy…',waiting:'Đang chờ bạn đăng nhập '+job.label+'. Còn '+minutes+' phút.'}[job.phase];
    const signature=job.id+job.phase;
    if (signature===shownJob) { // keeps the code being typed
      const line=tools.querySelector('[data-progress]');
      if (line.textContent!==progress) line.textContent=progress;
      return;
    }
    shownJob=signature;
    const cancel=button('Hủy',()=>act('cancel',{job:job.id},cancel));
    cancel.disabled=job.phase!=='starting' && job.phase!=='waiting';
    const parts=[el('div',{class:'ai-line'},el('p',{role:'status','data-progress':'true'},progress),cancel)];
    if (job.phase==='waiting' && new URL(job.url).protocol==='https:') {
      const copy=button('Sao chép đường dẫn',async()=>{
        try { await navigator.clipboard.writeText(job.url); showToast('Đã sao chép đường dẫn.'); }
        catch { showToast('Trình duyệt chưa cho sao chép. Hãy bấm Mở trang đăng nhập.','error'); }
      });
      parts.push(el('div',{class:'agent-actions'},
        el('a',{class:'btn sm primary',href:job.url,target:'_blank',rel:'noopener noreferrer'},'Mở trang đăng nhập ↗'),copy));
      if (job.code) parts.push(el('p',null,'Nhập mã này trên trang vừa mở. Chỉ nhập khi chính bạn vừa bấm Kết nối.'),
        el('code',{class:'agent-code'},job.code));
      if (job.needs_answer) {
        const input=el('input',{id:'agent-answer',type:'text',maxlength:'4096',required:'true',autocomplete:'off',
          autocapitalize:'none',spellcheck:'false'});
        const submit=el('button',{type:'submit',class:'btn sm primary'},'Tiếp tục');
        const answer=el('form',{class:'field'},
          el('label',{for:'agent-answer'},'Đăng nhập xong, trang hiện một mã. Dán mã vào đây.'),
          el('div',{class:'agent-answer'},input,submit));
        answer.addEventListener('submit',event=>{
          event.preventDefault();
          act('answer',{job:job.id,text:input.value},submit);
        });
        parts.push(answer);
      }
    }
    tools.replaceChildren(...parts);
    tools.hidden=false;
  }

  async function load(fresh=false) {
    const seq=++request;
    clearTimeout(timer);
    if (!$('agent-panel').firstChild) {
      build();
      rows.replaceChildren(skeleton('list','Đang kiểm tra tài khoản…'));
    }
    let wait=0;
    try {
      const next=await apiJson('/api/agents'+(fresh?'?fresh=1':''));
      if (seq!==request) return;
      if (!next) return clear(); // management is off
      data=next;
      if (running()) { watching=data.job.id; notice=null; form=null; wait=1500; }
      else if (watching && data.job && (watching==='new' || data.job.id===watching)) { notice=data.job.message; watching=null; }
      renderRows();
      renderJob();
    } catch(error) {
      if (seq!==request) return;
      if (error instanceof Unauthorized) return showLogin();
      if (!data) rows.replaceChildren(el('div',{class:'agent-row'},text('Chưa kiểm tra được tài khoản. Hệ thống sẽ tự thử lại.')));
      shownRows='';
      wait=5000;
    }
    if (wait) timer=setTimeout(load,wait);
  }
  return {load:fresh=>load(fresh===true),clear};
})();
