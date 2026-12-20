# Contribuer à Stockage

Merci de votre intérêt pour le projet. Les contributions sont bienvenues : correction de bug, nouvelle règle de classement, traduction, amélioration de l'interface.

## Signalements

- **Bug** : ouvrez une [issue](../../issues/new/choose) avec le formulaire « Signaler un bug ». Indiquez votre système (macOS ou Windows), la version de Stockage et les étapes pour reproduire.
- **Faille de sécurité** : ne créez pas d'issue publique. Suivez [SECURITY.md](SECURITY.md).
- **Idée** : utilisez le formulaire « Proposer une amélioration ».

## Développement

Prérequis : Node.js 22+, Python 3.9+ (bibliothèque standard uniquement côté backend).

```sh
npm install
npm run build          # compile l'interface dans dist/
python3 server/server.py   # serveur local sur http://127.0.0.1:8765
```

Pour le développement de l'interface, lancez le serveur Python puis `npm run dev` (Vite sur `127.0.0.1:5173`, proxy `/api` vers `127.0.0.1:8765`).

## Tests

Le serveur doit être lancé pour la partie API :

```sh
STORAGE_AUDIT_DATA="$PWD/data" STORAGE_AUDIT_PORT=8765 STORAGE_AUDIT_NO_BROWSER=1 python3 server/server.py &
python3 server/selftest.py
```

Ajoutez un test dans `server/selftest.py` pour chaque règle de classement ou protection modifiée.

## Règles de code

- Backend Python : bibliothèque standard uniquement, pas de nouvelle dépendance sans discussion préalable.
- Frontend : JavaScript sans framework, une vue par fichier dans `src/views/`.
- Toute suppression doit rester vérifiée par la double barrière (`DENY_PREFIXES` + `ALLOWED_ROOTS`) et par la re-vérification avant opération.
- Ne jamais afficher une estimation comme une certitude.
- Messages d'interface en français, phrases courtes.

## Publier une version

1. Mettre à jour le numéro de version dans `package.json` et compléter [CHANGELOG.md](CHANGELOG.md).
2. Construire les installateurs :
   - macOS : `bash scripts/build_macos.sh` produit `release/Stockage-<version>-macOS.dmg` et `release/Stockage-macOS.dmg`.
   - Windows : lancer le workflow **Build Windows installer** (onglet Actions → Run workflow, champ `tag`) ; il joint `Stockage-Setup-<version>.exe` et `Stockage-Windows.exe` à la release.
3. Créer la release GitHub avec le tag `v<version>` et y joindre les deux fichiers macOS (`Stockage-<version>-macOS.dmg` et `Stockage-macOS.dmg`).
4. Vérifier que ces deux liens répondent :
   - `https://github.com/teefloo/stockage/releases/latest/download/Stockage-macOS.dmg`
   - `https://github.com/teefloo/stockage/releases/latest/download/Stockage-Windows.exe`

Les noms sans numéro de version (`Stockage-macOS.dmg`, `Stockage-Windows.exe`) sont obligatoires : le README, la note du DMG et `scripts/install_macos.sh` les utilisent.

## Licence

En contribuant, vous acceptez que votre code soit publié sous licence [MIT](LICENSE).
