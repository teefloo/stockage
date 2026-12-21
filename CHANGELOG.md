# Journal des modifications

Toutes les versions notables de Stockage sont listées ici.
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et respecte le [versionnage sémantique](https://semver.org/lang/fr/).

## [Non publié]

### Modifié

- **Publication macOS** : `scripts/publish_macos.sh` peut remplacer les DMG d'une release existante quand le tag est plus ancien que `main`, sans déplacer le tag. Il refuse seulement si aucune release n'existe pour ce tag.
- **Fenêtre d'installation du DMG macOS habillée** : fond clair « porcelaine » au nom du projet, titre « Glissez Stockage dans Applications. », flèche vers Applications, encart « Premier lancement : ouvrez le LISEZ-MOI », icône Stockage pour le volume monté et position des icônes fixée. Construite avec `dmgbuild` (`packaging/dmg_settings.py`, fond `packaging/dmg/background.html`), installé automatiquement dans `.build-venv` par `scripts/build_macos.sh`.

### Limites connues

- Fenêtre contrôlée sur macOS 27 seulement (Finder en mode sombre, fichiers cachés et extensions affichés) : sur macOS 26 et antérieurs, la place prise par les barres de Finder diffère et n'a pas été vérifiée. Les deux DMG de la release 1.1.0 ont été remplacés par le nouveau DMG (environ 9,9 Mo au lieu de 8,3 Mo).

## [1.1.0] - 2026-12-21

Cette version est publiée avec les deux installateurs : `Stockage-1.1.0-macOS.dmg` (et son lien stable `Stockage-macOS.dmg`) et `Stockage-Setup-1.1.0.exe` (et son lien stable `Stockage-Windows.exe`).

### Ajouté

- **Autorisations macOS demandées en une seule fois** : nouvel écran d'accueil en 2 étapes. Stockage déclenche à la suite les fenêtres système pour le Bureau, Documents, Téléchargements, les volumes externes et la corbeille (Finder), puis affiche l'état de l'Accès complet au disque avec un bouton vers les Réglages Système et un bouton « Vérifier ». Une modale « Gérer les accès » reste accessible depuis le tableau de bord.
- **Vérification manuelle des mises à jour** depuis l'application : bouton « Vérifier les mises à jour » en bas de la barre latérale. Un simple GET consulté au clic sur la dernière release GitHub publique ; aucune information sur l'utilisateur ou le Mac n'est envoyée. C'est la seule requête sortante de Stockage.
- Page de présentation GitHub Pages (`docs/index.html`) avec bouton « Copier la commande », et README en anglais (`README.en.md`).
- Polices Instrument Sans et Instrument Serif embarquées dans l'application (licence OFL).
- Tests automatisés supplémentaires : dossier autorisé / absent / refusé, volumes externes, orchestration de la demande groupée (sondes simulées : ordre, états, horodatage, relecture de l'Accès complet au disque), comparaison de versions, payload, cache et vérification de mise à jour simulée, routes `/api/access/*` sans alerte système ni appel réseau (104 tests au total).
- Script de publication macOS (`scripts/publish_macos.sh`) : construit le DMG, crée la release GitHub si besoin et joint les deux fichiers macOS (`Stockage-<version>-macOS.dmg` et `Stockage-macOS.dmg`).

### Modifié

- **Interface entièrement retouchée** : palette encre et porcelaine, jauge graduée « utilisé / récupérable / optionnel / libre » avec projection « Après nettoyage recommandé : X % », chiffres clés en Instrument Serif, cartes de recommandations avec rail de niveau, navigation en vrais liens (`aria-current`), focus visible, piège de focus dans les modales, respect de `prefers-reduced-motion`, libellés accessibles sur les champs et boutons.
- **Vitesse d'analyse** : métadonnées des applications lues par lots de 250 (`mdls` groupé) et marqueurs de projets calculés pendant la collecte. Scan de `/Applications` (272 604 entrées) : 59,5 s → 29,4 s (MacBook Air Apple Silicon, mesure en développement).
- Capture d'écran du tableau de bord et de l'explorateur refaites.
- Installation macOS (`scripts/install_macos.sh`) : repli vers `~/Applications` si `Applications` n'est pas modifiable ; messages clairs si macOS refuse de remplacer une version existante (souvent l'autorisation Gestion des applications : quitter puis rouvrir l'application de terminal) ou si la copie échoue.
- Documentation macOS (README et note du DMG) : la commande Terminal est présentée comme le seul moyen d'installer sans ouvrir les Réglages ; ajout de l'avertissement de collage de Terminal (macOS 26.4+) et de la limite liée à la notarisation Apple.

### Limites connues de cette version

- Les fenêtres d'autorisation macOS réelles et le redémarrage automatique après activation de l'Accès complet au disque n'ont pas pu être testés automatiquement depuis l'environnement de développement ; la logique est couverte par les tests sur dossiers temporaires et par des réponses GitHub simulées.
- La vérification des mises à jour a besoin d'Internet ; hors ligne, elle affiche un message clair et le reste de l'application continue de fonctionner.

[1.1.0]: https://github.com/teefloo/stockage/releases/tag/v1.1.0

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
