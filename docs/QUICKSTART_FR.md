# Prise en main

Sous Windows 10 ou 11 64 bits, téléchargez [CaptionKadr-Setup.exe](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest/download/CaptionKadr-Setup.exe), gardez **Balanced** puis cliquez sur **Install CaptionKadr**. La connexion Internet est nécessaire pendant l’installation. Le programme installe Python, Qt, FFmpeg et la transcription locale. Cliquez sur **Open CaptionKadr**, puis sur **Exemples** pour essayer le montage. Prévoyez 2,7 Go libres et environ 616 Mo de téléchargement

## Choisir un projet

Au démarrage, ouvrez la [bibliothèque](projects-fr.png), recherchez un projet par nom ou par date et double-cliquez sur la ligne. Utilisez **Ajouter un dossier** pour retrouver d’anciens projets externes. Ctrl+Maj+O rouvre toute la bibliothèque

Pour partir de zéro, choisissez [Nouveau projet](new-fr.png), puis le nom, l’emplacement, le format et la cadence. Le logiciel crée un nouveau dossier contenant le fichier du projet

## Commandes de la timeline

- Un clic sélectionne sans déplacer la tête de lecture ni faire défiler la vue. Glissez sur la règle pour vous déplacer ou double-cliquez sur un sous-titre pour le rejoindre et le modifier
- Avec **A**, tracez un [rectangle de sélection](marquee.png) depuis une zone vide sur CC, V1 et A1. Ctrl+clic ajoute ou retire des éléments. Maj+clic sélectionne une plage. Glissez depuis le centre pour déplacer le groupe ou maintenez Alt pour le copier
- Ctrl+C, Ctrl+X et Ctrl+V copient, coupent et collent les blocs dans l’application. Si la destination est occupée, le collage avance jusqu’à une limite qui préserve les éléments existants
- En mode **T** sur V1 ou A1, glissez dans la moitié supérieure pour décaler le contenu source ou dans la moitié inférieure pour déplacer le plan entre deux voisins contigus. Sur la coupe, les deux plans s’ajustent ensemble. Un peu en retrait du bord, le reste de la piste suit la coupe
- **B** coupe au clic. Ctrl+B coupe les pistes sélectionnées à la tête de lecture. Les sous-titres se divisent entre deux mots. **N** active ou désactive le magnétisme
- J recule sans le son, K arrête et L avance. Répétez J ou L pour accélérer. Les flèches horizontales avancent ou reculent d’une image, les verticales passent à la coupe voisine. Virgule et point déplacent la sélection d’une image ou de cinq avec Maj
- Ctrl+molette ou bouton central pour défiler, Alt+molette pour zoomer sous le pointeur, Maj+Z pour cadrer puis restaurer la vue
- Retour arrière laisse un espace. Suppr décale les éléments suivants sur les pistes concernées. Échap annule le geste et Ctrl+Z annule la modification

## Sélection et styles multiples

Chaque [sous-titre](independent.png) garde son propre style. Cliquez sur le premier, appliquez un préréglage, puis choisissez-en un autre pour le deuxième. Cliquez à nouveau sur le premier pour retrouver son style. Après une modification groupée, un simple clic permet de modifier un seul sous-titre

- Cliquez sur un bloc dans la liste ou sur CC. Ctrl+clic ajoute ou retire un bloc. Maj+clic étend la sélection et Ctrl+Maj+clic ajoute une plage
- Ctrl+A sélectionne tous les blocs depuis la liste ou la timeline. Dans un champ, utilisez Ctrl+Maj+A pour sélectionner tous les sous-titres. Échap revient à un seul bloc dans la liste et désélectionne dans la timeline en mode A
- Choisissez un style pour [la sélection](selection.png) ou déposez-le sur un des blocs sélectionnés. Ctrl+Alt+A retrouve les blocs de style identique. Modifier une propriété conserve les autres réglages de chaque bloc
- Ouvrez la galerie avec Ctrl+P. Activez [Alterner les styles](cycle.png), cliquez sur les styles dans l’ordre voulu et appliquez. Les brouillons vides sont ignorés. Cochez Conserver la position pour préserver les placements individuels
- Faites glisser une valeur vers la gauche ou la droite. Maj affine le réglage et Ctrl accélère le mouvement. Échap annule le geste. Ctrl+Z revient sur la dernière modification
- Importez [les trois sous-titres](../examples/three-languages.srt) et appliquez un style différent à chaque ligne

## Exporter uniquement les sous-titres

Ouvrez **Sous-titres seuls** en haut de la fenêtre ou appuyez sur **Ctrl+Alt+E** pour afficher [les huit formats](captions-only.png). Aucun de ces formats ne contient l’image ou le son de vos rushes

- **SRT** conserve le texte et les temps pour le montage. Choisissez **Un mot par sous-titre** pour obtenir une entrée par mot
- **MOV · ProRes 4444 + Alpha** conserve les effets, les couleurs, les animations et le relief sur fond transparent. Gardez le projet pour modifier les effets
- Faites correspondre la définition et la cadence. Placez le MOV sur V2 au temps zéro et vérifiez le mode alpha Straight
- Choisissez **PNG** pour une séquence transparente, **TXT** pour le texte brut ou **JSON** pour les temps par mot en millisecondes. VTT et ASS sont aussi disponibles
- Les entrées vides restent dans le projet sans décaler les autres titres à l’export. Le bouton orange permet de les retrouver. Leur suppression est réversible avec Ctrl+Z

## Bibliothèque et montage

Ouvrez la [bibliothèque](pool.png) avec Ctrl+Maj+I. Déposez des fichiers puis faites-les glisser jusqu’au point de montage. Vous pouvez aussi les déposer directement sur la timeline

- Déplacez le centre des clips et tirez sur un bord pour ajuster la coupe. Double-cliquez pour préciser la durée, le délai et le volume. Ctrl+K coupe, Ctrl+D duplique et Suppr retire la sélection
- Sur CC, Maj déplace aussi les titres suivants et Ctrl suspend le magnétisme. Ctrl+2 zoome sur le sous-titre
- Affichez la piste des mots avec Ctrl+Maj+T. Déplacez un mot ou sa limite. Le clic droit permet d’ajouter, de corriger ou de supprimer
- Glissez un style du [panneau des presets](looks.png) sur un seul titre. Les 30 nouvelles collections regroupent 3 000 styles dont 1 500 en 3D
- A1 accepte plusieurs extraits successifs et remplace le son des vidéos. Les sous-titres gardent leurs temps après un changement de montage
- **MP4 · Médias seuls** exporte le montage sans titres. **MP4 · Médias + CC** intègre les titres



Ouvrez **Launch.cmd** depuis le dossier extrait

## Transcrire un enregistrement

- Créez un projet, puis ajoutez une vidéo ou une piste de voix avec Ctrl+M
- Ouvrez **Synchro auto** avec Ctrl+Maj+W, choisissez **Transcrire**, indiquez la langue parlée et cliquez sur **Analyser**. Précisez la langue pour les extraits courts et les accents régionaux. Les modèles en `.en` sont réservés à l’anglais
- Dans [la liste des mots](transcribe.png), double-cliquez sur un temps pour écouter ou sur un mot pour le corriger. **Vérifier** passe au prochain mot incertain. Copiez le texte ou enregistrez un TXT ou un JSON horodaté. La transcription automatique omet les points en fin de phrase
- Si le texte est déjà saisi, choisissez **Synchroniser le texte** pour conserver les mots et les styles. Contrôlez les intervalles estimés et les mots signalés. **Appliquer** remplace les sous-titres. Ctrl+Z annule cette opération et Ctrl+W permet d’affiner les temps
- Avec **Balanced** ou **Lightweight**, le modèle est déjà installé. Pour une installation depuis le code source, exécutez **Setup Speech.cmd** puis choisissez un [modèle Whisper local](../README.md#transcribe-local-speech) au format CTranslate2

## Assembler des plans

- Déposez des vidéos et des photos dans un nouveau projet. Dans [la liste des plans](clips.png) ouverte avec Ctrl+Maj+M, réglez la photo sur 1600 ms. Déplacez, raccourcissez, dupliquez, remplacez ou retirez un plan puis vérifiez le minutage
- Les vidéos et les photos se suivent sur V1. Une narration sur A1 remplace le son des vidéos pour la lecture, l’analyse et le rendu. Si elle dure plus longtemps, la dernière image reste affichée. Pour retrouver un fichier déplacé, choisissez Remplacer

## Synchroniser une prise

- Importez [cet exemple de mots minutés](../examples/words.json), puis appuyez sur Ctrl+Entrée pour lancer la lecture
- Ctrl+M ajoute plusieurs fichiers locaux. Les photos sur V1 apparaissent dans le rendu Media + CC. L’icône de photo permet un aperçu temporaire. Les chemins restent sur cet ordinateur
- Ctrl+H insère un bloc à la tête de lecture. Alt+I et Alt+O règlent ses limites. Dans [le minutage des mots](timing.png), ouvert avec Ctrl+W, déplacez les repères ou lancez Ctrl+Entrée et appuyez sur Espace à chaque mot. Affinez par pas de 10 ms avec les flèches et appliquez
- Ctrl+P ouvre [la galerie de 3 340 styles dont 1 680 en 3D](gallery.png). Cherchez un nom, une police ou un matériau, comparez deux rendus, marquez vos favoris et conservez la position. Essayez Titanium dans l’onglet 3D et ajustez Z, inclinaison, profondeur, biseau, matière, orbite et éclat
- **MP4 · Media + CC** incruste les titres dans le clip sur sa durée complète, avec le son disponible même si vous avez coupé le retour audio. Avec un son seul le fond est uni. MOV et PNG restent des incrustations transparentes sans le média source

## Montage

1. Choisissez **Français** dans le menu du globe. Ce choix reste en mémoire. Le menu **Projet → Exemples** remplace la piste par trois sous-titres dans la langue choisie
2. Créez un projet. Glissez un fichier SRT, VTT ou JSON de mots pour remplacer la piste. Les durées des mots sont estimées sauf si le fichier contient leur minutage exact
3. Utilisez Ctrl+Entrée pour lire, F11 pour agrandir et Échap pour revenir. Survolez un effet puis cliquez pour l’appliquer. Choisissez **Ce bloc** pour un style individuel et **Piste** pour le style commun. Copiez le style avec Ctrl+Alt+C et collez-le avec Ctrl+Alt+V
4. Déplacez le texte dans le moniteur. Cliquez sur un mot pour le retrouver ou faites un clic droit pour le mettre en valeur. Les boutons du paysage, de la photo et de la grille changent uniquement le fond du moniteur. Les guides Reels et TikTok sont indicatifs
5. Faites glisser un bord sur la piste. Maintenez Alt pour déplacer la coupe entre deux blocs contigus. Utilisez Alt+molette pour zoomer et Ctrl+molette pour défiler. Ctrl+0 recadre la piste. Ctrl+K scinde, Ctrl+J fusionne et Ctrl+T décale les temps
6. Ctrl+Z annule et Ctrl+Y rétablit. Ctrl+F recherche et remplace. F8 vérifie notamment la vitesse de lecture. F1 affiche les raccourcis avec une recherche
7. Ctrl+L ouvre la [traduction](translation.png). LibreTranslate demande une installation locale distincte. DeepL API Free envoie le texte choisi au service lorsque vous cliquez sur Traduire. La clé reste dans la boîte de dialogue. Relisez et corrigez chaque ligne avant de cliquer sur Appliquer
8. Ctrl+Maj+E enregistre une image PNG transparente. Ctrl+E exporte la piste entière. Pour DaVinci Resolve, choisissez MOV ProRes 4444, placez le fichier sur V2 et vérifiez Alpha Mode → Straight. Les exports MOV et MP4 nécessitent FFmpeg sur le PATH

Le projet actif est enregistré toutes les 30 secondes après modification et à la fermeture. Au prochain lancement, sélectionnez le dernier projet pour reprendre le montage. Une interruption peut faire perdre les toutes dernières modifications. Retrouvez les douze projets récents dans Projet et les brouillons dans `%LOCALAPPDATA%\MOTIONTYPE\Projects`

[Interface en français](portrait.png) · [Guide anglais](../README.md)
