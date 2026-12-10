"""Exact daily aggregates in a separate SQLite database."""
import sqlite3, json
from pathlib import Path
from build_historical_features import KEYS
import pandas as pd

def fingerprint(db):
    p=Path(db).resolve(); s=p.stat(); w=Path(str(p)+'-wal'); t=w.stat() if w.exists() else None
    return [str(p),s.st_size,s.st_mtime_ns,[t.st_size,t.st_mtime_ns] if t else None]

def build(db):
    db=Path(db).resolve(); dest=db.parent/'history_summary_v6184.sqlite'; tmp=dest.with_suffix('.building'); tmp.unlink(missing_ok=True)
    before=fingerprint(db)
    try:
        with sqlite3.connect(tmp) as c:
            c.execute('ATTACH DATABASE ? AS src',(db.as_uri()+'?mode=ro',))
            for name,keys in KEYS.items():
                cols=','.join(keys); print('Building',name,flush=True)
                c.execute(f'CREATE TABLE {name} AS SELECT date(GAME_DATE) AS day,{cols},count(*) AS n,sum(SHOT_MADE) AS m FROM src.shots WHERE value IN (2,3) AND date(GAME_DATE) IS NOT NULL GROUP BY day,{cols}')
                if 'PLAYER_ID' in keys: c.execute(f'CREATE INDEX idx_{name} ON {name}(PLAYER_ID,day)')
            print('Building contexts',flush=True)
            c.execute('CREATE TABLE context AS SELECT date(GAME_DATE) AS day,value,ACTION_TYPE,QUARTER,MINS_LEFT,SECS_LEFT,count(*) AS n FROM src.shots WHERE value IN (2,3) AND date(GAME_DATE) IS NOT NULL AND QUARTER>=1 AND MINS_LEFT>=0 AND SECS_LEFT BETWEEN 0 AND 59 GROUP BY day,value,ACTION_TYPE,QUARTER,MINS_LEFT,SECS_LEFT')
            c.execute('CREATE INDEX idx_context ON context(value,ACTION_TYPE,day)')
            c.execute('CREATE TABLE metadata (signature TEXT)'); c.execute('INSERT INTO metadata VALUES (?)',(json.dumps(before),))
        if fingerprint(db)!=before: raise RuntimeError('Source changed during build')
        tmp.replace(dest)
    finally: tmp.unlink(missing_ok=True)
    print('Saved',dest,flush=True)

def connect(db):
    p=Path(db).resolve().parent/'history_summary_v6184.sqlite'
    c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
    try:
        if json.loads(c.execute('SELECT signature FROM metadata').fetchone()[0])!=fingerprint(db): raise ValueError('Stale summary')
    except Exception:
        c.close(); raise
    return c

def snapshot(db,cutoff,player_id):
    from contextlib import closing
    cutoff=pd.Timestamp(cutoff).strftime('%Y-%m-%d'); out={}
    with closing(connect(db)) as c:
        for name,keys in KEYS.items():
            cols=','.join(keys); where='day < ?'; args=[cutoff]
            if 'PLAYER_ID' in keys: where+=' AND PLAYER_ID=?'; args.append(player_id)
            out[name]={tuple(r[:-2]):tuple(r[-2:]) for r in c.execute(f'SELECT {cols},sum(n),sum(m) FROM {name} WHERE {where} GROUP BY {cols}',args)}
    return out

def contexts(db,cutoff,value,action):
    from contextlib import closing
    with closing(connect(db)) as c:
        d=pd.read_sql_query('SELECT QUARTER,MINS_LEFT,SECS_LEFT,sum(n) AS n FROM context WHERE day < ? AND value=? AND ACTION_TYPE=? GROUP BY QUARTER,MINS_LEFT,SECS_LEFT ORDER BY QUARTER,MINS_LEFT,SECS_LEFT',c,params=(pd.Timestamp(cutoff).strftime('%Y-%m-%d'),value,action))
    if d.empty: raise ValueError('No pre-cutoff game contexts for this action and shot type')
    return d

if __name__=='__main__': build('shots.sqlite')
