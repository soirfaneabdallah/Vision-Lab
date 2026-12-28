# Vision Lab

### Plateforme scientifique d'analyse visuelle de la biodiversité marine et des déchets 

Vision Lab est une application de vision par ordinateur destinée à l'analyse d'images et de vidéos sous-marines. Elle vise à accompagner les biologistes marins, les écologues, les chercheurs et les laboratoires dans l'observation, l'identification et l'analyse des organismes marins ainsi que des déchets présents dans les environnements aquatiques.

Le projet combine détection d'objets, apprentissage profond, classification visuelle et suivi multi-objets afin de construire une chaîne d'analyse adaptée aux données visuelles scientifiques.

L'application dispose d'une interface graphique de bureau développée avec **Python et PySide6**, conçue pour fonctionner sous Windows et exploiter les ressources matérielles disponibles, notamment les GPU NVIDIA.

---

## 1. Objectifs scientifiques

Vision Lab poursuit plusieurs objectifs :

- Automatiser la détection et l'identification des espèces marines.
- Faciliter l'analyse de séquences vidéo sous-marines.
- Suivre les objets détectés au fil des images.
- Étudier la diversité des organismes observés.
- Détecter et classifier différentes catégories de déchets aquatiques.
- Faciliter l'exploitation des observations pour des analyses écologiques.
- Fournir des outils de visualisation, de validation et d'exportation des résultats.

L'application est conçue comme un outil d'assistance à l'analyse scientifique. Les résultats automatiques doivent pouvoir être examinés et validés par les utilisateurs.

## 2. Architecture de vision par ordinateur

La chaîne de traitement repose sur plusieurs composants complémentaires.

| Composant               | Technologie                | Rôle                                        |
| ----------------------- | -------------------------- | ------------------------------------------- |
| Détection d'objets      | YOLOv8n                    | Localisation des objets dans les images     |
| Représentation visuelle | DINOv2                     | Extraction de caractéristiques visuelles    |
| Classification          | Modèles profonds entraînés | Identification des catégories et espèces    |
| Suivi multi-objets      | BoT-SORT                   | Association des détections entre les images |
| Inférence optimisée     | ONNX Runtime               | Exécution optimisée des modèles             |
| Traitement vidéo        | OpenCV                     | Lecture et traitement des séquences         |
| Interface graphique     | PySide6                    | Interaction avec l'application              |

### 2.1. Détection

YOLOv8n est utilisé pour localiser les objets d'intérêt dans les images et les séquences vidéo.

Chaque détection peut être représentée par :

- Une boîte englobante.
- Une classe prédite.
- Un score de confiance.
- Une position dans l'image.

### 2.2. Extraction de représentations et classification

DINOv2 fournit des représentations visuelles permettant de caractériser les objets détectés.

Ces représentations sont exploitées par les composants de classification afin d'identifier les espèces ou les catégories d'intérêt.

### 2.3. Suivi multi-objets

BoT-SORT permet d'associer les objets détectés entre plusieurs images et de leur attribuer des identifiants de suivi.

Cette étape permet notamment d'étudier :

- La continuité des observations.
- Les trajectoires apparentes.
- La présence des objets dans les séquences.
- Les variations temporelles des observations.

Un identifiant de suivi représente une piste informatique et ne constitue pas, à lui seul, une identification biologique certaine d'un individu.

## 3. Domaines d'application

### 3.1. Identification des espèces marines

Le projet comprend un système de classification consacré à l'identification de **28 espèces de poissons** à partir d'images et de séquences vidéo sous-marines.

Les objectifs sont :

- Détecter les poissons.
- Extraire leurs caractéristiques visuelles.
- Prédire leur catégorie taxonomique parmi les classes apprises.
- Associer les observations aux pistes de suivi.
- Faciliter l'examen des prédictions.

Les performances rapportées pour le système de classification sont de 96 % d'exactitude et un score F1 macro de 0,955 dans le cadre de l'évaluation réalisée.

Ces résultats correspondent à un protocole expérimental donné et ne constituent pas une garantie de performance sur toutes les conditions sous-marines.

### 3.2. Identification des déchets aquatiques

Vision Lab prévoit également l'analyse de déchets présents dans les environnements aquatiques.

Le système s'intéresse notamment à cinq catégories :

- Plastique.
- Métal.
- Verre.
- Organique.
- Textile.

L'objectif est de faciliter l'observation, la classification et l'analyse de la distribution des déchets dans les séquences étudiées.

Les performances de ce module doivent être évaluées indépendamment de celles du système d'identification des poissons.

## 4. Analyse écologique

Les observations issues du traitement vidéo peuvent alimenter des indicateurs descriptifs de diversité.

Les indicateurs envisagés comprennent :

| Indicateur             | Description                                                 |
| ---------------------- | ----------------------------------------------------------- |
| Richesse spécifique    | Nombre de catégories ou espèces observées                   |
| Indice de Shannon      | Diversité tenant compte de la richesse et de la répartition |
| Indice de Simpson      | Mesure de la concentration ou de la diversité               |
| Équitabilité de Pielou | Régularité de la distribution des observations              |

Ces indicateurs doivent être interprétés en fonction du protocole d'acquisition, de la qualité des identifications et des éventuelles répétitions de suivi.

Le nombre de pistes détectées ne doit pas être assimilé automatiquement à l'abondance réelle des individus dans un milieu naturel.

## 5. Sources de données

L'application est conçue pour exploiter plusieurs sources visuelles :

- Fichiers vidéo.
- Images individuelles.
- Webcam.
- Caméras IP.
- Caméras d'action, notamment GoPro.
- Vidéos et images issues de dispositifs mobiles.

La disponibilité effective de chaque source dépend de son intégration dans la version utilisée.

## 6. Interface et fonctionnalités applicatives

L'interface graphique repose sur PySide6 et vise à regrouper les opérations d'acquisition, de traitement, de visualisation et d'analyse.

Le périmètre fonctionnel comprend :

- Chargement et lecture des vidéos.
- Chargement et analyse des images.
- Visualisation des détections.
- Affichage des identifiants de suivi.
- Consultation des classifications.
- Affichage des statistiques.
- Gestion de l'historique et des sessions.
- Paramétrage des modèles et des seuils.
- Gestion des résultats et des prédictions.

Des fonctionnalités complémentaires sont prévues dans le périmètre du projet :

- Correction manuelle des prédictions.
- Ajout de classes personnalisées.
- Exportation de rapports scientifiques au format PDF.
- Configuration des paramètres d'inférence.
- Gestion des ressources CPU et GPU.

## 7. Technologies utilisées

| Domaine                   |   | Technologies          |
| ------------------------- | - | --------------------- |
| Langage                   |   | Python                |
| Interface                 |   | PySide6               |
| Vision par ordinateur     |   | OpenCV                |
| Détection                 |   | YOLOv8                |
| Représentations visuelles |   | DINOv2                |
| Suivi                     |   | BoT-SORT              |
| Inférence                 |   | PyTorch, ONNX Runtime |
| Traitement vidéo          |   | OpenCV, FFmpeg        |
| Accélération matérielle   |   | CUDA, GPU NVIDIA      |
| Gestion du code           |   | Git, GitHub           |

## 8. Organisation du projet

L'organisation logique du projet repose sur la séparation entre interface, traitement vidéo, modèles et analyses scientifiques.

```text
Vision-Lab/
│
├── main.py
│
├── fishid/
│   ├── core/
│   │   ├── detection.py
│   │   ├── ecology.py
│   │   ├── inference_worker.py
│   │   ├── tracker_wrapper.py
│   │   ├── video_reader.py
│   │   └── qt_video_reader.py
│   │
│   ├── controllers/
│   │   └── video_handler.py
│   │
│   ├── ui/
│   │   ├── detections_panel.py
│   │   ├── dashboard.py
│   │   ├── charts.py
│   │   ├── shell.py
│   │   ├── theme.py
│   │   └── settings_dialog.py
│   │
│   └── ...
│
├── assets/
│
├── models/
│
├── tests/
│
├── requirements.txt
│
└── README.md
```

Cette arborescence représente une organisation indicative : les fichiers et sous-dossiers doivent correspondre à la version réelle du dépôt.

## 9. Installation

### Prérequis

- Windows 10 ou 11.
- Python compatible avec les dépendances du projet.
- Git.
- Pilotes NVIDIA compatibles, si l'accélération GPU est utilisée.

### Cloner le dépôt

```bash
git clone https://github.com/soirfaneabdallah/Vision-Lab.git

cd Vision-Lab
```

### Créer un environnement virtuel

```bash
python -m venv venv
```

### Activer l'environnement sous Windows

```powershell
venv\Scripts\activate
```

### Installer les dépendances

```bash
python -m pip install --upgrade pip

pip install -r requirements.txt
```

L'installation de PyTorch avec CUDA doit être adaptée à la version de CUDA et aux pilotes disponibles sur la machine.

## 10. Lancement

Depuis le répertoire principal :

```bash
python main.py
```

Le point d'entrée doit initialiser l'application Qt, charger les composants nécessaires et ouvrir la fenêtre principale.

## 11. Utilisation du GPU

Vision Lab peut exploiter un GPU NVIDIA compatible afin d'accélérer les opérations d'inférence et de traitement.

Dans l'installateur Windows standard construit avec `requirements-build.txt`, ONNX Runtime est actuellement la variante CPU : l'application reste utilisable sur CPU, mais l'accélération CUDA/TensorRT n'est pas incluse dans ce paquet. Une édition GPU dédiée nécessite un runtime ONNX GPU et les bibliothèques CUDA/cuDNN compatibles.

L'utilisation effective du GPU dépend :

- De la disponibilité des pilotes.
- De la version de CUDA.
- De la configuration de PyTorch ou d'ONNX Runtime.
- Du fournisseur d'exécution sélectionné.
- De la compatibilité des modèles.

Un fonctionnement sur CPU doit également rester possible lorsque l'accélération matérielle n'est pas disponible.

## 12. Évaluation et validation scientifique

L'évaluation de Vision Lab doit tenir compte de plusieurs dimensions :

**Classification**

- Accuracy.
- Précision.
- Rappel.
- F1-score macro et pondéré.
- Matrice de confusion.

**Détection**

- Precision.
- Recall.
- mAP.
- Analyse des faux positifs et faux négatifs.

**Suivi**

- IDF1.
- HOTA.
- MOTA.
- Stabilité des identifiants.

**Analyse écologique**

- Richesse observée.
- Distribution des catégories.
- Indices de diversité.
- Comparaison entre périodes ou sites d'observation.

Les évaluations doivent préciser les jeux de données, les conditions expérimentales et les limites méthodologiques.

## 13. Limites et perspectives

Plusieurs axes de développement sont envisagés :

- Amélioration de la robustesse en conditions sous-marines difficiles.
- Gestion des espèces inconnues ou non apprises.
- Réduction des erreurs d'identification.
- Amélioration de la continuité des pistes.
- Évaluation de la généralisation entre différents sites.
- Validation des indicateurs écologiques.
- Optimisation de l'inférence en temps réel.
- Développement d'outils d'annotation et de validation humaine.
- Production de rapports scientifiques reproductibles.

## 14. Contribution

Les contributions scientifiques et techniques sont les bienvenues, notamment dans les domaines suivants :

- Vision par ordinateur.
- Écologie marine.
- Identification automatique des espèces.
- Détection et suivi d'objets.
- Apprentissage profond.
- Analyse des déchets aquatiques.
- Évaluation des systèmes d'intelligence artificielle.

Toute contribution doit préserver la reproductibilité des expériences et documenter les modifications apportées.

## 15. Licence et citation

**Aucun fichier `LICENSE` ni licence SPDX n'est actuellement déclaré dans ce dépôt.** Il ne faut donc pas supposer que le code, les poids de modèles ou les ressources tierces sont librement redistribuables. Avant une diffusion externe à un laboratoire ou une publication publique, l'auteur/responsable du projet doit choisir et ajouter une licence explicite pour le code, puis vérifier séparément les licences et conditions de redistribution de chaque modèle, jeu de données, poids pré-entraîné et ressource embarquée.

Pour toute utilisation scientifique autorisée, il est recommandé de citer le dépôt et de préciser la version utilisée, les modèles employés et les protocoles expérimentaux.

---

**Vision Lab — Computer Vision for Marine Biodiversity and Aquatic Environmental Monitoring.**
