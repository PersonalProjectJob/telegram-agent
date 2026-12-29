'use strict';

// Sign-in of the Agent CLIs on the Hub's own machine. Works without Listener. Labels go through text nodes.
const BotAgents = (() => {
  const states = {on:['Đã kết nối','good'], off:['Chưa kết nối',''], missing:['Chưa cài trên máy chủ','warn'],
    unknown:['Chưa rõ trạng thái','warn'], invalid:['Khóa bị từ chối','bad']};
  let request=0, timer, data=null, form=null, shownRows='', shownJob='', watching=null, notice=null;
  let rows, tools;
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
      el('div',null,text('Codex, Claude và agy đăng nhập bằng gói thuê bao. DeepSeek dùng khóa API, trả tiền theo lượng dùng. Mỗi hãng một tài khoản.')),
      rows,tools));
    $('agent-panel').hidden=false;
  }

  function closeForm() {
    form=null;
    shownJob='';
    renderJob();
  }

  function openForm(action,vendor) {
    form={action,vendor};
    const connect=action==='connect';
    const password=el('input',{id:'agent-password',type:'password',autocomplete:'current-password',required:'true'});
    const key=connect && vendor.key && el('input',{id:'agent-key',type:'password',autocomplete:'off',maxlength:'210',required:'true'});
    const error=el('p',{class:'error-text',role:'alert'});
    const submit=el('button',{type:'submit',class:'btn '+(connect?'primary':'danger')},connect?'Kết nối':'Gỡ tài khoản');
    const node=el('form',{class:'modal-form','aria-label':(connect?'Kết nối ':'Gỡ ')+vendor.label},
      el('strong',null,(connect?'Kết nối ':'Gỡ ')+vendor.label),
      el('p',null,vendor.key
        ? (connect?'Khóa được kiểm tra với DeepSeek trước khi lưu trên máy chủ. Khóa đang dùng giữ nguyên nếu khóa mới bị từ chối.'
          :'Xóa khóa khỏi máy chủ. Khóa vẫn còn hiệu lực tại DeepSeek cho tới khi bạn xóa ở đó.')
        : connect
        ? (vendor.state==='on'?'Đăng nhập mới sẽ thay tài khoản đang dùng khi hoàn tất. ':'')+'Áp dụng cho lần chạy tiếp theo của '+vendor.used_by+'.'
        : 'Xóa đăng nhập khỏi máy chủ. '+vendor.used_by+' sẽ không gọi được hãng này cho tới khi kết nối lại.'),
      !vendor.key && data.managed.length>0 && el('p',null,'Listener đang quản lý phân bổ model. Khi đổi tài khoản, hãy đối chiếu lại tài khoản tại Listener trước khi chạy bot.'),
      key && el('div',{class:'field'},el('label',{for:'agent-key'},'Khóa API DeepSeek'),key,
        el('a',{href:'https://platform.deepseek.com/api_keys',target:'_blank',rel:'noopener noreferrer'},'Tạo khóa tại DeepSeek ↗')),
      data.password && el('div',{class:'field'},el('label',{for:'agent-password'},'Mật khẩu quản trị'),password),
      error,el('div',{class:'ai-line'},submit,button('Đóng',closeForm)));
    node.addEventListener('submit',async event=>{
      event.preventDefault();
      submit.disabled=true;
      error.textContent='';
      notice=null;
      const body={vendor:vendor.id,...(data.password?{password:password.value}:{}),...(key?{key:key.value}:{})};
      password.value='';
      const failure=await send(action,body);
      if (failure===null) return;
      submit.disabled=false;
      if (failure) { error.textContent=failure; (data.password?password:key || submit).focus(); return; }
      if (connect && !vendor.key) watching='new'; // it may end before the first reading
      else showToast((connect?'Đã kết nối ':'Đã gỡ ')+vendor.label+'.');
      form=null;
      shownJob='';
      await load();
    });
    tools.replaceChildren(node);
    tools.hidden=false;
    (key || (data.password?password:submit)).focus();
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

  function renderRows() {
    const working=running();
    const signature=JSON.stringify([data.vendors,working && data.job.vendor]);
    if (signature===shownRows) return;
    shownRows=signature;
    rows.replaceChildren(...data.vendors.map(vendor=>{
      const [label,tone]=states[vendor.state];
      const busy=working && data.job.vendor===vendor.id;
      const actions=vendor.state==='missing' || vendor.outdated || busy ? [] : [
        button(vendor.state==='on'?'Kết nối lại':'Kết nối',()=>openForm('connect',vendor),vendor.state==='on'?'':'primary'),
        (vendor.state==='on' || vendor.state==='invalid') && button('Gỡ',()=>openForm('logout',vendor))];
      for (const node of actions) if (node) {
        node.disabled=working;
        node.setAttribute('aria-label',node.textContent+' '+vendor.label);
      }
      return el('div',{class:'agent-row'},
        el('div',{class:'agent-who'},vendorLogo(vendor.id),el('div',{class:'ai-block'},el('strong',null,vendor.label),text(vendor.used_by?'Dùng cho '+vendor.used_by:'Chưa có bot nào dùng'))),
        el('span',{class:'ai-pill '+(busy?'warn':tone)},busy?'Đang kết nối':label),
        text([vendor.account,vendor.method,vendor.outdated && 'CLI bản cũ, chưa đăng nhập được từ Bot Hub'].filter(Boolean).join(' · ')),
        el('div',{class:'agent-actions'},...actions));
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
      rows.replaceChildren(el('div',{class:'agent-row'},text('Đang kiểm tra tài khoản…')));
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
