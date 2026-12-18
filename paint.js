'use strict';
const drawingModel = document.getElementById('drawingModel');
const modelStatus = document.getElementById('modelStatus');
if (drawingModel) {
  fetch('/api/drawing/profile').then(r=>{if(!r.ok)throw Error();return r.json()})
    .then(d=>{drawingModel.value=d.profile.model==='gpt-6.3-astra'?'astra':'default'})
    .catch(()=>{modelStatus.textContent='모델 설정을 읽을 수 없습니다.'});
  drawingModel.onchange=async()=>{
    const profile=drawingModel.value==='astra'
      ? {model:'gpt-6.3-astra',effort:'low'} : {model:'default',effort:'default'};
    try {
      const r=await fetch('/api/drawing/profile',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(profile)});
      if(!r.ok)throw Error();
      modelStatus.textContent='그림 작업 전용 설정을 저장했습니다.';
    } catch {modelStatus.textContent='저장 실패. 설정을 다시 확인하세요.'}
  };
}
const el = id => document.getElementById(id);
const stage = document.querySelector('main');
const under = el('under'), paint = el('paint'), live = el('live');
const ctx = c => c.getContext('2d');
let strokes = [], future = [], current, pan, space, source, zoom=1, x=0, y=0;
function report(){
  el('status').textContent = source ? strokes.length+'획 · '+Math.round(zoom*100)+'%' : '바탕 PNG를 여세요.';
}
function transform(){
  el('paper').style.transform = 'translate('+x+'px,'+y+'px) scale('+zoom+')';
  report();
}
el('fit').onclick = () => {
  zoom=Math.min(stage.clientWidth/paint.width,stage.clientHeight/paint.height);
  x=(stage.clientWidth-paint.width*zoom)/2;
  y=(stage.clientHeight-paint.height*zoom)/2;
  transform();
};
function color(v){
  el('ink').value=v;
  el('hex').textContent=v;
}
for(const v of ['#201b25','#593b36','#985333','#da9143','#ffe69a','#402436','#ad3830','#ff6826','#ffba38','#fff6cc','#212632','#414352','#756765','#b19c84','#efe1c5']){
  const b=document.createElement('button');
  b.style.background=v; b.title=v; b.onclick=()=>color(v);
  el('swatches').append(b);
}
color('#da9143');
el('ink').oninput=e=>color(e.target.value);
for(const [id,out,unit] of [['size','widthText',' px'],['alpha','alphaText','%']]){
  el(id).oninput=()=>el(out).textContent=el(id).value+unit;
  el(id).oninput();
}
function draw(canvas,s){
  const c=ctx(canvas);
  c.globalAlpha=s.alpha/100;
  c.lineJoin=c.lineCap='round';
  c.lineWidth=s.size;
  c.strokeStyle=s.color;
  c.beginPath();
  c.moveTo(...s.points[0]);
  for(const p of s.points)c.lineTo(...p);
  c.stroke();
  c.globalAlpha=1;
}
function clear(c){ctx(c).clearRect(0,0,c.width,c.height)}
const targets=['base','shade','line'];
function protection(){
  const id=el('protected').valueAsNumber;
  return Number.isSafeInteger(id)&&id>0&&id!==759 ? id : null;
}
function replay(){
  clear(paint);
  for(const t of targets) strokes.filter(s=>s.target===t).forEach(s=>draw(paint,s));
  report();
}
el('undo').onclick=()=>{if(strokes.length){future.push(strokes.pop());replay()}};
el('redo').onclick=()=>{if(future.length){const s=future.pop();strokes.push(s);replay()}};
el('pick').onclick=()=>el('pick').ariaPressed=String(el('pick').ariaPressed!=='true');
window.onkeydown=e=>{
  if(e.code==='Space'){space=true;e.preventDefault()}
  if(e.code==='KeyI')el('pick').click();
  if(e.ctrlKey && ['KeyZ','KeyY'].includes(e.code)){
    e.preventDefault(); el(e.shiftKey||e.code==='KeyY'?'redo':'undo').click();
  }
};
window.onkeyup=e=>{if(e.code==='Space')space=false};
window.onblur=()=>space=false;
stage.onwheel=e=>{
  e.preventDefault();
  const u=e.clientX-stage.offsetLeft,v=e.clientY;
  const z=Math.max(.02,Math.min(24,zoom*(e.deltaY<0?1.2:1/1.2)));
  x=u-(u-x)*z/zoom;y=v-(v-y)*z/zoom;zoom=z;transform();
};
function point(e){
  const r=live.getBoundingClientRect();
  return [(e.clientX-r.left)/zoom,(e.clientY-r.top)/zoom];
}
stage.onpointerdown=e=>{
  if(!source||!e.isPrimary||e.button>1)return;
  stage.setPointerCapture(e.pointerId);
  if(space||e.button===1){pan=[e.clientX-x,e.clientY-y];return}
  const p=point(e);
  if(el('pick').ariaPressed==='true'){
    const c=ctx(document.createElement('canvas'));
    for(const layer of [under,paint])c.drawImage(layer,Math.floor(p[0]),Math.floor(p[1]),1,1,0,0,1,1);
    color('#'+Array.from(c.getImageData(0,0,1,1).data.slice(0,3),n=>n.toString(16).padStart(2,'0')).join(''));
    el('pick').click();return;
  }
  if(!protection()||!targets.includes(el('target').value)){
    el('status').textContent='보호 선화 ID와 채색 대상을 지정하세요.';return;
  }
  el('protected').disabled=true;
  current={target:el('target').value,color:el('ink').value,size:+el('size').value,alpha:+el('alpha').value,points:[p]};
  draw(live,current);
};
stage.onpointermove=e=>{
  if(!e.isPrimary)return;
  if(pan){x=e.clientX-pan[0];y=e.clientY-pan[1];transform()}
  if(current){
    current.points.push(point(e));
    clear(live);draw(live,current);
  }
};
stage.onpointerup=e=>{
  if(!e.isPrimary)return;
  pan=null;
  if(!current)return;
  current.points.push(point(e));
  draw(paint,current);clear(live);
  strokes.push(current);current=null;future=[];report();
};
stage.onpointercancel=()=>{pan=current=null;clear(live)};
function loadFile(id,fn){
  el(id).onchange=async e=>{
    const file=e.target.files[0];e.target.value='';
    if(!file || (strokes.length&&!confirm('현재 획을 교체할까요?')))return;
    try{await fn(file)}catch(err){el('status').textContent=err.message}
  };
}
loadFile('base',async file=>{
  const image=await createImageBitmap(file);
  source=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer()))).join('.');
  for(const c of [under,paint,live]){c.width=image.width;c.height=image.height}
  ctx(under).drawImage(image,0,0);image.close();
  el('protected').disabled=false;el('protected').value='';
  strokes=[];future=[];el('fit').click();
});
loadFile('open',async file=>{
  const doc=JSON.parse(await file.text());
  if(!source||doc.source!==source||!protection()||doc.protectedId!==protection()||doc.version!==2||!doc.strokes.every(s=>
    targets.includes(s.target)&&/^#[0-9a-f]{6}$/i.test(s.color)&&s.size>=1&&s.size<=240&&s.alpha>=1&&s.alpha<=100&&
    s.points.length&&s.points.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))))
    throw Error('바탕 또는 획 데이터가 일치하지 않습니다.');
  el('protected').disabled=true;strokes=doc.strokes;future=[];replay();
});
function download(blob,name){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
el('save').onclick=()=>source&&download(new Blob([JSON.stringify({version:2,protectedId:protection(),source,strokes})]),'Atlas.json');
el('png').onclick=()=>{
  if(!source)return;
  const a=document.createElement('a');
  const t=el('target').value;
  if(!protection()||!targets.includes(t))return;
  const layer=paint.cloneNode(false);
  strokes.filter(s=>s.target===t).forEach(s=>draw(layer,s));
  a.href=layer.toDataURL();a.download='Atlas-'+protection()+'-'+t+'.png';a.click();
};
