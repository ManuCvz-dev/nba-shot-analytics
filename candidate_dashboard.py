"""Experimental map adapter. No active model files are changed."""
from pathlib import Path
import json, sqlite3
from functools import lru_cache
from threading import RLock
MODEL_LOCK=RLock()

def fingerprint(path):
    path=Path(path).resolve(); st=path.stat()
    wal=Path(str(path)+"-wal")
    ws=wal.stat() if wal.exists() else None
    return (str(path),st.st_size,st.st_mtime_ns, None if ws is None else (ws.st_size,ws.st_mtime_ns))

from persistent_history_v6185 import cached_snapshot, cached_contexts

@lru_cache(maxsize=4)
def cached_models(keys):
    models={}; known=set()
    for v, model_key, meta_key in keys:
        meta=json.loads(Path(meta_key[0]).read_text())
        model=lgb.Booster(model_file=model_key[0])
        if model.feature_name()!=meta["features"]: raise ValueError("Candidate schema mismatch")
        models[v]=(model,meta); known.update(meta["categories"]["PLAYER_ID"])
    return models,known

import numpy as np
import pandas as pd
import lightgbm as lgb
from live_history import snapshot, enrich
from game_context import contexts, marginal_predict

def prepare(db, season, player_id, player_context, calibrated=False):
    db=Path(db).resolve()
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:
        last=c.execute('SELECT max(date(GAME_DATE)) FROM shots WHERE SEASON_2=? AND PLAYER_ID=?',(str(season),int(player_id))).fetchone()[0]
    if not last: raise ValueError('No dated player history')
    cutoff=(pd.Timestamp(last)+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    key=fingerprint(db)
    tables=cached_snapshot(key,cutoff,int(player_id))
    root=db.parent/'v610_candidates'
    keys=tuple((v,fingerprint(root/f'candidate_{v}pt.txt'),fingerprint(root/f'candidate_{v}pt_metadata.json')) for v in (2,3))
    models,known=cached_models(keys)
    def predict(rows):
        out=np.full(len(rows),np.nan)
        groups={}
        for i,row in enumerate(rows): groups.setdefault((int(row['value']),row['ACTION_TYPE']),[]).append(i)
        for (v,action),indices in groups.items():
            model,meta=models[v]; enriched=[]
            for i in indices:
                row=dict(rows[i],PLAYER_ID=int(player_id),SEASON_2=str(season)); enriched.append(enrich(row,tables))
            dist=cached_contexts(key,cutoff,v,action)
            with MODEL_LOCK:
                predict_fn = marginal_predict
                if calibrated and v == 2:
                    from calibration_map import marginal_predict as predict_fn
                out[indices]=predict_fn(model,meta,enriched,dist)
        if not np.isfinite(out).all() or ((out<0)|(out>1)).any(): raise ValueError('Invalid candidate probabilities')
        return out
    return predict,{'known_player_ids':sorted(known)},player_context,cutoff
