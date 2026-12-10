"""Read-only integration gate: verify candidate feature and prediction parity on actual shots."""
from pathlib import Path
import sqlite3,json
import pandas as pd
import numpy as np
import lightgbm as lgb
from build_historical_features import features, KEYS
ROOT=Path(__file__).resolve().parent

def candidate_frame(rows, meta):
    missing=set(meta['features'])-set(rows.columns)
    if missing: raise ValueError(f'Missing features: {missing}')
    x=rows[meta['features']].copy()
    for k,c in meta['categories'].items():
        x[k]=pd.Categorical(x[k].astype(str),categories=c)
    return x

def main():
    with sqlite3.connect((ROOT/'shots.sqlite').as_uri()+'?mode=ro',uri=True) as c:
        c.execute('ATTACH DATABASE ? AS h',((ROOT/'historical_features_v69.sqlite').as_uri()+'?mode=ro',))
        for v in (2,3):
            meta=json.loads((ROOT/'v610_candidates'/f'candidate_{v}pt_metadata.json').read_text())
            model=lgb.Booster(model_file=str(ROOT/'v610_candidates'/f'candidate_{v}pt.txt'))
            assert model.feature_name()==meta['features']
            hist=[k for k in meta['features'] if k.endswith(('_n','_rate')) or k=='is_backcourt']
            base=[k for k in meta['features'] if k not in hist]
            cols=','.join('s."'+k+'"' for k in base)+','+','.join('f."'+k+'"' for k in hist)
            rows=pd.read_sql_query(f'SELECT {cols} FROM shots s JOIN h.historical_features f ON s.rowid=f.shot_rowid AND s.SEASON_2=f.SEASON_2 AND date(s.GAME_DATE)=f.GAME_DATE WHERE s.value=? AND s.SEASON_2=? ORDER BY s.rowid LIMIT 1000',c,params=(v,'2023-24'))
            assert len(rows)==1000
            assert not rows[hist].isna().any().any()
            x=candidate_frame(rows,meta)
            p=model.predict(x)
            q=np.concatenate([model.predict(candidate_frame(rows.iloc[i:i+100],meta)) for i in range(0,len(rows),100)])
            np.testing.assert_allclose(p,q,rtol=0,atol=1e-12)
            assert np.isfinite(p).all() and ((p>=0)&(p<=1)).all()
            print(f'PASS {v}PT: feature schema, historical join, categorical encoding, batch parity, probability bounds; n={len(p)}')
    print('No active models modified. Live map parity remains pending.')
if __name__=='__main__': main()
