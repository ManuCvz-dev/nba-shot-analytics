import tempfile,sqlite3
from pathlib import Path
import pandas as pd
import numpy as np
from release_prediction import prepare
from evaluate_v622 import predict
with tempfile.TemporaryDirectory() as t:
    db=Path(t)/'shots.sqlite'
    h=pd.DataFrame({'PLAYER_ID':[1,1,2,2],'ACTION_TYPE':['Jump Shot']*4,'BASIC_ZONE':['Above the Break 3']*4,'SHOT_MADE':[1,0,0,1],'value':[3]*4,'GAME_DATE':['2024-01-01']*4,'SEASON_2':['2023-24']*4})
    future=h.iloc[:1].assign(GAME_DATE='2025-01-01',SEASON_2='2024-25',SHOT_MADE=1)
    with sqlite3.connect(db) as c: pd.concat([h,future]).to_sql('shots',c,index=False)
    fn,meta,_,cutoff=prepare(db,'2024-25',1,future)
    rows=[dict(PLAYER_ID='1',ACTION_TYPE='Jump Shot',BASIC_ZONE='Above the Break 3',value=3)]
    expected=predict(h,pd.DataFrame(rows).assign(PLAYER_ID=1)).hierarchical.to_numpy()
    np.testing.assert_allclose(fn(rows),expected)
    assert cutoff=='2025-01-02'
print('PASS: hierarchical release routing and preceding-season parity')
