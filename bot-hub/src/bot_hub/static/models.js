'use strict';

// Which model does which task of the bots on this machine. Labels go through text nodes.
const BotModels = (() => {
  const names={codex:'Codex',claude:'Claude',agy:'Antigravity',deepseek:'DeepSeek'};
  const slots=['Model chính','Dự phòng'];
  let request=0, timer, data=null, drafts={}, busy=false, dialog=null;
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const text=value=>el('small',{class:'muted'},value);
  const button=(title,click,kind='')=>{
    const node=el('button',{type:'button',class:'btn sm '+kind},title);
    node.addEventListener('click',click);
    return node;
  };
  const label=ref=>[names[ref.vendor],ref.effort].filter(Boolean).join(' · ');
  const refsOf=task=>drafts[task.id] || task.refs;
  const connected=ref=>data.vendors.find(v=>v.id===ref.vendor)?.state==='on';
  const trialOf=(task,ref)=>data.trials.find(t=>t.service===task.id.split('.')[0]
    && t.vendor===ref.vendor && t.model===ref.model && t.effort===ref.effort);

  function clear() {
    request++;
    clearTimeout(timer);
    dialog?.close();
    data=null;
    drafts={};
    $('model-panel').hidden=true;
    $('model-panel').replaceChildren();
  }

  function change(task,index,ref) {
    const refs=[...refsOf(task)];
    if (ref) refs[index]=ref;
    else refs.splice(index,1);
    if (refs.length===2 && same(refs[0],refs[1])) return 'Model dự phòng trùng model chính.';
    if (same(refs,task.refs)) delete drafts[task.id];
    else drafts[task.id]=refs;
    render();
    return '';
  }

  function pick(task,index) {
    const current=refsOf(task)[index];
    const vendor=el('select',{id:'model-vendor'},task.vendors.map(id=>el('option',{value:id},
      names[id]+(connected({vendor:id})?'':' (chưa kết nối)'))));
    const model=el('select',{id:'model-name'});
    const custom=el('input',{id:'model-custom',type:'text',maxlength:'80',autocomplete:'off',spellcheck:'false'});
    const customField=el('div',{class:'field'},el('label',{for:'model-custom'},'Tên model'),custom);
    const effort=el('select',{id:'model-effort'});
    const note=el('p',{class:'muted'});
    const error=el('p',{class:'error-text',role:'alert'});
    const levels={low:'Thấp (low)',medium:'Vừa (medium)',high:'Cao (high)',xhigh:'Rất cao (xhigh)',max:'Tối đa (max)'};
    const listed=()=>data.vendors.find(v=>v.id===vendor.value)?.models || [];
    function showEfforts(wanted='') {
      const found=listed().find(m=>m.id===model.value);
      const efforts=found ? found.efforts : vendor.value==='deepseek' ? [] : Object.keys(levels);
      effort.replaceChildren(...['',...efforts].map(v=>el('option',{value:v},v ? levels[v] || v : 'Mặc định của model')));
      effort.value=efforts.includes(wanted)?wanted:'';
      effort.disabled=!efforts.length;
      customField.hidden=model.value!=='';
    }
    function showModels(wanted) {
      const ids=listed().map(m=>m.id);
      model.replaceChildren(...ids.map(id=>el('option',{value:id},id)),el('option',{value:''},'Nhập tên khác…'));
      model.value=wanted ? (ids.includes(wanted.model)?wanted.model:'') : ids[0] || '';
      custom.value=wanted && !model.value ? wanted.model : '';
      note.textContent=!connected({vendor:vendor.value}) ? 'Hãng này chưa kết nối. Kết nối ở mục Tài khoản Agent trước khi bot chạy.'
        : ids.length ? '' : 'Chưa đọc được danh sách model. Bạn có thể nhập tên model.';
      showEfforts(wanted?.effort);
    }
    vendor.value=current?.vendor || (index && task.vendors.find(id=>id!==refsOf(task)[0]?.vendor && connected({vendor:id})))
      || task.vendors.find(id=>connected({vendor:id})) || task.vendors[0];
    showModels(current);
    vendor.addEventListener('change',()=>showModels());
    model.addEventListener('change',()=>showEfforts());
    const form=el('form',{class:'modal-form'},
      el('h2',{id:'model-title'},task.title+' · '+slots[index]),
      el('div',{class:'field'},el('label',{for:'model-vendor'},'Hãng'),vendor),
      el('div',{class:'field'},el('label',{for:'model-name'},'Model'),model),
      customField,
      el('div',{class:'field'},el('label',{for:'model-effort'},'Mức suy luận'),effort),
      note,error,
      el('div',{class:'dialog-actions'},
        current && (index || task.optional) && button(index?'Bỏ dự phòng':'Không dùng model',()=>{ change(task,index,null); dialog.close(); }),
        button('Đóng',()=>dialog.close()),
        el('button',{type:'submit',class:'btn sm primary'},'Chọn')));
    form.addEventListener('submit',event=>{
      event.preventDefault();
      const id=model.value || custom.value.trim();
      if (!/^[A-Za-z0-9._:/-]{1,80}$/.test(id)) { error.textContent='Nhập tên model, chỉ gồm chữ, số và . _ : / -'; custom.focus(); return; }
      error.textContent=change(task,index,{vendor:vendor.value,model:id,effort:effort.value});
      if (!error.textContent) dialog.close();
    });
    dialog=el('dialog',{class:'model-dialog','aria-labelledby':'model-title'},form);
    dialog.addEventListener('close',()=>{
      dialog.remove();
      dialog=null;
      $('model-panel').querySelector('[data-slot="'+task.id+'/'+index+'"]')?.focus();
    });
    document.body.append(dialog);
    dialog.showModal();
  }

  async function send(operation,task,refs) {
    if (busy) return;
    busy=true;
    render();
    try {
      await apiJson('/api/models/'+operation,{method:'POST',body:JSON.stringify({task:task.id,...(refs?{refs}:{})})});
      if (operation!=='trial') {
        delete drafts[task.id];
        showToast(operation==='save'?'Đã lưu. Áp dụng từ lần chạy tiếp theo.':'Đã quay về lần lưu trước.');
      }
    } catch(error) {
      if (error instanceof Unauthorized) return showLogin();
      showToast(error.message,'error');
    } finally { busy=false; }
    await load();
  }

  function slot(task,index) {
    const ref=refsOf(task)[index], blocked=index===1 && !refsOf(task).length;
    const face=ref ? [el('strong',null,ref.model || 'Mặc định của hãng'),text(label(ref)+(connected(ref)?'':' · Chưa kết nối'))]
      : [el('strong',null,index?'Không có dự phòng':'Chưa chọn model'),text(blocked?'Chọn model chính trước':'Bấm để chọn')];
    const node=el('button',{type:'button',class:'btn model-slot','data-slot':task.id+'/'+index,
      'aria-label':[task.title,slots[index],ref?ref.model+' '+label(ref):'chưa chọn'].join(' · ')},
      el('span',{class:'model-mark','aria-hidden':'true'},ref?names[ref.vendor][0]:'+'),el('span',{class:'model-face'},face));
    node.disabled=busy || blocked;
    node.addEventListener('click',()=>pick(task,index));
    return el('div',{class:'model-field'},text(slots[index]),node);
  }

  function results(task) {
    const lines=refsOf(task).map(ref=>[ref,trialOf(task,ref)]).filter(([,t])=>t).map(([ref,t])=>el('span',
      {class:t.phase==='failed'?'error-text':'muted'},(t.phase==='running'?'Đang thử ':t.phase==='ok'?'✓ ':'✗ ')
        +names[ref.vendor]+' · '+ref.model+(t.phase==='running'?'…':' · '+t.message+' · '+when(t.at*1000))));
    if (drafts[task.id]) lines.unshift(el('span',{class:'ai-pill warn'},'Chưa lưu'));
    return el('div',{class:'model-results'},lines);
  }

  function render() {
    if (!data) return;
    const focus=document.activeElement?.dataset?.slot;
    const row=task=>{
      const refs=refsOf(task), draft=Boolean(drafts[task.id]);
      const action=(title,click,kind,off)=>{ const node=button(title,click,kind); node.disabled=busy || Boolean(off); return node; };
      return el('div',{class:'model-row'},
        el('div',{class:'model-about'},el('h3',null,task.title,' ',text(task.bot)),el('p',{class:'muted'},task.note)),
        slot(task,0),slot(task,1),
        el('div',{class:'model-foot'},results(task),el('div',{class:'agent-actions'},
          action('Chạy thử',()=>send('trial',task,refs),'',!refs.length || refs.some(ref=>trialOf(task,ref)?.phase==='running')),
          draft ? action('Bỏ thay đổi',()=>{ delete drafts[task.id]; render(); })
            : action('Quay về lần lưu trước',()=>send('restore',task),'',!task.previous),
          draft && action('Lưu',()=>send('save',task,refs),'primary'))));
    };
    $('model-panel').replaceChildren(el('section',{class:'card ai-section'},
      el('div',{class:'ai-head'},el('h2',null,'Model cho BOT'),button('Đọc lại danh sách model',()=>load(true))),
      el('div',null,text('Thay đổi áp dụng từ lần chạy tiếp theo. Chạy thử gửi một câu hỏi ngắn tới hãng và tính vào hạn mức hoặc số dư.')),
      ...data.tasks.map(row)));
    $('model-panel').hidden=false;
    if (focus) $('model-panel').querySelector('[data-slot="'+focus+'"]')?.focus();
  }

  async function load(fresh=false) {
    const seq=++request;
    clearTimeout(timer);
    let wait=0;
    try {
      const next=await apiJson('/api/models'+(fresh?'?fresh=1':''));
      if (seq!==request) return;
      if (!next?.tasks.length) return clear();
      data=next;
      render();
      if (data.trials.some(t=>t.phase==='running')) wait=2000;
    } catch(error) {
      if (seq!==request) return;
      if (error instanceof Unauthorized) return showLogin();
      if (error.status===404) return clear(); // management is off
      wait=5000;
    }
    if (wait) timer=setTimeout(load,wait);
  }
  return {load:fresh=>load(fresh===true),clear};
})();
