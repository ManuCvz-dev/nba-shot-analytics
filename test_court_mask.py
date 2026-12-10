"""Geometry regression tests for the V6.4 two-/three-point court mask.

Run from the project folder:
    python3 test_court_mask.py

Requires the project's normal Python dependencies because it imports predictive.py.
"""
import numpy as np
from predictive import _shot_type_grid_mask

# Each point is (x, y), in feet relative to the basket.
cases = [
    # Inside the arc: two points.
    ((0.0, 0.0), "2-point"),
    ((0.0, 10.0), "2-point"),
    ((20.0, 10.0), "2-point"),
    ((21.0, 10.0), "2-point"),
    # Above the arc: three points.
    ((0.0, 24.0), "3-point"),
    ((20.0, 15.0), "3-point"),
    ((22.0, 9.0), "3-point"),
    # Corner three: outside the straight corner line.
    ((23.0, 0.0), "3-point"),
    ((24.0, 8.0), "3-point"),
    # Crucial regression: the arc continues beyond |x| = 22.
    # These were previously misclassified as 2PT / left uncolored.
    ((24.0, 10.0), "3-point"),
    ((23.0, 15.0), "3-point"),
    ((-24.0, 10.0), "3-point"),
    ((-23.0, 15.0), "3-point"),
    # The straight corner-line boundary itself is treated as 2PT.
    ((22.0, 8.0), "2-point"),
]

for (x, y), expected in cases:
    xx = np.asarray([[x]], dtype=float)
    yy = np.asarray([[y]], dtype=float)
    is_three = bool(_shot_type_grid_mask(xx, yy, "3-point")[0, 0])
    is_two = bool(_shot_type_grid_mask(xx, yy, "2-point")[0, 0])
    actual = "3-point" if is_three else "2-point"
    assert is_two != is_three, f"Point {(x, y)} was not uniquely classified"
    assert actual == expected, (
        f"Point {(x, y)}: expected {expected}, got {actual}"
    )

print(f"PASS: {len(cases)} court-boundary cases")
