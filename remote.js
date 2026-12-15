"use strict";
const $ = id => document.getElementById(id);
const cameras = {left_wrist:"左腕", head:"头部", right_wrist:"右腕"};
const names = {left_arm:"左臂",head:"头部",base:"底盘",lift:"升降",right_arm:"右臂"};
const icons = {
  arm:"M3 21h12M6 21l3-9-5-6 4-3 6 7-3 11M12 8l6-4 4 4-2 4m-2-8-2-2",
  head:"M3 7h18v11H3zM8 12h1m6 0h1M12 7V3",
  base:"M2 16h20v5H2zM12 13V2m-5 5 5-5 5 5",
  lift:"M3 12h18M8 6l4-4 4 4M8 18l4 4 4-4",
};
let zoom;
const dialog = document.querySelector("dialog");
$("close").onclick = () => dialog.close();
Object.entries(cameras).forEach(([key,label],i) => {
  const fig = document.createElement("figure");
  fig.innerHTML = '<figcaption><i>0'+(i+1)+'</i>'+label+'<span></span></figcaption>'+
    '<button class="preview" aria-label="放大'+label+'鱼眼画面" id="'+key+'">等待画面</button>';
  $("cameras").append(fig);
  $(key).onclick = () => {
    zoom = key;
    dialog.showModal();
    enlarge();
  };
});
function enlarge(){
  const source = $(zoom).firstElementChild;
  if (!source) { $("zoom").textContent = $(zoom).textContent; return; }
  const copy = source.cloneNode();
  if (copy.tagName === "CANVAS") copy.getContext("2d").drawImage(source,0,0);
  $("zoom").replaceChildren(copy);
}
for(const [part,label] of Object.entries(names)){
  const arm = part.endsWith("_arm");
  const step = arm ? "MoveP · 5 mm" : part==="lift" ? "40 mm/s" : part==="head" ? "0.2 rad/s" : "80 mm/s";
  const card = document.createElement("article");
  card.innerHTML = '<h3><svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"><path d="'+icons[arm?"arm":part]+'"/></svg>'+label+'<span>'+step+'</span></h3>'+
    '<div class="pad"></div><div class="read" id="read-'+part+'"></div>';
  $("controls").append(card);
  function add(component,op,text,wide=false){
    const button = document.createElement("button");
    const name = label+" "+text.replace(/[↑↓↶↷]/g,"").trim();
    button.disabled = true;
    button.dataset.component = component;
    button.dataset.op = op;
    button.textContent = text;
    button.setAttribute("aria-label",name);
    if(wide) button.className = "wide";
    button.onclick = () => move(component,op,name);
    card.querySelector(".pad").append(button);
  }
  if(arm){
    for(const axis of "xyz") for(const sign of "-+") add(part,axis+sign,axis.toUpperCase()+" "+sign);
    const grip = part.replace("arm","gripper");
    add(grip,"open","张爪"); add(grip,"close","合爪");
  }else if(part==="lift"){
    add(part,"up","↑ 上升",true); add(part,"down","↓ 下降",true);
  }else{
    const head = part==="head";
    add(part,head?"up":"forward",head?"↑ 抬头":"↑ 前进",true);
    add(part,"left","↶ 左转"); add(part,"right","右转 ↷");
    add(part,head?"down":"back",head?"↓ 低头":"↓ 后退",true);
  }
}

// Synthetic workspace illustration. Never drawn for a physical camera.
function demoFrame(key,state){
  const canvas = document.createElement("canvas");
  canvas.width=800; canvas.height=600;
  const c = canvas.getContext("2d");
  const side = key==="head"?0:key==="left_wrist"?1:-1;
  const arm = state[side===1?"left_arm":"right_arm"]?.position_m;
  const [yaw,pitch] = state.head?.positions_rad || [0,0];
  c.translate(400,300);
  c.beginPath(); c.arc(0,0,382,0,Math.PI*2); c.clip();
  const light = c.createRadialGradient(0,-140,50,0,0,390);
  light.addColorStop(0,"#526878");light.addColorStop(1,"#172330");
  c.fillStyle=light;c.fillRect(-400,-300,800,600);
  c.save();
  c.rotate(side*.24);
  c.translate(side?side*90+(arm[1]-side*.25)*900:yaw*330,
              side?(arm[0]-.4)*900:30-pitch*330+(state.lift.height_m-.65)*600);
  c.strokeStyle="#b4d9ea48";c.lineWidth=2;
  for(let i=-12;i<=12;i++){
    c.beginPath();c.moveTo(i*28,-500);c.quadraticCurveTo(i*80,100,i*120,600);c.stroke();
    c.beginPath();c.moveTo(-700,i*54-140);c.quadraticCurveTo(0,i*54+140,700,i*54-140);c.stroke();
  }
  function poly(color,...xy){
    c.fillStyle=color;c.beginPath();
    for(let i=0;i<xy.length;i+=2)c.lineTo(xy[i],xy[i+1]);
    c.closePath();c.fill();
  }
  function box(x,y,size,top,front,right){
    c.save();c.translate(x,y);c.scale(size,size);
    poly("#0004",-52,32,60,46,113,-2,-5,-25);
    poly(front,-52,-42,24,-28,24,45,-52,30);
    poly(right,24,-28,59,-53,59,18,24,45);
    poly(top,-52,-42,-17,-65,59,-53,24,-28);
    c.restore();
  }
  box(-158,-100,.8,"#94f5e0","#43bbac","#248983");
  box(135,-63,.7,"#9ccafa","#559ad3","#316299");
  box(0,38,side?1.35:1,"#ffd092","#ee9045","#b6542c");
  c.restore();
  for(const sign of [-1,1]){
    c.save(); c.scale(sign,1);
    const which = (side || -sign)===1?"left":"right";
    const pos = state[which+"_arm"].position_m;
    c.translate(side?0:145-sign*(pos[1]+sign*.25)*750,side?0:65-(pos[0]-.4)*760);
    c.rotate(side?0:-.33);
    const gap = (state[which+"_gripper"]?.position ?? .6)*48;
    c.translate(gap,0);
    poly("#111c29",50,335,50,147,32,94,58,83,99,147,120,335);
    poly("#94a9bc",60,320,60,165,39,99,55,91,86,154,99,320);
    poly("#dceaf3",72,330,73,178,111,167,138,330);
    c.restore();
  }
  c.strokeStyle="#eaffffbf";c.lineWidth=2;
  for(let i=0;i<4;i++){c.rotate(Math.PI/2);c.beginPath();c.moveTo(8,0);c.lineTo(27,0);c.stroke();}
  canvas.setAttribute("aria-label",cameras[key]+"合成示意");
  return canvas;
}
function render(view){
  const {images,state,demo,enabled} = view;
  $("mode").textContent = demo?"离线模拟":enabled?"实机控制":"实机只读";
  $("robot").textContent = "H1";
  $("feed").textContent = demo?"合成示意 · 未连接机器人":Object.keys(images).length+" / 3 路 · "+fps+" fps";
  for(const [key,label] of Object.entries(cameras)){
    const src = images[key], btn = $(key);
    const stamp = btn.previousElementSibling.querySelector("span");
    stamp.textContent = demo?"DEMO":src?String(src.captured_at).slice(11,23):"无信号";
    if(demo) btn.replaceChildren(demoFrame(key,state));
    else if(src){
      btn.replaceChildren(src.img);
    }else btn.textContent="暂无"+label+"画面";
  }
  if(dialog.open) enlarge();
  for(const button of document.querySelectorAll(".pad button")){
    button.disabled = !connected || !enabled;
  }
  for(const part of ["left_arm","right_arm"]){
    const pose=state[part];
    $("read-"+part).textContent = pose?pose.frame_id+" · XYZ (mm)\n"+pose.position_m.map(x=>Math.round(x*1000)).join(" / "):"TCP 未返回";
  }
  $("read-lift").textContent = state.lift?Math.round(state.lift.height_m*1000)+" mm":"高度未返回";
  $("read-head").textContent = "偏航 / 俯仰"+"\n"+
    (state.head?.positions_rad.map(x=>(x*180/Math.PI).toFixed(1)+"°").join(" / ")||"");
  $("read-base").textContent="直行 0.08 m/s\n转向 0.20 rad/s";
  $("notice").textContent = demo?"模拟用于检查按钮和控制通道。示意图不代表真实视野或运动结果。":"源时间 UTC · 手臂按各自臂根坐标移动 · 指令回执不代表物理到位。";
}
let fps = "…", frames = 0, since = performance.now(), lastFrame = 0;
function refresh(){
  const socket = new WebSocket("ws://"+location.host+"/remote/preview");
  socket.binaryType = "arraybuffer";
  let rendered = 0;
  socket.onmessage = async ({data})=>{
    const bytes = new DataView(data).getUint32(0);
    const view = JSON.parse(new TextDecoder().decode(new Uint8Array(data,4,bytes)));
    let offset = 4+bytes;
    const decoded = [];
    for(const [key,src] of Object.entries(view.images)){
      const blob = new Blob([new Uint8Array(data,offset,src.length)],{type:"image/jpeg"});
      offset += src.length;
      const img = new Image();
      img.src = URL.createObjectURL(blob);
      img.alt = cameras[key]+"鱼眼 "+src.captured_at;
      src.img = img;
      decoded.push(img.decode().catch(()=>{URL.revokeObjectURL(img.src); delete view.images[key]}));
    }
    socket.send(JSON.stringify({seq:view.seq,zoom:dialog.open?zoom:null}));
    await Promise.all(decoded);
    if(socket.readyState!==1 || view.seq<=rendered){
      for(const src of Object.values(view.images)) URL.revokeObjectURL(src.img.src);
      return;
    }
    for(const old of document.querySelectorAll(".preview img")) URL.revokeObjectURL(old.src);
    rendered=view.seq;
    lastFrame=performance.now();
    frames++; if(lastFrame-since>=1500){
      fps=(1000*frames/(lastFrame-since)).toFixed(1);
      since=lastFrame;frames=0;
    }
    render(view);
  };
  socket.onclose=()=>{
    $("feed").textContent="画面断开 · 重连中";
    for(const key in cameras){
      const old=$(key).querySelector("img");
      if(old) URL.revokeObjectURL(old.src);
      $(key).textContent="画面不可用";
    }
    if(dialog.open) enlarge();
    setTimeout(refresh,750);
  };
}
setInterval(()=>{
  if(lastFrame && performance.now()-lastFrame>500) $("feed").textContent="画面延迟 · "+Math.round(performance.now()-lastFrame)+" ms 未更新";
},200);
let connected=false, channel, seq=0, tick=0, lastAck=0;
const result=$("result"), sent=new Map();
function send(action,part,op,name){
  if(channel.readyState!==1 || !tick){
    result.textContent="控制通道未连接";
    return;
  }
  const id=++seq;
  if(action==="move" && channel.bufferedAmount>0){
    result.textContent="链路忙，未发送";
    return;
  }
  sent.set(id,{time:performance.now(),name});
  channel.send(JSON.stringify({action,part,op,seq:id,tick}));
  if(name) result.textContent=name+" · 发送中";
}
function move(part,op,name){send("move",part,op,name)}
$("stop").onclick=()=>send("stop",null,null,"停止全部");
function release(){if(connected)send("release",null,null,"释放控制")}
window.addEventListener("pagehide",release);
document.addEventListener("visibilitychange",()=>{if(document.hidden)release()});
function connect(){
  channel=new WebSocket("ws://"+location.host+"/control");
  channel.onmessage=({data})=>{
    const reply=JSON.parse(data);
    if(reply.tick){
      tick=reply.tick;connected=true;
      document.querySelectorAll(".pad button").forEach(b=>{
        b.classList.toggle("active",!!reply.active && b.dataset.component===reply.active[0] && b.dataset.op===reply.active[1]);
      });
      return;
    }
    const info=sent.get(reply.seq);
    sent.delete(reply.seq);
    if(!info||reply.seq<=lastAck)return;
    lastAck=reply.seq;
    $("rid").textContent="#"+lastAck+" · "+Math.round(performance.now()-info.time)+" ms";
    if(info.name)result.textContent=info.name+" · "+(reply.error||"已处理");
  };
  channel.onclose=()=>{
    connected=false;tick=0;sent.clear();
    result.textContent="控制连接中断，请核实停稳";
    setTimeout(connect,750);
  };
}
connect();
refresh();
