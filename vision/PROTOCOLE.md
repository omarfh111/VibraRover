# Validation du module de vision

## Installation et fichiers

Le test a été réalisé sous Windows dans Anaconda `tp_yolo`, avec Python 3.11 et PyTorch CPU. Pour recréer un environnement, exécuter les commandes suivantes dans Anaconda Prompt.

```bat
conda create -n vibrarover-vision python=3.11 pip
conda activate vibrarover-vision
cd vision
python -m pip install -r requirements-validation.txt
python -m ipykernel install --user --name vibrarover-vision --display-name "Python (VibraRover)"
jupyter notebook Validation_VibraRover.ipynb
```

Placer un fichier officiel `yolov8n.pt` dans `models` pour lancer l'entraînement. On peut le récupérer par Ultralytics avec `python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"`, puis déplacer le fichier dans `models`. Ce téléchargement demande une connexion. Le PC du projet possédait déjà un fichier de poids COCO. Pour reproduire aussi la référence de l'application avec OpenCV, placer l'export d'origine `yolov8n.onnx` dans le même dossier ou générer un export statique compatible.

```bat
python -c "from ultralytics import YOLO; YOLO('models/yolov8n.pt').export(format='onnx', imgsz=640, dynamic=False, simplify=False, opset=12)"
```

Consulter les conditions de licence d'Ultralytics pour les poids et les usages du modèle. Les poids d'origine et les checkpoints générés sont locaux. Le dépôt versionne le code, le notebook et les mesures. [Documentation YOLOv8](https://docs.ultralytics.com/models/yolov8/) · [Licence Ultralytics](https://www.ultralytics.com/license)

## Données et affinage

`benchmark_vision.py` génère 200 images annotées à partir de cinq scènes du simulateur. Les classes cibles sont **obstacle** et **ouverture**. La classe ouverture inclut le trou dessiné au sol et l'intérieur sombre d'un bac vide. Les scènes sans objet et avec ombre servent à mesurer les fausses alertes.

| Partition | Images | Usage |
| --- | ---: | --- |
| Entraînement | 120 | Ajustement des poids |
| Validation | 30 | Sélection du meilleur checkpoint par Ultralytics |
| Test | 50 | Comparaison finale des détecteurs |

Les trois partitions utilisent des plages d'indices et des tirages distincts. Les mêmes familles de scènes se retrouvent dans les trois partitions. Des variations d'échelle, de cadrage, de saturation, de bruit, de teinte, de luminosité et de flou sont appliquées. Le test utilise une plage de luminosité et un bruit plus larges. Les résultats mesurent donc la robustesse aux variations simulées dans ces familles de scènes.

L'entraînement part des poids COCO et gèle les dix premières couches. Il utilise 12 époques, des lots de 8, une entrée de 320 pixels et la graine 42. Le script conserve les historiques et crée le meilleur checkpoint sous `execution/entrainement/weights/best.pt` lors de la première exécution. Chaque nouvel entraînement peut créer un dossier numéroté. Le chemin exact est affiché en fin d'exécution.

```bat
python benchmark_vision.py --initial models/yolov8n.pt --baseline-onnx models/yolov8n.onnx --epochs 12
```

Sans `--baseline-onnx`, le script compare YOLOv8n COCO, OpenCV seul et YOLOv8n affiné. Pour réévaluer un modèle existant, ajouter `--checkpoint chemin/vers/best.pt`. Les fichiers `resultats/metriques.json`, `resultats/par_image.csv` et `resultats/entrainement.csv` alimentent le notebook. Le notebook ouvre aussi les résultats versionnés lorsqu'aucun entraînement local n'a été lancé.

## Comparaison

Les deux YOLO en PyTorch partagent une résolution d'inférence de 320 pixels et un seuil de confiance de 0,25. Toutes les classes COCO sont regroupées en « obstacle ». COCO ne dispose pas de classe « ouverture ». La référence hybride conserve les paramètres de l'application, avec l'export ONNX à 640 pixels, un seuil YOLO de 0,35 et les règles OpenCV. OpenCV seul utilise ses propres seuils visuels. La latence hybride inclut ce pipeline complet.

Une détection est correcte si sa classe correspond et si son intersection sur union avec une boîte attendue vaut au moins 0,50. Chaque boîte attendue est associée au plus une fois. Le F1 macro donne le même poids aux deux classes. Les latences comprennent le prétraitement, la prédiction et le post-traitement sur CPU après trois images de chauffe. Elles excluent l'acquisition caméra et l'affichage.

## Essais sur piste réelle

Pour vérifier la généralisation, enregistrer plusieurs sessions indépendantes avec la caméra montée à la hauteur prévue sur le rover. Scènes à inclure dans un jeu réel annoté.

- Boîte ouverte, boîte fermée et poubelle vide sous plusieurs éclairages et angles.
- Obstacles de tailles et de couleurs variées, avec des cartons, chaises ou bouteilles.
- Piste libre, ombres, tapis sombres et changements de revêtement.

Annoter chaque boîte d'objet ou d'ouverture et séparer les vidéos par session et par objet avant d'ajuster le modèle. Mesurer le rappel, les fausses alertes et la latence sur des sessions réservées au test. Une caméra RGB seule ne mesure pas la profondeur d'une ouverture. L'arrêt matériel du rover repose sur le capteur HC-SR04 et son firmware sur Uno.

## Cratères, relief et intégration

Pour un entraînement terrain, annoter trois catégories distinctes dès la collecte : obstacle en relief, dépression et sol plat. Inclure des rochers ronds, des couvercles, des ombres, des cercles peints et des ouvertures de même couleur que le sol. Garder des sites, objets et séances hors entraînement pour le test final. Mesurer séparément le rappel des dépressions, le rappel des obstacles et les fausses alertes sur sol plat. Si un score doit être présenté comme une probabilité, évaluer sa calibration sur un jeu indépendant représentatif.

Les [panoramas Apollo](https://data.nasa.gov/dataset/apollo-surface-panoramas) offrent des vues lunaires prises au sol, à annoter pour cette tâche. Le [catalogue USGS des cratères](https://astrogeology.usgs.gov/search/map/moon_crater_database_v1_robbins) concerne principalement des observations orbitales et est complet surtout au-delà d'environ 1 à 2 km de diamètre. Il sert à une expérience orbitale distincte. Les [données stéréo de nids-de-poule](https://github.com/ruirangerfan/stereo_pothole_datasets) offrent une référence de profondeur terrestre. Pour le test du rover, annoter les séquences réellement filmées à hauteur de son montage. Aucun de ces jeux publics n'entre dans l'entraînement déjà rapporté dans le notebook.

Le PC exécute la vision et la simulation. L’Uno R3 exécute l’arbre int8 vibratoire prévu, lit le MPU-6050 et le HC-SR04 et pilote le TB6612FNG. Le PC peut envoyer des états compacts par USB série. Garder l’arrêt frontal prioritaire à 20 cm ou moins selon le cahier des charges. Pour confirmer une dépression, mesurer aussi le profil du sol devant les roues à partir d’une caméra stéréo ou d’un capteur de distance dédié. En simulation, tester la présence d’un obstacle, une dépression, des capteurs en désaccord et la perte des données. Une règle déterministe peut déclencher arrêt ou ralentissement, tandis qu’un LLM sur PC pourrait expliquer la décision dans le journal. Le prototype présent affiche des indices et ne commande pas le robot. [Fiche Arduino Uno R3](https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf)
