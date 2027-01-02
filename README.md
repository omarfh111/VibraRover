# VibraRover

VibraRover est un prototype d’inspection des sols en intérieur développé par l’équipe **Damacia**. Il classe le revêtement à partir des vibrations, adapte l’allure et réagit aux obstacles et aux ouvertures dans le sol.

**Sur le rover physique**, le téléphone filme la voie avec IP Webcam. Le PC analyse les images et combine les détections avec les mesures de l’Arduino Uno. L’ESP32 assure la liaison Wi-Fi entre le PC et le rover. Le [banc PC](temps_reel/README.md) permet de rejouer les scénarios avec des capteurs et des moteurs simulés.

## Cahier des charges et matériel

- [Cahier des charges final · cinq modèles](docs/VibraRover_Cahier_5_modeles.docx)
- [Cahier des charges initial · V1](docs/Cahier_des_charges_VibraRover_Arduino_Uno_Damacia_V1.docx)
- [Fiche matériel](docs/MATERIEL.md) avec la nomenclature, le rôle des pièces et les extensions prévues

Le cahier présente aussi la cible ESP32-S3. Sur le montage actuel, l’Uno commande les moteurs et l’ESP32 transporte les données. Les mesures AVR concernent l’Uno simulé. Pour choisir le bon schéma, consulter le [tableau des montages](docs/MATERIEL.md#quel-montage-utiliser).

## Démarrage rapide

Cloner le dépôt ou extraire l’archive complète pour conserver les chemins relatifs entre modules. Avec Python 3.10 à 3.13, activer un environnement virtuel puis installer [NumPy, OpenCV et ONNX Runtime](temps_reel/requirements.txt) depuis la racine du dépôt.

```sh
python -m pip install -r temps_reel/requirements.txt
```

### Environnements Python

Pour Windows et Python 3.12, créer les environnements nécessaires depuis la racine du dépôt. Les deux premiers lanceurs du banc et du rover reconnaissent automatiquement `.camera-env`. Pour les autres commandes, utiliser le Python de l’environnement choisi.

```bat
py -3.12 -m venv .camera-env
.camera-env\Scripts\python -m pip install -r temps_reel/requirements.txt

py -3.12 -m venv .venv-uno
.venv-uno\Scripts\python -m pip install -r uno/modeles/requirements.txt

py -3.12 -m venv .venv-webots
.venv-webots\Scripts\python -m pip install -r webots/training/requirements.txt
```

Le banc utilise NumPy 2.2.6 avec OpenCV 4.12. L’entraînement Uno utilise NumPy 2.3.5, incompatible avec cette version d’OpenCV. Garder ces installations séparées. Pour exécuter le [notebook Webots](webots/training/VibraRover_entrainement_Kaggle.ipynb), sélectionner le noyau de `.venv-webots`. L’entraînement YOLO possède son [propre environnement](vision/PROTOCOLE.md#installation-et-fichiers).

### Observer la voie depuis le téléphone

1. [Préparer les poids YOLOv8n](vision/PROTOCOLE.md#installation-et-fichiers) dans `vision/models/yolov8n.onnx`. Couper les moteurs et suivre le [guide de montage](temps_reel/ROVER.md) pour installer **RoverDrive** sur l’Uno et **RoverBridge** sur l’ESP32.
2. Connecter le téléphone, le PC et l’ESP32 au même réseau local. Démarrer IP Webcam et orienter la caméra vers le sol devant le rover.
3. Sous Windows, ouvrir [Demarrer_Rover.cmd](Demarrer_Rover.cmd). Saisir l’URL du flux, l’IP de l’ESP32 et la clé privée. Appuyer sur **Entrée** pour observer les décisions avec les moteurs désarmés.

Le PC exécute **YOLOv8n** et l’**arbre de fusion**. L’Uno exécute les arbres INT8 **terrain** et **obstacle**. Le cinquième modèle, l’**arbre trou**, exige un VL53L0X orienté vers le sol et `USE_GROUND=1`. Sans ce capteur, le tableau affiche `Sol N/D` et la fusion retient la décision la plus prudente parmi les branches possibles.

### Reproduire le banc en une commande

```sh
python temps_reel/simuler.py --sans-fenetre --csv temps_reel/logs/reproduction.csv
```

Le [scénario de 18 secondes](temps_reel/simuler.py) génère ses propres images, sans caméra ni poids YOLO. Il enchaîne 13 étapes, dont le passage sur sol rugueux, l’approche d’un bloc, une rupture du niveau du sol et des pertes de signal.

**Résultat attendu** — Le CSV contient 1 800 mesures espacées de 10 ms. La dernière ligne indique `t_ms=17990`, `decision=PARCOURS TERMINE` et `pwm=0`. Pour afficher le scénario, retirer `--sans-fenetre` ou lancer [Demarrer_Simulation.cmd](Demarrer_Simulation.cmd) sous Windows.

### Tester l’évitement avec une caméra

1. [Préparer les poids YOLOv8n COCO](vision/PROTOCOLE.md#installation-et-fichiers) depuis le dossier `vision/` et placer l’export ONNX statique de 640 × 640 pixels dans `vision/models/yolov8n.onnx`. Les poids sont exclus du dépôt.
2. Sous Windows, lancer [Demarrer_Fusion_Telephone.cmd](Demarrer_Fusion_Telephone.cmd) et saisir l’URL directe du flux MJPEG ou RTSP. Pour la webcam du PC, utiliser la commande ci-dessous.
3. Vérifier le cadrage. Avec `--attente`, appuyer sur **Espace** pour démarrer l’analyse.

```sh
python temps_reel/simuler.py --continu --source 0 --attente --csv temps_reel/logs/camera.csv
```

| Touche | Action en mode continu |
| --- | --- |
| **Espace** | Suspendre ou reprendre l’analyse |
| **E** / **R** | Déclencher l’arrêt d’urgence / réarmer après cet arrêt |
| **C** | Confirmer visuellement la voie libre après disparition d’un danger |
| **P** | Enregistrer une capture du tableau de bord |
| **Q** / **Échap** | Fermer la session |

Le [mode continu](temps_reel/CONTINU.md) produit un journal CSV et un instantané JSON. Les captures contiennent l’image réelle. Le dossier `temps_reel/logs/` est ignoré par Git. La valeur `age_ms` commence au décodage sur le PC et exclut le transport depuis le téléphone.

## Choisir un environnement

| Environnement | Ce que l’on peut vérifier | Point d’entrée |
| --- | --- | --- |
| [Banc PC](temps_reel/README.md) | Scénario fixe en ligne droite ou évitement en mode continu | [Simulateur](temps_reel/simuler.py) |
| [Wokwi final · Damacia V3](uno/damacia/README.md) | Quatre composants personnalisés, tests de trou et de fusion par commandes série | [Uno](uno/damacia/wokwi) · [ESP32 indépendant](uno/damacia/wokwi-esp32) |
| [Arduino Uno et Wokwi](uno/README.md) | Trois arbres de décision, ralentissement et arrêt en ligne droite sans caméra | [Montage Wokwi](uno/wokwi) · [Entraînement](uno/modeles/VibraRover_Uno_DecisionTree_Executed.ipynb) |
| [Webots](webots/README.md) | Navigation 3D et retour sur la piste avec un classifieur de terrain TFLite distinct | [Lanceur Windows](webots/Demarrer_Webots.cmd) · [Entraînement](webots/training/VibraRover_entrainement_Kaggle.ipynb) |
| [Vision sur PC](vision/README.md) | Détection sur images et vidéo, comparaison des détecteurs | [Application](vision/vibra_rover.py) · [Notebook](vision/Validation_VibraRover.ipynb) |

## Architecture du mode continu

Le [contrôleur PC](temps_reel/live.py) combine cinq modèles. Il exécute les trois arbres INT8 à partir des [en-têtes Uno](uno/arduino/VibraRoverUno), traite la caméra avec YOLOv8n et OpenCV, puis utilise un [arbre de fusion](temps_reel/fusion_vision.json) pour choisir l’allure. Des règles géométriques déterminent la direction.

```mermaid
flowchart TD
    D["Distances simulées"] --> O["Arbre obstacle"]
    D --> H["Arbre trou"]
    CAM["Caméra"] --> V["YOLOv8n et OpenCV"]
    IMU["Vibrations rejouées"] --> T["Arbre terrain"]
    D --> S["Supervision et fusion"]
    O --> S
    H --> S
    T --> S
    V -->|Détections| S
    V -->|Espace visible| P["Choix de direction"]
    S -->|Allure autorisée| P
    P --> M["Roues simulées"]
    classDef decision fill:#d9f2ee,stroke:#16746d,color:#113d3b
    class S,P decision
```

- **Capteurs simulés.** Le contrôleur rejoue un sol lisse à 100 Hz. Les distances par défaut sont de 650 mm devant le rover et 75 mm vers le sol. L’[arbre terrain](temps_reel/modeles_uno.py) traite 50 échantillons, puis actualise sa prédiction tous les 25 échantillons en mouvement.
- **Vision.** [YOLOv8n](vision/vision.py) repère les objets. [OpenCV](vision/mobile.py) recherche les ouvertures et leurs rebords par contraste et par forme. Le nom de la classe COCO ne détermine pas le sens du virage.
- **Fusion.** Les [sept entrées](temps_reel/fusion.py) sont les trois signaux visuels (obstacle, ouverture, rebord), les deux distances, le rapprochement et l’indication de terrain prudent. L’arbre trou peut imposer un arrêt avant la fusion.

### Pourquoi le rover s’arrête ou tourne

Le [superviseur](temps_reel/decision.py) fixe la commande de vitesse (PWM) à 155, 95 ou 0. Le [planificateur](temps_reel/steering.py) vérifie ensuite la visibilité et la largeur disponible pour tourner. En virage, une roue reste à zéro et l’autre est limitée à 85. Les deux roues restent à zéro pendant la confirmation.

```mermaid
flowchart TD
    A{"Arrêt imposé ?"} -->|Oui| S1["STOP"]
    A -->|Non| B{"Danger visible ?"}
    B -->|Oui| C{"Virage confirmé ?"}
    B -->|Non| D{"Avance autorisée ?"}
    C -->|Oui| T["GAUCHE ou DROITE"]
    C -->|Non| S2["STOP"]
    D -->|Non| S2
    D -->|Oui| F["AVANCE"]
    classDef stop fill:#ffe6e3,stroke:#ac4238,color:#72211a
    class S1,S2 stop
```

| Situation | Comportement |
| --- | --- |
| Urgence, perte d’un capteur, distance avant ≤ 200 mm ou distance au sol ≥ 135 mm | Arrêt immédiat. Après un obstacle frontal, il faut au moins 230 mm pour lever ce blocage. |
| Image absente ou âgée de plus de 500 ms depuis le décodage | Arrêt. En cas de déconnexion, le [lecteur vidéo](vision/stream.py) réessaie automatiquement et écarte les résultats de l’ancienne connexion. |
| Ouverture latérale et côté opposé suffisamment dégagé | Virage après trois images distinctes et cohérentes. Un centre incertain ou deux voies impraticables imposent l’arrêt. |
| Danger central ou ouverture proche du bord inférieur | La marche avant reste verrouillée même si la détection disparaît. Après cinq images dégagées, **C** permet de lever le verrou. |
| Reprise en ligne droite | Cinq images dégagées sont nécessaires. Après un danger latéral, le passage doit aussi rester libre pendant une seconde. |

La [géométrie simulée](temps_reel/CONTINU.md#commande-simulée) suppose une largeur visible de 700 mm pour un rover de 205 mm de large. Plus le bas de la détection approche du bord inférieur de l’image, plus le planificateur élargit le passage requis, jusqu’à la diagonale du châssis (environ 284 mm). Si les deux côtés sont libres, il privilégie la plus grande marge et conserve le virage précédent lorsque les marges diffèrent de moins de 10 % du champ utile. La caméra ne mesure ni cette largeur ni la profondeur d’une ouverture.

## Vérification et résultats

### Essai avec la caméra du téléphone

Sur une session de **12 min 02 s** en observation, le PC a analysé **7 027 images distinctes**. Le traitement local a pris **70,6 ms** en médiane et **89,8 ms** au 95ᵉ percentile. Ces durées excluent le transport vidéo. La fusion a produit une décision sur **2 522 images distinctes**. Le journal signale aussi des interruptions vidéo et des délais dépassés. Les moteurs sont restés désarmés.

Pour reproduire le calcul sur la dernière session, lancer `python temps_reel/bilan_rover.py`. Le [script](temps_reel/bilan_rover.py) compte chaque paire `generation` et `frame` une seule fois dans le journal local `temps_reel/logs/rover.csv`.

Le [test des cinq modèles](temps_reel/test_rover.py) exécute YOLOv8n sur des scènes synthétiques et injecte les sorties des trois arbres INT8 dans le contrôleur de fusion. Il vérifie quatre scénarios, dont un arrêt imposé par le capteur de sol simulé. Ce test nécessite les poids ONNX locaux. Les [tests de parité](temps_reel/test_banc.py) vérifient séparément **1 992 prédictions de référence** des trois arbres.

Depuis la racine, exécuter les deux suites séparément. Les [tests Webots](webots/tests) de parité INT8 nécessitent un [interpréteur TFLite compatible](webots/simulation/controllers/vibrarover/int8_model.py). Sans cet interpréteur, le test des vecteurs de référence est ignoré.

```sh
python -m unittest discover -s temps_reel
python -m unittest discover -s webots/tests
```

Le [test du parcours complet](temps_reel/test_banc.py) vérifie les décisions, leur origine et les arrêts. Les [tests de pilotage](temps_reel/test_steering.py) et les [tests d’intégration](temps_reel/test_live.py) couvrent les virages symétriques, les occultations, les pertes de flux et les arrêts prioritaires.

### Contrôles automatiques

Les deux tâches [GitHub Actions](.github/workflows/ci.yml) lancent les tests de simulation sans interface, vérifient le trajet Webots enregistré, régénèrent les sketches Wokwi et comparent les prédictions C++ aux références. Les tests qui demandent les poids YOLO ou un interpréteur TFLite restent locaux. La CI ne télécharge aucun poids et ne démarre aucun simulateur graphique.

### Validation complète avant la démo

Le banc fixe fonctionne hors ligne après installation. Pour tester les cinq modèles, préparer aussi le fichier ONNX avant la séance. Avec l’archive Damacia décompressée, copier `Damacia/PC/vision/models/yolov8n.onnx` dans `vision/models/`. Les poids restent locaux. La somme SHA-256 de cet export est `4b051700337c82cae0c49e2c4011ab58f5172d64f4216fbcc8dc326892d31ca1`. Un nouvel export peut avoir une empreinte différente.

```bat
.camera-env\Scripts\python -m unittest discover -s temps_reel -v
.venv-webots\Scripts\python -m unittest discover -s webots/tests -v
```

Vérifier que les tests `test_five_models_in_observation` et `test_golden_vectors` ont été exécutés. Le [comparatif Webots](webots/README.md#mesures-du-notebook-exécuté) donne les mesures avant et après quantification.

### Latence du flux vidéo du téléphone

Sur 12 essais de 15 s en 1080p, le délai médian entre l’affichage de la mire et la fin de la détection passe de **1 789 ms** avec une lecture limitée à 10 Mbit/s à **289 ms** sans limite. Le plafond s’applique à la lecture sur le PC. La mire était lisible sur 33,7 % des images, ce qui limite la précision des estimations.

[Protocole](vision/CALIBRAGE.md) · [Graphiques](vision/resultats/calibrage_20270101_163129/latency.png) · [Rapport PDF](vision/resultats/calibrage_20270101_163129/VibraRover-calibration.pdf) · [Mesures et scripts](vision/resultats/calibrage_20270101_163129/measurements.zip)

### Détection sur images réelles

Sur 200 images routières, le mode continu a retrouvé **1 trou sur 409 annotés** (rappel de 0,24 %). Ce résultat ne permet pas de valider la navigation physique. L’[évaluateur](temps_reel/evaluate.py) associe chaque boîte `hole` à une seule annotation avec un recouvrement (IoU) d’au moins 0,50. Les rebords incertains et les décisions de pilotage ne comptent pas comme détections de trous.

| Lot | Trous retrouvés | Faux positifs | Trous manqués |
| --- | ---: | ---: | ---: |
| HRP4K | 0 | 12 | 119 |
| Pothole Detection v2 | 1 | 31 | 289 |

Le [protocole d’évaluation](temps_reel/CONTINU.md#évaluation-locale) précise la sélection des images, le format des annotations et la comparaison avec les versions antérieures.

### Modèles et tests synthétiques

Comparer les scores uniquement pour une même tâche et un même jeu de test. La taille correspond au modèle stocké. Le pic de RAM, qui dépend aussi du moteur d’inférence et des images en mémoire, reste à mesurer.

| Modèle ou méthode | Taille | Latence CPU sur PC | F1 macro | Test |
| --- | ---: | ---: | ---: | ---: |
| [Uno · terrain INT8](uno/modeles/terrain_metrics.json) | 27 o | 4,85 µs | 0,995 | 192 fenêtres |
| [Uno · obstacle INT8](uno/modeles/obstacle_metrics.json) | 17 o | 1,56 µs | 0,993 | 900 cas |
| [Uno · trou INT8](uno/modeles/hole_metrics.json) | 25 o | 1,62 µs | 0,953 | 900 cas |
| [Fusion PC](temps_reel/fusion_vision.json) | 2 965 o (JSON) | 1,44 µs | 1,000 | 1 800 cas |
| [Webots · terrain INT8](webots/simulation/model/metrics.json) | 1 136 o (TFLite) | 16,89 µs | 1,000 | 260 fenêtres |
| [Webots · danger](webots/training/hazard_tree_metrics.json) | 281 o (source Python) | 0,09 µs | 1,000 | 900 cas |
| OpenCV seul | Sans poids | 1,0 ms | 0,929 | 50 images |
| YOLOv8n COCO | Non mesurée | 19,9 ms | 0,000 | 50 images |
| YOLOv8n affiné | Non mesurée | 19,6 ms | 0,992 | 50 images |
| YOLOv8n COCO + OpenCV | 12,23 Mio (ONNX) | 147,7 ms | 0,923 | 50 images |

- **Arbres et TFLite.** Les six premières latences sont des mesures locales en Python 3.12, par prédiction, sur 31 séries de 1 000 appels (médiane). Le score de [fusion](temps_reel/entrainer_fusion.py) mesure la reproduction de règles synthétiques. Le F1 du modèle de danger Webots est calculé à partir de sa matrice de confusion.
- **Vision.** Le [script de comparaison](vision/benchmark_vision.py) mesure la latence médiane par image, prétraitement et post-traitement compris. Les deux modèles PyTorch utilisent 320 pixels, l’export ONNX hybride 640 pixels. Le [modèle affiné](vision/resultats/metriques.json) retrouve les 70 cibles avec un faux positif. Le [protocole](vision/PROTOCOLE.md#comparaison) regroupe les classes COCO sous « obstacle ». Le score de 0,923 concerne le [détecteur hybride de référence](vision/vision.py). Le mode continu utilise les poids COCO avec un [traitement distinct](vision/mobile.py).
- **Systèmes simulés.** L’[émulation AVR](uno/tests/resultats_avr_sim.json) rapporte 36 µs au 95ᵉ centile pour l’inférence terrain. Le [parcours Webots à six blocs](webots/validation/clearance_test.txt) enregistre deux détours et aucune collision. Les [essais physiques](uno/protocol/PROCEDURE.md) et la validation vidéo sur piste réelle restent à réaliser.

## Attributions

- **VibraRover** — Équipe Damacia. [Historique des contributions](https://github.com/omarfh111/VibraRover/commits/main/). Code du projet sous [licence MIT](LICENSE), © 2026 Omar Fkih Hassen.
- **Vision** — YOLOv8n et poids COCO d’[Ultralytics](https://docs.ultralytics.com/models/yolov8/), traitement d’image et inférence ONNX avec [OpenCV](https://opencv.org/). Les poids sont distribués séparément selon les conditions de leur fournisseur.
- **Apprentissage et simulation** — [NumPy](https://numpy.org/), [scikit-learn](https://scikit-learn.org/), [TensorFlow Lite](https://www.tensorflow.org/lite), [Arduino](https://www.arduino.cc/), [Wokwi](https://wokwi.com/), [AVR8js](https://github.com/wokwi/avr8js) et [Webots de Cyberbotics](https://cyberbotics.com/).
- **Images d’évaluation** — [HRP4K, Chen et al.](https://doi.org/10.5281/zenodo.21941931), [conversion YOLO par ashmeera](https://huggingface.co/datasets/ashmeera/hrp4k-yolo) et [Pothole Detection v2, Gurgen Hovsepyan](https://huggingface.co/datasets/manot/pothole-segmentation2).
