"""Smoke tests for V6.7 data-driven support mapping."""
import numpy as np
import pandas as pd
import predictive

rows = []
for _ in range(5):
    rows.append({"value": 2, "x": 0.0, "y": 4.0,
                 "ACTION_TYPE": "Putback Layup Shot",
                 "BASIC_ZONE": "Restricted Area", "ZONE_NAME": "Center"})
for _ in range(5):
    rows.append({"value": 2, "x": 0.0, "y": 12.0,
                 "ACTION_TYPE": "Jump Shot",
                 "BASIC_ZONE": "Mid-Range", "ZONE_NAME": "Center"})
for _ in range(5):
    rows.append({"value": 3, "x": 0.0, "y": 26.0,
                 "ACTION_TYPE": "Jump Shot",
                 "BASIC_ZONE": "Above the Break 3", "ZONE_NAME": "Center"})
context = pd.DataFrame(rows)


def fake_predict_rows(_booster, _metadata, model_rows):
    probs = []
    for row in model_rows:
        assert row["ACTION_TYPE"] in {"Putback Layup Shot", "Jump Shot"}
        if row["ACTION_TYPE"] == "Putback Layup Shot":
            assert int(row["value"]) == 2
            probs.append(0.62)
        else:
            probs.append(0.42 if int(row["value"]) == 2 else 0.36)
        if int(row["value"]) == 3:
            assert "SHOT_ANGLE" in row
            assert "IS_CORNER_3" in row
            assert "IS_ABOVE_BREAK_3" in row
            assert np.isclose(row["RADIAL_DISTANCE"], np.hypot(row["x"], row["y"]))
            corner = abs(row["x"]) >= 22 and row["y"] <= np.sqrt(23.75**2 - 22**2)
            expected = abs(row["x"]) - 22 if corner else np.hypot(row["x"], row["y"]) - 23.75
            assert np.isclose(row["DISTANCE_TO_THREE_POINT_LINE"], expected)
    return np.asarray(probs)


predictive.predict_rows = fake_predict_rows

fig, summary, hotspots = predictive.prediction_map_full_court(
    object(), {}, context, 201939, "Putback Layup Shot"
)
all_z = np.asarray([trace.z for trace in fig.data if hasattr(trace, "z")], dtype=float)
assert summary["two_point_grid_points"] > 0
assert summary["three_point_grid_points"] == 0
assert summary["three_point_mean"] is None
assert summary["action_attempts"] == {"2-point": 5, "3-point": 0}
assert np.isfinite(all_z).sum() == summary["grid_points"]
assert summary["support_coverage_pct"] < 100
assert summary["limited_support_grid_points"] > 0
assert np.isclose(summary["mean_probability"], 0.62)
assert len(hotspots) == 5
assert set(hotspots["Shot type"]) == {"2-point"}

fig2, summary2, jump_hotspots = predictive.prediction_map_full_court(
    object(), {}, context, 201939, "Jump Shot"
)
all_z2 = np.asarray([trace.z for trace in fig2.data if hasattr(trace, "z")], dtype=float)
assert summary2["two_point_grid_points"] > 0
assert summary2["three_point_grid_points"] > 0
assert summary2["action_attempts"] == {"2-point": 5, "3-point": 5}
assert np.isfinite(all_z2).sum() == summary2["grid_points"]
assert summary2["limited_support_grid_points"] == summary2["grid_points"]
assert set(jump_hotspots["Shot type"]).issubset({"2-point", "3-point"})

# With fewer than five local attempts, the location is not displayed at all.
small = context[context.ACTION_TYPE.eq("Putback Layup Shot")].head(4)
try:
    predictive.prediction_map_full_court(object(), {}, small, 201939, "Putback Layup Shot")
except ValueError as exc:
    assert "Insufficient historical support" in str(exc)
else:
    raise AssertionError("Expected no map when all locations have fewer than 5 attempts")

print("PASS: V6.8 action routing, local support masking, and low-sample suppression")
