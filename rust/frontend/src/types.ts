export type Settings={
 enabled:boolean;language:string;speed:string;preference_learning:boolean;multi_monitor:boolean
 low_power_mode:boolean;monitor_index:number;light_mode:string;idle_enabled:boolean
 idle_percent:number;idle_minutes:number;paused_apps:string[]
}
export type Status={sample:number;actual:number|null;level:number|null;target:number|null;app:string;mode:string;error:string}
export type Snapshot={
 settings:Settings;displays:Record<number,{name:string}>;status:Record<number,Status>
 limits:number[];anchors:number[]|null;count:number;lux:number|null;curve:number[][];error:string
}
export function scale(value:number,anchors:number[]|null,reverse=false){
 const points=[[0,0],[100,100]]
 if(anchors){
  if(anchors[0]>0)points.splice(1,0,[anchors[0],30])
  if(anchors[1]<100)points.splice(-1,0,[anchors[1],70])
 }
 const i=reverse?1:0
 for(let n=1;n<points.length;n++){
  const a=points[n-1],b=points[n]
  if(value<=b[i])return a[1-i]+(b[1-i]-a[1-i])*(value-a[i])/(b[i]-a[i])
 }
 return 100
}
