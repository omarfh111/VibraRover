# Essai continu sur téléphone

Depuis la racine, créer un environnement Python 3.10 à 3.13 avec
`python -m venv .camera-env` puis lancer sous Windows
`.camera-env\Scripts\python -m pip install -r temps_reel/requirements.txt`.
Placer [le modèle COCO](../vision/PROTOCOLE.md#installation-et-fichiers)
dans `vision/models/yolov8n.onnx`. Utiliser le lanceur téléphone, ou définir
`VIBRAROVER_FUSION_SOURCE` dans l'environnement du processus et exécuter
`python temps_reel/simuler.py --continu --attente --csv temps_reel/logs/telephone.csv`
avec cet interpréteur. Éviter toute URL contenant des identifiants.

Le mode attente montre uniquement l'aperçu. **Espace** suspend ou reprend
l'analyse. **E** arrête les deux roues et **R** réarme après cet arrêt.
**C** confirme visuellement que le passage est libre après perte du danger.
**P** enregistre une capture locale sur demande, **Q** ou **Échap** quitte.
Le CSV et le dernier état JSON n'enregistrent aucune URL. Le CSV tourne
après 10 000 lignes et conserve une seule rotation. Les captures contiennent
l'image réelle. Conserver les sorties dans `temps_reel/logs/`, ignoré par Git.

Le terrain lisse est rejoué avec les échantillons de test à 100 Hz.
Les distances nominales simulées sont de 650 mm à l'avant et 75 mm au sol.
La distance affichée intègre la moyenne des deux PWM. La latence affichée
commence au décodage sur le PC, sans le transport ou le tampon du téléphone.

## Flux

La capture conserve uniquement la dernière image décodée et son heure monotone.
Le lecteur libère la caméra après une erreur, invalide immédiatement l'image
et réessaie après 250 ms, puis double le délai jusqu'à 4 s. Une nouvelle
connexion change de génération. Un lecteur bloqué peut prendre jusqu'à 5 s
avant de signaler la panne. La commande doit donc aussi vérifier l'âge de
l'image indépendamment du lecteur. Aucun flux n'est envoyé à un moteur.

## Détection mobile

Le traitement se fait avant les bandes de mise en page, à rapport de forme
constant, dans 640 × 480 pixels au plus. Les candidats sombres doivent être
compacts et présenter un contraste local avec leur pourtour visible. Les
ouvertures tronquées en bas peuvent être plus plates. Les contours superposés
issus de plusieurs seuils comptent une seule fois. Un objet saturé et compact
peut compléter les classes de YOLO. Les rebords sans contraste intérieur
ne suffisent plus pour conclure à un trou.

Sur une surface très colorée, un second passage mélange le gris et le
canal le plus lumineux pour reconstruire les contours autour d'un intérieur
inégalement éclairé. Il conserve les mêmes tests de forme et de contraste.
Pour les grandes ouvertures, un seuil d'Otsu sur la luminosité maximale
des canaux délimite une plage de seuils supplémentaires. Les contours
ainsi récupérés exigent un contraste local plus fort. Un petit fragment
sombre ne doit pas masquer la silhouette complète.
Une bande mince et rectiligne en bas de l'image est signalée comme limite
incertaine. Elle peut arrêter la commande sans être étiquetée comme trou.

En continu, YOLOv8n propose des obstacles indépendamment du nom de classe.
Entre 30 et 50 % de confiance, il faut une boîte assez grande et basse
dans l'image. Un tel candidat interrompt immédiatement la marche avant.
Un changement de position sans recouvrement suffisant (IoU inférieure à
0,40) relance la confirmation du virage sur trois images. Une région
verticale, compacte et colorée peut aussi signaler un grand obstacle
qui déborde en haut et en bas, même sans reconnaissance par YOLO.

Une ombre, un bord du décor ou un objet sombre peuvent encore tromper la
caméra. Une petite ouverture, une fente ou un trou peu contrasté peuvent
passer inaperçus. Aucun de ces tests ne mesure la profondeur.

## Commande simulée

Le superviseur conserve la priorité. Un arrêt impose immédiatement zéro
aux deux roues et annule la confirmation en cours. Les deux voies utilisent
la largeur visible entre les bandes sombres. Le repère central, les
rectangles de guidage et les marges de virage suivent ce même cadrage.
Une zone mal exposée ou un coin ambigu ne constitue pas une voie libre.
Si aucune voie ne convient, ou si le centre proche est dangereux, arrêt.

La simulation suppose que la largeur utile représente 700 mm de sol.
Le [modèle Webots](../webots/simulation/worlds/VibraRover_Obstacle_et_Trou.wbt)
donne 178 mm entre centres de roues, 27 mm par pneu et 196 mm de longueur
de châssis. La largeur hors tout simulée est donc de 205 mm. Selon la
position verticale du bas de chaque détection, l'espace nécessaire passe
linéairement de cette largeur à la diagonale du rectangle englobant
(environ 284 mm en bas de l'image). Chaque voie doit convenir à toutes
les détections. Le téléphone ne mesure ni la profondeur ni la largeur
réelle du sol. Cette approximation ne valide pas un trajet physique.

Les colonnes sombres contiguës aux bords latéraux sont déduites du passage
disponible. Si moins de la moitié de l'image reste visible, arrêt.
Si une bande gagne brusquement plus que la réserve de virage (différence
entre diagonale et largeur projetées), le simulateur s'arrête une seconde
puis exige une nouvelle confirmation sur plusieurs images. Une petite tache colorée dans une
bande exclue ne crée pas un second obstacle. Une bande sombre peut aussi
provenir d'un objet réel. Elle reste indisponible pour la manœuvre.
Chaque voie doit rester visible au premier plan, près du bas de l'image.

Une nouvelle direction demande trois images distinctes et la reprise en
ligne droite en demande cinq. Une faible différence de largeur conserve
le dernier virage si les deux côtés restent libres. En cas de changement,
le banc s'arrête pendant la confirmation. Après un danger latéral, la
marche avant exige aussi une seconde continue de visibilité dégagée.
Une ouverture dans les 14 % inférieurs ou tout danger recoupant les 30 %
centraux verrouille la marche avant. La perte du contour, une pause ou
une reconnexion ne lèvent pas ce verrou. Après cinq images dégagées, une
confirmation explicite de l'opérateur permet une nouvelle analyse.

Le suivi associe les boîtes par recouvrement spatial entre images distinctes.
Une détection qui change brusquement de position doit être confirmée à
nouveau. Une boîte disparue peut encore interdire un virage pendant deux
images, sans pouvoir déclencher une manœuvre. Un fragment incertain seul
ne suffit pas pour tourner. Si le verrou reste actif après la disparition
du danger, le tableau de bord indique deux voies inconnues jusqu'à la
confirmation visuelle. Le champ « vision » du journal décrit uniquement
les détections brutes de l'image courante.

Le centre des candidats doit se trouver dans la partie basse du champ.
Le filtre vérifie aussi que la majeure partie du pourtour est plus claire
que l'intérieur. Il distingue les petites cavités compactes des ombres
allongées. Un contour coupé sur un côté peut être classé « Rebord latéral »
si sa surface atteint 1,2 % de l'image, si son bas reste hors des 14 %
inférieurs et si son contour simplifié conserve au moins cinq sommets.
Ce critère de forme ne prouve pas la présence d'un trou. Le côté occupé
est bloqué. Le virage opposé exige trois images cohérentes, un centre
visible et une largeur suffisante sur la voie libre. La règle est symétrique.
Un trou et un rebord latéral qui se recouvrent suffisamment (IoU de 0,40
ou plus) peuvent représenter le même danger pendant le virage.
Un fragment trop petit ou un bord rectiligne reste incertain.
Une vue basse presque uniforme reste inconnue même si l’exposition est
correcte. Elle ne compte pas dans les cinq images de réarmement.
Une incertitude proche du centre arrête la commande. La couleur, les
contrastes et les distances en pixels ne prouvent pas qu'une voie est sûre.

## Évaluation locale

Depuis la racine, avec le modèle COCO et l'environnement ci-dessus, exécuter
`python -m unittest discover -s temps_reel -v`, puis
`python temps_reel/evaluate.py .validation/lot`.
Le dossier du lot doit contenir `images` et `labels`. Chaque image JPEG ou PNG
a un fichier texte homonyme avec les boîtes YOLO normalisées de classe 0.
Un fichier vide signifie zéro trou. Une annotation manquante ou une image
dupliquée arrête le calcul. Le script compare le détecteur mobile de la branche
et celui du mode continu. Le prototype téléchargé a été évalué séparément
dans la même boucle locale. Il ne fait pas partie des dépendances.

### Protocole et limites

Seules les boîtes « hole » sont appariées, une à une, par intersection sur
union décroissante à partir de 0,50. Les bordures incertaines et les objets
COCO restent des signaux de pilotage sans étiquette de trou. Une fausse
alerte par image signifie au moins un trou prédit sur une image sans trou.
Le nombre de candidats sur une image positive ne mesure pas le rappel.
Ces métriques ne mesurent ni les arrêts intempestifs, ni la profondeur,
ni la capacité à franchir une voie.

- [HRP4K, Chen et al.](https://doi.org/10.5281/zenodo.21941931),
  [conversion YOLO](https://huggingface.co/datasets/ashmeera/hrp4k-yolo)
  à la révision `4968c1e85e8110ac9aa2ee04265ca4f4012c1d9b`.
  Tri des identifiants 30000 à 30899 par SHA-256 du nombre décimal ASCII.
  Les 100 premiers ont servi au diagnostic. Une première version a produit
  60 faux positifs et 89 omissions sur ce lot, avec 16 images négatives sur
  38 en fausse alerte. Après révision, les 100 suivants ont servi de test.
- [Pothole Detection v2, Gurgen Hovsepyan](https://huggingface.co/datasets/manot/pothole-segmentation2)
  à la révision `e1f14d0eb790c1a5d6d2c9e7accee79e17509bd1`.
  Les 100 premiers noms de fichiers de valid.zip triés par SHA-256 du nom
  UTF-8. Boîtes COCO converties en YOLO. Aucune image négative dans ce lot.

Ces deux derniers lots étaient réservés avant le test. La présence des
scènes dans des entraînements tiers antérieurs reste inconnue.

| Lot final | Version | Vrais positifs | Faux positifs | Omissions | Fausses alertes par image négative |
| --- | --- | ---: | ---: | ---: | ---: |
| HRP4K | Branche 55d9b07 | 0 | 28 | 119 | 5/25 |
| HRP4K | Prototype local | 0 | 134 | 119 | 18/25 |
| HRP4K | Continu | 0 | 12 | 119 | 2/25 |
| Pothole v2 | Branche 55d9b07 | 4 | 4 | 286 | sans objet |
| Pothole v2 | Prototype local | 12 | 136 | 278 | sans objet |
| Pothole v2 | Continu | 1 | 31 | 289 | sans objet |

Le mode continu réduit les fausses alertes du prototype. Sur le second lot,
il manque davantage de trous et produit plus de faux positifs que la branche.
Le rappel routier est insuffisant. Les essais sur ouvertures sombres en
intérieur ne valident pas la détection de dégradations routières.

Avec OpenCV 4.12, huit threads et YOLOv8n sur CPU, après trois préchauffages,
le redimensionnement et la détection prennent 83,5 ms en médiane et 126,0 ms
au 95e centile sur HRP4K (10,86 images/s). Pour Pothole v2, 109,0 ms et
129,3 ms (9,85 images/s). Le chronomètre exclut la lecture disque, le
décodage, la commande et le tableau de bord. Les mesures dépendent du PC.
