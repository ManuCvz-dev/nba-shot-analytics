"""V6.9 experimental feature builder. Reads shots.sqlite; writes separate SQLite."""
import argparse, sqlite3
from pathlib import Path
import numpy as np
import pandas as pd

KEYS = {'league_type':['value'], 'league_zone':['value','BASIC_ZONE'], 'league_action':['value','ACTION_TYPE'], 'player_type':['PLAYER_ID','value'], 'player_zone':['PLAYER_ID','value','BASIC_ZONE'], 'player_action':['PLAYER_ID','value','ACTION_TYPE'], 'player_season':['PLAYER_ID','value','SEASON_2']}

def features(d):
    d=d.copy()
    d['GAME_DATE']=pd.to_datetime(d.GAME_DATE,errors='raise').dt.strftime('%Y-%m-%d')
    if d[list(set(sum(KEYS.values(),[])))+['GAME_DATE','SHOT_MADE']].isna().any().any(): raise ValueError('Missing required historical keys')
    if not d.SHOT_MADE.isin([0,1]).all(): raise ValueError('Invalid shot outcome')
    for name,keys in KEYS.items():
        group=keys+['GAME_DATE']
        daily=d.groupby(group,observed=True,sort=False).SHOT_MADE.agg(n='size',m='sum').reset_index().sort_values('GAME_DATE')
        for col in ['n','m']:
            daily[col]=daily.groupby(keys,observed=True,sort=False)[col].cumsum()-daily[col]
        daily=daily.rename(columns={'n':name+'_n','m':name+'_m'})
        d=d.merge(daily,on=group,how='left',validate='many_to_one',sort=False)
    prior=np.where(d.value.eq(3),.35,.50)
    for name,parent,k in [('league_type',None,100),('league_zone','league_type',100),('league_action','league_type',100),('player_type','league_type',100),('player_zone','league_zone',50),('player_action','league_action',50),('player_season','player_type',100)]:
        p=prior if parent is None else d[parent+'_rate']
        d[name+'_rate']=((d[name+'_m']+k*p)/(d[name+'_n']+k)).astype('float32')
        d[name+'_n']=d[name+'_n'].astype('int32')
        d.drop(columns=name+'_m',inplace=True)
    d['is_backcourt']=d.BASIC_ZONE.str.lower().eq('backcourt').astype('int8')
    return d

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',type=Path,default=Path(__file__).with_name('shots.sqlite')); p.add_argument('--output',type=Path,default=Path(__file__).with_name('historical_features_v69.sqlite')); a=p.parse_args()
    if a.output.exists() or a.db.resolve()==a.output.resolve(): raise SystemExit('Output must be a new file; existing files are never overwritten.')
    cols=['rowid AS shot_rowid','GAME_DATE','SEASON_2','PLAYER_ID','value','BASIC_ZONE','ACTION_TYPE','SHOT_MADE']
    with sqlite3.connect(a.db.resolve().as_uri()+'?mode=ro',uri=True) as c:
        d=pd.read_sql_query('SELECT '+','.join(cols)+' FROM shots WHERE value IN (2,3)',c)
    if d.empty: raise ValueError('No shots found')
    print(f'Building features for {len(d):,} shots...',flush=True)
    out=features(d)
    assert len(out)==len(d) and out.shot_rowid.is_unique
    keep=['shot_rowid','GAME_DATE','SEASON_2']+[c for c in out if c.endswith(('_n','_rate'))]+['is_backcourt']
    tmp=a.output.with_suffix('.building.sqlite')
    if tmp.exists(): raise SystemExit('Temporary output already exists; inspect before retrying')
    with sqlite3.connect(tmp) as c:
        out[keep].to_sql('historical_features',c,index=False); c.execute('CREATE UNIQUE INDEX shot_id ON historical_features(shot_rowid)')
    tmp.rename(a.output)
    print(out.groupby('SEASON_2').size().to_string()); print('Saved',a.output)
if __name__=='__main__': main()
