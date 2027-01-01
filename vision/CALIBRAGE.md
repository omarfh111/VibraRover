# VibraRover • Calibrage du flux du téléphone

## Reproduire les mesures

Depuis le dossier vision, utiliser Python avec NumPy, OpenCV avec ArUco et interface graphique, et Matplotlib. Le modèle local est dans `models/yolov8n.onnx`. Le fichier session.json contient son empreinte SHA-256 et les versions utilisées.

1. Démarrer le serveur IP Webcam et fermer les autres lecteurs du flux. Conserver le cadrage, l’éclairage, la résolution et les réglages de compression. Placer les deux repères et la bande au centre du champ avec l’obstacle à côté.
2. Exécuter les commandes ci-dessous en remplaçant l’adresse et le nom du dossier. Une fois la mire reconnue, garder le téléphone fixe. Échap interrompt la série.

~~~sh
python calibrage.py http://ADRESSE:8080/video --seconds 15 --warmup 4 --reps 3 --caps 0 10 20 40
python rapport_calibrage.py execution/calibrage_AAAAMMJJ_HHMMSS
~~~

Pour recalculer uniquement les résultats depuis l’archive extraite, exécuter `python rapport_calibrage.py raw`. Seuls NumPy et Matplotlib sont alors nécessaires. Les limites s’appliquent à la lecture HTTP du portable. 0 laisse la lecture libre. Le programme rouvre la connexion à chaque essai, attend la reconnaissance de la mire puis exclut quatre secondes de stabilisation. L’ordre est consigné dans session.json.

## Interpréter les données

- Le débit JPEG moyen en Mbit/s vaut huit fois la somme des tailles JPEG en octets, divisée par la durée en secondes et par un million. Les en-têtes et retransmissions réseau sont exclus. Les images par seconde correspondent au nombre de trames décodées ou traitées divisé par la durée.
- La mire contient un numéro en code Gray. La référence est le milieu de deux demandes successives d’affichage sur le même compteur monotone du portable. Le décalage de l’écran et le temps d’exposition font partie de l’incertitude. La latence du flux inclut l’affichage de la mire, l’acquisition, la compression, le transport, les files et le décodage. Il ne s’agit pas d’une mesure isolée de la propagation Wi-Fi.
- La latence totale d’une trame est la somme des colonnes stream_ms, wait_ms et ai_ms. Le traitement utilise la dernière image disponible, le redimensionnement et detect_mobile. Le chronométrage se termine au retour du détecteur, indépendamment de la présence d’une détection. Il exclut le rendu de la sortie. L’essai ne mesure pas le taux de reconnaissance de l’obstacle.
- Une cellule vide signifie que le marqueur est illisible, invalide ou que la trame n’a pas été sélectionnée pour l’inférence. Les trames sans repère restent comptées pour le débit. Les quantiles par condition regroupent les observations valides. Les périodes où les repères sont peu lisibles peuvent introduire un biais. Vérifier les taux dans runs.csv et les comparer avant de généraliser.
- La régression linéaire sur 1/B utilise chaque médiane des deux premières séries avec le même poids. La dernière série est tenue à part pour le calcul de la racine de l’erreur quadratique moyenne. La courbe du plafond de lecture exclut les essais libres. La courbe du débit JPEG mesuré les inclut. Les deux modèles restent empiriques et limités à la plage observée.
- Le terme théorique de sérialisation d’une image de S octets vaut 0,008 S/B millisecondes pour une capacité de B Mbit/s. Le débit JPEG ne donne pas cette capacité. Le terme constant, la durée en file et le transport ne sont pas identifiables séparément à partir de la mire.

## Session du 1er janvier 2027

Le rapport retient uniquement la série homogène de douze essais de 15 secondes, après deux essais préliminaires de 60 secondes avec une autre cadence de mire et un autre limiteur. Le décodeur a signalé quelques JPEG incomplets. Ces avertissements ne permettent pas de dénombrer les pertes réseau. La résolution observée était de 1920 × 1080. Les modèles précis du téléphone et du portable, la qualité JPEG configurée et la puissance du signal du téléphone ne sont pas consignés. Aucune vidéo n’est conservée.
