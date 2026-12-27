# Audit fonctionnel et feuille de route — Vision Lab

Date : 27 décembre 2026
Branche auditée : `maintenance/audit-stabilisation-2026-12`
Commit audité : `267d8e0358b3a29a397963be1744a78e5d4a3185`

## Objectif

Faire évoluer Vision Lab vers une plateforme modulaire de recherche et d'analyse en vision par ordinateur, sans remplacer les composants existants ni casser les workflows validés.

Cet audit distingue les composants présents dans le dépôt des fonctionnalités qui nécessitent encore une intégration ou une validation de bout en bout. La présence d'un fichier ou d'un écran ne suffit pas à considérer une fonctionnalité comme opérationnelle.

## 1. État initial observé

| Domaine | Éléments déjà présents dans le dépôt | État initial / travail restant |
|---|---|---|
| Annotation | Éditeur dans `fishid/ui/viewer_widget.py`, stockage dans `fishid/core/annotation_store.py`, intégration analytique et tests | Base fonctionnelle en cours de stabilisation. Ajouter historique réel, annulation/rétablissement, validation des suppressions et tests d'interaction complets. Le redimensionnement vient d'être corrigé dans le code, mais reste à confirmer sur le poste utilisateur. |
| Lecteur vidéo | Contrôleur vidéo, lecteur Qt, timeline et contrôles de lecture | Vérifier la navigation image par image, la précision du seek, la synchronisation avec les annotations et le tracking, et la reprise d'une session. |
| Modèles IA | Gestionnaire de modèles, registre, compatibilité, installation, détecteurs et classifieurs | Les modèles sont gérés, mais il manque un espace d'expérimentation unifié pour comparer des versions/configurations et conserver les résultats reproductibles. |
| Analyse scientifique | `AnalysisDataManager`, tableau de bord analytique, matrice de confusion, métriques par classe, morphométrie et analyse temporelle | Socle déjà présent. Vérifier l'exactitude des dénominateurs, la séparation prédictions/références humaines et les exports sur des jeux de test contrôlés. |
| Données / datasets | Constructeur de datasets, partage, détection de doublons, atelier de datasets | Plusieurs briques existent. Il manque une gestion de projets indépendante et une reprise cohérente de l'espace de travail complet. |
| Diagnostic | `core/diagnostics.py` et `ui/performance_monitor.py` | Diagnostic logiciel/matériel avec consentement et indicateurs CPU/RAM/GPU partiels. Compléter la latence d'inférence, la VRAM totale/utilisée, l'état des fournisseurs ONNX et les journaux exploitables. |
| Rapports | Générateur PDF et contrôleur d'export | Génération PDF existante, mais rapport encore limité. Ajouter les métriques scientifiques, les erreurs, les graphiques, la traçabilité de l'expérience et les annotations humaines. |
| Expérience utilisateur | Coquille, navigation, thèmes, paramètres, barre d'état, raccourcis du lecteur | Consolider la cohérence entre les modules, les états vides, les erreurs, la navigation et la persistance des paramètres. |

## 2. Écarts prioritaires confirmés par l'inspection du code

1. **Historique d'annotation incomplet** : le stockage conserve l'état courant d'une annotation identifiée, mais ne constitue pas encore un journal de révisions permettant d'annuler et de rétablir chaque opération.
2. **Gestion de projets non centralisée** : les données sont principalement organisées autour du dossier de sortie global et des sessions. Aucun gestionnaire de projets autonome n'apparaît dans l'arborescence actuelle.
3. **Expériences et benchmarks non unifiés** : la gestion des modèles existe, mais aucun gestionnaire d'expériences/benchmarks dédié n'apparaît dans l'arborescence actuelle.
4. **Active Learning non intégré** : aucun module dédié de sélection/priorisation des échantillons incertains n'apparaît dans l'arborescence actuelle.
5. **Rapport scientifique à enrichir** : le générateur PDF présente des statistiques descriptives, des indices écologiques et des images par classe ; il n'intègre pas encore l'ensemble des tableaux d'évaluation disponibles dans le gestionnaire analytique.
6. **Mesures de performance partielles** : le moniteur d'interface affiche CPU/RAM et une mesure de mémoire PyTorch allouée, mais pas une télémétrie complète et unifiée des traitements PyTorch/ONNX.

## 3. Ordre d'implémentation

### Phase 1 — Fiabiliser le flux de travail visuel

- Finaliser et tester le dessin, la sélection, le déplacement et le redimensionnement.
- Rendre les corrections humaines persistantes et distinctes des prédictions.
- Ajouter annulation/rétablissement et historique des modifications.
- Traiter explicitement les faux positifs et les objets manqués.
- Vérifier la synchronisation frame, détection, annotation et piste.

### Phase 2 — Projets et données

- Créer, ouvrir, renommer, archiver et reprendre plusieurs projets.
- Définir un manifeste de projet avec sources, datasets, modèles, paramètres et sessions.
- Ajouter sauvegarde sûre et détection des ressources manquantes.
- Compléter les imports/exports de formats d'annotation documentés.
- Ajouter un inspecteur qualité des datasets : doublons, boîtes invalides, classes incohérentes et images manquantes.

### Phase 3 — Model Lab et reproductibilité

- Centraliser les versions et configurations de modèles.
- Exécuter des benchmarks sur les mêmes données et conditions.
- Enregistrer accuracy, précision, rappel, F1, latence, FPS et métriques propres à la tâche.
- Conserver les paramètres, versions logicielles, matériel et résultats de chaque expérience.
- Permettre la comparaison de deux expériences.

### Phase 4 — Analyses et rapports

- Consolider les métriques par classe et les analyses d'erreurs.
- Ajouter l'analyse des prédictions incertaines et des corrections humaines.
- Ajouter les statistiques temporelles et morphométriques pertinentes.
- Générer des rapports PDF reproductibles avec tableaux, graphiques, exemples et méthodologie.
- Garantir que les indicateurs ne confondent pas nombre de pistes, observations et individus biologiques.

### Phase 5 — Diagnostic et expérience utilisateur

- Compléter la télémétrie CPU, RAM, GPU, VRAM, latence et fournisseurs ONNX.
- Ajouter un journal d'événements consultable et exportable.
- Uniformiser les états de chargement, erreurs, confirmations et états vides.
- Consolider les paramètres centralisés, les raccourcis et la navigation.
- Vérifier les parcours complets sur Windows.

### Phase 6 — Fonctions différenciantes

- Ajouter Active Learning avec critères explicites de sélection des échantillons.
- Ajouter Human-in-the-loop de bout en bout : correction, validation, export du dataset et traçabilité.
- Ajouter le repérage d'événements vidéo uniquement lorsque les critères sont définis et évaluables.

## 4. Règles de qualité pour chaque livraison

- Une amélioration par lot cohérent, avec périmètre annoncé.
- Lire le code actuel avant toute modification et conserver les API utilisées ailleurs.
- Ajouter des tests unitaires et des tests de workflow lorsque cela est possible.
- Exécuter la CI Windows/Python 3.12.
- Vérifier les différences Git et ne pas modifier de modules hors périmètre.
- Ne jamais déclarer une fonction validée sur la seule base de la présence d'un bouton ou d'un test d'import.
- Conserver les fonctionnalités déjà validées par l'utilisateur.

## 5. État des vérifications au moment de l'audit

La CI GitHub Actions du commit audité `267d8e0358b3a29a397963be1744a78e5d4a3185` est terminée avec succès (workflow Windows / Python 3.12). Cela valide la compilation Python et la suite de tests automatisés existante, mais ne remplace pas les essais manuels des parcours vidéo, annotation, GPU et export PDF.

## 6. Limites de cet audit

Cet audit est basé sur l'arborescence et les sources du dépôt à la date indiquée. Les états fonctionnels qui nécessitent une caméra, un GPU, de longues vidéos ou une validation visuelle restent à confirmer dans l'application Windows. Les nouvelles fonctions seront livrées progressivement ; ce document ne prétend pas qu'elles sont déjà implémentées.

---

## 7. Suivi d'implémentation — mise à jour du 27 décembre 2026

Cette section complète l'état initial ci-dessus. Elle distingue les fonctions ajoutées, les tests automatisés passés et les validations qui nécessitent encore l'application Windows.

| Domaine | Travaux ajoutés depuis l'audit initial | Vérification |
|---|---|---|
| Annotation | Journal append-only des révisions, restauration, annulation/rétablissement persistants, maintien des annotations supprimées comme éléments non affichés mais sélectionnables pour pouvoir les rétablir. Double-clic et clic droit ouvrent l'édition du libellé. | Tests du stockage et des séquences undo/redo passés ; intégration de l'interface passée en CI. Le déplacement est confirmé par l'utilisateur ; le redimensionnement doit encore être confirmé après le dernier correctif. |
| Lecteur vidéo | Navigation image par image, raccourcis et timeline en millisecondes déjà présents dans le dépôt ; les conversions frame/temps sont testées. | Tests de conversion passés. Le parcours complet avec vidéos réelles et synchronisation des annotations reste à valider sur Windows. |
| Projets | Restauration d'archives ZIP, validation des chemins, liens symboliques, types de fichiers, chiffrement et taille du manifeste ; inspection des ressources locales manquantes. | Tests de création/restauration, de sécurité et d'inspection des ressources passés sur plusieurs commits. Dernier durcissement ZIP en attente de sa CI. |
| Model Lab | Gestionnaire d'expériences et benchmark classification/détection COCO déjà présents ; conservation du contexte et comparaison de deux expériences. | CI précédente passée. Comparaison sur deux modèles/datasets réels à vérifier sur l'installation Windows. |
| Active Learning | Sélection least-confidence, entropie, marge et diversité par embeddings ; analyse d'un dossier non annoté, classement dans l'atelier, ouverture directe d'une image sélectionnée dans l'éditeur et export CSV. | CI passée pour le cœur et l'intégration de l'interface ; tests du worker d'inférence passés. Essai avec le modèle réellement chargé encore nécessaire. |
| Analyse et rapports | Traçabilité du modèle, du mode, des seuils, de la session et des performances ; ajout des métriques mAP@0.50 et AP50 par classe pour les rapports de détection. | Tests de génération PDF classification/détection passés. Vérification visuelle du PDF sur un vrai rapport à effectuer. |
| Diagnostic / journaux | Journal JSONL local avec rotation, capture des avertissements/erreurs, consultation dans l'interface et export CSV. Les journaux sont conservés dans le dossier du projet et inclus dans ses archives. | Tests du stockage, de la rotation, des filtres, de l'export et du handler logging passés ; intégration de l'interface passée en CI. |
| Démarrage / projet actif | Initialisation du gestionnaire d'expériences après résolution du dossier du projet actif, afin d'éviter une référence à un dossier non encore défini. | Vérification de syntaxe et CI Windows passées après le correctif. |

### Validations qui restent explicitement ouvertes

- Confirmer sur le poste utilisateur que les poignées de redimensionnement fonctionnent sur des boîtes petites, proches des bords et avec zoom.
- Tester annulation/rétablissement dans le lecteur après création, correction, déplacement, suppression et rejet d'un faux positif.
- Exécuter un parcours Active Learning complet avec un vrai classifieur : dossier d'images, classement, ouverture d'une image, annotation, sauvegarde et réouverture.
- Tester l'archivage puis la restauration d'un projet contenant réellement des datasets, annotations, sessions et journaux.
- Générer et inspecter visuellement des rapports PDF de classification et de détection.
- Vérifier les mesures GPU/VRAM/latence sur la machine équipée et sur un flux vidéo prolongé.
- Définir puis implémenter les critères mesurables de détection d'événements vidéo ; cette fonction n'est pas déclarée terminée.

**Règle de statut :** une CI réussie valide les tests automatisés exécutés, pas le fonctionnement de tous les parcours matériels ou visuels. Les validations utilisateur et les essais de bout en bout restent nécessaires avant de clore les domaines concernés.


## 8. Suivi complémentaire — corrections de fiabilité du 27 décembre 2026

| Sujet | Correction | Tests / état |
|---|---|---|
| Pied de page PDF | Positionnement explicite à la marge gauche et partage de la largeur utile entre le numéro de page et l'auteur. Le test vérifie les deux cellules et leur géométrie. | CI Windows/Python 3.12 passée sur `83dc0d3`. |
| Changement de projet / dossier | Sauvegarde de la session avant `VideoHandler.new_session()`. Un échec de persistance annule le changement au lieu de perdre les pistes. | Quatre tests de persistance ; CI passée sur `a36cad7`. |
| Benchmark classification | Chaque image de la partition test doit figurer dans les sommes de contrôle du manifeste. Une image non protégée bloque l'évaluation. | Tests de manifeste incomplet et image modifiée ; CI passée sur `2a61158`. |
| Benchmark COCO | Les images test et le fichier d'annotations COCO doivent être couverts par le manifeste. Les identifiants de classes YOLO zéro-indexés sont convertis correctement vers les IDs COCO. | Tests de couverture SHA-256 et de correspondance de la deuxième classe ; CI passée sur `9248725`. |
| Model Lab | Un nouveau benchmark efface les résultats précédents avant de charger le manifeste et le prédicteur ; une erreur ne peut pas laisser un ancien résultat présenté comme le nouveau. Le texte de l'interface mentionne classification et COCO. | CI passée sur `3ced3f5`. |
| Historique de session | Le journal peut conserver l'identifiant source de la session vidéo. Les anciennes entrées restent compatibles. | CI passée sur `29e21d7`. |
| Ressources de projet | Les références de session nouvellement enregistrées sont vérifiables ; les références anciennes non vérifiables restent signalées comme références historiques. Les datasets importés sont enregistrés dans le projet actif. | CI passée sur 88168c6. |
| Archives de projet | Les noms d'archives utilisent les microsecondes pour éviter l'écrasement de deux sauvegardes rapprochées. | CI passée sur 88168c6. |

### Statut de validation à ne pas confondre

Les commits mentionnés comme « CI passée » ont validé les tests automatisés Windows/Python 3.12. Les derniers changements de gestion des ressources et d'archivage doivent encore passer la CI. Les essais manuels du lecteur vidéo, du redimensionnement, du GPU et des exports restent ouverts.


## 9. Synchronisation vidéo et protection des sessions — validation du 27 décembre 2026

| Sujet | Correction | Validation |
|---|---|---|
| Synchronisation des overlays | À chaque frame affichée, le lecteur reconstruit les boîtes de cette frame et de la session courante. Une correction humaine remplace la prédiction associée ; les faux positifs et suppressions masquent la prédiction d'origine. | CI passée sur 8f41e07. |
| Navigation dans les frames | Les détections historiques sont récupérées lors d'une navigation en pause. Pendant la lecture, seules les détections de la frame courante sont affichées, ce qui évite de conserver les boîtes de la frame précédente et limite les parcours inutiles de l'historique. | CI passée sur 8f41e07. |
| Robustesse des annotations | Les enregistrements mal formés sont ignorés sans interrompre l'affichage. Le rafraîchissement conserve la sélection lorsque la boîte correspond toujours à la même prédiction. | CI passée sur 8f41e07. |
| Redimensionnement | Les huit poignées (quatre coins et quatre côtés) sont couvertes par des tests d'interaction. | CI passée sur fd95c5d ; 192 tests. |
| Sauvegarde des sessions | La signature tient compte du nombre de pistes, des observations et des détections non suivies. L'historique met à jour l'entrée d'une même session au lieu de créer des doublons après pause/reprise. | CI passée sur 8f41e07 ; 200 tests. |
| Changement de source | Le lecteur vérifie la sauvegarde avant de fermer ou remplacer la source. Si la persistance échoue, le changement est annulé et l'erreur est signalée. Une vérification supplémentaire est faite après l'arrêt du traitement. | CI passée sur 8f41e07 ; 200 tests. |

### Validation restante

Les tests automatisés Windows/Python 3.12 sont verts sur le dernier commit de code 8f41e07 (200 tests). Cela ne remplace pas les essais dans l'installation Windows de l'utilisateur : redimensionnement avec sa résolution, déplacement, création/suppression de boîtes, navigation vers des frames déjà annotées, reprise vidéo et export d'un dataset depuis un projet actif.
