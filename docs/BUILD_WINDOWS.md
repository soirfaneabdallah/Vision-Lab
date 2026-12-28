# Construction et livraison Windows de Vision Lab

## Édition distribuée

La configuration actuelle produit une édition **inférence** de Vision Lab. Elle charge les modèles ONNX intégrés, analyse les pipelines Poissons et Déchets, utilise les outils de vidéo/annotation/dataset disponibles et peut télécharger des versions de modèles lorsqu'une Release conforme est publiée.

Le paquet de construction `requirements-build.txt` utilise actuellement `onnxruntime` standard, sans fournisseur CUDA/TensorRT. **L'installateur par défaut est donc CPU-only pour l'inférence ONNX** : la présence d'une carte NVIDIA ne suffit pas à activer l'accélération GPU. Une édition GPU séparée devra être construite et validée avec `onnxruntime-gpu` et les versions CUDA/cuDNN compatibles avec les postes ciblés. Le diagnostic matériel avertit désormais lorsqu'une carte est présente mais qu'aucun fournisseur GPU ONNX n'est disponible.

Les frameworks d'entraînement (PyTorch, TensorFlow, Ultralytics et Transformers) ne sont volontairement pas inclus dans l'exécutable d'inférence afin de limiter la taille et les dépendances. **Cette édition ne permet pas d'entraîner un modèle depuis l'interface.** L'entraînement, l'évaluation et l'export ONNX automatisés constituent un chantier fonctionnel distinct ; il ne faut pas présenter cette fonction comme disponible dans l'installateur ci-dessous.

## Prérequis du poste de construction

- Windows 10 ou 11, 64 bits.
- Python 3.12, 64 bits, disponible via `py -3.12` ou `python`.
- Accès Internet pendant la construction pour installer les dépendances et récupérer le fichier externe DINOv2 (environ 84 Mio).
- Inno Setup 6 ou 7 pour compiler l'installateur.
- Espace disque suffisant pour l'environnement virtuel, le dossier PyInstaller et l'installateur compressé.

La machine des utilisateurs finaux n'a pas besoin de Python, PyInstaller ou Inno Setup.

## Construction complète

Ouvrir PowerShell dans le dossier racine du dépôt, puis exécuter :

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\build.ps1
```

La chaîne :
1. Vérifie Windows x64 et Python 3.12 x64.
2. Télécharge, si nécessaire, `dinov2_backbone.onnx.data` depuis la Release officielle `v1.0.0`.
3. Vérifie la taille exacte et le SHA-256 du fichier avant de l'accepter.
4. Crée l'environnement isolé `.venv-build` et installe `requirements-build.txt`.
5. Contrôle les imports runtime, la syntaxe et la suite de tests.
6. Construit le dossier autonome PyInstaller.
7. Vérifie que chaque ressource modèle est bien présente au même emplacement relatif que celui utilisé par l'application.
8. Lance `VisionLab.exe --verifier`, qui charge les modèles sur CPU et exécute une inférence synthétique pour les deux classifieurs obligatoires.
9. Compile l'installateur Inno Setup et génère un fichier SHA-256 à côté de celui-ci.

Pour ne construire que l'application :

```powershell
.\build_exe.ps1
```

Pour compiler l'installateur à partir d'un dossier `dist\VisionLab` déjà construit :

```powershell
.\build_installer.ps1 -Version 1.0.1
```

Pour recréer l'environnement de construction et réinstaller toutes ses dépendances :

```powershell
.\build_exe.ps1 -Force
```

Ne pas utiliser `-SkipTests` pour une livraison de laboratoire, sauf diagnostic exceptionnel documenté.

## Garantie d'un premier démarrage vierge

Le paquet EXE n'embarque pas les données de travail du poste de construction. Le
fichier `VisionLab.spec` utilise une liste blanche pour le dossier `models` :
seuls les poids de référence, leurs étiquettes, le sidecar DINOv2 vérifié et le
registre public des modèles sont distribués. Les modèles ajoutés localement,
versions installées, sélections de modèles, checkpoints et historiques ne sont
pas collectés.

Les paramètres d'un profil neuf prennent les valeurs de `DEFAULT_SETTINGS`
(par exemple auteur des rapports « Vision Lab », mode initial Poissons, thème
sombre, seuils par défaut et accélération GPU désactivée). Les chemins de sortie
sont résolus dans le profil utilisateur au premier lancement. Les registres de
sessions, expériences, annotations, événements et projets commencent sans
entrée ; leurs fichiers de données ne sont créés qu'au premier enregistrement.
L'initialisation du journal ne crée plus artificiellement un événement.

Après PyInstaller, `build_exe.ps1` vérifie le contenu du dossier `models`,
rejette les répertoires de travail à la racine du paquet et recherche les
principaux fichiers d'historique. Les tests unitaires vérifient également les
valeurs par défaut et l'état vide des magasins.

**Important :** cette garantie concerne le contenu distribué et un profil
utilisateur neuf. Une mise à jour d'une installation existante conserve
volontairement les préférences et données locales de cet utilisateur ; elles ne
sont pas supprimées par la reconstruction de l'EXE.

## Fichiers produits

| Fichier | Fonction |
|---|---|
| `dist\VisionLab\VisionLab.exe` | Exécutable de l'application |
| `dist\VisionLab\models\` | Modèles ONNX, fichier externe DINOv2, étiquettes et registre intégrés |
| `dist\installer\VisionLab_Setup_v1.0.1.exe` | Installateur Windows |
| `dist\installer\VisionLab_Setup_v1.0.1.exe.sha256` | Empreinte SHA-256 de l'installateur |

Le paquet PyInstaller utilise une structure sans sous-dossier `_internal` : les ressources sont placées sous `dist\VisionLab`, ce qui correspond aux chemins résolus par `ModelManager` et à la structure copiée par Inno Setup.

## Installation sur le poste du laboratoire

Les visuels `installer-small.bmp` et `installer-panel.bmp` sont générés automatiquement par `prepare_installer_assets.ps1` et ne doivent pas être édités manuellement. L'installateur utilise un assistant Inno Setup personnalisé : panneau latéral bleu nuit avec le logo, bannière carrée, typographie Segoe UI, pages de bienvenue et de fin personnalisées, lien vers le dépôt, icônes du produit pour les raccourcis et le désinstalleur, et langues française et anglaise. Sur Inno Setup 6.6+, le thème Polar peut suivre le thème clair/sombre de Windows. Il s'installe sans demander de droits administrateur.

Tous les modèles intégrés sont contenus dans l'installateur : **aucun téléchargement réseau n'est nécessaire pendant l'installation**. Les nouveaux modèles téléchargés depuis une Release sont conservés séparément sous :

```text
%LOCALAPPDATA%\Vision Lab\models\versions\
```

À la désinstallation, l'utilisateur peut choisir de conserver ou de supprimer ses modèles téléchargés, projets, annotations, résultats et journaux.

## Contrôles manuels à effectuer avant remise officielle

Le smoke test automatique vérifie le démarrage du runtime ONNX et une inférence synthétique des deux classifieurs. Il ne remplace pas une réception sur une machine Windows vierge. Avant livraison au laboratoire, effectuer au minimum :

- Installer sur une machine ou VM Windows x64 sans Python et sans environnement de développement.
- Vérifier l'ouverture de l'application, le guide de première utilisation, l'icône, les menus, les Paramètres et les journaux.
- Tester un échantillon de poissons et un échantillon de déchets connus ; contrôler les étiquettes, résultats et exportations.
- Tester l'ouverture, la lecture, la pause, le déplacement dans la vidéo et la fermeture d'un fichier vidéo réel.
- Tester la caméra disponible dans le laboratoire et, séparément, les fonctions réseau si elles sont utilisées.
- Vérifier les chemins de données, la conservation des projets et des annotations après redémarrage.
- Tester l'installation sans réseau une fois l'installateur construit.
- Tester le téléchargement et l'activation d'une version distante uniquement après publication d'un manifeste `visionlab-models.json` et de ses assets dans une même GitHub Release.
- Désinstaller en choisissant successivement la conservation puis la suppression des données dans deux environnements de test distincts.

## Modèles publiés en ligne

Le catalogue distant utilise le manifeste `visionlab-models.json`. Chaque version Poissons doit fournir ses composants `dinov2`, `fish` et `fish_labels` ensemble. Cette règle empêche l'application de réutiliser par erreur les noms de classes d'un ancien classifieur. Le pipeline Déchets requiert `waste_direct`. La procédure de publication est détaillée dans [MODEL_VERSIONING.md](MODEL_VERSIONING.md).

La Release publique actuellement utilisée pour le fichier DINOv2 est `v1.0.0`. Elle ne contient pas encore de manifeste `visionlab-models.json` : le mécanisme est en place, mais aucun nouveau modèle ne peut apparaître dans le catalogue distant avant cette publication.

## Signature éditeur

L'installateur porte l'icône de Vision Lab, mais cette chaîne ne signe pas le binaire. Pour qu'un poste Windows affiche un éditeur vérifié et pour une remise institutionnelle, il faudra signer l'exécutable et l'installateur avec un certificat Authenticode de l'organisation/laboratoire, puis vérifier les signatures sur les fichiers livrés. Ne pas utiliser une identité ou un certificat qui n'appartient pas à l'organisme responsable.
