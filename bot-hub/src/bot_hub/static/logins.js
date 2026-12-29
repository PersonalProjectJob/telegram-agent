'use strict';

// Nexora sign-in of the Community personas. In a dialog, because the tab behind it redraws itself while one types.
const PersonaLogins = (() => {
  const sessions={ready:['Phiên có sẵn','ok'],expired:['Phiên hết hạn','error'],missing:['Chưa có phiên','warn']};
  const passwords={none:'Chưa lưu mật khẩu',saved:'Bot tự đăng nhập lại khi hết hạn',rejected:'Mật khẩu đã lưu bị từ chối, hãy nhập lại'};
  let dialog, rows, error, submit, admin, timer, request=0, needsPassword=false, fields={};

  function button(title,click,kind='') {
    const node=el('button',{type:'button',class:'btn sm '+kind},title);
    node.addEventListener('click',click);
    return node;
  }

  function build() {
    rows=el('div',{class:'login-list'});
    error=el('p',{class:'error-text',role:'alert'});
    admin=el('input',{id:'login-admin',type:'password',autocomplete:'current-password'});
    submit=el('button',{type:'submit',class:'btn primary'},'Đăng nhập');
    const form=el('form',{class:'modal-form'},
      el('h2',{id:'login-title'},'Đăng nhập Nexora cho persona'),
      el('p',{class:'muted'},'Nhập mật khẩu Nexora cho tài khoản cần đăng nhập, bỏ trống tài khoản khác. Bot mở trang Nexora, đăng nhập rồi kiểm tra đúng persona. Đăng nhập không đăng bài.'),
      el('p',{class:'muted'},'Khi thành công, mật khẩu được lưu trên máy chủ để bot tự đăng nhập lại. File không mã hóa, chỉ user chạy bot đọc được.'),
      rows,
      el('div',{class:'field','data-admin':'true'},el('label',{for:'login-admin'},'Mật khẩu quản trị Bot Hub'),admin),
      error,
      el('div',{class:'dialog-actions'},button('Đóng',()=>dialog.close()),submit));
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      const accounts=Object.fromEntries(Object.entries(fields).filter(([,f])=>f.input.value).map(([dna,f])=>[dna,f.input.value]));
      if (!Object.keys(accounts).length) { error.textContent='Hãy nhập mật khẩu cho ít nhất một tài khoản.'; return; }
      submit.disabled=true;
      if (await send('connect',{accounts})) for (const dna of Object.keys(accounts)) fields[dna].input.value='';
      submit.disabled=false;
    });
    dialog=el('dialog',{class:'login-dialog','aria-labelledby':'login-title'},form);
    dialog.addEventListener('close',()=>{
      request++;
      clearTimeout(timer);
      dialog.remove();
      dialog=null;
      fields={};
      if (state.tab==='personas') loadPersonasTab();
    });
    document.body.append(dialog);
  }

  async function send(operation,body) {
    error.textContent='';
    if (needsPassword && !admin.value) { error.textContent='Cần nhập mật khẩu quản trị Bot Hub.'; admin.focus(); return false; }
    try {
      await apiJson('/api/community/login/'+operation,{method:'POST',
        body:JSON.stringify({...body,...(needsPassword?{password:admin.value}:{})})});
      await refresh();
      return true;
    } catch(failure) {
      if (!dialog) return false;
      if (failure instanceof Unauthorized) { dialog.close(); showLogin(); return false; }
      error.textContent=failure.status?failure.message:'Chưa gửi được yêu cầu. Hãy thử lại.';
      return false;
    }
  }

  function row(account) {
    const id='login-'+account.dna;
    const field={input:el('input',{id,type:'password',autocomplete:'off',maxlength:'256',placeholder:'Mật khẩu Nexora'}),
      pill:el('span',{class:'badge'}),note:el('small',{class:'muted',role:'status'}),
      forget:button('Xóa mật khẩu',()=>send('forget',{dna:account.dna}))};
    field.forget.setAttribute('aria-label','Xóa mật khẩu đã lưu của '+account.name);
    fields[account.dna]=field;
    return el('div',{class:'login-row'},
      el('div',{class:'login-who'},el('label',{for:id},account.dna+' · '+account.name),el('small',{class:'muted'},account.email||'')),
      field.pill,
      el('div',{class:'login-entry'},field.input,field.forget),
      field.note);
  }

  function show(account) {
    const field=fields[account.dna], phase=account.job?.phase, busy=phase==='queued' || phase==='running';
    const [label,tone]=phase==='queued'?['Đang chờ','']:phase==='running'?['Đang đăng nhập','warn']:sessions[account.session];
    field.pill.textContent=label;
    field.pill.className='badge '+tone;
    const note=(phase==='failed'?account.job.message+' ':'')+passwords[account.password];
    if (field.note.textContent!==note) field.note.textContent=note;
    field.note.className=phase==='failed' || account.password==='rejected'?'error-text':'muted';
    field.input.disabled=busy;
    field.forget.hidden=busy || account.password==='none';
  }

  async function refresh() {
    const seq=++request;
    clearTimeout(timer);
    let wait=0;
    try {
      const data=await apiJson('/api/community/login');
      if (seq!==request || !dialog) return;
      needsPassword=data.password;
      dialog.querySelector('[data-admin]').hidden=!needsPassword;
      if (!Object.keys(fields).length) rows.replaceChildren(...data.accounts.map(row));
      for (const account of data.accounts) if (fields[account.dna]) show(account);
      if (data.running) wait=1500;
    } catch(failure) {
      if (seq!==request || !dialog) return;
      if (failure instanceof Unauthorized) { dialog.close(); return showLogin(); }
      if (!Object.keys(fields).length) error.textContent=failure.message || 'Chưa tải được danh sách tài khoản.';
      wait=5000;
    }
    if (wait) timer=setTimeout(refresh,wait);
  }

  function open() {
    if (dialog) return;
    build();
    dialog.showModal();
    refresh();
  }
  return {open,close:()=>dialog?.close()};
})();
