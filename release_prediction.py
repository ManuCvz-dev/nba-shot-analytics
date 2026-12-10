"""Release routing: calibrated 2PT ML and frozen-policy hierarchical 3PT."""
from functools import lru_cache
import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from candidate_dashboard import fingerprint, cached_models, MODEL_LOCK
from persistent_history_v6185 import cached_snapshot, cached_contexts
from live_history import enrich
from calibration_map import marginal_predict
from evaluate_v622 import predict as hierarchical_predict

@lru_cache(maxsize=4)
def three_history(key, cutoff, season):
    with sqlite3.connect(Path(key[0]).as_uri()+'?mode=ro',uri=True) as c:
        h=pd.read_sql_query('SELECT PLAYER_ID,ACTION_TYPE,BASIC_ZONE,SHOT_MADE FROM shots WHERE value=3 AND date(GAME_DATE)< ? AND SEASON_2=?',c,params=(cutoff,season))
    if h.empty or not h.SHOT_MADE.isin([0,1]).all(): raise ValueError('No valid preceding-season three-point history')
    return h

def prepare(db, season, player_id, player_context):
    db=Path(db).resolve(); key=fingerprint(db)
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:
        last=c.execute('SELECT max(date(GAME_DATE)) FROM shots WHERE SEASON_2=? AND PLAYER_ID=?',(season,player_id)).fetchone()[0]
    if not last: raise ValueError('No dated player history')
    cutoff=(pd.Timestamp(last)+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    year=int(season[:4]); prior=f'{year-1}-{year%100:02d}'
    def predict(rows):
        out=np.full(len(rows),np.nan); groups={}
        for i,r in enumerate(rows): groups.setdefault((int(r['value']),r['ACTION_TYPE']),[]).append(i)
        for (v,action),ix in groups.items():
            if v==3:
                h=three_history(key,cutoff,prior)
                d=pd.DataFrame([dict(rows[i],PLAYER_ID=int(player_id)) for i in ix])
                out[ix]=hierarchical_predict(h,d).hierarchical.to_numpy()
            elif v==2:
                root=db.parent/'v610_candidates'
                models,_=cached_models(((2,fingerprint(root/'candidate_2pt.txt'),fingerprint(root/'candidate_2pt_metadata.json')),))
                model,meta=models[2]; tables=cached_snapshot(key,cutoff,int(player_id))
                enriched=[enrich(dict(rows[i],PLAYER_ID=int(player_id),SEASON_2=season),tables) for i in ix]
                dist=cached_contexts(key,cutoff,2,action)
                with MODEL_LOCK: out[ix]=marginal_predict(model,meta,enriched,dist)
            else: raise ValueError('Unsupported shot value')
        if not np.isfinite(out).all() or ((out<0)|(out>1)).any(): raise ValueError('Invalid release probabilities')
        return out
    # Personalization is based on historical counts, not encoder membership alone.
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:
        known=c.execute('SELECT 1 FROM shots WHERE PLAYER_ID=? AND date(GAME_DATE)< ? LIMIT 1',(player_id,cutoff)).fetchone()
    return predict,{'known_player_ids':[str(player_id)] if known else []},player_context,cutoff
