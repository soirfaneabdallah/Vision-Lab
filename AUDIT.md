# FishID — audit ciblé, lot 1

## Constats
1. `add_session` n'était jamais appelée : aucune analyse vidéo n'entrait dans l'historique. **Corrigé** (à vérifier dans l'interface).
2. Indices calculés par détection dans le panneau latéral. **Corrigé pour les sessions enregistrées** (par piste), pas encore dans le panneau.
3. Les horodatages des détections sont l'heure système, pas le temps vidéo : l'analyse temporelle est à revoir.

## Feuille de route
Temps vidéo et panneau par piste ; métadonnées de session (site, observateur, modèles) ; rapports et exports ;
interface et navigation ; bibliothèque d'espèces ; monitoring ; guides.

## Tests
`python -m unittest tests.test_ecology` : 4 réussis. Interface, modèles et Windows non testés.
