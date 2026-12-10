"""Final release gate; run from installed project. No training or DB writes."""
import hashlib, sqlite3, time, subprocess, sys
from pathlib import Path
import json
import numpy as np
import pandas as pd
from release_prediction import prepare
from predictive import prediction_map_full_court, _shot_type_grid_mask
ROOT=Path(__file__).resolve().parent
DB=ROOT/'shots.sqlite'
def digest(p):
    with p.open('rb') as f: return hashlib.sha256(f.read()).hexdigest()
def main():
    cfg=json.loads((ROOT/'platt_v6193.json').read_text())
    paths={ROOT/'v610_candidates'/n:h for n,h in cfg['hashes'].items()}
    for p,h in paths.items():
        if digest(p)!=h: raise RuntimeError(f'Model fingerprint mismatch: {p}')
    for script in ['test_release_prediction.py','test_court_mask.py','test_full_court_map.py']:
        subprocess.run([sys.executable,'-W','error::RuntimeWarning',str(ROOT/script)],check=True)
    cases=[('Stephen Curry','2023-24','Jump Shot'),('Stephen Curry','2023-24','Driving Layup Shot'),('Stephen Curry','2022-23','Jump Shot'),('Nikola Jokic','2023-24','Hook Shot'),('Nikola Jokic','2023-24','Putback Layup Shot'),('Stephen Curry','2024-25','Jump Shot')]
    seen=set(); skipped=[]
    with sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True) as c:
        for name,season,action in cases:
            start=time.perf_counter()
            d=pd.read_sql_query('SELECT * FROM shots WHERE PLAYER_NAME=? AND SEASON_2=?',c,params=(name,season))
            if d.empty or not d.ACTION_TYPE.eq(action).any():
                skipped.append((name,season,action)); continue
            pid=int(d.PLAYER_ID.iloc[0]); fn,meta,ctx,cutoff=prepare(DB,season,pid,d)
            captured={}
            def capture(rows):
                p=fn(rows)
                for r,q in zip(rows,p): captured[(r['x'],r['y'])]=(r,q)
                return p
            fig,s,_=prediction_map_full_court(None,meta,ctx,pid,action,row_predictor=capture)
            plotted=set(); counts={2:0,3:0}
            for trace in fig.data:
                if trace.type!='heatmap': continue
                for j,i in zip(*np.where(np.isfinite(np.asarray(trace.z,float)))):
                    x,y=float(trace.x[i]),float(trace.y[j]); key=(x,y)
                    assert key not in plotted; plotted.add(key)
                    r,p=captured[key]; v=int(r['value']); counts[v]+=1; seen.add(v)
                    assert bool(_shot_type_grid_mask(np.array([x]),np.array([y]),'3-point')[0])==(v==3)
                    assert r['ACTION_TYPE']==action and 0<=p<=1
                    np.testing.assert_allclose(trace.z[j][i],p,atol=1e-12,rtol=0)
                    nearby=d[(d.value==v)&(d.ACTION_TYPE==action)].dropna(subset=['BASIC_ZONE','ZONE_NAME'])
                    n=int((((nearby.x-x)**2+(nearby.y-y)**2)<=s['support_radius_ft']**2+1e-9).sum())
                    dist2 = (nearby.x-x)**2 + (nearby.y-y)**2
                    radius2 = s['support_radius_ft']**2
                    lower = int((dist2 < radius2-1e-9).sum())
                    upper = int((dist2 <= radius2+1e-9).sum())
                    actual = int(trace.customdata[j][i][1])
                    assert actual>=5 and lower<=actual<=upper, (
                        name, season, action, x, y,
                        lower, actual, upper
                    )
            assert len(plotted)==len(captured)==s['grid_points']>0
            assert counts[2]==s['two_point_grid_points'] and counts[3]==s['three_point_grid_points']
            print(f'PASS {name} {season} {action}: 2PT={counts[2]}, 3PT={counts[3]}, {time.perf_counter()-start:.2f}s',flush=True)
    assert seen=={2,3},'Both model routes must be exercised'
    for p,h in paths.items(): assert digest(p)==h
    print('Skipped unavailable cases:',skipped)
    print('PASS automated release gate; browser QA and deployment still required.')
if __name__=='__main__': main()
