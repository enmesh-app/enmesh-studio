'use strict';

function createFitReview(request, prepare) {
  const el=id=>document.getElementById('fit'+id);
  const dialog=el('Dialog'), form=el('Form'), output=el('Report');
  let first, other, version=0;
  const label=r=>(r.manual?.variant || r.manual?.name || r.original_name || 'Revision')+' · '+r.id.slice(0,8);
  const selected=()=>other?.revisions.find(r=>r.id===el('Revision').value);
  function invalidate(){
    version++;
    output.replaceChildren();
    el('View').replaceChildren();
    el('Prepare').disabled=true;
  }
  form.oninput=invalidate;
  dialog.onclose=invalidate;
  el('Close').onclick=()=>dialog.close();
  el('Project').onchange=async()=>{
    invalidate();
    other=null;
    el('Revision').replaceChildren();
    el('Controls').hidden=el('Second').hidden=true;
    el('First').checked=true;
    const id=el('Project').value;
    if(!id) return;
    try{
      const project=await request('/api/projects/'+id);
      if(!dialog.open || id!==el('Project').value) return;
      invalidate();
      other=project;
      el('Revision').replaceChildren(...project.revisions.slice().reverse().map(r=>new Option(label(r),r.id)));
      el('Controls').hidden=el('Second').hidden=false;
      align();
    }catch(e){output.textContent=e.message;}
  };
  function align(){
    invalidate();
    const a=first.revision.measurements,b=selected()?.measurements;
    if(!a?.bbox_min_mm || !b?.bbox_min_mm){output.textContent='Rebuild both parts to align them.';return;}
    for(const [i,axis] of ['X','Y','Z'].entries()){
      const offset=i===2?a.bbox_max_mm[i]-b.bbox_min_mm[i]+Number(el('Gap').value):
        (a.bbox_min_mm[i]+a.bbox_max_mm[i]-b.bbox_min_mm[i]-b.bbox_max_mm[i])/2;
      el(axis).value=Number(offset.toFixed(5));
    }
  }
  el('Revision').onchange=align;
  el('Align').onclick=align;
  el('Prepare').onclick=()=>{
    const part=el('First').checked?first:{project:other,revision:selected()};
    dialog.close();
    prepare(part.project,part.revision.id);
  };
  function show(text){
    const p=document.createElement('p');
    p.textContent=text;output.append(p);
  }
  function draw(parts){
    const ctx=el('Plot').getContext('2d');
    ctx.clearRect(0,0,640,230);
    ctx.font='14px system-ui';
    for(const [n,j] of [1,2].entries()){
      const low=[0,j].map(i=>Math.min(...parts.map(p=>p.min[i])));
      const high=[0,j].map(i=>Math.max(...parts.map(p=>p.max[i])));
      const scale=Math.min(280/(high[0]-low[0]),170/(high[1]-low[1]));
      ctx.fillStyle='#cbd5e1';ctx.fillText(n?'Front · XZ':'Top · XY',20+320*n,20);
      for(const [index,p] of parts.entries()){
        const color=index?'#ffae65':'#38bdf8';
        ctx.strokeStyle=color;ctx.fillStyle=color+'33';ctx.lineWidth=2;
        const rect=[20+320*n+(p.min[0]-low[0])*scale,210-(p.max[j]-low[1])*scale,
          (p.max[0]-p.min[0])*scale,(p.max[j]-p.min[j])*scale];
        ctx.fillRect(...rect);ctx.strokeRect(...rect);
      }
    }
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    invalidate();
    const epoch=version;
    const number=id=>el(id).valueAsNumber;
    const parts=[{project:first.project.id,revision:first.revision.id,position:[0,0,0]}];
    if(el('Project').value){
      if(!selected()){show('Choose a second revision first.');return;}
      parts.push({project:other.id,revision:selected().id,position:['X','Y','Z'].map(number)});
    }
    const input={parts,bed:['Width','Depth','Height'].map(number),printer:el('Printer').value,
      material:el('Material').value,nozzle:number('Nozzle'),clearance:number('Gap')};
    output.textContent='Sampling the saved meshes…';
    try{
      const report=await request('/api/readiness',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input)});
      if(epoch!==version)return;
      output.replaceChildren();
      for(const [i,p] of report.parts.entries()){
        show((i?'Orange · ':'Blue · ')+p.name+' · '+(p.variant||p.revision.slice(0,8))+
          ' · Thinnest sample '+(p.wall===null?'unknown':p.wall+' mm'));
        p.issues.forEach(show);
      }
      if(report.pair)show(report.pair.finding+' Bound separation '+report.pair.clearance+
        ' mm. X, Y, Z gaps in mm (negative means overlap) · '+report.pair.gaps.join(', '));
      show('Samples can miss thin walls. Bounds include cavities. Inspect the slice for support and wall paths. Test the fit in '+report.limits.material+'.');
      el('View').append(plot);draw(report.parts);
      el('Prepare').disabled=false;
    }catch(e){if(epoch===version)output.textContent=e.message;}
  };
  const plot=el('Plot');
  return async(project,revision,printer)=>{
    first={project,revision};
    other=null;
    el('Part').textContent=label(revision);
    el('Printer').value=printer||'';
    el('First').checked=true;
    el('Controls').hidden=el('Second').hidden=true;
    el('Project').replaceChildren(new Option('Single part',''));
    invalidate();
    dialog.showModal();
    try{
      const list=await request('/api/projects');
      if(dialog.open && first.revision===revision)
        for(const item of list)if(item.revision_count) el('Project').add(new Option(item.preview+' · '+item.id.slice(0,8),item.id));
    }catch(e){output.textContent=e.message;}
  };
}

// Keep the report in Studio until the maker selects a destination in Hub.
// Bind each request to one tab. A second send cancels the earlier one.
let cancelReviewSend;
function sendReview(configuredOrigin, job, decision, request, note) {
  const origin = new URL(configuredOrigin).origin;
  cancelReviewSend?.();
  const id = crypto.randomUUID();
  const hub = window.open(origin + '/?tab=model-sets#studio-review=' + id, '_blank');
  if (!hub) {
    note.textContent = 'Allow Hub to open a tab or export the review file.';
    return;
  }
  let active = true;
  const timer = setTimeout(() => {
    cancel();
    note.textContent = 'Review request expired. Send it again or export the file.';
  }, 5 * 60 * 1000);
  function cancel() {
    active = false;
    clearTimeout(timer);
    window.removeEventListener('message', receive);
    if (cancelReviewSend === cancel) cancelReviewSend = undefined;
  }
  async function receive(event) {
    if (event.source !== hub || event.origin !== origin || event.data?.id !== id ||
        event.data.type !== 'enmesh.review.request.v1') return;
    window.removeEventListener('message', receive);
    try {
      const offer = await request('/api/review-export', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({job, decision, handoff:true})});
      if (!active || hub.closed) return;
      hub.postMessage({type:'enmesh.review.offer.v1', id, offer}, origin);
      note.textContent = 'Review sent for comparison. Accept or decline in Hub.';
    } catch (error) {
      if (!active) return;
      if (!hub.closed) hub.postMessage({type:'enmesh.review.failed.v1', id}, origin);
      note.textContent = error.message;
    } finally {
      cancel();
    }
  }
  cancelReviewSend = cancel;
  window.addEventListener('message', receive);
  note.textContent = 'Choose a build and part in Hub within five minutes. Only review details will be sent.';
}

function reviewDownload(actions,job,request,origin) {
  const result=document.createElement('select');
  result.setAttribute('aria-label','Slice review outcome');
  result.add(new Option('Choose an outcome',''));
  result.add(new Option('Reviewed','reviewed'));
  result.add(new Option('Needs changes','revise'));
  const button=document.createElement('button'), note=document.createElement('span');
  button.className='secondary';button.textContent='Export review for Hub';button.disabled=true;
  const send = document.createElement('button');
  send.textContent = 'Send review to Hub';
  send.type = 'button';
  send.className = 'secondary';
  note.className = 'hint';
  note.setAttribute('role','status');
  send.disabled = true;
  send.onclick = () => sendReview(origin, job.id, result.value, request, note);
  result.onchange = () => {
    cancelReviewSend?.();
    note.textContent = '';
    button.disabled = send.disabled = !result.value;
  };
  button.onclick=async()=>{
    button.disabled=result.disabled=true;
    try{
      const record=await request('/api/review-export',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({job:job.id,decision:result.value})});
      const url=URL.createObjectURL(new Blob([JSON.stringify(record)],{type:'application/json'}));
      const a=document.createElement('a');a.href=url;a.download='studio-'+record.revision.slice(0,8)+'.json';a.click();
      setTimeout(()=>URL.revokeObjectURL(url),60000);
      note.textContent='Open the named build in Hub and import this file under Studio reviews.';
    }catch(error){note.textContent=error.message;}
    finally{button.disabled=result.disabled=false;}
  };
  actions.append(result);
  if (origin) {
    const destination = document.createElement('span');
    destination.className = 'hint';
    destination.textContent = 'Choose a build at ' + origin + '. Only review details can transfer.';
    actions.append(send, destination);
  }
  actions.append(button, note);
}
