# VibraRover · Wokwi Arduino Uno à trois modèles (variante eye)

**Pour la soutenance, ouvrir [Damacia V3, montage Wokwi final](damacia/README.md).** Les instructions ci-dessous concernent uniquement la variante avec capteur vertical simulé.

Le banc Arduino Uno R3 combine trois arbres de décision. Le MPU‑6050 mesure les vibrations, le HC‑SR04 surveille la distance avant et le VL53L0X simulé regarde vers le sol. Voir le [câblage](CABLAGE.md) pour les limites de la simulation et le [protocole](protocol/PROCEDURE.md) pour les essais physiques.

## Mettre à jour ton projet Uno dans Wokwi

1. Arrête la simulation dans ton **projet Arduino Uno**.
2. Ajoute un **Custom Chip en C nommé exactement `eye`**. Si des onglets `eye.chip.c` et `eye.chip.json` existent déjà, réutilise-les. Remplace leur contenu entier par les deux fichiers du dossier **wokwi/**.
3. Remplace l'intégralité de **`sketch.ino`** et **`diagram.json`** avec les fichiers du même dossier. Garde tes onglets `bridge` et `wheel` actuels. Aucun changement de câblage manuel et aucune bibliothèque supplémentaire pour le sketch à coller.
4. Clique sur **Run**. Le nouveau capteur est nommé **VL53L0X VERS LE SOL (mm)**.

Pour partir de zéro, crée un [projet Arduino Uno](https://wokwi.com/projects/new/arduino-uno). Crée les trois Custom Chips **eye**, **bridge** et **wheel**, remplace leurs six onglets et colle le sketch et le diagramme fournis. Évite le projet ESP32 pour cette version.

## Scénarios de test

| Action dans Wokwi | Ce qu'on doit voir |
|---|---|
| HC‑SR04 à **60 cm**, VL53L0X à **75 mm**, attendre que les roues roulent | `ROULE`, puis `src_trou=M` quand l'arbre a les mesures nécessaires. |
| Faire passer le VL53L0X rapidement de **75 à 115 mm** en un seul réglage | Dans ce scénario synthétique, l'augmentation rapide déclenche **TROU**, **PWM 0** et **src_trou=M**. C'est un test du modèle, pas du seuil de secours. |
| Remettre le sol à **75 mm**, puis le passer à **250 mm** | **TROU**, **PWM 0**, **src_trou=C**. La distance brute impose l'arrêt, même si le modèle est désactivé. |
| Remettre le sol à **75 mm** et mettre l'avant à **20 cm** | **OBSTACLE**, **PWM 0**. |
| Régler « Mesure valide » du VL53L0X sur **0** | **SOL_PERDU**, **PWM 0**. Remettre à **1** pour rétablir les mesures. |

Le moniteur série affiche la distance avant et la distance au sol en **mm**, même si le curseur du HC‑SR04 est en **cm**. **`0`** désactive les trois arbres, **`m`** les réactive, **`t`**, **`o`** et **`h`** basculent séparément terrain, obstacle et trou. Après un arrêt trou, revenir à **75 mm** pour faire repartir la démo (il faut trois mesures à **100 mm ou moins**). Désactiver un modèle n'annule pas un arrêt déjà déclenché. **`g`** active le journal brut du capteur de sol (`G,t_us,sol_mm,valide`), **`e`** les distances avant et **`r`** les vibrations.

## Ce que font les modèles

- **Terrain** : vibrations mesurées par le MPU‑6050 et PWM → classe du sol et allure. Sans modèle, allure lente et estimation simple de la rugosité.
- **Obstacle** : distance avant et rapprochement → ralentissement anticipé. En secours, ralentissement à 35 cm. **L'arrêt à 20 cm reste prioritaire**.
- **Trou** : distance vers le sol et augmentation sur les **trois dernières mesures valides** → arrêt sur trou probable. Même sans modèle, **135 mm ou plus**, ou une **mesure du sol invalide**, arrêtent la traction. Les seuils sont des valeurs de démo, pas une calibration physique.

Le sketch **avance en ligne droite et s'arrête** devant un trou ou un obstacle. Il ne contourne pas l'obstacle et n'identifie pas les trous hors du champ du capteur. Tous les modèles fournis sont entraînés sur des **données synthétiques**. Le protocole I²C du capteur est celui du **composant logique Wokwi** ; il faut intégrer un vrai pilote VL53L0X et calibrer hauteur et arrêt avant tout essai physique. Voir **CABLAGE.md**.

## Vérification et développement

Le sketch pour Wokwi et sa version séparée dans **arduino/** ont compilé pour l'Uno à **10 064 octets de flash** et **565 octets de SRAM statique**. L'arbre trou occupe **25 octets**. Les prédictions de **900 vecteurs du trou** correspondent entre Python et C++, de même que **900 vecteurs d'obstacle**. Tests d'émulation AVR réussis sur le trou par modèle, l'arrêt en secours, la perte du capteur, l'arrêt obstacle et le retour au mode normal. Voir **tests/resultats_avr_sim.json**. Le composant VL53L0X WebAssembly et ses contrôles ont aussi été testés localement.

Les résultats sont des mesures d'émulation, pas des tests de freinage physique. **modeles/train_hole.py** régénère la démo synthétique. Après tout changement d'un modèle dans **arduino/VibraRoverUno/**, utiliser **modeles/make_wokwi.py** pour reconstruire le sketch autonome à coller.


### Reproduire les tests

Activer [l’environnement Uno dédié](../README.md#environnements-python) avant de changer de dossier. Depuis le dossier `uno/`, utiliser Python 3.12, un compilateur C++, Node.js et Arduino CLI avec le cœur AVR. Le [notebook exécuté](modeles/VibraRover_Uno_DecisionTree_Executed.ipynb) présente l'entraînement du modèle terrain.

```sh
python -m pip install -r modeles/requirements.txt
python tests/test_parity.py
python tests/test_obstacle_parity.py
python tests/test_hole_parity.py
python modeles/make_wokwi.py
arduino-cli core install arduino:avr@1.8.8
arduino-cli compile --fqbn arduino:avr:uno --build-path build arduino/VibraRoverUno
npm install --no-save --package-lock=false avr8js@0.21.0
node tests/test_avr_sim.cjs build/VibraRoverUno.ino.hex
```

Pour régénérer les modèles synthétiques, lancer `python modeles/train_uno.py --synthetic --out exports`, `python modeles/train_obstacle.py` et `python modeles/train_hole.py`. Pour le terrain, copier `model.h`, `golden_raw.csv` et `golden_vectors.csv` de `exports/` vers `modeles/` et y conserver `metrics.json` sous le nom `terrain_metrics.json`. Les deux autres scripts écrivent directement dans `modeles/`. Copier les trois en-têtes de modèle dans `arduino/VibraRoverUno/` et relancer les tests et la génération du sketch.
