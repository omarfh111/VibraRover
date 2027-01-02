# Câblage Uno R3 · simulation Wokwi avec eye

Ce brochage est celui du sketch VibraRoverUno avec capteur vertical simulé. Pour Damacia V3, utiliser le [projet Wokwi final](damacia/README.md). Pour le rover physique, suivre exclusivement le [guide RoverDrive](../temps_reel/ROVER.md). D4 et D2 y sont réservées à la liaison avec l’ESP32.

| Élément | Arduino / alimentation |
|---|---|
| HC-SR04 | VCC → 5 V, GND → masse, TRIG → D4, ECHO → D2. Les entrées de l'Uno sont en logique 5 V, contrairement à celles de l'ESP32. |
| MPU‑6050 / GY-521 | SDA → A4, SCL → A5, GND → masse, AD0 à 0 si la carte n'a pas déjà cette configuration. Adresse 0x68. |
| TB6612FNG canaux A/B | VCC logique → 5 V Uno, STBY → D12, PWMA → D5, PWMB → D6, AIN1 → D7, AIN2 → D8, BIN1 → D9, BIN2 → D10. |
| Sorties moteurs | AO1/AO2 → moteur gauche, BO1/BO2 → moteur droit. Vérifier la polarité avant de poser le rover au sol. Inverser les deux fils d'un moteur si sa marche avant est inversée. |
| LED de rugosité | LED intégrée `L`, D13. |
| Alimentation réelle | USB 5 V pour l'Uno. Bloc **4×AA pour VM du TB6612FNG**, pas depuis la broche 5 V de l'Uno. Relier les masses Uno, capteurs, TB6612FNG et bloc moteur. |

Le dessin Wokwi ne vérifie ni le courant ni les niveaux électriques du vrai module. Vérifier la référence du GY-521 disponible et ses résistances de tirage I²C. Utiliser un décalage de niveau I²C si le module ne documente pas la compatibilité avec les signaux Uno 5 V. Le MPU-6050 nu n'est pas un composant 5 V.

Le seuil logiciel est 20 cm avec tolérance de quantification du chrono. Le sketch coupe la commande de traction sur obstacle, perte d'écho ou panne IMU. Mesurer la distance de freinage du vrai châssis avant de retenir la vitesse.

## Option trou — capteur VL53L0X vers le bas

Dans Wokwi, le bloc `eye` logique utilise le 5 V pour l'alimentation et XSHUT, la masse commune, SDA **A4** et SCL **A5**. Le MPU‑6050 (0x68) et la simulation VL53L0X (0x29) partagent ce bus.

Sur une vraie Uno, monter **un module VL53L0X avec alimentation et logique compatibles 5 V** ou utiliser une adaptation appropriée. Suivre le brochage réel du module : **ne pas raccorder XSHUT au 5 V** en copiant le dessin Wokwi. De nombreux modules l'ont déjà tiré au niveau correct sur la carte. Le firmware de cette simulation ne contient qu'un sous-ensemble de registres du capteur logique Wokwi : pour le vrai module, remplacer cette partie par un pilote VL53L0X adapté.

Placer le capteur vers le bas en avant des roues, mesurer la distance au sol normal, puis déterminer le seuil et la vitesse à partir des essais physiques. Un seul capteur ne couvre pas forcément les deux lignes de roulage. Une mesure absente ne confirme pas un trou ; cette démo traite la mesure absente comme un état qui impose l'arrêt.
