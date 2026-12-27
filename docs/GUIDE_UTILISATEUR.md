# Guide d'utilisation de Vision Lab

Bienvenue dans **Vision Lab**. Ce guide explique les commandes principales, les gestes de la souris, les menus contextuels et les raccourcis clavier.

> Astuce : appuyez sur **F1** à tout moment pour ouvrir ce guide. Dans le visualiseur, faites un **clic droit** pour afficher les commandes adaptées à l'image et aux annotations.

## 1. Découvrir l'interface

- **Visualiseur central** : affiche la vidéo ou l'image analysée, les boîtes de détection et les annotations.
- **Panneau des détections** : présente les objets détectés et les informations associées.
- **Barre de contrôle inférieure** : permet de charger une source, démarrer ou mettre en pause le traitement, arrêter, naviguer dans la vidéo et consulter les analyses.
- **Navigation latérale** : donne accès aux sessions, à l'analyse temporelle, à l'historique avancé, à l'atelier de datasets, aux projets, au laboratoire de modèles et aux paramètres.
- **Menus supérieurs** : regroupent les commandes générales, le choix du mode, le journal et l'aide.

Les commandes visibles restent le moyen principal d'utiliser l'application. Les menus contextuels et les raccourcis clavier offrent des accès rapides supplémentaires.

## 2. Charger une source et démarrer

### Vidéo depuis l'ordinateur
1. Cliquez sur le bouton **Charger une vidéo** dans la barre inférieure, ou utilisez **Ctrl+O**.
2. Sélectionnez un fichier vidéo compatible.
3. Cliquez sur **Lecture** ou appuyez sur **Espace** pour démarrer ou mettre en pause le traitement.
4. Cliquez sur **Arrêter** pour arrêter le traitement.

### Caméra et images
- **Webcam locale** : ouvre le flux de la caméra connectée à l'ordinateur.
- **Connecter un smartphone** : lance le parcours de connexion à une caméra distante.
- Le menu du bouton **Images / mosaïque** permet d'analyser une image, d'importer une image pour annotation manuelle ou d'analyser un dossier d'images.

Le raccourci **F5** démarre le traitement. Il ne remplace pas la commande Lecture/Pause.

## 3. Contrôler le visualiseur

### Zoom et déplacement
- Utilisez **+** et **−** de la barre du visualiseur pour modifier le zoom.
- **Ajuster** adapte l'image à la zone visible.
- **Taille réelle** affiche l'échelle native lorsque cela est possible.
- Avec la molette de la souris, utilisez le geste de zoom prévu par le visualiseur.
- Lorsque l'image est agrandie, faites glisser l'image pour vous déplacer dans sa zone.

### Actions disponibles par clic droit
Dans le visualiseur ou directement sur l'image, le clic droit ouvre un menu contextuel. Selon le contexte, il propose :
- agrandir, réduire, ajuster à la fenêtre et afficher à taille réelle ;
- charger une vidéo et choisir le mode d'analyse (poissons ou déchets) ;
- basculer en plein écran ;
- activer ou désactiver le suivi ;
- afficher ou masquer les annotations ;
- démarrer ou terminer le dessin d'une annotation ;
- ouvrir l'historique des annotations de la session ;
- arrêter le traitement, capturer l'image courante et vider l'écran ;
- lorsqu'une boîte est sélectionnée : modifier sa classe, consulter ses révisions, annuler/rétablir une correction ou supprimer la boîte.

Un clic droit sur une boîte permet d'abord de sélectionner cette boîte afin d'afficher les actions qui lui sont propres.

## 4. Annoter et corriger les détections

1. Activez **Dessiner** dans la barre du visualiseur ou dans le menu contextuel.
2. Dessinez un rectangle autour de l'objet dans l'image.
3. Choisissez ou saisissez le libellé de la classe lorsque l'application le demande.
4. Pour corriger une détection existante, sélectionnez sa boîte puis utilisez l'éditeur de classe.
5. Pour déplacer une boîte, faites glisser son intérieur. Pour la redimensionner, faites glisser une poignée située sur son bord ou sur un coin.
6. Utilisez **Révisions** pour consulter l'historique d'une annotation.
7. Les commandes **Annuler** et **Rétablir** permettent de parcourir les corrections prises en charge.

Les raccourcis **Ctrl+Alt+Z** et **Ctrl+Alt+Y** annulent et rétablissent une correction pour l'annotation sélectionnée. Ces commandes ne remplacent pas une sauvegarde ou un export du projet.

## 5. Naviguer dans une vidéo

- **Espace** : lecture / pause.
- **Maj + Flèche gauche** : reculer d'une image.
- **Maj + Flèche droite** : avancer d'une image.
- La barre de progression permet de se déplacer dans la vidéo.
- Le sélecteur de vitesse permet de ralentir ou d'accélérer la lecture d'un fichier vidéo. La vitesse de lecture ne modifie pas volontairement la cadence d'inférence configurée.

La navigation image par image est destinée à l'inspection précise et à l'annotation. Elle met la lecture en pause afin de stabiliser l'image examinée.

## 6. Analyses, sessions et projets

- **Indicateurs de session** : consulter les métriques et les informations analytiques de la session.
- **Carte de densité** : visualiser les zones d'apparition fréquente.
- **Analyse temporelle** : examiner l'évolution des observations dans le temps.
- **Sessions** et **Historique avancé** : retrouver les sessions et événements enregistrés.
- **Atelier de datasets** : préparer et examiner les images destinées aux jeux de données.
- **Projets** : organiser les données et les travaux par projet.
- **Laboratoire de modèles** : consulter les outils de gestion et d'évaluation des modèles.
- **Paramètres** : configurer le mode, les modèles, le dossier de sortie et les options de l'application.

Les intitulés et options disponibles peuvent dépendre du mode actif (poissons ou déchets), de la source ouverte et des modèles installés.

## 7. Raccourcis clavier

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
| **Ctrl + Maj + R** | Vider l'écran sans fermer la source vidéo |
| **Ctrl + Maj + T** | Activer / désactiver le suivi |
| **Ctrl + Maj + A** | Afficher / masquer les annotations |
| **Ctrl + Maj + D** | Afficher / masquer le panneau des détections |
| **Ctrl + Maj + L** | Ouvrir le journal des événements |
| **Ctrl + T** | Changer le thème |
| **Ctrl + Alt + Z** | Annuler la correction de l'annotation sélectionnée |
| **Ctrl + Alt + Y** | Rétablir la correction de l'annotation sélectionnée |

Certains raccourcis nécessitent une source ouverte ou une annotation sélectionnée. Si un champ de saisie est actif, les raccourcis de navigation et de lecture qui pourraient gêner la saisie ne sont pas exécutés.

## 8. Conseils et dépannage

- **Aucune image visible** : vérifiez qu'une vidéo, une caméra ou une image a bien été ouverte. Utilisez le bouton de capture seulement lorsqu'une frame est disponible.
- **Lecture inactive** : chargez d'abord une source compatible ; les commandes de lecture sont activées lorsqu'une source est prête.
- **Annotation impossible** : activez le mode Dessiner. Pour corriger une boîte existante, sélectionnez-la d'abord.
- **Une commande est désactivée** : elle peut nécessiter une source, une frame ou une annotation sélectionnée.
- **Besoin d'une commande rapide** : essayez le clic droit dans le visualiseur.
- **Besoin d'aide supplémentaire** : consultez le journal des événements depuis le menu Journal. Il peut aider à comprendre les erreurs et les opérations récentes.

## 9. Bonnes pratiques

1. Vérifiez le mode actif avant de lancer une analyse.
2. Contrôlez les boîtes et les classes avant d'utiliser les résultats dans un dataset.
3. Enregistrez et exportez régulièrement les travaux importants.
4. Utilisez l'historique des révisions pour vérifier les corrections.
5. Pour une inspection fine, mettez la lecture en pause et avancez image par image.
