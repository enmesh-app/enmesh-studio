'use strict';

// Keep measurement coordinates on the worker's mesh. The depth buffer also
// keeps points on the back of the part from winning a pick through a face.
function createSolidView(el, onPreview) {
  const canvas = el('Solid'), ctx = canvas.getContext('2d');
  const status = el('PreviewStatus'), size = el('Size3d'), ruler = el('Distance');
  const width = canvas.width, height = canvas.height;
  const image = ctx.createImageData(width, height);
  const depth = new Float32Array(width * height);
  const axis = el('Axis');
  let extrusion, direction;
  let model, center, pixels, projected, yaw, tilt, zoom, drag, frame;
  let picks = [], measuring = false, corners = [];
  const format = n => String(Number(n.toFixed(3)));

  function reset() {
    yaw = -0.52;
    tilt = 0.65;
    zoom = 1;
    repaint();
  }
  function repaint() {
    if (!frame) frame = requestAnimationFrame(paint);
  }
  function project(point) {
    const [x,y,z] = point.map((v,i) => (v-center[i])*pixels);
    const u = x*Math.cos(yaw)-y*Math.sin(yaw);
    const v = x*Math.sin(yaw)+y*Math.cos(yaw);
    return [width/2+u, height/2-v*Math.sin(tilt)-z*Math.cos(tilt), z*Math.sin(tilt)-v*Math.cos(tilt)];
  }

  // An orthographic projection preserves the linear weights of each triangle.
  // Store the frontmost triangle and its depth for each pixel.
  function triangle([ia,ib,ic]) {
    const a = projected[ia], b = projected[ib], c = projected[ic];
    const [bx,by,bz] = b.map((v,k)=>v-a[k]), [cx,cy,cz] = c.map((v,k)=>v-a[k]);
    const area = bx*cy-by*cx;
    if (Math.abs(area)<1e-7) return;
    const nx = by*cz-bz*cy, ny = bz*cx-bx*cz;
    const light = Math.abs(-0.25*nx-0.64*ny+0.72*area)/Math.hypot(nx,ny,area);
    const x0 = Math.max(0,Math.ceil(Math.min(a[0],b[0],c[0])));
    const x1 = Math.min(width-1,Math.floor(Math.max(a[0],b[0],c[0])));
    const y0 = Math.max(0,Math.ceil(Math.min(a[1],b[1],c[1])));
    const y1 = Math.min(height-1,Math.floor(Math.max(a[1],b[1],c[1])));
    const color = [28+65*light, 78+110*light, 116+123*light];
    for (let y=y0;y<=y1;y++) {
      for (let x=x0;x<=x1;x++) {
        const u=((x-a[0])*cy-(y-a[1])*cx)/area;
        const v=((y-a[1])*bx-(x-a[0])*by)/area;
        if(u < -1e-7 || v < -1e-7 || u+v > 1.0000001) continue;
        const z=a[2]+u*bz+v*cz, i=y*width+x;
        if(z<=depth[i]) continue;
        depth[i]=z;


        const start=4*i;
        image.data[start]=color[0];
        image.data[start+1]=color[1];
        image.data[start+2]=color[2];
        image.data[start+3]=255;
      }
    }
  }
  function positionAxis() {
    axis.hidden=true;
    direction=null;
    if(!extrusion || measuring) return;
    const [x,y]=project(extrusion.tip);
    const [u,v]=project(extrusion.tip.map((n,k)=>n+extrusion.normal[k]));
    const length=Math.hypot(u-x,v-y);
    if(!Number.isFinite(length) || length<pixels*.1) return;
    const dx=(u-x)/length, dy=(v-y)/length;
    const endX=x+dx*70,endY=y+dy*70;
    if(endX<32 || endY<32 || endX>width-32 || endY>height-32) return;
    ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(endX,endY);
    ctx.strokeStyle='#eaffff';ctx.lineWidth=3;ctx.stroke();
    axis.style.left=endX/width*100+'%';
    axis.style.top=endY/height*100+'%';
    axis.style.transform='translate(-50%,-50%) rotate('+Math.atan2(dx,-dy)+'rad)';
    axis.hidden=false;
    direction={dx,dy,length};
  }
  function paint() {
    frame=null;
    ctx.clearRect(0,0,width,height);
    if (!model) { axis.hidden=true;return; }
    pixels=zoom*Math.min(height*0.86,width*0.84)/Math.hypot(...model.measurements.bbox_mm);
    projected=model.mesh.points.map(project);
    depth.fill(-Infinity);

    image.data.fill(0);
    model.mesh.faces.forEach(triangle);
    ctx.putImageData(image,0,0);
    positionAxis();
    const marks=picks.map(project);
    ctx.strokeStyle='#ffbf74'; ctx.lineWidth=3; ctx.fillStyle='#0b151f';
    if(marks.length===2) {
      ctx.beginPath(); ctx.moveTo(...marks[0].slice(0,2)); ctx.lineTo(...marks[1].slice(0,2)); ctx.stroke();
    }
    for(const [x,y] of marks) {
      ctx.beginPath(); ctx.arc(x,y,7,0,Math.PI*2); ctx.fill();ctx.stroke();
    }
  }
  function cornerIndices({points,faces}) {
    // Only snap to vertices where three distinct face directions meet.
    // Triangulation introduces extra vertices across the middle of flat faces.
    const first = [], second = [], found = new Set();
    const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
    for(const face of faces) {
      const [a,b,c]=face.map(i=>points[i]);
      const [x,y,z]=b.map((v,k)=>v-a[k]), [u,v,w]=c.map((n,k)=>n-a[k]);
      const normal=[y*w-z*v,z*u-x*w,x*v-y*u];
      const length=Math.hypot(...normal);
      if(length<1e-8) continue;
      const n=normal.map(k=>k/length);
      for(const i of face) {
        if(!first[i]) first[i]=n;
        else if(Math.abs(dot(n,first[i]))<.95) {
          if(!second[i]) second[i]=n;
          else if(Math.abs(dot(n,second[i]))<.95) found.add(i);
        }
      }
    }
    return Array.from(found);
  }
  function pick(event) {
    const rect=canvas.getBoundingClientRect();
    const x=(event.clientX-rect.left)*width/rect.width, y=(event.clientY-rect.top)*height/rect.height;
    let closest=12*width/rect.width, selected=null;
    for (const i of corners) {
      const [px,py,pz]=projected[i];
      const d=Math.hypot(x-px,y-py);
      if(d>closest || px<0 || px>=width || py<0 || py>=height) continue;
      let visible=false;
      for(const iy of [Math.floor(py),Math.ceil(py)]) {
        for(const ix of [Math.floor(px),Math.ceil(px)]) {
          if(ix<width && iy<height && Math.abs(depth[iy*width+ix]-pz)<2) visible=true;
        }
      }
      if(!visible) continue;
      closest=d;selected=model.mesh.points[i];
    }
    if (!selected) {
      const i=Math.floor(y)*width+Math.floor(x);
      if(!Number.isFinite(depth[i])) return;
      const u=Math.floor(x)-width/2, sy=height/2-Math.floor(y);
      const v=sy*Math.sin(tilt)-depth[i]*Math.cos(tilt);
      const z=sy*Math.cos(tilt)+depth[i]*Math.sin(tilt);
      selected=[u*Math.cos(yaw)+v*Math.sin(yaw),v*Math.cos(yaw)-u*Math.sin(yaw),z]
        .map((n,k)=>center[k]+n/pixels);
    }
    if (picks.length===2) picks=[];
    picks.push(selected);
    ruler.textContent=picks.length===1?'Pick a second point.':'Distance ≈ '+
      format(Math.hypot(...picks[0].map((n,k)=>n-picks[1][k])))+' mm';
    repaint();
  }
  function mode(on) {
    measuring=on;
    picks=[];
    el('Measure').setAttribute('aria-pressed',String(on));
    canvas.classList.toggle('measuring',on);
    ruler.textContent=on?'Pick two points on the mesh. Corners snap.':'Drag to orbit. Use the arrow keys for small turns.';
    repaint();
  }
  el('Measure').onclick=()=>mode(!measuring);
  el('Reset3d').onclick=reset;
  function magnify(factor) { zoom=Math.max(.4,Math.min(6,zoom*factor));repaint(); }
  el('Larger').onclick=()=>magnify(1.25);
  el('Smaller').onclick=()=>magnify(.8);
  function rotate(dx,dy) {
    yaw+=dx;tilt=Math.max(-Math.PI/2,Math.min(Math.PI/2,tilt+dy));
    repaint();
  }
  canvas.onkeydown=event=>{
    const turn={ArrowLeft:[-.1,0],ArrowRight:[.1,0],ArrowUp:[0,.1],ArrowDown:[0,-.1]}[event.key];
    if (turn) rotate(...turn);
    else if(event.key==='Home') reset();
    else return;
    event.preventDefault();
  };
  canvas.onpointerdown=e=>{
    if(e.button!==0 || !model || drag) return;
    canvas.setPointerCapture(e.pointerId);
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,moved:false};
  };
  canvas.onpointermove=e=>{
    if(drag?.id!==e.pointerId) return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if (!drag.moved && Math.hypot(dx,dy)<4) return;
    drag.moved=true;drag.x=e.clientX;drag.y=e.clientY;
    rotate(-dx/100,dy/100);
  };
  canvas.onpointerup=e=>{
    if(drag?.id!==e.pointerId) return;
    if (measuring && !drag.moved && model) {
      if (frame) { cancelAnimationFrame(frame);paint(); }
      pick(e);
    }
    drag=null;
  };
  canvas.onlostpointercapture=()=>{drag=null;};

  // Only one request from this editor can run at a time. A change immediately
  // invalidates the displayed mesh and coalesces any newer queued edits.
  let generation=0, body=null, timer, running=false, pending=false;
  function invalidate(note) {
    generation++;
    clearTimeout(timer);
    pending=false;body=null;model=null;projected=null;drag=null;
    size.textContent='';
    status.textContent=note;
    el('Refresh3d').hidden=true;
    axis.hidden=true;
    el('Measure').disabled=true;
    mode(false);
  }
  async function load() {
    if(running) { pending=true;return; }
    running=true;
    const token=generation;
    try {
      const response=await fetch('/api/manual/preview',{method:'POST',body,headers:{'Content-Type':'application/json'}});
      const data=await response.json();
      if(token!==generation) return;
      if(data.busy) {
        status.textContent='Waiting for local SolidCraft…';
        timer=setTimeout(load,750);
      } else if(!response.ok || data.error) {
        el('Refresh3d').hidden=false;
        status.textContent=data.error || 'Preview unavailable.';
        onPreview(data.invalid ? 'invalid' : 'unavailable', status.textContent);
      } else {
        const m=data.measurements;
        center=m.bbox_min_mm.map((n,i)=>(n+m.bbox_max_mm[i])/2);
        size.textContent=m.bbox_mm.map(format).join(' × ')+' mm';
        el('Refresh3d').hidden=true;
        corners=cornerIndices(data.mesh);
        model=data;
        status.textContent=data.simplified?'Simplified mesh':'Live solid';
        el('Measure').disabled=false;
        onPreview('ready');
        repaint();
      }
    } catch {
      if(token===generation) {
        el('Refresh3d').hidden=false;
        status.textContent='Preview unavailable.';
        onPreview('unavailable', status.textContent);
      }
    } finally {
      running=false;
      if(pending) { pending=false;load(); }
    }
  }
  el('Refresh3d').onclick=()=>{if(body && !running) { clearTimeout(timer);load(); }};
  reset();
  return {
    axisVector() {
      if(!direction) return null;
      return {...direction,length:direction.length*canvas.getBoundingClientRect().width/width};
    },
    update(design,feature) {
      extrusion=feature;
      canvas.classList.remove('editing');
      if(model) {
        status.textContent=model.simplified?'Simplified mesh':'Live solid';
        repaint();
      }
      const next=JSON.stringify(design);
      if(next===body) return;
      onPreview('checking');
      const incomplete=design.features.some(f=>f.enabled && f.shape==='polygon' && f.points.length<3);
      invalidate(incomplete?'Add at least three corners.':'Building local preview…');
      if(incomplete) return;
      body=next;
      timer=setTimeout(load,260);
    },
    editing() {
      canvas.classList.add('editing');
      status.textContent='Release to rebuild';
    },
    close() { invalidate('');reset(); }
  };
}
