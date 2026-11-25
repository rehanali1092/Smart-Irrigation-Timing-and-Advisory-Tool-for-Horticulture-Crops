import argparse
from pathlib import Path
from xml.sax.saxutils import escape

from app.ml.predictor import ARTIFACTS, compare


def plot(result, path):
    series = {"actual": "#202b25", "baseline": "#a86736", "calibrated": "#17715a", "ml": "#315e9b"}
    points = result["points"]
    minimum = min(value for row in points for key, value in row.items() if key != "day")
    maximum = max(value for row in points for key, value in row.items() if key != "day")
    lines = []
    legend = []
    for index, (name, color) in enumerate(series.items()):
        if name not in points[0]:
            continue
        coordinates = " ".join(
            f"{60 + step * 880 / (len(points) - 1):.1f},{330 - (row[name] - minimum) * 260 / (maximum - minimum):.1f}"
            for step, row in enumerate(points)
        )
        lines.append(f'<polyline points="{coordinates}" fill="none" stroke="{color}" stroke-width="2.5"/>')
        legend.append(f'<text x="{60 + index * 195}" y="390" fill="{color}">{escape(name.capitalize())}</text>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 420" font-family="sans-serif">'
        '<rect width="100%" height="100%" fill="white"/>'
        '<text x="60" y="35" font-size="22">DEMO DATA · Held-out next-day soil moisture</text>'
        '<path d="M60 70V330H940" fill="none" stroke="#999"/>'
        f'<text x="12" y="76">{maximum:.1%}</text><text x="12" y="334">{minimum:.1%}</text>'
        f'<text x="60" y="355">Day {points[0]["day"]}</text>'
        f'<text x="880" y="355">Day {points[-1]["day"]}</text>'
        f'{"".join(lines)}{"".join(legend)}</svg>', encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate against a chronological DEMO DATA holdout.")
    parser.add_argument("--crop", default="citrus")
    parser.add_argument("--age", default="mature")
    parser.add_argument("--soil", default="loam")
    parser.add_argument("--plot", type=Path, default=ARTIFACTS / "comparison.svg")
    args = parser.parse_args()
    result = compare(args.crop, args.age, args.soil)
    print(f'DEMO DATA: {result["train_days"]} training days, {result["test_days"]} held-out days')
    for name, error in result["rmse"].items():
        print(f"{name:12} RMSE {100 * error:.3f} percentage points")
    if "ml" not in result["rmse"]:
        print("Ridge artifact unavailable. Run ml/train.py to include lightweight ML.")
    plot(result, args.plot)
    print(f"Plot: {args.plot}")
