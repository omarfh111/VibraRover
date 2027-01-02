"""Rebuild the self-contained sketch Wokwi paste tab from the Uno sources."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
uno=root/"arduino/VibraRoverUno"
source=(uno/"VibraRoverUno.ino").read_text()
for name in ("vibra_features.h","model.h","obstacle_model.h","hole_model.h"):
    target=f'#include "{name}"'
    assert source.count(target)==1
    source=source.replace(target,(uno/name).read_text().strip())
(root/"wokwi/sketch.ino").write_text(source)
