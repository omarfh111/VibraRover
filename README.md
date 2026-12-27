# VibraRover

Projet de robotique de l'équipe Damacia pour l'inspection de sols en intérieur. Le cahier des charges prévoit une classification vibratoire sur Arduino Uno R3. Le module de vision fonctionne sur un PC avec une webcam ou le flux d'un téléphone.

## Cahier des charges et matériel

- [Cahier des charges VibraRover V1](docs/Cahier_des_charges_VibraRover_Arduino_Uno_Damacia_V1.docx)
- [Fiche matériel](docs/MATERIEL.md) avec la nomenclature, le rôle des pièces et les extensions prévues
- [Branche d'intégration](https://github.com/omarfh111/VibraRover/tree/feat/vibrarover-temps-reel) avec le firmware Uno, les simulations Wokwi et Webots et le banc PC

## Module de vision sur PC

| Ressource | Contenu |
| --- | --- |
| [Notebook de validation](vision/Validation_VibraRover.ipynb) | Démonstration annotée, courbes d'entraînement, comparaison quantitative et vérifications |
| [Guide de vision](vision/README.md) | Installation Anaconda, simulation et essais avec webcam et téléphone |
| [Protocole expérimental](vision/PROTOCOLE.md) | Données, affinage, calcul des métriques et essai sur piste réelle |
| [Résultats mesurés](vision/resultats/metriques.json) | Précision, rappel, F1, faux positifs, faux négatifs et latence par modèle |

Sur 50 images de test synthétiques, YOLOv8n affiné obtient un F1 macro de **0,992**, contre **0,923** pour le prototype hybride YOLOv8n COCO + OpenCV et **0,929** pour OpenCV seul. Le modèle affiné retrouve les 70 cibles annotées, avec une fausse détection et une latence médiane de 19,6 ms sur le CPU du test. La validation sur des vidéos de piste réelle reste à réaliser.

L'Arduino est prévu pour traiter les vibrations du MPU-6050 et commander les moteurs via le TB6612FNG. Le HC-SR04 garde le rôle d'arrêt frontal à 20 cm ou moins. Le prototype de vision affiche des alertes visuelles sur le PC. Le firmware Arduino et sa simulation Wokwi sont hors du périmètre de ce module.
