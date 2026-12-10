"""Read-only as-of historical features, matching V6.9 smoothing."""
import sqlite3
from pathlib import Path
import pandas as pd
from build_historical_features import KEYS

POLICY=[('league_type',None,100),('league_zone','league_type',100),('league_action','league_type',100),('player_type','league_type',100),('player_zone','league_zone',50),('player_action','league_action',50),('player_season','player_type',100)]

def snapshot(db, cutoff, player_id):
    cutoff=pd.Timestamp(cutoff).strftime('%Y-%m-%d')
    tables={}
    with sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True) as c:
        for name,keys in KEYS.items():
            cols=','.join(keys)
            where='date(GAME_DATE)< ? AND value IN (2,3)'
            params=[cutoff]
            if 'PLAYER_ID' in keys:
                where+=' AND PLAYER_ID=?'; params.append(player_id)
            rows=c.execute(f'SELECT {cols}, count(*), sum(SHOT_MADE) FROM shots WHERE {where} GROUP BY {cols}',params)
            tables[name]={tuple(r[:-2]):tuple(r[-2:]) for r in rows}
    return tables

def enrich(row,tables):
    import numpy as np
    out=dict(row)
    for name,parent,k in POLICY:
        n,m=tables[name].get(tuple(row[key] for key in KEYS[name]),(0,0))
        prior=out[parent+'_rate'] if parent else (.35 if row['value']==3 else .50)
        out[name+'_n']=n; out[name+'_rate']=float(np.float32((m+k*prior)/(n+k)))
    out['is_backcourt']=int(row['BASIC_ZONE'].lower()=='backcourt')
    return out
