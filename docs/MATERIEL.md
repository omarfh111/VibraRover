# Matériel du VibraRover

Le VibraRover est un véhicule à deux roues motrices pour l'inspection de sols en intérieur. Le montage de base mesure les vibrations et la distance frontale. Les extensions ajoutent la mesure vers le sol et une liaison avec le PC sans câble pendant le déplacement.

## Quel montage utiliser

| Montage | HC-SR04 TRIG / ECHO | STBY | PWM gauche / droite | Arrêt frontal et reprise |
| --- | --- | --- | --- | --- |
| [Damacia V3, Wokwi final](../uno/damacia/README.md) | D4 / D2 | D12 | D5 / D6 | ≤ 20 cm, reprise à partir de 23 cm |
| [Wokwi avec capteur eye](../uno/CABLAGE.md) | D4 / D2 | D12 | D5 / D6 | ≤ 20 cm, reprise à partir de 23 cm |
| [RoverDrive physique](../temps_reel/ROVER.md) | D11 / D12 | D10 | D5 / D3 | ≤ 25 mm, déblocage après trois échos consécutifs à 300 mm ou plus |

Sur RoverDrive, D4 et D2 assurent la liaison UART avec RoverBridge. Ne pas y brancher le sonar de la maquette Wokwi. La voie B pilote la roue gauche et la voie A la droite inversée. Le banc Wokwi final injecte les mesures du sol par commande série. La variante eye simule le VL53L0X. Sur le rover physique, cette mesure nécessite le module, son étalonnage et la compilation avec `USE_GROUND=1`.

Le [cahier à cinq modèles](VibraRover_Cahier_5_modeles.docx) conserve les objectifs initiaux de l’ESP32-S3 et des encodeurs. La version RoverDrive utilise un Uno et une passerelle ESP32 sans retour de vitesse. Les chiffres de mémoire du sketch historique ne mesurent pas le firmware RoverDrive.

## Montage prévu au cahier des charges initial

| Qté | Composant | Fonction |
| ---: | --- | --- |
| 1 | Arduino Uno R3 (ATmega328P) | Lit les capteurs, traite les vibrations et commande le mouvement. |
| 1 | MPU-6050 sur module GY-521 | Mesure l'accélération du châssis. Il se fixe au châssis pour capter ses vibrations. |
| 1 | Capteur ultrason HC-SR04 | Mesure la distance devant le rover. Le seuil d'arrêt logiciel prévu est de 20 cm. |
| 1 | Module TB6612FNG | Pilote les deux moteurs DC. |
| 1 | Châssis 2WD | Kit comprenant deux motoréducteurs DC, deux roues, une roulette libre et la visserie. |
| 1 | Porte-piles et quatre piles AA | Alimentation des moteurs via le TB6612FNG. |
| 1 | Batterie USB 5 V | Alimentation de l'Uno en déplacement. |
| 1 | Câble USB de données pour l'Uno | Téléversement du firmware et lecture du journal série sur le banc. |
| 1 lot | Fils, connecteurs et fixations | Liaison des modules et fixation au châssis. |

La LED intégrée à l'Uno sert à signaler un terrain rugueux. Les capteurs et le pilote partagent une masse commune. Vérifier les niveaux logiques du module GY-521 choisi et la tension nominale des motoréducteurs avant le câblage. La mesure du freinage réel reste à faire. [Cahier des charges V1](Cahier_des_charges_VibraRover_Arduino_Uno_Damacia_V1.docx) · [Documentation Uno R3](https://docs.arduino.cc/hardware/uno-rev3/) · [Fiche TB6612FNG](https://toshiba.semicon-storage.com/info/TB6612FNG_datasheet_en_20141001.pdf?did=10660&prodName=TB6612FNG)

## Extensions pour la vision et les dépressions

| Qté | Composant | Fonction et état |
| ---: | --- | --- |
| 1 | Module ToF VL53L0X prévu pour une interface compatible 5 V | Mesure la distance au sol devant les roues. Le capteur est simulé dans Wokwi. Le vrai module demande un pilote I²C et une calibration physique. |
| 1 | ESP32 DevKitC ou équivalent | Passerelle Wi-Fi RoverBridge entre le PC et l'Uno. |
| 1 | Adaptateur de niveau UART 5 V ↔ 3,3 V | Adapte les lignes TX/RX entre l'Uno et la passerelle ESP32. |
| 1 | Câble USB adapté à l'ESP32 | Programmation et alimentation de la passerelle par sa prise USB. |
| 1 | Téléphone et support orientable | Filme la piste et envoie le flux vidéo au PC par Wi-Fi. |
| 1 | PC avec Anaconda | Exécute la vision, la fusion des observations et les simulations. |
| 1 | Réseau Wi-Fi local | Relie le PC, le téléphone et la passerelle. |

Pour la version Wi-Fi, prévoir une alimentation USB 5 V adaptée aux deux cartes embarquées. Le PC reçoit la vidéo du téléphone et calcule une décision. L'Uno conserve les arrêts prioritaires liés aux capteurs locaux. L’équipe a testé la liaison Wi-Fi, la commande des moteurs et le contournement sur piste avec IP Webcam. Les tests sur PC et en émulation AVR vérifient la coupure à 25 mm. Le télémètre inférieur reste optionnel et la distance de freinage reste à quantifier. [Montage physique RoverDrive](../temps_reel/ROVER.md) · [Guide ESP32 DevKitC](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html) · [Fiche VL53L0X](https://www.st.com/resource/en/datasheet/vl53l0x.pdf)
