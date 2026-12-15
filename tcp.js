"use strict";
const $=id=>document.getElementById(id);
const names={left_wrist:"左腕",head:"头部",right_wrist:"右腕"};
const sides={left:"左臂",right:"右臂"};
const labels=["X","Y","Z","Qx","Qy","Qz","Qw"];
const fmt=values=>values.map(x=>x.toFixed(4)).join("  ");
let view, pick=0, active=localStorage.getItem("target"), timer, revision=0;
async function api(name,body={}){
  const response=await fetch("/"+name,{method:"POST",headers:{"X-CUA":"1","Content-Type":"application/json"},body:JSON.stringify(body)});
  if(name==="archive"&&response.ok)return response.blob();
  const data=await response.json();
  if(!response.ok) throw Object.assign(Error(data.message),{rejected:response.status===400});
  return data;
}
for(const [key,label] of Object.entries(names)){
  const fig=document.createElement("figure");
  fig.innerHTML='<figcaption>'+label+'<span id="stamp-'+key+'"></span><button class="zoomBtn" aria-label="放大'+label+'">放大</button></figcaption><div class="shot" id="'+key+'">采集中</div>';
  fig.querySelector("button").onclick=()=>{
    if($("capture").disabled||!view?.images[key])return;
    show(key,$("zoom")); document.querySelector("dialog").showModal();
  };
  $("cameras").append(fig);
}
$("close").onclick=()=>document.querySelector("dialog").close();
function show(key,box){
  const img=new Image();
  img.alt=names[key]+"鱼眼 · 点击取坐标";
  img.src=view.images[key].url;
  img.onclick=e=>locate(key,img,e);
  box.replaceChildren(img);
}
function clearPoint(){
  pick++;
  document.querySelectorAll(".pin").forEach(pin=>pin.remove());
  for(const id of ["pixel","base","root"]) $(id).textContent="—";
}
async function locate(source,img,e){
  if($("capture").disabled)return;
  const r=img.getBoundingClientRect();
  const scale=Math.min(r.width/img.naturalWidth,r.height/img.naturalHeight);
  const x=(e.clientX-r.left-r.width/2)/scale+img.naturalWidth/2;
  const y=(e.clientY-r.top-r.height/2)/scale+img.naturalHeight/2;
  if(!(x>=0&&x<img.naturalWidth&&y>=0&&y<img.naturalHeight))return;
  const pixel=[Math.floor(x),Math.floor(y)];
  clearPoint();
  const serial=pick;
  if(document.querySelector("dialog").open)document.querySelector("dialog").close();
  const parent=$(source),thumb=parent.querySelector("img"),rect=thumb.getBoundingClientRect(),box=parent.getBoundingClientRect();
  const k=Math.min(rect.width/img.naturalWidth,rect.height/img.naturalHeight);
  const pin=document.createElement("span");
  pin.className="pin";pin.textContent="⊕";
  pin.style.left=rect.left-box.left+rect.width/2+(x-img.naturalWidth/2)*k+"px";
  pin.style.top=rect.top-box.top+rect.height/2+(y-img.naturalHeight/2)*k+"px";
  parent.append(pin);
  $("pixel").textContent=names[source]+"  "+pixel.join(", ");
  $("info").textContent="正在估计深度…";
  try{
    const p=await api("locate",{source,pixel,token:view.token});
    if(serial!==pick)return;
    $("base").textContent=fmt(p.base);$("root").textContent=fmt(p.left_root);
    $("info").textContent=p.warnings.length?"深度边界 · 估计可能不可靠":"MoGe 估计 · 未写入目标";
  }catch(err){if(serial===pick)$("info").textContent=err.message}
}
for(const [side,label] of Object.entries(sides)){
  const article=document.createElement("article");
  article.innerHTML='<h3>'+label+'<span>'+side+'_work_tcp</span></h3><div class="current" id="now-'+side+'"></div><div class="fields target-panel"></div><div class="line target-panel"><button class="fill">读取'+label+'快照姿态</button><button class="submit" disabled>执行'+label+'目标</button></div>';
  for(const key of labels){
    const field=document.createElement("label");
    field.textContent=key;
    const input=document.createElement("input");
    input.setAttribute("aria-label",label+" "+key);
    input.inputMode="decimal";input.id=side+key;field.append(input);
    article.querySelector(".fields").append(field);
  }
  article.querySelector(".fill").onclick=()=>{
    const pose=view?.tcp[side];if(!pose)return;
    [...pose.position_m,...pose.orientation].forEach((x,i)=>$(side+labels[i]).value=x.toFixed(7));
  };
  article.querySelector(".submit").onclick=()=>submit(side);
  const jog = document.createElement("div");
  jog.className = "jog-panel";
  jog.hidden = true;
  for(const axis of ["X","Y","Z"]){
    for(const direction of [-1,1]){
      const button = document.createElement("button");
      button.textContent = axis + (direction < 0 ? " −" : " +");
      button.setAttribute("aria-label", label + " TCP " + button.textContent);
      button.disabled = true;
      button.onclick = () => sendTarget("jog", side, {axis,step_mm:direction * Number($("stepMm").value)});
      jog.append(button);
    }
  }
  article.append(jog);
  $("arms").append(article);
}
function controls(){
  document.querySelectorAll(".submit,.jog-panel button").forEach(b=>b.disabled=!view?.live||!!active);
  $("stop").disabled=!active||!view?.live;
  $("check").hidden=!active;
  $("rid").textContent=active||"";
}
$("armMode").onchange=()=>{
  const jog=$("armMode").value==="jog";
  $("stepRow").hidden=!jog;
  $("targetUnits").hidden=jog;
  document.querySelectorAll(".target-panel").forEach(panel=>panel.hidden=jog);
  document.querySelectorAll(".jog-panel").forEach(panel=>panel.hidden=!jog);
};
async function capture(){
  $("capture").disabled=true;
  clearPoint();$("info").textContent="采集中…";
  try{
    view=await api("capture");
    clearPoint();$("save").disabled=!Object.keys(view.images).length;
    $("resume").hidden=!view.paused;
    if(view.active && !active){active=view.active;localStorage.setItem("target",active);query("status")}
    $("mode").textContent=view.live?"实机控制":"只读";
    if(view.live&&!aux)connectDrive();
    if(!view.live)$("auxState").textContent="只读";
    $("stamp").textContent="关节快照 "+view.stamp;
    for(const key in names){
      const src=view.images[key];
      $("stamp-"+key).textContent=src?src.stamp.slice(11,23):"无信号";
      if(src)show(key,$(key));else $(key).textContent="缺少图像";
    }
    for(const side in sides){
      const pose=view.tcp[side];
      $("now-"+side).textContent=pose?"快照 XYZ  "+fmt(pose.position_m):"缺少工作 TCP 反馈";
    }
    $("info").textContent="点击图像取点 · 目标输入保持不变";
  }catch(e){$("info").textContent="采集失败，未更新 · "+e.message}
  $("capture").disabled=false;controls();
}
function report(data){
  $("result").textContent=data.state+" · "+data.request_id.slice(0,8)+(data.error?" · "+data.error:"");
  $("resume").hidden=!data.queue_paused;
  if(["queued","dispatching","running"].includes(data.state))timer=setTimeout(()=>query("status"),400);
  else {active=null;localStorage.removeItem("target")}
  controls();
}
async function submit(side){
  if(active)return;
  const fields=labels.map(k=>$(side+k).value.trim());
  const nums=fields.map(Number);
  if(fields.includes("")||!nums.every(Number.isFinite)){ $("result").textContent="请先填写完整位置和姿态";return }
  await sendTarget("submit",side,{xyz:nums.slice(0,3),q:nums.slice(3)});
}
async function sendTarget(action,side,values){
  if(active||!view?.live)return;
  active=crypto.randomUUID();localStorage.setItem("target",active);
  controls();$("result").textContent=sides[side]+" · 提交中";
  const serial=++revision;
  try{
    const data=await api(action,{id:active,side,...values});
    if(serial===revision)report(data);
  }catch(e){
    if(serial!==revision)return;
    if(e.rejected){active=null;localStorage.removeItem("target")}
    $("result").textContent=e.message;controls();
  }
}
async function query(action){
  if(!active)return;
  clearTimeout(timer);
  const serial=++revision;
  try{const data=await api(action,{id:active});if(serial===revision)report(data)}
  catch(e){if(serial===revision)$("result").textContent=e.message}
}
$("check").onclick=()=>query("status");
$("stop").onclick=()=>query("stop");
$("resume").onclick=async()=>{
  try{await api("resume");$("resume").hidden=true;$("result").textContent="已恢复共享队列"}
  catch(e){$("result").textContent=e.message}
};
$("capture").onclick=capture;


$("save").onclick=async()=>{
  const token=view.token;
  try{
    const blob=await api("archive",{token});
    const link=document.createElement("a");
    link.href=URL.createObjectURL(blob);
    link.download="h1-"+token+".zip";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }catch(err){$("info").textContent=err.message}
};

const dialog=document.querySelector("dialog");
let liveZoom=null;
for(const [key,label] of Object.entries(names)){
  const button=document.createElement("button");
  button.id="stream-"+key;
  button.setAttribute("aria-label","放大"+label+"实时画面");
  button.disabled=true;
  button.innerHTML="<img alt=''><span>"+label+"</span>";
  button.onclick=()=>{
    liveZoom=key;
    $("zoom").classList.add("live");
    $("zoom").replaceChildren(button.firstChild.cloneNode());
    dialog.showModal();
  };
  $("streams").append(button);
}
dialog.addEventListener("close",()=>{
  liveZoom=null;
  $("zoom").classList.remove("live");
  $("zoom").replaceChildren();
});
function paintLive(key,img){
  const button=$("stream-"+key);
  const old=button.firstChild;
  if(old.src)URL.revokeObjectURL(old.src);
  button.disabled=!img;
  button.lastChild.textContent=names[key]+(img?" · LIVE":" · 无信号");
  old.replaceWith(img||new Image());
  if(liveZoom===key)$("zoom").replaceChildren(img?img.cloneNode():"实时画面中断");
}
function connectPreview(){
  const socket=new WebSocket("ws://"+location.host+"/preview");
  socket.binaryType="arraybuffer";
  let count=0,start=performance.now(),watchdog;
  const reset=()=>{
    clearTimeout(watchdog);
    watchdog=setTimeout(()=>socket.close(),2500);
  };
  reset();
  socket.onmessage=async({data})=>{
    reset();
    const bytes=new DataView(data).getUint32(0);
    const meta=JSON.parse(new TextDecoder().decode(new Uint8Array(data,4,bytes)));
    telemetry(meta.state);
    let offset=4+bytes;
    const frames={};
    for(const [key,src] of Object.entries(meta.images)){
      const buffer=new Uint8Array(data,offset,src.length);
      offset+=src.length;
      if(!Object.hasOwn(names,key))continue;
      const img=new Image();
      img.alt=names[key]+"实时画面 "+src.captured_at;
      img.src=URL.createObjectURL(new Blob([buffer],{type:"image/jpeg"}));
      frames[key]=img;
    }
    await Promise.all(Object.entries(frames).map(async([key,img])=>{
      try{await img.decode()}catch{URL.revokeObjectURL(img.src);delete frames[key]}
    }));
    if(socket.readyState!==1){
      for(const img of Object.values(frames))URL.revokeObjectURL(img.src);
      return;
    }
    for(const key in names)paintLive(key,frames[key]);
    const elapsed=performance.now()-start;
    count++;
    if(elapsed>=1000){
      const n=Object.keys(frames).length;
      $("feed").textContent=n+" / 3 路"+(n?" · "+(count*1000/elapsed).toFixed(1)+" fps":" · 等待相机");
      count=0;start=performance.now();
    }
    socket.send(JSON.stringify({seq:meta.seq,zoom:liveZoom}));
  };
  socket.onclose=()=>{
    telemetry(null);
    clearTimeout(watchdog);
    for(const key in names)paintLive(key,null);
    $("feed").textContent="预览断开 · 正在重连";
    setTimeout(connectPreview,1500);
  };
}


const pads={
  left_gripper:["左夹爪",["open","张爪"],["close","合爪"]],
  head:["头部",["up","↑ 抬头"],["left","↶ 左转"],["right","右转 ↷"],["down","↓ 低头"]],
  base:["底盘",["forward","↑ 前进"],["left","↶ 左转"],["right","右转 ↷"],["back","↓ 后退"]],
  lift:["升降",["up","↑ 上升"],["down","↓ 下降"]],
  right_gripper:["右夹爪",["open","张爪"],["close","合爪"]]
};
let aux, tick=0, seq=0;
const pending=new Map();
for(const [part,[label,...options]] of Object.entries(pads)){
  const card=document.createElement("article");
  card.innerHTML='<h3>'+label+'<span id="feedback-'+part+'"></span></h3><div class="pad"></div>';
  for(const [op,text] of options){
    const button=document.createElement("button");
    button.type="button";
    button.disabled=true;
    button.textContent=text;
    button.dataset.part=part;
    button.dataset.op=op;
    const name=label+" "+text.replace(/[↑↓↶↷]/g,"").trim();
    button.setAttribute("aria-label",name);
    if(options.length===2)button.className="wide";
    button.onclick=()=>drive("move",part,op,name);
    card.lastChild.append(button);
  }
  $("controls").append(card);
}
const keys=document.querySelectorAll("#controls button");
function drive(action,part,op,name){
  if(!tick||aux.readyState!==1)return;
  if(action==="move"&&aux.bufferedAmount){
    $("auxState").textContent="通道忙，本次未发送";
    return;
  }
  pending.set(++seq,{name,start:performance.now()});
  aux.send(JSON.stringify({action,part,op,seq,tick}));
}
function releaseDrive(){drive("release",null,null,"释放本页连续控制")}
$("release").onclick=releaseDrive;
window.addEventListener("pagehide",releaseDrive);
document.addEventListener("visibilitychange",()=>{if(document.hidden)releaseDrive()});
function connectDrive(){
  aux=new WebSocket("ws://"+location.host+"/aux");
  aux.onmessage=({data})=>{
    const msg=JSON.parse(data);
    if(msg.tick){
      if(!tick){
        $("auxState").textContent="控制已连接";
        $("release").disabled=false;
        keys.forEach(b=>b.disabled=false);
      }
      tick=msg.tick;
      keys.forEach(b=>b.classList.toggle("active",b.dataset.part===msg.active?.[0]&&b.dataset.op===msg.active?.[1]));
      return;
    }
    const info=pending.get(msg.seq);
    pending.delete(msg.seq);
    if(info)$("auxState").textContent=info.name+" · "+(msg.error||"已处理 "+Math.round(performance.now()-info.start)+" ms");
  };
  aux.onclose=()=>{
    pending.clear();tick=0;
    keys.forEach(b=>{b.disabled=true;b.classList.remove("active")});
    $("release").disabled=true;
    $("auxState").textContent="连续控制未连接 · 重连中";
    setTimeout(connectDrive,1500);
  };
}
function telemetry(state){
  const angles=state?.head?.positions_rad;
  $("feedback-head").textContent=angles?angles.map(a=>(a*180/Math.PI).toFixed(1)+"°").join(" / "):"";
  const h=state?.lift?.height_m;
  $("feedback-lift").textContent=Number.isFinite(h)?Math.round(h*1000)+" mm":"";
}

capture();
if(active)query("status");
connectPreview();
