import numpy as np
import pandas as pd
import plotly.graph_objects as go
import matplotlib.pyplot as plt
from analytics import _hexbin_stats, BACKGROUND, LINES, ORANGE, GREEN, metrics, zones

EXTENT=(-25,25,-5.25,41.75)

def court(fig):
    def line(x,y):
        fig.add_trace(go.Scatter(x=x,y=y,mode='lines',line=dict(color=LINES,width=1.4),hoverinfo='skip',showlegend=False))
    line([-25,25,25,-25,-25],[-5.25,-5.25,41.75,41.75,-5.25]); line([-8,-8,8,8],[-5.25,13.75,13.75,-5.25])
    a=np.linspace(0,2*np.pi,100); line(.75*np.cos(a),.75*np.sin(a)); line([-3,3],[-1.25,-1.25])
    a=np.linspace(0,np.pi,100); line(6*np.cos(a),13.75+6*np.sin(a))
    a=np.linspace(np.arccos(22/23.75),np.pi-np.arccos(22/23.75),150); line(23.75*np.cos(a),23.75*np.sin(a))
    for x in [-22,22]: line([x,x],[-5.25,np.sqrt(23.75**2-22**2)])
    fig.update_layout(template='plotly_dark',paper_bgcolor=BACKGROUND,plot_bgcolor=BACKGROUND,height=510,margin=dict(l=12,r=12,t=36,b=16),xaxis=dict(range=[-30,30],constrain="domain",visible=False),yaxis=dict(range=[-10,46],constrain="domain",visible=False,scaleanchor='x',scaleratio=1),hovermode='closest',font=dict(family='Inter, Arial, sans-serif',size=13,color='#DCE6F3'),hoverlabel=dict(bgcolor='#1B2A40',font_size=14,font_family='Inter, Arial, sans-serif'),legend=dict(orientation='h',y=1.04))
    return fig

def hexmap(player,league,grid=30,min_player=3,min_league=15,mode='Relative efficiency', shared_peak=None, counts_only=False):
    f,ax=plt.subplots()
    try:
        xy,n,p,m=_hexbin_stats(ax,player,EXTENT,grid); lxy,ln,lp,lm=_hexbin_stats(ax,league,EXTENT,grid)
        assert np.allclose(xy,lxy)
        t=ax.hexbin([],[],gridsize=grid,extent=EXTENT,mincnt=0); base=t.get_paths()[0].vertices.copy()
    finally: plt.close(f)
    if counts_only: return int(n.max())
    active=np.flatnonzero((n>=min_player)&((ln>=min_league) if mode=='Relative efficiency' else True))
    fig=go.Figure(); peak=max(1,n.max(),shared_peak or 0); colorscale=[[0,'#E63333'],[.5,'#FACE33'],[1,GREEN]] if mode=='Relative efficiency' else 'YlOrRd'
    from plotly.colors import sample_colorscale
    vals=[]; hover_colors=[]
    for i in active:
        val=p[i]/n[i]-lp[i]/ln[i] if mode=='Relative efficiency' else (100*m[i]/n[i] if mode=='Shooting accuracy' else n[i]); vals.append(val)
        lo,hi=(-.5,.5) if mode=='Relative efficiency' else ((0,100) if mode=='Shooting accuracy' else (0,peak))
        color=sample_colorscale(colorscale,[float(np.clip((val-lo)/(hi-lo),0,1))])[0]
        hover_colors.append(color)
        poly=xy[i]+base*0.90*np.sqrt(n[i]/peak); poly[:,0]=np.clip(poly[:,0],-25,25); poly[:,1]=np.clip(poly[:,1],-5.25,41.75)
        fig.add_trace(go.Scatter(x=poly[:,0],y=poly[:,1],fill='toself',mode='lines',fillcolor=color,line=dict(color='#B5C4D5',width=.6),hoverinfo='skip',showlegend=False))
    lo,hi=(-.5,.5) if mode=='Relative efficiency' else ((0,100) if mode=='Shooting accuracy' else (0,peak))
    details=[f'Attempts: {n[i]:.0f}<br>Makes: {m[i]:.0f}<br>Misses: {n[i]-m[i]:.0f}<br>FG%: {100*m[i]/n[i]:.1f}%' for i in active]
    fig.add_trace(go.Scatter(x=xy[active,0].tolist(),y=xy[active,1].tolist(),mode='markers',marker=dict(size=12,opacity=.01,color=vals,colorscale=colorscale,cmin=lo,cmax=hi,showscale=False,colorbar=dict(title={'Relative efficiency':'PPS delta','Shooting accuracy':'FG%','Shot frequency':'Attempts'}[mode],len=.65,x=1.02,xanchor="left",thickness=18)),customdata=[[int(n[i]),int(m[i]),int(p[i])] for i in active],text=details,hoverlabel=dict(bordercolor=hover_colors,bgcolor='#1B2A40'),hovertemplate='%{text}<extra></extra>',showlegend=False))
    fig.update_layout(meta=dict(size_peak=int(peak), size_width=float(np.ptp(base[:,0])*0.90), size_height=float(np.ptp(base[:,1])*0.90), scale=sample_colorscale(colorscale,np.linspace(0,1,21).tolist()), low=lo, high=float(hi)))
    return court(fig)

def scatter(player):
    fig=go.Figure()
    for made in [False,True]:
        d=player[player.SHOT_MADE.eq(made)]; fig.add_trace(go.Scatter(x=d.x,y=d.y,mode='markers',name='Made' if made else 'Missed',marker=dict(color=GREEN if made else LINES,size=2.2,symbol='circle' if made else 'x',opacity=.58,line=dict(width=0.25,color=BACKGROUND)),text=d.BASIC_ZONE,hovertemplate='%{text}<extra></extra>'))
    return court(fig)
