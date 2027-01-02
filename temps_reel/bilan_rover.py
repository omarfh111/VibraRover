"""Résumer un journal du rover par image analysée, sans publier le flux."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median, quantiles


def summarize(rows):
    durations = {}
    decisions = set()
    last_ms = armed = errors = 0
    for row in rows:
        last_ms = int(row["t_ms"])
        armed += row["armement"] == "True"
        errors += bool(row["erreur_camera"])
        if not row["frame"] or not row["traitement_ms"]:
            continue
        # Plusieurs rafraîchissements du tableau de bord peuvent réutiliser une image.
        key = row["generation"], row["frame"]
        durations[key] = float(row["traitement_ms"])
        if row["fusion"] in {"AVANCER", "RALENTIR", "VERIFIER"}:
            decisions.add(key)
    if len(durations) < 2:
        raise ValueError("Deux images analysées au minimum sont nécessaires.")
    return dict(duree_ms=last_ms, images=len(durations), images_avec_fusion=len(decisions),
                traitement_median_ms=median(durations.values()),
                traitement_p95_ms=round(quantiles(durations.values(), n=100, method="inclusive")[94], 1),
                lignes_armees=armed, lignes_erreur_camera=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", nargs="?", type=Path,
                        default=Path(__file__).parent / "logs" / "rover.csv")
    with parser.parse_args().journal.open(encoding="utf-8-sig", newline="") as stream:
        print(json.dumps(summarize(csv.DictReader(stream)), indent=2))
