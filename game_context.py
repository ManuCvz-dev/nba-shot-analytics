"""Marginalize candidate predictions over observed pre-cutoff game contexts."""
import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from test_v612_parity import candidate_frame

CONTEXT=['QUARTER','MINS_LEFT','SECS_LEFT']
def contexts(db, cutoff, value, action):
    with sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True) as c:
        q='SELECT QUARTER,MINS_LEFT,SECS_LEFT,count(*) AS n FROM shots WHERE date(GAME_DATE)< ? AND value=? AND ACTION_TYPE=? AND QUARTER>=1 AND MINS_LEFT>=0 AND SECS_LEFT BETWEEN 0 AND 59 GROUP BY QUARTER,MINS_LEFT,SECS_LEFT ORDER BY QUARTER,MINS_LEFT,SECS_LEFT'
        d=pd.read_sql_query(q,c,params=(pd.Timestamp(cutoff).strftime('%Y-%m-%d'),value,action))
    if d.empty: raise ValueError('No pre-cutoff game contexts for this action and shot type')
    return d

def marginal_predict(model,meta,rows,distribution,batch=16):
    rows=pd.DataFrame(rows).drop(columns=CONTEXT,errors='ignore'); d=distribution[CONTEXT].copy(); w=distribution.n.to_numpy(dtype=float); w/=w.sum(); out=[]
    for i in range(0,len(rows),batch):
        block=rows.iloc[i:i+batch].merge(d,how='cross')
        p=np.asarray(model.predict(candidate_frame(block,meta),num_threads=4)).reshape(-1,len(d))
        if not np.isfinite(p).all() or ((p<0)|(p>1)).any(): raise ValueError('Invalid model probabilities')
        out.extend((p * w).sum(axis=1))
    return np.asarray(out)
