# VibraRover · banc électronique Wokwi, sans simulation 3D

Le montage teste l'ESP32-S3, le branchement I2C du MPU-6050 et l'exécution du même arbre de décision que dans Webots. Les deux potentiomètres remplacent les télémètres de distance pour injecter des valeurs contrôlées. Les LED représentent les états de sortie. Ce banc ne simule ni les vibrations du châssis, ni les moteurs, ni le module TB6612FNG ou VL53L0X réel.

## Démarrer

1. Ouvrir un [nouveau projet Wokwi ESP32-S3](https://wokwi.com/projects/new/esp32-s3).
2. Copier le contenu de `VibraRoverBanc/VibraRoverBanc.ino` dans l'onglet `sketch.ino`.
3. Remplacer le contenu de l'onglet `diagram.json` par `VibraRoverBanc/diagram.json`.
4. Créer un fichier `hazard_tree.h` dans le projet avec son contenu. Démarrer la simulation, puis ouvrir le moniteur série si nécessaire.
5. Manipuler les potentiomètres. Celui du haut règle la distance vers l'avant, celui du bas règle la distance verticale vers le sol. Les valeurs exactes sont imprimées en millimètres. Remettre le potentiomètre du sol à une valeur basse pour tester à nouveau l'obstacle horizontal.

| Télémètre avant | Capteur vers le sol | Résultat |
|---:|---:|---|
| 600 mm | 75 mm | `LIBRE` / LED verte |
| 120 mm | 75 mm | `OBSTACLE` / LED rouge |
| 600 mm | 250 mm | `TROU` / LED bleue |
| 120 mm | 250 mm | `TROU` / LED bleue. Le trou est prioritaire. |

Broches de ce banc simulé. Potentiomètres sur ADC GPIO 4 et 5, MPU-6050 sur GPIO 8 (SDA) et 9 (SCL), LED sur GPIO 16, 17 et 18 via 220 Ω. Le firmware indique si le MPU-6050 répond en I2C. Il ne reconstruit pas les vibrations à partir de ce capteur et ne mesure pas la latence réelle sur carte.
