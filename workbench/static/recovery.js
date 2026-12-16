// Only the signed-in maker gets the workspace-specific encryption key.
// Each tab starts a separate draft. A restored draft uses compare-and-swap.
function createSketchRecovery(request, context, restore, detach) {
  const el = id => document.getElementById('recovery'+id);
  const dialog = el('Dialog'), open = el('Open'), list = el('List'), warning = el('Warning');
  const feedback = document.getElementById('cadDraftTime');
  const encoder = new TextEncoder();
  let key, prefix, marker, generation, active, signedOut = false, oidc;
  let writes = Promise.resolve(), pending = 0;
  const time = stamp => new Date(stamp).toLocaleString();
  const unavailable = 'Draft storage unavailable. Save a revision before leaving.';
  const changed = 'This draft changed in another tab. Reopen the list to review it.';

  function keys() {
    return Object.keys(localStorage).filter(id=>id.startsWith(prefix));
  }
  function notice(error='') {
    let count = 0;
    try { if (key) count = keys().length; }
    catch { error=unavailable; }
    open.textContent = 'Sketch drafts · '+count;
    open.hidden = !count;
    warning.textContent = error;
    el('Notice').hidden = !count && !error;
  }
  function feedbackFor(entry, message, failed=false) {
    if (active!==entry) return;
    feedback.textContent = message;
    feedback.classList.toggle('failed', failed);
  }
  const keyBytes = hex => Uint8Array.from(hex.match(/../g), pair=>parseInt(pair,16));
  const namespace = async bytes => {
    const hash = await crypto.subtle.digest('SHA-256', bytes);
    return 'studio.sketch.v1.'+Array.from(new Uint8Array(hash), n=>n.toString(16).padStart(2,'0')).join('');
  };
  async function initialize(session) {
    oidc=session.oidc;
    try {
      if (!/^[a-f0-9]{64}$/.test(session.sketch_key) || !navigator.locks) throw new Error();
      const bytes=keyBytes(session.sketch_key);
      key=await crypto.subtle.importKey('raw', bytes, 'AES-GCM', false, ['encrypt','decrypt']);
      marker=await namespace(bytes);
      prefix=marker+'.';
      generation=localStorage.getItem(marker);
      notice();
    } catch {
      key=null;
      notice(unavailable);
    }
  }
  async function verify() {
    if (!key || !oidc) return;
    const session=await request('/api/session');
    if (session.role!=='maker' || !session.sketch_key || marker!==await namespace(keyBytes(session.sketch_key))) {
      throw new Error('Your account changed. Sign in as the original maker and reload.');
    }
  }
  async function encrypt(bytes) {
    const iv=crypto.getRandomValues(new Uint8Array(12));
    const data=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},key,bytes));
    const payload=new Uint8Array(iv.length+data.length);
    payload.set(iv);
    payload.set(data,iv.length);
    return btoa(String.fromCharCode(...payload));
  }
  async function read(id) {
    const raw=localStorage.getItem(id);
    try {
      const bytes=Uint8Array.from(atob(raw), c=>c.charCodeAt(0));
      const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},key,bytes.slice(12));
      return {...JSON.parse(new TextDecoder().decode(plain)),id,raw};
    } catch {
      return {id,raw,invalid:true};
    }
  }
  function locked(action) {
    return navigator.locks.request(marker, ()=>{
      if (signedOut || localStorage.getItem(marker)!==generation) throw new Error('Sign in again and reload.');
      return action();
    });
  }
  function begin(record) {
    active={id:record?.id || prefix+sketchRequestId(),raw:record?.raw ?? null};
    feedbackFor(active, key ? (record ? 'Draft saved · '+time(record.saved) : '') : unavailable, !key);
  }
  function saveDraft(design) {
    if (!key || !active || signedOut) return;
    const entry=active;
    const bytes=encoder.encode(JSON.stringify({...context(),design,saved:Date.now()}));
    entry.latest=bytes;
    pending++;
    feedbackFor(entry,'Saving draft…');
    writes=writes.then(async()=>{
      if (bytes.length>32768) throw new Error();
      const raw=await encrypt(bytes);
      await locked(()=>{
        if (localStorage.getItem(entry.id)!==entry.raw) {
          entry.id=prefix+sketchRequestId();
          entry.forked=true;
        }
        localStorage.setItem(entry.id, raw);
        entry.raw=raw;
      });
      if (entry.latest===bytes) {
        feedbackFor(entry,(entry.forked?'Separate draft saved':'Draft saved')+' · '+time(Date.now()));
      }
      notice();
    }).catch(()=>{
      const error='Draft not saved. Check browser storage or save a revision before leaving.';
      feedbackFor(entry,error,true);
      notice(error);
    }).finally(()=>pending--);
  }
  async function remove(entry) {
    await locked(()=>{
      if (localStorage.getItem(entry.id)!==entry.raw) throw new Error(changed);
      localStorage.removeItem(entry.id);
    });
    notice();
  }
  async function saved() {
    const entry=active;
    active=null;
    await writes;
    if (!entry?.raw) return;
    try { await remove(entry); }
    catch { notice('Revision saved. Check the remaining draft before discarding it.'); }
  }
  async function signOut() {
    signedOut=true;
    if (!key) return !oidc;
    try {
      await navigator.locks.request(marker,()=>{
        for (const id of keys()) localStorage.removeItem(id);
        localStorage.setItem(marker,sketchRequestId());
      });
      return true;
    } catch { return false; }
  }
  window.addEventListener('storage', event=>{
    if (!key || signedOut) return;
    if (event.key===marker) {
      signedOut=true;
      window.location.reload();
    } else if (event.key?.startsWith(prefix)) {
      notice();
      if (dialog.open) el('Status').textContent=changed;
    }
  });
  window.addEventListener('beforeunload', event=>{
    if (pending && !signedOut) { event.preventDefault(); event.returnValue=true; }
  });

  function add(container, tag, text, className='') {
    const node=document.createElement(tag);
    node.textContent=text;
    node.className=className;
    container.append(node);
    return node;
  }
  function summary(design) {
    const rows=new Map();
    if (!design) return rows;
    rows.set('Name',design.name);
    if (design.variant) rows.set('Variant',design.variant);
    if (design.template) {
      rows.set('Template',design.template);
      rows.set('Features',design.features.length);
    }
    for (const [name,value] of Object.entries(design.variables)) rows.set('Input · '+name,value);
    // A linked template has a fixed feature list. Only its inputs can change.
    if (design.template) return rows;
    design.features.forEach((feature,i)=>{
      const {operation,shape,plane,enabled,...values}=feature;
      const label='Feature '+(i+1);
      rows.set(label,[operation,shape,plane,enabled?'':'off'].join(' ').trim());
      for (const [name,value] of Object.entries(values)) {
        rows.set(label+' · '+name,typeof value==='object'?JSON.stringify(value):value);
      }
    });
    return rows;
  }
  function compare(panel, record, latest) {
    panel.replaceChildren();
    const left=summary(latest?.manual), right=summary(record.design);
    if (!left.size) add(panel,'p',latest?'The saved part has no editable sketch.':'No saved revision yet.');
    const table=add(panel,'table','');
    const head=table.createTHead().insertRow();
    const headers=left.size ? ['Sketch','Latest save','Draft'] : ['Sketch','Draft'];
    for (const name of headers) add(head,'th',name);
    const body=table.createTBody();
    for (const name of new Set([...left.keys(),...right.keys()])) {
      if (left.get(name)===right.get(name)) continue;
      const row=body.insertRow();
      row.insertCell().textContent=name;
      if (left.size) row.insertCell().textContent=left.get(name)??'—';
      row.insertCell().textContent=right.get(name)??'—';
    }
    if (!body.rows.length) table.replaceWith('No input or operation changes.');
  }
  function card(record) {
    const item=add(list,'article','');
    const title=record.invalid?'Unreadable draft':record.design.name || 'Untitled sketch';
    add(item,'h3',title);
    if (!record.invalid) {
      const parent=record.parent?'Revision '+record.revision+' · '+record.parent.slice(0,8):'Before first build';
      add(item,'p',parent+' · '+time(record.saved));
    }
    const panel=add(item,'div','','comparison');
    const caution=add(item,'p','','caution');
    caution.hidden=true;
    const actions=add(item,'div','','recovery-actions');
    const apply=add(actions,'button','Restore','restore');
    const inspect=add(actions,'button','Compare');
    const discard=add(actions,'button','Discard');
    apply.hidden=inspect.hidden=Boolean(record.invalid);
    let confirmedHead;
    async function review(comparing) {
      apply.disabled=inspect.disabled=discard.disabled=true;
      el('Status').textContent='';
      try {
        await verify();
        const project=record.project ? await request('/api/projects/'+encodeURIComponent(record.project)) : null;
        if (!dialog.open || !item.isConnected) return;
        if (localStorage.getItem(record.id)!==record.raw) throw new Error(changed);
        const latest=project?.revisions.at(-1);
        if (record.parent && !project?.revisions.some(r=>r.id===record.parent)) {
          throw new Error('The parent revision is unavailable. Keep the draft and check the project.');
        }
        const newer=latest && latest.id!==record.parent;
        if (comparing || (newer && confirmedHead!==latest.id)) {
          compare(panel,record,latest);
          if (newer) {
            const next=record.parent?'Saving will add a revision based on the older sketch.':'Restore as a separate design.';
            caution.hidden=false;
            caution.textContent='Revision '+project.revisions.length+' is newer. '+next;
            confirmedHead=latest.id;
            apply.textContent=record.parent?'Restore older draft':'Restore separately';
          }
          return;
        }
        restore(record,newer && !record.parent ? null : project);
        dialog.close();
      } catch (error) {
        el('Status').textContent=error.message;
      } finally {
        apply.disabled=inspect.disabled=discard.disabled=false;
      }
    }
    apply.onclick=()=>review(false);
    inspect.onclick=()=>review(true);
    discard.onclick=async()=>{
      if (!window.confirm('Discard this browser draft? Saved revisions stay unchanged.')) return;
      try {
        await remove(record);
        detach(record.id);
        item.remove();
        if (!list.childElementCount) dialog.close();
      } catch (error) { el('Status').textContent=error.message; }
    };
  }
  open.onclick=async()=>{
    open.disabled=true;
    try {
      await verify();
      await writes;
      const records=await Promise.all(keys().map(read));
      list.replaceChildren();
      el('Status').textContent='';
      records.sort((a,b)=>(b.saved||0)-(a.saved||0)).forEach(card);
      if (records.length) dialog.showModal();
      else notice();
    } catch (error) { notice(error.message || unavailable); }
    finally { open.disabled=false; }
  };
  el('Close').onclick=()=>dialog.close();
  dialog.onclose=()=>list.replaceChildren();
  return {
    initialize, verify, begin, changed:saveDraft, saved, signOut,
    detach(id) {
      if (id && active?.id!==id) return false;
      active=null;
      return true;
    }
  };
}
