from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
import plotly.express as px
import plotly.graph_objects as go
from analytics import load_data, metrics, zones, rankings, BACKGROUND, ORANGE, LINES
from dashboard import hexmap, scatter
from database import DB, seasons, season_data, history, teams, players_for_season, seasons_for_player
from historical import player_seasons, compare_player_seasons
st.set_page_config(page_title='NBA Shot Analytics',layout='wide')
# Cloud deployments do not include the large SQLite release assets.
if not DB.exists() or not DB.with_name('history_summary_v6184.sqlite').exists():
    from cloud_data import ensure_assets
    bar = st.progress(0, text='Preparing production databases…')
    def download_progress(name, count, total):
        bar.progress(min(count / total, 1.0) if total else 0.0,
                     text=f'Downloading {name}: {count / 1024**2:.0f} MB')
    try:
        ensure_assets(DB.parent, download_progress)
    except Exception as exc:
        st.error(f'Database initialization failed: {exc}')
        st.stop()
    bar.empty()

@st.cache_data
def data(season, revision): return season_data(season)
available=seasons()
season=None
d=None

# Player and season are linked filters. Keep canonical selections separate
# from Streamlit's widget keys so a change to one dropdown can safely update
# the other dropdown before the next script run.
def _fallback_player(season_value, valid_players):
    if not valid_players:
        return None
    import sqlite3
    with sqlite3.connect(DB) as con:
        row=con.execute(
            "SELECT PLAYER_NAME FROM shots WHERE SEASON_2=? "
            "GROUP BY PLAYER_NAME ORDER BY COUNT(*) DESC, PLAYER_NAME LIMIT 1",
            (str(season_value),)
        ).fetchone()
    return row[0] if row else valid_players[0]

def _on_season_change():
    selected_season=st.session_state["season_widget"]
    st.session_state["filter_season"]=selected_season
    valid_players=players_for_season(selected_season)
    current_player=st.session_state.get("filter_player")
    if current_player not in valid_players:
        replacement=_fallback_player(selected_season,valid_players)
        if replacement is not None:
            st.session_state["filter_player"]=replacement
            st.session_state["player_widget"]=replacement

def _on_player_change():
    selected_player=st.session_state["player_widget"]
    st.session_state["filter_player"]=selected_player
    valid_seasons=seasons_for_player(selected_player)
    current_season=st.session_state.get("filter_season")
    if current_season not in valid_seasons and valid_seasons:
        replacement=valid_seasons[0]
        st.session_state["filter_season"]=replacement
        st.session_state["season_widget"]=replacement

available=seasons()
if not available:
    st.error("No shot data is available. Import the NBA shot dataset first.")
    st.stop()

if st.session_state.get("filter_season") not in available:
    st.session_state["filter_season"]=available[0]

initial_players=players_for_season(st.session_state["filter_season"])
if st.session_state.get("filter_player") not in initial_players:
    preferred="Stephen Curry" if "Stephen Curry" in initial_players else None
    st.session_state["filter_player"]=preferred or _fallback_player(
        st.session_state["filter_season"],initial_players
    )

# Synchronize widget values BEFORE either widget is instantiated.
# This is the key detail missing from the previous implementation.
st.session_state["player_widget"]=st.session_state["filter_player"]
st.session_state["season_widget"]=st.session_state["filter_season"]

st.markdown('<style>'+Path(__file__).with_name('style.css').read_text()+'</style>',unsafe_allow_html=True)

st.markdown('''<style>
.mode-nav-label{color:#9FB0C5;font-size:11px;font-weight:700;letter-spacing:1.5px;margin:4px 0 8px 0}
div[role="radiogroup"]{gap:8px}
div[role="radiogroup"] label{background:#17283e;border:1px solid #30435b;border-radius:9px;padding:9px 15px!important}
div[role="radiogroup"] label:has(input:checked){background:#F28C28;border-color:#F28C28;color:#101b2d}
</style>''',unsafe_allow_html=True)

st.markdown("<div class='mode-nav-label'>DASHBOARD WORKSPACES</div>", unsafe_allow_html=True)
view=st.radio(
    'Dashboard mode',
    ['Individual player','Player comparison','Season history','Career comparison','Shot prediction'],
    horizontal=True,
    label_visibility='collapsed',
    key='dashboard_workspace'
)
with st.sidebar:
    st.markdown("## SCOUTING FILTERS")
    st.caption("Build your shooting profile")
    if view != 'Shot prediction':
        mode=st.selectbox('Heat map mode',['Relative efficiency','Shooting accuracy','Shot frequency'])
    else:
        mode='Relative efficiency'
    st.divider()
    # Keep the familiar visible order: Player first, Season second.
    # Options are derived from canonical state, while callbacks synchronize
    # the widget keys when the other dropdown changes.
    player_options=players_for_season(st.session_state["filter_season"])
    name=st.selectbox(
        'Player', player_options, key='player_widget', on_change=_on_player_change
    )
    season_options=seasons_for_player(st.session_state["filter_player"])
    season=st.selectbox(
        'Season', season_options, key='season_widget', on_change=_on_season_change
    )
    d=data(season,DB.stat().st_mtime_ns)
    if view == 'Shot prediction':
        # Prediction needs only the selected player and season from the sidebar.
        team='All teams'
        pool=d
        other=None
        shot='All shots'
        periods=['All periods']
        period_values={}
        grid,minimum,baseline=30,3,15
    else:
        team_options=['All teams'] + teams()
        team=st.selectbox('Team',team_options)
        pool=d if team=='All teams' else d[d.TEAM_NAME.eq(team)]
        if name not in set(pool.PLAYER_NAME):
            st.info('Selected player is not on this team in this season. Showing all teams for this player.')
            team='All teams'
            pool=d
        other=st.selectbox('Compare with',sorted(d.PLAYER_NAME.unique()),index=sorted(d.PLAYER_NAME.unique()).index('Klay Thompson') if 'Klay Thompson' in d.PLAYER_NAME.values else 0) if view=='Player comparison' else None
        shot=st.radio('Shot type',['All shots','2-point','3-point'])
        period_choices=['All periods','1st Quarter','2nd Quarter','3rd Quarter','4th Quarter','Overtime']
        periods=st.multiselect('Periods',period_choices,default=['All periods'])
        period_values={
            '1st Quarter':[1], '2nd Quarter':[2], '3rd Quarter':[3],
            '4th Quarter':[4], 'Overtime':[5,6,7,8]
        }
        grid=st.slider('Hexagon resolution',15,45,30)
        minimum=st.slider('Minimum player attempts',1,15,3)
        baseline=st.slider('Minimum league attempts',1,100,15)
    career_player_id=int(pool.loc[pool.PLAYER_NAME.eq(name),'PLAYER_ID'].iloc[0])

st.markdown(f'<div class="hero"><div class="eyebrow">COURT INTELLIGENCE / {season}</div><h1>NBA SHOT ANALYTICS</h1><p>Explore shot selection, spatial efficiency and player tendencies.</p></div>',unsafe_allow_html=True)

if view=='Career comparison':
    st.header(name.upper()+' / CAREER COMPARISON')
    h=player_seasons(career_player_id)
    career_seasons=h['Season'].astype(str).tolist()
    if len(h)<2:
        st.info('This player has fewer than two seasons in the imported dataset.')
        st.stop()
    st.caption('Season-level shooting results aggregated across all teams. Percentages are calculated from made and attempted shots.')
    left,right=st.columns(2)
    with left:
        st.metric('Career seasons in dataset',len(h))
        st.metric('Career shot attempts',f"{int(h.FGA.sum()):,}")
    with right:
        st.metric('Career average FG%',f"{h.FGM.sum()/h.FGA.sum()*100:.1f}%")
        st.metric('Career average eFG%',f"{(h.eFG_pct*h.FGA).sum()/h.FGA.sum():.1f}%")
    st.subheader('Career shooting trends')
    trend=px.line(h,x='Season',y=['FG_pct','eFG_pct','ThreeP_pct'],markers=True,
                  labels={'value':'Percentage (%)','variable':'Metric','Season':'NBA season'},
                  template='plotly_dark',color_discrete_sequence=[LINES,ORANGE,'#26C759'])
    trend.update_xaxes(type='category', categoryorder='array', categoryarray=h['Season'].astype(str).tolist(), autorange=True)
    trend.update_layout(uirevision='career-full-range-v1', paper_bgcolor=BACKGROUND,plot_bgcolor=BACKGROUND,
                        font=dict(family='Inter, Arial, sans-serif',color='#DCE6F3',size=13),
                        yaxis_title='Percentage (%)',xaxis_title=None,legend_title=None)
    st.plotly_chart(trend, width='stretch', config={'scrollZoom': False, 'doubleClick': 'reset', 'displayModeBar': True})
    pps=px.line(h,x='Season',y='PPS',markers=True,template='plotly_dark',
                labels={'PPS':'Points per shot','Season':'NBA season'},
                color_discrete_sequence=[ORANGE])
    pps.update_xaxes(type='category', categoryorder='array', categoryarray=h['Season'].astype(str).tolist(), autorange=True)
    pps.update_layout(uirevision='career-pps-full-range-v1', paper_bgcolor=BACKGROUND,plot_bgcolor=BACKGROUND,
                      font=dict(family='Inter, Arial, sans-serif',color='#DCE6F3',size=13))
    st.plotly_chart(pps, width='stretch', config={'scrollZoom': False, 'doubleClick': 'reset', 'displayModeBar': True})
    st.subheader('Compare two seasons')
    c1,c2=st.columns(2)
    with c1: sa=st.selectbox('Season A',career_seasons,index=max(0,len(career_seasons)-2),key='career_a')
    with c2: sb=st.selectbox('Season B',career_seasons,index=len(career_seasons)-1,key='career_b')
    comparison=compare_player_seasons(career_player_id,sa,sb)
    st.dataframe(comparison,hide_index=True,width='stretch')
    st.download_button('Download career history CSV',h.to_csv(index=False),'player_career_history.csv','text/csv')
    st.stop()

if view=='Season history':
    st.header(name.upper()+' / SEASON HISTORY')
    h=history(pool.loc[pool.PLAYER_NAME.eq(name),'PLAYER_ID'].iloc[0])
    h['Season']=h['Season'].astype(str)
    h=h.sort_values('Season').reset_index(drop=True)
    season_labels=h['Season'].tolist()
    st.caption(f'Full-season totals across all teams and periods; {len(h)} seasons available. Shot filters do not apply here.')
    if len(h)<2: st.info('Only one season is available for this player. Import additional seasons to see historical trends.')
    st.dataframe(h,hide_index=True,width='stretch')
    for metric in ['FGA','FG%','eFG%','PPS']:
        fig=px.line(h,x='Season',y=metric,markers=True,template='plotly_dark',color_discrete_sequence=[ORANGE])
        fig.update_traces(marker=dict(size=8),line=dict(width=2))
        fig.update_xaxes(type='category',categoryorder='array',categoryarray=season_labels,tickangle=-35)
        fig.update_layout(paper_bgcolor=BACKGROUND,plot_bgcolor=BACKGROUND,
                          xaxis_title='NBA season',yaxis_title=metric,
                          margin=dict(l=45,r=20,t=35,b=75),
                          font=dict(family='Inter, Arial, sans-serif',color='#DCE6F3',size=12))
        st.plotly_chart(fig,width='stretch',config={'scrollZoom':False,'doubleClick':'reset','displayModeBar':False})
    st.stop()
if not periods or 'All periods' in periods:
    league=d.copy()
else:
    selected_periods=[q for label in periods for q in period_values[label]]
    league=d[d.QUARTER.isin(selected_periods)]
if shot!='All shots': league=league[league.value.eq(2 if shot=='2-point' else 3)]
p=league[league.PLAYER_NAME.eq(name)]
if team!='All teams': p=p[p.TEAM_NAME.eq(team)]
if p.empty and view!='Shot prediction': st.warning('No shots match these filters.'); st.stop()

if view=='Shot prediction':
    from predictive import prediction_map_full_court
    from plotly.offline import get_plotlyjs
    import base64

    st.header(name.upper()+' / SHOT-MAKE PROBABILITY')
    st.markdown(
        "One full-court view combines both prediction models. Locations are "
        "shown only where this player's selected shot action has enough nearby "
        "historical attempts to support an estimate."
    )
    player_context=d[d.PLAYER_NAME.eq(name)].copy()
    if player_context.empty:
        st.warning("No shot history is available for this player and season.")
        st.stop()

    action_options=(
        player_context.ACTION_TYPE.dropna().astype(str)
        .value_counts().index.tolist()
    )
    if not action_options:
        st.warning("No shot-action information is available for this player.")
        st.stop()
    action_type=st.selectbox(
        "Shot action", action_options, index=0, key="prediction_full_court_action"
    )

    try:
        from release_prediction import prepare
        player_id=int(player_context.PLAYER_ID.iloc[0])
        row_predictor, model_meta, player_context, cutoff = prepare(DB, season, player_id, player_context)
        st.caption(f"Season-end retrospective estimates as of {cutoff}. Two-point game context is averaged; three-point rates use the preceding season.")
        fig,summary,hotspots=prediction_map_full_court(
            None,model_meta,player_context,player_id,action_type,row_predictor=row_predictor
        )
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.stop()
    except Exception as exc:
        st.error(f"Could not generate the shot prediction map: {exc}")
        st.stop()

    st.caption("Opacity represents nearby historical attempt counts, not confidence intervals.")
    if summary['three_point_grid_points']:
        st.warning("Three-point estimates have weak individual-shot discrimination. Small differences are not reliable rankings.")
    # A self-contained Plotly iframe gives the prediction map the same
    # click-to-enable cursor zoom and normal page-scroll behavior as the other maps.
    fig_json=fig.to_json()
    payload_b64=base64.b64encode(fig_json.encode("utf-8")).decode("ascii")
    plotly_js=get_plotlyjs()
    html=f'''<!doctype html>
<html><head><meta charset="utf-8"><style>
html,body{{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:{BACKGROUND};}}
#prediction-map{{width:100%;height:100%;}}
#zoom-status{{position:absolute;right:18px;top:10px;z-index:5;color:#AABBD0;background:rgba(15,27,45,.88);padding:6px 10px;border-radius:6px;font:12px Arial,sans-serif;pointer-events:none;}}
</style></head><body>
<div id="zoom-status">Click map to enable cursor zoom</div>
<div id="prediction-map"></div>
<script>{plotly_js}</script>
<script>
const figure=JSON.parse(atob("{payload_b64}"));
const graph=document.getElementById('prediction-map');
const status=document.getElementById('zoom-status');
const config={{responsive:true,displayModeBar:false,scrollZoom:false,doubleClick:false}};
// Court coordinates use feet on both axes. Lock their scale so the court
// geometry cannot stretch as the iframe is resized or the view is zoomed.
figure.layout.yaxis=Object.assign({{}},figure.layout.yaxis,{{scaleanchor:'x',scaleratio:1,constrain:'domain'}});
Plotly.newPlot(graph,figure.data,figure.layout,config).then(async()=>{{
  let enabled=false;
  let busy=false;
  // Capture the ACTUAL rendered axis ranges, after Plotly has applied its
  // layout/aspect-ratio constraints. These are the unzoomed full-court bounds.
  const home={{
    x:graph._fullLayout.xaxis.range.slice(),
    y:graph._fullLayout.yaxis.range.slice()
  }};
  const minZoom=0.12; // Smallest permitted viewport: 12% of the full court.
  const span=r=>Math.abs(r[1]-r[0]);
  const currentRange=(axis,fallback)=>axis.range ? axis.range.slice() : fallback.slice();
  // Clamp both the size and position while preserving reversed-axis direction.
  const clampRange=(range,full,minSpan)=>{{
    const lo=Math.min(full[0],full[1]);
    const hi=Math.max(full[0],full[1]);
    const fullWidth=hi-lo;
    const width=Math.min(fullWidth,Math.max(span(range),minSpan));
    let center=(range[0]+range[1])/2;
    center=Math.max(lo+width/2,Math.min(hi-width/2,center));
    const half=width/2;
    return full[1]>=full[0] ? [center-half,center+half] : [center+half,center-half];
  }};
  const clampView=async()=>{{
    if(busy || !graph._fullLayout) return;
    const x=currentRange(graph._fullLayout.xaxis,home.x);
    const y=currentRange(graph._fullLayout.yaxis,home.y);
    const nx=clampRange(x,home.x,span(home.x)*minZoom);
    const ny=clampRange(y,home.y,span(home.y)*minZoom);
    if(Math.abs(nx[0]-x[0])>1e-5 || Math.abs(nx[1]-x[1])>1e-5 ||
       Math.abs(ny[0]-y[0])>1e-5 || Math.abs(ny[1]-y[1])>1e-5){{
      busy=true;
      try{{await Plotly.relayout(graph,{{'xaxis.range':nx,'yaxis.range':ny,'xaxis.autorange':false,'yaxis.autorange':false}});}}
      finally{{busy=false;}}
    }}
  }};
  const setEnabled=async(value)=>{{
    enabled=value;
    graph._context.scrollZoom=false; // Native wheel zoom is disabled; bounded zoom is handled below.
    await Plotly.relayout(graph,{{dragmode:enabled?'pan':false}});
    status.textContent=enabled?'Zoom enabled · drag to pan · click again to disable':'Click map to enable cursor zoom';
    status.style.color=enabled?'#F28C28':'#AABBD0';
  }};
  // Toggle only on a click, never after a drag-to-pan gesture.
  let pointerStart=null;
  graph.addEventListener('pointerdown',ev=>{{pointerStart={{x:ev.clientX,y:ev.clientY}};}},true);
  graph.addEventListener('pointerup',ev=>{{
    if(!pointerStart) return;
    const moved=Math.hypot(ev.clientX-pointerStart.x,ev.clientY-pointerStart.y);
    pointerStart=null;
    if(moved<5 && !ev.target.closest('.modebar')) setEnabled(!enabled);
  }},true);
  graph.addEventListener('pointercancel',()=>{{pointerStart=null;}},true);
  // Cursor-centred zoom. Zooming out stops exactly at the initial full-court
  // view; zooming in stops at 12% of that view. Both axes use the same factor.
  graph.addEventListener('wheel',async ev=>{{
    if(!enabled || busy) return;
    const fl=graph._fullLayout;
    if(!fl) return;
    const rect=graph.getBoundingClientRect();
    const ax=fl.xaxis, ay=fl.yaxis;
    const px=ev.clientX-rect.left-ax._offset;
    const py=ev.clientY-rect.top-ay._offset;
    if(px<0 || px>ax._length || py<0 || py>ay._length) return;
    ev.preventDefault(); ev.stopPropagation();
    const cx=ax.p2d(px), cy=ay.p2d(py);
    const factor=Math.exp(ev.deltaY*0.0018);
    const currentX=currentRange(fl.xaxis,home.x);
    const currentY=currentRange(fl.yaxis,home.y);
    const makeZoom=(r,c,f,full)=>{{
      const width=Math.max(span(full)*minZoom,Math.min(span(full),span(r)*f));
      const ratio=(c-r[0])/(r[1]-r[0]);
      return [c-ratio*width,c+(1-ratio)*width];
    }};
    const nextX=clampRange(makeZoom(currentX,cx,factor,home.x),home.x,span(home.x)*minZoom);
    const nextY=clampRange(makeZoom(currentY,cy,factor,home.y),home.y,span(home.y)*minZoom);
    busy=true;
    try{{await Plotly.relayout(graph,{{'xaxis.range':nextX,'yaxis.range':nextY,'xaxis.autorange':false,'yaxis.autorange':false}});}}
    finally{{busy=false;}}
  }},{{passive:false}});
  // Clamp native drag-pan (and any relayout) to the original full-court bounds.
  graph.on('plotly_relayout',async()=>{{await clampView();}});
}});</script></body></html>'''
    st.caption("Scroll the page normally. Click the map once to enable cursor-centered zoom and drag-to-pan; click again to turn it off.")
    components.html(html,height=690,scrolling=True)

    st.subheader("Prediction summary")
    m1,m2,m3=st.columns(3)
    m1.metric("Average · supported area",f"{summary['mean_probability']:.1%}")
    m2.metric("Court coverage",f"{summary['support_coverage_pct']:.1f}%")
    m3.metric("Highest supported location",f"{summary['max_probability']:.1%}")
    st.caption(
        f"Displayed {summary['grid_points']:,} of {summary['legal_grid_points']:,} "
        f"legal court locations using {summary['total_action_attempts']:,} "
        f"matching {action_type} attempts. At least {summary['minimum_local_attempts']} "
        f"matching attempts within {summary['support_radius_ft']:.0f} ft are required "
        "before a location is displayed."
    )
    attempt_details=" · ".join(
        f"{key}: {count:,}" for key,count in summary["action_attempts"].items()
    )
    st.caption(f"Historical model-ready attempts by shot region: {attempt_details}.")
    st.caption(
        f"Evidence strength: {summary['strong_support_pct']:.1f}% of displayed "
        "locations have 30+ nearby attempts (full color); the rest have 5–29 "
        "(reduced opacity). Locations below the minimum are hidden."
    )
    if summary["support_coverage_pct"] < 10:
        st.warning(
            "Very little of the court has enough local historical evidence for this "
            "player, season and action. Treat this map as highly limited."
        )
    elif summary["support_coverage_pct"] < 35:
        st.info(
            "Only part of the court is supported by this player's historical shots. "
            "Blank areas are intentionally not predicted."
        )
    with st.expander("View highest-probability locations"):
        st.dataframe(hotspots,hide_index=True,width='stretch')
    with st.expander("Model validation and limitations"):
        st.markdown("**2PT:** calibrated historical machine learning, averaged over prior game contexts. On 7,716 supported shots in the 2024–25 spatial audit: AUC 0.636, Brier 0.2321, coverage 88.5%.")
        st.markdown("**3PT:** hierarchical player, action and zone rates from the preceding season. On the reused 2024–25 candidate sample (5,644 observed-zone shots): AUC 0.544, Brier 0.2315. This is not independent validation of the deployed grid.")
        st.caption("Retrospective estimates use selected-season support and may use models trained on later seasons when viewing older seasons. They are not historical backtests or forecasts of a particular game. Missing prior-season data prevents three-point estimation. No defender tracking is included.")

    st.stop()
from interactive import render
import streamlit.components.v1 as components
if view=='Player comparison':
    from comparison import compare
    q=league[league.PLAYER_NAME.eq(other)]
    if q.empty: st.warning('No shots for comparison player.'); st.stop()
    st.header('PLAYER COMPARISON')
    components.html(compare(p,q,league,grid,minimum,baseline,mode),height=1000,scrolling=True)
    st.stop()
st.header(name.upper())
components.html(render(p,league,grid,minimum,baseline,mode),height=850,scrolling=True)
st.caption('Selection updates the five top metrics. Zone charts and CSV below reflect sidebar filters only.')
a,b=st.columns(2)
with a:
    st.subheader('Shot selection by zone')
    z=zones(p,league).reset_index().sort_values('Frequency %')
    fig=px.bar(
        z, x='Frequency %', y='BASIC_ZONE', orientation='h',
        color_discrete_sequence=[ORANGE], template='plotly_dark'
    )
    fig.update_layout(
        paper_bgcolor=BACKGROUND, plot_bgcolor=BACKGROUND, yaxis_title=None,
        font=dict(family="Inter, Arial, sans-serif",size=13,color="#DCE6F3"),
        margin=dict(l=12,r=20,t=24,b=40)
    )
    # Match the Shot mix toolbar: retain image export while removing
    # Cartesian zoom, pan, selection, autoscale and reset controls.
    zone_chart_config = {
        'scrollZoom': False,
        'doubleClick': 'reset',
        'displayModeBar': True,
        'modeBarButtonsToRemove': [
            'zoom2d', 'pan2d', 'select2d', 'lasso2d',
            'zoomIn2d', 'zoomOut2d', 'autoScale2d', 'resetScale2d',
            'hoverClosestCartesian', 'hoverCompareCartesian',
            'toggleSpikelines'
        ]
    }
    st.plotly_chart(fig, width='stretch', config=zone_chart_config)
with b:
    st.subheader('Shot mix'); fig=go.Figure(go.Pie(labels=['2-point','3-point'],values=[int(p.value.eq(2).sum()),int(p.value.eq(3).sum())],hole=.55,marker=dict(colors=[LINES,ORANGE]))); fig.update_layout(template='plotly_dark',paper_bgcolor=BACKGROUND,font=dict(family='Inter, Arial, sans-serif',size=15,color='#DCE6F3'),margin=dict(l=20,r=20,t=24,b=30)); st.plotly_chart(fig, width='stretch', config={'scrollZoom': False, 'doubleClick': 'reset', 'displayModeBar': True})
st.subheader('Zone statistics'); st.dataframe(z.round(2),hide_index=True,use_container_width=True)
st.download_button('Download filtered shots',p.to_csv(index=False),'shots.csv','text/csv')
