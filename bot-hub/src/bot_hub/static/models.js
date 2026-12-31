'use strict';

// Which model does which task of the bots on this machine. Labels go through text nodes.
const BotModels = (() => {
  const names={codex:'Codex',claude:'Claude',agy:'Antigravity',deepseek:'DeepSeek',gemini:'Gemini API'};
  const slots=['Model chính','Dự phòng'];
  let request=0, timer, data=null, drafts={}, busy=false, picker=null;
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const text=value=>el('small',{class:'muted'},value);
  const button=(title,click,kind='')=>{
    const node=el('button',{type:'button',class:'btn sm '+kind},title);
    node.addEventListener('click',click);
    return node;
  };
  const label=ref=>[names[ref.vendor],ref.effort].filter(Boolean).join(' · ');
  const refsOf=task=>drafts[task.id] || task.refs;
  const twice=task=>{ const [first,second]=refsOf(task); return Boolean(second) && same(first,second); };
  const connected=ref=>data.vendors.find(v=>v.id===ref.vendor)?.state==='on';
  const trialOf=(task,ref)=>data.trials.find(t=>t.service===task.id.split('.')[0]
    && t.vendor===ref.vendor && t.model===ref.model && t.effort===ref.effort);

  function clear() {
    request++;
    clearTimeout(timer);
    picker?.close();
    data=null;
    drafts={};
    $('model-panel').hidden=true;
    $('model-panel').replaceChildren();
  }

  function change(task,index,ref) {
    const refs=[...refsOf(task)];
    if (ref) refs[index]=ref;
    else refs.splice(index,1);
    if (same(refs,task.refs)) delete drafts[task.id];
    else drafts[task.id]=refs;
    render();
  }

  const fold=value=>value.normalize('NFD').replace(/\p{M}/gu,'').replace(/đ/gi,'d').toLowerCase();
  const slotOf=(task,index)=>$('model-panel').querySelector('[data-slot="'+task.id+'/'+index+'"]');

  const unsaved=()=>data.tasks.filter(task=>drafts[task.id]);
  function discard(ids) {
    for (const id of ids) delete drafts[id];
    picker?.close();
    render();
  }

  /** Search on top, one button per connected vendor, its models, the effort at the bottom. A choice counts at once. */
  function pick(opened,index) {
    const id=opened.id;
    let vendor=refsOf(opened)[index]?.vendor || '', shown=[], at=0;
    const task=()=>data.tasks.find(t=>t.id===id);
    const value=()=>refsOf(task())[index];
    const search=el('input',{type:'search',class:'model-search',placeholder:'Tìm hoặc nhập ID model…',autocomplete:'off',spellcheck:'false',maxlength:'80',
      role:'combobox','aria-label':'Tìm hoặc nhập ID model','aria-autocomplete':'list','aria-expanded':'true','aria-controls':'model-list'});
    const rail=el('div',{class:'model-rail',role:'toolbar','aria-orientation':'vertical','aria-label':'Hãng'});
    const count=el('p',{class:'model-count',role:'status'});
    const list=el('div',{id:'model-list',class:'model-list',role:'listbox','aria-label':'Danh sách model'});
    const hint=el('p',{class:'model-hint'});
    const effort=el('input',{id:'model-effort',type:'range',min:'0',step:'1'});
    const level=el('output',{for:'model-effort'});
    const effortRow=el('div',{class:'model-effort'},el('label',{for:'model-effort'},'Mức suy luận'),effort,level);
    const pop=el('div',{id:'model-pop',class:'model-pop',popover:'manual',tabindex:'-1',role:'dialog','aria-label':opened.title+' · '+slots[index]},
      search,rail,el('div',{class:'model-models'},count,list,hint),
      el('div',{class:'model-pop-foot'},effortRow,button('Xong',()=>close(true))));

    const blocked=(name,model)=>!task().vendors.includes(name) || Boolean(task().media && !task().media.includes(model)) || Boolean(task().only?.[name] && !task().only[name].includes(model));
    // A choice of a vendor without a list, or one typed by hand, still gets every level.
    const levelsOf=(name,model)=>{
      if (task().media) return [];
      const found=data.vendors.find(v=>v.id===name)?.models.find(m=>m.id===model);
      const efforts=found ? found.efforts : name==='deepseek' || name==='agy' && /-(low|medium|high|xhigh|max)$/.test(model) ? [] : name==='gemini' ? ['low','medium','high'] : ['low','medium','high','xhigh','max'];
      return efforts.length ? ['',...efforts] : [];
    };
    const linked=()=>data.vendors.filter(v=>v.state==='on').map(v=>v.id);
    function entries() {
      const media=task().media;
      const rows=data.vendors.filter(v=>v.state==='on' && (!media || task().vendors.includes(v.id)))
        .flatMap(v=>(media || v.models.map(m=>m.id)).map(model=>({vendor:v.id,model})));
      const ref=value();
      if (ref && !rows.some(row=>row.vendor===ref.vendor && row.model===ref.model)) {
        const first=rows.findIndex(row=>row.vendor===ref.vendor);
        rows.splice(first<0?0:first,0,{vendor:ref.vendor,model:ref.model});
      }
      return rows;
    }
    const chosen=entry=>{ const ref=value(); return entry.empty ? !ref : ref?.vendor===entry.vendor && ref.model===entry.model; };

    function mark() {
      [...list.querySelectorAll('[role=option]')].forEach((row,i)=>{
        row.setAttribute('aria-selected',String(chosen(shown[i])));
        row.toggleAttribute('data-active',i===at);
      });
      if (shown[at]) search.setAttribute('aria-activedescendant','model-option-'+at);
      else search.removeAttribute('aria-activedescendant');
    }
    const reveal=()=>list.querySelector('[data-active]')?.scrollIntoView({block:'nearest'});

    function paint() {
      const all=entries(), vendors=data.vendors.map(v=>v.id).filter(name=>linked().includes(name) || all.some(row=>row.vendor===name));
      if (!vendors.includes(vendor)) vendor='';
      const typed=search.value.trim(), words=fold(typed).split(/\s+/).filter(Boolean), current=words.length?'':vendor;
      const had=rail.contains(document.activeElement);
      rail.replaceChildren(...['',...vendors].map(name=>{
        const node=el('button',{type:'button',class:'model-vendor',value:name,title:name && names[name],'aria-label':name && names[name],
          'aria-pressed':String(name===current),tabindex:name===current?'0':'-1'},name?vendorLogo(name):'Tất cả');
        node.addEventListener('click',()=>{ vendor=name; search.value=''; paint(); list.scrollTop=0; });
        return node;
      }));
      if (had) rail.querySelector('[aria-pressed=true]')?.focus();

      const found=all.filter(row=>{
        const text=fold(row.model+' '+names[row.vendor]);
        return words.length ? words.every(word=>text.includes(word)) : !vendor || row.vendor===vendor;
      });
      const own=/^[A-Za-z0-9._:/-]{1,80}$/.test(typed) ? linked().filter(name=>!blocked(name,typed) && (!vendor || name===vendor)
        && !all.some(row=>row.vendor===name && row.model===typed)).map(name=>({vendor:name,model:typed,typed:true})) : [];
      // Leaving out the primary would turn the fallback into the primary.
      const empty=!words.length && (index || (task().optional && refsOf(task()).length<2)) ? [{empty:true}] : [];
      shown=[...empty,...found,...own];
      at=Math.max(0,shown.findIndex(chosen));
      count.textContent=(words.length?'Kết quả tìm':vendor?names[vendor]:'Tất cả hãng')+' · '+found.length+' model';
      list.replaceChildren(...shown.map((row,i)=>{
        if (row.empty) return el('div',{id:'model-option-'+i,class:'model-option',role:'option'},el('span',{class:'model-name'},index?'Không có dự phòng':'Không dùng model'));
        const off=blocked(row.vendor,row.model);
        const note=off?(task().vendors.includes(row.vendor)?'Không tìm được web':'Chưa hỗ trợ ở tác vụ này'):!linked().includes(row.vendor)?'Chưa kết nối':!vendor || words.length?names[row.vendor]:'';
        return el('div',{id:'model-option-'+i,class:'model-option',role:'option','aria-disabled':off && 'true'},vendorLogo(row.vendor,row.model),
          el('span',{class:'model-name'},row.typed?'Dùng ID “'+row.model+'”':row.model || 'Mặc định của hãng'),note && el('small',null,note));
      }));
      const away=data.vendors.filter(v=>v.state!=='on').map(v=>names[v.id]);
      const unread=data.vendors.filter(v=>v.state==='on' && !v.models.length && (!vendor || vendor===v.id)).map(v=>names[v.id]);
      if (!found.length && !own.length) list.append(el('p',{class:'model-none'},words.length?'Không tìm thấy model phù hợp.'
        :linked().length?'Chưa có model để hiển thị.':'Chưa có hãng nào được kết nối.'));
      hint.textContent=[unread.length && 'Chưa đọc được danh sách của '+unread.join(', ')+'. Bạn có thể nhập ID model ở trên.',
        away.length && 'Chưa kết nối: '+away.join(', ')+'. Kết nối ở mục Tài khoản Agent.'].filter(Boolean).join(' ');
      hint.hidden=!hint.textContent;
      mark();
      paintEffort();
    }

    function paintEffort() {
      const ref=value(), levels=ref ? levelsOf(ref.vendor,ref.model) : [];
      if (ref?.effort && levels.length && !levels.includes(ref.effort)) levels.push(ref.effort);
      effortRow.hidden=levels.length<2;
      effort.max=String(Math.max(1,levels.length-1));
      effort.value=String(Math.max(0,levels.indexOf(ref?.effort)));
      level.textContent=ref?.effort || 'mặc định';
      effort.setAttribute('aria-valuetext',level.textContent);
      effort.levels=levels;
    }

    function choose(entry) {
      if (!entry || (!entry.empty && blocked(entry.vendor,entry.model))) return;
      if (entry.empty) {
        if (value()) change(task(),index,null);
        return close(true);
      }
      const old=value()?.effort, levels=levelsOf(entry.vendor,entry.model);
      if (!chosen(entry)) change(task(),index,{vendor:entry.vendor,model:entry.model,
        effort:old && levels.includes(old) ? old : levels.includes('medium') ? 'medium' : ''});
      if (levels.length<2) return close(true);
      if (entry.typed) { vendor=entry.vendor; search.value=''; paint(); reveal(); }
      else { at=shown.indexOf(entry); mark(); paintEffort(); }
    }

    function place() {
      const slot=slotOf(opened,index);
      if (!slot) return close();
      const box=slot.getBoundingClientRect(), gap=6, edge=8, view=document.documentElement;
      const width=pop.offsetWidth, height=pop.offsetHeight, below=box.bottom+gap;
      const top=below+height<=view.clientHeight-edge ? below : box.top-gap-height>=edge ? box.top-gap-height : view.clientHeight-edge-height;
      pop.style.left=Math.max(edge,Math.min(box.left,view.clientWidth-edge-width))+'px';
      pop.style.top=Math.max(edge,top)+'px';
    }
    const scrolled=event=>{ if (!pop.contains(event.target)) place(); };
    const outside=event=>{ if (!pop.contains(event.target) && !slotOf(opened,index)?.contains(event.target)) close(); };
    function close(back=false) {
      if (picker?.pop!==pop) return;
      picker=null;
      document.removeEventListener('pointerdown',outside,true);
      document.removeEventListener('scroll',scrolled,true);
      removeEventListener('resize',place);
      pop.remove();
      const slot=slotOf(opened,index);
      slot?.setAttribute('aria-expanded','false');
      if (back) slot?.focus({preventScroll:true});
    }

    search.addEventListener('input',()=>{ paint(); if (search.value.trim()) { at=0; mark(); } reveal(); });
    search.addEventListener('keydown',event=>{
      const step={ArrowDown:1,ArrowUp:-1}[event.key];
      if (step && shown.length) {
        event.preventDefault();
        at=(at+step+shown.length)%shown.length;
        mark();
        reveal();
      } else if (event.key==='Enter' && !event.isComposing) {
        event.preventDefault(); // or it would click the slot that gets the focus back
        choose(shown[at]);
      }
    });
    list.addEventListener('click',event=>{
      const row=event.target.closest('[role=option]');
      if (row) choose(shown[[...list.children].indexOf(row)]);
    });
    rail.addEventListener('keydown',event=>{
      const step={ArrowDown:1,ArrowUp:-1}[event.key];
      if (!step) return;
      event.preventDefault();
      const all=[...rail.children];
      all[(all.indexOf(document.activeElement)+step+all.length)%all.length].click();
    });
    effort.addEventListener('input',()=>{
      const ref=value(), next=effort.levels[Number(effort.value)];
      if (!ref || next===undefined || next===ref.effort) return;
      change(task(),index,{...ref,effort:next});
      paintEffort();
    });
    pop.addEventListener('keydown',event=>{
      if (event.key!=='Escape') return;
      event.preventDefault();
      close(true);
    });
    pop.addEventListener('focusout',event=>{ if (event.relatedTarget && !pop.contains(event.relatedTarget)) close(); });

    picker?.close();
    picker={pop,close,slot:id+'/'+index,update:()=>{ paint(); place(); }};
    document.body.append(pop);
    pop.showPopover();
    slotOf(opened,index)?.setAttribute('aria-expanded','true');
    paint();
    const box=slotOf(opened,index).getBoundingClientRect(), short=box.bottom+pop.offsetHeight+14-document.documentElement.clientHeight;
    if (short>0) scrollBy({top:Math.min(short,Math.max(0,box.top-72)),behavior:'instant'});
    place();
    reveal();
    document.addEventListener('pointerdown',outside,true);
    document.addEventListener('scroll',scrolled,true);
    addEventListener('resize',place);
    // On a phone the keyboard would cover the list. It opens when the search is touched.
    (matchMedia('(pointer: coarse)').matches?pop:search).focus({preventScroll:true});
    load(); // an account connected since the page opened
  }

  const post=(operation,body)=>apiJson('/api/models/'+operation,{method:'POST',body:JSON.stringify(body)});
  async function send(operation,body) {
    if (busy) return;
    busy=true;
    render();
    try {
      await post(operation,body);
      if (operation==='save') {
        const saved=Object.keys(body.changes);
        for (const id of saved) delete drafts[id];
        showToast('Đã lưu '+saved.length+' thay đổi. Áp dụng từ lần chạy tiếp theo.');
      } else if (operation==='restore') showToast('Đã quay về lần lưu trước.');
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
      'aria-haspopup':'dialog','aria-expanded':String(picker?.slot===task.id+'/'+index),
      'aria-label':[task.title,slots[index],ref?ref.model+' '+label(ref):'chưa chọn'].join(' · ')},
      el('span',{class:'model-mark','aria-hidden':'true'},ref?vendorLogo(ref.vendor,ref.model):'+'),el('span',{class:'model-face'},face));
    node.disabled=busy || blocked;
    node.addEventListener('click',()=>picker?.slot===task.id+'/'+index ? picker.close(true) : pick(task,index));
    return el('div',{class:'model-field'},text(slots[index]),node);
  }

  function results(task) {
    const lines=refsOf(task).map(ref=>[ref,trialOf(task,ref)]).filter(([,t])=>t).map(([ref,t])=>el('span',
      {class:t.phase==='failed'?'error-text':'muted'},(t.phase==='running'?'Đang thử ':t.phase==='ok'?'✓ ':'✗ ')
        +names[ref.vendor]+' · '+ref.model+(t.phase==='running'?'…':' · '+t.message+' · '+when(t.at*1000))));
    if (drafts[task.id]) lines.unshift(el('span',{class:'ai-pill warn'},'Chưa lưu'));
    if (twice(task)) lines.unshift(el('span',{class:'error-text'},'Model dự phòng trùng model chính.'));
    return el('div',{class:'model-results'},lines);
  }

  /** One place to save, for a single change as well as for many. */
  function saveBar(tasks) {
    const wrong=tasks.some(twice);
    const drop=button(tasks.length>1?'Bỏ tất cả':'Bỏ thay đổi',()=>discard(tasks.map(task=>task.id)));
    const save=button(busy?'Đang lưu…':tasks.length>1?'Lưu '+tasks.length+' thay đổi':'Lưu thay đổi',
      ()=>send('save',{changes:Object.fromEntries(tasks.map(task=>[task.id,refsOf(task)]))}),'primary');
    drop.disabled=busy;
    save.disabled=busy || wrong;
    return el('div',{class:'ai-save card model-save',role:'region','aria-label':'Thay đổi chưa lưu'},
      el('div',{class:'model-save-what'},el('strong',null,tasks.length+' thay đổi chưa lưu'),
        wrong ? el('span',{class:'error-text'},'Model dự phòng trùng model chính.') : text(tasks.map(task=>task.title).join(', '))),
      el('div',{class:'agent-actions'},drop,save));
  }

  function render() {
    if (!data) return;
    const focus=document.activeElement?.dataset?.slot, waiting=unsaved();
    const row=task=>{
      const refs=refsOf(task), draft=Boolean(drafts[task.id]);
      const action=(title,click,kind,off)=>{ const node=button(title,click,kind); node.disabled=busy || Boolean(off); return node; };
      return el('div',{class:'model-row'},
        el('div',{class:'model-about'},el('h3',null,task.title,' ',text(task.bot)),el('p',{class:'muted'},task.note)),
        slot(task,0),task.media ? el('div',{class:'model-field'}) : slot(task,1),
        el('div',{class:'model-foot'},results(task),el('div',{class:'agent-actions'},
          task.media ? null : action('Chạy thử',()=>send('trial',{task:task.id,refs}),'',!refs.length || twice(task) || refs.some(ref=>trialOf(task,ref)?.phase==='running')),
          draft ? action('Bỏ thay đổi',()=>discard([task.id]))
            : action('Quay về lần lưu trước',()=>send('restore',{task:task.id}),'',!task.previous))));
    };
    $('model-panel').replaceChildren(el('section',{class:'card ai-section'},
      el('div',{class:'ai-head'},el('h2',null,'Model cho BOT'),button('Đọc lại danh sách model',()=>load(true))),
      el('div',null,text('Thay đổi áp dụng từ lần chạy tiếp theo. Chạy thử gửi một câu hỏi ngắn tới hãng và tính vào hạn mức hoặc số dư.')),
      ...data.tasks.map(row)),
      ...(waiting.length ? [saveBar(waiting)] : []));
    $('model-panel').hidden=false;
    if (focus) $('model-panel').querySelector('[data-slot="'+focus+'"]')?.focus();
  }

  async function load(fresh=false) {
    const seq=++request;
    clearTimeout(timer);
    if (!data && !$('model-panel').firstChild) {
      $('model-panel').replaceChildren(el('section',{class:'card ai-section'},skeleton('list','Đang tải model…')));
      $('model-panel').hidden=false;
    }
    let wait=0;
    try {
      const next=await apiJson('/api/models'+(fresh?'?fresh=1':''));
      if (seq!==request) return;
      if (!next?.tasks.length) return clear();
      const changed=!same(data,next);
      data=next;
      for (const task of data.tasks) if (same(drafts[task.id],task.refs)) delete drafts[task.id];
      if (changed) { render(); picker?.update(); }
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
