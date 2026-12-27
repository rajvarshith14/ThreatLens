// Capture only on explicit selection. Never request audio or attach raw frames to the dashboard.
let hostedMode=false, capture=null, opening=false, previewURL='', previewRun='', generation=0
function releaseBrowser(){
 closeSmooth()
 generation++
 const old=capture
 capture=null
 if(!old)return
 clearTimeout(old.timer)
 old.controller.abort()
 old.stream.getTracks().forEach(t=>t.stop())
 old.video.srcObject=null
}
function cameraMessage(message){
 $('cameraHelp').textContent=message
}
function cameraError(error){
 return ({
  NotAllowedError:'Allow camera access in browser settings, then choose Use camera.',
  NotFoundError:'Camera not found. List cameras again or try Default.',
  NotReadableError:'Camera busy. Close other camera apps and try again.',
  OverconstrainedError:'That camera is unavailable. Choose another source.'
 })[error.name]||error.message
}
function requireMedia(){
 if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia)
  throw Error('Open this site over HTTPS or localhost in Chrome or Edge to use a camera.')
}
async function listCameras(ask){
 requireMedia()
 let devices=await navigator.mediaDevices.enumerateDevices()
 if(ask&&!capture&&!devices.some(d=>d.kind==='videoinput'&&d.label)){
  const permission=await navigator.mediaDevices.getUserMedia({video:true,audio:false})
  try{devices=await navigator.mediaDevices.enumerateDevices()}
  finally{permission.getTracks().forEach(t=>t.stop())}
 }
 const choice=$('cameraChoice'),value=choice.value
 choice.querySelectorAll('[data-camera]').forEach(o=>o.remove())
 const cameras=devices.filter(d=>d.kind==='videoinput'&&d.deviceId)
 cameras.forEach((d,i)=>{
  const opt=new Option(d.label||'Camera '+(i+1),'device:'+d.deviceId)
  opt.dataset.camera='true';choice.add(opt)
 })
 if([...choice.options].some(o=>o.value===value))choice.value=value
 if(ask)cameraMessage(cameras.length+' cameras listed. Select a device above, then Use camera.')
}
function configureCamera(hosted){
 hostedMode=hosted
 if(hosted){
  $('cameraChoice').querySelector('[value=native]').remove()
  $('cameraChoice').value='environment'
  document.querySelector('footer').textContent='Hosted workstation'
 }
 $('cameraPanel').hidden=false
 $('discover').onclick=()=>listCameras(true).catch(e=>cameraMessage(cameraError(e)))
 $('cameraChoice').onchange=()=>cameraMessage('Choose Use camera to switch the shared feed.')
 $('applyCamera').onclick=startSource
 cameraMessage(hosted?'Unmasked frames go to the server for AI and evidence. Only share an authorized scene.':
  'For a linked phone, stop the webcam, list cameras and select the Windows virtual camera.')
 listCameras(false).catch(()=>{})
}
async function openBrowserCamera(){
 if(opening)return
 opening=true
 let stream,video
 try{
  requireMedia()
  releaseBrowser()
  const requestGeneration=generation
  const value=$('cameraChoice').value
  const specific=value.startsWith('device:')
  const facing=specific?'device':value
  const constraints={width:{ideal:Math.min(1280,data.config.width)},height:{ideal:480},frameRate:{ideal:30}}
  if(specific)constraints.deviceId={exact:value.slice(7)}
  else if(value!=='default')constraints.facingMode={ideal:value}
  if(data.state.live&&!data.state.browser)await api('/control/stop',{})
  cameraMessage('Waiting for camera access…')
  stream=await navigator.mediaDevices.getUserMedia({video:constraints,audio:false})
  if(requestGeneration!==generation){stream.getTracks().forEach(t=>t.stop());return}
  video=document.createElement('video')
  video.muted=true;video.playsInline=true;video.srcObject=stream
  await video.play()
  const track=stream.getVideoTracks()[0]
  const actual=track.getSettings().facingMode|| (specific?'device':'default')
  const canvas=document.createElement('canvas')
  const factor=Math.min(1,Math.min(1280,data.config.width)/Math.max(video.videoWidth,video.videoHeight))
  canvas.width=Math.floor(video.videoWidth*factor)
  canvas.height=Math.floor(video.videoHeight*factor)
  if(!canvas.width||!canvas.height)throw Error('Camera did not return a frame.')
  if(requestGeneration!==generation){stream.getTracks().forEach(t=>t.stop());return}
  const ticket=await api('/control/browser',{facing:actual})
  if(requestGeneration!==generation){stream.getTracks().forEach(t=>t.stop());return}
  const state={...ticket,stream,video,canvas,context:canvas.getContext('2d'),controller:new AbortController()}
  capture=state
  track.onended=()=>{if(capture===state){releaseBrowser();cameraMessage('Camera disconnected. Choose Use camera to reconnect.')}}
  cameraMessage('Sending frames from '+(track.label||actual)+' to the shared monitor.')
  listCameras(false).catch(()=>{})
  sendFrame(state)
 }catch(e){
  stream?.getTracks().forEach(t=>t.stop())
  cameraMessage(cameraError(e))
 }finally{opening=false}
}
async function sendFrame(state){
 if(capture!==state)return
 const start=performance.now()
 const {canvas,context,video}=state
 try{
  const scale=Math.min(canvas.width/video.videoWidth,canvas.height/video.videoHeight)
  const w=video.videoWidth*scale,h=video.videoHeight*scale
  context.fillRect(0,0,canvas.width,canvas.height)
  context.drawImage(video,(canvas.width-w)/2,(canvas.height-h)/2,w,h)
  const jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.82))
  if(!jpeg)throw Error('Could not encode a camera frame.')
  const response=await fetch('/camera/frame',{method:'POST',body:jpeg,signal:state.controller.signal,
    headers:{'X-ThreatLens':'local','X-Camera-Key':state.key,'Content-Type':'image/jpeg'}})
  if(!response.ok)throw Error(response.status===409?'Another source took over.':'Camera upload stopped. Check the connection and restart.')
  if(capture===state)state.timer=setTimeout(()=>sendFrame(state),Math.max(0,80-(performance.now()-start)))
 }catch(e){
  if(capture===state){releaseBrowser();cameraMessage(e.message)}
 }
}
async function refreshPreview(id,after=-1){
 if(previewRun!==id)return
 let delay=120
 try{
  const response=await fetch('/camera/preview?run='+encodeURIComponent(id)+'&after='+after,{cache:'no-store'})
  if(response.status===200){
   const blob=await response.blob()
   if(previewRun!==id)return
   const previous=previewURL
   previewURL=URL.createObjectURL(blob)
   $('feed').src=previewURL
   after=Number(response.headers.get('X-Preview-Sequence'))
   delay=0
   if(previous)URL.revokeObjectURL(previous)
  }
 }catch{
  cameraMessage('Preview interrupted. Retrying…')
 }finally{
  if(previewRun===id)setTimeout(()=>refreshPreview(id,after),delay)
 }
}
function stopPreview(){
 previewRun=''
 if(previewURL)URL.revokeObjectURL(previewURL)
 previewURL=''
}
window.addEventListener('pagehide',()=>{releaseBrowser();stopPreview()})
