# Journal des modifications

Toutes les versions notables de Stockage sont listées ici.
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et respecte le [versionnage sémantique](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté

- Script de publication macOS (`scripts/publish_macos.sh`) : construit le DMG, crée la release GitHub si besoin et joint les deux fichiers macOS (`Stockage-<version>-macOS.dmg` et `Stockage-macOS.dmg`).

### Modifié

- Installation macOS (`scripts/install_macos.sh`) : repli vers `~/Applications` si `Applications` n'est pas modifiable ; messages clairs si macOS refuse de remplacer une version existante (souvent l'autorisation Gestion des applications : quitter puis rouvrir l'application de terminal) ou si la copie échoue.
- Documentation macOS (README et note du DMG) : la commande Terminal est présentée comme le seul moyen d'installer sans ouvrir les Réglages ; ajout de l'avertissement de collage de Terminal (macOS 26.4+) et de la limite liée à la notarisation Apple.

## [1.0.0] - 2026-12-19

### Ajouté

- Audit local du stockage en lecture seule : applications, caches, fichiers temporaires, gros fichiers, doublons, téléchargements, résidus, sauvegardes, projets de développement, démarrage, dossiers volumineux.
- Classement en 5 niveaux de couleur (Recommandé, Potentiellement inutile, À vérifier, À conserver, Indéterminé), avec une phrase d'explication par élément.
- Explorateur : arborescence, recherche, filtres par niveau, catégorie, taille et ancienneté, tri, treemap, prévisualisation des conséquences.
- Panier avec simulation signée, confirmation par maintien du bouton pendant 2 secondes, envoi vers la corbeille et journal réversible.
- Détection de doublons par contenu (taille, empreinte partielle, SHA-256 complet).
- Vue Applications : taille, données, caches associés, dernière utilisation, désinstalleur natif Windows.
- Application macOS universelle (Apple Silicon + Intel) livrée en `.app` et `.dmg`.
- Script de construction Windows : PyInstaller (onedir) + Inno Setup 6 (installateur par utilisateur, sans droits administrateur).
- 78 tests automatisés (`server/selftest.py`).
- Workflow GitHub Actions qui construit l'installateur Windows et le joint à la release.
- Installation macOS en une commande (`scripts/install_macos.sh`) et liens de téléchargement stables (`Stockage-macOS.dmg`, `Stockage-Windows.exe`).
- Note d'ouverture (Gatekeeper) dans l'image disque macOS et procédure de test manuel Windows (`docs/TEST-WINDOWS.md`).

### Sécurité

- Aucune suppression automatique et confirmation explicite avant toute opération.
- Double barrière : liste de refus fixe et périmètre autorisé, vérifiés à l'ajout au panier et juste avant chaque suppression.
- Re-vérification avant suppression : chemin, type, taille réelle, processus actifs, projet Git modifié, image disque montée, descendant protégé.
- Serveur lié à `127.0.0.1`, jeton de session, origines externes refusées, aucune donnée transmise.

### Limites connues

- Windows : le code et l'installateur sont construits automatiquement, mais le parcours complet reste à valider sur une machine réelle.
- macOS : application signée ad hoc, non notariée par Apple.
- La corbeille Windows est une corbeille applicative réversible dans `%LOCALAPPDATA%\Stockage\trash`.

[1.0.0]: https://github.com/teefloo/stockage/releases/tag/v1.0.0
