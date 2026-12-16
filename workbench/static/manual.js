'use strict';

// Keep the sketch responsive during drags. The server resolves and bounds every
// dimension again before preview or save. No expression reaches the CAD worker.
function sketchValue(input, design, seen = new Map()) {
  if(typeof input === 'number') return input;
  if(typeof input !== 'string' || input.length>128) return NaN;
  const tokens=input.match(/(?:\d+\.?\d*|\.\d+)(?:\s*(?:mm|cm|in))?|[A-Za-z]\w*(?:\.\w+)?|[-+*/()]/g);
  if(!tokens || tokens.length>48 || tokens.join('').replaceAll(' ','')!==input.replaceAll(' ','')) return NaN;
  let i=0;
  function term(priority=0) {
    const token=tokens[i++];
    if(!token) return NaN;
    let result;
    if(token==='(') {
      result=term();
      if(tokens[i++]!==')') return NaN;
    } else if(token==='-' || token==='+') result=(token==='-'?-1:1)*term(3);
    else if(/^\d|^\./.test(token)) {
      const scale={in:25.4,mm:1,cm:10}[token.slice(-2)];
      result=scale?Number(token.slice(0,-2))*scale:Number(token);
    } else if(/^[A-Za-z]/.test(token)) {
      if(!seen.has(token)) {
        if(seen.size>=400) return NaN;
        seen.set(token,NaN);
        const [ref,k]=token.split('.');
        const source=k?design.features.find(f=>f.enabled && f.ref===ref):design.variables;
        if(source && Object.hasOwn(source,k||ref)) seen.set(token,sketchValue(source[k||ref],design,seen));
      }
      result=seen.get(token);
    } else return NaN;
    while(i<tokens.length) {
      const op=tokens[i], level={'+':1,'-':1,'*':2,'/':2}[op];
      if(!level || level<=priority) break;
      i++;
      const right=term(level);
      result=op==='+'?result+right:op==='-'?result-right:op==='*'?result*right:result/right;
    }
    return result;
  }
  const result=term();
  return i===tokens.length && Math.abs(result)<=1000?Number(result.toFixed(6)):NaN;
}

function sketchRequestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

function createManualEditor(svg, save, suggest, recovery) {
  const el = id => document.getElementById('cad' + id);
  const dialog = el(''), sketch = el('Sketch'), message = el('Message');
  const solid=createSolidView(el, (status, error='') => {
    // A preview outage must not block a valid save. The server checks every save.
    const linked=Boolean(state.design.template);
    el('Save').disabled=saving || (linked && (status==='checking' || status==='invalid'));
    if (linked) {
      el('Problem').textContent=status==='unavailable' ? 'Preview unavailable. Studio will check the part on save.' : error;
    }
  });
  const fits = [['Press', -0.1], ['Snug', 0.05], ['Sliding', 0.15], ['Free', 0.35]];
  const profile = (shape, extra = {}) => ({
    shape, operation:'add', plane:'XY', x:0, y:0, offset:0, depth:5, enabled:true,
    ...({rectangle:{width:40,height:25}, circle:{diameter:8,gap:0}, polygon:{points:[]}}[shape]),
    ...extra
  });
  const box = (width,height,depth,extra) => profile('rectangle',{width,height,depth,...extra});
  const bore = (diameter,depth,extra) => profile('circle',{operation:'cut',diameter,depth,...extra});
  let catalog;
  async function loadCatalog() {
    if (catalog) return;
    try {
      const response=await fetch('/api/manual/templates');
      if (!response.ok) throw new Error();
      catalog=await response.json();
      el('Mechanical').replaceChildren(...Object.entries(catalog).map(([id,spec])=>new Option(spec.name,id)));
      el('CatalogError').hidden=true;
      if (state.design.template) render();
    } catch {
      el('CatalogError').hidden=false;
    }
  }
  function template(id) {
    const design = (name,variables,...features) => ({name,variables,features,version:1});
    if (catalog && Object.hasOwn(catalog,id)) {
      const spec=catalog[id];
      const variables=Object.fromEntries(Object.entries(spec.inputs).map(([key,[,v]])=>[key,v]));
      return {...design(spec.name,variables,...structuredClone(spec.features)),template:id};
    }
    switch (id) {
      case 'blank': return design('Custom part',{},profile('polygon'));
      case 'block': return design('Block',{BlockLength:20,Width:10,Height:3},box('BlockLength','Width','Height'));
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
      default: return design('Mounting plate',{width:76,length:42,thickness:4,hole:4,margin:12},
        box('width','length','thickness'), ...['margin-width/2','width/2-margin'].map(x=>bore('hole','thickness',{x,gap:0.35})));
    }
  }

  let state, key, bounds, undo = [], redo = [], scale = 4, parts, saving = false, retry;
  let paused = false;
  function edited() {
    paused=false;
    el('ResumePreview').hidden=true;
    recovery.changed(state.design);
  }
  const current = () => state.design.features[state.index];
  const value = input => sketchValue(input,state.design);
  const parse = text => /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(text.trim()) ? Number(text) : text.trim();
  const round = n => Math.round(n*1e6)/1e6;
  function change(action, redraw = true) {
    if(gesture) return;
    undo.push(structuredClone(state));
    if (undo.length > 80) undo.shift();
    redo = [];
    action();
    edited();
    message.textContent = 'Unsaved changes';
    if (redraw) render();
    else draw();
  }
  function restore(from, to) {
    if (gesture || !from.length) return;
    to.push(state);
    state = from.pop();
    edited();
    message.textContent = 'Review your changes before saving.';
    render();
  }
  el('Undo').onclick = () => restore(undo,redo);
  el('Redo').onclick = () => restore(redo,undo);
  el('Close').onclick = () => dialog.close();
  dialog.onclose=()=>{
    if(gesture) { state=gesture.before;gesture=null;render(); }
    solid.close();
  };
  dialog.oncancel = event => { if (saving) event.preventDefault(); };
  // Capture the last keystroke even if the user reloads before leaving a field.
  function textEdit(control, set) {
    let editing=false;
    control.onblur=()=>editing=false;
    control.oninput=()=>{
      if (editing) { set(); edited(); message.textContent='Unsaved changes'; draw(); }
      else change(set,false);
      editing=true;
    };
  }
  textEdit(el('Name'),()=>state.design.name=el('Name').value);
  textEdit(el('Variant'),()=>{
    const name=el('Variant').value.trim();
    if(name) state.design.variant=name;else delete state.design.variant;
  });
  el('Insert').onclick=()=>{
    const plane=current().plane;
    const feature={
      cutout:box(12,6,5,{operation:'cut',plane}),
      mount:bore(3,5,{gap:.35,plane}),
      boss:profile('circle',{diameter:8,depth:6,plane}),
      pocket:box(20,14,2,{operation:'cut',plane})
    }[el('Edit').value];
    insert(feature);
  };
  el('Apply').onclick = () => {
    change(()=>state={design:template(el('Template').value),index:0});
    frame();
    showSketch();
  };
  el('Customize').onclick=()=>change(()=>delete state.design.template);
  function showSketch() {
    if(el('Panes').dataset.view==='solid') document.querySelector('.cad-views [data-view="both"]').click();
    // The feature controls follow the drawing on phones. Return to the canvas
    // after loading a template so each new vertex is within the visible grid.
    if(window.matchMedia('(max-width:940px)').matches) dialog.scrollTop=0;
  }
  function insert(feature) {
    if (state.design.features.length >= 32) { message.textContent='Use up to 32 features.'; return; }
    change(()=>state.index=state.design.features.push(feature)-1);
    showSketch();
  }
  el('Add').onclick = () => insert(profile(el('Shape').value.toLowerCase(),{plane:current().plane}));
  function copyProfile(f) {
    const copy=structuredClone(f);
    for(const key of ['ref','edge','corner','wall']) delete copy[key];
    return copy;
  }
  el('Copy').onclick = () => insert(copyProfile(current()));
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
    if (choices) control.onchange=()=>change(()=>set(control.value));
    else textEdit(control,()=>set(parse(control.value)));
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
  function reference(source) {
    if(!source.ref) {
      // Never reuse a removed reference while a formula still names it.
      const text=JSON.stringify(state.design);
      let id=1;
      while(text.includes('"F'+id+'"') || text.includes('F'+id+'.')) id++;
      source.ref='F'+id;
    }
    return source.ref;
  }
  function relate() {
    const f=current(), source=state.design.features[Number(el('Source').value)];
    if(!source || source===f || source.plane!==f.plane) {
      message.textContent='Choose another feature on the same plane.';return;
    }
    const mode=el('Relation').value;
    const keys=mode==='equal'?(f.shape==='circle'?['diameter','gap']:['width','height']):
      mode==='x'||mode==='y'?[mode]:['x','y'];
    if(mode==='equal' && (source.shape!==f.shape || f.shape==='polygon')) {
      message.textContent='Choose two circles or two rectangles for equal size.';return;
    }
    if(keys.some(k=>/F\d+\./.test(f[k]))) {
      message.textContent='Conflicting constraint. Replace the linked field with a number first.';return;
    }
    change(()=>{
      const ref=reference(source);
      for(const k of keys) f[k]=(mode==='flip'+k?'-':'')+ref+'.'+k;
    });
  }
  el('Relate').onclick=relate;
  el('Pattern').onclick=()=>{
    const f=current(), count=Number(el('Count').value), pitch=el('Pitch').value.trim();
    if(f.shape==='polygon' || !Number.isInteger(count) || count<2 ||
       count+state.design.features.length-1>32 || !Number.isFinite(value(pitch)) || !value(pitch)) {
      message.textContent='Choose a circle or rectangle, a nonzero pitch and 2 to 32 total features.';return;
    }
    const commands=state.design.features.reduce((sum,item)=>sum+(item.enabled?
      5+('seat' in item?5:0)+Number('edge' in item)+Number('wall' in item):0),state.design.base?1:0);
    if(f.enabled && commands+(count-1)*('seat' in f?10:5)>256) {
      message.textContent='Reduce the count. This pattern exceeds the 256-command limit.';return;
    }
    change(()=>{
      const ref=reference(f);
      for(let n=1;n<count;n++){
        const copy=copyProfile(f);
        for(const k of ['x','y','width','height','diameter','gap','depth','offset','seat','recess'])
          if(Object.hasOwn(copy,k)) copy[k]=ref+'.'+k;
        copy[el('Direction').value]+='+'+n+'*('+pitch+')';
        state.design.features.push(copy);
      }
    });
  };
  function mechanics(f,props,dimension) {
    const select=(label,key,options,init)=>field(props,label,f[key]||'',v=>{
      if(v) f[key]=v;else delete f[key];
      init?.(v);
    },options);
    select('Method','revolve',[['Extrude',''],['Revolve 360° · X','x'],['Revolve 360° · Y','y']]).disabled=!!f.edge || 'wall' in f || 'seat' in f;
    if(!state.design.base && !f.revolve && f.shape==='rectangle' && state.index===0 && f.plane==='XY'){
      select('Corners','edge',[['Square',''],['Fillet','fillet'],['Chamfer','chamfer']],v=>{
        if(v) f.corner??=2;else delete f.corner;
      });
      if(f.edge) dimension('corner','Corner size');
      if('wall' in f) {
        dimension('wall','Wall thickness');
        button(props,'Remove shell',()=>change(()=>delete f.wall));
      } else button(props,'Shell · open top',()=>change(()=>f.wall=1.6));
    }
    if(f.shape==='circle' && f.operation==='cut' && !f.revolve) {
      if('seat' in f) {
        dimension('seat','Seat diameter');dimension('recess','Seat depth');
        button(props,'Remove counterbore',()=>change(()=>{delete f.seat;delete f.recess;}));
      } else button(props,'Add counterbore',()=>change(()=>{f.seat=round(value(f.diameter)+4);f.recess=2;}));
    }
    const sources=state.design.features.flatMap((item,i)=>item===f || !item.enabled || item.plane!==f.plane?[]:
      [new Option((i+1)+' '+item.shape+(item.ref?' · '+item.ref:''),i)]);
    el('Source').replaceChildren(...sources);
    el('Relate').disabled=!sources.length;
  }
  el('Suggest').onclick=()=>{
    const design=state.design;
    suggest(design,catalog[design.template],inputs=>{
      if (state.design!==design) return;
      change(()=>design.variables=inputs);
      frame();
    });
  };
  function parameters(design) {
    el('Inputs').replaceChildren();
    const spec=catalog?.[design.template];
    el('Suggest').disabled=!spec;
    el('PatternName').textContent=spec?.name || design.name;
    el('PatternHint').textContent=spec?.hint || 'Loading template dimensions…';
    if (!spec) return;
    el('Template').value=design.template;
    for (const [key,[label]] of Object.entries(spec.inputs)) {
      const wrap=document.createElement('label'), input=document.createElement('input');
      wrap.textContent=label;
      input.type='number';
      input.min='0.01';input.max='1000';input.step='any';
      input.value=design.variables[key];
      input.inputMode='decimal';
      textEdit(input,()=>design.variables[key]=input.value==='' ? '' : input.valueAsNumber);
      input.addEventListener('input',frame);
      wrap.append(input);
      el('Inputs').append(wrap);
    }
  }
  function render() {
    const {design,index}=state, f=current();
    dialog.toggleAttribute('data-linked',Boolean(design.template));
    el('Parameters').hidden=!design.template;
    if (design.template) parameters(design);
    el('Name').value=design.name;
    el('Variant').value=design.variant||'';
    el('Base').textContent=design.base?'Source revision '+design.base.revision.slice(0,8)+' · The sketch shows your edits. Solid shows the complete part.':'';
    for(const id of ['From','Template','Apply']) el(id).hidden=Boolean(design.base);
    const list=el('List');
    list.replaceChildren();
    design.features.forEach((item,i)=>{
      const name=catalog?.[design.template]?.labels[i] || item.operation+' '+item.shape;
      const title=(i+1)+'  '+name+(item.ref?' · '+item.ref:'')+(item.enabled?'':' · off');
      const b=button(list,title,()=>{state.index=i;render();});
      b.setAttribute('aria-pressed',String(index===i));
    });
    if (design.template) { draw();return; }
    const base=design.features[0], fixed=!!base.edge || 'wall' in base;
    el('Up').disabled=index===0 || (fixed && index===1);
    el('Down').disabled=index===design.features.length-1 || (fixed && index===0);
    el('Delete').disabled=design.features.length===1;
    el('Toggle').textContent=f.enabled?'Suppress':'Enable';
    el('Hardware').textContent=f.hardware?'Reference estimate · '+f.hardware+'. Measure the actual component before you choose the fit.':'';
    const props=el('Fields');
    props.replaceChildren();
    const dimension=(k,label)=>field(props,label,f[k],v=>f[k]=v);
    field(props,'Operation',f.operation,v=>{f.operation=v;if(v==='add'){delete f.seat;delete f.recess;}},[['Add','add'],['Cut','cut']]);
    field(props,'Plane',f.plane,v=>f.plane=v,['XY','XZ','YZ'].map(p=>[p,p])).disabled=!!f.edge || 'wall' in f;
    dimension('x','Center '+f.plane[0]);
    dimension('y','Center '+f.plane[1]);
    dimension('offset','Plane offset');
    if(!f.revolve) dimension('depth','Depth');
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
    field(props,'Dimension source',f.basis||'',v=>{if(v) f.basis=v;else delete f.basis;},
      [['Estimate',''],['Measured','measured']]);
    if(f.hardware && f.basis==='measured') el('Hardware').textContent='Your measurements replace the estimate for '+f.hardware+'.';
    mechanics(f,props,dimension);
    const vars=el('Variables');
    vars.replaceChildren();
    for (const [k,v] of Object.entries(design.variables)) {
      field(vars,k,v,n=>design.variables[k]=n);
      button(vars,'Remove '+k,()=>change(()=>delete design.variables[k]));
    }
    draw();
  }
  function frame() {
    let extent=Math.max(30,...[...(bounds?.bbox_min_mm||[]),...(bounds?.bbox_max_mm||[])].map(Math.abs));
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
  el('ResumePreview').onclick=()=>{
    paused=false;
    el('ResumePreview').hidden=true;
    preview();
  };
  function preview() {
    if (paused) return;
    const f=current();
    let x=value(f.x), y=value(f.y);
    if(f.shape==='polygon' && f.points.length) {
      x+=f.points.reduce((sum,pt)=>sum+value(pt[0]),0)/f.points.length;
      y+=f.points.reduce((sum,pt)=>sum+value(pt[1]),0)/f.points.length;
    }
    const d=value(f.depth)+value(f.offset);
    // SolidCraft's XZ sketch ordinate follows negative world Z.
    const basis={XY:{tip:[x,y,d],normal:[0,0,1]}, XZ:{tip:[x,d,-y],normal:[0,1,0]},
                 YZ:{tip:[d,x,y],normal:[1,0,0]}};
    solid.update(state.design,!state.design.template && f.enabled && !f.revolve?basis[f.plane]:null);
  }
  function draw() {
    const f=current();
    el('Undo').disabled=!undo.length;
    const linked=Boolean(state.design.template);
    if (linked) {
      const size=catalog?.[state.design.template]?.size.map(value);
      el('Envelope').textContent=size?.every(n=>Number.isFinite(n) && n>0) ? size.join(' × ') : '—';
    }
    el('Redo').disabled=!redo.length;
    el('Plane').textContent=f.plane+' · mm';
    const depth=value(f.depth);
    for(const k of ['Grip','Less','More']) el(k).disabled=Boolean(f.revolve);
    const hasFormula=['x','y','width','height','diameter','depth'].map(k=>f[k]).concat(f.points?.flat()||[])
      .some(v=>typeof v==='string');
    el('Link').textContent=hasFormula?'Drag a named dimension to edit it. Edit formulas and constraints in the fields.':'';
    el('Grip').textContent='Depth '+(Number.isFinite(depth)?round(depth)+' mm':'invalid');
    const info=f.shape==='rectangle'?[value(f.width),value(f.height)].map(round).join(' × ')+' mm':
      f.shape==='circle'?'Ø '+round(value(f.diameter)+value(f.gap))+' mm':f.points.length+' corners';
    el('SelectionInfo').textContent=(state.index+1)+' · '+f.operation+' '+f.shape+' · '+info.replaceAll('NaN','?');
    if(dialog.open && !saving) {
      if(gesture?.moved) solid.editing();
      else preview();
    }
    el('Tool').textContent=linked?'Select a profile to inspect it. Change the template dimensions to resize the part.':
      f.shape==='polygon'?'Tap the grid to add a corner. Drag a square to move it. The outline closes automatically.':
      'Drag a profile to move it or a square to resize it. Blue adds material. Orange cuts it.';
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
    if(bounds?.bbox_min_mm && bounds.bbox_max_mm){
      const [a,b]=[...f.plane].map(c=>'XYZ'.indexOf(c));
      const lo=bounds.bbox_min_mm, hi=bounds.bbox_max_mm;
      sketch.append(svg('rect',{x:lo[a]*scale,y:(f.plane==='XZ'?lo[b]:-hi[b])*scale,
        width:(hi[a]-lo[a])*scale,height:(hi[b]-lo[b])*scale,
        fill:'none',stroke:'#9cb0c2','stroke-dasharray':'5 5','pointer-events':'none'}));
      sketch.append(svg('text',{x:110,y:-159,fill:'#9cb0c2','font-size':12},'Source bounds'));
    }
    let invalid=false;
    const handles=[];
    function handle(cx,cy,kind) {
      handles.push(svg('rect',{x:cx-8,y:cy-8,width:16,height:16,rx:3,fill:'#e2f5ff',stroke:'#075075',
        'stroke-width':2,'data-grip':kind}));
    }
    for(const [index,item] of state.design.features.entries()) {
      if (item.plane!==f.plane || (!item.enabled && item!==f)) continue;
      const x=value(item.x)*scale,y=-value(item.y)*scale;
      const color=item.operation==='cut'?'#ffae65':'#38bdf8';
      const style={'data-feature':index,stroke:color,fill:color,'fill-opacity':.13,'stroke-width':item===f?2.4:1.2,opacity:item.enabled?(item===f?1:.55):.25};
      if (![x,y].every(Number.isFinite)) {invalid=true;continue;}
      if (item.shape==='polygon') {
        const pts=item.points.map(([a,b])=>[x+value(a)*scale,y-value(b)*scale]);
        if(!pts.flat().every(Number.isFinite)) {invalid=true;continue;}
        sketch.append(svg('polygon',{...style,points:pts.join(' ')}));
        if (item===f) pts.forEach(([cx,cy],i)=>handle(cx,cy,i));
      } else if(item.shape==='circle') {
        const r=(value(item.diameter)+value(item.gap))*scale/2;
        if(!(r>0 && Number.isFinite(r))) {invalid=true;continue;}
        sketch.append(svg('circle',{...style,cx:x,cy:y,r}));
        if(item===f) {
          const reach=Math.max(r,26);
          handles.push(svg('line',{x1:x+r,x2:x+reach,y1:y,y2:y,stroke:color,'pointer-events':'none'}));
          handle(x+reach,y,'diameter');
        }
      } else {
        const width=value(item.width)*scale,height=value(item.height)*scale;
        if(!(width>0 && height>0 && Number.isFinite(width+height))) {invalid=true;continue;}
        sketch.append(svg('rect',{...style,x:x-width/2,y:y-height/2,width,height}));
        if(item===f) {
          handle(x+width/2,y,'width');
          handle(x,y-height/2,'height');
        }
      }
    }
    if (!linked) sketch.append(...handles);
    if(invalid) message.textContent='Review the dimensions. The sketch omits invalid profiles.';
  }
  // A drag is one history entry, regardless of the number of pointer events.
  let gesture;
  const step = () => Number(el('Snap').value);
  const snap = n => round(Math.round(n/step())*step());
  function coordinate(e) {
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(sketch.getScreenCTM().inverse());
    return [p.x/scale,-p.y/scale];
  }
  function write(target,k,n) {
    if(!Number.isFinite(n)) return;
    const old=target[k];
    if(typeof old==='number') target[k]=round(n);
    else {
      const vars=state.design.variables;
      const name=/^([a-zA-Z][a-zA-Z0-9_]*)(?:[+-][0-9.]+)?$/.exec(old)?.[1];
      if(name && typeof vars[name]==='number' && Number.isFinite(value(old))) {
        vars[name]=round(vars[name]+n-value(old));
      } else if((old==='margin-width/2' || old==='width/2-margin') && typeof vars.margin==='number'){
        vars.margin=round(vars.margin+(old.startsWith('margin')?1:-1)*(n-value(old)));
      }
    }
  }
  function depthChange(amount) {
    const f=current();
    if(!f.revolve) write(f,'depth',Math.max(.01,round(value(f.depth)+amount)));
  }
  el('More').onclick=()=>change(()=>depthChange(step()));
  el('Less').onclick=()=>change(()=>depthChange(-step()));
  const grip=el('Grip');
  grip.onkeydown=e=>{
    if(!['ArrowLeft','ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    change(()=>depthChange(e.key==='ArrowLeft'?-step():step()));
  };
  function begin(e) {
    if(e.button!==0 || gesture || saving) return;
    if(state.design.template) {
      if(e.target.dataset.feature!==undefined) {
        state.index=Number(e.target.dataset.feature);
        render();
      }
      return;
    }
    const vector=e.currentTarget===el('Axis')?solid.axisVector():null;
    if(e.currentTarget===el('Axis') && !vector) return;
    const depth=e.currentTarget===grip || vector;
    const index=e.target.dataset.feature;
    const kind=depth?'depth':e.target.dataset.grip || (index===undefined?'background':'move');
    const origin=depth?null:coordinate(e);
    const node=e.currentTarget;
    node.setPointerCapture(e.pointerId);
    if(index!==undefined && state.index!==Number(index)) {
      state.index=Number(index);
      render();
    }
    gesture={id:e.pointerId,vector,kind,origin,x:e.clientX,y:e.clientY,before:structuredClone(state),moved:false};
  }
  function update(e) {
    const g=gesture;
    if(!g || g.id!==e.pointerId) return;
    const dx=e.clientX-g.x,dy=e.clientY-g.y;
    if(!g.moved && Math.hypot(dx,dy)<3) return;
    g.moved=true;
    if(g.kind==='background') return;
    state=structuredClone(g.before);
    const f=current();
    if(g.kind==='depth') {
      const v=g.vector;
      depthChange(v?snap((v.dx*dx+v.dy*dy)/v.length):Math.round(dx/8)*step());
    }
    else {
      const pos=coordinate(e);
      const [x,y]=pos.map((v,k)=>snap(v-g.origin[k]));
      if(g.kind==='move') {
        write(f,'x',value(f.x)+x);write(f,'y',value(f.y)+y);
      } else if(g.kind==='width' || g.kind==='height') {
        write(f,g.kind,Math.max(.01,value(f[g.kind])+2*(g.kind==='width'?x:y)));
      } else if(g.kind==='diameter') {
        write(f,'diameter',Math.max(.01,.01-value(f.gap),value(f.diameter)+2*x));
      } else {
        const point=f.points[Number(g.kind)];
        write(point,0,value(point[0])+x);write(point,1,value(point[1])+y);
      }
    }
    draw();
  }
  function finish(e) {
    if(gesture?.id!==e.pointerId) return;
    const g=gesture;
    gesture=null;
    if(e.type!=='pointerup') {state=g.before;render();return;}
    const after=state;
    state=g.before;
    if(!g.moved && g.kind==='background') {
      const f=current(), [x,y]=g.origin.map(snap);
      if(f.shape==='polygon') {
        if(f.points.length<64 && [value(f.x),value(f.y)].every(Number.isFinite))
          change(()=>f.points.push([round(x-value(f.x)),round(y-value(f.y))]));
      } else change(()=>{write(f,'x',x);write(f,'y',y);});
    } else if(g.moved && JSON.stringify(after)!==JSON.stringify(g.before)) {
      change(()=>state=after);
    } else if(g.moved) draw();
  }
  el('Axis').onkeydown=grip.onkeydown;
  for(const node of [sketch,grip,el('Axis')]) {
    node.onpointerdown=begin;
    node.onpointermove=update;
    node.onpointerup=node.onpointercancel=node.onlostpointercapture=finish;
  }
  for(const button of document.querySelectorAll('.cad-views button')) {
    button.onclick=()=>{
      el('Panes').dataset.view=button.dataset.view;
      for(const b of document.querySelectorAll('.cad-views button')) b.setAttribute('aria-pressed',String(b===button));
    };
  }
  function partInfo() {
    const [name,w,h,d]=parts[el('Part').value], allowance=el('Allowance').valueAsNumber;
    const width=round(w+2*allowance), height=round(h+2*allowance);
    const valid=Number.isFinite(allowance)&&allowance>=0&&allowance<=50;
    el('Pocket').disabled=!valid;
    el('Size').textContent=w+' × '+h+' × '+d+' mm. '+(valid?'Pocket '+width+' × '+height+' × '+d+' mm. Set its center and depth after you add it.':'Enter 0 to 50 mm.');
    el('Pocket').onclick=()=>{
      if(state.design.features.length>=32 || Object.keys(state.design.variables).length>20){
        message.textContent='A hardware pocket needs four free dimensions and one feature.';return;
      }
      change(()=>{
        const vars=state.design.variables;
        let id=1;
        while(Object.keys(vars).some(k=>k.startsWith('part'+id+'_'))) id++;
        const key='part'+id+'_';
        for(const [k,v] of Object.entries({width:w,height:h,depth:d,space:allowance})) vars[key+k]=v;
        const pocket=box(key+'width+2*'+key+'space',key+'height+2*'+key+'space',key+'depth',
          {operation:'cut',plane:current().plane,hardware:name});
        state.index=state.design.features.push(pocket)-1;
      });
      showSketch();
    };
  }
  el('Part').onchange=partInfo;
  el('Allowance').oninput=partInfo;
  el('Save').onclick=async()=>{
    if (saving || gesture) return;
    saving=true;
    const data=JSON.stringify(state.design);
    if(retry?.data!==data) {
      retry={data,id:sketchRequestId()};
    }
    el('Save').disabled=el('Close').disabled=true;
    dialog.querySelector('.cad-grid').inert=true;
    dialog.querySelector('.cad-bar').inert=true;
    message.textContent='Building and inspecting with local SolidCraft…';
    try {
      await recovery.verify();
      el('Login').hidden=true;
      await save(state.design,retry.id);
      await recovery.saved();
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
  return {
    detach(id) {
      if (!dialog.open && recovery.detach(id)) key=null;
    },
    bind(id) {
      key=id;
      recovery.changed(state.design);
    },
    open(design,id,source,record) {
      bounds=source;
      el('Login').hidden=true;
      if (key!==id || record) {
        recovery.begin(record);
        paused=Boolean(record);
        el('ResumePreview').hidden=!paused;
        el('Problem').textContent='';
        el('Save').disabled=false;
        key=id; undo=[];redo=[];retry=null;
        el('Template').value='plate';
        state={design:design?structuredClone(design):template('plate'),index:0};
        message.textContent=paused?'Draft restored · edit to preview':'Local SolidCraft · one solid per revision';
        render();frame();
      }
      dialog.showModal();
      if (paused) el('PreviewStatus').textContent='Preview paused';
      dialog.scrollTop=0;
      loadCatalog();
      preview();
      if(!parts) {
        el('Pocket').disabled=true;
        fetch('/hardware.json').then(r=>r.json()).then(data=>{
          parts=data;
          el('Part').replaceChildren(...parts.map(([name],i)=>new Option(name,i)));
          partInfo();
        }).catch(()=>{el('Size').textContent='Hardware list unavailable. Enter the dimensions manually.';});
      }
    }
  };
}
