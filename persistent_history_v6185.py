"""Local JSON cache for read-only historical query results; no pickle."""
import json, hashlib, os, tempfile
from pathlib import Path
from functools import lru_cache
import pandas as pd
import live_history, game_context, build_historical_features, summary_history
import sqlite3, warnings

def summary_or_raw(kind, *args):
    try:
        return getattr(summary_history, kind)(*args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        warnings.warn(f"Historical summary unavailable; using raw queries: {exc}", UserWarning)
        return getattr(live_history if kind == "snapshot" else game_context, kind)(*args)

def signature():
    return tuple(hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (live_history,game_context,build_historical_features,summary_history))

def load_or_compute(kind,key,args,compute,encode,decode):
    root=Path(key[0]).parent/'.nba_history_cache_v6185'
    token=hashlib.sha256(json.dumps([kind,key,args,signature()],sort_keys=True).encode()).hexdigest()
    path=root/(token+'.json')
    try:
        return decode(json.loads(path.read_text()))
    except (OSError,ValueError,TypeError,KeyError):
        pass
    result=compute()
    tmp=None
    try:
        root.mkdir(mode=0o700,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',dir=root,delete=False) as f:
            tmp=Path(f.name); json.dump(encode(result),f,allow_nan=False)
        os.replace(tmp,path)
    except (OSError,ValueError,TypeError):
        pass
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)
    return result

@lru_cache(maxsize=8)
def cached_snapshot(key,cutoff,player_id):
    return load_or_compute('snapshot',key,[cutoff,player_id],lambda:summary_or_raw("snapshot",key[0],cutoff,player_id),lambda t:{n:[[list(k),list(v)] for k,v in d.items()] for n,d in t.items()},lambda t:{n:{tuple(k):tuple(v) for k,v in d} for n,d in t.items()})

@lru_cache(maxsize=32)
def cached_contexts(key,cutoff,v,action):
    return load_or_compute('contexts',key,[cutoff,v,action],lambda:summary_or_raw("contexts",key[0],cutoff,v,action),lambda d:{'columns':list(d.columns),'rows':d.values.tolist(),'types':{c:str(t) for c,t in d.dtypes.items()}},lambda d:pd.DataFrame(d['rows'],columns=d['columns']).astype(d['types']))
