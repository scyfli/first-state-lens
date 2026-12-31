// The lens: drag it over Delaware and the panel lists what is on record there.
// Map: assets/lens-base.json (static). Records: lens/data/points.json (weekly, etl/sources/lens_points.py).
// Everything runs in the browser; a location is never sent anywhere.
const ok=r=>{if(!r.ok)throw new Error(r.url+' '+r.status);return r.json()};
Promise.all([fetch('/assets/lens-base.json').then(ok),fetch('/lens/data/points.json').then(ok)]).then(([B,P])=>{
const D={co:B.co,nb:B.nb,roads:B.roads,T:B.T,F:P.food,C:P.childcare,S:P.schools,desc:P.desc,sen:B.senate.map(d=>[d[0],P.senate[d[0]],d[1]]),rep:B.house.map(d=>[d[0],P.house[d[0]],d[1]])};
const $=i=>document.getElementById(i),cv=$('map'),g=cv.getContext('2d'),lens=$('lens'),zoom=document.querySelector('.zoom'),stage=document.querySelector('.stage');
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';'),K=0.776046407066546,calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
const C={sea:'#1c6a86',nb:'#2a7a96',nbl:'#4b92aa',land:'#ecd29b',edge:'#0b3a4d',road:'#fffaf0',ink:'#0a2834'};
const TY=[{k:'F',n:'Food places',c:'#00573f',on:true},{k:'C',n:'Child care',c:'#b5420a',on:true},{k:'S',n:'Schools',c:'#5a2b82',on:true}];
const mx=x=>x*K,pt=TY.flatMap((t,ti)=>D[t.k].map(r=>({t:ti,r,x:mx(r[3]),y:-r[4]})));
const conv=l=>l.map(p=>[mx(p[0]),-p[1]]),land=D.co.map(c=>c.r.map(conv)),nb=D.nb.map(conv),roads=D.roads.map(r=>[r[0],conv(r[1])]),towns=D.T.map(t=>({n:t[0],s:t[1],x:mx(t[2]),y:-t[3],e:t[4]}));
const inside=(x,y,r)=>{let c=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const a=r[i],b=r[j];if(a[1]>y!==b[1]>y&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])c=!c}return c};
const seat=(s,x,y)=>s.find(d=>d[2].some(r=>inside(x/K,-y,r)));
let W=0,H=0,k=1,ox=0,oy=0,R=120,M=6,dpr=1,base,pos={x:mx(-75.52),y:-39.155},small=false,raf=0,anim=0;
const sx=x=>x*k+ox,sy=y=>y*k+oy,MI=69.05;
function trace(c,polys,f,h){c.beginPath();for(const r of polys){r.forEach((p,i)=>i?c.lineTo(f(p[0]),h(p[1])):c.moveTo(f(p[0]),h(p[1])));c.closePath()}}
function paint(c,f,h,z){ // z = how far in we are, 0 for the whole state
 c.fillStyle=C.sea;c.fillRect(0,0,W,H);trace(c,nb,f,h);c.fillStyle=C.nb;c.fill();c.strokeStyle=C.nbl;c.lineWidth=1;c.stroke();
 const all=land.flat();if(!z){c.save();c.translate(0,7);trace(c,all,f,h);c.fillStyle=C.edge;c.fill();c.restore()}
 trace(c,all,f,h);c.fillStyle=C.land;c.fill();c.strokeStyle='#8f7440';c.lineWidth=z?2:1.2;c.setLineDash([6,5]);c.stroke();c.setLineDash([]);
 c.lineJoin=c.lineCap='round';for(const pass of z?[0,1]:[1]){for(const [b,l] of roads){c.beginPath();l.forEach((p,i)=>i?c.lineTo(f(p[0]),h(p[1])):c.moveTo(f(p[0]),h(p[1])));const w=z?(b?7:4):(b?2.6:1.3);c.lineWidth=pass?w:w+2.5;c.strokeStyle=pass?C.road:'#b89a5c';c.stroke()}}}
function text(c,s,x,y,o={}){c.font=(o.w||700)+' '+(o.s||13)+'px Overpass,Arial,sans-serif';c.textAlign=o.a||'left';c.textBaseline='middle';if(o.h){c.lineWidth=o.hw||4;c.lineJoin='round';c.strokeStyle=o.h;c.strokeText(s,x,y)}c.fillStyle=o.c||C.ink;c.fillText(s,x,y)}
function bake(){base=document.createElement('canvas');base.width=W*dpr;base.height=H*dpr;const c=base.getContext('2d');c.scale(dpr,dpr);paint(c,sx,sy,0);
 for(const p of pt){if(!TY[p.t].on)continue;c.globalAlpha=.5;c.fillStyle=TY[p.t].c;c.beginPath();c.arc(sx(p.x),sy(p.y),small?1.1:1.5,0,7);c.fill()}c.globalAlpha=1;
 const s=small?12:13.5,used=[];const fs=c=>{c.font='700 '+s+'px Overpass,Arial,sans-serif'};fs(c);const all=land.flat(),dry=(X,Y)=>{const x=(X-ox)/k,y=(Y-oy)/k;return all.some(r=>inside(x,y,r))};
 const side=small?14:26,left=[],right=[];
 for(const t of [...towns].sort((a,b)=>b.e-a.e)){const w=c.measureText(t.n).width,X=sx(t.x),Y=sy(t.y);let ok=0;for(const [dx,dy,al] of [[7,0,'left'],[-7,0,'right'],[0,-12,'center'],[0,12,'center'],[7,-9,'left'],[-7,-9,'right'],[7,10,'left'],[-7,10,'right'],[16,16,'left'],[-16,16,'right'],[16,-17,'left'],[-16,-17,'right']]){const x0=X+dx-(al==='right'?w:al==='center'?w/2:0),b=[x0-2,Y+dy-s/2-1,x0+w+2,Y+dy+s/2+1];if(b[0]<4||b[2]>W-4||used.some(u=>b[0]<u[2]&&b[2]>u[0]&&b[1]<u[3]&&b[3]>u[1]))continue;used.push(b,[X-3,Y-3,X+3,Y+3]);
  const mid=(b[0]+b[2])/2,wet=!dry(mid,Y+dy);c.fillStyle='#fff';c.strokeStyle=C.ink;c.lineWidth=2;c.beginPath();c.arc(X,Y,3,0,7);c.fill();c.stroke();
  text(c,t.n,X+dx,Y+dy,{a:al,s,c:wet?'#fff':C.ink,h:wet?C.sea:C.land,hw:4});ok=1;break}t.shown=ok}
 const sea=(s2,lo,la,o)=>text(c,s2,sx(mx(lo)),sy(-la),{c:'#cfe6ee',w:600,s:small?12:16,a:'center',...o});sea('Delaware Bay',-75.21,39.09);if(!small)sea('Atlantic',-74.93,38.62);
 sea('Twelve-Mile Circle',-75.62,39.875,{s:small?11:14});}
function fit(){const r=stage.getBoundingClientRect();W=r.width;H=r.height;small=innerWidth<=900;dpr=Math.min(devicePixelRatio||1,2);cv.width=W*dpr;cv.height=H*dpr;
 const pn=document.querySelector('.panel').offsetWidth,inn=document.querySelector('.intro').offsetWidth,top=small?26:92,bot=small?20:36;k=(H-top-bot)/1.392;const w=.737*K*k;
 const l=small?0:inn+40,rt=small?W:W-pn-24;ox=(l+rt)/2-w/2-mx(-75.79)*k;oy=top+39.842*k;R=small?82:Math.min(128,(rt-l)*.24);lens.style.width=lens.style.height=2*R+'px';bake();draw()}
const MZ=()=>k*M/ (small?1:1);
function near(){let b,bd=1e9;for(const t of towns){const d=Math.hypot(t.x-pos.x,t.y-pos.y);if(d<bd){bd=d;b=t}}return[b,bd*MI]}
function draw(){g.setTransform(dpr,0,0,dpr,0,0);g.drawImage(base,0,0,W,H);const X=sx(pos.x),Y=sy(pos.y),z=k*M,f=x=>(x-pos.x)*z+X,h=y=>(y-pos.y)*z+Y;
 g.save();g.shadowColor='#0a283488';g.shadowBlur=26;g.shadowOffsetY=10;g.fillStyle=C.sea;g.beginPath();g.arc(X,Y,R,0,7);g.fill();g.restore();
 g.save();g.beginPath();g.arc(X,Y,R,0,7);g.clip();paint(g,f,h,1);
 const vis=under();const lab=[];for(const p of vis){const a=f(p.x),b=h(p.y);g.fillStyle=TY[p.t].c;g.strokeStyle='#fff';g.lineWidth=1.5;g.beginPath();g.arc(a,b,vis.length>150?3.6:5.5,0,7);g.fill();g.stroke()}
 for(const t of towns){const a=f(t.x),b=h(t.y);if(Math.hypot(a-X,b-Y)<R*.95){text(g,t.n,a,b-14,{a:'center',s:16,w:800,h:C.land,hw:5});lab.push([a-50,b-24,a+50,b-4])}}
 if(vis.length<150)for(const p of vis){const a=f(p.x),b=h(p.y),n=p.r[0].length>20?p.r[0].slice(0,18).trim()+'…':p.r[0],w=n.length*6.4,bx=[a+8,b-7,a+8+w,b+7];if(Math.hypot(a+w/2-X,b-Y)>R*.72||lab.some(u=>bx[0]<u[2]&&bx[2]>u[0]&&bx[1]<u[3]&&bx[3]>u[1]))continue;lab.push(bx);text(g,n,a+9,b,{s:12.5,h:C.land,hw:3})}
 g.strokeStyle='#ffffff';g.globalAlpha=.9;g.lineWidth=1.5;g.beginPath();g.moveTo(X-7,Y);g.lineTo(X+7,Y);g.moveTo(X,Y-7);g.lineTo(X,Y+7);g.strokeStyle=C.ink;g.stroke();g.globalAlpha=1;g.restore();
 g.lineWidth=7;g.strokeStyle='#fff';g.beginPath();g.arc(X,Y,R,0,7);g.stroke();g.lineWidth=2;g.strokeStyle=C.edge;g.beginPath();g.arc(X,Y,R+4,0,7);g.stroke();
 $('mi').textContent=(2*R/z*MI).toFixed(1)+' miles';
 lens.style.transform='translate('+(X-R)+'px,'+(Y-R)+'px)';const zy=Y+R+68>H?Y-R-62:Y+R+18;zoom.style.transform='translate('+Math.max(4,Math.min(W-190,X-92))+'px,'+zy+'px)'}
function under(all){const r=R/(k*M),o=[];for(const p of pt){if(!all&&!TY[p.t].on)continue;const a=p.x-pos.x,b=p.y-pos.y;if(Math.abs(a)<r&&Math.abs(b)<r){const d=Math.hypot(a,b);if(d<r){p.d=d*MI;o.push(p)}}}return o}
const day=s=>new Date(s+'T12:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'});
const far=[['Wilmington',-75.5466,39.7447],['Dover',-75.5244,39.1582],['Rehoboth Beach',-75.0760,38.7210]];
let tm=0,sel=null;function panel(){const [t,md]=near(),land0=land.flat().some(r=>inside(pos.x,pos.y,r));
 $('town').textContent=land0?(md<2.5?t.n:'Near '+t.n):"You've left Delaware";$('miles').innerHTML=far.map(f=>'<dt>'+f[0]+'</dt><dd>'+Math.round(Math.hypot(mx(f[1])-pos.x,-f[2]-pos.y)*MI)+'</dd>').join('');
 const slug=n=>n.normalize('NFKD').replace(/['".\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');const row=(l,s)=>{const d=land0&&seat(s,pos.x,pos.y);return '<p>'+(d?'<a href="/lawmakers/'+slug(d[1][0])+'/"><b>'+esc(d[1][0])+'</b></a>':'<b>No district here</b>')+'<span>'+l+(d?' '+d[0]+', '+d[1][1]:'')+'</span></p>'};$('who').innerHTML=row('Senate',D.sen)+row('House',D.rep);
 const a=under(1);TY.forEach((q,i)=>$('t'+i).firstChild.lastChild.textContent=a.filter(p=>p.t===i).length.toLocaleString());
 const v=a.filter(p=>TY[p.t].on).sort((x,y)=>(y===sel)-(x===sel)||x.d-y.d);$('list').scrollTop=0;
 $('list').innerHTML=v.slice(0,50).map(p=>{const r=p.r;let s,dt;
 if(p.t===0){s=day(r[5]);dt='<p>'+esc(r[1])+', '+esc(r[2])+'</p>'+(r[6].length?'<p><b>What the inspector wrote down on '+s+':</b></p><ul>'+r[6].map(i=>'<li>'+esc(D.desc[i])+'</li>').join('')+'</ul>':'<p>'+s+": No violation listed for this inspection in the state\'s file.</p>")+'<a href="'+esc(r[7]||'/inspections/')+'">Full record</a>'}
 else if(p.t===1){s=r[5]?'For '+r[5]+' children':'';dt='<p>'+esc(r[1])+', '+esc(r[2])+'</p><p>'+esc(r[6])+'</p><a href="/childcare/">Child care records</a>'}
 else{s='School';dt='<p>'+esc(r[1])+', '+esc(r[2])+'</p><a href="/schools/">School report cards</a>'}
 return '<li><details'+(p===sel?' open':'')+'><summary style="--c:'+TY[p.t].c+'"><i></i><b>'+esc(r[0])+'</b><small>'+s+'</small></summary><div class="d">'+dt+'</div></details></li>'}).join('')+(v.length>50?'<li class="m">The 50 closest of '+v.length.toLocaleString()+'. Look closer to narrow it down.</li>':v.length?'':'<li class="m">Nothing on record under the lens. Move it, or show a wider area.</li>')}
function go(){if(!raf)raf=requestAnimationFrame(()=>{raf=0;draw()});clearTimeout(tm);tm=setTimeout(panel,90)}
const lim=()=>{const a=sx(pos.x),b=sy(pos.y);pos.x=(Math.max(small?R*.5:40,Math.min(W-(small?R*.5:40),a))-ox)/k;pos.y=(Math.max(small?R*.6:70,Math.min(H-R*.45,b))-oy)/k};
function fly(x,y,m){cancelAnimationFrame(anim);const a={...pos},m0=M,m1=m||M;if(calm){pos={x,y};M=m1;lim();go();return}const t0=performance.now(),T=Math.min(1500,500+Math.hypot(x-a.x,y-a.y)*1100);const st=n=>{const u=Math.min(1,(n-t0)/T),e=u<.5?4*u*u*u:1-Math.pow(-2*u+2,3)/2;pos={x:a.x+(x-a.x)*e,y:a.y+(y-a.y)*e};M=m0+(m1-m0)*e;go();if(u<1)anim=requestAnimationFrame(st)};anim=requestAnimationFrame(st)}
let dg=null;lens.addEventListener('pointerdown',e=>{sel=null;cancelAnimationFrame(anim);lens.setPointerCapture(e.pointerId);dg={x:e.clientX-sx(pos.x),y:e.clientY-sy(pos.y)}});lens.addEventListener('pointermove',e=>{if(!dg)return;pos={x:(e.clientX-dg.x-ox)/k,y:(e.clientY-dg.y-oy)/k};lim();go()});for(const n of['pointerup','pointercancel'])lens.addEventListener(n,()=>dg=null);
cv.addEventListener('click',e=>{sel=null;const r=cv.getBoundingClientRect();const X=e.clientX-r.left,Y=e.clientY-r.top;let b=towns.find(t=>Math.hypot(sx(t.x)-X,sy(t.y)-Y)<12);fly(b?b.x:(X-ox)/k,b?b.y:(Y-oy)/k)});
lens.addEventListener('keydown',e=>{const s=R/(k*M)*.4,v={ArrowLeft:[-s,0],ArrowRight:[s,0],ArrowUp:[0,-s],ArrowDown:[0,s]}[e.key];if(v){e.preventDefault();cancelAnimationFrame(anim);pos={x:pos.x+v[0],y:pos.y+v[1]};lim();go()}else if(e.key==='+'||e.key==='=')near2(1.5);else if(e.key==='-')near2(1/1.5)});
const near2=q=>{M=Math.max(2.5,Math.min(60,M*q));go()};$('zi').onclick=()=>near2(1.6);$('zo').onclick=()=>near2(1/1.6);lens.addEventListener('wheel',e=>{e.preventDefault();near2(e.deltaY<0?1.12:1/1.12)},{passive:false});
$('tog').innerHTML=TY.map((t,i)=>'<button id="t'+i+'" aria-pressed="true" style="--c:'+t.c+'"><b><i></i><span>0</span></b>'+t.n+'</button>').join('');TY.forEach((t,i)=>$('t'+i).onclick=e=>{t.on=!t.on;$('t'+i).setAttribute('aria-pressed',t.on);bake();go()});
document.querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{const[x,y]=b.dataset.p.split(',');fly(mx(+x),-y,14)});
$('me').onclick=()=>{const no=()=>$('msg').textContent='Your browser did not share a location. Search for your town instead.';if(!navigator.geolocation)return no();$('msg').textContent='Finding you. Your location stays on this device.';navigator.geolocation.getCurrentPosition(p=>{$('msg').textContent='';fly(mx(p.coords.longitude),-p.coords.latitude,14)},no,{timeout:8000})};
const q=$('q'),idx=pt.map(p=>[(p.r[0]+' '+p.r[1]+' '+p.r[2]).toLowerCase(),p]);let hit=[];q.addEventListener('input',()=>{const s=q.value.toLowerCase().trim().split(/\s+/).filter(Boolean),u=s.join(' ');if(u.length<2){$('hits').innerHTML='';hit=[];return}
 hit=[...towns.filter(t=>t.n.toLowerCase().startsWith(u)).slice(0,3).map(t=>({n:t.n,s:'Town',x:t.x,y:t.y,m:8})),...idx.filter(i=>s.every(w=>i[0].includes(w))).slice(0,6).map(i=>({n:i[1].r[0],s:i[1].r[1]+', '+i[1].r[2],x:i[1].x,y:i[1].y,m:26,p:i[1]}))].slice(0,6);$('hits').innerHTML=hit.map((h,i)=>'<li><button data-i="'+i+'"><b>'+esc(h.n)+'</b><small>'+esc(h.s)+'</small></button></li>').join('')||'<li><p>Nothing by that name. Try the town.</p></li>'});
const pick=i=>{const h=hit[i];if(!h)return;sel=h.p||null;$('hits').innerHTML='';fly(h.x,h.y,h.m);if(small)stage.scrollIntoView({behavior:calm?'auto':'smooth',block:'center'})};$('hits').onclick=e=>{const b=e.target.closest('button');if(b)pick(b.dataset.i)};q.onkeydown=e=>{if(e.key==='Enter')pick(0);if(e.key==='Escape')$('hits').innerHTML=''};
new ResizeObserver(fit).observe(stage);fit();panel();document.fonts.load('700 14px Overpass').then(()=>{fit()});if(!calm){pos={x:mx(-75.55),y:-39.74};draw();setTimeout(()=>fly(mx(-75.5244),-39.1582,7),500)}
}).catch(e=>{document.getElementById('msg').textContent='The map did not load. Reload the page to try again.';console.error(e)})
