# VibraRover · Cahiers d’expériences

**Damacia · 4IA2**  
Les cinq notebooks numérotés correspondent aux modèles du cahier des charges. Les résultats sont enregistrés dans les fichiers et se consultent sans relancer les calculs. Les annexes documentent trois expériences complémentaires.

## Les cinq modèles

| Notebook | Rôle | Jeu de test synthétique | F1 macro |
| --- | --- | ---: | ---: |
| [01 · Terrain Uno](01_Terrain_Uno.ipynb) | Classer le revêtement à partir des vibrations et de la commande moteur | 192 fenêtres | 0,995 |
| [02 · Obstacle Uno](02_Obstacle_Uno.ipynb) | Anticiper le ralentissement avec le HC-SR04 | 900 cas | 0,993 |
| [03 · Trou Uno](03_Trou_Uno.ipynb) | Détecter une hausse de la distance au sol | 900 cas | 0,953 |
| [04 · Vision PC](04_Vision_YOLOv8n_OpenCV.ipynb) | Comparer YOLOv8n COCO associé à OpenCV aux autres détecteurs | 50 images | 0,923 |
| [05 · Fusion PC](05_Fusion_PC.ipynb) | Choisir une allure à partir de sept entrées | 1 800 cas | 1,000 |

Chaque score concerne une tâche et un jeu de test distincts. Le F1 de vision correspond au détecteur hybride de référence. Le modèle affiné évalué dans le même notebook obtient 0,992. Le score de fusion indique dans quelle mesure l’arbre reproduit les règles simulées. Les essais moteurs et l’intégration sur le rover constituent une validation distincte.

## Annexes

- [A · Webots INT8](annexes/A_Webots_INT8.ipynb) compare les règles, le modèle float32 et son export TFLite INT8. Ce modèle de simulation utilise dix variables, contre sept pour l’Uno.
- [B · TinyML sols](annexes/B_TinyML_sols.ipynb) présente une autre expérience sur les vibrations, avec validation croisée et parité Python/C. Son export est distinct de celui du notebook 01.
- [C · YOLO11n](annexes/C_YOLO11n_obstacles.ipynb) présente l’entraînement Kaggle sur ODSR-IHS. La détection porte sur une seule classe. Le modèle de vision de référence du projet reste YOLOv8n COCO avec OpenCV.

## Reproduction

Ouvrir les fichiers avec JupyterLab ou VS Code. Pour relancer les calculs, choisir le noyau adapté à chaque expérience. Les chemins suivants sont relatifs à la racine du dépôt, qui correspond au dossier `code/` de la remise complète.

| Notebook | Environnement et fichiers |
| --- | --- |
| 01 | Python 3.12 avec `uno/modeles/requirements.txt`. Conserver `MANIFEST = None` pour le jeu synthétique. |
| 02, 03 et 05 | Python 3.12, NumPy 2.2.6, scikit-learn 1.8.0 et Matplotlib 3.11.2. Le code autonome écrit dans `exports/` et vérifie les empreintes des fichiers de référence. |
| 04 | Utiliser `vision/requirements-validation.txt` et conserver `notebooks/` à côté de `code/` ou de `vision/`. Les résultats sont déjà visibles. Pour recalculer les figures du modèle affiné, suivre `vision/PROTOCOLE.md` et fournir le checkpoint local `best.pt`. |
| A | Utiliser `webots/training/requirements.txt` avec le mode synthétique. |
| B | Prévoir NumPy, pandas, Matplotlib, scikit-learn et un compilateur C pour la parité. |
| C | Pour un nouvel entraînement, utiliser Kaggle avec GPU et Internet. Le notebook précise comment joindre les données et récupérer les poids. |

## Provenance

La référence du projet est [main à la révision d5da420](https://github.com/omarfh111/VibraRover/tree/d5da420). Les notebooks 01, 04 et A proviennent de cette révision. Le chemin de recherche du dossier vision a été adapté dans le 04 en conservant les sorties d’origine. Les notebooks 02, 03 et 05 reprennent respectivement `uno/modeles/train_obstacle.py`, `uno/modeles/train_hole.py` et `temps_reel/entrainer_fusion.py`.

L’annexe B provient de [feat/tinyml-sols](https://github.com/omarfh111/VibraRover/blob/9e62228/VibraRover_TinyML_%282%29.ipynb) et l’annexe C de [vision-obstacle-detection](https://github.com/omarfh111/VibraRover/blob/7c4f56d/vision/output/rover-vroom.ipynb). Les copies identiques et les versions antérieures sans sorties sont écartées.
