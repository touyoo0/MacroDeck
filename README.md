# Deck Macros

Plugin [Decky Loader](https://decky.xyz) pour enregistrer, gérer et rejouer des macros manette sur Steam Deck.

## Installation

1. Télécharger `deck-macros-1.2.0.zip` sur le Deck.
2. Dans Decky, activer le mode développeur (⚙️ > Général).
3. Onglet Développeur > installer un plugin depuis un fichier ZIP.

Le plugin tourne en root pour lire les boutons arrière et envoyer les touches au jeu.

## Utilisation

- Laisser L4, L5, R4 et R5 sans assignation dans la configuration Steam du jeu.
- **Nouvelle macro** : un bouton arrière démarre l'enregistrement, un second appui le termine.
- Ouvrir une macro pour la lancer, la renommer, la supprimer, choisir son bouton et ses répétitions.
- Pendant la lecture, n'importe quel bouton arrière arrête la macro.

Les temps d'attente sont rejoués à l'identique : prévoir une marge après les chargements.

## Édition

Ouvrir une macro puis **Éditer les touches** : changer une touche, l'attente avant, la durée d'appui, la direction d'un stick, ajouter, dupliquer, déplacer ou supprimer des étapes. Chaque modification est enregistrée aussitôt, **Annuler** revient en arrière tant que l'éditeur est ouvert.

## Si le jeu ne réagit pas

Changer **Réglages > Envoi des touches**, puis consulter **Diagnostic** (aussi écrit dans `~/homebrew/logs/deck-macros/`).

## Développement

```sh
npm install
npm run build
python3 -B tests/test_engine.py
```

Le zip contient un dossier `deck-macros/` avec `plugin.json`, `package.json`, `main.py` et `dist/index.js`.
