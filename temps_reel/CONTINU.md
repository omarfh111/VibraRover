# Essai continu sur téléphone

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

Une ombre, un bord du décor ou un objet sombre peuvent encore tromper la
caméra. Une petite ouverture, une fente ou un trou peu contrasté peuvent
passer inaperçus. Aucun de ces tests ne mesure la profondeur.

## Commande simulée

Le superviseur conserve la priorité. Un arrêt impose immédiatement zéro
aux deux roues et annule la confirmation en cours. Les voies extérieures
occupent chacune 30 % de la largeur. Pour tourner, il faut aussi une marge
de 3,5 à 10 % selon la hauteur du bas de la boîte. Ce calcul en pixels
approxime le passage du châssis et ne garantit aucune distance physique.
Une zone mal exposée ou un coin ambigu ne constitue pas une voie libre.
Si aucune voie ne convient, ou si le centre proche est dangereux, arrêt.

Une nouvelle direction demande trois images distinctes et la reprise en
ligne droite en demande cinq. Une faible différence de largeur conserve
le dernier virage si les deux côtés restent libres. En cas de changement,
le banc s'arrête pendant la confirmation. Une ouverture dans les 14 %
inférieurs verrouille la marche avant. La perte du contour, une pause ou
une reconnexion ne lèvent pas ce verrou. Après cinq images dégagées, une
confirmation explicite de l'opérateur permet une nouvelle analyse.
