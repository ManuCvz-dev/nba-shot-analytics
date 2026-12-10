"""Local SQLite store; one atomic replacement per imported season."""
from pathlib import Path
import sqlite3
import argparse
import pandas as pd
from analytics import load_data, DEFAULT
DB = Path(__file__).with_name('shots.sqlite')

def ingest(path, db=DB):
    d=load_data(path)
    required=['SEASON_2','TEAM_NAME','QUARTER','PLAYER_ID','GAME_ID']
    if d.empty or d[required].isna().any().any(): raise ValueError('Empty dataset or missing season/team/period/player/game identifiers')
    if d.GAME_DATE.isna().any(): raise ValueError('Invalid game dates; expected MM-DD-YYYY')
    if not d.SEASON_2.astype(str).str.fullmatch(r'\d{4}-\d{2}').all(): raise ValueError('Expected season labels YYYY-YY')
    d['GAME_DATE']=d.GAME_DATE.dt.strftime('%Y-%m-%d')
    with sqlite3.connect(db) as c:
        d.to_sql('staging_shots',c,if_exists='replace',index=False)
        c.execute('BEGIN')
        c.execute('CREATE TABLE IF NOT EXISTS shots AS SELECT * FROM staging_shots WHERE 0')
        cols=[r[1] for r in c.execute('PRAGMA table_info(shots)')]
        if set(cols)!=set(d.columns): raise ValueError('Input schema differs from existing database')
        quoted=','.join('"'+x.replace('"','""')+'"' for x in cols)
        c.execute('DELETE FROM shots WHERE SEASON_2 IN (SELECT DISTINCT SEASON_2 FROM staging_shots)')
        c.execute(f'INSERT INTO shots ({quoted}) SELECT {quoted} FROM staging_shots')
        c.execute('DROP TABLE staging_shots')
        c.execute('CREATE INDEX IF NOT EXISTS season_player ON shots(SEASON_2,PLAYER_ID)')
        c.execute('CREATE INDEX IF NOT EXISTS season_period ON shots(SEASON_2,QUARTER,value)')
    return len(d)

def ensure(db=DB):
    if not Path(db).exists():
        ingest(DEFAULT,db)
    # Existing V5.x databases stored court coordinates at 10x scale.
    # Migrate once using the original source columns, retaining every shot row.
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE IF NOT EXISTS app_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        row=c.execute("SELECT value FROM app_metadata WHERE key='court_coordinate_version'").fetchone()
        if row is None or row[0] != 'season_aware_feet_v3':
            # Determine the scale once per season (not once per shot row).
            # The 2019-20 to 2021-22 source seasons are stored at one-tenth scale.
            season_scales=c.execute(
                "SELECT SEASON_2, MAX(ABS(CAST(LOC_X AS REAL))) FROM shots GROUP BY SEASON_2"
            ).fetchall()
            for season, max_abs_x in season_scales:
                scale=10.0 if max_abs_x is not None and max_abs_x <= 5.0 else 1.0
                c.execute(
                    "UPDATE shots SET x=CAST(LOC_X AS REAL)*?, "
                    "y=(CAST(LOC_Y AS REAL)-5.85)*? WHERE SEASON_2=?",
                    (scale,scale,season)
                )
            c.execute(
                "INSERT OR REPLACE INTO app_metadata(key,value) VALUES('court_coordinate_version','season_aware_feet_v3')"
            )
            c.commit()

def seasons(db=DB):
    ensure(db)
    with sqlite3.connect(db) as c: return [r[0] for r in c.execute('SELECT DISTINCT SEASON_2 FROM shots ORDER BY SEASON_2 DESC')]

def teams(db=DB):
    ensure(db)
    with sqlite3.connect(db) as c:
        return [r[0] for r in c.execute('SELECT DISTINCT TEAM_NAME FROM shots ORDER BY TEAM_NAME')]

def players_for_season(season,db=DB):
    """Player names who have shot attempts in the selected season."""
    ensure(db)
    with sqlite3.connect(db) as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT PLAYER_NAME FROM shots WHERE SEASON_2=? ORDER BY PLAYER_NAME",
            (str(season),)
        )]

def seasons_for_player(name,db=DB):
    """Available seasons for the selected player, newest first."""
    ensure(db)
    with sqlite3.connect(db) as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT SEASON_2 FROM shots WHERE PLAYER_NAME=? ORDER BY SEASON_2 DESC",
            (str(name),)
        )]

def season_data(season,db=DB):
    ensure(db)
    with sqlite3.connect(db) as c: d=pd.read_sql_query('SELECT * FROM shots WHERE SEASON_2=?',c,params=(season,),parse_dates=['GAME_DATE'])
    for col in ['SHOT_MADE','three_make']: d[col]=d[col].astype(bool)
    return d

def history(player_id,db=DB):
    ensure(db)
    with sqlite3.connect(db) as c:
        return pd.read_sql_query('''SELECT SEASON_2 AS Season, COUNT(*) AS FGA, SUM(SHOT_MADE) AS FGM, ROUND(100.0*SUM(SHOT_MADE)/COUNT(*),2) AS "FG%", ROUND(100.0*(SUM(SHOT_MADE)+0.5*SUM(three_make))/COUNT(*),2) AS "eFG%", ROUND(1.0*SUM(points)/COUNT(*),3) AS PPS FROM shots WHERE PLAYER_ID=? GROUP BY SEASON_2 ORDER BY SEASON_2''',c,params=(int(player_id),))

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('files',nargs='*',type=Path); args=p.parse_args()
    for f in args.files or [DEFAULT]: print(f,ingest(f),'shots imported')
    print('Available seasons:',seasons())
