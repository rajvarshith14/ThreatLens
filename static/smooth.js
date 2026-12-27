// Only the browser that owns the camera or picked the file has the original.
let pickedVideo=null, smoothRun='', localURL='', previewGeneration=0
const player=document.getElementById('smoothVideo')
const toggle=document.getElementById('smoothToggle')
const info=document.getElementById('smoothInfo')
const rateLabel=document.getElementById('smoothRate')

function closeSmooth(){
 endDeviceBoxes()
 previewGeneration++
 smoothRun=''
 player.pause()
 player.srcObject=null
 player.removeAttribute('src')
 player.load()
 if(localURL)URL.revokeObjectURL(localURL)
 localURL=''
 player.hidden=rateLabel.hidden=$('insetLabel').hidden=true
 $('screen').classList.remove('smooth')
 toggle.textContent='Smooth view · unmasked'
 toggle.setAttribute('aria-pressed','false')
 info.textContent='Local preview only. AI and evidence keep their privacy settings.'
}

function syncSmooth(s){
 const allowed=data.admin&&s.run&&s.status!=='Error'&&
  (s.run===capture?.run||s.run===pickedVideo?.run)
 if(smoothRun&&(!allowed||s.run!==smoothRun))closeSmooth()
 $('smoothBar').hidden=!allowed
 if(smoothRun)$('insetLabel').hidden=!data.ready
}
function measureDisplay(version){
 let start=performance.now(), frames=0
 function update(now){
  if(version!==previewGeneration)return
  if(!player.paused&&player.readyState>=2)frames++
  if(now-start>=1000){
   rateLabel.textContent='Unmasked · '+(frames*1000/(now-start)).toFixed(1)+' display FPS'
   frames=0;start=now
  }
  player.requestVideoFrameCallback(update)
 }
 if(player.requestVideoFrameCallback)player.requestVideoFrameCallback(update)
}
toggle.onclick=async()=>{
 if(smoothRun){closeSmooth();return}
 const selected=data.state.run
 const stream=selected===capture?.run?capture?.stream:null
 const file=selected===pickedVideo?.run?pickedVideo?.file:null
 if(!data.admin||(!stream&&!file))return
 const version=++previewGeneration
 toggle.disabled=true
 try{
  await api('/source-view',{run:selected})
  if(version!==previewGeneration||data.state.run!==selected)return
  smoothRun=selected
  player.controls=!!file
  player.muted=true
  if(stream)player.srcObject=stream
  else{
   localURL=URL.createObjectURL(file)
   player.src=localURL
  }
  await player.play()
  if(version!==previewGeneration)return
  player.hidden=rateLabel.hidden=false
  $('insetLabel').hidden=!data.ready
  $('screen').classList.add('smooth')
  rateLabel.textContent='Unmasked local preview'
  info.textContent=stream?'The inset shows the latest analyzed frame. Detection may lag.':
   'This player runs independently. The lower timeline and buttons control AI analysis.'
  toggle.textContent='Return to AI view'
  toggle.setAttribute('aria-pressed','true')
  measureDisplay(version)
  if(stream)deviceBoxes(version)
 }catch(error){
  if(version===previewGeneration){
   closeSmooth()
   info.textContent=error.name==='NotSupportedError'?'Browser playback unavailable for this codec. Try H.264 MP4.':error.message
  }
 }finally{toggle.disabled=false}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)closeSmooth()})

let deviceWorker=null,deviceTimer,expiryTimer
const overlay=document.getElementById('deviceBoxes')
function endDeviceBoxes(){
 clearTimeout(deviceTimer)
 clearTimeout(expiryTimer)
 deviceWorker?.terminate()
 deviceWorker=null
 overlay.hidden=true
}
function deviceBoxes(version){
 const names=data.state.classes?.['yolov8n.onnx']||data.state.classes?.['yolov8n.pt']
 if(!names){
  if(version===previewGeneration)deviceTimer=setTimeout(()=>deviceBoxes(version),400)
  return
 }
 const worker=new Worker('/static/detect-worker.js')
 deviceWorker=worker
 const ctx=overlay.getContext('2d')
 let count=0,started=performance.now(),previousTime=-1
 const failed=()=>{
  if(deviceWorker!==worker)return
  endDeviceBoxes()
  info.textContent='On-device detection unavailable. Server analysis continues in the inset.'
 }
 worker.onerror=failed
 async function submit(){
  if(deviceWorker!==worker||version!==previewGeneration)return
  if(player.readyState<2||player.paused||player.currentTime===previousTime||!data.config.overlay){
   overlay.hidden=true
   deviceTimer=setTimeout(submit,100)
   return
  }
  try{
   const stamp=performance.now()
   previousTime=player.currentTime
   const image=await createImageBitmap(player)
   if(deviceWorker!==worker){image.close();return}
   worker.postMessage({image,stamp,config:data.config},[image])
  }catch{failed()}
 }
 worker.onmessage=({data:result})=>{
  if(deviceWorker!==worker||version!==previewGeneration)return
  if(result.error){failed();return}
  if(result.ready){submit();return}
  const now=performance.now()
  const c=data.config
  if(now-result.stamp<400&&c.overlay){
   const w=player.videoWidth,h=player.videoHeight
   if(overlay.width!==w||overlay.height!==h){overlay.width=w;overlay.height=h}
   ctx.clearRect(0,0,w,h)
   ctx.lineWidth=Math.max(2,w/380)
   const font=Math.max(13,Math.round(w/42))
   ctx.font='bold '+font+'px sans-serif'
   for(const o of result.boxes){
    const x=o.x*w,y=o.y*h
    ctx.strokeStyle=ctx.fillStyle=o.name==='person'?'#64e8c6':'#72baff'
    if(c.boxes)ctx.strokeRect(x,y,(o.r-o.x)*w,(o.b-o.y)*h)
    const label=(c.labels?o.name+' '+Math.round(o.score*100)+'%':'')+(c.ids?' D'+o.id:'')
    if(!label)continue
    const len=ctx.measureText(label).width+8
    const left=Math.min(x,w-len),top=Math.max(font+5,y)
    ctx.fillRect(left,top-font-5,len,font+5)
    ctx.fillStyle='#07191d';ctx.fillText(label,left+4,top-4)
   }
   overlay.hidden=false
   clearTimeout(expiryTimer)
   expiryTimer=setTimeout(()=>overlay.hidden=true,400)
   count++
  }else overlay.hidden=true
  if(now-started>=1000){
   info.textContent='Device YOLO '+(1000*count/(now-started)).toFixed(1)+' FPS · D IDs are local. Inset shows server analysis and alert tracks.'
   started=now;count=0
  }
  deviceTimer=setTimeout(submit,Math.max(0,50-(now-result.stamp)))
 }
 info.textContent='Loading local YOLO for live boxes…'
 worker.postMessage({init:true,names})
}
