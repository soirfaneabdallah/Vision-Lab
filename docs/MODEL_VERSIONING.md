# Gestion et publication des versions de modèles Vision Lab

## Stockage local

Les modèles versionnés sont conservés dans le dossier utilisateur de Vision Lab, séparément des ressources embarquées dans PyInstaller :

```text
models/
└── versions/
    ├── fish/
    │   └── 2.0.0/
    │       ├── visionlab_model.json
    │       ├── dinov2_backbone.onnx
    │       ├── classifier_fish.onnx
    │       └── classifier_fish.names
    └── waste/
        └── 1.4.0/
            ├── visionlab_model.json
            └── classifier_waste_direct.onnx
```

Sous Windows installé, le dossier utilisateur est `%LOCALAPPDATA%\Vision Lab\models`.

## Manifeste d'une version installée

Chaque version contient `visionlab_model.json`. Exemple :

```json
{
  "schema_version": "1.0",
  "pipeline": "fish",
  "version": "2.0.0",
  "name": "Fish Vision 2.0",
  "description": "Nouvelle version du pipeline poissons.",
  "requirements": {
    "ram_gb": 8,
    "disk_gb": 2,
    "vram_gb": 4,
    "gpu": false
  },
  "components": {
    "dinov2": "dinov2_backbone.onnx",
    "fish": "classifier_fish.onnx",
    "fish_labels": "classifier_fish.names"
  }
}
```

Le pipeline poissons exige `dinov2`, `fish` et `fish_labels` : les poids et les noms de classes doivent toujours provenir de la même version afin d’éviter d’associer un classifieur à des étiquettes périmées. Le composant facultatif `anomaly` peut être inclus. Le pipeline déchets exige `waste_direct`. Les détecteurs YOLO sont gérés séparément du catalogue de versions des classifieurs. Les fichiers doivent être des noms simples sans chemin.

## Manifeste d'une GitHub Release

Pour que Vision Lab détecte et propose une nouvelle version, joindre à la GitHub Release un asset nommé exactement `visionlab-models.json`. Les poids doivent être joints comme assets séparés à cette même Release.

Exemple du contenu de `visionlab-models.json` :

```json
{
  "schema_version": "1.0",
  "models": [
    {
      "id": "fish-2.0.0",
      "pipeline": "fish",
      "version": "2.0.0",
      "name": "Fish Vision 2.0",
      "description": "Pipeline poissons validé.",
      "requirements": {
        "ram_gb": 8,
        "disk_gb": 2,
        "vram_gb": 4,
        "gpu": false
      },
      "components": {
        "dinov2": "dinov2_backbone.onnx",
        "fish": "classifier_fish.onnx",
        "fish_labels": "classifier_fish.names"
      },
      "files": [
        {
          "filename": "dinov2_backbone.onnx",
          "asset_name": "fish-v2-dinov2.onnx",
          "size_bytes": 123456,
          "sha256": "REMPLACER_PAR_64_CARACTERES_HEXADECIMAUX"
        },
        {
          "filename": "classifier_fish.onnx",
          "asset_name": "fish-v2-classifier.onnx",
          "size_bytes": 123456,
          "sha256": "REMPLACER_PAR_64_CARACTERES_HEXADECIMAUX"
        }
      ]
    }
  ]
}
```

Les noms `asset_name` doivent correspondre exactement aux assets de la Release. Les tailles et empreintes SHA-256 doivent être calculées sur les fichiers définitifs. Les valeurs d'exemple ci-dessus sont des placeholders, pas des valeurs publiables.

Pour générer automatiquement ce manifeste avec les tailles et SHA-256 calculés sur les fichiers locaux, utiliser le script fourni :

```powershell
python tools/build_model_release_manifest.py --pipeline fish --version 2.0.0 --directory .\\exports\\fish-v2 --component dinov2=dinov2_backbone.onnx --component fish=classifier_fish.onnx --component fish_labels=classifier_fish.names --file dinov2_backbone.onnx.data --ram-gb 8 --disk-gb 2 --vram-gb 4 --output visionlab-models.json
```

Le script produit le manifeste, mais ne publie pas la Release à votre place. Joindre `visionlab-models.json` et chaque fichier référencé comme assets de la même GitHub Release. Pour un pipeline déchets, utiliser `--pipeline waste` et `--component waste_direct=classifier_waste_direct.onnx`.

## Détection, téléchargement et activation

Au démarrage, Vision Lab vérifie les Releases en arrière-plan sans retarder l'ouverture de la fenêtre. Une notification est affichée lorsqu'une version déclarée dans un manifeste n'est pas installée. Dans Paramètres, l'utilisateur peut actualiser le catalogue et télécharger la version choisie.

Avant le téléchargement, Vision Lab exécute un diagnostic matériel local. Les insuffisances connues et les ressources non vérifiées sont présentées à l'utilisateur ; il peut annuler ou poursuivre. Chaque fichier est téléchargé dans un répertoire temporaire, puis contrôlé par taille et SHA-256. Le dossier de version n'est publié localement qu'après vérification de tous les composants.

Après téléchargement, le modèle n'est pas activé automatiquement. L'utilisateur choisit séparément la version active des pipelines Poissons et Déchets. Le runtime tente de charger les composants ; si le chargement échoue, la sélection précédente est restaurée. Les versions antérieures et les modèles intégrés ne sont jamais supprimés automatiquement.

La sélection active est conservée dans `active_model_versions.json`.

## Règles de publication

- Publier les poids et le manifeste dans la même GitHub Release.
- Calculer SHA-256 après export final des fichiers.
- Indiquer des exigences matérielles mesurées et réalistes.
- Ne jamais réutiliser une même version pour des poids différents.
- Vérifier le chargement de chaque pipeline avant de publier la Release.
- Ne pas supprimer les versions antérieures sans politique de migration explicite.
