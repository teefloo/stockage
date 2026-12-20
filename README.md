# Stockage — audit et nettoyage local du stockage (macOS · Windows)

Logiciel grand public, **100 % local et hors ligne**, pour comprendre ce qui occupe le disque et nettoyer sans risque.
Backend Python (bibliothèque standard uniquement) + interface web légère (Vite, JavaScript sans framework), emballés en application native : aucun terminal, aucun compte, aucun serveur externe.

## Installation (moins de 30 secondes)

### macOS (Intel + Apple Silicon)
1. Ouvrir `Stockage-1.0.0-macOS.dmg`.
2. Glisser **Stockage** dans le dossier **Applications**.
3. Double-cliquer sur **Stockage** : le navigateur par défaut s’ouvre sur l’application.

L’application n’est pas notariée par Apple (pas de certificat Developer ID). Au premier lancement, faire un **clic droit → Ouvrir** (ou Réglages Système → Confidentialité et sécurité → « Ouvrir quand même »). Les versions suivantes du même chemin ne redemandent pas.

### Windows (64 bits)
1. Lancer `Stockage-Setup-1.0.0.exe` (installation par utilisateur, sans droits administrateur).
2. À la fin de l’installation, **Stockage** se lance et ouvre le navigateur par défaut.

L’installateur Windows n’est pas signé numériquement : SmartScreen peut afficher « Informations supplémentaires → Exécuter quand même ».

## Utilisation

- **Tableau de bord** : ce qui occupe le disque, les 5 niveaux de nettoyage, les recommandations expliquées, les actions contrôlées.
- **Explorer** : arborescence, recherche instantanée, filtres (niveau, catégorie, taille, ancienneté), tri, treemap, prévisualisation des conséquences.
- **Applications** : taille, données et caches associés, dernière utilisation, désinstallateur natif (Windows) ou désinstallation complète macOS.
- **Doublons** : détection par contenu (taille → empreinte partielle → SHA-256 complet).
- **Panier** : simulation (espace récupérable estimé, risques, blocages, sans double comptage), confirmation par maintien du bouton 2 secondes, envoi vers la corbeille.
- **Journal** : historique, restauration depuis la corbeille, suppression définitive (double confirmation).
- Bouton **Quitter l’application** dans la barre latérale (version empaquetée) : arrête le serveur local et libère le port.

## Les 5 niveaux de classement

| Niveau | Signification | Règle |
|---|---|---|
| **Vert — Nettoyage recommandé** | Supprimable avec un risque faible | rangs techniques S/A |
| **Bleu — Potentiellement inutile** | Probablement dispensable, régénérable ou réinstallable | rang B |
| **Orange — À vérifier** | Demande une décision de l’utilisateur | rang C |
| **Rouge — À conserver** | Important ou risqué à supprimer (verrouillé ou protégé) | rangs D/F |
| **Gris — Indéterminé** | Informations insuffisantes pour recommander | rang ? |

Chaque élément porte une explication en une phrase (« pourquoi ce niveau »), sa conséquence en cas de suppression, sa régénération possible et un niveau de confiance. Les rangs techniques restent visibles comme détail optionnel. Les tailles affichées comme « récupérables » sont des **estimations**, jamais des certitudes.

## Sécurité et confidentialité

- **Audit en lecture seule** : le scan ne modifie ni ne supprime rien. Aucune suppression automatique.
- **Aucune donnée transmise** : serveur lié à `127.0.0.1` uniquement, pas de télémétrie, origines externes refusées, POST protégés par un jeton de session.
- **Protections système** : double barrière liste de refus (`DENY_PREFIXES`, non modifiable depuis l’interface) + périmètre autorisé (`ALLOWED_ROOTS`), vérifiées à l’ajout au panier **et** juste avant chaque opération. L’ouverture d’emplacement est également contrôlée (chemin réel résolu).
- **Permissions** : zones refusées par le système (TCC sur macOS) enregistrées et affichées, jamais contournées ; fichiers illisibles signalés.
- **Liens symboliques jamais suivis** ; liens physiques comptés une fois ; points de jonction Windows ignorés ; fichiers creux comptés en blocs réels.
- **Re-vérification avant suppression** : chemin, type, taille réelle (dérive signalée), processus actifs, projet Git modifié, image disque montée, descendant protégé, fichier temporaire récent.
- **Simulation signée** : jeton lié à l’état exact du panier, valable 15 minutes, à usage unique.
- **Corbeille** :
  - macOS : corbeille native (`/usr/bin/trash`).
  - Windows : corbeille applicative réversible dans `%LOCALAPPDATA%\Stockage\trash`, restaurable et purgeable depuis le Journal (pas la corbeille Explorer).
- **Désinstallation** : désinstalleur natif officiel sur Windows (`UninstallString` / `QuietUninstallString` du registre, validé), désinstallation complète sur macOS.
- **Anti-double-comptage** : un dossier sélectionné couvre ses descendants.

## Performances mesurées (MacBook Air Apple Silicon, macOS)

| Mesure | Avant | Après |
|---|---|---|
| Scan complet du disque (2,2 M d’entrées, ~155 Go) | 97,1 s | **95,1 s** |
| Mémoire résidente max pendant le scan | 306 Mo | 311 Mo |
| Démarrage de l’application empaquetée (serveur prêt) | — | **< 0,5 s** |
| Ouverture du tableau de bord (cache chaud) | — | **0,02 s** |
| Taille de l’installateur macOS | — | **8,2 Mo** (app 19 Mo) |

Les entrées et volumes ayant augmenté entre les deux mesures (+0,6 % d’entrées, +3,6 Go), le scan est environ 2 % plus rapide à périmètre comparable ; la vraie différence est la réactivité : suppression du tri des répertoires, un seul `stat` par entrée, chemins natifs sans normalisation en boucle, index SQLite en `synchronous=OFF` pendant le scan. Les résultats s’affichent progressivement, l’analyse peut être mise en pause, reprise ou interrompue.

## Limites connues

- **Windows** : le code Windows (découverte des applications via le registre, Program Files, démarrage Run/Startup, désinstalleur natif, corbeille applicative, chemins `C:/…`) est compilé et empaqueté, mais **n’a pas pu être testé sur une machine Windows réelle** dans cet environnement. À valider avant diffusion : scan complet, désinstallation native, corbeille applicative, tailles logiques (`st_size` sur Windows, les fichiers compressés/creux peuvent différer de l’espace disque réel), installateur Inno Setup.
- **macOS Intel** : l’application est universelle (`x86_64` + `arm64`) et la tranche `x86_64` démarre sous Rosetta 2 ; elle n’a pas été testée sur un Mac Intel réel.
- **Signature** : application macOS signée ad hoc (non notariée), installateur Windows non signé → avertissement Gatekeeper / SmartScreen au premier lancement.
- **Installateur Windows** : le script Inno Setup fourni n’a pas été exécuté ici (Inno Setup indisponible sur macOS).
- Clones APFS et déduplication NTFS non détectés.
- Contenu de `~/.Trash`, Mail/Messages et zones TCC non indexé.
- Sur Windows, la corbeille applicative conserve les fichiers (restaurables) jusqu’à purge explicite depuis le Journal.
- Les éléments mis à la corbeille continuent d’occuper de l’espace jusqu’à leur suppression définitive.
- Les tailles évoluent entre l’analyse et le nettoyage : une dérive est signalée et l’élément peut être bloqué.

## Vérifications et développement

```sh
# Interface
npm run build

# Serveur local (données dans data/)
python3 server/server.py            # http://127.0.0.1:8765

# Tests automatisés (78 tests ; le serveur doit tourner pour la partie API)
python3 server/selftest.py
```

Le selftest couvre : règles, périmètre et 5 niveaux ; cohérence de l’index réel ; drapeaux (sparse, hard links, accès refusés) ; performances de navigation ; API et protections ; **pipeline destructif sur fichiers temporaires** (corbeille → restauration → purge) ; anti-double-comptage ; scan ciblé (hard links comptés une fois, liens symboliques non suivis) ; pause/reprise/annulation.

### Construire les installateurs

```sh
# macOS : .app universelle + .dmg  → release/Stockage.app, release/Stockage-1.0.0-macOS.dmg
bash scripts/build_macos.sh

# Windows (sur une machine Windows avec Node, Python, PyInstaller et Inno Setup 6)
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# → release\Stockage-Setup-1.0.0.exe
```

`packaging/Stockage.spec` (PyInstaller) embarque `dist/` (interface compilée) ; en mode empaqueté, les données sont stockées dans `~/Library/Application Support/Stockage` (macOS) ou `%LOCALAPPDATA%\Stockage` (Windows).

### Développement frontend

`npm run dev` (Vite sur `127.0.0.1:5173`, proxy `/api` vers `127.0.0.1:8765`). Variables utiles : `STORAGE_AUDIT_PORT`, `STORAGE_AUDIT_DATA`, `STORAGE_AUDIT_SCAN_ROOT` (racine de test), `STORAGE_AUDIT_OPEN=1` (ouvrir le navigateur), `STORAGE_AUDIT_NO_BROWSER=1` (ne pas l’ouvrir en mode empaqueté).

## Structure

```
launcher.py              point d’entrée de l’application empaquetée
packaging/               Stockage.spec (PyInstaller), Stockage.iss (Inno Setup), icônes
scripts/                 build_macos.sh, build_windows.ps1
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
data/                    index local (ignoré par Git)
```
