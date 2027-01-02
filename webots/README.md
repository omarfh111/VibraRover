# VibraRover · TinyMLOps

Version finale de la simulation. Le rover traverse des sols lisses, rugueux et souples, signale les zones rugueuses, puis contourne un obstacle ou un trou et reprend sa route. Le notebook et Webots utilisent le même calcul de caractéristiques.

[Essais historiques V0](validation/v0/README.md) · Arrêt frontal et contournement d’un trou, avec journaux et capture.

## Démarrage rapide

Sous Windows, lancer [Demarrer_Webots.cmd](Demarrer_Webots.cmd) après avoir installé Webots. Il ouvre le parcours à six blocs en mode temps réel. Si Webots est installé dans un dossier personnalisé, renseigner `WEBOTS_HOME`. Le [banc PC](../temps_reel/README.md) permet aussi de rejouer la fusion caméra/capteurs et les arbres Uno dans Anaconda.

Depuis le dossier `webots/` du projet complet, ouvrir [VibraRover_Six_Blocs.wbt](simulation/worlds/VibraRover_Six_Blocs.wbt) dans Webots. Appuyer sur **Play** si la simulation est en pause. Le parcours reprend les six blocs de la capture, puis le trou circulaire. Les coordonnées des blocs sont une reconstruction, la scène modifiée n'ayant pas été enregistrée.

Au démarrage, `simulation/mode.txt` est réglé sur `auto`. Le projet lance le modèle INT8 fourni si NumPy et un interpréteur compatible sont installés dans le Python de Webots. À défaut, le bandeau affiche **MODE DEMO AUTO** et le parcours fonctionne avec les classes de sol simulées. `int8` force le modèle, et `demo` force la démo sans dépendance supplémentaire.

## Mesures du notebook exécuté

La section 4 du [notebook](training/VibraRover_entrainement_Kaggle.ipynb) compare les mêmes 260 fenêtres synthétiques de test, séparées par passage. La règle utilise deux écarts-types. Les deux exports TFLite proviennent du même modèle logistique.

| Méthode | Exactitude | F1 macro | Fichier | Médiane CPU | p95 CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| Règles | 96,15 % | 0,958 | — | — | — |
| TFLite float32 | 100 % | 1,000 | 1 004 o | 0,5 µs | 0,6 µs |
| TFLite int8 | 100 % | 1,000 | 1 136 o | 0,5 µs | 0,5 µs |

Sur ce petit modèle, le fichier int8 occupe 132 octets de plus et la médiane reste identique. Mesures locales sur un thread CPU, 20 appels de préchauffage et 2 600 appels chronométrés par modèle, hors traitement des entrées et sorties. La taille du fichier ne mesure pas la RAM. Ces résultats ne valident ni les sols réels ni la latence de l’Uno.

Pour reproduire le calcul localement, utiliser Python 3.12 dans un environnement séparé avec [les dépendances du notebook](training/requirements.txt). Ouvrir le notebook avec ce noyau et exécuter toutes les cellules. Les fichiers produits sont dans `vibrarover_exports/synthetic/` à côté du notebook.

## 1. Entraîner dans Kaggle

1. Importer [le notebook](training/VibraRover_entrainement_Kaggle.ipynb) dans Kaggle.
2. Garder `DATA_MODE = "synthetic"` pour le premier **Run All** sur CPU. Le notebook génère les données à 100 Hz, sépare les passages, compare la régression logistique et le MLP, puis exporte le modèle int8.
3. Dans **Output**, récupérer `vibrarover_exports/synthetic/`. Pour entraîner sur les données du rover, ajouter le CSV avec **Add Input**, renseigner son chemin `DATA_CSV` et choisir `DATA_MODE = "real"`.

Le CSV contient `run_id,t_ms,ax,ay,az,wheel_speed_mps,label`. Chaque `run_id` représente un passage indépendant. Unités en millisecondes, m/s² et m/s. Les étiquettes sont `lisse`, `rugueux`, `souple` et `autre`. Prévoir plusieurs passages par classe et plusieurs vitesses par revêtement. Les passages réservés au test n'entrent pas dans l'entraînement.

## 2. Lancer la démo Webots

1. Installer [Webots R2025a ou plus récent](https://cyberbotics.com/#download) et Python 3.10 ou plus récent.
2. Extraire le projet entier. Dans Webots, ouvrir [simulation/worlds/VibraRover.wbt](simulation/worlds/VibraRover.wbt) et appuyer sur **▶**. Garder le dossier `controllers` à côté de `worlds`.
3. Suivre le bandeau d'état. La piste est turquoise sur le lisse, orange sur le rugueux, violette sur le souple. Le bloc est détecté par le télémètre avant. Le rover pivote, passe sur le côté et revient sur la piste.

Le mode `demo` ne demande **aucun paquet Python supplémentaire**. Le parcours prend environ 55 secondes en temps simulé. Les télémètres avant et latéraux contrôlent l'évitement, indépendamment de la prédiction du modèle. Le rover choisit un côté, utilise ses encodeurs et son gyroscope pour suivre un court détour, puis revient sur la piste. Si le premier passage est bloqué, il revient sur ses pas et tente l'autre côté. Si les deux essais échouent, il s'immobilise. Dans le parcours normal, l'immobilisation finale indique **PARCOURS TERMINE**.

Pour montrer la seconde tentative, ouvrir [VibraRover_Deux_obstacles.wbt](simulation/worlds/VibraRover_Deux_obstacles.wbt) à la place du monde principal. Un bloc supplémentaire interrompt le détour gauche. Attendre les messages **PASSAGE BLOQUE - AUTRE COTE** puis **CONTOURNEMENT DROITE**. Ce scénario prend environ 70 secondes en temps simulé.

Pour tester la détection d'un trou, ouvrir [VibraRover_Trou.wbt](simulation/worlds/VibraRover_Trou.wbt). Le plancher y est réellement découpé. Deux capteurs virtuels regardent le sol devant les roues. Quand l'un mesure une distance anormalement grande, l'arbre affiche **TROU** et le rover contourne la découpe.

Pour faire les deux dans une seule démo, ouvrir [VibraRover_Obstacle_et_Trou.wbt](simulation/worlds/VibraRover_Obstacle_et_Trou.wbt). Un bloc et un trou physique sont espacés d'environ 2,45 m. Le rover revient sur la piste entre les deux manœuvres.

La variante [VibraRover_Obstacle_et_Trou_Rond.wbt](simulation/worlds/VibraRover_Obstacle_et_Trou_Rond.wbt) conserve le bloc et remplace la découpe rectangulaire par un trou de 38 cm de diamètre. Dans ce monde modifiable, le **planificateur Webots** utilise le GPS virtuel et les volumes de collision de la scène. Il cherche un passage à gauche ou à droite et ne revient sur l'axe que lorsqu'il est dégagé. Si les obstacles sont proches, il les traite comme un groupe. Dans une chicane, il utilise une grille plus fine et réduit sa vitesse, avec une marge de planification d'environ 8 mm autour de l'enveloppe du rover sur l'axe des roues. Il s'arrête si aucun passage sûr n'est trouvé. Le plan est recalculé quand des volumes pris en charge sont ajoutés ou déplacés. Les autres mondes conservent le contrôleur odométrique d'origine.

L'arbre de décision continue à lire les télémètres. Une absence de retour au bord est signalée **BORD DE PISTE**. Une absence de mesure à l'intérieur est signalée **SOL NON MESURE** et traitée avec prudence, sans la présenter comme un trou confirmé. Le planificateur Webots reconnaît les obstacles simples avec collision (`Solid` avec `Box`, `Cylinder` ou `Sphere`, dont boîtes tournées). Pour reproduire les tests d'obstacles ajoutés, utiliser `python tests/make_round_course_variants.py`. Le planificateur basé sur la scène est spécifique à Webots et n'est pas la navigation du futur ESP32.

### Deux modèles, deux rôles

- **Classification du sol** · Le modèle Kaggle INT8 utilise les vibrations et la vitesse. Il garde la même interface et les mêmes fichiers.
- **Danger** · Le Decision Tree utilise les distances avant et vers le sol. Entraîné sur des scénarios synthétiques et exporté en Python et C++, il décide entre **LIBRE**, **OBSTACLE** et **TROU** avec au plus deux comparaisons entières. Un trou est prioritaire en cas de double détection. Aucun runtime d'IA n'est nécessaire pour cet arbre seul. La latence réelle n'a pas été mesurée.

Pour reproduire l'entraînement de l'arbre, lancer `python training/train_hazard_tree.py` avec scikit-learn installé. Les résultats de `training/hazard_tree_metrics.json` concernent uniquement des données synthétiques.

L'évitement est réglé pour ces mondes Webots. Ce n'est pas une navigation universelle et les télémètres latéraux et orientés vers le sol n'ont pas encore été ajoutés au matériel réel. Le VL53L0X orienté vers l'avant ne peut pas à lui seul mesurer la profondeur devant les roues. Les vibrations viennent d'un générateur logiciel à 100 Hz. **Les couleurs de la piste ne produisent pas physiquement les vibrations.** Dans ces mondes odométriques, le GPS virtuel sert à sélectionner le signal synthétique et à fournir une référence. Dans les mondes odométriques, le cap vient du gyroscope et les déplacements des encodeurs. Les journaux du dernier passage sont dans `simulation/logs/`.

## 3. Brancher le modèle int8 dans Webots

Un export **synthétique** du notebook se trouve déjà dans `simulation/model/` pour essayer l'intégration.

1. Dans le Python utilisé par Webots, installer `numpy` et un runtime de lecture TFLite, par exemple `python -m pip install numpy ai-edge-litert`. Si LiteRT n'a pas de paquet compatible sur votre plateforme, utiliser un environnement Python pris en charge avec TensorFlow, par exemple Python 3.12 et `python -m pip install tensorflow`.
2. Si nécessaire, dans les préférences de Webots, sélectionner l'exécutable Python de cet environnement.
3. Pour remplacer le modèle livré, copier **ensemble** `classifier_int8.tflite` et `metadata.json` issus de la même exécution Kaggle dans `simulation/model/`. Pour rejouer les tests de parité, copier aussi `golden_vectors.json` de cette exécution.
4. Changer le contenu de `simulation/mode.txt` en `int8`, puis recharger le monde. Le bandeau indique que le modèle décide et rappelle que l'entrée IMU de Webots est synthétique. Pour revenir au scénario sans modèle, remettre `demo`.

Le contrôleur utilise 50 échantillons, une nouvelle prédiction toutes les 100 ms et les mêmes 10 caractéristiques que le notebook. Il normalise les entrées, convertit en int8 et lit la classe à partir des logits. Une erreur de modèle bloque son chargement. Elle ne fait pas basculer silencieusement sur le mode démo.

## Ancien banc ESP32-S3

Le [montage Uno actuel](../uno/README.md) utilise trois arbres distincts.

[Le banc Wokwi ESP32-S3](hardware_wokwi/README.md) teste la carte ESP32-S3, l'I2C du MPU-6050 et le même arbre en C++. Deux potentiomètres remplacent les télémètres et trois LED affichent les résultats. Il ne reproduit pas la physique du rover. Pour cela, utiliser Webots.

## Validation du parcours

Avec Webots R2027a en mode INT8, le rover a terminé le parcours à six blocs et trou rond à 85,94 s de simulation. Le contrôleur a enregistré deux détours et aucune collision ni fausse détection de trou. Les distances minimales estimées sont de 3,18 cm devant un bloc et de 6,74 cm pour le trou. Voir le [journal](validation/Six_Blocks_Events.csv) et le [résultat du contrôle](validation/clearance_test.txt). Ces résultats concernent cette disposition précise.

Pour reproduire cet essai sous Linux avec un interpréteur INT8 disponible, lancer depuis `webots/` la commande suivante.

```sh
VIBRAROVER_TEST=1 VIBRAROVER_TEST_COMBINED=1 VIBRAROVER_MODE=int8 webots --batch --mode=fast --no-rendering --stdout --stderr simulation/worlds/VibraRover_Six_Blocs.wbt
```

## Vérifier en local

- `python -m unittest discover -s tests -v` vérifie les fenêtres, l'odométrie, les virages prioritaires et la tentative des deux côtés. Les vecteurs TFLite sont aussi vérifiés si un runtime compatible est disponible.
- Les tests Webots peuvent être rejoués avec `VIBRAROVER_TEST=1` et `VIBRAROVER_MODE=demo` ou `int8`. Par exemple sous Linux, `VIBRAROVER_TEST=1 VIBRAROVER_MODE=demo webots --batch --mode=fast --no-rendering --stdout --stderr simulation/worlds/VibraRover.wbt`.
- Pour valider les journaux du scénario de seconde tentative, exécuter `python tests/check_webots_run.py simulation/logs --retry` après un parcours complet dans le second monde. Pour le monde principal, omettre `--retry`.
- Pour les journaux du monde avec trou, utiliser `python tests/check_webots_run.py simulation/logs --hole`.
- Pour vérifier le scénario combiné, lancer le monde avec `VIBRAROVER_TEST_COMBINED=1` et `VIBRAROVER_TEST=1`, puis vérifier les journaux avec `python tests/check_webots_run.py simulation/logs --combined`.

- Pour vérifier le parcours modifiable avec trou rond, lancer son monde avec `VIBRAROVER_TEST_COMBINED=1` et `VIBRAROVER_TEST=1`, puis utiliser `python tests/check_webots_run.py simulation/logs --compact`.
- Pour un scénario sans passage, lancer avec `VIBRAROVER_TEST=1 VIBRAROVER_TEST_COMBINED=1 VIBRAROVER_TEST_NO_ROUTE=1` et vérifier les journaux avec `--compact --blocked`.
