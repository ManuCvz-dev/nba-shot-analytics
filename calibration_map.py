"""Opt-in two-point calibration, before context averaging."""
import json, hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import expit
from game_context import CONTEXT, marginal_predict as original
from test_v612_parity import candidate_frame

def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def transform(p,a,b):
    p=np.clip(p,1e-8,1-1e-8)
    return expit(a*np.log(p/(1-p))+b)

def marginal_predict(model,meta,rows,distribution,batch=16):
    if not rows or int(rows[0]['value'])!=2: return original(model,meta,rows,distribution,batch)
    root=Path(__file__).resolve().parent
    cfg=json.loads((root/'platt_v6193.json').read_text())
    for name,h in cfg['hashes'].items():
        if digest(root/'v610_candidates'/name)!=h: raise ValueError('Calibration model fingerprint mismatch')
    a,b=cfg['a'],cfg['b']
    if not np.isfinite([a,b]).all() or a<=0: raise ValueError('Invalid calibration coefficients')
    rows=pd.DataFrame(rows).drop(columns=CONTEXT,errors='ignore'); d=distribution[CONTEXT]; w=distribution.n.to_numpy(float); w/=w.sum(); out=[]
    for i in range(0,len(rows),batch):
        block=rows.iloc[i:i+batch].merge(d,how='cross')
        p=np.asarray(model.predict(candidate_frame(block,meta),num_iteration=meta['best_iteration'],num_threads=4)).reshape(-1,len(d))
        if not np.isfinite(p).all() or ((p<0)|(p>1)).any(): raise ValueError('Invalid probabilities')
        out.extend((transform(p,a,b)*w).sum(axis=1))
    return np.asarray(out)
