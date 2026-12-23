# Deck Macros

Plugin [Decky Loader](https://decky.xyz) pour enregistrer, gérer et rejouer des macros manette sur Steam Deck.

## Installation

1. Télécharger `deck-macros-x.y.z.zip` depuis la [dernière version](https://github.com/touyoo0/MacroDeck/releases/latest) (pas « Source code »).
2. Dans Decky, activer le mode développeur (⚙️ > Général).
3. Onglet Développeur > installer un plugin depuis un fichier ZIP.

Le plugin tourne en root pour lire les boutons arrière et envoyer les touches au jeu.

Ensuite, le plugin signale les nouvelles versions : **Mettre à jour** télécharge le zip, vérifie son empreinte, puis Decky demande confirmation.

## Utilisation

- Laisser L4, L5, R4 et R5 sans assignation dans la configuration Steam du jeu.
- **Nouvelle macro** : un bouton arrière démarre l'enregistrement, un second appui le termine.
- Ouvrir une macro pour la lancer, la renommer, la supprimer, choisir son bouton et ses répétitions.
- Pendant la lecture, n'importe quel bouton arrière arrête la macro.

Les temps d'attente sont rejoués à l'identique : prévoir une marge après les chargements.

## Édition

Ouvrir une macro puis **Éditer les touches** : changer une touche, l'attente avant, la durée d'appui, la direction d'un stick, ajouter, dupliquer, déplacer ou supprimer des étapes. Chaque modification est enregistrée aussitôt, **Annuler** revient en arrière tant que l'éditeur est ouvert.

### Sticks et touches simultanées

- L'enregistrement suit l'angle, la force et la durée des sticks, avec les boutons pressés en même temps.
- **Mouvement du stick** découpe le trajet en segments modifiables : angle, force, durée, ajout et suppression.
- **Pendant** place une étape au milieu de la précédente, par exemple un bouton pendant un déplacement.
- Une poussée du stick inférieure à 9 % environ est ignorée.

## Si le jeu ne réagit pas

Changer **Réglages > Envoi des touches**, puis consulter **Diagnostic** (aussi écrit dans `~/homebrew/logs/deck-macros/`).

## Développement

```sh
npm install
npm run build
python3 -B tests/test_engine.py
```

`python3 scripts/package.py` crée le zip, à joindre à une release GitHub `vX.Y.Z`. Il contient un dossier `deck-macros/` avec `plugin.json`, `package.json`, `main.py` et `dist/index.js`.
