# Essai continu sur téléphone

La capture conserve uniquement la dernière image décodée et son heure monotone.
Le lecteur libère la caméra après une erreur, invalide immédiatement l'image
et réessaie après 250 ms, puis double le délai jusqu'à 4 s. Une nouvelle
connexion change de génération. Un lecteur bloqué peut prendre jusqu'à 5 s
avant de signaler la panne. La commande doit donc aussi vérifier l'âge de
l'image indépendamment du lecteur. Aucun flux n'est envoyé à un moteur.
