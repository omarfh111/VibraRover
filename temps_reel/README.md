# Banc de décision temps réel

Ouvrir **Demarrer_Simulation.cmd** à la racine du dépôt. Le lanceur utilise l'environnement Anaconda `tp_yolo` s'il existe. Dans un autre environnement Python 3.10 ou supérieur, installer `opencv-python` et `numpy` puis exécuter la même commande depuis la racine.

```bat
python temps_reel/simuler.py
```

Le banc dure 18 secondes de temps simulé. La caméra affiche des images de synthèse, les capteurs suivent un scénario et le déplacement est calculé à partir du PWM simulé. Le panneau indique la décision, sa source, le PWM et la distance parcourue. **Espace** met en pause, **R** recommence et **Q** quitte en écrivant le CSV dans `temps_reel/logs/banc.csv`.

| Phase | Résultat attendu |
| --- | --- |
| Sol lisse puis rugueux | PWM normal puis réduit et LED rugosité |
| Approche du bloc puis passage sous 20 cm | Ralentissement par l'arbre, puis PWM 0 imposé par le capteur frontal |
| Augmentation de la distance au sol à 115 mm | Arrêt par l'arbre trou alimenté par la série de trois mesures |
| Distance au sol de 150 mm | Arrêt par seuil direct même si la caméra se trompe |
| Perte du sol puis perte de l'écho frontal | Arrêt local, puis reprise lorsque les mesures redeviennent valides |
| Ouverture visible avec sol mesuré normal | Prudence à PWM réduit. Après expiration de l'avis caméra, les capteurs locaux permettent la marche |
| Fin | PWM 0 et parcours terminé |

L'arbitrage est déterministe. Le banc relit les tableaux int8 des en-têtes du firmware. Une alerte caméra fraîche ralentit le rover. La caméra ne peut pas lever un arrêt local. La simulation utilise les données brutes synthétiques exportées par le notebook Uno, avec sept caractéristiques et une fenêtre de 50 mesures à 100 Hz qui avance de 25 mesures. Le TFLite de Webots attend dix caractéristiques et conserve son propre pipeline. Webots simule les virages et le contournement en 3D dans son modèle physique. Ce banc PC simule les arrêts et les reprises en ligne droite, sans piloter les moteurs physiques.

## Rejouer les tests

```bat
python -m unittest discover -s temps_reel -v
python temps_reel/simuler.py --sans-fenetre
```

Les tests rejouent les 192 vecteurs de terrain et les deux séries de 900 vecteurs d'obstacle et de trou provenant du firmware. Ils vérifient également l'ordre des décisions locales, la perte des données caméra et le parcours complet. Le [guide Webots](../webots/README.md) décrit les tests de navigation et de parité TFLite. Le [guide Uno](../uno/README.md) décrit la compilation et les tests d'émulation du firmware.
