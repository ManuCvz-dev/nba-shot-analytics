"""Cross-season player analytics backed by the NBA shot-level SQLite database."""
import sqlite3
import pandas as pd
from database import DB

def player_seasons(player_id, db=DB):
    with sqlite3.connect(db) as con:
        return pd.read_sql_query(
            """SELECT SEASON_2 AS Season, COUNT(*) AS FGA,
                      SUM(CASE WHEN SHOT_MADE THEN 1 ELSE 0 END) AS FGM,
                      ROUND(100.0*SUM(CASE WHEN SHOT_MADE THEN 1 ELSE 0 END)/COUNT(*),2) AS FG_pct,
                      ROUND(100.0*(SUM(CASE WHEN SHOT_MADE THEN 1 ELSE 0 END)
                          +0.5*SUM(CASE WHEN three_make THEN 1 ELSE 0 END))/COUNT(*),2) AS eFG_pct,
                      ROUND(1.0*SUM(points)/COUNT(*),3) AS PPS,
                      SUM(CASE WHEN value=3 THEN 1 ELSE 0 END) AS ThreePA,
                      ROUND(100.0*SUM(CASE WHEN three_make THEN 1 ELSE 0 END)/
                          NULLIF(SUM(CASE WHEN value=3 THEN 1 ELSE 0 END),0),2) AS ThreeP_pct
               FROM shots WHERE PLAYER_ID=?
               GROUP BY SEASON_2 ORDER BY SEASON_2""",
            con, params=(int(player_id),)
        )

def compare_player_seasons(player_id, season_a, season_b, db=DB):
    h = player_seasons(player_id, db)
    a = h[h.Season.eq(season_a)]
    b = h[h.Season.eq(season_b)]
    if a.empty or b.empty:
        return pd.DataFrame()
    return pd.DataFrame([
        {"Metric":"Shot attempts", "Season A":int(a.FGA.iloc[0]), "Season B":int(b.FGA.iloc[0])},
        {"Metric":"Field goal %", "Season A":float(a.FG_pct.iloc[0]), "Season B":float(b.FG_pct.iloc[0])},
        {"Metric":"Effective FG %", "Season A":float(a.eFG_pct.iloc[0]), "Season B":float(b.eFG_pct.iloc[0])},
        {"Metric":"Points per shot", "Season A":float(a.PPS.iloc[0]), "Season B":float(b.PPS.iloc[0])},
        {"Metric":"3PT %", "Season A":None if pd.isna(a.ThreeP_pct.iloc[0]) else float(a.ThreeP_pct.iloc[0]),
         "Season B":None if pd.isna(b.ThreeP_pct.iloc[0]) else float(b.ThreeP_pct.iloc[0])},
    ])
