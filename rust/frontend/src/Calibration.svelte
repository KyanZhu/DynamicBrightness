<script lang="ts">
 import {onMount,untrack,tick} from 'svelte'
 import {invoke} from '@tauri-apps/api/core'
 import {ChevronLeft,ChevronRight,Minus,Plus,Check,X} from '@lucide/svelte'
 import type {Status} from './types'
 import routes from '../../../shared/calibration.json'

 let {id,status,zh,close}:{id:number;status:Status|undefined;zh:boolean;close:()=>void}=$props()
 const options=[3,5,10] as const
 const scenes:Record<number,number>={5:0,15:1,25:2,27.5:2,35:3,45:4,50:5,55:5,65:6,72.5:7,75:7,85:8,95:9}
 let count=$state<3|5|10>(5),page=$state(0)
 let targets=$derived(routes[count]),target=$derived(targets[page]),scene=$derived(scenes[target])
 let value=$state(untrack(()=>status?.actual??50))
 let points:number[][]=[]
 let error=$state(''),ready=$state(false),busy=$state(false),revision=0
 let tint=$state(0)
 const titles=['Night terminal','Playlist','Code editor','File browser','Activity','Project board','Budget','Inbox','Messages','Reading']
 const cn=['夜间终端','播放列表','代码编辑','文件浏览','活动概览','项目看板','预算表格','收件箱','消息会话','文档阅读']
 const bg=['#040609','#1c252e','#303b4b','#485361','#5b6976','#858f97','#98a5ac','#c3d1d7','#c5ced6','#faf9f8']
 const dark=['#131921','#273038','#222c38','#525c69','#677682','#727d88','#a3b2b7','#ced9dd','#e6eaee','#fafafa']
 const sleep=(ms:number)=>new Promise(resolve=>window.setTimeout(resolve,ms))
 const mismatch=()=>zh?'亮度未确认，请重试或取消':'Brightness not confirmed. Retry or cancel.'
 function suggest(next:number){
  if(next===1)return Math.min(value,Math.max(1,Math.round(value*0.3)))
  const x=targets[next]
  const known=points.slice(0,next).map((p,i)=>[targets[i],p[1]]).sort((a,b)=>a[0]-b[0])
  const j=known.findIndex(p=>p[0]>x)
  const [a,y]=known[j-1], [b,z]=known[j]
  return Math.round(y+(z-y)*(x-a)/(b-a))
 }
 async function waitReading(token:number,wanted:number|null){
  // The write cycle publishes its pre-write reading. Only trust later samples.
  const baseline=status?.sample??0
  for(let n=0;n<45&&token===revision;n++){
   await sleep(80)
   if(token!==revision)return false
   if(status?.mode==='calibration' && status.sample>=baseline+2 && !status.error
       && status.level!=null && status.actual!=null && (wanted===null||status.actual===wanted))return true
  }
  if(token===revision)error=mismatch()
  return false
 }
 async function meter(token:number){
  // Correct layout/DPI variation using the engine's full-frame meter, not CSS RGB.
  for(let i=0;i<4;i++){
   if(!await waitReading(token,value))return
   const measured=status!.level!/2.55
   const delta=target-measured
   if(Math.abs(delta)<1.2||i===3||Math.abs(delta)>15)break
   const correction=delta/Math.max(20,delta>0?100-measured:measured)
   tint=Math.max(-0.3,Math.min(0.3,tint+correction))
   await tick()
  }
  ready=true
 }
 function selectCount(n:3|5|10){
  if(n===count||busy)return
  count=n;points=[];error=''
 }
 onMount(()=>{void meter(++revision);return ()=>{revision++}})
 async function change(n:number){
  if(busy)return
  value=Math.min(100,Math.max(0,n));ready=false;error=''
  const token=++revision
  try{
   await invoke('manual',{id,value})
   if(await waitReading(token,value))ready=true
  }catch(e){if(token===revision)error=String(e)}
 }
 async function move(next:number,initial:number){
  if(busy)return
  const token=++revision
  busy=true;ready=false;error=''
  try{
   const dim=initial<(status?.actual??value)
   if(dim){
    await invoke('manual',{id,value:initial})
    if(!await waitReading(token,initial))return
   }
   if(token!==revision)return
   page=next;value=initial;tint=0
   await tick()
   // Do not increase the backlight while the previous bright page is visible.
   if(!dim && initial!==status?.actual){
    if(!await waitReading(token,null))return
    await invoke('manual',{id,value:initial})
   }
   if(token===revision)await meter(token)
  }catch(e){if(token===revision)error=String(e)}
  finally{if(token===revision)busy=false}
 }
 async function finish(save:boolean){
  revision++;busy=true
  try{await invoke('finish',{points:save?points:null});close()}
  catch(e){if(!status)close();else{error=String(e);ready=true}}
  finally{busy=false}
 }
 function advance(){
  if(!ready||status?.level==null||status.actual!==value||busy)return
  const level=status.level
  if(points.slice(0,page).some(([x],i)=>(target>targets[i]?level-x:x-level)<10)){
   error=zh?'请保持校准页可见，再试一次':'Keep this page visible and retry';return
  }
  points[page]=[level,value]
  points.length=page+1
  error=''
  if(page===count-1){void finish(true);return}
  void move(page+1,suggest(page+1))
 }
</script>
<svelte:window onkeydown={e=>{if(e.key==='Escape')void finish(false)}}/>
<section data-target={target} style:background={bg[scene]} style:color={scene<6?'#edf5ff':'#262931'} style:--pane={dark[scene]}>
 <article>
 {#if scene===0}
  <pre>~/studio    $  git status

 On branch main
 Your branch is up to date.

 <span>✓</span>  All checks passed.
 <span>✓</span>  Build complete.

 ~/studio    $  <span>▌</span></pre>
 {:else if scene===1}
  <h2>Studio / Listening queue</h2>
  {#each ['First light','Lakeside walk','A slow morning','The last train'] as title,i}
   <div class="entry"><span>0{i+1}</span><b>{title}</b><small>0{3+i}:24</small></div>
  {/each}
 {:else if scene===2}
  <pre><span>01</span>   import &#123; render &#125; from './view'
<span>02</span>
<span>03</span>   function morning(hour) &#123;
<span>04</span>      const day = hour &gt;= 6
<span>05</span>      const sky = day ? 'clear' : 'dark'
<span>06</span>      return render(sky)
<span>07</span>   &#125;</pre>
 {:else if scene===3}
  <h2>Field journal / Files</h2>
  {#each ['October photos','Route notes','Cover sketches','Final proofs'] as name,i}
   <div class="entry"><span>▰</span><b>{name}</b><small>Oct {14+i}</small></div>
  {/each}
 {:else if scene===4}
  <h2>Activity / Last 14 days</h2>
  <div class="board"><p>82.4 km</p><p>1,640 m</p><p>18 h 20 min</p></div>
  <div class="bars">{#each [5,8,3,6,4,7,9,5,2,7,4,8,4,6] as n}<i style:height={n*2+'vh'}></i>{/each}</div>
 {:else if scene===5}
  <h2>Studio / Autumn collection</h2>
  <div class="board">{#each ['Planning','In progress','Review'] as col,i}<div><b>{col}</b>{#each ['Colour studies','Location notes','Field sketches'] as task,j}<p>0{i*3+j+1} &nbsp; {task}</p>{/each}</div>{/each}</div>
 {:else if scene===6}
  <h2>Studio / Travel budget</h2>
  {#each ['Transport','Lodging','Meals','Exhibitions'] as name,i}
   <div class="entry"><b>{name}</b><div>{(i+2)*29}.00</div><div>{(i+3)*17}.00</div></div>
  {/each}
 {:else if scene===7}
  <h2>Inbox / October</h2>
  {#each ['Revised trail maps','Saturday on the ridge','Notes from the workshop','Photo selects'] as name,i}
   <div class="entry"><b>{['Alex','Mina','Elena','Robin'][i]}</b><div>{name}</div><small>09:{32-i}</small></div>
  {/each}
 {:else if scene===8}
  <h2>Studio / Team</h2><p>Elena　·　09:15<br/>Morning! I added the latest notes from our walk.</p><p style="margin-left:20%">Alex　·　09:18<br/>The light near the river was beautiful today.</p><p>Elena　·　09:23<br/>Let's meet at the bridge after lunch.</p>
 {:else}
  <small>FIELD JOURNAL　 /　 ESSAYS</small><hr/><h1>An afternoon on foot</h1>
  <small>By Robin Chen　 |　 October 12</small>
  <div class="story">At the end of the lane, a narrow path leads down to the old stone bridge. It follows the river for a mile before turning east towards the village.<br/><br/>There is a bench halfway up the hill. From here the red roofs appear between the trees, and the station clock is just visible in the distance.</div>
 {/if}
 </article>
 <div class="tint" style:background={tint<0?'black':'white'} style:opacity={Math.abs(tint)}></div>
 <footer class={{paper:target>=85,night:target===5}}>
 <div><strong>{page+1} / {count}　{zh?cn[scene]:titles[scene]}</strong><b>{value}%</b></div>
 <div><button disabled={busy} aria-label="-" onclick={()=>change(value-1)}><Minus/></button><small>0%</small><input type="range" min="0" max="100" aria-label="Brightness" disabled={busy} value={value} oninput={e=>change(+e.currentTarget.value)}/><small>100%</small><button disabled={busy} aria-label="+" onclick={()=>change(value+1)}><Plus/></button></div>
 <div><button onclick={()=>finish(false)}><X/>{zh?'取消':'Cancel'}</button>
 {#if !page}
  <div class="counts" role="group" aria-label={zh?'校准点数':'Calibration points'}>
   <small>{zh?'校准点数':'Points'}</small>
   {#each options as n}<button aria-pressed={count===n} onclick={()=>selectCount(n)}>{n}</button>{/each}
  </div>
 {/if}
 <small class="actual">{error||((zh?'实际亮度 ':'Actual ')+(status?.actual??'--')+'%')}</small>
 {#if page}<button disabled={busy} onclick={()=>move(page-1,points[page-1][1])}><ChevronLeft/>{zh?'上一步':'Back'}</button>{/if}
 {#if error&&!ready&&!busy}
 <button class="accent" onclick={()=>change(value)}>{zh?'重试':'Retry'}</button>
 {:else}
 <button class="accent" disabled={!ready||busy||status?.mode!=='calibration'||status.actual!==value||status.level==null||!!status.error} onclick={advance}>{#if page===count-1}{zh?'保存':'Save'}<Check/>{:else}{zh?'下一步':'Next'}<ChevronRight/>{/if}</button>
 {/if}</div>
 </footer>
</section>
<style>
 section{height:100vh;display:flex;flex-direction:column;overflow:hidden}
 article{flex:1;overflow:hidden;padding:5vh 7%;font-size:clamp(16px,2.7vh,36px)}
 .tint{position:absolute;inset:0;pointer-events:none}
 footer{position:relative}
 footer.night{background:#080b10}
 footer.paper{background:#fafbfc;color:#1a3534}
 footer.paper b,footer.paper small{color:#006455}
 footer.paper input{accent-color:#007666}
 pre{line-height:1.75}span{color:#86e2ba}
 .board{display:grid;grid-template-columns:repeat(3,1fr);gap:2%}
 .entry{display:flex;align-items:center;gap:5%;padding:1em;background:var(--pane);margin-top:0.5em}
 .entry :first-child{min-width:12%}
 .entry :last-child{margin-left:auto}
 .entry small{color:inherit;font-size:.85em}
 .bars{display:flex;align-items:flex-end;justify-content:space-around;height:21vh;border-bottom:1px solid #b1c2d0}
 .bars i{background:#96c9b8;width:4%}
 p{background:var(--pane);padding:1em;border-radius:6px;line-height:1.65}
 .story,h1{font-family:Georgia,serif}h1{font-size:2.4em;font-weight:400}.story{margin-top:1.4em;font-size:1.2em;line-height:1.5}
 footer{background:#1c242c;color:white;padding:14px 8%;display:grid;gap:8px}
 footer div{display:flex;align-items:center;gap:12px}
 footer b{margin-left:auto;color:#81e7c7;font-size:21px}
 footer input{flex:1;accent-color:#81e7c7}
 footer button{background:#34414e;color:white;border:0}
 footer .accent,footer button[aria-pressed=true]{background:#81e7c7;color:#10271f}
 footer small{color:#d1dce5}
 footer .actual{flex:1}
 footer .counts{gap:3px}
 .counts small{margin-right:5px}
 .counts button{min-width:38px}
 footer>div:last-child{flex-wrap:wrap}
 @media(max-width:720px){footer{padding:10px 3%}footer div{gap:6px}footer button{padding:5px 8px}}
</style>
