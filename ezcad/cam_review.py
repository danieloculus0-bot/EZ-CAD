"""Deterministic review metrics for the existing EZ CAM facing plan."""
import csv
import io
import math

def summarize(plan):
    dx, dy = plan.setup.offset_xy()
    moves = []
    feed_distance = rapid_distance = feed_minutes = 0.0
    previous = None
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["move", "mode", "g54_x_mm", "g54_y_mm", "z_mm", "feed_mm_min"])
    for index, move in enumerate(plan.moves, 1):
        row = {"mode": move.mode, "x": move.x + dx, "y": move.y + dy,
               "z": move.z, "feed": move.feed}
        moves.append(row)
        writer.writerow([index, move.mode, f"{row['x']:.6f}", f"{row['y']:.6f}",
                         f"{row['z']:.6f}", "" if move.feed is None else f"{move.feed:.6f}"])
        if previous is not None:
            length = math.dist((previous.x, previous.y, previous.z), (move.x, move.y, move.z))
            if move.mode == "feed":
                feed_distance += length
                feed_minutes += length / move.feed
            else:
                rapid_distance += length
        previous = move
    return {"moves": moves, "stock_xy_mm": [dx, dy, plan.setup.width_mm, plan.setup.height_mm],
            "feed_distance_mm": feed_distance, "rapid_distance_mm": rapid_distance,
            "feed_minutes": feed_minutes, "move_csv": output.getvalue(),
            "time_scope": "Programmed feed motion only; excludes initial positioning, rapid time, acceleration and machine overhead."}
