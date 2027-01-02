"""Generate editable Webots regression worlds beside the current one."""
import argparse
from pathlib import Path

WORLDS = Path(__file__).resolve().parents[1] / "simulation/worlds"


def block(name, x, y, rotation, width=0.20, depth=0.72):
    return f"""Solid {{
  translation {x} {y} 0.076
  rotation 0 0 1 {rotation}
  name "{name}"
  children [
    Shape {{
      appearance PBRAppearance {{ baseColor 0.92 0.61 0.21 roughness 0.8 }}
      geometry Box {{ size {width} {depth} 0.152 }}
    }}
  ]
  boundingObject Box {{ size {width} {depth} 0.152 }}
}}
"""


def build(directory):
    source = (WORLDS / "VibraRover_Obstacle_et_Trou_Rond.wbt").read_text()
    additions = {
        "Bloc_En_Haut": block("Bloc ajoute au-dessus", -1.22, .55, 1.570796327),
        "Coin_Masque": block("Bloc haut hors du faisceau lateral", -.80, .63, 1.570796327),
        "Bloc_En_Bas": block("Bloc ajoute en-dessous", -1.22, -.55, 1.570796327),
        "Passages_Alternes": (
            block("Bloc haut tourne", -.87, .59, 1.40, .24, .86)
            + block("Bloc bas pres du trou", 1.69, -.50, 1.570796327, .28, .56)
        ),
        "Depart_Au_Bord": "",
        "Aucun_Passage": block("Barriere - toute la largeur", -.76, 0, 0, .24, 2.28),
    }
    directory.mkdir(parents=True,exist_ok=True)
    for name, added in additions.items():
        world = source.replace("Robot {\n", added+"Robot {\n", 1)
        world = world.replace('title "VibraRover - Bloc puis trou circulaire"',f'title "VibraRover - {name}"')
        if name == "Depart_Au_Bord":
            world = world.replace("  translation -1.94 0 0.0415",
                                  "  translation -1.90 -1.04 0.0415\n  rotation 0 0 1 -1.57079632679")
        (directory / f"VibraRover_{name}.wbt").write_text(world)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=WORLDS)
    build(parser.parse_args().output)
