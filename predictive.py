"""V6.7 dual-model shot-make prediction and full-court map utilities.

Loads a dedicated 2-point model and a dedicated 3-point model when the
V6.1 manifest activates them. If a candidate fails the validation gate,
the corresponding V6.0 model is retained as a safe fallback.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import lightgbm as lgb
import plotly.graph_objects as go
from scipy.spatial import cKDTree
from dashboard import court

ROOT = Path(__file__).resolve().parent
MODEL_PATH = ROOT / "shot_make_model.txt"
METADATA_PATH = ROOT / "shot_make_model_metadata.json"
DUAL_MANIFEST_PATH = ROOT / "shot_make_model_dual_manifest.json"


class DualShotPredictor:
    """Route each row to the 2PT or 3PT model according to its value field."""
    def __init__(self, models):
        self.models = models

    def predict(self, frame, num_threads=4):
        values = frame["value"].astype(float).to_numpy()
        result = np.empty(len(frame), dtype=float)
        for value, key in ((2, "2-point"), (3, "3-point")):
            mask = values == value
            if not mask.any():
                continue
            booster, metadata = self.models[key]
            model_frame = _model_frame(frame.loc[mask].to_dict("records"), metadata)
            result[mask] = booster.predict(model_frame, num_threads=num_threads)
        unsupported = ~np.isin(values, [2, 3])
        if unsupported.any():
            raise ValueError("Prediction rows must have value 2 or 3.")
        return result


def _read_model(model_path, metadata_path):
    model_path = Path(model_path)
    metadata_path = Path(metadata_path)
    if not model_path.exists() or not metadata_path.exists():
        raise FileNotFoundError(
            f"Missing model artifact: {model_path.name} or {metadata_path.name}. "
            "Keep the model files beside app.py."
        )
    booster = lgb.Booster(model_file=str(model_path))
    metadata = json.loads(metadata_path.read_text())
    return booster, metadata


def load_predictor(model_path=MODEL_PATH, metadata_path=METADATA_PATH):
    """Load manifest-selected V6.1/V6.2 dual models, preserving V6.0 fallbacks."""
    if DUAL_MANIFEST_PATH.exists():
        manifest = json.loads(DUAL_MANIFEST_PATH.read_text())
        version = str(manifest.get("model_version", ""))
        if version in {"6.1.0", "6.2.0"} and isinstance(manifest.get("models"), dict):
            loaded = {}
            details = {}
            for key in ("2-point", "3-point"):
                entry = manifest["models"].get(key)
                if not entry:
                    raise ValueError(f"Dual-model manifest is missing {key}.")
                loaded[key] = _read_model(
                    ROOT / entry["model_file"], ROOT / entry["metadata_file"]
                )
                status = str(entry.get("status", "unknown"))
                activated = status in {
                    "v6.1_candidate_activated", "v6.2_candidate_activated",
                    "v6.1_activated", "v6.2_activated"
                }
                details[key] = {
                    "status": status,
                    "metrics": entry.get("candidate_metrics") if activated
                               else entry.get("v6_0_baseline_metrics"),
                    "candidate_metrics": entry.get("candidate_metrics"),
                    "baseline_metrics": entry.get("v6_0_baseline_metrics"),
                    "model_file": entry["model_file"],
                    "metadata_file": entry["metadata_file"],
                }
            known_ids = set()
            for _, model_meta in loaded.values():
                known_ids.update(str(x) for x in model_meta.get("known_player_ids", []))
            return DualShotPredictor(loaded), {
                "model_version": version,
                "architecture": "dual shot-type models",
                "known_player_ids": sorted(known_ids),
                "models": details,
            }
    return _read_model(model_path, metadata_path)


def _model_frame(rows, metadata):
    frame = pd.DataFrame(rows, columns=metadata["features"])
    for col in metadata.get("categorical_features", []):
        categories = metadata["category_maps"][col]
        frame[col] = pd.Categorical(frame[col].astype(str), categories=categories)
    return frame


def predict_rows(booster, metadata, rows):
    """Predict probabilities, routing by shot type for V6.7."""
    if isinstance(booster, DualShotPredictor):
        frame = pd.DataFrame(rows)
        return booster.predict(frame, num_threads=4)
    model_frame = _model_frame(rows, metadata)
    return booster.predict(model_frame, num_threads=4)


def _add_three_point_features(rows):
    """Reproduce train_predictive_v62.py feature engineering exactly."""
    frame = pd.DataFrame(rows).copy()
    x = pd.to_numeric(frame["x"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    y = pd.to_numeric(frame["y"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    radial = np.hypot(x, y)
    corner_intersection_y = float(np.sqrt(23.75 ** 2 - 22.0 ** 2))
    corner = (np.abs(x) >= 22.0) & (y <= corner_intersection_y)

    # Keep the training formula exactly: atan2(abs(x), y), including negative y.
    frame["SHOT_ANGLE"] = np.degrees(np.arctan2(np.abs(x), y))
    frame["IS_CORNER_3"] = corner.astype(int)
    frame["IS_ABOVE_BREAK_3"] = (~corner).astype(int)
    frame["RADIAL_DISTANCE"] = radial
    frame["DISTANCE_TO_THREE_POINT_LINE"] = np.where(
        corner, np.abs(x) - 22.0, radial - 23.75
    )
    return frame.to_dict("records")

def _shot_type_grid_mask(xx, yy, shot_type):
    """Return legal NBA shot locations for a half-court grid.

    Coordinates use the project's court convention: the basket is (0, 0),
    the baseline is y=-5.25 ft, the three-point arc radius is 23.75 ft,
    and the corner three-point boundary is x=+/-22 ft.
    """
    abs_x = np.abs(xx)
    arc_radius = 23.75
    corner_line_x = 22.0
    corner_y = float(np.sqrt(arc_radius ** 2 - corner_line_x ** 2))

    # The three-point boundary has two pieces:
    # 1) the straight corner segment at |x| = 22 ft, from the baseline
    #    to the point where it meets the arc;
    # 2) the circular arc everywhere above that intersection.
    #
    # Important: do NOT restrict the circular-arc test to |x| < 22.
    # The arc continues beyond x=22 as it curves toward the sideline.
    # Restricting it to |x| < 22 leaves an illegal wedge unmasked beside
    # each corner, causing 3PT maps to omit valid locations and 2PT maps
    # to incorrectly color them as two-point locations.
    corner_three = (abs_x > corner_line_x) & (yy < corner_y)
    beyond_arc = (xx ** 2 + yy ** 2) > (arc_radius ** 2)
    is_three = corner_three | beyond_arc
    if shot_type == "3-point":
        return is_three
    if shot_type == "2-point":
        return ~is_three
    raise ValueError("shot_type must be '2-point' or '3-point'.")



# V6.7 support policy: predictions are displayed only where the selected
# player-season-action has enough nearby historical attempts. These thresholds
# affect display support, not the trained model or its probability output.
LOCAL_SUPPORT_RADIUS_FT = 6.0
MIN_LOCAL_ATTEMPTS = 5
STRONG_LOCAL_ATTEMPTS = 30


def _support_tier(counts):
    """Classify local evidence: strong, limited, or insufficient."""
    counts = np.asarray(counts, dtype=int)
    tiers = np.full(counts.shape, "insufficient", dtype=object)
    tiers[counts >= MIN_LOCAL_ATTEMPTS] = "limited"
    tiers[counts >= STRONG_LOCAL_ATTEMPTS] = "strong"
    return tiers


def prediction_map_full_court(
    booster, metadata, player_context, player_id, action_type, grid_step=2.0, row_predictor=None
):
    """Build a full-court map bounded by observed local support for this action.

    The selected player's shots are filtered to the exact action and shot value.
    A grid location is eligible only when at least MIN_LOCAL_ATTEMPTS matching
    attempts fall within LOCAL_SUPPORT_RADIUS_FT. This replaces fixed action
    radii with an empirical support boundary. The legal 2PT/3PT court split is
    still enforced geometrically. No shots from another action are borrowed.
    """
    required = {"value", "x", "y", "ACTION_TYPE", "BASIC_ZONE", "ZONE_NAME"}
    missing = required.difference(player_context.columns)
    if missing:
        raise ValueError(f"Player shot history is missing columns: {sorted(missing)}")
    if grid_step <= 0:
        raise ValueError("grid_step must be greater than zero.")

    context = player_context.dropna(subset=["x", "y"]).copy()
    finite = np.isfinite(context["x"].to_numpy(dtype=float)) & np.isfinite(
        context["y"].to_numpy(dtype=float)
    )
    context = context.loc[finite].copy()
    context["ACTION_TYPE"] = context["ACTION_TYPE"].astype(str)
    context = context[context["ACTION_TYPE"].eq(str(action_type))].copy()
    if context.empty:
        raise ValueError(
            f"No valid shot history exists for {action_type} for this player and season."
        )

    x_values = np.arange(-24.0, 24.01, grid_step)
    y_values = np.arange(-4.0, 41.01, grid_step)
    xx, yy = np.meshgrid(x_values, y_values)
    is_three = _shot_type_grid_mask(xx, yy, "3-point")
    legal_mask = np.ones_like(is_three, dtype=bool)  # Both shot types across one court.

    coords_all = np.column_stack([xx.ravel(), yy.ravel()])
    values_all = np.where(is_three.ravel(), 3, 2)
    legal_indices = np.flatnonzero(legal_mask.ravel())

    indexed_rows = []
    support_by_index = {}
    action_attempts = {}
    shot_types_used = []
    tier_by_index = {}

    for value, key in ((2, "2-point"), (3, "3-point")):
        indices = legal_indices[values_all[legal_indices] == value]
        if not len(indices):
            continue

        type_context = context[context["value"].astype(int).eq(value)].copy()
        type_context = type_context.dropna(subset=["BASIC_ZONE", "ZONE_NAME"])
        if type_context.empty:
            action_attempts[key] = 0
            continue

        shot_xy = type_context[["x", "y"]].to_numpy(dtype=float)
        tree = cKDTree(shot_xy)
        coords = coords_all[indices]
        nearby_lists = tree.query_ball_point(coords, r=LOCAL_SUPPORT_RADIUS_FT)
        nearby_counts = np.asarray([len(items) for items in nearby_lists], dtype=int)
        tiers = _support_tier(nearby_counts)
        supported = nearby_counts >= MIN_LOCAL_ATTEMPTS
        supported_indices = indices[supported]
        supported_coords = coords[supported]
        supported_counts = nearby_counts[supported]

        action_attempts[key] = int(len(type_context))
        if len(supported_indices) == 0:
            continue

        shot_types_used.append(key)
        # Use nearest observed categorical zone only for supported coordinates.
        _, nearest = tree.query(supported_coords, k=1)
        nearest_rows = type_context.iloc[nearest].reset_index(drop=True)
        rows = []
        for i, (x, y) in enumerate(supported_coords):
            rows.append({
                "x": float(x), "y": float(y),
                "SHOT_DISTANCE": int(round(np.sqrt(x ** 2 + y ** 2))),
                "value": value,
                "QUARTER": 1, "MINS_LEFT": 6, "SECS_LEFT": 0,
                "PLAYER_ID": str(int(player_id)),
                "ACTION_TYPE": str(action_type),
                "BASIC_ZONE": str(nearest_rows.iloc[i]["BASIC_ZONE"]),
                "ZONE_NAME": str(nearest_rows.iloc[i]["ZONE_NAME"]),
            })
            idx = int(supported_indices[i])
            support_by_index[idx] = int(supported_counts[i])
            tier_by_index[idx] = str(tiers[supported][i])

        if value == 3:
            rows = _add_three_point_features(rows)
        indexed_rows.extend(zip(supported_indices.tolist(), rows))

    if not indexed_rows:
        total_attempts = int(sum(action_attempts.values()))
        raise ValueError(
            f"Insufficient historical support for {action_type}. Found "
            f"{total_attempts:,} model-ready matching attempts, but no court "
            f"locations have at least {MIN_LOCAL_ATTEMPTS} matching attempts "
            f"within {LOCAL_SUPPORT_RADIUS_FT:.0f} ft. No predictions are shown."
        )

    indexed_rows.sort(key=lambda item: item[0])
    ordered_rows = [row for _, row in indexed_rows]
    probabilities = np.asarray(row_predictor(ordered_rows) if row_predictor is not None else predict_rows(booster, metadata, ordered_rows), dtype=float)
    if len(probabilities) != len(indexed_rows):
        raise ValueError("The prediction model returned an unexpected number of values.")

    matrix_flat = np.full(len(coords_all), np.nan, dtype=float)
    for (index, _), probability in zip(indexed_rows, probabilities):
        matrix_flat[index] = float(probability)
    matrix = matrix_flat.reshape(xx.shape)

    support_flat = np.full(len(coords_all), -1, dtype=int)
    tier_flat = np.full(len(coords_all), "insufficient", dtype=object)
    for index, count in support_by_index.items():
        support_flat[index] = count
        tier_flat[index] = tier_by_index[index]
    support_matrix = support_flat.reshape(xx.shape)
    tier_matrix = tier_flat.reshape(xx.shape)
    shot_type_grid = np.where(is_three, "3-point", "2-point")
    customdata = np.empty((*xx.shape, 3), dtype=object)
    customdata[:, :, 0] = shot_type_grid
    customdata[:, :, 1] = np.where(support_matrix >= 0, support_matrix, "")
    customdata[:, :, 2] = tier_matrix

    # Separate traces let the same probability colors communicate evidence
    # strength without changing the underlying predicted probabilities.
    tier_styles = [
        ("strong", 1.0, "Strong support (30+ nearby attempts)"),
        ("limited", 0.48, "Limited support (5–29 nearby attempts)"),
    ]
    fig = go.Figure()
    first_trace = True
    for tier_name, opacity, legend_name in tier_styles:
        tier_z = np.where(tier_matrix == tier_name, matrix, np.nan)
        if not np.isfinite(tier_z).any():
            continue
        fig.add_trace(go.Heatmap(
            x=x_values, y=y_values, z=tier_z, customdata=customdata,
            zmin=0.15, zmax=0.85,
            colorscale=[
                [0.0, "#E63333"], [0.35, "#F28C28"],
                [0.60, "#FACE33"], [1.0, "#26C759"]
            ],
            opacity=opacity,
            showscale=first_trace,
            colorbar=(dict(title="Make<br>probability", tickformat=".0%") if first_trace else None),
            name=legend_name,
            hovertemplate=(
                "Court location: (%{x:.0f}, %{y:.0f}) ft<br>"
                "Shot type: %{customdata[0]}<br>"
                "Predicted make probability: %{z:.1%}<br>"
                f"Matching {action_type} attempts within {LOCAL_SUPPORT_RADIUS_FT:.0f} ft: "
                "%{customdata[1]}<br>"
                "Local evidence: %{customdata[2]}<extra></extra>"
            ),
            connectgaps=False, hoverongaps=False, zsmooth=False
        ))
        first_trace = False

    court(fig)
    fig.update_layout(
        title=dict(
            text=f"{action_type} · empirical support area",
            x=0.02, xanchor="left"
        ),
        height=650, margin=dict(l=18, r=70, t=62, b=20),
        uirevision="v6-7-data-driven-support", dragmode=False,
        showlegend=False
    )

    predicted_indices = np.asarray([index for index, _ in indexed_rows], dtype=int)
    predicted_values = values_all[predicted_indices]
    predicted_coords = coords_all[predicted_indices]
    predicted_support = np.asarray(
        [support_by_index[int(index)] for index in predicted_indices], dtype=int
    )
    predicted_tiers = np.asarray(
        [tier_by_index[int(index)] for index in predicted_indices], dtype=object
    )
    flat = pd.DataFrame({
        "X (ft)": predicted_coords[:, 0], "Y (ft)": predicted_coords[:, 1],
        "Shot type": np.where(predicted_values == 3, "3-point", "2-point"),
        "Predicted make probability": probabilities,
        f"Matching attempts within {LOCAL_SUPPORT_RADIUS_FT:.0f} ft": predicted_support,
        "Evidence": predicted_tiers
    })
    top = flat.nlargest(5, "Predicted make probability").copy()
    top["Predicted make probability"] = (top["Predicted make probability"] * 100).round(1)

    if isinstance(booster, DualShotPredictor):
        known_ids = set(metadata.get("known_player_ids", []))
    else:
        known_ids = set(metadata.get(
            "known_player_ids", metadata.get("category_maps", {}).get("PLAYER_ID", [])
        ))
    known_ids = {str(x) for x in known_ids}
    two_mask = predicted_values == 2
    three_mask = predicted_values == 3
    total_legal = int(len(legal_indices))
    supported_count = int(len(predicted_indices))
    strong_count = int(np.sum(predicted_tiers == "strong"))
    limited_count = int(np.sum(predicted_tiers == "limited"))
    summary = {
        "mean_probability": float(np.mean(probabilities)),
        "max_probability": float(np.max(probabilities)),
        "grid_points": supported_count,
        "legal_grid_points": total_legal,
        "support_coverage_pct": float(supported_count / total_legal * 100) if total_legal else 0.0,
        "unsupported_grid_pct": float((total_legal - supported_count) / total_legal * 100) if total_legal else 0.0,
        "strong_support_grid_points": strong_count,
        "limited_support_grid_points": limited_count,
        "strong_support_pct": float(strong_count / supported_count * 100) if supported_count else 0.0,
        "limited_support_pct": float(limited_count / supported_count * 100) if supported_count else 0.0,
        "two_point_mean": float(np.mean(probabilities[two_mask])) if two_mask.any() else None,
        "three_point_mean": float(np.mean(probabilities[three_mask])) if three_mask.any() else None,
        "two_point_grid_points": int(two_mask.sum()),
        "three_point_grid_points": int(three_mask.sum()),
        "actions_used": {key: str(action_type) for key in shot_types_used},
        "action_type": str(action_type),
        "action_domain": "empirical support area",
        "action_attempts": action_attempts,
        "total_action_attempts": int(sum(action_attempts.values())),
        "support_radius_ft": LOCAL_SUPPORT_RADIUS_FT,
        "minimum_local_attempts": MIN_LOCAL_ATTEMPTS,
        "strong_local_attempts": STRONG_LOCAL_ATTEMPTS,
        "unknown_player": str(int(player_id)) not in known_ids
    }
    return fig, summary, top

def prediction_map(
    booster, metadata, player_context, player_id, action_type,
    shot_type="3-point", grid_step=2.0
):
    """Predict make probability only at legal locations for the selected shot type."""
    if shot_type not in ("2-point", "3-point"):
        raise ValueError("shot_type must be '2-point' or '3-point'.")

    value = 3 if shot_type == "3-point" else 2
    context = player_context[player_context["value"].eq(value)].copy()
    if context.empty:
        # The app normally warns when it must borrow action options from the
        # other shot type. Retain a safe spatial fallback for that rare case.
        context = player_context.copy()

    context = context.dropna(subset=["x", "y"]).copy()
    finite = np.isfinite(context["x"].to_numpy(dtype=float)) & np.isfinite(
        context["y"].to_numpy(dtype=float)
    )
    context = context.loc[finite].copy()
    if context.empty:
        raise ValueError(
            f"No valid {shot_type} shot coordinates are available for this player and season."
        )

    # Prefer spatial context from the selected action when available.
    if "ACTION_TYPE" in context.columns:
        action_context = context[context["ACTION_TYPE"].astype(str).eq(str(action_type))]
        if not action_context.empty:
            context = action_context

    x_values = np.arange(-24.0, 24.01, grid_step)
    y_values = np.arange(-4.0, 41.01, grid_step)
    xx, yy = np.meshgrid(x_values, y_values)
    legal_mask = _shot_type_grid_mask(xx, yy, shot_type)
    coords_all = np.column_stack([xx.ravel(), yy.ravel()])
    legal_flat = legal_mask.ravel()
    coords = coords_all[legal_flat]
    if len(coords) == 0:
        raise ValueError(f"The {shot_type} grid contains no legal court locations.")

    tree = cKDTree(context[["x", "y"]].to_numpy(dtype=float))
    _, nearest = tree.query(coords, k=1)
    nearest_rows = context.iloc[nearest].reset_index(drop=True)

    distances = np.rint(np.sqrt(coords[:, 0] ** 2 + coords[:, 1] ** 2)).astype(int)
    rows = []
    for i, (x, y) in enumerate(coords):
        rows.append({
            "x": float(x), "y": float(y),
            "SHOT_DISTANCE": int(distances[i]),
            "value": value,
            # Fixed baseline context keeps the prediction UI simple.
            "QUARTER": 1,
            "MINS_LEFT": 6,
            "SECS_LEFT": 0,
            "PLAYER_ID": str(int(player_id)),
            "ACTION_TYPE": str(action_type),
            "BASIC_ZONE": str(nearest_rows.iloc[i]["BASIC_ZONE"]),
            "ZONE_NAME": str(nearest_rows.iloc[i]["ZONE_NAME"]),
        })

    if value == 3:
        rows = _add_three_point_features(rows)

    probabilities = predict_rows(booster, metadata, rows)
    matrix = np.full(xx.shape, np.nan, dtype=float)
    matrix.ravel()[legal_flat] = probabilities

    fig = go.Figure(go.Heatmap(
        x=x_values, y=y_values, z=matrix,
        zmin=0.15, zmax=0.85,
        colorscale=[
            [0.0, "#E63333"], [0.35, "#F28C28"],
            [0.60, "#FACE33"], [1.0, "#26C759"]
        ],
        colorbar=dict(title="Make<br>probability", tickformat=".0%"),
        hovertemplate="Court location: (%{x:.0f}, %{y:.0f}) ft<br>"
                      "Predicted make probability: %{z:.1%}<extra></extra>",
        connectgaps=False,
        hoverongaps=False
    ))
    court(fig)
    fig.update_layout(
        title=dict(text=f"{shot_type} · {action_type}", x=0.02, xanchor="left"),
        height=650,
        margin=dict(l=18, r=70, t=62, b=20),
        uirevision=f"v6-3-prediction-court-{value}",
        dragmode=False
    )

    flat = pd.DataFrame({
        "X (ft)": coords[:, 0],
        "Y (ft)": coords[:, 1],
        "Predicted make probability": probabilities
    })
    top = flat.nlargest(5, "Predicted make probability").copy()
    top["Predicted make probability"] = (top["Predicted make probability"] * 100).round(1)

    if isinstance(booster, DualShotPredictor):
        known_ids = set(metadata.get("known_player_ids", []))
    else:
        known_ids = set(metadata.get("known_player_ids", metadata.get("category_maps", {}).get("PLAYER_ID", [])))
    summary = {
        "mean_probability": float(np.mean(probabilities)),
        "max_probability": float(np.max(probabilities)),
        "min_probability": float(np.min(probabilities)),
        "grid_points": int(len(probabilities)),
        "unknown_player": str(int(player_id)) not in known_ids
    }
    return fig, summary, top
