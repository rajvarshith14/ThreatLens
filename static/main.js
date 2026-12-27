const $=id=>document.getElementById(id)
const esc=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]))
const stamp=t=>esc(t.slice(0,19).replace('T',' '))
const seconds=n=>new Date((n||0)*1000).toISOString().slice(11,21)
const pages=['Overview','Live surveillance','Recorded video','AI detection','Security alerts','Incident history','Evidence gallery','Analytics','Privacy settings','Operators & audit','System settings']
const icons=['M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z','M2 5h13v14H2z M15 10l7-4v12l-7-4','M3 4h18v16H3z M10 8l6 4-6 4z','M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6 M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0','M12 3L2 21h20z M12 9v5 M12 17v1','M3 12a9 9 0 1 0 2-6L3 9 M3 4v5h5 M12 7v5l4 2','M3 4h18v16H3z M3 17l6-6 4 4 3-3 5 5 M16 8h1','M4 3v18h17 M8 16v-5 M13 16V5 M18 16V9','M12 2L3 6v5q0 7 9 11 9-4 9-11V6z M8 12l3 3 5-6','M8 4a4 4 0 1 0 .1 0 M2 21v-3q6-8 12 0v3 M16 5q7 3 0 7 M17 15q5 1 5 6','M3 6h5m4 0h9 M3 17h11m4 0h3 M8 3h4v6H8z M14 14h4v6h-4z']
let data,page=0,audio,timer,last,offset=0,polling=false,run='',seekBusy=false
function toast(message){
 $('toast').textContent=message;$('toast').hidden=false
 clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,5000)
 if($('detail').open) $('notice').textContent=message
}
window.onunhandledrejection=e=>toast(e.reason.message)
async function api(path,body){
 const form=body instanceof FormData
 const res=await fetch(path,body===undefined?{}:{method:'POST',headers:{'X-ThreatLens':'local',...(form?{}:{'Content-Type':'application/json'})},body:form?body:JSON.stringify(body)})
 if(res.status===401){$('feed').removeAttribute('src');$('detail').close();if(!$('auth').open)$('auth').showModal();throw Error('Sign in to continue')}
 if(!res.ok)throw Error((await res.json().catch(()=>({}))).error||res.statusText)
 return path.startsWith('/export')?res.blob():res.json()
}
function toggleSound(){
 if(audio){audio.close();audio=null}else audio=new AudioContext()
 $('sound').textContent=audio?'Sound on':'Sound off'
}
async function logout(){releaseBrowser();stopPreview();await api('/logout',{});location.reload()}
$('auth').oncancel=e=>e.preventDefault()
function setupGuidance(){
 const form=$('login'), fields=form.elements
 const password=fields.password, operator=fields.namedItem('name')
 password.autocomplete='new-password'
 const hint=document.createElement('small')
 hint.id='passwordHint'
 hint.setAttribute('aria-live','polite')
 password.setAttribute('aria-describedby',hint.id)
 password.after(hint)
 $('loginError').setAttribute('role','alert')
 function validate(){
  const n=Array.from(password.value).length
  const missing=8-n
  const valid=n>=8&&n<=256
  const nameLength=Array.from(operator.value.trim()).length
  hint.textContent=!n?'Use 8–256 characters.':missing>0?
   `Add ${missing} more character${missing===1?'':'s'} to reach 8.`:
   valid?'✓ Password length accepted.':'Use at most 256 characters.'
  hint.className=valid?'ok':n?'Medium':''
  password.setCustomValidity(valid?'':hint.textContent)
  const error=nameLength>40?'Use at most 40 characters for the operator name.':
   !nameLength&&operator.value?'Enter an operator name.':''
  operator.setCustomValidity(error)
  $('loginError').textContent=error
 }
 form.addEventListener('input',validate)
 form.addEventListener('change',validate)
 validate()
}
$('login').onsubmit=async e=>{
 e.preventDefault()
 try{await api('/login',new FormData(e.target));location.reload()}
 catch(err){$('loginError').textContent=err.message}
}
async function boot(){
 const setup=await api('/setup')
 if(!setup.user){
  if(setup.hosted)$('auth').querySelector('p').textContent='Shared monitoring station. Browser camera frames are sent to this server when you choose Use camera. Raw evidence may be retained.'
  $('authTitle').textContent=setup.first?'Create local administrator':'Operator sign-in'
  if(setup.first){$('enter').textContent='Create account & start camera';setupGuidance()}
  $('auth').showModal();return
 }
 data=await api('/api/status')
 configureCamera(setup.hosted)
 if(!setup.hosted&&data.state.status==='Stopped')await api('/control/camera',{})
 $('nav').innerHTML=pages.map((name,i)=>i===9&&!data.admin?'':`${({0:'<small>Monitoring</small>',4:'<small>Investigation</small>',8:'<small>Administration</small>'})[i]||''}<button id="nav${i}" onclick="go(${i})"><svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" viewBox="0 0 24 24"><path d="${icons[i]}"/></svg>${name}</button>`).join('')
 await go(0);setInterval(tick,950)
}
async function sourceCommand(action,body={}){
 if(!['pause','seek'].includes(action)){
  if(capture)cameraMessage('Browser camera released.')
  releaseBrowser()
 }
 const result=await api('/control/'+action,body)
 if(action==='upload')pickedVideo={file:body.get('video'),run:result.run}
 if(action==='recording')pickedVideo=null
 await tick()
}
function startSource(){
 if(page===2)return sourceCommand('play')
 if($('cameraChoice').value!=='native')return openBrowserCamera()
 return sourceCommand('camera')
}
$('upload').onsubmit=async e=>{e.preventDefault();toast('Loading video…');await sourceCommand('upload',new FormData(e.target));await library()}
$('seek').oninput=()=>seekBusy=true
$('seek').onchange=async e=>{seekBusy=false;await sourceCommand('seek',{time:+e.target.value})}
async function change(c){
 data.config=(await api('/settings',c)).config
 await tick()
}
async function go(i){
 if(i>2)closeSmooth()
 page=i;offset=0
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.id==='nav'+i))
 $('title').textContent=pages[i];$('view').innerHTML=''
 $('desk').hidden=i>2;$('metrics').hidden=i>2
 $('upload').hidden=i!==2
 $('cameraPanel').hidden=i===2
 $('library').hidden=true
 if(i===2)await library()
 $('rail').hidden=i===1;$('desk').style.gridTemplateColumns=i===1?'1fr':''
 $('screen').style.height=i===1?'65vh':''
 if(i===1&&!data.state.live&&!hostedMode&&$('cameraChoice').value==='native')await sourceCommand('camera')
 if(i===2&&data.state.live)await sourceCommand('stop')
 await tick()
 if([3,8,10].includes(i))settings()
 if([4,5,6].includes(i))await historyPage()
 if(i===7)await analytics()
 if(i===9)await operators()
}
function eventHTML(e,gallery=false){
 return `<button class="event" onclick="details('${e.id}')">${e.thumb?`<img loading="lazy" alt="Masked snapshot" src="/file/${e.id}/privacy.jpg">`:''}<span><strong class="${e.severity}">${e.severity}</strong> · ${e.id.slice(0,8)}<span>${esc(e.category)}</span><small>${stamp(e.time)}<br>${esc(e.source)} · ${esc(e.status)}<br>${esc(e.collection)}</small></span></button>`
}
function check(key,name){
 return `<label><input type="checkbox" ${data.config[key]?'checked':''} ${!data.admin&&['blur','protected'].includes(key)?'disabled':''} onchange="change({${key}:this.checked})"> ${name}</label>`
}
async function tick(){
 if(polling||$('auth').open)return
 polling=true
 try{
 const currentCapture=capture
 data=await api('/api/status')
 const {state:s,config:c,totals:a}=data
 syncSmooth(s)
 if(currentCapture&&currentCapture===capture&&(s.run!==capture.run||['Stopped','Error'].includes(s.status))){
  releaseBrowser();cameraMessage('Browser camera released.')
 }
 const connected=['Running','Paused','Connected'].includes(s.status)
 $('clock').textContent=new Date().toLocaleString()
 $('identity').textContent=data.user+' · '+(data.admin?'Admin':'Operator')
 $('health').innerHTML=`<strong>● Online</strong>　Camera ${s.live&&connected?'connected':'off'}　 /　AI ${s.ai}`
 $('warning').textContent=[s.error,!c.blur?'Preview masking off · Admin only':'',!c.protected?'Masked clips off':'',data.free<1?'Low disk space':'',s.pending? s.pending+' rules pending confirmation':''].filter(Boolean).join('  ·  ')
 const list=(await api('/api/events?limit=6')).rows
 if(last!==undefined&&list[0]&&last!==list[0].id){
  toast(list[0].category+' · '+list[0].severity)
  if(audio){let osc=audio.createOscillator();osc.connect(audio.destination);osc.start();osc.stop(audio.currentTime+.18)}
 }
 last=list[0]?.id||''
 const failed=list.find(e=>e.collection.startsWith('Warning'))
 if(failed)$('warning').textContent+=' '+failed.collection
 const panel=$('results')
 if(page===4&&panel&&!offset&&Date.now()-(+panel.dataset.at||0)>4000){panel.dataset.at=Date.now();await results()}
 if(page>2)return
 $('metrics').innerHTML=['Active cameras','People','Other objects','Open alerts','Critical total','Analysis FPS'].map((v,i)=>`<div><small>${v}</small><b class="${i===4&&a.critical?'Critical':''}">${[+(s.live&&connected),s.people??'—',s.objects??'—',a.active,a.critical,s.fps??'—'][i]}</b></div>`).join('')
 $('source').textContent=s.source||(page===2?'Recorded video':hostedMode?'Device camera':'Laptop webcam')
 $('status').textContent=s.status
 $('status').className=connected?'ok':'High'
 $('hud').textContent=data.ready?`${s.resolution}   /   ${s.latency} ms   /   ${(c.blur||!data.admin)?'Masked':'Unmasked'}   /   ${s.frames} frames`:''
 $('empty').textContent=s.error||(s.status==='Stopped'?(page===2?'Select a recording above':'Start the webcam to monitor'):'Waiting for frames…')
 $('hud').hidden=!data.ready
 if(data.ready&&s.strike_rule&&s.people>=2&&s.frames>6&&s.fps>0&&s.fps<4)$('warning').textContent+=' Low frame rate may miss rapid motions. Try a recorded clip.'
 if(data.ready&&s.live)$('hud').textContent+=' / '+s.capture_fps+' input FPS / '+s.age_ms+' ms processing / '+s.dropped+' dropped'
 if(data.ready)$('hud').textContent+=' / '+(s.poses||0)+' poses'+(s.strike_rule?' / Strike rule on':'')+(s.specialist?' / Gun + knife on':'')
 let show=data.ready
 $('empty').hidden=show;$('feed').hidden=!show
 if(show&&run!==s.run){
  stopPreview();run=s.run
  if(hostedMode){previewRun=run;refreshPreview(run)}
  else $('feed').src='/video_feed?run='+run+'&t='+Date.now()
 }
 if(!show){run='';stopPreview();$('feed').removeAttribute('src')}
 $('start').textContent=page===2?'Play':'Start camera'
 $('pause').hidden=s.live||!connected
 $('pause').textContent=s.status==='Paused'?'Resume':'Pause'
 $('playback').hidden=!s.duration
 if(s.duration){
  $('seek').max=Math.max(0,s.duration-.01)
  if(!seekBusy)$('seek').value=s.position||0
  $('position').textContent=seconds(s.position)+' / '+seconds(s.duration)
  const marks=(await api('/api/events?limit=200&source='+encodeURIComponent(s.source))).rows
  $('markers').innerHTML=marks.map(e=>`<button onclick="sourceCommand('seek',{time:${e.position}})">${seconds(e.position)} · ${esc(e.category)}</button>`).join('')
 }
 $('switches').innerHTML=Object.entries({overlay:'Overlay',boxes:'Boxes',labels:'Labels',ids:'Track IDs',blur:'Face blur'}).map(([k,v])=>check(k,v)).join('')
 let html=list.map(e=>eventHTML(e)).join('')||'<p>No alerts recorded.</p>'
 if($('recent').innerHTML!==html)$('recent').innerHTML=html
 if(page===0&&(!$('overview')||Date.now()-Number($('overview').dataset.at)>5500)){
  const d=await api('/analytics')
  if(page===0){$('view').innerHTML=`<div id="overview" data-at="${Date.now()}">${performancePanel()}${charts(d)}</div>`;plot(d.samples)}
 }
 }catch(error){
  $('health').textContent='Connection interrupted'
  stopPreview()
  releaseBrowser()
  $('warning').textContent=error.message
  $('feed').hidden=true
  $('feed').removeAttribute('src')
  run=''
 }finally{polling=false}
}
const select=(k,items,first='',value='')=>`<select aria-label="${k}" name="${k}">${first?`<option value="">${first}</option>`:''}${items.map(v=>`<option ${v===value?'selected':''}>${esc(v)}</option>`).join('')}</select>`
const query=()=>new URLSearchParams(new FormData($('filters'))).toString()
async function historyPage(){
 let {options}=await api('/api/events')
 if(![4,5,6].includes(page))return
 $('view').innerHTML=`<form id="filters"><input name="q" placeholder="Search ID, source or notes"><input type="date" name="date">${Object.entries(options).map(([k,v])=>select(k,v,'Any '+k)).join('')}<button class="primary">Filter</button>${data.admin?'<button type="button" onclick="exportData()">Export JSON</button>':''}</form><div id="results"></div>`
 $('filters').onsubmit=e=>{e.preventDefault();offset=0;results()}
 await results()
}
async function exportData(){
 let a=document.createElement('a')
 a.href=URL.createObjectURL(await api('/export?'+query(),{}));a.download='incidents.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
async function results(){
 const {rows}=await api('/api/events?'+query()+'&offset='+offset)
 if(!$('results'))return
 $('results').innerHTML=(rows.length?(page===6?`<div class="grid">${rows.map(e=>`<section>${e.thumb?`<img loading="lazy" alt="Masked snapshot" src="/file/${e.id}/privacy.jpg">`:''}${eventHTML({...e,thumb:false})}<small>Open for files and playback</small></section>`).join('')}</div>`:`<section>${rows.map(e=>eventHTML(e)).join('')}</section>`):'<p>No matching incidents.</p>')+`<div class="bar">${offset?'<button onclick="offset-=40;results()">Previous</button>':''}${rows.length===40?'<button onclick="offset+=40;results()">Next</button>':''}</div>`
}
async function details(id){
 const e=await api('/incident/'+id),url='/file/'+id+'/',d=e.detail
 $('content').innerHTML=`<h2>${esc(e.category)}</h2><p>${id}<br>${stamp(e.time)} · ${esc(e.source)} · ${seconds(e.position)}<br>${esc(d.reason)} · ${d.confirmation_frames} observations · Track ${esc(d.track||'—')}</p>
 <strong class="${e.severity}">${e.severity} · ${esc(e.collection)}</strong><p id="notice" role="alert"></p>
 ${e.files.some(f=>f.name==='privacy.jpg')?`<img alt="Privacy preview" src="${url}privacy.jpg">`:''}
 ${e.files.some(f=>f.name==='privacy.mp4')?`<video controls preload="none" src="${url}privacy.mp4"></video>`:''}
 <form id="review">${select('status',data.statuses,'',e.status)}<textarea name="notes" placeholder="Operator notes">${esc(e.notes)}</textarea><button class="primary">Save review</button></form>
 <div class="bar"><button id="verify">Verify hashes</button><button id="report">Generate PDF</button></div>
 <p>Hashes detect changes. They do not prove authenticity.</p>
 ${e.files.map(f=>`<p><a target="_blank" href="${url+f.name}">${f.private?'Restricted · ':''}${f.name}</a> ${data.admin?`<a href="${url+f.name}?download">Download</a>`:''}</p>`).join('')}
 <details><summary>Detection metadata & reviews</summary><pre>${esc(JSON.stringify([e.detail,e.history],null,2))}</pre></details>
 ${data.admin?'<button id="clean" class="danger">Remove expired evidence</button>':''}`
 if(!$('detail').open)$('detail').showModal()
 $('review').onsubmit=async ev=>{ev.preventDefault();await api('/incident/'+id,Object.fromEntries(new FormData(ev.target)));await details(id);toast('Review saved');if($('results'))results()}
 $('verify').onclick=async()=>{let v=await api('/verify/'+id,{});toast(Object.entries(v).map(([k,b])=>k+(b?' ✓':' MISSING OR CHANGED')).join(' · ')||'No files')}
 $('report').onclick=async()=>{let f=await api('/report/'+id,{});await details(id);$('notice').innerHTML=`<a target="_blank" href="${url+f.name}">Open new report</a>`}
 if($('clean'))$('clean').onclick=async()=>{
 let confirm=prompt('Permanently remove all evidence files for '+id+'? This cannot be undone. Type the full ID to confirm.')
 if(confirm){await api('/cleanup/'+id,{confirm});await details(id);if($('results'))results()}
 }
}
function performancePanel(){
 return `<section><div class="row"><h2>Workstation</h2>CPU ${data.cpu}%　Memory ${data.ram}%　Free ${data.free} GB　Evidence ${(data.usage/1048576).toFixed(1)} MB　<strong>SQLite connected</strong></div></section>`
}
const table=rows=>rows.length?`<table><tr>${Object.keys(rows[0]).map(k=>`<th>${esc(k)}</th>`).join('')}</tr>${rows.map(r=>`<tr>${Object.values(r).map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</table>`:'<p>No records yet.</p>'
function settings(){
 let c=data.config
 let fields=page===3?{confidence:'General confidence',weapon:'Knife / weapon confidence',scan_interval:'Live weapon scan interval (s, 0 = every frame)',weapon_hold:'Specialist confirmation (s)',strike_speed:'Arm speed (torso lengths/s)',classes:'Class filter, comma separated',hold:'Confirmation (s)',crowd:'Crowd size',dwell:'Loitering (s)',unattended:'Unattended (s)',speed:'Fast movement (units/s)',cooldown:'Cooldown (s)',left:'Zone left %',top:'Zone top %',right:'Zone right %',bottom:'Zone bottom %'}:page===10?{camera:'Camera index',width:'Capture width',size:'YOLO image size',stride:'Process every N frames',pre:'Pre-event (s)',post:'Post-event (s)',retention:'Retention (days)'}:{}
 let switches=page===3?{pose:'Pose analysis',strikes:'Possible strikes',specialist:'Gun and knife model',zone:'Restricted Zone A'}:page===8?{blur:'Mask preview',protected:'Save masked video copy'}:{}
 $('view').innerHTML=`<section><h2>${pages[page]}</h2><p>${page===8?'Raw snapshots and clips remain admin-only. Masked snapshots are always created. Automatic masking can miss faces.':'Changing processing settings stops the current source. Restart it to apply the new values.'}</p>
 <form id="preferences">${Object.entries(fields).map(([k,v])=>`<label>${v}<input name="${k}" type="${typeof c[k]==='number'?'number':'text'}" step="any" value="${esc(c[k])}"></label>`).join('')}
 ${Object.entries(switches).map(([k,v])=>`<label><input type="checkbox" name="${k}" ${c[k]?'checked':''}> ${v}</label>`).join('')}
 ${page===10?`<label>Device (0 for CUDA) ${select('device',['cpu','0'],'',c.device)}</label>`:''}
 ${data.admin?'<button class="primary">Save settings</button>':'<p>Administrator access required to save.</p>'}</form></section>
 ${page===3?`<section><h2>Check a picture</h2>
<p>Test the gun and knife detector with a photo. The server processes the image without saving it as evidence. Use a recorded clip to check motion.</p>
<form id="photoCheck"><input type="file" required accept="image/jpeg,image/png,image/webp"><button class="primary">Analyze picture</button></form>
<p id="photoVerdict" role="status"></p><canvas id="photoView" hidden style="max-width:680px"></canvas></section>
<section><h2>Loaded checkpoints and classes</h2><p>Possible punch-like motion requires two visible poses and rapid arm extension. This rule cannot verify contact or injury.</p><pre>${esc(JSON.stringify(data.state.classes||'Start monitoring to inspect loaded classes',null,1))}</pre><p>Fight, assault, chase, forced entry and property damage · NOT CONFIGURED</p><p>Gun and knife detector · ${data.weapon_available?(c.specialist?'Installed and enabled':'Live detection disabled'):'Missing tinylens.onnx'}</p></section>`:''}
 ${page===10?performancePanel()+'<section><h2>System notifications</h2>'+table(data.system)+'</section>':''}`
 if($('photoCheck'))$('photoCheck').onsubmit=checkPhoto
 $('preferences').onsubmit=async e=>{
 e.preventDefault();let obj={}
 for(let k of [...Object.keys(fields),...Object.keys(switches),...(page===10?['device']:[])]){
 let input=e.target.elements[k]
 obj[k]=input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber:input.value
 }
 await change(obj);settings();toast('Settings saved')
 }
}
async function operators(){
 const d=await api('/operators')
 $('view').innerHTML=`<section><h2>Local accounts</h2><form id="create"><input name="name" placeholder="Operator name" required><input type="password" name="password" placeholder="8+ character password" required minlength="8">${select('role',['Operator','Admin'])}<button class="primary">Create account</button></form>${d.users.map((u,i)=>`<p>${esc(u.name)} · ${u.role}　${u.name===data.user?'Current account':`<button id="user${i}">${u.enabled?'Disable':'Enable'}</button>`}</p>`).join('')}</section><section><h2>Recent audit activity</h2>${table(d.audit)}</section>`
 d.users.forEach((u,i)=>{if($('user'+i))$('user'+i).onclick=async()=>{let f=new FormData();f.set('name',u.name);f.set('enabled',+!u.enabled);await api('/operators',f);operators()}})
 $('create').onsubmit=async e=>{e.preventDefault();await api('/operators',new FormData(e.target));operators()}
}
const graphs={people:'People',objects:'Other objects',fps:'Analysis FPS',latency:'Inference ms',density:'Person box area / frame'}
function charts(d){
 const total=d.groups.category.reduce((a,v)=>a+v.n,0)
 return `<div class="columns">${Object.entries(graphs).map(([k,title])=>`<section><h2>${title}</h2><canvas id="plot${k}" width="480" height="135"></canvas><small id="range${k}"></small></section>`).join('')}</div><h2>${total} incidents</h2><div class="columns">${Object.values(d.groups).map((rows,i)=>`<section><h2>${['Categories','Severity','Review status','Daily trend'][i]}</h2>${rows.map(r=>`<p>${esc(r.label)} · ${r.n}<br><meter min="0" max="${total}" value="${r.n}"></meter></p>`).join('')||'<p>No incidents</p>'}</section>`).join('')}</div>`
}
function plot(rows){
 for(let k in graphs){
 let ctx=$('plot'+k).getContext('2d'),values=rows.map(r=>r[k]),max=Math.max(.01,...values)
 ctx.strokeStyle='#303b48'
 for(let y=15;y<=125;y+=55){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(480,y);ctx.stroke()}
 ctx.strokeStyle='#61e2c7';ctx.lineWidth=3;ctx.beginPath()
 values.forEach((v,i)=>ctx.lineTo(i*478/Math.max(1,rows.length-1),125-v*110/max));ctx.stroke()
 $('range'+k).textContent=rows.length?'Latest '+values.at(-1)+' · Peak '+Math.max(...values):'No samples yet'
 }
}
async function analytics(){
 let d=await api('/analytics')
 if(page!==7)return
 $('view').innerHTML=`<form id="filters">${select('source',d.sources.map(r=>r.source),'All sources')}<input type="date" name="date"><label>Movement from<input type="time" name="from"></label><label>Until<input type="time" name="to"></label><button class="primary">Apply</button></form><div id="analysis"></div>`
 $('filters').onsubmit=async e=>{e.preventDefault();renderAnalysis(await api('/analytics?'+query()))}
 renderAnalysis(d)
}
function renderAnalysis(d){
 $('analysis').innerHTML=performancePanel()+charts(d)+`<div class="columns"><section><h2>Movement paths</h2><p>Latest ${d.samples.length} samples · Brighter areas show overlapping paths</p><canvas width="640" height="360" id="heat"></canvas></section><section><h2>Source activity</h2>${table(d.connections)}</section></div>`
 plot(d.samples)
 let ctx=$('heat').getContext('2d');ctx.fillStyle='#080e16';ctx.fillRect(0,0,640,360);ctx.globalCompositeOperation='lighter'
 for(let s of d.samples)for(let [,x,y,a,b] of JSON.parse(s.paths)){
 ctx.strokeStyle='rgba(254,106,40,.3)';ctx.lineWidth=4;ctx.shadowColor='#ff782d';ctx.shadowBlur=14;ctx.beginPath();ctx.moveTo(x*640,y*360);ctx.lineTo(a*640,b*360);ctx.stroke()
 }
}
async function library(){
 const videos=await api('/recordings')
 $('library').hidden=page!==2||!videos.length
 $('library').innerHTML=select('saved',videos,'Saved recordings')+'<button>Open</button>'
 $('library').onsubmit=e=>{e.preventDefault();const name=e.target.elements.saved.value;if(name)sourceCommand('recording',{name})}
}
boot()






async function checkPhoto(event){
 event.preventDefault()
 const form=event.target, button=form.querySelector('button'), verdict=$('photoVerdict')
 const canvas=$('photoView'), ctx=canvas.getContext('2d')
 button.disabled=true
 canvas.hidden=true
 verdict.textContent='Checking picture…'
 try{
  const image=await createImageBitmap(form.querySelector('input').files[0])
  const scale=Math.min(1,960/Math.max(image.width,image.height))
  canvas.width=Math.round(image.width*scale)
  canvas.height=Math.round(image.height*scale)
  ctx.drawImage(image,0,0,canvas.width,canvas.height)
  image.close()
  const body=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.92))
  const response=await fetch('/photo-check',{method:'POST',headers:{'X-ThreatLens':'local','Content-Type':'image/jpeg'},body})
  if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'Photo test failed. Check sign-in and server logs.')
  const {objects,threshold}=await response.json()
  const labels=[]
  for(const {name,confidence,box:[x,y,r,b]} of objects){
   const label='Possible '+name+' '+Math.round(100*confidence)+'%'
   labels.push(label)
   ctx.strokeStyle='#ffe36d';ctx.lineWidth=3;ctx.strokeRect(x,y,r-x,b-y)
   ctx.font='bold 17px sans-serif'
   const width=ctx.measureText(label).width+10, left=Math.max(0,Math.min(x,canvas.width-width))
   ctx.fillStyle='#121821';ctx.fillRect(left,Math.max(0,y-24),width,24)
   ctx.fillStyle='#ffe36d';ctx.fillText(label,left+5,Math.max(18,y-6))
  }
  verdict.textContent=labels.join(' · ')||'No gun or knife prediction above '+Math.round(threshold*100)+'%.'
  canvas.hidden=false
 }catch(err){verdict.textContent=err.message}
 finally{button.disabled=false}
}
