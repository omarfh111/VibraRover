# Pilotage du rover avec la caméra du téléphone

Le téléphone envoie la vidéo au PC. Le PC calcule la vision, la fusion et les consignes de roues. Les mesures et les commandes passent par Wi-Fi entre le PC et l’ESP32, puis par UART entre l’ESP32 et l’Uno. L’Uno peut suspendre la traction indépendamment du PC. Le mode simulation reste accessible par les anciens lanceurs.

## Préparation

Utiliser le brochage ci-dessous pour RoverDrive. Le [comparatif des montages](../docs/MATERIEL.md#quel-montage-utiliser) distingue les deux simulations Wokwi, dont le sonar occupe les broches UART du rover physique.

Couper les piles des moteurs et surélever les deux roues. Conserver le câblage validé. La voie B est la roue gauche, la voie A la roue droite inversée. Le montage n’a pas de retour de vitesse. Les PWM appliqués correspondent aux sorties commandées par l’Uno.

| Module | Broches Uno |
|---|---|
| TB6612FNG | STBY D10, gauche PWM D5 / IN D8 D9, droite PWM D3 / IN D6 D7 |
| HC-SR04 | TRIG D11, ECHO D12 |
| MPU à l’adresse 0x68 | SDA A4, SCL A5, identifiant accepté 0x70 ou 0x68 |
| ESP32 via convertisseur V01 | D4 TX vers GPIO16 RX2, D2 RX depuis GPIO17 TX2, 38400 bauds |
| VL53L0X optionnel | Bus I²C partagé à l’adresse 0x29, module adapté au montage |

1. Ouvrir [RoverDrive.ino](../uno/arduino/RoverDrive/RoverDrive.ino) avec les quatre fichiers .h dans le même dossier. Sélectionner Arduino Uno et son port, précédemment COM3. Téléverser. Le moniteur USB à 115200 bauds indique la distance avant en mm, le terrain, les PWM et l’état du lien UART. Le pilote configure le MPU à ±2 g et 100 Hz.
2. Brancher l’ESP32 au PC avec un câble de données et sélectionner ESP32 Dev Module et son propre port, précédemment COM4. Téléverser [RoverBridge.ino](../uno/arduino/RoverBridge/RoverBridge.ino). La compilation a été vérifiée avec le cœur Espressif 3.3.13.
3. Ouvrir le moniteur de l’ESP32 à 115200 bauds avec **Newline**. Appuyer sur EN si le début du message manque. Au premier démarrage, envoyer le nom du Wi-Fi 2,4 GHz puis son mot de passe sur une deuxième ligne. Les valeurs sont mémorisées sur la carte. Garder la clé privée de 32 caractères hexadécimaux et l’adresse IPv4 affichées. Éviter les captures du moniteur. Envoyer `RESETWIFI` pour changer le réseau et renouveler la clé.
4. Connecter PC, ESP32 et téléphone sur le même réseau local privé. Vérifier que les clients peuvent communiquer entre eux. Lancer IP Webcam et cadrer la voie devant le rover. Dans le dépôt, ouvrir [Demarrer_Rover.cmd](../Demarrer_Rover.cmd). Renseigner l’URL du flux, l’IP de l’ESP32 puis la clé privée. Le PC envoie les requêtes sur UDP 4210. Les messages de télémétrie et de commande portent une signature HMAC-SHA256. Le flux vidéo HTTP reste en clair.
5. Pour le premier essai, appuyer sur **Entrée** au choix du mode. La traction reste désarmée. Faire varier la distance d’un carton, vérifier la valeur en mm et les cadres de vision. Les mesures absentes sont signalées. Un terrain calculé à l’arrêt ne valide pas la classification en mouvement.

### Vérifier la voie en observation

Cliquer dans la fenêtre VibraRover pour utiliser le clavier ou cliquer sur les boutons du bas. **P** enregistre le tableau de bord, même en pause. Le bandeau indique le nom du fichier ou la raison du refus d’une commande. Si l’image est inversée, **V** la tourne de 180° avant la détection, désarme les moteurs et relance la vérification de la voie. Cette orientation vaut pour la session en cours. Vérifier que le sol est en bas de l’image. **C** devient vert lorsque la confirmation est disponible. Seul le clavier permet de demander la traction avec **A** en mode de conduite.

Le lecteur IP Webcam utilise la longueur de chaque JPEG du flux HTTP `/video`. En cas de coupure ou de trame incomplète, il abandonne l’image et réessaie automatiquement. La colonne `erreur_camera` du journal indique les interruptions. **IMAGE TROP SOMBRE** signifie que des images arrivent mais que la partie basse est trop sombre. Dégager l’objectif et cadrer un sol éclairé. Si le réseau sature en 1080p, essayer 1280 × 720 puis refaire le calibrage avant un essai en mouvement.

Même si un arrêt du sonar ou une perte de télémétrie survient en même temps, une image récente signalant un danger central verrouille la marche avant. Après un danger central, la fenêtre indique **AVANCE VERROUILLEE**. Stabiliser le téléphone et vérifier que la distance avant reste affichée. Le compteur avance sur cinq images distinctes, récentes et dégagées. Une image périmée impose immédiatement l’arrêt. Si elle a déjà été analysée à temps, le compteur peut attendre brièvement l’image suivante, avec un écart maximal de 250 ms entre les images. Une nouvelle image reçue trop tard ou une perte d’écho réinitialise le compteur.

À **5/5  C si voie libre**, inspecter la voie puis appuyer sur **C** dans la fenêtre du rover uniquement si le passage est dégagé. Après cinq nouvelles images valides, **VOIE LIBRE** indique une proposition d’avance. En observation, les commandes restent nulles. Si **OUVERTURE / REBORD** persiste, appuyer sur **P** pour enregistrer la vue annotée dans `temps_reel/logs/captures` et examiner la zone encadrée.

## Vérifier les arrêts

Pour vérifier les roues sur un support stable, garder les deux roues en l’air et sélectionner **FLAT**. Orienter le sonar perpendiculairement à une surface plane à environ un mètre. Une perte d’écho impose trois mesures consécutives d’au moins 300 mm avant la reprise. Le vert **PRET** indique les directions disponibles. Quand le côté choisi est prêt, alimenter les moteurs puis appuyer brièvement sur **J** pour tourner à gauche (roue droite seule) ou **L** pour tourner à droite (roue gauche seule). La demande dure au maximum 0,5 s côté PC, à 85 PWM maximum. Elle s’annule si la voie devient indisponible. Une demande refusée ne se déclenche jamais plus tard. Attendre une seconde entre deux essais. **E** coupe la commande. Couper les piles après le test.

- En observation, roues surélevées et moteurs hors tension, approcher une cible plane jusqu’à lire entre 20 et 25 mm. Vérifier que le tableau de bord affiche **OBSTACLE <= 25 MM**. Si la mesure disparaît, vérifier **ECHO PERDU**. Éloigner ensuite la cible au-delà de 300 mm. Contrôler aussi la perte vidéo. Les PWM renvoyés par l’Uno doivent rester nuls.
- Pour tester la traction, relancer, saisir **FLAT** uniquement sur support roues libres ou sur piste plane surveillée, sans bord, trou ni escalier. Le mode **TOF** exige le télémètre inférieur. Le conducteur doit pouvoir couper les piles instantanément. Ne pas démarrer si l’état de la voie est incertain.
- Sur support, dégager le champ avec une cible au-delà de 300 mm et dans la portée du sonar. Allumer les piles. Attendre une direction proposée puis presser brièvement **A** dans la fenêtre OpenCV. Une autorisation dure au plus trois secondes côté PC. Chaque arrêt de la décision impose une nouvelle autorisation. **E** coupe la commande, **R** lève l’urgence sans autoriser la traction, **Espace** suspend, **Q** quitte. **C** confirme une voie après inspection visuelle lorsque le signal de danger a disparu.
- Vérifier séparément le sens des roues, l’arrêt sur E, sur obstacle frontal et sur perte de la vidéo ou du réseau. Faire chaque essai roues libres avant le sol. L’arrêt coupe le couple, les roues peuvent continuer sur leur lancée. Sur piste, mesurer la distance réelle d’arrêt avant toute augmentation de vitesse.
- Le journal local `temps_reel/logs/rover.csv` distingue les PWM proposés, demandés et appliqués. Si « ATTENTE ESP / UNO » persiste, vérifier l’adresse, la clé et le réseau. Sur l’Uno, `link=WAIT` signale un problème entre les cartes. Si « IMAGE PERIMEE » persiste, réduire la résolution ou la charge réseau et refaire le calibrage.

## Modèles et limites

| Modèle | Entrée réelle et usage |
|---|---|
| YOLOv8n ONNX | Images du téléphone sur le PC. OpenCV complète les détections pour les ouvertures et les rebords. |
| Terrain int8 | Fenêtres de 50 accélérations et PWM sur l’Uno, décalage de 25 mesures. |
| Obstacle int8 | Distance frontale et rapprochement sur cinq mesures. |
| Trou int8 | Distance vers le sol et variation sur trois mesures. Inactif avec le montage actuel. |
| Fusion JSON | Indices visuels, distances, terrain et rapprochement. Si le sol est absent, les deux branches possibles sont évaluées et la plus prudente est retenue. |

Les quatre fichiers .h de RoverDrive reprennent les exports du banc Uno. Le test de parité contrôle leur synchronisation. Le classifieur TFLite Webots utilise d’autres entrées et reste réservé à la simulation.

Sans télémètre inférieur, « Sol N/D » est attendu. Le signal visuel d’ouverture impose l’arrêt mais ne garantit pas la détection du vide. Pour activer l’arbre trou, monter un VL53L0X vers le bas, installer la bibliothèque Pololu VL53L0X (compilation vérifiée en 1.3.1), définir `USE_GROUND` à 1 dans le sketch Uno et recompiler. Les valeurs de démonstration supposent un sol nominal à 75 mm et une limite absolue à 135 mm. Revalider la géométrie, les seuils et le modèle sur des relevés physiques. Une défaillance du capteur installé interdit la traction, même en mode FLAT.

L’Uno et le PC coupent la traction si la mesure frontale est inférieure ou égale à **25 mm** ou si l’écho disparaît. L’Uno exige trois échos consécutifs d’au moins 300 mm pour lever ce blocage. Le [HC-SR04](https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf) a une portée minimale annoncée de 20 mm. Les 25 mm correspondent à la mesure qui déclenche la coupure. La distance parcourue ensuite dépend de la vitesse et du sol.

Les modèles de décision sont issus de données synthétiques. Le [calibrage](../vision/resultats/calibrage_20270101_163129/summary.csv) a mesuré un P95 de transport de 497 ms sans limitation. Pour un budget expérimental de 800 ms avec 120 ms réservées à la commande, le PC accepte au maximum 183 ms depuis le décodage. Cette estimation ne détecte pas une accumulation d’images anciennes dans le téléphone. Le P95 historique ne borne pas le délai réel.

## Contrôles logiciels

Depuis la racine, lancer `python -B -m unittest discover -s temps_reel`. Les deux variantes de RoverDrive peuvent être testées après compilation AVR avec `node uno/tests/test_drive.cjs chemin/vers/RoverDrive.ino.hex` et, pour la variante avec télémètre, l’option `--tof`. Ces tests demandent avr8js 0.21.0. Ils émulent les capteurs et le lien UART et ne valident pas le freinage physique.
