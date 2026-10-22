"""First OpenCV experiment: locate the waist of a bowtie-shaped chip feature.

Designed for the supplied 954x696 example. The search bands are intentionally
fixed so the line/edge detection steps are easy to learn; adjust the four
search ranges when using another camera framing.

Usage: python detect_bowtie.py IMG_7890.png
"""

import argparse
from pathlib import Path

import cv2
import numpy as np


def edge_points(gradient, rows, x_min, x_max, edge_type):
    """Find one strong left/right edge on each selected row."""
    points = []
    for y in rows:
        row = gradient[y, x_min:x_max]
        if edge_type == "falling":       # bright on left -> dark on right
            x = x_min + int(np.argmin(row))
        else:                            # dark on left -> bright on right
            x = x_min + int(np.argmax(row))
        points.append((x, y))
    return np.asarray(points, dtype=np.float32)


def fit_x_as_function_of_y(points):
    """Fit the straight line x = slope*y + intercept."""
    slope, intercept = np.polyfit(points[:, 1], points[:, 0], 1)
    return float(slope), float(intercept)


def intersection(upper_line, lower_line):
    """Find where two lines x = m*y + b meet."""
    m1, b1 = upper_line
    m2, b2 = lower_line
    if abs(m1 - m2) < 1e-6:
        raise ValueError("Fitted lines are nearly parallel")
    y = (b2 - b1) / (m1 - m2)
    x = m1 * y + b1
    return np.array((x, y))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, default=Path("bowtie_detected.png"))
    args = parser.parse_args()

    image = cv2.imread(str(args.image))
    if image is None:
        raise FileNotFoundError(f"Cannot open {args.image}")

    h, w = image.shape[:2]
    if (w, h) != (954, 696):
        raise ValueError("This initial example uses the 954x696 sample image. "
                         "Adjust the search windows before using another resolution.")

    # 1. Blur noisy image so the major shape boundaries stand out.
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    smooth = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), sigmaX=12)

    # 2. Horizontal derivative: negative = bright->dark, positive = dark->bright.
    grad_x = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3)

    # 3. Measure edges away from the middle where the optional circle appears.
    # These search windows were chosen by looking at the supplied example.
    upper_rows = range(240, 441, 5)
    lower_rows = range(600, 671, 5)
    left_range = (310, 505)
    right_range = (525, 800)

    edges = {
        "upper_left": edge_points(grad_x, upper_rows, *left_range, "falling"),
        "upper_right": edge_points(grad_x, upper_rows, *right_range, "rising"),
        "lower_left": edge_points(grad_x, lower_rows, *left_range, "falling"),
        "lower_right": edge_points(grad_x, lower_rows, *right_range, "rising"),
    }

    # 4. Fit four straight boundaries. The two upper boundaries form a V,
    # and the two lower boundaries form an inverted V. Their apex midpoint
    # defines the bowtie waist without needing a central circle.
    lines = {name: fit_x_as_function_of_y(pts) for name, pts in edges.items()}
    upper_apex = intersection(lines["upper_left"], lines["upper_right"])
    lower_apex = intersection(lines["lower_left"], lines["lower_right"])
    center = (upper_apex + lower_apex) / 2

    # 5. Draw the result on the image.
    annotated = image.copy()
    for name, pts in edges.items():
        color = (40, 225, 65) if name.startswith("upper") else (0, 195, 255)
        m, b = lines[name]
        y0 = 195 if name.startswith("upper") else round(lower_apex[1])
        y1 = round(upper_apex[1]) if name.startswith("upper") else 695
        cv2.line(annotated, (round(m * y0 + b), y0),
                 (round(m * y1 + b), y1), color, 2, cv2.LINE_AA)
        for x, y in pts[::3]:
            cv2.circle(annotated, (int(x), int(y)), 2, color, -1)

    cv2.circle(annotated, tuple(np.rint(upper_apex).astype(int)), 5,
               (40, 225, 65), -1, cv2.LINE_AA)
    cv2.circle(annotated, tuple(np.rint(lower_apex).astype(int)), 5,
               (0, 195, 255), -1, cv2.LINE_AA)
    cx, cy = (int(round(v)) for v in center)
    cv2.drawMarker(annotated, (cx, cy), (0, 0, 255),
                   cv2.MARKER_CROSS, 32, 3, cv2.LINE_AA)
    cv2.rectangle(annotated, (45, 28), (345, 69), (22, 22, 22), -1)
    cv2.putText(annotated, f"Waist center: ({cx}, {cy}) px", (58, 56),
                cv2.FONT_HERSHEY_SIMPLEX, 0.68, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.imwrite(str(args.output), annotated)

    print(f"Upper V apex: {upper_apex.round(1)}")
    print(f"Lower V apex: {lower_apex.round(1)}")
    print(f"Bowtie waist center: ({cx}, {cy}) px")
    print(f"Annotated image saved to: {args.output}")


if __name__ == "__main__":
    main()
