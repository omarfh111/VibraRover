# VibraRover Vision

Prototype de vision pour le VibraRover. Il utilise l’environnement Anaconda `tp_yolo` déjà installé sur ce PC. Le modèle local YOLOv8n identifie des objets de sa liste COCO, comme une personne, une chaise ou une bouteille. OpenCV cherche aussi des obstacles visuels et des ouvertures sombres. Une détection **Trou possible** désigne un candidat visuel. Une seule caméra RGB ne mesure ni la profondeur d’un trou ni la distance d’arrêt.

Le [notebook comparatif](Validation_VibraRover.ipynb) contient les mesures d'un YOLOv8n affiné et des détecteurs de référence. Pour recréer l'environnement, préparer les poids et reproduire l'expérience, voir le [protocole de validation](PROTOCOLE.md).

Le cahier des charges prévoit une classification vibratoire int8 sur Arduino Uno et un arrêt par ultrason HC-SR04. Cette application PC est un complément pour les essais visuels. La simulation génère les images d’une piste, et les encadrements proviennent du détecteur exécuté sur ces images.

## Démarrage sur ce PC

Double-cliquez sur `Demarrer_VibraRover.cmd`. Le menu donne accès à la simulation, à la webcam intégrée, au flux du téléphone et aux webcams USB ou virtuelles. Dans la fenêtre de vision, appuyez sur **Q** ou **Échap** pour revenir au menu.

Depuis **Anaconda Prompt**, vous pouvez aussi lancer les modes directement.

```bat
cd vision
conda activate tp_yolo
python vibra_rover.py simulation
python vibra_rover.py webcam
```

### Essai avec une boîte vide ou une petite poubelle

Placez le récipient sur un sol clair et inclinez la caméra vers le sol. Gardez l’ouverture entièrement visible, dans la moitié basse de l’image. Une boîte ouverte vue en biais, avec des bords visibles et un intérieur sensiblement plus sombre que le sol, est un bon premier essai. Faites ensuite pivoter ou déplacer le récipient, et comparez avec la même boîte fermée. Les ombres, tapis ou objets foncés peuvent donner des fausses alertes. Une ouverture peu contrastée peut passer inaperçue.

Pour tester les obstacles, placez une bouteille ou une chaise devant la caméra et vérifiez son nom. Essayez ensuite un carton coloré qui se détache du sol. Selon la forme et le contraste, il peut apparaître sous un libellé d’obstacle générique. Les libellés d’objet dépendent des classes apprises par YOLO.

Si l’intérieur de la boîte reste assez clair à l’image, essayez `python vibra_rover.py webcam --seuil-trou 85`. Le seuil par défaut est de 65 sur 255. Le contraste avec les bords reste nécessaire.

### Caméra du téléphone

Sur un téléphone et un PC connectés au même réseau Wi-Fi, démarrez une application caméra qui expose un flux vidéo local et copiez l’URL du **flux vidéo** affichée par l’application. Le chemin et le port dépendent de l’application. Collez l’adresse dans l’option 3 du menu. Exemple pour une application Android qui fournit un flux MJPEG à l’adresse `/video`.

```bat
python vibra_rover.py telephone --source "http://192.168.1.42:8080/video"
```

Si le logiciel du téléphone crée une webcam USB ou virtuelle dans Windows, utilisez l’option 4 puis essayez l’index indiqué par le logiciel, souvent `1`. Si la webcam du PC ne s’ouvre pas, vérifiez qu’elle fonctionne dans l’application Caméra de Windows, qu’elle est autorisée pour les applications de bureau et qu’aucun autre logiciel ne la monopolise.

### Simulation et vérification

Dans la simulation, **1 à 5** choisissent le scénario et **Espace** met la scène en pause. La vérification compare les positions détectées aux positions connues du simulateur. Elle couvre une piste libre et une ombre, en plus des obstacles et des ouvertures. Elle mesure le résultat sur les images synthétiques.

```bat
python vibra_rover.py simulation --scenario trous
python vibra_rover.py test
python vibra_rover.py simulation --image demo.png
python vibra_rover.py video --source "C:\chemin\essai.mp4"
```

La simulation utilise OpenCV pour les détections sur les cibles dessinées. Les modes vidéo utilisent aussi YOLO en local si l'export `models/yolov8n.onnx` a été préparé. L’option `--sans-yolo` permet de lancer ces modes avec OpenCV seul.

Après l'entraînement, l'option **6** du lanceur utilise le premier checkpoint local pour la webcam. Pour utiliser un autre checkpoint ou la caméra du téléphone, indiquer le fichier de poids explicitement.

```bat
python vibra_rover.py webcam --poids-affines execution/entrainement/weights/best.pt
python vibra_rover.py telephone --source "http://192.168.1.42:8080/video" --poids-affines execution/entrainement/weights/best.pt
```
