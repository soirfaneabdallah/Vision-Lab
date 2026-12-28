# Gestion des versions de modèles Vision Lab

## Stockage local

Les modèles téléchargés doivent être conservés dans le répertoire utilisateur de Vision Lab, jamais dans le répertoire temporaire de PyInstaller :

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

Sous Windows installé, le gestionnaire de modèles utilise le dossier utilisateur Vision Lab situé sous `%LOCALAPPDATA%\Vision Lab\models`.

## Manifeste obligatoire

Chaque version doit contenir `visionlab_model.json`. Le manifeste décrit explicitement les composants runtime. Exemple pour le pipeline poissons :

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
    "fish": "classifier_fish.onnx"
  }
}
```

Pour le pipeline déchets, le composant obligatoire est `waste_direct`. Le pipeline poissons exige `dinov2` et `fish`. Les composants facultatifs autorisés sont `anomaly` et `yolo` pour poissons, et `yolo` pour déchets.

Les noms de fichiers du manifeste doivent être des noms simples, sans chemin absolu, sous-dossier, parent directory ou traversal. Le manifeste doit être cohérent avec le dossier qui le contient : le champ `pipeline` doit être `fish` ou `waste`, et `version` doit correspondre au nom du dossier.

## Sélection et retour arrière

Le fichier `active_model_versions.json` conserve une sélection indépendante pour chaque pipeline. Exemple :

```json
{
  "fish": "2.0.0",
  "waste": "1.4.0"
}
```

La sélection n'est enregistrée qu'après vérification de la présence des composants. Lors de l'activation, Vision Lab tente réellement de charger les modèles. Si le pipeline ne se charge pas, la sélection précédente est restaurée et le runtime recharge la version précédente ou les modèles intégrés.

Les versions précédentes ne sont pas supprimées automatiquement.

## Publication future sur GitHub

Pour publier une version, préparer le dossier correspondant et son manifeste, vérifier les poids ONNX et les fichiers de classes, calculer les empreintes SHA-256 des artefacts, puis joindre les fichiers à une GitHub Release. La prochaine étape d'intégration du catalogue distant devra relier les métadonnées de cette Release à ce manifeste et installer les fichiers dans le dossier versionné. Ne pas publier un manifeste sans les fichiers correspondants ni annoncer des exigences matérielles non mesurées.

## Compatibilité matérielle

Le module `fishid.core.model_version_store.assess_hardware_compatibility` compare les exigences RAM, espace disque et VRAM lorsqu'elles sont renseignées. Une valeur matérielle inconnue est signalée comme inconnue, et non interprétée comme une incompatibilité certaine. Les avertissements ne doivent pas interdire à l'utilisateur de poursuivre.
