# Manuel d'utilisation de Vision Lab

**Version du manuel :** 1.1  
**Application :** Vision Lab — analyse vidéo, vision par ordinateur, annotations et préparation de jeux de données.

Bienvenue dans Vision Lab. Ce manuel vous accompagne depuis la première ouverture de l'application jusqu'à l'exploitation des résultats. Il explique le rôle des zones de l'interface, les opérations à effectuer dans le bon ordre, les commandes disponibles, les raccourcis et les précautions à prendre.

> **Accès rapide :** appuyez sur **F1** dans l'application pour ouvrir ce manuel. Dans le visualiseur, faites un **clic droit** pour afficher les commandes contextuelles. Les options visibles peuvent varier selon la source ouverte, le mode actif et l'objet sélectionné.

## 1. À quoi sert Vision Lab ?

Vision Lab est un environnement de travail pour l'analyse visuelle. Il permet notamment de charger des sources visuelles, d'exécuter les pipelines de détection et de classification disponibles, de suivre des objets dans une séquence lorsque le suivi est activé, de corriger les résultats, de préparer des jeux de données et de consulter les analyses enregistrées.

L'application propose deux modes de travail principaux :

- **Poissons :** mode destiné à l'analyse des poissons et des observations associées. Le pipeline peut combiner la détection, la classification et le suivi selon les modèles installés et la configuration active.
- **Déchets :** mode destiné à la détection et à la classification des déchets selon les catégories prises en charge par le modèle installé.

Le mode sélectionné est important : il détermine le pipeline et les classes utilisés. Vérifiez-le avant chaque analyse.

**Ce que Vision Lab ne garantit pas automatiquement :** une prédiction du modèle n'est pas une vérité terrain. Une boîte ou une classe doit être vérifiée lorsque la précision scientifique est importante. Les résultats dépendent de la qualité de la source, des modèles disponibles, des seuils et des paramètres utilisés.

## 2. Repérer les zones de l'interface

L'interface est organisée en plusieurs espaces complémentaires.

### Navigation latérale

La barre latérale regroupe les pages principales et les outils. Les groupes peuvent être repliés ou dépliés en cliquant sur leur en-tête. Si tous les outils ne sont pas visibles, faites défiler cette zone verticalement.

- **Tableau de bord :** vue d'ensemble et indicateurs disponibles.
- **Analyse vidéo :** espace de travail principal pour visualiser une source, lancer l'analyse et examiner les détections.
- **Sessions :** consultation des analyses enregistrées, recherche, filtrage et export CSV.
- **Analyse :** outils analytiques et historiques complémentaires, selon les modules activés.
- **Espace de travail :** accès aux projets et au laboratoire de modèles.
- **Réglages :** accès aux paramètres de l'application.

Les noms exacts et les outils présents peuvent évoluer avec la version installée.

### Visualiseur central

Le visualiseur affiche l'image ou la vidéo en cours. Selon le mode et le traitement, il peut également afficher les boîtes de détection, les identifiants de suivi et les annotations. Il sert à inspecter une image, sélectionner une boîte, dessiner une annotation et corriger une classe.

### Panneau des détections

Ce panneau présente les détections et les informations associées à la frame courante. Il peut être affiché ou masqué. Une sélection dans le visualiseur peut être utilisée pour accéder aux opérations de correction disponibles.

### Barre de contrôle inférieure

Elle rassemble les opérations courantes : chargement de source, accès à la caméra, import d'images, lecture/pause, arrêt, navigation image par image, volume, progression, durée et vitesse de lecture. Les commandes sont activées ou désactivées selon le type de source et son état.

### Menus supérieurs et barre d'état

Les menus donnent accès aux commandes générales, au choix du mode, au journal des événements et à l'aide. La barre d'état peut afficher des informations sur l'activité courante. Lorsqu'une commande est indisponible, vérifiez d'abord si une source ou une sélection est nécessaire.

## 3. Démarrer une première analyse vidéo

Voici le parcours conseillé pour analyser une vidéo depuis l'ordinateur.

1. Ouvrez **Analyse vidéo** dans la navigation latérale.
2. Dans le menu **Mode**, choisissez **Poissons** ou **Déchets** selon votre objectif.
3. Cliquez sur **Charger une vidéo** dans la barre inférieure, ou utilisez **Ctrl + O**.
4. Dans la fenêtre de sélection, choisissez le fichier vidéo à ouvrir.
5. Attendez que la source soit chargée et que les commandes de lecture deviennent disponibles.
6. Cliquez sur **Lecture** ou appuyez sur **Espace** pour démarrer ou reprendre la lecture.
7. Utilisez **Pause** ou la barre de progression pour examiner une partie précise.
8. Lorsque vous avez terminé, utilisez **Arrêter** ou **Ctrl + Maj + S** pour arrêter le traitement.

**Démarrer le traitement avec F5 :** le raccourci **F5** lance la commande de démarrage du traitement. Il est distinct de la commande **Espace**, qui contrôle la lecture/pause. Si aucune source n'est chargée, commencez par ouvrir une source.

### Choisir une autre source

La barre inférieure propose également des accès à d'autres sources :

- **Webcam locale :** ouvre le parcours de connexion à une caméra reliée à l'ordinateur.
- **Connecter un smartphone :** lance le parcours de connexion à une caméra distante.
- **Images / mosaïque :** ouvrez le menu de ce bouton pour choisir entre l'analyse d'une image seule, l'import d'une image destinée à l'annotation manuelle et l'analyse d'un dossier d'images.

Les formats réellement lisibles dépendent des composants multimédias installés sur Windows. Si un fichier ne s'ouvre pas, essayez d'abord un autre fichier connu comme lisible et consultez le journal des événements.

## 4. Utiliser les commandes de lecture et la timeline

### Lecture et pause

- Cliquez sur le bouton Lecture/Pause ou appuyez sur **Espace**.
- Le bouton peut être désactivé tant qu'aucune source compatible n'est prête.
- La commande Arrêter met fin au traitement en cours. Pour reprendre, utilisez à nouveau la commande de démarrage lorsque l'état de la source le permet.

### Avancer ou reculer image par image

Les boutons **−1f** et **+1f** déplacent la lecture d'une image. Les raccourcis correspondants sont **Maj + Flèche gauche** et **Maj + Flèche droite**.

Cette méthode est utile pour examiner une détection imprécise, vérifier une boîte ou choisir une image représentative. La navigation image par image peut mettre la lecture en pause afin de stabiliser l'image affichée.

### Se déplacer dans la vidéo

La barre de progression permet de rejoindre une autre position dans la vidéo. Le libellé temporel indique la position courante. Pour une inspection précise, mettez d'abord la lecture en pause puis déplacez-vous sur la séquence.

### Régler la vitesse

Le sélecteur de vitesse propose plusieurs vitesses de lecture, de **0,25×** à **2×**. Une vitesse lente facilite l'inspection ; une vitesse rapide facilite le parcours d'une longue séquence. Ce réglage concerne la vitesse de lecture du fichier vidéo et ne signifie pas que la cadence d'inférence est automatiquement modifiée.

## 5. Contrôler l'image dans le visualiseur

### Modifier le zoom

Utilisez les commandes de zoom du visualiseur ou les commandes du menu contextuel :

- **Agrandir :** augmente le niveau de zoom.
- **Réduire :** diminue le niveau de zoom.
- **Ajuster à la fenêtre :** adapte l'image à l'espace visible.
- **Taille réelle :** affiche l'image à son échelle native lorsque cela est possible.
- **Plein écran :** agrandit la zone de visualisation ; appuyez à nouveau sur **F11** pour revenir à l'affichage normal.

Le curseur de zoom, lorsqu'il est affiché, permet également de régler directement l'agrandissement. Évitez un zoom excessif si vous devez garder une vue d'ensemble de la scène.

### Déplacer une image agrandie

Lorsque l'image dépasse la zone visible, faites glisser l'image pour examiner une autre partie. Si vous avez perdu le cadrage, utilisez **Ajuster à la fenêtre** pour revenir à une vue complète.

### Afficher ou masquer les éléments superposés

Le menu contextuel et les commandes de l'interface permettent, selon l'état courant, d'afficher ou de masquer les annotations et le panneau des détections. Le suivi peut également être activé ou désactivé. Ces changements modifient l'affichage ou le comportement du suivi ; ils ne doivent pas être interprétés comme une correction des prédictions déjà produites.

## 6. Comprendre et utiliser le menu du clic droit

Le clic droit dans le visualiseur ouvre un menu contextuel. Il rassemble les commandes utiles à proximité de l'image afin d'éviter de devoir revenir systématiquement à la barre inférieure ou aux menus supérieurs.

Selon la zone cliquée et l'état de l'application, le menu peut proposer :

- **Affichage :** agrandir, réduire, ajuster à la fenêtre, taille réelle et plein écran.
- **Source et mode :** charger une vidéo et passer du mode Poissons au mode Déchets, ou inversement.
- **Suivi et superpositions :** activer/désactiver le suivi, afficher/masquer les annotations et le panneau des détections.
- **Annotation :** commencer ou terminer le dessin, ouvrir l'historique des annotations de la session.
- **Traitement :** arrêter le traitement, capturer l'image courante ou vider l'écran.
- **Actions sur une boîte sélectionnée :** modifier la classe, consulter les révisions, annuler/rétablir une correction ou supprimer la boîte.

### Pourquoi certaines actions n'apparaissent-elles pas ?

Les actions liées à une annotation ne sont proposées que lorsqu'une boîte correspond à l'endroit du clic ou qu'une annotation est sélectionnée. Faites un clic droit directement sur la boîte concernée. Si le menu ne propose pas les actions attendues, vérifiez que la boîte est visible et sélectionnable, puis essayez de cliquer plus près de son contour ou de son intérieur.

Les intitulés peuvent être désactivés lorsque l'opération n'est pas possible dans l'état courant. Une commande grisée n'indique pas nécessairement une erreur.

## 7. Créer une annotation manuelle

L'annotation manuelle sert à dessiner une boîte autour d'un objet qui doit être décrit ou conservé comme référence humaine.

1. Ouvrez une image ou une vidéo et placez-vous sur la frame à annoter.
2. Activez le mode **Dessiner** depuis la commande dédiée du visualiseur ou le menu contextuel.
3. Cliquez dans l'image au point où le rectangle doit commencer.
4. Faites glisser le pointeur jusqu'à entourer l'objet, puis relâchez.
5. Lorsque l'application demande une classe, choisissez une classe proposée ou saisissez un libellé si la saisie libre est autorisée.
6. Vérifiez que le rectangle entoure bien l'objet et que la classe correspond à ce que vous observez.
7. Répétez l'opération pour les autres objets de la frame.

**Conseil :** laissez une marge raisonnable autour de l'objet sans englober inutilement d'autres objets. Utilisez la même convention d'annotation pour toutes les images d'un même jeu de données.

## 8. Sélectionner, déplacer, redimensionner et corriger une boîte

### Sélectionner une boîte

Cliquez sur la boîte dans le visualiseur. La sélection active permet d'identifier l'objet concerné et d'accéder aux actions de correction. Le clic droit directement sur la boîte permet également de la sélectionner avant d'ouvrir les commandes spécifiques.

### Déplacer une boîte

Placez le pointeur à l'intérieur de la boîte sélectionnée puis faites glisser pour déplacer le rectangle. Veillez à ne pas commencer le glissement sur une poignée de redimensionnement.

### Redimensionner une boîte

Placez le pointeur sur une poignée située au bord ou dans un coin du rectangle, puis faites glisser cette poignée. Le déplacement d'une poignée modifie les dimensions du rectangle ; il ne doit pas déplacer toute la boîte. Zoomez si les poignées sont difficiles à viser.

### Modifier la classe

Sélectionnez la boîte, puis ouvrez l'éditeur de classe. Choisissez une classe proposée ou saisissez un libellé lorsque le champ l'autorise. Vérifiez la classe affichée avant de confirmer la correction.

Une correction humaine décrit votre validation de l'objet. Elle ne réentraîne pas automatiquement le modèle et ne modifie pas les poids du réseau.

### Consulter les révisions, annuler et rétablir

Lorsque l'historique est disponible pour la boîte sélectionnée, ouvrez **Historique des révisions** pour examiner les modifications enregistrées. Les commandes **Annuler** et **Rétablir** concernent les corrections d'annotation prises en charge :

- **Ctrl + Alt + Z :** annuler la dernière correction.
- **Ctrl + Alt + Y :** rétablir la correction annulée.

Vérifiez visuellement le résultat après chaque opération. L'annulation d'une correction n'est pas un substitut à l'enregistrement ou à l'export de votre travail.

### Supprimer une boîte

Sélectionnez la boîte puis utilisez l'action de suppression. Vérifiez toujours que la bonne annotation est sélectionnée avant de confirmer. Lorsque l'historique de révision le permet, une suppression peut être conservée dans l'historique plutôt que faire disparaître toute trace de l'opération.

## 9. Capturer une image et gérer l'affichage

La commande **Capturer l'image courante** enregistre une capture de la frame affichée selon le mécanisme de sortie configuré. Le raccourci est **Ctrl + Maj + C**.

Avant de capturer :

1. mettez la lecture en pause si vous avez besoin d'une frame précise ;
2. vérifiez le cadrage et le niveau de zoom ;
3. vérifiez si les annotations et les boîtes doivent être visibles sur la capture ;
4. vérifiez le dossier de sortie dans les paramètres.

La commande **Vider l'écran** ( **Ctrl + Maj + R** ) réinitialise l'affichage du visualiseur sans fermer volontairement la source vidéo. Elle n'est pas équivalente à la suppression d'un fichier ni à l'effacement d'un projet.

## 10. Consulter les sessions et les indicateurs

### Tableau de bord

Le tableau de bord présente les indicateurs disponibles pour suivre l'activité et les résultats. L'interprétation de chaque métrique dépend de la définition utilisée par le module. Ne confondez pas automatiquement détections, observations, pistes suivies et individus réels.

### Page Sessions

La page **Sessions** permet de retrouver les analyses enregistrées.

1. Ouvrez **Sessions** dans la navigation latérale.
2. Utilisez la zone de recherche pour retrouver une session par date, nom de vidéo ou source.
3. Choisissez un filtre de mode : tous les modes, Poissons ou Déchets.
4. Consultez les colonnes disponibles, notamment la date, la source, le mode, les pistes suivies, les classes et l'indicateur de Shannon lorsqu'il est renseigné.
5. Cliquez sur **Actualiser** pour recharger les données.
6. Cliquez sur **Exporter CSV** pour exporter les sessions actuellement affichées dans le tableau.

L'export CSV facilite l'analyse externe. Vérifiez le filtre actif avant l'export afin de ne pas omettre involontairement des sessions.

### Analyse temporelle et carte de densité

L'analyse temporelle permet d'examiner l'évolution des observations par classe et par intervalle. Selon le module, vous pouvez choisir le type de visualisation, l'intervalle d'agrégation, les classes affichées et une période. Les données filtrées et les graphiques peuvent être exportés dans les formats proposés par l'écran.

La carte de densité sert à visualiser la répartition spatiale des observations dans le référentiel utilisé par l'application. Elle doit être interprétée en tenant compte du cadrage, de la durée d'observation et de la qualité des données.

### Carnet d'expériences et journal

Le carnet d'expériences permet de rechercher et de consulter des sessions et leurs détails, et de comparer deux sessions lorsque cette fonction est disponible. Le journal des événements fournit des messages de fonctionnement et de diagnostic ; il peut être utile lorsqu'une opération échoue.

Dans le journal, utilisez les filtres et la recherche pour retrouver les messages pertinents. L'export CSV permet de conserver les événements utiles au diagnostic. Un double-clic sur un événement lié à la session vidéo active peut permettre de rejoindre la frame correspondante.

## 11. Préparer un jeu de données dans l'Atelier

L'Atelier de datasets rassemble les opérations de préparation et de partage des jeux de données.

### Ouvrir et choisir les images sources

1. Ouvrez l'outil **Atelier de datasets** depuis le parcours prévu dans l'application.
2. Vérifiez le dossier source et le projet associé lorsqu'ils sont affichés.
3. Contrôlez les images et les annotations disponibles avant de construire le dataset.
4. Utilisez les outils de revue pour examiner les images qui nécessitent une vérification.

### Vérifier la qualité

Cliquez sur **Vérifier la qualité** avant l'export. Cette étape sert à repérer les problèmes que les contrôles disponibles savent détecter. Examinez les résultats et corrigez les éléments signalés lorsque cela est possible.

### Analyser des images non annotées

La fonction **Analyser des images non annotées** lance le parcours d'analyse des échantillons sans annotation. Les méthodes de classement proposées peuvent aider à prioriser les images à examiner. Cette sélection est une aide à la revue : elle ne remplace pas la validation humaine.

Lorsque la file de revue est disponible, sélectionnez une image puis utilisez **Annoter l'image sélectionnée** pour l'ouvrir dans l'éditeur. Vous pouvez ensuite exporter la file de revue au format proposé.

### Construire le dataset

1. Définissez les proportions d'entraînement, de validation et de test.
2. Vérifiez que les proportions sont cohérentes et respectent les limites affichées par l'interface.
3. Contrôlez les classes et les images qui seront incluses.
4. Cliquez sur **Construire et exporter le dataset**.
5. Attendez la fin de l'opération et vérifiez le message de résultat ainsi que le dossier de sortie.

Un jeu de données doit être séparé de manière à limiter les fuites entre entraînement et évaluation. Lorsque plusieurs images proviennent d'une même vidéo, d'une même scène ou d'une même séquence, évitez si possible de répartir des images presque identiques entre entraînement et test.

### Importer un paquet reçu

Utilisez **Importer un paquet reçu** pour ouvrir le parcours d'import. Vérifiez la provenance du paquet et son contenu avant de l'intégrer à votre espace de travail.

## 12. Gérer les projets de recherche

Les projets servent à organiser les travaux dans des espaces distincts.

Depuis le gestionnaire de projets, les opérations disponibles comprennent :

- **Nouveau projet :** créer un espace de travail.
- **Renommer :** modifier le nom du projet sélectionné.
- **Activer le projet :** définir le projet utilisé pour les opérations concernées.
- **Archiver :** préparer une archive du projet.
- **Restaurer une archive :** réintégrer un projet depuis une archive compatible.
- **Vérifier les ressources :** examiner les ressources référencées et repérer celles qui sont absentes.

Avant d'archiver ou de restaurer un projet, vérifiez le projet sélectionné et le chemin de destination. Conservez une copie de sauvegarde des données importantes. Si des ressources sont manquantes, identifiez-les et replacez-les au chemin attendu avant de reprendre le travail.

## 13. Paramètres et laboratoire de modèles

### Paramètres généraux

La fenêtre **Paramètres** regroupe plusieurs pages de configuration. Selon la version et les modules installés, vous pouvez notamment y retrouver :

- le mode de travail ;
- l'apparence claire ou sombre ;
- les informations utilisées dans les rapports de recherche ;
- le dossier de sortie et les options de sauvegarde ;
- l'intervalle d'analyse et certains paramètres de détection ;
- les options de revue, de mémoire tampon et de suivi ;
- les options de diagnostic et de suivi des performances.

Modifiez un paramètre à la fois lorsque vous cherchez à comprendre son effet. Lisez l'infobulle associée au contrôle avant de changer une valeur. Les seuils de confiance et d'anomalie peuvent modifier le nombre de résultats conservés ; une valeur plus élevée n'est pas automatiquement meilleure.

### Centre de modèles

Le centre de modèles comporte plusieurs espaces, notamment une vue d'ensemble, une bibliothèque locale, les pipelines Vision Lab, la compatibilité matérielle et les publications disponibles.

Le cycle de vérification conseillé avant d'utiliser un modèle est le suivant :

1. actualiser la liste des modèles ;
2. sélectionner le modèle concerné ;
3. lire ses informations et son statut ;
4. utiliser **Vérifier le modèle** lorsque cette action est disponible ;
5. contrôler la compatibilité avec le pipeline et le matériel ;
6. installer le modèle si nécessaire ;
7. vérifier que le pipeline attendu est reconnu avant de lancer une analyse.

N'interrompez pas une installation sans raison. Si le téléchargement ou l'installation est bloqué, utilisez la commande d'annulation prévue, puis consultez le journal des événements.

### Diagnostic matériel

Le diagnostic matériel peut fournir des informations sur l'environnement de calcul. Les ressources réellement utilisées dépendent des pilotes, des bibliothèques et des fournisseurs d'exécution disponibles. La présence d'un GPU dans l'ordinateur ne signifie pas à elle seule que chaque modèle est exécuté sur le GPU.

## 14. Raccourcis clavier

Les raccourcis suivants sont ceux documentés pour l'interface actuelle. Certains nécessitent une source ouverte, une frame disponible ou une annotation sélectionnée.

| Raccourci | Action |
|---|---|
| **F1** | Ouvrir le guide d'utilisation |
| **Ctrl + O** | Charger une vidéo |
| **F5** | Démarrer le traitement |
| **Espace** | Lecture / pause |
| **Maj + ←** | Reculer d'une image |
| **Maj + →** | Avancer d'une image |
| **Ctrl + +** ou **Ctrl + =** | Augmenter le zoom |
| **Ctrl + −** | Réduire le zoom |
| **Ctrl + 0** | Ajuster l'image à la fenêtre |
| **F11** | Basculer en plein écran |
| **Ctrl + Maj + C** | Capturer l'image courante |
| **Ctrl + Maj + S** | Arrêter le traitement |
| **Ctrl + Maj + R** | Vider l'écran du visualiseur |
| **Ctrl + Maj + T** | Activer / désactiver le suivi |
| **Ctrl + Maj + A** | Afficher / masquer les annotations |
| **Ctrl + Maj + D** | Afficher / masquer le panneau des détections |
| **Ctrl + Maj + L** | Ouvrir le journal des événements |
| **Ctrl + T** | Changer le thème |
| **Ctrl + Alt + Z** | Annuler une correction d'annotation |
| **Ctrl + Alt + Y** | Rétablir une correction d'annotation |

Si un raccourci ne répond pas, vérifiez que la fenêtre de Vision Lab est active, qu'un champ de texte ne reçoit pas la saisie et que la condition nécessaire à la commande est satisfaite. Les raccourcis de correction concernent les annotations prises en charge et non une annulation universelle de toutes les opérations de l'application.

## 15. Résoudre les problèmes courants

### La vidéo ne se charge pas

- Vérifiez que le fichier existe encore et qu'il n'est pas utilisé exclusivement par une autre application.
- Essayez un autre fichier vidéo connu comme lisible.
- Vérifiez que le format est pris en charge par l'environnement multimédia de Windows.
- Consultez le journal des événements pour obtenir un message plus précis.

### Les boutons Lecture ou navigation sont désactivés

Ces commandes nécessitent généralement une source compatible et prête. Chargez d'abord une vidéo ou ouvrez une source adaptée. Certaines commandes ne s'appliquent pas aux images fixes.

### Aucune détection n'apparaît

- Vérifiez le mode actif : Poissons ou Déchets.
- Vérifiez que le modèle nécessaire est installé et validé.
- Contrôlez le statut du pipeline dans le centre de modèles.
- Vérifiez les seuils de confiance et les paramètres applicables.
- Essayez une image nette et suffisamment éclairée.

L'absence de détection ne signifie pas forcément que l'objet est absent de l'image : le modèle peut ne pas le reconnaître ou le seuil peut filtrer son résultat.

### Je n'arrive pas à dessiner une annotation

Activez d'abord le mode **Dessiner**. Vérifiez que l'image est affichée et que le pointeur se trouve dans la zone du visualiseur. Si vous souhaitez corriger une boîte existante, sélectionnez-la plutôt que de commencer un nouveau dessin.

### Je n'arrive pas à déplacer ou redimensionner une boîte

Sélectionnez d'abord la boîte. Pour déplacer, faites glisser son intérieur. Pour redimensionner, visez précisément une poignée au bord ou dans un coin. Augmentez le zoom si les poignées sont trop petites. Si le geste ne fonctionne pas, relâchez la souris, sélectionnez de nouveau la boîte et recommencez lentement.

### Le modèle ne semble pas utiliser le GPU

Vérifiez le diagnostic matériel, le statut du fournisseur d'exécution et les informations du pipeline. Un GPU compatible et ses pilotes sont nécessaires, mais la disponibilité effective dépend aussi des bibliothèques et du modèle. Consultez le journal avant de modifier les pilotes ou l'installation.

### Une commande est grisée ou absente

Certaines commandes ne sont disponibles que lorsqu'une source est ouverte, qu'une frame est affichée ou qu'une annotation est sélectionnée. Pour les actions d'annotation, faites un clic droit directement sur la boîte. Vérifiez aussi si le groupe de navigation correspondant est replié.

### L'application se comporte de manière inattendue

1. Notez l'opération effectuée juste avant le problème.
2. Ouvrez le journal des événements avec **Ctrl + Maj + L**.
3. Recherchez les messages associés à l'heure ou au composant concerné.
4. Exportez le journal si vous devez transmettre les informations pour un diagnostic.
5. Reproduisez le problème avec une source de test simple, si possible.

## 16. Bonnes pratiques pour un travail fiable

- Vérifiez le mode et le modèle avant chaque nouvelle analyse.
- Gardez une copie des vidéos, images et annotations sources.
- N'écrasez pas vos seules données originales lors d'un nettoyage ou d'un export.
- Utilisez des conventions de classes cohérentes dans tout un dataset.
- Contrôlez les boîtes et les classes avant d'utiliser les annotations pour l'entraînement.
- Évitez les fuites entre entraînement, validation et test, en particulier pour les images extraites d'une même vidéo.
- Notez la provenance des données, le modèle, les paramètres et la date de l'analyse.
- Exportez régulièrement les résultats et conservez une sauvegarde des projets.
- Pour examiner un détail, mettez la vidéo en pause, zoomez et avancez image par image.
- Ne présentez pas une prédiction automatique comme une annotation humaine vérifiée.

## 17. Glossaire

| Terme | Signification |
|---|---|
| **Frame** | Une image individuelle extraite d'une vidéo. |
| **Détection** | Résultat automatique qui localise un objet, souvent avec une boîte et un score. |
| **Boîte / bounding box** | Rectangle qui délimite la zone d'un objet dans l'image. |
| **Classe** | Catégorie attribuée à un objet, par le modèle ou par une correction humaine. |
| **Suivi / tracking** | Association des détections d'un même objet entre plusieurs frames. |
| **Annotation humaine** | Information ajoutée ou corrigée manuellement par l'utilisateur. |
| **Seuil de confiance** | Valeur minimale utilisée pour conserver certaines prédictions. |
| **Dataset** | Ensemble organisé d'images et, le cas échéant, de leurs annotations. |
| **Entraînement** | Partie du dataset utilisée pour apprendre les paramètres d'un modèle. |
| **Validation** | Partie utilisée pour suivre et ajuster le modèle pendant son développement. |
| **Test** | Partie réservée à l'évaluation finale, qui ne doit pas servir à ajuster le modèle. |
| **Export** | Création d'un fichier ou paquet de résultats utilisable en dehors de l'écran courant. |

---

**Besoin d'aide ?** Ouvrez le journal des événements pour examiner les messages de l'application. Pour retrouver rapidement une explication, ouvrez ce manuel avec **F1** et utilisez la recherche en haut de la fenêtre.
