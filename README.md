# VibraRover

Projet de robotique de l'équipe Damacia pour l'inspection de sols en intérieur. Le banc temps réel réunit les trois arbres Uno et la vision PC dans une simulation de décision.

| Module | Pour démarrer | Comportement |
| --- | --- | --- |
| [Banc temps réel](temps_reel/README.md) | [Lanceur Windows](Demarrer_Simulation.cmd) | Rejoue obstacle, dépression, pertes de capteurs et reprise avec les arbres int8 de l'Uno. |
| [Arduino Uno et Wokwi](uno/README.md) | [Fichiers du montage](uno/wokwi) · [Notebook exécuté](uno/modeles/VibraRover_Uno_DecisionTree_Executed.ipynb) | Trois arbres de décision pour le terrain, les obstacles et les trous. Le rover ralentit ou s'arrête. |
| [Webots](webots/README.md) | [Lanceur 3D](webots/Demarrer_Webots.cmd) · [Notebook Kaggle](webots/training/VibraRover_entrainement_Kaggle.ipynb) | Simulation 3D avec contournement, retour sur la piste et arrêt si le passage est bloqué. |
| [Vision sur PC](vision/README.md) | [Notebook de validation](vision/Validation_VibraRover.ipynb) | Détection visuelle sur images, webcam ou flux d'un téléphone. |

Pour lancer les simulations, cloner le dépôt ou extraire toute l'archive de la branche. Le contrôleur Webots a besoin des fichiers voisins des mondes. Le montage Uno utilise ses propres modèles et fonctionne sans caméra. Les résultats sur données synthétiques restent à vérifier sur le rover physique.

## Validation du module de vision

| Ressource | Contenu |
| --- | --- |
| [Notebook de validation](vision/Validation_VibraRover.ipynb) | Démonstration annotée, courbes d'entraînement, comparaison quantitative et vérifications |
| [Guide de vision](vision/README.md) | Installation Anaconda, simulation et essais avec webcam et téléphone |
| [Protocole expérimental](vision/PROTOCOLE.md) | Données, affinage, calcul des métriques et essai sur piste réelle |
| [Résultats mesurés](vision/resultats/metriques.json) | Précision, rappel, F1, faux positifs, faux négatifs et latence par modèle |

Sur 50 images de test synthétiques, YOLOv8n affiné obtient un F1 macro de **0,992**, contre **0,923** pour le prototype hybride YOLOv8n COCO + OpenCV et **0,929** pour OpenCV seul. Le modèle affiné retrouve les 70 cibles annotées, avec une fausse détection et une latence médiane de 19,6 ms sur le CPU du test. La validation sur des vidéos de piste réelle reste à réaliser.
