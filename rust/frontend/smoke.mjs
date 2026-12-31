import {chromium} from 'playwright-core'
import {preview} from 'vite'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const plan=JSON.parse(await readFile('../../shared/calibration.json','utf8'))
const server=await preview({preview:{host:'127.0.0.1',port:0}})
let browser
try {
 browser=await chromium.launch({channel:'msedge',headless:true})
 const page=await browser.newPage({viewport:{width:780,height:570}})
 page.setDefaultTimeout(5000)
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 await page.exposeFunction('captureCalibration',async()=> (await page.screenshot()).toString('base64'))
 await page.addInitScript(()=>{
  // Sample the rendered frame (including footer) with the production histogram formula.
  let last='',reading=0
  async function measure(section){
   const key=[innerWidth,innerHeight,section.dataset.target,section.querySelector('.tint').style.opacity].join(':')
   if(key===last)return reading
   const img=new Image()
   img.src='data:image/png;base64,'+await window.captureCalibration()
   await img.decode()
   const canvas=document.createElement('canvas')
   const w=canvas.width=img.width,h=canvas.height=img.height,ctx=canvas.getContext('2d')
   ctx.drawImage(img,0,0)
   const pixels=ctx.getImageData(0,0,w,h).data
   let total=0,mean=0,white=0,top=0
   const hist=Array(256).fill(0),cx=(w-1)/2,cy=(h-1)/2
   for(let y=0;y<h;y+=10)for(let x=0;x<w;x+=10){
    const i=4*(y*w+x)
    const v=Math.round((299*pixels[i]+587*pixels[i+1]+114*pixels[i+2])/1000)
    const weight=2.5-1.5*Math.hypot(x-cx,y-cy)/Math.hypot(cx,cy)
    hist[v]+=weight;total+=weight;mean+=weight*v
    white+=weight*Math.max(0,Math.min(1,(v-200)/40))
   }
   let left=total*0.2
   for(let v=255;v>=0;v--){const take=Math.min(hist[v],left);left-=take;top+=take*v}
   mean/=total;last=key
   reading=mean+(top/(total*0.2)-mean)*(0.1+0.12*white/total)
   return reading
  }
  const data={settings:{enabled:true,language:'zh-CN',monitor_index:1,paused_apps:[],speed:'Balanced',light_mode:'Off',preference_learning:true},
   displays:{1:{name:'Generic PnP Monitor'}},limits:[6,20],anchors:[6,20],count:1,
   status:{1:{actual:12,level:100,target:11,mode:'auto',app:'reader.exe',sample:0}},
   curve:Array.from({length:51},(_,i)=>[i*2,20-14*i/50,20-14*i/50-3*Math.sin(Math.PI*i/50)])}
  window.__TAURI_INTERNALS__={invoke:async(cmd,args)=>{
   switch(cmd){
    case 'snapshot':{
     const section=document.querySelector('[data-target]')
     if(section){
      data.status[1].sample++
      data.status[1].level=await measure(section)
     }
     return structuredClone(data)
    }
    case 'plugin:app|version':return 'test'
    case 'startup':return false
    case 'configure':data.settings=args.settings;return
    case 'begin':data.status[1].mode='calibration';data.status[1].level=10;return
    case 'manual':
     if(window.blockWrite)return
     window.lastWrite=[Number(document.querySelector('[data-target]').dataset.target),args.value]
     data.status[1].actual=args.value;return
    case 'finish':window.points=args.points;data.status[1].mode='auto';return
    default:throw new Error(cmd)
   }
  }}
 })
 await page.goto(server.resolvedUrls.local[0])
 const click=name=>page.getByRole('button',{name,exact:true}).click()
 await page.getByText('自动调光').first().waitFor()
 const overflow=()=>page.locator('main').evaluate(el=>[el.scrollWidth-el.clientWidth,el.scrollHeight-el.clientHeight])
 assert.deepEqual(await overflow(),[0,0])
 assert.equal(await page.getByLabel('Monitor').inputValue(),'1')
 await page.screenshot({path:'../target/brightness.png'})
 await click('偏好')
 const graph=page.locator('main svg').filter({has:page.locator('path[stroke="#087869"]')})
 await graph.waitFor()
 const checkChart=async()=>{
  const box=await graph.boundingBox()
  const panel=await page.locator('main').boundingBox()
  assert(box.width>panel.width*0.75&&box.height>=170,`Chart clipped: ${box.width} x ${box.height}`)
  for(const color of ['#087869','#8291a3']){
   const line=await graph.locator(`path[stroke="${color}"]`).first().boundingBox()
   assert(line.width>box.width*0.7 && line.x>=box.x && line.y>=box.y && line.y+line.height<=box.y+box.height)
   assert(line.height>60,'Narrow brightness range is compressed')
  }
 }
 await checkChart()
 await page.screenshot({path:'../target/preferences.png'})
 await page.setViewportSize({width:570,height:450})
 await page.waitForFunction(()=>document.querySelector('main svg[width][height]:not(.lucide)')?.clientWidth<400)
 await checkChart()
 await page.setViewportSize({width:780,height:570})
 await click('reader.exe')
 await page.getByTitle('移除').click()
 await click('高级')
 await page.getByRole('switch',{name:'闲置'}).click()
 await page.getByText('分钟').waitFor()
 await page.setViewportSize({width:570,height:450})
 assert.equal((await overflow())[0],0)
 await click('亮度')
 const slider=page.locator('footer input')
 const setValue=async n=>slider.fill(String(n))
 const next=page.locator('footer button.accent')
 const waitReady=()=>page.locator('footer button.accent:enabled').waitFor()
 await click('开始校准')
 await waitReady()
 await page.evaluate(()=>window.blockWrite=true)
 await click('下一步')
 await page.getByRole('button',{name:'重试',exact:true}).waitFor()
 assert.equal(await page.locator('section').getAttribute('data-target'),'5')
 await page.evaluate(()=>window.blockWrite=false)
 await click('取消')
 // Keep the viewport fixed while metering. Resizing between sample and
 // confirmation can mix readings from different display geometries.
 for(const [count,width,height] of [[10,1280,800],[10,1920,1080],[3,1280,800],[5,1280,800]]){
  await page.setViewportSize({width,height})
  await click('开始校准')
  assert.equal(await page.locator('footer button[aria-pressed=true]').textContent(),'5')
  if(count!==5)await click(String(count))
  assert.equal(await page.locator('footer').evaluate(f=>f.scrollWidth-f.clientWidth),0)
  for(let i=0;i<count;i++){
   await page.locator('footer').getByText(new RegExp('^'+(i+1)+' / '+count)).waitFor()
   await waitReady()
   assert.equal(Number(await page.locator('section').getAttribute('data-target')),plan[count][i])
   if(i===0)await setValue(20)
   if(i===1){
    assert.deepEqual(await page.evaluate(()=>window.lastWrite),[5,6])
    assert.equal(await slider.inputValue(),'6')
   }
   if(count===5&&i===2){
    assert.equal(await slider.inputValue(),'13')
    await click('上一步')
    await page.getByText(/^2 \/ 5/).waitFor()
    await waitReady()
    await setValue(10)
    await click('下一步')
    await page.getByText(/^3 \/ 5/).waitFor()
    await waitReady()
    assert.equal(await slider.inputValue(),'15')
    await setValue(16)
   }
   if(count===5&&i===3)assert.equal(await slider.inputValue(),'18')
   if(count===5&&i===4)assert.equal(await slider.inputValue(),'13')
   if(count===10){
    const prefix=width===1920?'wide':'scene'
    await page.screenshot({path:`../target/${prefix}-${i}.png`})
   }
   await next.click()
  }
  assert.equal(await page.evaluate(()=>window.points.length),count)
  const measured=await page.evaluate(()=>window.points.map(p=>Math.round(p[0]/2.55*10)/10))
  console.log(width,height,count,measured)
  assert(measured.every((v,i)=>Math.abs(v-plan[count][i])<3))
 }
 assert.deepEqual(errors,[])
 console.log('PASS: layout, chart dimensions, app pause, idle, 3/5/10 calibration pages')
} catch(e) {
 const page=browser?.contexts()[0]?.pages()[0]
 if(page)console.error(await page.locator('footer').allTextContents())
 throw e
} finally {
 await browser?.close()
 await server.close()
}
