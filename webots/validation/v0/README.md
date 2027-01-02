# Essais Webots V0

Ces deux essais historiques proviennent de VibraRover_V0.rar. Les vibrations sont synthétiques. Les mondes de la V0 sont identiques aux trois mondes correspondants de la version actuelle, mais le contrôleur et le modèle ont évolué. Les fichiers du modèle de cette archive restent ici, séparés du [modèle courant](../../simulation/model).

| Essai | Observation dans le journal |
| --- | --- |
| [Arrêt frontal](essai_webots_int8.csv) | À 26,67 s, le rover indique ARRET OBSTACLE à 0,179 m. Vitesse demandée nulle. |
| [Contournement du trou](trou/events.csv) | Déport à gauche à 26,87 s, retour à 40,85 s et arrêt à l’arrivée à 54,33 s. |

![Capture Webots à l’arrêt devant le bloc](Webots_int8_arret.jpg)

Le journal IMU continue à enregistrer le rover immobile après l’arrivée, jusqu’à 175,69 s. La durée du trajet provient du dernier événement du contrôleur.

Depuis la racine du dépôt, vérifier les trois journaux du second essai avec la commande suivante.

```sh
python webots/tests/check_webots_run.py webots/validation/v0/trou --hole
```

Le [bilan du modèle](metrics.json) porte sur 260 fenêtres de test simulées. Les vecteurs de référence sont associés au fichier TFLite de ce dossier. Les tests Webots les rejouent si un interpréteur compatible est installé.
