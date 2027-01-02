# Banc de décision temps réel

Ouvrir **Demarrer_Simulation.cmd** à la racine du dépôt. Le lanceur cherche d’abord [l’environnement .camera-env](../README.md#environnements-python), puis Anaconda `tp_yolo`, puis Python dans le PATH. Pour le banc, utiliser Python 3.10 à 3.13 et installer `python -m pip install -r temps_reel/requirements.txt` depuis la racine.

```bat
python temps_reel/simuler.py
```

Le banc dure 18 secondes de temps simulé. La caméra affiche des images de synthèse, les capteurs suivent un scénario et le déplacement est calculé à partir du PWM simulé. Le panneau indique la décision, sa source, le PWM et la distance parcourue. **Espace** met en pause, **R** recommence et **Q** quitte en écrivant le CSV dans `temps_reel/logs/banc.csv`.

| Phase | Résultat attendu |
| --- | --- |
| Sol lisse puis rugueux | PWM normal puis réduit et LED rugosité |
| Approche du bloc puis passage sous 20 cm | Le modèle peut demander une vérification si la vision et la distance indiquent ensemble un bloc. À 20 cm ou moins, le capteur frontal impose le PWM 0. |
| Augmentation de la distance au sol à 115 mm | Arrêt par l'arbre trou alimenté par la série de trois mesures |
| Distance au sol de 150 mm | Arrêt par seuil direct même si la caméra se trompe |
| Perte du sol puis perte de l'écho frontal | Arrêt local, puis reprise lorsque les mesures redeviennent valides |
| Ouverture visible avec sol mesuré normal | La détection visuelle suffit à faire ralentir le modèle malgré des mesures normales. |
| Déconnexion de la caméra | Après 500 ms sans image fraîche, le banc s'arrête. La fusion reprend au retour d'une image. |
| Fin | PWM 0 et parcours terminé |

L'arbre de fusion entraîné sur PC reçoit trois signaux issus de l'image (obstacle, ouverture, rebord), deux distances, l'indication de rapprochement de l'arbre int8 et la classe de terrain résumée en allure normale ou prudente. Il choisit **avancer**, **ralentir** ou **s'arrêter pour vérifier**. Les règles déterministes gardent la priorité sur les arrêts critiques et limitent l'allure quand l'arbre détecte un rapprochement. Le banc relit les tableaux int8 des en-têtes Uno. Il simule le déplacement en ligne droite. Le TFLite de Webots attend dix caractéristiques et conserve son pipeline 3D distinct.

## Essayer avec le téléphone

Ouvrir [Demarrer_Fusion_Telephone.cmd](../Demarrer_Fusion_Telephone.cmd) et coller l'URL MJPEG ou RTSP pour le [mode continu](CONTINU.md). Les distances, les vibrations et le mouvement restent simulés. Pour rejouer les défauts et la coupure caméra du banc de 18 secondes sur un flux réel, utiliser `simuler.py --source URL` sans `--continu`.

Le mode caméra réelle demande `vision/models/yolov8n.onnx`. Sur un autre PC, [préparer les poids](../vision/PROTOCOLE.md#installation-et-fichiers) ou utiliser `--modele-vision` avec un export YOLOv8n COCO compatible. Avec `--source 0`, le banc utilise la webcam du PC.

## Reproduire l'entraînement du modèle de fusion

```bat
python -m pip install scikit-learn
python temps_reel/entrainer_fusion.py
```

Le [modèle exporté](fusion_vision.json) s'exécute sans scikit-learn. Son F1 macro de **1,000** mesure la reproduction des étiquettes sur 1 800 observations synthétiques distinctes des 6 000 exemples d'entraînement. Ces résultats ne mesurent pas la précision du détecteur sur des images réelles. L'intégration doit être validée sur des vidéos avec mesures synchronisées, puis sur le rover.

## Rejouer les tests

```bat
python -m unittest discover -s temps_reel -v
python temps_reel/simuler.py --sans-fenetre
```

Les tests rejouent les 192 vecteurs de terrain et les deux séries de 900 vecteurs d'obstacle et de trou provenant du firmware. Ils comparent également deux images à mesures identiques, vérifient l'ordre des arrêts locaux et rejouent le parcours complet. Le [guide Webots](../webots/README.md) décrit les tests de navigation et de parité TFLite. Le [guide Uno](../uno/README.md) décrit la compilation et les tests d'émulation du firmware.
