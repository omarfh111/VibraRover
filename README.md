# VibraRover

Projet de robotique de l'équipe Damacia pour l'inspection de sols en intérieur. Le banc temps réel réunit les trois arbres Uno et la vision PC dans un modèle de fusion entraîné. Les règles locales conservent la priorité sur les arrêts.

| Module | Pour démarrer | Comportement |
| --- | --- | --- |
| [Banc temps réel](temps_reel/README.md) | [Simulation](Demarrer_Simulation.cmd) · [Caméra téléphone](Demarrer_Fusion_Telephone.cmd) | Combine caméra et capteurs simulés pour avancer, ralentir ou s'arrêter. |
| [Arduino Uno et Wokwi](uno/README.md) | [Fichiers du montage](uno/wokwi) · [Notebook exécuté](uno/modeles/VibraRover_Uno_DecisionTree_Executed.ipynb) | Trois arbres de décision pour le terrain, les obstacles et les trous. Le rover ralentit ou s'arrête. |
| [Webots](webots/README.md) | [Lanceur 3D](webots/Demarrer_Webots.cmd) · [Notebook Kaggle](webots/training/VibraRover_entrainement_Kaggle.ipynb) | Simulation 3D avec contournement, retour sur la piste et arrêt si le passage est bloqué. |
| [Vision sur PC](vision/README.md) | [Notebook de validation](vision/Validation_VibraRover.ipynb) | Détection visuelle sur images, webcam ou flux d'un téléphone. |

Pour lancer les simulations, cloner le dépôt ou extraire toute l'archive de la branche. Le contrôleur Webots a besoin des fichiers voisins des mondes. Le montage Uno utilise ses propres modèles et fonctionne sans caméra. Les résultats sur données synthétiques restent à vérifier sur le rover physique.

## Reproduire le banc en une commande

Depuis la racine, avec Python 3.10 à 3.13 et les [dépendances du banc](temps_reel/requirements.txt), rejouer 18 s sans caméra ni matériel. Le CSV contient 1 800 mesures.

```sh
python temps_reel/simuler.py --sans-fenetre --csv temps_reel/logs/reproduction.csv
```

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
