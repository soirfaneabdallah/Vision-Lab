# Partage de datasets — configuration

L'atelier de datasets peut enregistrer une archive filtrée, publier cette archive comme
fichier joint à une GitHub Release ou l'envoyer en pièce jointe par SMTP.

## Sélection et confidentialité

- La sélection se fait fichier par fichier. Les fichiers décochés ne sont pas copiés.
- Les annotations humaines peuvent aussi être décochées ; un paquet de partage filtré
  sans `annotations.json` reste identifiable par son manifeste, mais ne constitue plus
  un dataset directement exploitable pour l'entraînement.
- Les prédictions originales sont retirées par défaut du champ
  `model_prediction` dans `annotations.json`.
- Les métadonnées de recherche sont retirées par défaut.
- L'archive source n'est jamais modifiée.
- Le manifeste du paquet filtré recalcule les sommes SHA-256.

## Publication GitHub Release

Créer un jeton GitHub avec accès au dépôt cible et la permission **Contents: Read and write**
(la permission nécessaire pour créer une release et joindre un asset). Ne pas utiliser
un jeton à portée plus large que nécessaire.

Dans PowerShell, pour la session courante :

```powershell
$env:VISION_LAB_GITHUB_TOKEN = "github_pat_..."
```

Dans l'atelier, choisir l'onglet **GitHub**, saisir le dépôt sous la forme
`proprietaire/nom-du-depot`, puis un tag de release. Le ZIP est téléversé comme asset
de la release ; il n'est pas ajouté à l'historique Git. La visibilité de l'asset suit
celle du dépôt cible : une release d'un dépôt public est publiquement téléchargeable.

La taille maximale acceptée par l'application est de 2 Gio. Le transfert utilise un flux
de fichier pour éviter de charger l'intégralité de l'archive en mémoire. Si une release
possède déjà un asset du même nom, le transfert est refusé plutôt que de remplacer
silencieusement un fichier existant.

## Envoi par e-mail

Configurer le serveur SMTP dans l'environnement Windows. Exemple de session PowerShell :

```powershell
$env:VISION_LAB_SMTP_HOST = "smtp.example.org"
$env:VISION_LAB_SMTP_PORT = "587"
$env:VISION_LAB_SMTP_USER = "compte@example.org"
$env:VISION_LAB_SMTP_PASSWORD = "mot-de-passe-ou-mot-de-passe-application"
$env:VISION_LAB_SMTP_FROM = "compte@example.org"
$env:VISION_LAB_SMTP_USE_TLS = "true"
$env:VISION_LAB_SMTP_MAX_ATTACHMENT_MB = "20"
```

- Le port 587 utilise STARTTLS si `VISION_LAB_SMTP_USE_TLS=true`.
- Le port 465 utilise automatiquement SMTP sur TLS.
- La limite de pièce jointe est de 20 Mio par défaut ; l'administrateur peut l'ajuster
  avec `VISION_LAB_SMTP_MAX_ATTACHMENT_MB`, sans dépasser la limite du fournisseur.
- Les identifiants SMTP ne sont jamais enregistrés dans le dépôt ni dans l'archive.
- Pour Gmail ou un service similaire, utiliser une méthode d'authentification SMTP
  autorisée par le fournisseur (par exemple un mot de passe d'application lorsque requis).

Si l'archive dépasse la limite configurée, l'envoi est interrompu avant la connexion SMTP.
L'atelier propose alors d'utiliser une release GitHub ou de réduire la sélection.

## Vérification avant transfert

Avant de cliquer sur **Transférer maintenant**, vérifier :
1. le dépôt/tag ou l'adresse du destinataire ;
2. les fichiers cochés dans l'onglet Fichiers ;
3. l'inclusion ou non des prédictions et des métadonnées ;
4. les droits de redistribution et la sensibilité des images.

Un message de succès n'est affiché qu'après confirmation du serveur GitHub ou SMTP.
