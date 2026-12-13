'use strict';

function createManualEditor(svg, save) {
  const el = id => document.getElementById('cad' + id);
  const dialog = el(''), sketch = el('Sketch'), message = el('Message');
  const fits = [['Press', -0.1], ['Snug', 0.05], ['Sliding', 0.15], ['Free', 0.35]];
  const profile = (shape, extra = {}) => ({
    shape, operation:'add', plane:'XY', x:0, y:0, offset:0, depth:5, enabled:true,
    ...({rectangle:{width:40,height:25}, circle:{diameter:8,gap:0}, polygon:{points:[]}}[shape]),
    ...extra
  });
  const box = (width,height,depth,extra) => profile('rectangle',{width,height,depth,...extra});
  const bore = (diameter,depth,extra) => profile('circle',{operation:'cut',diameter,depth,...extra});
  function template(id) {
    const design = (name,variables,...features) => ({name,variables,features,version:1});
    switch (id) {
      case 'blank': return design('Custom part',{},profile('polygon'));
      case 'tray': return design('Open enclosure',{width:60,length:85,height:22},
        box('width','length','height'), box('width-4','length-4','height-2',{operation:'cut',offset:2}));
      case 'adapter': return design('Stepped adapter',{base:36,neck:28,step:15},
        profile('circle',{diameter:'base',depth:'step'}),
        profile('circle',{diameter:'neck',offset:'step',depth:20}),
        bore('base-4','step-2'), bore('neck-4',20,{offset:'step'}), bore('neck-4','step'));
      case 'fit': return design('Fit test strip',{pin:8,thickness:4},box(66,17,'thickness'),
        ...fits.map(([,gap],i) => bore('pin','thickness',{gap,x:i*16-24})));
      case 'jig': return design('Drill guide',{bit:5,height:12},box(70,20,'height'),
        ...[-24,0,24].map(x=>bore('bit','height',{x,gap:0.15})));
      default: return design('Mounting plate',{width:76,length:42,thickness:4,hole:4},
        box('width','length','thickness'), ...[-26,26].map(x=>bore('hole','thickness',{x,gap:0.35})));
    }
  }

  let state, key, undo = [], redo = [], scale = 4, parts, saving = false, retry;
  const current = () => state.design.features[state.index];
  const value = input => {
    if (typeof input === 'number') return input;
    const m = /^([a-zA-Z][a-zA-Z0-9_]{0,23})([+-]\d{1,4}(?:\.\d{1,6})?)?$/.exec(input);
    return m && Object.hasOwn(state.design.variables,m[1]) ? Number(state.design.variables[m[1]]) + Number(m[2] || 0) : NaN;
  };
  const parse = text => /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(text.trim()) ? Number(text) : text.trim();
  const round = n => Math.round(n*1e6)/1e6;
  function change(action, redraw = true) {
    undo.push(structuredClone(state));
    if (undo.length > 80) undo.shift();
    redo = [];
    action();
    message.textContent = 'Unsaved changes';
    if (redraw) render();
    else draw();
  }
  function restore(from, to) {
    if (!from.length) return;
    to.push(state);
    state = from.pop();
    message.textContent = 'Review your changes before saving.';
    render();
  }
  el('Undo').onclick = () => restore(undo,redo);
  el('Redo').onclick = () => restore(redo,undo);
  el('Close').onclick = () => dialog.close();
  dialog.oncancel = event => { if (saving) event.preventDefault(); };
  el('Name').onchange = e => change(()=>state.design.name=e.target.value,false);
  el('Apply').onclick = () => {
    change(()=>state={design:template(el('Template').value),index:0});
    frame();
  };
  function insert(feature) {
    if (state.design.features.length >= 32) { message.textContent='Use up to 32 features.'; return; }
    change(()=>state.index=state.design.features.push(feature)-1);
  }
  el('Add').onclick = () => insert(profile(el('Shape').value.toLowerCase(),{plane:current().plane}));
  el('Copy').onclick = () => insert(structuredClone(current()));
  el('Delete').onclick = () => change(()=>{
    state.design.features.splice(state.index,1);
    state.index = Math.max(0,state.index-1);
  });
  el('Toggle').onclick = () => change(()=>current().enabled=!current().enabled);
  function move(delta) {
    change(()=>{
      const list=state.design.features;
      list.splice(state.index+delta,0,...list.splice(state.index,1));
      state.index+=delta;
    });
  }
  el('Up').onclick = () => move(-1);
  el('Down').onclick = () => move(1);
  el('New').onclick = () => {
    const name=el('Key').value.trim();
    const vars=state.design.variables;
    if (!/^[a-zA-Z][a-zA-Z0-9_]{0,23}$/.test(name) || Object.hasOwn(vars,name) || Object.keys(vars).length>=24) {
      message.textContent='Use a unique name that starts with a letter. Limit the design to 24 names.'; return;
    }
    change(()=>vars[name]=10);
    el('Key').value='';
  };

  function field(parent, label, initial, set, choices) {
    const wrap=document.createElement('label');
    wrap.textContent=label;
    const control=document.createElement(choices?'select':'input');
    if (choices) for (const [name,v] of choices) control.add(new Option(name,v));
    control.value=initial;
    control.onchange=()=>change(()=>set(choices?control.value:parse(control.value)),Boolean(choices));
    wrap.append(control);
    parent.append(wrap);
    return control;
  }
  function button(parent,label,click) {
    const b=document.createElement('button');
    b.textContent=label;
    b.onclick=click;
    parent.append(b);
    return b;
  }
  function render() {
    const {design,index}=state, f=current();
    el('Name').value=design.name;
    const list=el('List');
    list.replaceChildren();
    design.features.forEach((item,i)=>{
      const title=(i+1)+'  '+item.operation+' '+item.shape+(item.enabled?'':' · off');
      const b=button(list,title,()=>{state.index=i;render();});
      b.setAttribute('aria-pressed',String(index===i));
    });
    el('Up').disabled=index===0;
    el('Down').disabled=index===design.features.length-1;
    el('Delete').disabled=design.features.length===1;
    el('Toggle').textContent=f.enabled?'Suppress':'Enable';
    el('Hardware').textContent=f.hardware?'Based on '+f.hardware+'. Review each dimension.':'';
    const props=el('Fields');
    props.replaceChildren();
    const dimension=(k,label)=>field(props,label,f[k],v=>f[k]=v);
    field(props,'Operation',f.operation,v=>f.operation=v,[['Add','add'],['Cut','cut']]);
    field(props,'Plane',f.plane,v=>f.plane=v,['XY','XZ','YZ'].map(p=>[p,p]));
    dimension('x','Center '+f.plane[0]);
    dimension('y','Center '+f.plane[1]);
    dimension('offset','Plane offset');
    dimension('depth','Depth');
    if (f.shape==='rectangle') {
      dimension('width','Width'); dimension('height','Height');
    } else if (f.shape==='circle') {
      dimension('diameter','Diameter');
      dimension('gap','Diameter ±');
      field(props,'Fit preset','',v=>{if(v!=='') f.gap=Number(v);},
        [['Choose…',''],...fits.map(([name,gap])=>[name+' '+(gap>0?'+':'')+gap,gap])]);
      const output=document.createElement('output');
      output.id='cadDiameter';props.append(output);
    } else {
      f.points.forEach((point,i)=>{
        field(props,'Point '+(i+1)+' · '+f.plane[0],point[0],v=>point[0]=v);
        field(props,'Point '+(i+1)+' · '+f.plane[1],point[1],v=>point[1]=v);
        button(props,'Remove point '+(i+1),()=>change(()=>f.points.splice(i,1)));
      });
      if (f.points.length<64) button(props,'Add vertex',()=>change(()=>f.points.push([0,0])));
    }
    const vars=el('Variables');
    vars.replaceChildren();
    for (const [k,v] of Object.entries(design.variables)) {
      field(vars,k,v,n=>design.variables[k]=n);
      button(vars,'Remove '+k,()=>change(()=>delete design.variables[k]));
    }
    draw();
  }
  function frame() {
    let extent=30;
    for (const f of state.design.features) {
      const half=f.shape==='polygon'? Math.max(0,...f.points.flat().map(v=>Math.abs(value(v)))) :
        f.shape==='circle'?(value(f.diameter)+value(f.gap))/2:Math.max(value(f.width),value(f.height))/2;
      const size=half+Math.max(Math.abs(value(f.x)),Math.abs(value(f.y)));
      if (Number.isFinite(size)) extent=Math.max(size,extent);
    }
    scale=155/extent;
    draw();
  }
  el('Fit').onclick=frame;
  el('In').onclick=()=>{scale=Math.min(200,scale*1.5);draw();};
  el('Out').onclick=()=>{scale=Math.max(.05,scale/1.5);draw();};
  function draw() {
    const f=current();
    el('Undo').disabled=!undo.length;
    el('Redo').disabled=!redo.length;
    el('Plane').textContent=f.plane+' · mm';
    el('Tool').textContent=f.shape==='polygon'?'Click to add corners. Studio joins the last point to the first. Coordinates are relative to the center.':
      'Click to place the center. Blue adds material. Orange cuts it. This view shows all profiles on '+f.plane+'.';
    if (state.design.name==='Fit test strip') el('Tool').textContent+=' Left to right: press, snug, sliding, free. Print this strip before choosing a fit.';
    if (el('Diameter')) {
      const d=round(value(f.diameter)+value(f.gap));
      el('Diameter').textContent=Number.isFinite(d)?'Ø '+d+' mm total':'Invalid diameter';
    }
    sketch.replaceChildren();
    const grid=10**Math.floor(Math.log10(75/scale));
    const step=grid*scale;
    for(let i=-Math.floor(250/step); i<=250/step; i++) {
      const stroke=i?'#222f3d':'#536b80',p=i*step;
      sketch.append(svg('line',{x1:p,x2:p,y1:-180,y2:180,stroke}),svg('line',{x1:-250,x2:250,y1:p,y2:p,stroke}));
    }
    sketch.append(svg('text',{x:-239,y:-159,fill:'#9cb0c2','font-size':12},'Grid '+grid+' mm'));
    let invalid=false;
    for(const item of state.design.features) {
      if (item.plane!==f.plane || (!item.enabled && item!==f)) continue;
      const x=value(item.x)*scale,y=-value(item.y)*scale;
      const color=item.operation==='cut'?'#ffae65':'#38bdf8';
      const style={stroke:color,fill:color,'fill-opacity':.13,'stroke-width':item===f?2.4:1.2,opacity:item.enabled?(item===f?1:.55):.25};
      if (![x,y].every(Number.isFinite)) {invalid=true;continue;}
      if (item.shape==='polygon') {
        const pts=item.points.map(([a,b])=>[x+value(a)*scale,y-value(b)*scale]);
        if(!pts.flat().every(Number.isFinite)) {invalid=true;continue;}
        sketch.append(svg('polygon',{...style,points:pts.join(' ')}));
        if (item===f) for(const [cx,cy] of pts) sketch.append(svg('circle',{cx,cy,r:3,fill:color}));
      } else if(item.shape==='circle') {
        const r=(value(item.diameter)+value(item.gap))*scale/2;
        if(!(r>0 && Number.isFinite(r))) {invalid=true;continue;}
        sketch.append(svg('circle',{...style,cx:x,cy:y,r}));
      } else {
        const width=value(item.width)*scale,height=value(item.height)*scale;
        if(!(width>0 && height>0 && Number.isFinite(width+height))) {invalid=true;continue;}
        sketch.append(svg('rect',{...style,x:x-width/2,y:y-height/2,width,height}));
      }
    }
    if(invalid) message.textContent='Review the dimensions. The sketch omits invalid profiles.';
  }
  sketch.onpointermove=e=>{
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(sketch.getScreenCTM().inverse());
    const snap=Number(el('Snap').value);
    const size=n=>round(Math.round(n/scale/snap)*snap);
    el('Plane').textContent=current().plane+' · '+size(p.x)+', '+size(-p.y)+' mm';
  };
  sketch.onpointerleave=()=>el('Plane').textContent=current().plane+' · mm';
  sketch.onclick=e=>{
    const f=current(), snap=Number(el('Snap').value);
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(sketch.getScreenCTM().inverse());
    const toMM=n=>round(Math.round(n/scale/snap)*snap);
    const x=toMM(p.x),y=toMM(-p.y);
    if(f.shape!=='polygon') change(()=>Object.assign(f,{x,y}));
    else if(f.points.length<64 && [value(f.x),value(f.y)].every(Number.isFinite))
      change(()=>f.points.push([round(x-value(f.x)),round(y-value(f.y))]));
  };
  function partInfo() {
    const [name,w,h,d]=parts[el('Part').value], allowance=el('Allowance').valueAsNumber;
    const width=round(w+2*allowance), height=round(h+2*allowance);
    const valid=Number.isFinite(allowance)&&allowance>=0&&allowance<=50;
    el('Pocket').disabled=!valid;
    el('Size').textContent=w+' × '+h+' × '+d+' mm. '+(valid?'Pocket '+width+' × '+height+' × '+d+' mm. Set its center and depth after you add it.':'Enter 0 to 50 mm.');
    el('Pocket').onclick=()=>insert(box(width,height,d,{operation:'cut',plane:current().plane,hardware:name}));
  }
  el('Part').onchange=partInfo;
  el('Allowance').oninput=partInfo;
  el('Save').onclick=async()=>{
    if (saving) return;
    saving=true;
    const data=JSON.stringify(state.design);
    if(retry?.data!==data) {
      const bytes=crypto.getRandomValues(new Uint8Array(16));
      retry={data,id:Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')};
    }
    el('Save').disabled=el('Close').disabled=true;
    dialog.querySelector('.cad-grid').inert=true;
    dialog.querySelector('.cad-bar').inert=true;
    message.textContent='Building and inspecting with local SolidCraft…';
    try {
      await save(state.design,retry.id);
      key=null;
      dialog.close();
    } catch(error) {
      if (!(error instanceof TypeError)) retry=null;
      message.textContent=error.message;
    } finally {
      saving=false;
      el('Save').disabled=el('Close').disabled=false;
      dialog.querySelector('.cad-grid').inert=false;
      dialog.querySelector('.cad-bar').inert=false;
    }
  };
  return {bind(id) { key=id; }, open(design,id) {
    if (key!==id) {
      key=id; undo=[];redo=[];retry=null;
      el('Template').value='plate';
      state={design:design?structuredClone(design):template('plate'),index:0};
      message.textContent='Local SolidCraft · one solid per revision';
      render();frame();
    }
    dialog.showModal();
    if(!parts) {
      el('Pocket').disabled=true;
      fetch('/hardware.json').then(r=>r.json()).then(data=>{
        parts=data;
        el('Part').replaceChildren(...parts.map(([name],i)=>new Option(name,i)));
        partInfo();
      }).catch(()=>{el('Size').textContent='Hardware list unavailable. Enter the dimensions manually.';});
    }
  }};
}
