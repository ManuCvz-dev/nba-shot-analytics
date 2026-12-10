import json
from pathlib import Path
from plotly.offline import get_plotlyjs
from plotly.utils import PlotlyJSONEncoder
from dashboard import scatter, hexmap
from analytics import metrics

def render(player, league, grid=30, minimum=3, baseline=15, mode='Relative efficiency'):
    s=scatter(player); h=hexmap(player,league,grid,minimum,baseline,mode)
    for trace,made in zip(s.data[:2],[False,True]):
        d=player[player.SHOT_MADE.eq(made)]
        trace.customdata=[[1,int(made),int(v)*int(made)] for v in d.value]
        trace.selected=dict(marker=dict(opacity=1)); trace.unselected=dict(marker=dict(opacity=.2))
    for f in (s,h): f.update_layout(dragmode='pan',showlegend=False)
    payload=json.dumps({'figs':[s.to_plotly_json(),h.to_plotly_json()],'full':metrics(player),'mode':mode},cls=PlotlyJSONEncoder).replace('</','<\\/')
    meta=h.layout.meta
    counts=sorted(set([1,max(1,round(meta['size_peak']/4)),max(1,round(meta['size_peak']/2)),meta['size_peak']]))
    gradient=','.join(meta['scale'])
    title={'Relative efficiency':'PPS delta','Shooting accuracy':'FG%','Shot frequency':'Attempts'}[mode]
    ticks=[meta['low'],(meta['low']+meta['high'])/2,meta['high']]
    key=f'<div class="chartkey"><div><strong>{title}</strong><div class="ramp" style="background:linear-gradient(to right,{gradient})"></div><div class="ticks">'+''.join(f'<span>{v:g}</span>' for v in ticks)+'</div></div><div><strong>Shot attempts · hexagon size</strong><div class="sizes">'+''.join(f'<div><svg width="48" height="38" viewBox="-24 -19 48 38"><polygon data-count="{n}" fill="#8FA3C0" stroke="#B5C4D5" stroke-width="0.7"/></svg><span>{n}</span></div>' for n in counts)+'</div></div></div>'
    shotkey='<div class="shotkey"><strong>Shot result</strong><div class="shotitems"><button type="button" data-shot="0" aria-pressed="true"><span class="missed">×</span> Missed</button><button type="button" data-shot="1" aria-pressed="true"><span class="made">●</span> Made</button></div></div>'
    css=Path(__file__).with_name('style.css').read_text()
    js=Path(__file__).with_name('interaction.js').read_text()
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>{css}
body{{margin:0;background:#0F1B2D;color:#fff;font-family:var(--body)}} .stats{{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}} .metric{{background:#17283e;border:1px solid #31445d;border-top:3px solid #F28C28;border-radius:10px;padding:12px}} .metric b{{display:block;font:700 32px var(--display)}} .metric span{{font-size:12px;color:#aabbd0;text-transform:uppercase}} .charts{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}} .panel{{min-width:0;border:1px solid #30435b;border-radius:12px;padding:8px}} h3{{margin:6px 8px}} #scope{{font-size:13px;color:#aabbd0;margin:12px 0}} @media(max-width:700px){{.charts{{grid-template-columns:1fr}}.stats{{grid-template-columns:repeat(3,1fr)}}}}
.shotkey{{padding:8px 16px 12px;color:#DCE6F3;font-size:12px}} .shotitems{{display:flex;gap:24px;margin-top:12px;align-items:center}} .shotitems button{{background:none;border:0;color:inherit;font:inherit;cursor:pointer;padding:4px}} .shotitems button[aria-pressed="false"]{{opacity:.4}} .missed{{color:#8FA3C0;font-size:18px}} .made{{color:#26C759;font-size:13px}} .chartkey{{display:grid;grid-template-columns:1fr 1fr;gap:20px;padding:8px 16px 12px;color:#DCE6F3;font-size:12px}} .ramp{{height:12px;border-radius:3px;margin-top:12px}} .ticks,.sizes{{display:flex;justify-content:space-between;gap:4px}} .sizes>div{{display:flex;flex-direction:column;align-items:center}} .ticks{{margin-top:5px}}
</style><script>{get_plotlyjs()}</script></head><body><div class="stats" id="stats"></div><div id="scope" aria-live="polite"></div><div class="charts"><section class="panel"><h3>SHOT LOCATIONS</h3><div id="scatter"></div>{shotkey}</section><section class="panel"><h3>{mode.upper()}</h3><div id="hex"></div>{key}</section></div><script>const payload={payload};</script><script>{js}</script></body></html>'''
