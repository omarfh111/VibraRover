<p align="center">
  <img src="docs/assets/vibrarover.svg" width="920" alt="VibraRover · Inspection des sols et évitement d’obstacles">
</p>
<p align="center">
  <a href="https://youtu.be/khXliIWYB0U"><img alt="Voir la démo de VibraRover sur YouTube" src="https://img.shields.io/badge/YouTube-D%C3%A9mo-FF0000?logo=youtube&amp;logoColor=white"></a>
  <a href="https://github.com/omarfh111/VibraRover/actions/workflows/ci.yml"><img alt="Tests GitHub Actions" src="https://github.com/omarfh111/VibraRover/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="#démarrage-rapide"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white"></a>
  <a href="temps_reel/ROVER.md"><img alt="Arduino Uno et ESP32" src="https://img.shields.io/badge/Uno-ESP32-008C95?logo=arduino&amp;logoColor=white"></a>
  <a href="vision/README.md"><img alt="Vision YOLOv8n" src="https://img.shields.io/badge/Vision-YOLOv8n-6D57CA"></a>
  <a href="notebooks/README.md"><img alt="TinyML INT8" src="https://img.shields.io/badge/TinyML-INT8-148366"></a>
  <a href="LICENSE"><img alt="Licence du code MIT" src="https://img.shields.io/badge/Licence-MIT-41556C"></a>
</p>
<p align="center">
  <a href="#démarrage-rapide">Démarrage</a> · <a href="#caméra-en-direct">Caméra</a> · <a href="#rover-physique">Rover</a> · <a href="notebooks/README.md">8 notebooks</a> · <a href="#résultats">Résultats</a> · <a href="#dépannage">Dépannage</a>
</p>

**VibraRover** repère les sols qui font vibrer un chariot, adapte son allure et contourne les obstacles. L’équipe **Damacia · 4IA2** a monté un téléphone sur le rover pour filmer la voie. Vous pouvez essayer la détection sur votre PC **sans Arduino, ESP32 ni moteurs**.

## Démarrage rapide

Extrayez le ZIP complet ou clonez le dépôt. Ouvrez un terminal dans le dossier qui contient `run.py` avec **Python 3.12 64 bits** et Tkinter, puis lancez

```sh
python run.py
```

Sous Windows, un double-clic sur **[START.cmd](START.cmd)** ouvre le même menu. Sur macOS ou Linux, utilisez `python3` si nécessaire.

1. Gardez **Simulation automatique** et cliquez sur **Lancer la simulation**. Au premier essai, laissez le terminal ouvert pendant l’installation des [dépendances](temps_reel/requirements.txt) via Internet.
2. Regardez le rover passer du sol lisse au sol rugueux, freiner et réagir aux pertes de signal. Ce scénario de **18 secondes** génère ses images sans caméra ni poids YOLO.
3. Appuyez sur **Espace** pour faire une pause, **R** pour rejouer ou **Q** pour revenir au menu.

<details>
<summary>Aperçu du lanceur et commandes directes</summary>

![Centre de pilotage de VibraRover](docs/assets/lanceur.png)

| Pour… | Depuis la racine du projet |
| --- | --- |
| Ouvrir directement le scénario | `python run.py --demo` |
| Rejouer le parcours sans fenêtre | `python run.py --headless` |
| Utiliser la webcam principale | `python run.py --camera` |
| Ouvrir IP Webcam avec votre adresse | `python run.py --camera http://192.168.1.10:8080/video` |
| Ouvrir le pilote physique dans le terminal | `python run.py --rover` |
| Charger les six blocs dans Webots installé | `python run.py --webots` |
| Préparer le banc et la vision avant une séance hors ligne | `python run.py --prepare` |
| Vérifier l’installation et tester le modèle disponible sans téléchargement | `python run.py --check` |
| Lancer les tests du lanceur, du banc et de Webots | `python run.py --test` |

Le scénario complet écrit **1 800 mesures** dans `temps_reel/logs/banc.csv`. La dernière ligne doit indiquer `t_ms=17990`, `decision=PARCOURS TERMINE` et `pwm=0`.

Le lanceur réutilise un environnement compatible parmi `.demo-env`, `.camera-env` et le Python actif. Sinon, il crée `.demo-env` ici et y installe NumPy, OpenCV et ONNX Runtime. L’entraînement utilise des environnements séparés.

</details>

## Caméra en direct

1. Sur le téléphone, démarrez **IP Webcam**. Reliez le PC et le téléphone au même Wi-Fi privé.
2. Choisissez **Téléphone**, collez l’adresse affichée par l’application, par exemple `http://192.168.1.10:8080`, puis cliquez sur **Ouvrir le flux vidéo**. Le lanceur ajoute `/video` si nécessaire. Sans téléphone, choisissez **Webcam du PC** et gardez `0`.
3. Cadrez un sol éclairé et placez un objet sur un côté. Les cadres suivent les détections. Les indicateurs en bas montrent les voies libres ou bloquées. À droite, la flèche donne la direction proposée et les barres indiquent la commande de chaque roue.

![Ouverture possible à gauche, voie droite libre et contournement simulé](docs/assets/dashboard.png)

**Seule la vidéo est réelle dans ces deux modes.** Les distances, les vibrations et les roues sont simulées. Le PC ne contacte aucune carte. **E** déclenche l’arrêt, **R** lève l’urgence, **C** confirme la voie après inspection, **V** retourne l’image de 180°, **P** enregistre une capture et **Q** quitte. Les [journaux et captures](temps_reel/CONTINU.md) restent dans `temps_reel/logs/`, hors Git.

Si l’export de l’équipe est absent, le premier lancement caméra récupère un [export YOLOv8n de démonstration](https://huggingface.co/inference4j/yolov8n/tree/5037c8c176f2b1d1ffd704ac8f20573cda95a638) de 12,2 Mio. Le [lanceur](launcher/runtime.py) contrôle sa taille et son empreinte SHA-256 avant de le conserver dans `vision/models/yolov8n-demo.onnx`. Le pilote physique exige son propre fichier.

## Rover physique

**Essai sur piste réalisé par Damacia.** Avec le téléphone fixé sur le châssis, l’équipe a testé le déplacement du rover et le contournement d’obstacles.

**Coupure à 25 mm.** L’Uno et le PC coupent la traction dès que le sonar indique **25 mm ou moins** ou que l’écho disparaît. Les [tests du PC](temps_reel/test_rover.py) et l’[émulation de l’Uno](uno/tests/test_drive.cjs) vérifient cette logique. Le rover peut encore avancer par inertie après la coupure. Avant de rouler, [contrôlez le déclenchement roues surélevées](temps_reel/ROVER.md).

> 🎬 **[Voir la démonstration sur YouTube](https://youtu.be/khXliIWYB0U)** · Essai sur piste filmé par l’équipe Damacia.

```mermaid
flowchart LR
    TEL["Téléphone · IP Webcam"] -->|Vidéo| PC["PC · Vision et fusion"]
    PC <-->|Wi-Fi| ESP["ESP32 · RoverBridge"]
    ESP <-->|UART| UNO["Arduino Uno · RoverDrive"]
    CAP["IMU et sonar"] --> UNO
    TOF["Télémètre au sol en option"] -.-> UNO
    UNO -->|PWM| MOT["Moteurs"]
```

Suivez le **[guide de montage et d’essai](temps_reel/ROVER.md)** pour le câblage, les firmwares et l’appairage. Conservez l’[export ONNX de l’équipe](vision/PROTOCOLE.md#installation-et-fichiers) dans `vision/models/yolov8n.onnx`. Sélectionnez **Rover physique**, puis saisissez dans le terminal l’URL complète du flux, l’IPv4 de l’ESP32 et la clé privée.

Au choix du mode, **Entrée** garde les moteurs désarmés. Vérifiez d’abord la télémétrie roues surélevées, alimentation des moteurs coupée. Le lanceur appelle le [pilote existant](temps_reel/rover.py) sans transmettre d’autorisation de traction. [Demarrer_Rover.cmd](Demarrer_Rover.cmd) reste disponible.

## Les cinq modèles

Le traitement des vibrations et des distances sur l’Uno limite le délai de réaction et garde les arrêts locaux indépendants du Wi-Fi. Le PC prend en charge le calcul vidéo et la fusion. Le pilotage complet nécessite la liaison locale avec l’ESP32.

| Modèle | Entrée et sortie | Apprentissage / validation / test |
| --- | --- | ---: |
| [Terrain · Uno](notebooks/01_Terrain_Uno.ipynb) | Vibrations et PWM → lisse, rugueux, souple ou autre | 384 / 144 / 192 fenêtres |
| [Obstacle · Uno](notebooks/02_Obstacle_Uno.ipynb) | Sonar frontal → libre ou ralentir | 3 000 / — / 900 cas |
| [Trou · Uno](notebooks/03_Trou_Uno.ipynb) | Distance au sol et variation → sol présent ou trou probable | 3 000 / — / 900 cas |
| [Vision · PC](notebooks/04_Vision_YOLOv8n_OpenCV.ipynb) | YOLOv8n COCO et OpenCV → obstacles et ouvertures | 120 / 30 / 50 images¹ |
| [Fusion · PC](notebooks/05_Fusion_PC.ipynb) | Sept signaux → avancer, ralentir ou vérifier | 6 000 / — / 1 800 cas |

Les [cinq notebooks et trois annexes](notebooks/README.md) contiennent les résultats exécutés. Les jeux du tableau sont synthétiques. Pour le terrain, la séparation se fait par passage. ¹ La répartition des images concerne l’[expérience d’affinage](vision/PROTOCOLE.md). La version embarquée sur le PC utilise les poids COCO et un traitement OpenCV dédié.

**Ce que décident les règles.** Les modèles proposent une allure ou signalent un danger. La géométrie de la voie guide le virage. Les seuils du sonar et les pertes de signal peuvent imposer l’arrêt. Sans VL53L0X orienté vers le bas, l’arbre trou reste inactif sur le rover et le tableau affiche `Sol N/D`. La fusion retient alors la décision la plus prudente.

## Résultats

Sur **260 fenêtres synthétiques** de l’[expérience Webots](webots/README.md#mesures-du-notebook-exécuté), le modèle quantifié conserve la précision du modèle flottant. Le fichier INT8 occupe **132 octets de plus** et la latence médiane reste identique.

| Méthode terrain | Exactitude | F1 macro | Taille du fichier | Médiane CPU | P95 CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| Règles | 96,15 % | 0,958 | — | — | — |
| TFLite FP32 | 100 % | 1,000 | 1 004 o | 0,5 µs | 0,6 µs |
| TFLite INT8 | 100 % | 1,000 | 1 136 o | 0,5 µs | 0,5 µs |

Ces temps couvrent uniquement l’appel au modèle sur PC. La RAM maximale reste à mesurer. Sur **200 images routières réelles**, le détecteur continu a retrouvé **1 trou sur 409**. Cette limite exclut tout usage de la caméra seule comme protection contre le vide.

<details>
<summary>Consulter les mesures par modèle, les essais vidéo et les tests de parité</summary>

### Mesures antérieures en observation, moteurs désarmés

Sur une session de **12 min 02 s** en observation, le PC a analysé **7 027 images distinctes**. Le traitement local a pris **70,6 ms** en médiane et **89,8 ms** au 95ᵉ percentile. Ces durées excluent le transport vidéo. La fusion a produit une décision sur **2 522 images distinctes**. Le journal signale aussi des interruptions vidéo et des délais dépassés. Les moteurs sont restés désarmés.

Pour reproduire le calcul sur la dernière session, lancer `python temps_reel/bilan_rover.py`. Le [script](temps_reel/bilan_rover.py) compte chaque paire `generation` et `frame` une seule fois dans le journal local `temps_reel/logs/rover.csv`.

Le [test des cinq modèles](temps_reel/test_rover.py) exécute YOLOv8n sur des scènes synthétiques et injecte les sorties des trois arbres INT8 dans le contrôleur de fusion. Il vérifie quatre scénarios, dont un arrêt imposé par le capteur de sol simulé. Ce test nécessite les poids ONNX locaux. Les [tests de parité](temps_reel/test_banc.py) vérifient séparément **1 992 prédictions de référence** des trois arbres.

Le lanceur exécute les trois suites avec `python run.py --test`. Pour isoler les deux suites métier, exécuter les commandes suivantes depuis la racine. Les [tests Webots](webots/tests) de parité INT8 nécessitent un [interpréteur TFLite compatible](webots/simulation/controllers/vibrarover/int8_model.py). Sans cet interpréteur, le test des vecteurs de référence est ignoré.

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
- **Systèmes simulés.** L’[émulation AVR](uno/tests/resultats_avr_sim.json) rapporte 36 µs au 95ᵉ centile pour l’inférence terrain. Le [parcours Webots à six blocs](webots/validation/clearance_test.txt) enregistre deux détours et aucune collision. Pour les mesures de terrain reproductibles, voir le [protocole de collecte](uno/protocol/PROCEDURE.md).

</details>

## Dépannage

| Symptôme | Vérification |
| --- | --- |
| Python introuvable ou fenêtre absente | Sous Windows, essayez `py -3.12 run.py`. Installez Python 64 bits avec Tcl/Tk et pip. Sous Linux, vérifiez les paquets Tk et venv de votre distribution. Sans écran, utilisez `python run.py --headless`. |
| Installation interrompue ou imports impossibles | Extrayez tout le ZIP dans un dossier accessible en écriture. Avec Internet, relancez `python run.py --prepare`, puis **Diagnostic**. Utilisez Python 3.12 et gardez l’entraînement séparé. |
| Démo sans Internet ou erreur YOLO | Préparez la machine à l’avance avec `--prepare`. Vérifiez la ligne « Inférence caméra vérifiée » avec `--check`. Le scénario fixe fonctionne sans poids après installation. Pour le rover, rétablissez l’export original de l’équipe. |
| Téléphone déconnecté ou webcam noire | Ouvrez l’URL complète avec `/video` dans le navigateur du PC. Vérifiez le serveur IP Webcam et le réseau local. Pour la webcam, fermez les autres applications vidéo, vérifiez les autorisations et essayez `1`. |
| Image inversée, sombre ou périmée | Appuyez sur **V**, éclairez le sol, essayez 1280 × 720 puis refaites le [calibrage](vision/CALIBRAGE.md). L’âge affiché commence au décodage sur le PC et exclut le délai réseau. |
| Port COM absent ou occupé | Pour téléverser les firmwares, utilisez un câble USB de données. Sélectionnez la bonne carte et son port dans l’IDE Arduino. Fermez les autres moniteurs série. Aucun port COM n’est requis en simulation. |
| ATTENTE ESP / UNO | Vérifiez l’IPv4, le réseau 2,4 GHz de l’ESP32, la clé de 32 caractères hexadécimaux et le moniteur à 115200 bauds. Si `link=WAIT` persiste, contrôlez la [liaison UART](temps_reel/ROVER.md). Gardez la clé privée hors des captures et du dépôt. |
| Les moteurs restent à zéro | En observation, c’est normal. Sur le rover, un écho perdu ou une mesure ≤ 25 mm coupe la commande. Il faut trois échos consécutifs ≥ 300 mm pour lever ce blocage. Le banc utilise 20 et 23 cm. **R** lève l’urgence sans autoriser la traction. Après disparition du danger, vérifiez la voie avant **C**. |
| Webots introuvable ou « MODE DEMO AUTO » | Installez [Webots](webots/README.md), ajoutez son exécutable au PATH ou définissez `WEBOTS_HOME`. Pour le mode INT8, installez l’interpréteur TFLite dans le Python utilisé par Webots. |

En cas de problème, joignez la sortie de `python run.py --check` après avoir masqué les chemins personnels. Conservez les captures de la caméra en local.

## Choisir un environnement

| Environnement | Ce que l’on peut vérifier | Point d’entrée |
| --- | --- | --- |
| [Banc PC](temps_reel/README.md) | Scénario fixe en ligne droite ou évitement en mode continu | [Simulateur](temps_reel/simuler.py) |
| [Wokwi final · Damacia V3](uno/damacia/README.md) | Quatre composants personnalisés, tests de trou et de fusion par commandes série | [Uno](uno/damacia/wokwi) · [ESP32 indépendant](uno/damacia/wokwi-esp32) |
| [Arduino Uno et Wokwi](uno/README.md) | Trois arbres de décision, ralentissement et arrêt en ligne droite sans caméra | [Montage Wokwi](uno/wokwi) · [Entraînement](uno/modeles/VibraRover_Uno_DecisionTree_Executed.ipynb) |
| [Webots](webots/README.md) | Navigation 3D et retour sur la piste avec un classifieur de terrain TFLite distinct | [Lanceur Windows](webots/Demarrer_Webots.cmd) · [Entraînement](webots/training/VibraRover_entrainement_Kaggle.ipynb) |
| [Vision sur PC](vision/README.md) | Détection sur images et vidéo, comparaison des détecteurs | [Application](vision/vibra_rover.py) · [Notebook](vision/Validation_VibraRover.ipynb) |

<details>
<summary>Architecture et règles du simulateur en mode continu</summary>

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

</details>

<details>
<summary>Environnements Python pour reproduire les expériences</summary>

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

</details>

## Cahier des charges et matériel

- [Rapport technique · PDF](docs/VibraRover_Rapport.pdf)
- [Cahier des charges final · cinq modèles](docs/VibraRover_Cahier_5_modeles.docx)
- [Cahier des charges initial · V1](docs/Cahier_des_charges_VibraRover_Arduino_Uno_Damacia_V1.docx)
- [Fiche matériel](docs/MATERIEL.md) avec la nomenclature, le rôle des pièces et les extensions prévues

Le cahier présente aussi la cible ESP32-S3. Sur le montage actuel, l’Uno commande les moteurs et l’ESP32 transporte les données. Les mesures AVR concernent l’Uno simulé. Pour choisir le bon schéma, consulter le [tableau des montages](docs/MATERIEL.md#quel-montage-utiliser).

## Équipe Damacia · 4IA2

| Membre | Responsabilité |
| --- | --- |
| Omar Fkih Hassen | Pilotage du projet et MLOps |
| Mohamed Seif Eddin Berrich | Système embarqué |
| Roua Trabelsi | Données |
| Mohamed Aziz Ayari | Modélisation |
| Yassine Bouguerra | Simulation et tests |

## Attributions

- **VibraRover** — Équipe Damacia. [Historique des contributions](https://github.com/omarfh111/VibraRover/commits/main/). Code du projet sous [licence MIT](LICENSE), © 2026 Omar Fkih Hassen.
- **Vision** — YOLOv8n et poids COCO d’[Ultralytics](https://docs.ultralytics.com/models/yolov8/), traitement d’image et inférence ONNX avec [OpenCV](https://opencv.org/). Les poids sont distribués séparément selon les conditions de leur fournisseur.
- **Apprentissage et simulation** — [NumPy](https://numpy.org/), [scikit-learn](https://scikit-learn.org/), [TensorFlow Lite](https://www.tensorflow.org/lite), [Arduino](https://www.arduino.cc/), [Wokwi](https://wokwi.com/), [AVR8js](https://github.com/wokwi/avr8js) et [Webots de Cyberbotics](https://cyberbotics.com/).
- **Images d’évaluation** — [HRP4K, Chen et al.](https://doi.org/10.5281/zenodo.21941931), [conversion YOLO par ashmeera](https://huggingface.co/datasets/ashmeera/hrp4k-yolo) et [Pothole Detection v2, Gurgen Hovsepyan](https://huggingface.co/datasets/manot/pothole-segmentation2).
