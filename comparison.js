const gs=[0,1].map(i=>document.getElementById('g'+i)), selected=[null,null], busy=[false,false];
const home=payload.figs.map(f=>[f.layout.xaxis.range.slice(),f.layout.yaxis.range.slice()]);
function stats(){const values=payload.stats.map((s,i)=>{let n=s.FGA,m=s.FGM,p=s.Points;if(selected[i]!==null){n=m=p=0;for(const r of selected[i]){n+=r[0];m+=r[1];p+=r[2];}}document.getElementById('scope'+i).textContent=selected[i]===null?'All filtered shots':n+' selected attempts';return [n,m,n?(100*m/n).toFixed(1)+'%':'—',n?(50*p/n).toFixed(1)+'%':'—',n?(p/n).toFixed(2):'—'];});const t=document.getElementById('stats');t.replaceChildren();for(const row of [[payload.names[0],'Metric',payload.names[1]],...['Attempts','Makes','FG%','eFG%','Points / shot'].map((n,i)=>[values[0][i],n,values[1][i]])]){const tr=t.insertRow();for(const v of row){const cell=document.createElement(t.rows.length===1?'th':'td');cell.textContent=v;tr.appendChild(cell);}}}
function key(){const g=gs[0],m=payload.figs[0].layout.meta;if(!g._fullLayout)return;const scale=Math.min(g._fullLayout.xaxis._length/54,g._fullLayout.yaxis._length/51);document.querySelectorAll('[data-count]').forEach(el=>{const r=Math.sqrt(+el.dataset.count/m.size_peak),w=m.size_width*scale*r/2,h=m.size_height*scale*r/2;el.setAttribute('points',[[0,-h],[w,-h/2],[w,h/2],[0,h],[-w,h/2],[-w,-h/2]].map(p=>p.join(',')).join(' '));});}
const linked=document.getElementById('linked');
let syncing=false;
function region(ev){if(ev.lassoPoints){const {x,y}=ev.lassoPoints;return x.map((v,j)=>[v,y[j]]);}if(ev.range){const {x,y}=ev.range;return [[x[0],y[0]],[x[1],y[0]],[x[1],y[1]],[x[0],y[1]]];}return null;}
function inside(x,y,p){let hit=false;for(let i=0,j=p.length-1;i<p.length;j=i++){const [a,b]=p[i],[c,d]=p[j];const cross=(x-a)*(d-b)-(y-b)*(c-a);if(Math.abs(cross)<1e-8&&x>=Math.min(a,c)-1e-8&&x<=Math.max(a,c)+1e-8&&y>=Math.min(b,d)-1e-8&&y<=Math.max(b,d)+1e-8)return true;if((b>y)!=(d>y)&&x<(c-a)*(y-b)/(d-b)+a)hit=!hit;}return hit;}
async function applyRegion(p){syncing=true;try{for(let i=0;i<2;i++){const g=gs[i],k=g.data.findIndex(t=>t.customdata),t=g.data[k],ids=Array.from(t.x,(x,j)=>inside(x,t.y[j],p)?j:-1).filter(j=>j>=0);selected[i]=ids.map(j=>t.customdata[j]);await Plotly.restyle(g,{selectedpoints:[ids]},[k]);await Plotly.relayout(g,{selections:[],shapes:[{type:'path',path:'M '+p.map(v=>v.join(',')).join(' L ')+' Z',xref:'x',yref:'y',line:{color:'#FFFFFF',width:2,dash:'dash'},fillcolor:'rgba(255,255,255,0.06)'}]});}stats();}finally{syncing=false;}}
const config={responsive:true,displaylogo:false,scrollZoom:false,doubleClick:'reset',doubleClickDelay:300,modeBarButtonsToRemove:['zoom2d','zoomIn2d','zoomOut2d','autoScale2d','resetScale2d']};
Promise.all(gs.map((g,i)=>Plotly.newPlot(g,payload.figs[i].data,payload.figs[i].layout,config))).then(()=>{stats();key();
gs.forEach((g,i)=>{
 const hint=document.createElement('div');
 hint.className='zoom-hint';
 hint.textContent='Click chart to enable cursor zoom';
 g.parentElement.insertBefore(hint,g);
 let armed=false;
 g.addEventListener('click',()=>{
   armed=!armed;
   hint.textContent=armed?'Cursor zoom enabled · click again to disable':'Click chart to enable cursor zoom';
   hint.classList.toggle('active',armed);
 });
 g.addEventListener('wheel',async ev=>{
   if(busy[i])return;
   if(!armed){
     ev.preventDefault();
     try{window.parent.scrollBy(0,ev.deltaY);}
     catch(_){window.scrollBy(0,ev.deltaY);}
     return;
   }
   ev.preventDefault();ev.stopPropagation();
   const fl=g._fullLayout,rect=g.getBoundingClientRect(),ax=fl.xaxis,ay=fl.yaxis;
   const px=ev.clientX-rect.left-ax._offset,py=ev.clientY-rect.top-ay._offset;
   if(px<0||px>ax._length||py<0||py>ay._length)return;
   const cx=ax.p2d(px),cy=ay.p2d(py),factor=Math.exp(ev.deltaY*0.002);
   let xr=ax.range.map(v=>cx+(v-cx)*factor),yr=ay.range.map(v=>cy+(v-cy)*factor);
   const hx=home[i][0],hy=home[i][1],span=r=>Math.abs(r[1]-r[0]);
   if(span(xr)>=span(hx))xr=hx.slice();
   if(span(yr)>=span(hy))yr=hy.slice();
   if(span(xr)<span(hx)*0.12||span(yr)<span(hy)*0.12)return;
   busy[i]=true;
   try{await Plotly.relayout(g,{'xaxis.range':xr,'yaxis.range':yr,'xaxis.autorange':false,'yaxis.autorange':false});}
   finally{busy[i]=false;}
 },{passive:false});
});
gs[0].on('plotly_afterplot',key);gs.forEach((g,i)=>{g.on('plotly_selected',async ev=>{if(busy[i]||syncing||!ev)return;const p=region(ev);if(linked.checked&&p){await applyRegion(p);return;}selected[i]=(ev.points||[]).map(pt=>g.data[pt.curveNumber].customdata?.[pt.pointNumber]).filter(Boolean);stats();});g.on('plotly_deselect',()=>{if(!busy[i]&&!syncing){if(linked.checked){document.getElementById('clear').click();}else{selected[i]=null;stats();}}});g.on('plotly_relayout',async ev=>{if(busy[i]||!Object.keys(ev||{}).some(k=>/^[xy]axis\.(range|autorange)/.test(k)))return;const [x,y]=home[i],span=r=>Math.abs(r[1]-r[0]);if(span(g.layout.xaxis.range)>=span(x)-1e-5||span(g.layout.yaxis.range)>=span(y)-1e-5){if(JSON.stringify(g.layout.xaxis.range)===JSON.stringify(x)&&JSON.stringify(g.layout.yaxis.range)===JSON.stringify(y))return;busy[i]=true;try{await Plotly.relayout(g,{'xaxis.range':x.slice(),'yaxis.range':y.slice(),'xaxis.autorange':false,'yaxis.autorange':false});}finally{busy[i]=false;}}});});linked.onchange=()=>document.getElementById('clear').click();document.getElementById('clear').onclick=async()=>{if(syncing)return;syncing=true;for(let i=0;i<2;i++){busy[i]=true;try{selected[i]=null;await Plotly.relayout(gs[i],{selections:[],shapes:[]});await Plotly.restyle(gs[i],{selectedpoints:[null]},[gs[i].data.findIndex(t=>t.customdata)]);}finally{busy[i]=false;}}stats();syncing=false;};});
