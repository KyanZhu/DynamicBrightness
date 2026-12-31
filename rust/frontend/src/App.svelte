<script lang="ts">
 import {onMount} from 'svelte'
 import {invoke} from '@tauri-apps/api/core'
 import {getVersion} from '@tauri-apps/api/app'
 import {Sun,ChartSpline,SlidersHorizontal,Info,Monitor,SunDim,SunMedium,ScanLine,RotateCcw,Plus,FolderOpen,Trash2,ArrowUpRight,RefreshCw} from '@lucide/svelte'
 import icon from '../../../assets/app_icon.png'
 import Calibration from './Calibration.svelte'
 const loadChart=()=>import('./Chart.svelte')
 import {scale,type Snapshot,type Settings} from './types'
 import './style.css'

 let data=$state.raw<Snapshot>(),index=$state(0),error=$state(''),version=$state(''),auto=$state(false)
 let updateText=$state(''),cal=$state(0),draft=$state<number[]>([]),editing=$state(false),resetting=$state(false)
 let c=$derived(data?.settings),id=$derived(c?.monitor_index??1),s=$derived(data?.status[id])
 let zh=$derived((c?.language==='system'||!c?navigator.language:c.language).startsWith('zh'))
 const t=(en:string,cn:string)=>zh?cn:en
 let tabs=$derived([t('Brightness','亮度'),t('Preferences','偏好'),t('Advanced','高级'),t('About','关于')])
 const icons=[Sun,ChartSpline,SlidersHorizontal,Info]
 let modes=$derived<Record<string,string>>({auto:t('Automatic','自动调光'),idle:t('Idle','闲置调暗'),paused:t('Paused','已暂停'),off:t('Off','已关闭')})
 let messages=$derived<Record<string,string>>({read:t('Monitor brightness is unavailable','无法读取显示器亮度'),capture:t('Screen sampling unavailable','无法采样屏幕内容'),write:t('Brightness change failed','显示器未接受亮度调整')})
 let ticket=0
 async function refresh(){
  const n=++ticket
  try{
   const next=await invoke<Snapshot>('snapshot',{graph:index===1})
   if(n!==ticket)return
   data=next
   if(!editing)draft=[...next.limits]
  }catch(e){error=String(e)}
 }
 async function act(name:string,args:Record<string,unknown>={}){
  error=''
  try{await invoke(name,args);await refresh();return true}catch(e){error=String(e);return false}
 }
 async function save(changes:Partial<Settings>,limits:number[]|null=null,restore=false){
  await act('configure',{settings:{...c,...changes},limits,restore})
 }
 async function add(name?:string){
  try{
   name??=await invoke<string>('choose_app')
   if(c&&name)await save({paused_apps:[...new Set([...c.paused_apps,name])].sort()})
  }catch(e){error=String(e)}
 }
 async function check(){
  try{updateText=t('Checking…','检查中…');const v=await invoke<string|null>('update');updateText=v?'v'+v:t('Up to date','已是最新版本')}
  catch{updateText=t('Check failed','检查失败')}
 }
 async function startup(enabled?:boolean){
  try{auto=await invoke('startup',{enabled})}catch(e){error=String(e)}
 }
 let manualValue=$state<number>()
 function adjust(e:Event){manualValue=+(e.currentTarget as HTMLInputElement).value;void act('manual',{id,value:manualValue})}
 onMount(()=>{
  void refresh();void startup();void getVersion().then(v=>version=v).catch(e=>error=String(e))
  let timer:number,closed=false
  const poll=async()=>{await refresh();if(!closed)timer=window.setTimeout(poll,cal?150:450)}
  timer=window.setTimeout(poll,450)
  return ()=>{closed=true;clearTimeout(timer)}
 })
</script>

{#snippet toggle(value:boolean,label:string,change:(v:boolean)=>unknown)}
 <button class="toggle" role="switch" aria-label={label} aria-checked={value} onclick={()=>change(!value)}><i></i></button>
{/snippet}
{#if cal}
 <Calibration id={cal} status={data?.status[cal]} {zh} close={()=>{cal=0;void refresh()}}/>
{:else}
<div class="shell">
 <aside>
  <div class="brand"><img src={icon} width="36" height="36" alt=""/>Dynamic<br/>Brightness</div>
  <nav>{#each icons as Icon,i}
   <button class={{selected:index===i}} onclick={()=>{index=i;resetting=false;void refresh()}}><Icon/>{tabs[i]}</button>
  {/each}</nav>
  <div class="bottom"><i class={{on:s?.mode==='auto'}}></i>{modes[s?.mode??'off']??'…'}</div>
 </aside>
 <main>
  <header><h1>{tabs[index]}</h1>
   {#if data&&c&&index<2&&s}
    <div class="display"><Monitor/><select aria-label="Monitor" value={String(id)} onchange={e=>save({monitor_index:+e.currentTarget.value})}>
    {#each Object.entries(data.displays) as [key,item]}<option value={key}>{key} · {item.name}</option>{/each}
    </select></div>
   {/if}
  </header>
  {#if error||data?.error}<button class="error" onclick={()=>error=''}>{error||data?.error}</button>{/if}
  {#if data&&c}
  {#if index===0}
   <div class="row lead"><strong>{t('Automatic brightness','自动调光')}</strong>{@render toggle(c.enabled,t('Automatic brightness','自动调光'),enabled=>save({enabled}))}</div>
   {#if s}
    {#if s.error}<p class="error">{messages[s.error]}</p>{/if}
    <div class="meter">
     <div class="value">{manualValue??s.actual??'--'}<span>%</span></div>
     <div class="stat">{t('Screen content','画面亮度')} <b>{s.level==null?'--':Math.round(s.level/2.55)+'%'}</b></div>
     <div class="stat">{t('Target','目标亮度')} <b>{s.target==null?'--':Math.round(s.target)+'%'}</b></div>
    </div>
    <div class="slider"><SunDim/><input aria-label={t('Brightness','亮度')} type="range" min={data.limits[0]} max={data.limits[1]} value={manualValue??s.actual??0} disabled={s.actual==null||data.limits[0]===data.limits[1]} oninput={adjust} onchange={()=>manualValue=undefined}/><SunMedium/></div>
    <div class="row"><strong>{t('Brightness limits','亮度范围')}</strong>
    {#if data.anchors}<button class="link" onclick={()=>save({},null,true)}><RotateCcw/>{t('Restore calibration','恢复校准值')}</button>{/if}</div>
    {#each [t('Minimum','最低亮度'),t('Maximum','最高亮度')] as label,i}
     <label class="slider"><span>{label}</span>
      <input type="range" min="0" max="100" step="0.1" value={scale(draft[i],data.anchors)}
       oninput={e=>{editing=true;const v=Math.round(scale(+e.currentTarget.value,data?.anchors??null,true));draft[i]=i?Math.max(draft[0],v):Math.min(draft[1],v)}}
       onchange={async()=>{await save({},[...draft]);editing=false}}/>
      <b>{draft[i]}%</b></label>
    {/each}
    <div class="row line"><strong>{t('Response','调节速度')}</strong><div class="segment">
     {#each ['Smooth','Balanced','Fast'] as speed,i}<button class={{selected:speed===c.speed}} onclick={()=>save({speed})}>{zh?['平缓','均衡','快速'][i]:speed}</button>{/each}
    </div></div>
    <div class="row"><strong>{t('Display calibration','显示器校准')}</strong>
     <button class="primary" disabled={s.actual==null} onclick={async()=>{if(await act('begin',{id}))cal=id}}><ScanLine/>{t('Calibrate','开始校准')}</button>
    </div>
   {:else}<p>{t('No compatible display detected','未检测到可用显示器')}</p>{/if}
  {:else if index===1}
   <div class="row"><strong>{t('Learn my preferences','学习我的偏好')}</strong>{@render toggle(c.preference_learning,t('Learning','偏好学习'),preference_learning=>save({preference_learning}))}</div>
   <div class="row"><small>{data.count} {t('samples','条样本')}</small>
   {#if resetting}
    <button onclick={()=>resetting=false}>{t('Cancel','取消')}</button><button class="error" onclick={async()=>{await act('reset');resetting=false}}>{t('Delete all samples','删除全部样本')}</button>
   {:else}<button class="link" disabled={!data.count} onclick={()=>resetting=true}><RotateCcw/>{t('Reset','重置')}</button>{/if}</div>
   {#await loadChart() then module}
    <module.default points={data.curve} labels={[t('Base','基础'),t('Prediction','预测')]}/>
   {/await}
   <div class="legend">{t('Screen content','画面亮度')}<span>{t('Base','基础')}</span><span>{t('Prediction','预测')}</span></div>
   <div class="row line"><strong>{t('Pause dimming in','暂停调光的应用')}</strong><button onclick={()=>add()}><FolderOpen/>{t('Browse','浏览')}</button></div>
   {#if s?.app&&!c.paused_apps.includes(s.app)}<button class="link" onclick={()=>add(s?.app)}><Plus/>{s.app}</button>{/if}
   {#each c.paused_apps as name}<div class="row"><span>{name}</span><button title={t('Remove','移除')} onclick={()=>save({paused_apps:c?.paused_apps.filter(a=>a!==name)})}><Trash2/></button></div>{/each}
  {:else if index===2}
   <div class="row"><strong>{t('Multiple displays','多屏模式')}</strong>{@render toggle(c.multi_monitor,t('Multiple displays','多屏模式'),multi_monitor=>save({multi_monitor}))}</div>
   <div class="row"><strong>{t('Low power mode','低功耗模式')}</strong>{@render toggle(c.low_power_mode,t('Low power','低功耗'),low_power_mode=>save({low_power_mode}))}</div>
   <div class="row"><strong>{t('Ambient light','环境光')}</strong>
    {#if c.light_mode==='Sensor'}<small>{data.lux==null?t('Unavailable','不可用'):Math.round(data.lux)+' lx'}</small>{/if}
    <select aria-label="Light" value={c.light_mode} onchange={e=>save({light_mode:e.currentTarget.value})}>{#each ['Off','Sensor','Dim','Normal','Bright'] as v,i}<option value={v}>{zh?['关闭','光线传感器','昏暗','正常','明亮'][i]:v}</option>{/each}</select>
   </div>
   <div class="row line"><strong>{t('Dim when idle','闲置自动调暗')}</strong>{@render toggle(c.idle_enabled,t('Idle','闲置'),idle_enabled=>save({idle_enabled}))}</div>
   {#if c.idle_enabled}
    <div class="row"><label>{t('After','闲置')} <input type="number" min="1" max="1440" value={c.idle_minutes} onchange={e=>save({idle_minutes:+e.currentTarget.value})}/> {t('min','分钟')}</label>
    <label>{t('Dim by','调暗')} <input type="number" min="1" max="100" value={c.idle_percent} onchange={e=>save({idle_percent:+e.currentTarget.value})}/>%</label></div>
   {/if}
   <div class="row line"><strong>{t('Start with Windows','开机自启')}</strong>{@render toggle(auto,t('Autostart','开机自启'),startup)}</div>
   <div class="row"><strong>{t('Language','语言')}</strong><select aria-label="Language" value={c.language} onchange={e=>save({language:e.currentTarget.value})}><option value="system">{t('System','跟随系统')}</option><option value="zh-CN">简体中文</option><option value="en">English</option></select></div>
  {:else}
   <div class="about"><img src={icon} width="60" alt=""/><div><h2>Dynamic Brightness</h2>v{version}</div></div>
   <div class="row line"><strong>{updateText||t('Updates','版本更新')}</strong><button onclick={check}><RefreshCw/>{t('Check for updates','检查更新')}</button></div>
   <div class="row"><strong>GitHub Releases</strong><button onclick={()=>act('releases')}>{t('Downloads','下载')}<ArrowUpRight/></button></div>
  {/if}
  {/if}
 </main>
</div>
{/if}
