# VibraRover

VibraRover est un prototype d’inspection des sols en intérieur développé par l’équipe **Damacia**. Il classe le revêtement à partir des vibrations, adapte l’allure et réagit aux obstacles et aux ouvertures dans le sol.

**Sur le banc PC, seule la caméra peut être réelle.** Les distances, les vibrations et les deux moteurs sont simulés. Le tableau de bord affiche les commandes calculées sans les transmettre à un rover physique.

## Démarrage rapide

Cloner le dépôt ou extraire l’archive complète pour conserver les chemins relatifs entre modules. Avec Python 3.10 à 3.13, activer un environnement virtuel puis installer [NumPy et OpenCV](temps_reel/requirements.txt) depuis la racine du dépôt.

```sh
python -m pip install -r temps_reel/requirements.txt
```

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
| [Arduino Uno et Wokwi](uno/README.md) | Trois arbres de décision, ralentissement et arrêt en ligne droite sans caméra | [Montage Wokwi](uno/wokwi) · [Entraînement](uno/modeles/VibraRover_Uno_DecisionTree_Executed.ipynb) |
| [Webots](webots/README.md) | Navigation 3D et retour sur la piste avec un classifieur de terrain TFLite distinct | [Lanceur Windows](webots/Demarrer_Webots.cmd) · [Entraînement](webots/training/VibraRover_entrainement_Kaggle.ipynb) |
| [Vision sur PC](vision/README.md) | Détection sur images et vidéo, comparaison des détecteurs | [Application](vision/vibra_rover.py) · [Notebook](vision/Validation_VibraRover.ipynb) |

## Performances des modèles

La mémoire indiquée correspond à la taille du modèle stocké. Le pic de RAM reste à mesurer. Les scores portent sur des tests synthétiques propres à chaque tâche.

| Modèle | Mémoire | Latence CPU sur PC | F1 macro | Test |
| --- | ---: | ---: | ---: | ---: |
| [Uno · terrain INT8](uno/modeles/terrain_metrics.json) | 27 o | 4,85 µs | 0,995 | 192 fenêtres |
| [Uno · obstacle](uno/modeles/obstacle_metrics.json) | 17 o | 1,56 µs | 0,993 | 900 cas |
| [Uno · trou](uno/modeles/hole_metrics.json) | 25 o | 1,62 µs | 0,953 | 900 cas |
| [Fusion vision et capteurs](temps_reel/fusion_vision.json) | 2 965 o (JSON) | 1,44 µs | 1,000 | 1 800 cas |
| [Webots · terrain INT8](webots/simulation/model/metrics.json) | 1 136 o (TFLite) | 16,89 µs | 1,000 | 260 fenêtres |
| [Webots · danger](webots/training/hazard_tree_metrics.json) | 281 o (source Python) | 0,09 µs | 1,000 | 900 cas |
| OpenCV seul | Sans poids | 1,0 ms | 0,929 | 50 images |
| YOLOv8n COCO | Non mesurée | 19,9 ms | 0,000 | 50 images |
| YOLOv8n affiné | Non mesurée | 19,6 ms | 0,992 | 50 images |
| YOLOv8n COCO + OpenCV | 12,23 Mio (ONNX) | 147,7 ms | 0,923 | 50 images |

Pour les six premiers modèles, la latence par prédiction est la médiane de 31 séries de 1 000 appels en Python 3.12 sur PC. Les [médianes de vision](vision/PROTOCOLE.md#comparaison) incluent le traitement par image, hors caméra et affichage.

**Limite en conditions réelles** — Sur [200 images routières](temps_reel/CONTINU.md#évaluation-locale), le mode continu a retrouvé **1 trou sur 409**.

## Validation du module de vision

Le [mode téléphone continu](temps_reel/CONTINU.md) compare les deux voies
visibles et simule les deux roues. Le banc de 18 secondes reste accessible
via `Demarrer_Simulation.cmd`.

| Ressource | Contenu |
| --- | --- |
| [Notebook de validation](vision/Validation_VibraRover.ipynb) | Démonstration annotée, courbes d'entraînement, comparaison quantitative et vérifications |
| [Guide de vision](vision/README.md) | Installation Anaconda, simulation et essais avec webcam et téléphone |
| [Protocole expérimental](vision/PROTOCOLE.md) | Données, affinage, calcul des métriques et essai sur piste réelle |
| [Résultats mesurés](vision/resultats/metriques.json) | Précision, rappel, F1, faux positifs, faux négatifs et latence par modèle |

YOLOv8n affiné retrouve les 70 cibles synthétiques avec une fausse détection. La validation sur des vidéos de piste réelle reste à réaliser.
