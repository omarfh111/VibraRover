"""Verify a complete Webots navigation run from the controller CSV files."""
import argparse
import csv
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def main(directory, expect_retry=False, expect_hole=False, expect_combined=False, compact=False, blocked=False):
    events = read(directory / "events.csv")
    rough = read(directory / "rugosites.csv")
    samples = read(directory / "imu_synthetic.csv")
    if compact:
        summary = (directory / "clearance_test.txt").read_text()
        assert "result=True" in summary and "collision=False" in summary and "false_holes=0" in summary
        finish = events[-1]
        assert finish["phase"] == ("bloque" if blocked else "arrivee")
        assert abs(float(samples[-1]["wheel_speed_mps"])) < 0.01
        if not blocked:
            hazards = [row for i,row in enumerate(events) if row["phase"]=="decale"
                       and (i==0 or events[i-1]["phase"]!="decale")]
            assert [row["danger_contourne"] for row in hazards] == ["OBSTACLE", "TROU"]
            assert float(finish["x_webots_m"]) > 2.64
            assert abs(float(finish["y_webots_m"])) < .10
            print(f"{finish['mode']}: mapped block and round hole safely cleared at {finish['t_s']} s.")
        else:
            assert float(finish["gauche_rad_s"]) == float(finish["droite_rad_s"]) == 0.0
            print(f"{finish['mode']}: correctly stopped at {finish['etat']}.")
        return
    if expect_combined:
        transitions = [row for idx, row in enumerate(events)
                       if idx == 0 or row["phase"] != events[idx - 1]["phase"]]
        turns = [row for row in transitions if row["phase"] == "decale"]
        passes = [row for row in transitions if row["phase"] == "retour"]
        resumes = [row for row in transitions if row["phase"] == "reprise"]
        assert [row["classe_danger"] for row in turns] == ["OBSTACLE", "TROU"]
        assert [row["danger_contourne"] for row in passes] == ["OBSTACLE", "TROU"]
        assert len(resumes) == 2
        assert float(turns[1]["x_webots_m"]) - float(turns[0]["x_webots_m"]) > 2.3
        assert 0.18 <= float(turns[0]["avant_m"]) <= 0.222
        assert float(turns[1]["avant_m"]) > 0.50 and float(turns[1]["sol_avant_m"]) >= 0.13
        assert float(turns[1]["x_webots_m"]) < 1.45
        offsets = [abs(float(row["y_webots_m"])) for row in passes]
        assert all(offset > 0.52 for offset in offsets)
        assert any(row["phase"] == "suivi" and float(resumes[0]["t_s"]) < float(row["t_s"])
                   < float(turns[1]["t_s"]) for row in transitions)
        finish = events[-1]
        assert finish["phase"] == "arrivee" and float(finish["x_webots_m"]) > 2.60
        assert abs(float(finish["y_webots_m"])) < 0.14
        assert abs(float(samples[-1]["wheel_speed_mps"])) < 0.01
        print(f"{finish['mode']}: block then hole, lateral offsets {offsets[0]:.3f} m and "
              f"{offsets[1]:.3f} m, completed at {finish['t_s']} s.")
        return
    normal = next(row for row in events if row["etat"] == "VITESSE NORMALE")
    reduced = next(row for row in events if row["etat"] == "VITESSE REDUITE" and row["led"] == "1")
    pivot = next(row for row in events if row["phase"] == "decale")
    passed = next(row for row in events if row["phase"] == "retour")
    resumed = next(row for row in events if row["phase"] == "reprise")
    finish = events[-1]
    sequence = [normal, reduced, pivot, passed, resumed, finish]
    times = [float(row["t_s"]) for row in sequence]
    assert all(a < b for a, b in zip(times, times[1:]))
    assert float(normal["gauche_rad_s"]) > float(reduced["gauche_rad_s"]) > 0
    assert float(pivot["gauche_rad_s"]) * float(pivot["droite_rad_s"]) < 0
    if expect_hole:
        assert pivot["classe_danger"] == "TROU" and float(pivot["sol_avant_m"]) >= 0.13
        assert float(pivot["avant_m"]) > 0.5
        assert float(pivot["x_webots_m"]) < 1.45
        assert any(row["etat"] == "DEPASSEMENT TROU" for row in events)
    else:
        assert pivot["classe_danger"] == "OBSTACLE"
        assert 0.18 <= float(pivot["avant_m"]) <= 0.222
    assert 1.85 <= float(passed["x_webots_m"]) and abs(float(passed["y_webots_m"])) > 0.52
    assert finish["phase"] == "arrivee" and float(finish["x_webots_m"]) > 2.60
    assert abs(float(finish["y_webots_m"])) < 0.14
    assert len(rough) >= 2
    assert abs(float(samples[-1]["wheel_speed_mps"])) < 0.01
    assert all(int(b["t_ms"]) - int(a["t_ms"]) == 10 for a, b in zip(samples, samples[1:]))
    if expect_retry:
        assert any(row["phase"] == "retente" for row in events)
        assert pivot["cote"] == "1" and passed["cote"] == "-1"
    print(f"{finish['mode']}: {pivot['classe_danger']} detour {'with alternate-side retry' if expect_retry else 'without retry'}, "
          f"rejoined the track, finished in {finish['t_s']} s.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("directory", type=Path)
    cli.add_argument("--retry", action="store_true")
    cli.add_argument("--hole", action="store_true")
    cli.add_argument("--combined", action="store_true")
    cli.add_argument("--compact", action="store_true", help="Verify the compact round-hole course")
    cli.add_argument("--blocked", action="store_true", help="This fixture has no safe route")
    args = cli.parse_args()
    main(args.directory, args.retry, args.hole, args.combined, args.compact, args.blocked)
