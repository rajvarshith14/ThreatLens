// Only the browser that owns the camera or picked the file has the original.
let pickedVideo=null, smoothRun='', localURL='', previewGeneration=0
const player=document.getElementById('smoothVideo')
const toggle=document.getElementById('smoothToggle')
const info=document.getElementById('smoothInfo')
const rateLabel=document.getElementById('smoothRate')

function closeSmooth(){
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
 }catch(error){
  if(version===previewGeneration){
   closeSmooth()
   info.textContent=error.name==='NotSupportedError'?'Browser playback unavailable for this codec. Try H.264 MP4.':error.message
  }
 }finally{toggle.disabled=false}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)closeSmooth()})
