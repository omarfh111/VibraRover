# Maintenance du rover

## Vérifier les capteurs et les roues

Le croquis [RoverSensors.ino](arduino/RoverSensors/RoverSensors.ino) utilise directement le HC-SR04 et l’accéléromètre MPU6500 ou MPU6050. Il reprend le [câblage du rover](../temps_reel/ROVER.md#préparation).

1. Fermer le tableau de bord avec **Q**, couper les piles des moteurs et surélever les deux roues. Vérifier que le module MPU est à plat, axe Z vertical.
2. Téléverser le croquis sur l’Uno par USB. Ouvrir le moniteur série à **115200 bauds** et sélectionner **Newline**.
3. Orienter le sonar vers un mur à 1 m, voie dégagée. Vérifier que la mesure correspond et que **READY F/J/L** apparaît après trois échos consécutifs entre 300 et 4 000 mm. Avant d’alimenter les moteurs, approcher une cible plane jusqu’à lire entre 20 et 25 mm sur la ligne **SONAR**. Vérifier **STOP TOO CLOSE**, puis reculer la cible au-delà de 300 mm et attendre **READY F/J/L**.
4. Sur support stable, allumer les piles et envoyer une lettre à la fois. **J** actionne la roue droite pendant 0,4 s pour tourner à gauche. **L** actionne la roue gauche pendant 0,4 s. **F** entraîne les deux roues pendant 1 s. **E** arrête le mouvement. Couper les piles après l’essai.

Le programme coupe la traction à 25 mm ou moins, en cas de perte du MPU, de forte inclinaison ou de défaut de mesure. Après une détection proche, il faut trois mesures consécutives à 300 mm ou plus pour débloquer le rover. Une perte d’écho ne lève pas ce blocage. Les commandes ponctuelles du moniteur série exigent un écho valide. Pour revenir au pilotage par le PC, téléverser de nouveau **RoverDrive** sur l’Uno.

### Vérification du HC-SR04

Le croquis espace les impulsions sur D11 d’au moins 80 ms et chronomètre la réponse sur D12. Il multiplie la durée de l’écho en microsecondes par 10, divise par 58 et arrondit au millimètre le plus proche. La ligne **SONAR** indique la valeur brute et la durée du dernier écho. **Front** affiche la médiane des trois dernières mesures consécutives à partir de 300 mm. Une valeur inférieure à 300 mm ou un écho manquant efface cet historique. L’arrêt à 25 mm utilise toujours la mesure brute.

Après 26 ms, la distance est inconnue. Le programme attend le retour de D12 à l’état bas puis 8 ms avant de réessayer. La surveillance du MPU et des touches continue. Si D12 reste haut 210 ms après le déclenchement, le pilote coupe la traction. Une mesure valide expire toujours après 140 ms.

Moteurs hors tension, placer une surface plane à 50 cm de la face avant des deux transducteurs et vérifier que l’écho dure environ 2 900 µs. Refaire le test à 20 cm, puis à 50 cm. Les colonnes `raw_mm`, `echo_us` et `echo_result` du journal donnent les mesures brutes. Une durée nulle indique qu’aucune impulsion complète n’a été mesurée.

| Code | Interprétation |
|---|---|
| OK | Impulsion complète dans la plage de mesure |
| HIGH | D12 haut avant déclenchement ou toujours haut après 210 ms, traction coupée |
| NO_RISE | Aucun front montant détecté |
| TIMEOUT | Impulsion inachevée après 26 ms |
| NEAR / FAR | Écho hors plage, sous 2 cm ou au-delà de 4 m |

### Commandes au clavier sous Windows

Conserver le câblage physique et le câble USB de l’Uno. Après le téléversement de **RoverSensors**, fermer le moniteur série et ouvrir [Demarrer_Clavier.cmd](../Demarrer_Clavier.cmd). La connexion à COM3 est automatique. Appuyer sur **Entrée** pour réessayer. Pour un autre port, exécuter `powershell.exe -NoProfile -STA -File .\uno\RoverKeyboard.ps1 -Port COM5 -Connect` depuis la racine du dépôt en remplaçant COM5 par le port de l’Uno.

Garder la fenêtre active et maintenir une seule flèche. **↑** avance, **←** tourne à gauche, **→** tourne à droite et **↓** recule avec une puissance limitée à 145/255. Vérifier derrière le rover avant de reculer, car il ne possède aucun capteur arrière. Relâcher la touche ou appuyer sur **Espace** ou **E** pour arrêter. **Échap** arrête et ferme la fenêtre. La perte de focus commande un arrêt. Sans renouvellement de la commande pendant 250 ms, l’Uno coupe la traction. Après un arrêt de sécurité, relâcher puis appuyer de nouveau.

**MANUAL NO ECHO** autorise la conduite manuelle sans mesure de distance. L’absence d’écho ne garantit pas une voie libre. Surveiller directement le trajet, sur sol plat et dégagé, loin des bords. Couper les piles des moteurs avant toute intervention.

### Réglage par Wi-Fi

Le PC échange des messages signés sur UDP 4210 avec **RoverBridge**. L’ESP32 transmet les commandes à **RoverSensors** par le V01 sur D2 et D4. Le même clavier, les capteurs et le journal CSV restent disponibles. La distance et l’état accompagnent chaque trame. Les détails des roues, de l’inclinaison et de l’écho alternent sur trois trames.

1. Pour préparer une nouvelle carte, installer **RoverBridge** sur l’ESP32 et configurer le Wi-Fi privé 2,4 GHz comme indiqué plus bas. Conserver son adresse IP et la clé d’appairage hors du dépôt. Sur l’Uno, compiler **RoverSensors** avec `ROVER_WIFI=1` en modifiant la valeur dans le croquis ou via `-DROVER_WIFI=1`. Conserver `KeyboardBridge.h` avec le croquis. La valeur 0 rétablit le mode USB après téléversement.
2. Couper les piles des moteurs. Brancher chaque carte par son propre port USB à une sortie 5 V de la batterie externe. Garder le câblage V01, les masses communes et les piles sur le circuit moteur. Ne pas relier les deux sorties 5 V entre elles. Ne pas alimenter une même carte par deux entrées.
3. Sur le même réseau, ouvrir [Demarrer_Clavier_WiFi.cmd](../Demarrer_Clavier_WiFi.cmd). Saisir l’IP de l’ESP32 et la clé privée de 32 caractères hexadécimaux. La clé reste en mémoire pour cette session. Après une coupure, relâcher toutes les touches et appuyer sur **Entrée** une fois le réseau rétabli. Si l’adresse a changé, relancer avec la nouvelle IP.
4. Attendre **READY**, vérifier la distance et les PWM à zéro. Le démarrage attend une réponse de l’Uno à une requête sans mouvement. Tester d’abord roues surélevées. Le relâchement commande l’arrêt. L’Uno coupe aussi la traction si la commande de maintien cesse pendant 250 ms. Après un redémarrage, refaire les calibrages éventuels.

En Wi-Fi, le clavier renouvelle le maintien tant que la touche est enfoncée et que la fenêtre reste active. L’application réessaie un départ pendant 165 ms au maximum. L’Uno accepte ce départ une seule fois. Après un arrêt de sécurité, relâcher la touche avant de la presser de nouveau. La puissance augmente pendant les 100 premières millisecondes en marche avant et en virage pour limiter les secousses.

Pour vérifier le transport sur le PC, exécuter `python uno/tests/test_wifi_keyboard.py`. Le test utilise uniquement l’adresse de boucle locale et simule des pertes de paquets, un blocage de l’interface et un arrêt sur inclinaison. Les intervalles entre lignes du journal mesurent la réception de télémétrie. Le délai entre une touche et la rotation réelle des roues demande une mesure séparée.

### Calibrage des roues

Sur sol plat, faire de courtes avances avec **↑** le long d’une ligne droite. À l’arrêt, régler la puissance par pas de 5 entre 100 et 255 en Wi-Fi ou entre 100 et 200 en USB. **1 / 2** diminuent ou augmentent la roue gauche et **3 / 4** la roue droite. Si le rover dévie vers la gauche, réduire la roue droite avec **3**. S’il dévie vers la droite, réduire la roue gauche avec **1**. Répéter le même essai après chaque correction.

**0** ou un redémarrage de l’Uno rétablit 255 par roue en Wi-Fi et 160 en USB. Pour le virage à droite, la roue gauche reçoit 40 de plus, avec un plafond de 255 en Wi-Fi et de 220 en USB. Le fichier local `temps_reel/logs/wheels_*.csv` conserve les commandes et les échantillons de télémétrie. Les valeurs PWM indiquent les consignes du pilote. La vitesse réelle des roues reste à mesurer.

### Assistance en pente

Couper l’alimentation des moteurs et laisser l’Uno branché en USB. Sur sol horizontal, appuyer sur **C** et attendre une seconde sans bouger. Au message demandant de lever l’avant, incliner le rover de 10 à 20° vers le haut sans le pencher sur le côté. Appuyer sur **N** et maintenir la position une seconde. Reposer le rover à plat lorsque la fenêtre le demande. Vérifier que **IDLE** apparaît avec un angle proche de zéro et que l’angle devient positif en levant l’avant. **X** désactive l’assistance. Refaire le calibrage après chaque redémarrage de l’Uno.

Le programme combine l’accéléromètre et le gyroscope pour estimer l’inclinaison. En ligne droite, il applique environ 3 points PWM par degré au-delà de ±3°, dans la limite de +30 en montée et −40 en descente. En marche avant, le plafond est de 255 en Wi-Fi et de 210 en USB. Le réglage Wi-Fi initial utilise déjà la pleine puissance. Pour garder une marge en montée, réduire les deux consignes sur sol plat. En marche arrière, le plafond reste fixé à 145. Les virages conservent leurs réglages et le repos coupe les moteurs. Les colonnes `pitch_tenths_deg` et `pwm_delta` enregistrent l’angle en dixièmes de degré et la correction. La vitesse réelle reste inconnue sans codeurs. La réduction de puissance ne garantit ni le freinage ni le maintien en pente.
