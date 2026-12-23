# Deck Macros

Plugin Decky Loader (Steam Deck) qui enregistre, édite et rejoue des macros manette. Backend Python sans dépendance, interface React/TypeScript. Ces consignes priment sur celles du dossier parent : ici, il y a bien un projet, et modifier les fichiers est attendu.

## Règles

- Répondre à l'utilisateur en français, simplement. Interface, commentaires et commits en français.
- Repo **public** : ni secret, ni e-mail, ni chemin personnel, ni fichier de jeu. Commits avec l'adresse GitHub `noreply` déjà configurée dans le repo.
- Le plugin tourne en root : aucune installation sans confirmation de l'utilisateur, et l'empreinte SHA-256 des mises à jour reste vérifiée.
- Rien ici ne reproduit un vrai Deck. Ne pas annoncer comme validé ce qui n'a été testé qu'en simulation.

## Commandes

```sh
npm install
npm run build                    # tsc --noEmit puis rollup -> dist/index.js
python3 -B tests/test_engine.py  # ~20 s, manette simulée par des sockets
python3 scripts/package.py       # deck-macros-<version>.zip (ignoré par git)
```

## Fichiers

- `main.py` : `Engine` (lecture des périphériques, enregistrement, lecture, stockage), conversion `events_to_steps` / `steps_to_events`, mises à jour, et `Plugin` (méthodes appelées par l'interface).
- `src/api.ts` : appels au backend et types. Toute méthode ajoutée à `Plugin` se déclare ici.
- `src/index.tsx` : panneau du menu rapide. `src/Editor.tsx` : éditeur plein écran.
- `src/steps.ts` : logique pure de l'éditeur (attentes, chevauchements, segments de stick).
- `src/Glyph.tsx` : icônes des touches en SVG.

## À savoir avant de modifier

- **Deux sources d'entrée.** La manette virtuelle Steam (evdev, `28de:11ff`) peut rester muette sur le Deck. Les rapports bruts (`/dev/hidraw*`, `28de:1205`) sont donc enregistrés en parallèle et servent de secours. Position des bits : `drivers/hid/hid-steam.c` du noyau.
- **Deux sorties.** Injection dans la manette Steam, sinon manette `uinput`, qui garde l'identifiant `28de:11ff` (les jeux lancés par Steam peuvent ignorer les autres). `find_pads` doit l'exclure, par son nom `OWN_PAD`.
- **Sticks tenus.** Un axe écrit une seule fois peut être écrasé par la position réelle. `_wait_holding` la rappelle toutes les 8 ms (±32, car le noyau filtre les valeurs identiques) et `_hold_axes` corrige aussitôt sur la manette Steam.
- **Boutons arrière.** Déclenchement au relâchement, pour distinguer L4 de L4+R4. `GUARD` ignore les rebonds.
- **Threads.** Lecture des périphériques et lecture de macro ont chacune leur thread ; l'état partagé passe par `Engine.lock`.
- **Format stocké.** `macros.json` contient des événements `[t, type, code, valeur]`, t en secondes. Les étapes de l'éditeur en sont dérivées. Rester compatible avec les anciens fichiers.
- **Attentes de l'éditeur.** `gap` part de la fin de l'étape précédente ; négatif, il signifie un chevauchement. Passer par `replaceStep`, `insertAt`, `removeAt` et `move`.
- **Sticks.** Y vers le bas en evdev, vers le haut dans les rapports bruts. Dans l'éditeur, 0° = haut, sens horaire.
- **Decky.** Le flag `root` est indispensable. L'interface ne peut être vue que sur le Deck ; ailleurs, remplacer `@decky/ui` et `@decky/api` par des bouchons pour un aperçu en 1280×800.

## Publier une version

Le plugin installé se met à jour depuis la dernière release GitHub : une release publiée est proposée aux utilisateurs. Publier seulement si l'utilisateur le demande ou attend cette version sur son Deck.

1. Même version dans `package.json` et `package-lock.json`.
2. Tests, build, puis `scripts/package.py`.
3. Commit et push sur `main`.
4. `gh release create vX.Y.Z deck-macros-X.Y.Z.zip --target main --title "Deck Macros X.Y.Z" --notes "…"`

Le tag et le nom du zip doivent suivre exactement ce format, sinon `find_update` ignore la release. Les notes s'affichent dans le plugin : courtes, en français.
