<script lang="ts">
 import {onMount} from 'svelte'
 import {init,use,type ECharts} from 'echarts/core'
 import {LineChart} from 'echarts/charts'
 import {GridComponent,TooltipComponent} from 'echarts/components'
 import {SVGRenderer} from 'echarts/renderers'
 use([LineChart,GridComponent,TooltipComponent,SVGRenderer])
 let {points,labels}:{points:number[][];labels:string[]}=$props()
 let host:HTMLDivElement
 let chart=$state.raw<ECharts>()
 let axis=$derived.by(()=>{
  const levels=points.flatMap(p=>p.slice(1,3))
  if(!levels.length)return {min:0,max:100,interval:25}
  const low=Math.min(...levels),high=Math.max(...levels)
  const interval=[2,5,10,20,25].find(step=>high-low<=step*4)??25
  const pad=Math.max(1,(high-low)*0.1)
  return {
   min:Math.max(0,Math.floor((low-pad)/interval)*interval),
   max:Math.min(100,Math.ceil((high+pad)/interval)*interval),interval
  }
 })
 onMount(()=>{
  const instance=init(host,null,{renderer:'svg'})
  chart=instance
  const observer=new ResizeObserver(()=>instance.resize())
  observer.observe(host)
  return ()=>{observer.disconnect();instance.dispose()}
 })
 $effect(()=>chart?.setOption({
  animation:false,grid:{top:14,left:44,right:23,bottom:29},
  tooltip:{trigger:'axis',valueFormatter:(v:number)=>v.toFixed(1)+'%'},
  xAxis:{type:'category',data:points.map(p=>p[0]+'%'),axisTick:{show:false},axisLine:{show:false},axisLabel:{interval:9}},
  yAxis:{type:'value',...axis,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{color:'#e4e9ee'}}},
  series:labels.map((name,i)=>({name,type:'line',showSymbol:false,data:points.map(p=>p[i+1]),color:i?'#087869':'#8291a3',lineStyle:{width:i?3:2,type:i?'solid':'dashed'}}))
 }))
</script>
<div bind:this={host} style="height:175px"></div>
