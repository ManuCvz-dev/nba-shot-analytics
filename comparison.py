import json
from pathlib import Path
from html import escape
from plotly.offline import get_plotlyjs
from plotly.utils import PlotlyJSONEncoder
from dashboard import hexmap
from analytics import metrics

def compare(a,b,league,grid=30,minimum=3,baseline=15,mode='Relative efficiency'):
    players=[a,b]
    peak=max(hexmap(p,league,grid,minimum,baseline,mode,counts_only=True) for p in players)
    figs=[hexmap(p,league,grid,minimum,baseline,mode,shared_peak=peak) for p in players]
    for f in figs: f.update_layout(dragmode='pan',showlegend=False)
    names=[str(p.PLAYER_NAME.iloc[0]) for p in players]
    payload=json.dumps(dict(figs=[f.to_plotly_json() for f in figs],stats=[metrics(p) for p in players],names=names),cls=PlotlyJSONEncoder).replace('</','<\\/')
    meta=figs[0].layout.meta
    gradient=','.join(meta['scale']); title={'Relative efficiency':'PPS delta','Shooting accuracy':'FG%','Shot frequency':'Attempts'}[mode]
    counts=sorted(set([1,max(1,round(peak/4)),max(1,round(peak/2)),peak]))
    keys=''.join(f'<div><svg width="48" height="38" viewBox="-24 -19 48 38"><polygon data-count="{n}" fill="#8FA3C0" stroke="#B5C4D5"/></svg><div>{n}</div></div>' for n in counts)
    css=Path(__file__).with_name('style.css').read_text()
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>{css}
body{{margin:0;background:#0F1B2D;color:#DCE6F3;font-family:Inter,Arial,sans-serif}} .charts{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}} section{{min-width:0;border:1px solid #30435b;border-radius:12px;padding:12px}} h2{{font-family:var(--display);margin:0;text-transform:uppercase;color:white}} .key{{display:flex;justify-content:space-around;gap:20px;padding:15px;flex-wrap:wrap}} .sizes,.ticks{{display:flex;justify-content:space-between;text-align:center}} .ramp{{width:240px;height:12px;border-radius:3px;margin:12px 0 5px}} table{{width:100%;table-layout:fixed;border-collapse:collapse;text-align:center;margin-top:15px}} th,td{{padding:12px 4px;border-bottom:1px solid #30435b}} th:first-child,td:first-child,th:last-child,td:last-child{{width:40%}} th:nth-child(2),td:nth-child(2){{width:20%;color:#9FB0C8}} th{{color:#F28C28;font-family:var(--display);font-size:22px}} td:first-child,td:last-child{{font-size:20px;font-weight:600}} th:first-child,td:first-child{{padding-left:10%}} th:last-child,td:last-child{{padding-right:10%}} button{{background:#17283e;color:white;border:1px solid #30435b;border-radius:6px;padding:8px;cursor:pointer}} @media(max-width:700px){{.charts{{grid-template-columns:1fr}}}}
</style><script>{get_plotlyjs()}</script></head><body><div style="padding:12px 0"><label><input type="checkbox" id="linked" checked> Linked selection · same court area for both players</label></div><div class="charts">{''.join(f'<section><h2>{escape(n)}</h2><div id="g{i}"></div><div id="scope{i}"></div></section>' for i,n in enumerate(names))}</div><div class="key"><div>{title}<div class="ramp" style="background:linear-gradient(to right,{gradient})"></div><div class="ticks"><span>{meta['low']:g}</span><span>{(meta['low']+meta['high'])/2:g}</span><span>{meta['high']:g}</span></div></div><div>Shared shot attempts · hexagon size<div class="sizes">{keys}</div></div></div><button id="clear">Clear selections</button><table id="stats"></table><script>const payload={payload};</script><script>{Path(__file__).with_name('comparison.js').read_text()}</script></body></html>'''
