"""Entraîne et exporte un arbre de décision sur des observations synthétiques."""

import json
from random import Random

from sklearn.metrics import classification_report, confusion_matrix
from sklearn.tree import DecisionTreeClassifier

from fusion import ARTIFACT, FEATURES, FusionInput


def samples(seed, count, excluded=None):
    rng = Random(seed)
    forbidden = set() if excluded is None else set(excluded)
    rows = []
    labels = []
    scenes = ((), ("obstacle",), ("hole",), ("rim",), ("obstacle", "hole"))
    while len(rows) < count:
        obs = FusionInput(
            frozenset(rng.choice(scenes)), rng.randint(231, 1000), rng.randint(55, 134),
            rng.random() < 0.23, rng.random() < 0.72,
        )
        inputs = obs.vector()
        if inputs in forbidden:
            continue
        forbidden.add(inputs)
        # Les étiquettes sont une politique de démonstration, à valider sur piste.
        if (("hole" in obs.vision_kinds and obs.ground_mm >= 103)
                or ("obstacle" in obs.vision_kinds and obs.front_mm <= 300)):
            action = "VERIFIER"
        elif obs.vision_kinds or obs.approach_hint or not obs.smooth_terrain:
            action = "RALENTIR"
        else:
            action = "AVANCER"
        rows.append(inputs)
        labels.append(action)
    return rows, labels


def main():
    train, expected = samples(42, 6000)
    test, truth = samples(149, 1800, excluded=train)
    tree = DecisionTreeClassifier(max_depth=9, min_samples_leaf=4, random_state=42)
    tree.fit(train, expected)
    prediction = tree.predict(test)
    nodes = []
    for i, feature in enumerate(tree.tree_.feature):
        if feature < 0:
            nodes.append({"action": str(tree.classes_[tree.tree_.value[i, 0].argmax()])})
        else:
            nodes.append({
                "feature": int(feature), "threshold": float(tree.tree_.threshold[i]),
                "left": int(tree.tree_.children_left[i]), "right": int(tree.tree_.children_right[i]),
            })
    report = classification_report(truth, prediction, output_dict=True, zero_division=0)
    artifact = {
        "schema": 1, "features": list(FEATURES), "training_origins": "synthetic_policy",
        "train_rows": len(train), "test_rows": len(test), "depth": tree.get_depth(),
        "test_macro_f1": report["macro avg"]["f1-score"], "classes": tree.classes_.tolist(),
        "test_confusion": confusion_matrix(truth, prediction, labels=tree.classes_).tolist(),
        "nodes": nodes,
    }
    ARTIFACT.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(nodes)} noeuds, macro-F1 synthétique {artifact['test_macro_f1']:.4f}.")


if __name__ == "__main__":
    main()
