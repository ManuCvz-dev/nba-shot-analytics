from pathlib import Path
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle, Arc
from matplotlib.collections import PolyCollection
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.cm import ScalarMappable
from matplotlib.ticker import PercentFormatter

# Original NBA 3-Point Explorer palette
BACKGROUND = "#0F1B2D"
LINES = "#8FA3C0"
GREEN = "#26C759"
ORANGE = "#F28C28"
MADE = GREEN
MISSED = "#9FB0C8"
LOW_SAMPLE = "#52627A"
HEAT = LinearSegmentedColormap.from_list(
    "original_heat", ["#E63333", "#FACE33", GREEN]
)

DEFAULT = Path(__file__).with_name("NBA_2022_Shots.csv.zip")


def load_data(path=DEFAULT):
    d = pd.read_csv(path)
    expected = {"SHOT_TYPE", "SHOT_MADE", "LOC_X", "LOC_Y",
                "PLAYER_NAME", "PLAYER_ID", "BASIC_ZONE", "GAME_DATE"}
    missing = expected.difference(d.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")
    d = d[d.SHOT_TYPE.isin(["2PT Field Goal", "3PT Field Goal"])].copy()
    d["value"] = np.where(d.SHOT_TYPE.eq("3PT Field Goal"), 3, 2)
    d["points"] = d["value"] * d["SHOT_MADE"].astype(int)
    d["three_make"] = d.SHOT_MADE.astype(bool) & d["value"].eq(3)
    # Coordinate scale differs by season in the merged source data:
    # 2019-20 through 2021-22 are stored at one-tenth scale; other seasons
    # are already in court feet. Detect this per season from the source X range.
    if "SEASON_2" not in d.columns:
        raise ValueError("Dataset is missing SEASON_2, required for season-specific court coordinate normalization.")
    scale = d.groupby("SEASON_2")["LOC_X"].transform(
        lambda values: 10.0 if values.astype(float).abs().max() <= 5.0 else 1.0
    )
    d["x"] = d.LOC_X.astype(float) * scale
    d["y"] = (d.LOC_Y.astype(float) - 5.85) * scale
    d["GAME_DATE"] = pd.to_datetime(d["GAME_DATE"], format="%m-%d-%Y", errors="coerce")
    return d


def metrics(d):
    n = len(d)
    makes = int(d.SHOT_MADE.sum())
    points = int(d.points.sum())
    threes_made = int(d.three_make.sum())
    attempts_3 = int(d.value.eq(3).sum())
    return {
        "FGA": n, "FGM": makes,
        "FG%": 100 * makes / n if n else np.nan,
        "eFG%": 100 * (makes + 0.5 * threes_made) / n if n else np.nan,
        "PPS": points / n if n else np.nan,
        "Points": points, "3PA": attempts_3, "3PM": threes_made,
    }


def zones(d, league):
    def aggregate(frame):
        return frame.groupby("BASIC_ZONE").agg(
            FGA=("SHOT_MADE", "size"),
            FGM=("SHOT_MADE", "sum"),
            PPS=("points", "mean"),
        )
    player = aggregate(d)
    baseline = aggregate(league).rename(columns={
        "FGA": "League FGA", "FGM": "League FGM", "PPS": "League PPS"
    })
    result = player.join(baseline, how="left")
    result["FG%"] = 100 * result.FGM / result.FGA
    result["League FG%"] = 100 * result["League FGM"] / result["League FGA"]
    result["FG delta"] = result["FG%"] - result["League FG%"]
    result["PPS delta"] = result.PPS - result["League PPS"]
    result["Frequency %"] = 100 * result.FGA / len(d)
    return result


def rankings(d, min_attempts=100):
    grouped = d.groupby(["PLAYER_ID", "PLAYER_NAME"]).agg(
        FGA=("SHOT_MADE", "size"),
        FGM=("SHOT_MADE", "sum"),
        Points=("points", "sum"),
        ThreePM=("three_make", "sum"),
    )
    grouped["eFG%"] = 100 * (grouped.FGM + 0.5 * grouped.ThreePM) / grouped.FGA
    grouped["PPS"] = grouped.Points / grouped.FGA
    return grouped[grouped.FGA >= min_attempts].sort_values(
        ["eFG%", "FGA"], ascending=False
    )


def draw_court(ax):
    before = set(ax.get_children())
    ax.add_patch(Rectangle((-25, -5.25), 50, 47, fill=False, color=LINES, lw=1.2))
    ax.add_patch(Rectangle((-8, -5.25), 16, 19, fill=False, color=LINES, lw=1.0))
    ax.add_patch(Circle((0, 0), 0.75, fill=False, color=ORANGE, lw=2, zorder=5))
    ax.plot([-3, 3], [-1.25, -1.25], color=LINES, lw=1.2)
    ax.add_patch(Arc((0, 13.75), 12, 12, theta1=0, theta2=180, color=LINES))
    angle = np.degrees(np.arccos(22 / 23.75))
    y_end = np.sqrt(23.75**2 - 22**2)
    ax.add_patch(Arc((0, 0), 47.5, 47.5, theta1=angle, theta2=180-angle, color=LINES))
    for x in (-22, 22):
        ax.plot([x, x], [-5.25, y_end], color=LINES)
    ax.set(xlim=(-26, 26), ylim=(-6, 42), aspect="equal")
    ax.axis("off")
    for artist in set(ax.get_children()) - before:
        artist.set_zorder(6)


def _hexbin_stats(ax, frame, extent, gridsize):
    frame = frame[
        frame.x.between(extent[0], extent[1]) &
        frame.y.between(extent[2], extent[3])
    ]
    counts = ax.hexbin(
        frame.x, frame.y, gridsize=gridsize, extent=extent,
        mincnt=0, linewidths=0
    )
    points = ax.hexbin(
        frame.x, frame.y, C=frame.points, reduce_C_function=np.sum,
        gridsize=gridsize, extent=extent, mincnt=0, linewidths=0
    )
    if not np.allclose(counts.get_offsets(), points.get_offsets()):
        raise RuntimeError("Hexagon grids do not align.")
    n = np.asarray(counts.get_array(), dtype=float)
    p = np.asarray(points.get_array(), dtype=float)
    offsets = counts.get_offsets()
    makes = ax.hexbin(frame.x, frame.y, C=frame.SHOT_MADE.astype(int), reduce_C_function=np.sum, gridsize=gridsize, extent=extent, mincnt=0)
    assert np.allclose(offsets, makes.get_offsets())
    m = np.asarray(makes.get_array(), dtype=float)
    makes.remove()
    counts.remove()
    points.remove()
    return offsets, n, p, m


def add_interactive_hexmap(ax, player, league, min_player=3, min_league=15,
                           gridsize=30):
    """Draw a fixed hex grid; click a hexagon for detailed shot statistics."""
    extent = (-25, 25, -5.25, 41.75)
    offsets, n, points, made_counts = _hexbin_stats(ax, player, extent, gridsize)
    league_offsets, ln, league_points, league_makes = _hexbin_stats(ax, league, extent, gridsize)
    if not np.allclose(offsets, league_offsets):
        raise RuntimeError("Player and league hex grids do not align.")

    player_pps = np.divide(points, n, out=np.full_like(points, np.nan), where=n > 0)
    league_pps = np.divide(
        league_points, ln, out=np.full_like(league_points, np.nan), where=ln > 0
    )
    delta = player_pps - league_pps

    # Area is proportional to frequency, normalized to the player's busiest bin.
    # Use the exact underlying Matplotlib hexagon geometry in court units.
    template = ax.hexbin([], [], gridsize=gridsize, extent=extent, mincnt=0)
    base = template.get_paths()[0].vertices[:-1].copy()
    template.remove()
    active = np.flatnonzero((n >= min_player) & (ln >= min_league))
    peak = max(1, n.max())
    norm = Normalize(vmin=-0.5, vmax=0.5)
    vertices = [offsets[i] + base * (0.90 * np.sqrt(n[i] / peak)) for i in active]
    colors = [HEAT(norm(delta[i])) for i in active]
    collection = PolyCollection(vertices, facecolors=colors, edgecolors="#B5C4D5",
                                linewidths=0.45, picker=True, zorder=2)
    ax.add_collection(collection)
    collection.set_clip_path(Rectangle((-25, -5.25), 50, 47, transform=ax.transData))

    # The click annotation updates with the selected hexagon.
    annotation = ax.annotate(
        "", xy=(0, 0), xytext=(12, 12), textcoords="offset points",
        color="white", fontsize=10,
        bbox=dict(boxstyle="round,pad=0.55", fc=BACKGROUND, ec=ORANGE, alpha=0.97),
        arrowprops=dict(arrowstyle="->", color=ORANGE),
    )
    annotation.set_zorder(10)
    annotation.set_visible(False)

    def on_pick(event):
        if event.artist is not collection or not len(event.ind):
            return
        idx = int(active[int(event.ind[0])])
        if idx >= len(n):
            return
        attempts = int(n[idx])
        league_attempts = int(ln[idx])
        makes = int(made_counts[idx])
        misses = attempts - makes
        pps = player_pps[idx]
        league_rate = league_pps[idx]
        x, y = offsets[idx]
        if attempts == 0:
            detail = "No player attempts in this cell."
        else:
            detail = (f"Attempts: {attempts:,}\nMakes / misses: {makes:,} / {misses:,}\n"
                      f"FG%: {100*makes/attempts:.1f}%\nPoints per shot: {pps:.2f}\n")
            if league_attempts:
                detail += (f"League attempts: {league_attempts:,}\n"
                           f"League FG%: {100*league_makes[idx]/league_attempts:.1f}%\n"
                           f"League PPS: {league_rate:.2f}")
            else:
                detail += "No league baseline"
            if attempts < min_player or league_attempts < min_league:
                detail += "\nInsufficient sample"
        annotation.xy = (x, y)
        annotation.set_text(detail)
        annotation.set_visible(True)
        ax.figure.canvas.draw_idle()

    ax.figure.canvas.mpl_connect("pick_event", on_pick)

    # Legend explains the color semantics and missing/sparse areas.
    ax.scatter([], [], marker="h", s=20, color=LINES, label="Lower frequency")
    ax.scatter([], [], marker="h", s=90, color=LINES, label="Higher frequency")
    ax.legend(loc="upper left", facecolor=BACKGROUND, edgecolor=LINES,
              labelcolor="white", fontsize=9, framealpha=0.95)
    sm = ScalarMappable(norm=norm, cmap=HEAT)
    sm.set_array([])
    cb = ax.figure.colorbar(sm, ax=ax, shrink=0.62, pad=0.02)
    cb.set_label("Player PPS minus league PPS", color="white", fontsize=10)
    cb.ax.tick_params(colors=LINES, labelsize=9)
    cb.outline.set_edgecolor(LINES)
    ax.set_title("Location-adjusted efficiency · click a hexagon", color="white", fontsize=12)
    return collection


def chart(player, league, name, min_player=3, min_league=15, gridsize=30):
    with plt.style.context("dark_background"):
        fig, axes = plt.subplots(2, 2, figsize=(15, 11))
    fig.subplots_adjust(left=0.075, right=0.94, top=0.88, bottom=0.08, wspace=0.22, hspace=0.25)
    fig.set_facecolor(BACKGROUND)
    axes = axes.ravel()
    for a in axes:
        a.set_facecolor(BACKGROUND)
        a.tick_params(colors=LINES, labelsize=10)
        for spine in a.spines.values():
            spine.set_color(LINES)

    # 1. Shot locations: made and missed shots.
    draw_court(axes[0])
    for made, color, marker in ((False, MISSED, "x"), (True, MADE, "o")):
        subset = player[player.SHOT_MADE.eq(made)]
        axes[0].scatter(
            subset.x, subset.y, c=color, marker=marker, s=12,
            alpha=0.65, label="Made" if made else "Missed"
        )
    axes[0].legend(loc="upper right", facecolor=BACKGROUND,
                   labelcolor="white", edgecolor=LINES, fontsize=10)
    axes[0].set_title("Shot locations", color="white", fontsize=14, pad=10)

    # 2. Interactive hexagonal map with sparse and empty bins hidden.
    draw_court(axes[1])
    add_interactive_hexmap(
        axes[1], player, league, min_player=min_player,
        min_league=min_league, gridsize=gridsize
    )

    # 3. Shot selection by court zone.
    z = zones(player, league).sort_values("Frequency %")
    axes[2].barh(z.index, z["Frequency %"], color=ORANGE, edgecolor=BACKGROUND)
    axes[2].set_xlabel("% of all field-goal attempts", color="white", fontsize=12, labelpad=8)
    axes[2].set_title("Shot selection by court zone", color="white", fontsize=14, pad=10)
    axes[2].grid(axis="x", alpha=0.18, color=LINES)
    axes[2].tick_params(axis="y", labelsize=9)
    axes[2].xaxis.set_major_formatter(PercentFormatter(xmax=100))

    # 4. Donut chart: broad 2PT vs 3PT attempt mix.
    counts = [
        int(player.value.eq(2).sum()),
        int(player.value.eq(3).sum()),
    ]
    labels = ["2-point attempts", "3-point attempts"]
    total = sum(counts)
    wedges, texts, autotexts = axes[3].pie(
        counts, labels=labels, colors=(LINES, ORANGE),
        startangle=90, counterclock=False,
        autopct=lambda pct: f"{pct:.1f}%" if pct > 0 else "",
        pctdistance=0.75, labeldistance=1.08,
        wedgeprops=dict(width=0.40, edgecolor=BACKGROUND, linewidth=2),
        textprops=dict(color="white", fontsize=11),
    )
    for t in autotexts:
        t.set_color("white")
        t.set_fontweight("bold")
    axes[3].text(
        0, 0, f"{total:,}\nFGA", ha="center", va="center",
        color="white", fontsize=17, fontweight="bold"
    )
    axes[3].set_title("2PT vs 3PT shot mix", color="white", fontsize=14, pad=10)

    m = metrics(player)
    fig.suptitle(
        f"{name} | {m['FGA']:,} attempts | {m['eFG%']:.1f}% eFG | "
        f"{m['PPS']:.2f} PPS",
        color="white", fontsize=16, y=0.965
    )
    fig.text(0.5, 0.925, "Click a hexagon for shot details  |  Size = attempts  |  Blank = no attempts or insufficient sample",
             ha="center", va="center", color=LINES, fontsize=11)
    return fig


def main():
    parser = argparse.ArgumentParser(description="NBA Shot Analytics Explorer V2.6")
    parser.add_argument("--data", default=str(DEFAULT))
    parser.add_argument("--player", default="Stephen Curry")
    parser.add_argument("--output", default="shot_analysis_v2_6.png")
    parser.add_argument("--min-player-attempts", type=int, default=3)
    parser.add_argument("--min-league-attempts", type=int, default=15)
    parser.add_argument("--gridsize", type=int, default=30)
    args = parser.parse_args()

    if args.min_player_attempts < 1 or args.min_league_attempts < 1:
        parser.error("Attempt thresholds must be at least 1.")
    if args.gridsize < 4:
        parser.error("Grid size must be at least 4.")

    data = load_data(args.data)
    player = data[data.PLAYER_NAME.str.casefold().eq(args.player.casefold())]
    if player.empty:
        parser.error(f"Player not found: {args.player}")

    print(pd.DataFrame(
        [metrics(player), metrics(data)], index=[args.player, "League"]
    ).round(2))
    print("\\nShot zones:")
    print(zones(player, data).round(2).to_string())
    print("\\nTop 10 eFG% rankings (minimum 100 FGA):")
    print(rankings(data).head(10).round(2).to_string())

    fig = chart(
        player, data, args.player,
        min_player=args.min_player_attempts,
        min_league=args.min_league_attempts,
        gridsize=args.gridsize,
    )
    fig.savefig(args.output, dpi=160, facecolor=BACKGROUND)
    print(f"\\nSaved preview to {args.output}")
    print("Interactive hexagon selection works when the figure is opened in a GUI window.")
    plt.show()


if __name__ == "__main__":
    main()
