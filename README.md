<p align="center">
  <img src="docs/assets/banner.svg" alt="Stockage — comprenez ce qui occupe votre disque, nettoyez sans risque" width="100%">
</p>

<p align="center">
  <a href="https://github.com/teefloo/stockage/releases/latest"><img src="https://img.shields.io/github/v/release/teefloo/stockage?color=0a84ff&label=release" alt="Dernière release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-30d158" alt="Licence MIT"></a>
  <img src="https://img.shields.io/badge/plateformes-macOS%20%7C%20Windows-0a84ff" alt="Plateformes : macOS et Windows">
  <a href="https://github.com/teefloo/stockage/actions/workflows/build-windows.yml"><img src="https://github.com/teefloo/stockage/actions/workflows/build-windows.yml/badge.svg" alt="Build Windows"></a>
  <img src="https://img.shields.io/badge/donn%C3%A9es-100%25%20locales%20%26%20hors%20ligne-ff9f0a" alt="100 % local et hors ligne">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white" alt="Vite 8">
</p>

**Stockage** est une application de bureau, **100 % locale et hors ligne**, qui montre ce qui occupe réellement le disque et aide à nettoyer sans risque. Elle classe chaque élément en 5 niveaux de couleur, explique chaque recommandation en une phrase et ne supprime jamais rien sans confirmation explicite.

Aucun compte. Aucun serveur externe. Aucune ligne de commande n'est obligatoire. Le backend repose sur Python (bibliothèque standard uniquement) et l'interface sur Vite (JavaScript sans framework), empaquetés en application native pour macOS et Windows.

## Télécharger

| Système | Téléchargement direct | Nom du fichier |
|---|---|---|
| macOS (Apple Silicon + Intel) | **[Télécharger Stockage pour macOS](https://github.com/teefloo/stockage/releases/latest/download/Stockage-macOS.dmg)** | `Stockage-macOS.dmg` |
| Windows 64 bits | **[Télécharger Stockage pour Windows](https://github.com/teefloo/stockage/releases/latest/download/Stockage-Windows.exe)** | `Stockage-Windows.exe` |

Ces liens pointent toujours vers la dernière version. Les fichiers versionnés et les notes de version sont sur la page [Releases](../../releases/latest).

## Points forts

- **Audit complet en un clic** : applications, caches, fichiers temporaires, gros fichiers, doublons, téléchargements, résidus, sauvegardes, projets de développement, programmes au démarrage, dossiers volumineux, volumes et instantanés.
- **5 niveaux de couleur** : Recommandé, Potentiellement inutile, À vérifier, À conserver, Indéterminé. Chaque élément porte une explication, sa conséquence en cas de suppression et sa régénération possible.
- **Explorateur** : arborescence, recherche instantanée, filtres (niveau, catégorie, taille, ancienneté), tri, treemap et prévisualisation des conséquences.
- **Doublons** : détection par contenu (taille → empreinte partielle → SHA-256 complet).
- **Panier et journal** : simulation signée de l'espace récupérable, confirmation par maintien du bouton 2 secondes, envoi vers la corbeille, restauration et purge depuis le journal.
- **Applications** : taille, données et caches associés, dernière utilisation, désinstalleur natif Windows et désinstallation complète macOS.
- **Sécurité par défaut** : lecture seule pendant l'audit, aucune suppression automatique, double barrière liste de refus + périmètre autorisé, re-vérification juste avant chaque opération.
- **Léger et rapide** : installateur macOS de 8,2 Mo, application de 19 Mo, démarrage en moins d'une seconde.

## Aperçu

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Tableau de bord : espace utilisé, 5 niveaux de nettoyage et répartition par catégorie" width="100%">
</p>

<p align="center"><em>Tableau de bord — ce qui occupe le disque et ce que vous pouvez récupérer.</em></p>

<p align="center">
  <img src="docs/screenshots/explorer.png" alt="Explorateur : arborescence, filtres par niveau et panneau d'informations" width="100%">
</p>

<p align="center"><em>Explorateur — recherche, filtres par niveau et explication du classement.</em></p>

## Installation

### macOS (Apple Silicon + Intel)

**Option 1 — Terminal, en une commande (sans ouvrir les Réglages pour une première installation)**

Ouvrir **Terminal** (Applications → Utilitaires → Terminal), coller cette ligne et appuyer sur Entrée :

```sh
curl -fsSL https://raw.githubusercontent.com/teefloo/stockage/main/scripts/install_macos.sh | bash
```

Le script télécharge la dernière version, installe Stockage dans Applications (ou dans `~/Applications` si Applications n'est pas modifiable), retire l'avertissement de macOS et ouvre l'application. Son contenu est lisible dans [scripts/install_macos.sh](scripts/install_macos.sh). Sur macOS 26.4 et plus récents, Terminal peut demander confirmation au moment du collage (« Logiciel malveillant potentiel, collage bloqué ») : cliquer sur **Coller quand même**. Lors d'une mise à jour, macOS peut demander d'autoriser l'application de terminal dans **Confidentialité et sécurité → Gestion des applications**, puis de la quitter et de la rouvrir ; le script affiche la marche à suivre si le remplacement est refusé.

**Option 2 — avec la souris (l'étape Réglages est obligatoire)**

L'application n'est pas notariée par Apple (pas de certificat Developer ID). Sur macOS 15 et plus récents, le clic droit → Ouvrir ne suffit plus : au premier lancement, macOS affiche « Stockage.app ne s'ouvre pas » avec les boutons « Terminé » et « Placer dans la corbeille ». Faire alors :

1. Télécharger `Stockage-macOS.dmg`, ouvrir l'image et glisser **Stockage.app** dans le dossier **Applications**.
2. Ouvrir **Stockage** depuis Applications : la boîte « Stockage.app ne s'ouvre pas » apparaît.
3. Cliquer sur **Terminé**. Ne pas déplacer l'application dans la corbeille.
4. Ouvrir **Réglages Système → Confidentialité et sécurité** et défiler jusqu'à la section **Sécurité**.
5. Cliquer sur **Ouvrir quand même** à côté de Stockage.
6. Dans la boîte qui s'affiche, cliquer à nouveau sur **Ouvrir quand même** (le bouton peut s'appeler **Ouvrir** selon la version de macOS).
7. Confirmer avec Touch ID ou le mot de passe du Mac, puis cliquer sur **OK**.

Le bouton **Ouvrir quand même** reste disponible environ une heure après la tentative d'ouverture. S'il n'apparaît pas, double-cliquer à nouveau sur Stockage, puis retourner dans Réglages Système. Ensuite, l'application s'ouvre normalement par double-clic et le navigateur par défaut s'affiche.

Sur macOS 14 et antérieurs : clic droit sur Stockage → **Ouvrir** → **Ouvrir**.

Autre solution si Stockage.app est déjà dans Applications : `xattr -dr com.apple.quarantine /Applications/Stockage.app`.

Supprimer cette étape pour le téléchargement par navigateur demande une application signée avec un compte Apple Developer payant (99 $/an) puis notariée par Apple. Sans ce compte, la commande Terminal de l'option 1 est le moyen le plus simple d'installer Stockage sans ouvrir les Réglages. Le fichier `LISEZ-MOI - Ouvrir Stockage.txt` placé dans l'image disque rappelle ces étapes.

### Windows (64 bits)

1. Télécharger `Stockage-Windows.exe` (installateur par utilisateur, sans droits administrateur).
2. Lancer l'installateur.
3. Si Windows affiche « Windows a protégé votre ordinateur » : cliquer sur **Informations complémentaires**, puis sur **Exécuter quand même**. L'installateur n'est pas signé numériquement.
4. À la fin, **Stockage** se lance et ouvre le navigateur par défaut.

> L'interface est servie par un petit serveur local lié à `127.0.0.1` uniquement. Aucune donnée ne quitte la machine.

## Utilisation

- **Tableau de bord** : ce qui occupe le disque, les 5 niveaux de nettoyage, les recommandations expliquées, les actions contrôlées.
- **Explorateur** : arborescence, recherche instantanée, filtres (niveau, catégorie, taille, ancienneté), tri, treemap, prévisualisation des conséquences.
- **Applications** : taille, données et caches associés, dernière utilisation, désinstalleur natif (Windows) ou désinstallation complète macOS.
- **Doublons** : détection par contenu (taille → empreinte partielle → SHA-256 complet).
- **Panier** : simulation (espace récupérable estimé, risques, blocages, sans double comptage), confirmation par maintien du bouton 2 secondes, envoi vers la corbeille.
- **Journal** : historique, restauration depuis la corbeille, suppression définitive (double confirmation).
- Bouton **Quitter l'application** dans la barre latérale (version empaquetée) : arrête le serveur local et libère le port.

## Les 5 niveaux de classement

| Niveau | Signification | Règle |
|---|---|---|
| **Vert — Nettoyage recommandé** | Supprimable avec un risque faible | rangs techniques S/A |
| **Bleu — Potentiellement inutile** | Probablement dispensable, régénérable ou réinstallable | rang B |
| **Orange — À vérifier** | Demande une décision de l'utilisateur | rang C |
| **Rouge — À conserver** | Important ou risqué à supprimer (verrouillé ou protégé) | rangs D/F |
| **Gris — Indéterminé** | Informations insuffisantes pour recommander | rang ? |

Chaque élément porte une explication en une phrase (« pourquoi ce niveau »), sa conséquence en cas de suppression, sa régénération possible et un niveau de confiance. Les rangs techniques restent visibles comme détail optionnel. Les tailles affichées comme « récupérables » sont des **estimations**, jamais des certitudes.

## Sécurité et confidentialité

- **Audit en lecture seule** : le scan ne modifie ni ne supprime rien. Aucune suppression automatique.
- **Aucune donnée transmise** : serveur lié à `127.0.0.1` uniquement, pas de télémétrie, origines externes refusées, POST protégés par un jeton de session.
- **Protections système** : double barrière liste de refus (`DENY_PREFIXES`, non modifiable depuis l'interface) + périmètre autorisé (`ALLOWED_ROOTS`), vérifiées à l'ajout au panier **et** juste avant chaque opération. L'ouverture d'emplacement est également contrôlée (chemin réel résolu).
- **Permissions** : zones refusées par le système (TCC sur macOS) enregistrées et affichées, jamais contournées ; fichiers illisibles signalés.
- **Liens symboliques jamais suivis** ; liens physiques comptés une fois ; points de jonction Windows ignorés ; fichiers creux comptés en blocs réels.
- **Re-vérification avant suppression** : chemin, type, taille réelle (dérive signalée), processus actifs, projet Git modifié, image disque montée, descendant protégé, fichier temporaire récent.
- **Simulation signée** : jeton lié à l'état exact du panier, valable 15 minutes, à usage unique.
- **Corbeille** :
  - macOS : corbeille native (`/usr/bin/trash`).
  - Windows : corbeille applicative réversible dans `%LOCALAPPDATA%\Stockage\trash`, restaurable et purgeable depuis le Journal (pas la corbeille Explorer).
- **Désinstallation** : désinstalleur natif officiel sur Windows (`UninstallString` / `QuietUninstallString` du registre, validé), désinstallation complète sur macOS.
- **Anti-double-comptage** : un dossier sélectionné couvre ses descendants.

## Performances mesurées (MacBook Air Apple Silicon, macOS)

| Mesure | Avant | Après |
|---|---|---|
| Scan complet du disque (2,2 M d'entrées, ~155 Go) | 97,1 s | **95,1 s** |
| Mémoire résidente max pendant le scan | 306 Mo | 311 Mo |
| Démarrage de l'application empaquetée (serveur prêt) | — | **< 0,5 s** |
| Ouverture du tableau de bord (cache chaud) | — | **0,02 s** |
| Taille de l'installateur macOS | — | **8,2 Mo** (app 19 Mo) |

Les entrées et volumes ayant augmenté entre les deux mesures (+0,6 % d'entrées, +3,6 Go), le scan est environ 2 % plus rapide à périmètre comparable ; la vraie différence est la réactivité : suppression du tri des répertoires, un seul `stat` par entrée, chemins natifs sans normalisation en boucle, index SQLite en `synchronous=OFF` pendant le scan. Les résultats s'affichent progressivement, l'analyse peut être mise en pause, reprise ou interrompue.

## Limites connues

- **Windows** : l'installateur est construit et testé automatiquement par GitHub Actions (démarrage et arrêt de l'application empaquetée), mais le parcours complet (scan, désinstallation native, corbeille applicative, tailles logiques, installateur Inno Setup) reste à valider sur une machine Windows réelle. Sur Windows, `st_size` peut différer de l'espace disque réel pour les fichiers compressés ou creux.
- **macOS Intel** : l'application est universelle (`x86_64` + `arm64`) et la tranche `x86_64` démarre sous Rosetta 2 ; elle n'a pas été testée sur un Mac Intel réel.
- **Signature** : application macOS signée ad hoc (non notariée), installateur Windows non signé → avertissement Gatekeeper / SmartScreen au premier lancement. Sur macOS 15 et plus récents, un téléchargement par navigateur passe obligatoirement par **Confidentialité et sécurité → Ouvrir quand même** ; la commande Terminal de l'installation évite cette étape. Supprimer l'étape Réglages pour tous les utilisateurs demande un compte Apple Developer payant (99 $/an) et une notarisation (le script `scripts/build_macos.sh` signe et notarise si un certificat Developer ID et un profil `notarytool` sont présents, mais ce chemin n'a pas pu être testé sans certificat).
- Clones APFS et déduplication NTFS non détectés.
- Contenu de `~/.Trash`, Mail/Messages et zones TCC non indexé.
- Sur Windows, la corbeille applicative conserve les fichiers (restaurables) jusqu'à purge explicite depuis le Journal.
- Les éléments mis à la corbeille continuent d'occuper de l'espace jusqu'à leur suppression définitive.
- Les tailles évoluent entre l'analyse et le nettoyage : une dérive est signalée et l'élément peut être bloqué.

## Vérifications et développement

```sh
# Interface
npm install
npm run build

# Serveur local (données dans data/)
python3 server/server.py            # http://127.0.0.1:8765

# Tests automatisés (78 tests ; le serveur doit tourner pour la partie API)
STORAGE_AUDIT_DATA="$PWD/data" STORAGE_AUDIT_PORT=8765 STORAGE_AUDIT_NO_BROWSER=1 python3 server/server.py &
python3 server/selftest.py
```

Le selftest couvre : règles, périmètre et 5 niveaux ; cohérence de l'index réel ; drapeaux (sparse, hard links, accès refusés) ; performances de navigation ; API et protections ; **pipeline destructif sur fichiers temporaires** (corbeille → restauration → purge) ; anti-double-comptage ; scan ciblé (hard links comptés une fois, liens symboliques non suivis) ; pause/reprise/annulation.

### Construire les installateurs

```sh
# macOS : .app universelle + .dmg  → release/Stockage.app, release/Stockage-<version>-macOS.dmg,
#         release/Stockage-macOS.dmg (nom stable utilisé par les liens de téléchargement)
bash scripts/build_macos.sh

# macOS : construire le DMG et publier la release GitHub (gh auth login requis)
# → crée la release v<version> si besoin et joint les deux fichiers macOS
bash scripts/publish_macos.sh

# macOS : publier sans reconstruire (DMG déjà présents dans release/)
STOCKAGE_SKIP_BUILD=1 bash scripts/publish_macos.sh

# macOS signé Developer ID + notarié (certificat dans le trousseau ; non testé sans certificat)
xcrun notarytool store-credentials stockage   # une fois : identifiant Apple, Team ID, mot de passe d'application
STOCKAGE_NOTARY_PROFILE=stockage bash scripts/publish_macos.sh

# Windows (sur une machine Windows avec Node, Python et Inno Setup 6)
# → release\Stockage-Setup-1.0.0.exe
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1

# Windows via GitHub Actions : publier une release ou lancer le workflow manuellement
# (onglet Actions → Build Windows installer → Run workflow)
```

`packaging/Stockage.spec` (PyInstaller) embarque `dist/` (interface compilée) ; en mode empaqueté, les données sont stockées dans `~/Library/Application Support/Stockage` (macOS) ou `%LOCALAPPDATA%\Stockage` (Windows). `scripts/build_macos.sh` crée aussi `release/Stockage-macOS.dmg` et `scripts/publish_macos.sh` joint automatiquement les deux fichiers macOS à la release GitHub ; le workflow Windows joint `Stockage-Windows.exe` à la release. Ces noms stables servent aux liens de téléchargement directs du README et au script `install_macos.sh`. La liste des étapes de publication est dans [CONTRIBUTING.md](CONTRIBUTING.md#publier-une-version).

### Développement frontend

`npm run dev` (Vite sur `127.0.0.1:5173`, proxy `/api` vers `127.0.0.1:8765`). Variables utiles : `STORAGE_AUDIT_PORT`, `STORAGE_AUDIT_DATA`, `STORAGE_AUDIT_SCAN_ROOT` (racine de test), `STORAGE_AUDIT_OPEN=1` (ouvrir le navigateur), `STORAGE_AUDIT_NO_BROWSER=1` (ne pas l'ouvrir en mode empaqueté).

## Structure

```
launcher.py              point d'entrée de l'application empaquetée
packaging/               Stockage.spec (PyInstaller), Stockage.iss (Inno Setup), icônes
scripts/                 build_macos.sh, publish_macos.sh, install_macos.sh, build_windows.ps1
server/
  server.py              serveur HTTP local (127.0.0.1), API JSON, frontend statique
  scanner.py             analyse du système de fichiers, unités reprenables, pause/reprise
  rules.py               règles de classification (macOS + Windows) et résolution de contexte
  platforms.py           primitives OS : corbeille, révélation, disques, processus
  apps.py                découverte des applications et du démarrage (macOS + Windows)
  enrich.py              projets Git, dépendances, applications, actions
  duplicates.py          détection de doublons par contenu
  ops.py                 panier, simulation signée, exécution, corbeille, journal, désinstallation
  dashboard.py           requêtes de lecture (5 niveaux, arbre, recherche, treemap, apps)
  common.py              constantes multiplateformes, niveaux, périmètre, liste de refus
  db.py                  schéma SQLite et accès
  selftest.py            tests automatisés
src/                     interface (main.js, vues, styles, utilitaires)
docs/                    bannière, image sociale et captures d'écran
.github/                 workflow Windows, modèles d'issues, Dependabot
data/                    index local (ignoré par Git)
```

## Licence

Publié sous licence [MIT](LICENSE) © 2026 Esteban Deloge.
