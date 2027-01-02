# Damacia V3 · simulation Wokwi finale

L’archive Damacia V2 contient cette révision V3. Elle est indépendante du [banc à capteur eye](../README.md) et du [rover physique RoverDrive](../../temps_reel/ROVER.md). Les deux projets Wokwi ci-dessous se lancent séparément. Aucun ne commande le rover réel.

## Uno

Créer un projet Arduino Uno vierge. Dans [wokwi/](wokwi), copier les deux onglets sketch.ino et diagram.json. Ajouter quatre Custom Chips en C nommées exactement `wheel`, `bridge`, `power` et `relay`. Pour chacune, copier les fichiers .chip.c et .chip.json correspondants. Le sketch contient les en-têtes des modèles.

Laisser le MPU immobile, régler le HC-SR04 et attendre une seconde entre deux actions. Envoyer les lettres minuscules dans le moniteur série à 115200 bauds. Les scénarios restent actifs jusqu’à la commande `c` ou au redémarrage.

| Test | Observation attendue |
| --- | --- |
| 60 cm puis 30 cm | ROULE à 155 puis APPROCHE avec PWM plafonné à 95 |
| 15 cm puis 21 cm puis 60 cm | OBSTACLE, maintien de l’arrêt, reprise après dégagement |
| h puis c | Injection de 75, 75, 115 mm, TROU et PWM nul, puis fin du test |
| v à 60 cm puis 28 cm | Objet simulé, ralentissement puis VERIF et arrêt |
| c puis 60 cm puis j puis g | Ouverture sans profondeur, VERIF puis RALENTIR avec sol simulé à 75 mm |
| k puis n puis c | Rebord, image libre puis retour aux mesures du montage |

Les trames S donnent le sol, le PWM, la distance et les temps en µs. Les trames M indiquent notamment APPROCHE ou STABLE. Le témoin RX du relais devient gris après une seconde sans trame S. Les entrées de fusion et de trou sont injectées. Il n’y a ni caméra ni télémètre vertical dans ce circuit. La vision YOLO reste sur PC.

## ESP32

Copier les trois fichiers de [wokwi-esp32/](wokwi-esp32) dans un projet ESP32 DevKitC. La boucle GPIO25 → GPIO16 émet ses propres trames de test à 115200 bauds. Le moniteur affiche DEMO et passe à live=false pendant la coupure. Ce câblage de simulation ne convient pas à RoverBridge.

## Vérification depuis la racine du dépôt

```sh
python uno/damacia/training/make_wokwi.py
git diff --exit-code -- uno/damacia/wokwi/sketch.ino uno/damacia/training/fusion_model.h
python uno/damacia/tests/test_models.py
g++ -std=c++11 uno/damacia/tests/test_link.cpp -o test_link
./test_link < uno/damacia/tests/physical.csv
```

Les deux dernières lignes utilisent Bash. Le générateur combine le gabarit .ino.in, les trois modèles Uno du dépôt et la fusion JSON du PC. Le test C++ vérifie les 1 800 vecteurs des deux arbres de danger et 1 728 cas de fusion. Le parseur ESP32 utilise 55 trames AVR simulées, malgré le nom historique physical.csv.

Les [résultats AVR8js](tests/avr.json), les [78 trames S](tests/avr.csv) et le [journal UART](tests/avr.csv.uart) proviennent de l’archive. Pour répéter le test, compiler une copie de wokwi/sketch.ino dans un dossier sketch pour arduino:avr:uno, installer avr8js 0.21.0 puis lancer `node uno/damacia/tests/test_avr_sim.cjs chemin/sketch.ino.hex sortie.csv --wokwi`. Pour les quatre composants compilés en WebAssembly, utiliser `node uno/damacia/tests/test_chips.cjs dossier_wasm`.
