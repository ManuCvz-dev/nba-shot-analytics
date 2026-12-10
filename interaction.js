const graphs=[document.getElementById('scatter'),document.getElementById('hex')];
let selection=null, history=[], busy=false, current;
const homes=payload.figs.map(f=>({xaxis:{range:f.layout.xaxis.range.slice()},yaxis:{range:f.layout.yaxis.range.slice()}}));
const clone=x=>JSON.parse(JSON.stringify(x));
function renderStats(){
 let n=payload.full.FGA,m=payload.full.FGM,p=payload.full.Points;
 if(selection){n=0;m=0;p=0;for(const row of selection.rows){n+=row[0];m+=row[1];p+=row[2];}}
 const pct=x=>n?(100*x/n).toFixed(1)+'%':'—';
 document.getElementById('stats').innerHTML=[['Attempts',n.toLocaleString()],['Makes',m.toLocaleString()],['FG%',pct(m)],['eFG%',pct(p/2)],['Points / shot',n?(p/n).toFixed(2):'—']].map(([k,v])=>`<div class="metric"><span>${k}</span><b>${v}</b></div>`).join('');
 document.getElementById('scope').textContent=selection?`${n.toLocaleString()} selected attempts · ${selection.graph===0?'individual shots':'visible hexagon centers'} · Undo or Clear selection to restore`: 'All filtered shots · Lasso or box select either court to update statistics · Use chart toolbar to zoom; scroll page normally';
}
function snapshot(){return {selection:clone(selection),views:graphs.map(g=>({x:clone(g.layout.xaxis.range),y:clone(g.layout.yaxis.range),drag:g.layout.dragmode,visible:g.data.map(t=>t.visible??true)}))};}
function record(){if(busy)return;const next=snapshot();if(JSON.stringify(next)!==JSON.stringify(current)){history.push(current);current=next;}}
async function paint(){for(let j=0;j<graphs.length;j++){const g=graphs[j];for(let i=0;i<g.data.length;i++){if(!g.data[i].customdata)continue;const ids=selection&&selection.graph===j?(selection.indices[i]||[]):null;await Plotly.restyle(g,{selectedpoints:[ids]},[i]);}}renderStats();}
async function undo(){if(busy||!history.length)return;busy=true;const prev=history.pop();selection=prev.selection;try{for(let i=0;i<2;i++){const g=graphs[i],v=prev.views[i];await Plotly.relayout(g,{'xaxis.range':v.x,'yaxis.range':v.y,dragmode:v.drag,selections:[]});await Plotly.restyle(g,{visible:v.visible});}await paint();current=snapshot();}finally{busy=false;}}
async function clear(){if(busy)return;busy=true;try{selection=null;for(const g of graphs)await Plotly.relayout(g,{selections:[]});await paint();}finally{busy=false;record();}}
const icon={width:24,height:24,path:'M10 5 L3 12 L10 19 L10 14 L15 14 Q21 14 21 20 L23 20 Q24 8 15 8 L10 8 Z'};
const config={responsive:true,displaylogo:false,scrollZoom:false,doubleClick:'reset',doubleClickDelay:300,modeBarButtonsToRemove:['zoom2d','zoomIn2d','zoomOut2d','autoScale2d','resetScale2d','pan2d'],modeBarButtonsToAdd:[{name:'Undo last action',icon,click:undo},{name:'Clear selection',icon:Plotly.Icons.eraseshape||Plotly.Icons.home,click:clear}]};
Promise.all(graphs.map((g,i)=>Plotly.newPlot(g,payload.figs[i].data,payload.figs[i].layout,config))).then(()=>{
 current=snapshot();renderStats();updateSizeKey();syncShotKey();
 graphs.forEach((g)=>{
   const hint=document.createElement('div');
   hint.className='zoom-hint';
   hint.textContent='Click chart to enable cursor zoom';
   g.parentElement.insertBefore(hint,g);
   let armed=false;
   g.addEventListener('click',()=>{armed=!armed;hint.textContent=armed?'Cursor zoom enabled · click again to disable':'Click chart to enable cursor zoom';hint.classList.toggle('active',armed);});
   g.addEventListener('wheel',async ev=>{
     if(!armed || busy) return;
     ev.preventDefault(); ev.stopPropagation();
     const fl=g._fullLayout, rect=g.getBoundingClientRect();
     const ax=fl.xaxis, ay=fl.yaxis;
     const px=ev.clientX-rect.left-ax._offset;
     const py=ev.clientY-rect.top-ay._offset;
     if(px<0||px>ax._length||py<0||py>ay._length)return;
     const cx=ax.p2d(px), cy=ay.p2d(py);
     const factor=Math.exp(ev.deltaY*0.002);
     const xr=ax.range.map(v=>cx+(v-cx)*factor);
     const yr=ay.range.map(v=>cy+(v-cy)*factor);
     const home=homes[graphs.indexOf(g)];
     const sx=Math.abs(xr[1]-xr[0]), sy=Math.abs(yr[1]-yr[0]);
     if(sx<Math.abs(home.xaxis.range[1]-home.xaxis.range[0])*0.12 ||
        sy<Math.abs(home.yaxis.range[1]-home.yaxis.range[0])*0.12)return;
     record();
     await Plotly.relayout(g,{'xaxis.range':xr,'yaxis.range':yr,'xaxis.autorange':false,'yaxis.autorange':false});
   },{passive:false});
 });
document.querySelectorAll("[data-shot]").forEach(b=>b.addEventListener("click",async()=>{if(busy)return;const i=Number(b.dataset.shot);await Plotly.restyle(graphs[0],{visible:graphs[0].data[i].visible===false},[i]);syncShotKey();}));graphs[1].on("plotly_afterplot",updateSizeKey);
 graphs.forEach((g,j)=>{
 g.on('plotly_selected',async ev=>{if(busy||!ev)return;busy=true;try{const rows=[],indices={};for(const pt of ev.points||[]){const row=g.data[pt.curveNumber].customdata?.[pt.pointNumber];if(!row)continue;rows.push(row);(indices[pt.curveNumber]??=[]).push(pt.pointNumber);}selection={graph:j,rows,indices};await Plotly.relayout(graphs[1-j],{selections:[]});await paint();}finally{busy=false;record();}});
 g.on('plotly_deselect',()=>{if(!busy&&selection?.graph===j)clear();});
 g.on('plotly_relayout',async ev=>{
 if(busy)return;
 const home=homes[j];
 const x=g.layout.xaxis.range,y=g.layout.yaxis.range;
 const hx=home.xaxis.range,hy=home.yaxis.range;
 const changed=Object.keys(ev||{}).some(k=>/^[xy]axis\.(range|autorange)/.test(k));
 const span=r=>Math.abs(r[1]-r[0]);
 if(changed && (span(x)>=span(hx)-1e-5 || span(y)>=span(hy)-1e-5)){
   if(JSON.stringify(x)!==JSON.stringify(hx)||JSON.stringify(y)!==JSON.stringify(hy)){
     busy=true;
     try{await Plotly.relayout(g,{'xaxis.range':hx.slice(),'yaxis.range':hy.slice(),'xaxis.autorange':false,'yaxis.autorange':false});}
     finally{busy=false;record();}
     return;
   }
 }
 record();
 });g.on('plotly_restyle',()=>{syncShotKey();record();});
 });
});

// Size legend is calibrated to the full-court scale, independent of zoom.
function updateSizeKey(){const g=graphs[1],m=payload.figs[1].layout.meta; if(!g._fullLayout)return; const x=g._fullLayout.xaxis,y=g._fullLayout.yaxis; const hx=homes[1].xaxis.range,hy=homes[1].yaxis.range; const scale=Math.min(x._length/(hx[1]-hx[0]),y._length/(hy[1]-hy[0])); document.querySelectorAll('[data-count]').forEach(el=>{const r=Math.sqrt(Number(el.dataset.count)/m.size_peak);const w=m.size_width*scale*r/2,h=m.size_height*scale*r/2;el.setAttribute('points',[[0,-h],[w,-h/2],[w,h/2],[0,h],[-w,h/2],[-w,-h/2]].map(p=>p.join(',')).join(' '));});}

function syncShotKey(){document.querySelectorAll("[data-shot]").forEach(b=>b.setAttribute("aria-pressed",String(graphs[0].data[Number(b.dataset.shot)].visible!==false)));}
