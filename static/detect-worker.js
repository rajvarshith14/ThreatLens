// One dedicated, local YOLO session. Never queue video frames in this worker.
importScripts('/static/ort/ort.wasm.min.js')
ort.env.wasm.wasmPaths=new URL('/static/ort/',self.location.href).href
ort.env.wasm.numThreads=1
ort.env.wasm.proxy=false
const size=320, area=size*size
const surface=new OffscreenCanvas(size,size)
const ctx=surface.getContext('2d',{willReadFrequently:true})
const pixels=new Float32Array(area*3)
let model,names,memory=[],serial=0

function iou(a,b){
 const intersection=Math.max(0,Math.min(a.r,b.r)-Math.max(a.x,b.x))*Math.max(0,Math.min(a.b,b.b)-Math.max(a.y,b.y))
 return intersection/Math.max(.000001,(a.r-a.x)*(a.b-a.y)+(b.r-b.x)*(b.b-b.y)-intersection)
}
function parse(out,padX,padY,w,h,c){
 const n=out.dims[2],values=out.data,candidates=[],kept=[]
 const filter=c.classes.toLowerCase().split(',').map(x=>x.trim()).filter(Boolean)
 for(let j=0;j<n;j++){
  let score=0,index=0
  for(let k=0;k<names.length;k++){
   const s=values[(4+k)*n+j]
   if(s>score){score=s;index=k}
  }
  const name=names[index]
  if(score<(name==='knife'?c.weapon:c.confidence)||(filter.length&&!filter.includes(name)))continue
  const cx=values[j]-padX,cy=values[n+j]-padY,hw=values[2*n+j]/2,hh=values[3*n+j]/2
  const x=Math.max(0,(cx-hw)/w),y=Math.max(0,(cy-hh)/h),r=Math.min(1,(cx+hw)/w),b=Math.min(1,(cy+hh)/h)
  if(r>x&&b>y)candidates.push({x,y,r,b,score,name})
 }
 const used=new Set()
 for(const box of candidates.sort((a,b)=>b.score-a.score)){
  if(kept.some(o=>o.name===box.name&&iou(o,box)>.55))continue
  let previous=null,best=.25
  for(const old of memory){
   if(old.name!==box.name||used.has(old.id))continue
   const overlap=iou(old,box)
   if(overlap>best){previous=old;best=overlap}
  }
  if(previous){
   box.id=previous.id
   for(const coord of ['x','y','r','b'])box[coord]=.7*box[coord]+.3*previous[coord]
  }else box.id=++serial
  used.add(box.id)
  kept.push(box)
  if(kept.length===60)break
 }
 memory=kept
 return kept
}
self.onmessage=async({data})=>{
 try{
  if(data.init){
   names=data.names
   model=await ort.InferenceSession.create('/preview-model.onnx',{executionProviders:['wasm'],graphOptimizationLevel:'all'})
   postMessage({ready:true})
   return
  }
  const image=data.image
  const ratio=size/Math.max(image.width,image.height)
  const w=Math.round(image.width*ratio),h=Math.round(image.height*ratio)
  const x=(size-w)>>1,y=(size-h)>>1
  ctx.fillStyle='#727272';ctx.fillRect(0,0,size,size)
  ctx.drawImage(image,x,y,w,h)
  image.close()
  const rgba=ctx.getImageData(0,0,size,size).data
  for(let i=0;i<area;i++){
   pixels[i]=rgba[4*i]/255
   pixels[i+area]=rgba[4*i+1]/255
   pixels[i+area*2]=rgba[4*i+2]/255
  }
  const input=new ort.Tensor('float32',pixels,[1,3,size,size])
  const outputs=await model.run({images:input})
  const out=outputs[model.outputNames[0]]
  const boxes=parse(out,x,y,w,h,data.config)
  input.dispose();out.dispose()
  postMessage({boxes,stamp:data.stamp})
 }catch(error){postMessage({error:error.message})}
}
