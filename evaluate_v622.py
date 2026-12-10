"""Frozen hierarchical 3PT candidate; read-only preseason evaluation."""
import argparse,json,sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score,log_loss

def predict(h,d):
    prior=float(h.SHOT_MADE.mean()); assert 0<prior<1
    d=d.copy().reset_index(drop=True)
    def smooth(keys,parent,k):
        a=h.groupby(keys,dropna=False).SHOT_MADE.agg(['sum','count']).reset_index()
        m=d[keys].merge(a,on=keys,how='left',validate='many_to_one',sort=False)
        n=m['count'].fillna(0).to_numpy(); s=m['sum'].fillna(0).to_numpy()
        return (s+k*parent)/(n+k)
    d['league']=prior
    d['zone']=smooth(['BASIC_ZONE'],prior,30)
    d['action']=smooth(['ACTION_TYPE'],prior,30)
    d['player']=smooth(['PLAYER_ID'],prior,30)
    d['flat']=smooth(['PLAYER_ID','ACTION_TYPE','BASIC_ZONE'],prior,30)
    az=smooth(['ACTION_TYPE','BASIC_ZONE'],(d.zone+d.action)/2,60)
    p=smooth(['PLAYER_ID'],prior,100)
    parent=np.clip(az+p-prior,.01,.99)
    pa=smooth(['PLAYER_ID','ACTION_TYPE'],parent,60)
    pz=smooth(['PLAYER_ID','BASIC_ZONE'],parent,60)
    d['hierarchical']=smooth(['PLAYER_ID','ACTION_TYPE','BASIC_ZONE'],(pa+pz)/2,30)
    return d

def score(d,col):
    y=d.SHOT_MADE.to_numpy(); p=d[col].to_numpy(); assert np.isfinite(p).all() and ((p>0)&(p<1)).all()
    return dict(shots=len(y),auc=float(roc_auc_score(y,p)) if len(set(y))==2 else None,brier=float(np.mean((y-p)**2)),log_loss=float(log_loss(y,p,labels=[0,1])),gap_pp=float(100*(p.mean()-y.mean())))

def main():
    a=argparse.ArgumentParser(); a.add_argument('--db',type=Path,default=Path('shots.sqlite')); a.add_argument('--input',type=Path,default=Path('v6212_evaluation')); a.add_argument('--output',type=Path,default=Path('v622_evaluation')); args=a.parse_args()
    if args.output.exists(): a.error('Output exists; choose another --output')
    cutoff=json.loads((args.input/'summary.json').read_text())['cutoff']; d=pd.read_csv(args.input/'predictions.csv'); d=d[d.value.eq(3)].copy(); assert d.eval_id.is_unique and d.SHOT_MADE.isin([0,1]).all() and pd.to_datetime(d.GAME_DATE).min()>=pd.Timestamp(cutoff)
    with sqlite3.connect(args.db.resolve().as_uri()+'?mode=ro',uri=True) as c:
        h=pd.read_sql_query('SELECT PLAYER_ID,ACTION_TYPE,BASIC_ZONE,SHOT_MADE FROM shots WHERE value=3 AND date(GAME_DATE)< ? AND SEASON_2=?',c,params=(cutoff,'2023-24'))
    assert len(h)>0 and h.SHOT_MADE.isin([0,1]).all()
    d=predict(h,d); k=d[d.status.eq('supported')]; methods=['league','zone','action','player','flat','hierarchical']; report={'cutoff':cutoff,'training_rows':len(h),'note':'Exploratory reused 2024-25 sample; observed shot zone, not deployed grid validation. Fixed heuristic strengths; no activation.','matched':{n:score(k,n) for n in methods+['original']},'all_attempts':{n:score(d,n) for n in methods}}
    args.output.mkdir(); d.to_csv(args.output/'predictions.csv',index=False); (args.output/'summary.json').write_text(json.dumps(report,indent=2,allow_nan=False)); print(json.dumps(report,indent=2,allow_nan=False)); print('PASS: candidate evaluated; no active models modified')
if __name__=='__main__': main()
