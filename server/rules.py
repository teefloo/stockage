"""Classification rules: every node gets a category, a rank, a protection level
and a rule key that carries the concrete justification shown in the UI."""
import posixpath
import time

from common import (
    HOME, LIB, APPSUPPORT, CACHES, CONTAINERS, GROUPCONTAINERS, CATEGORIES,
    FLAG_HIDDEN, FLAG_ICLOUD, IS_WIN, ROOT, under, age_days, parent_path, base_name,
)
if IS_WIN:
    APPSUPPORT = HOME + "/AppData/Roaming"
    CACHES = HOME + "/AppData/Local"

# ---------------------------------------------------------------------------
# Rule catalogue
# ---------------------------------------------------------------------------
RULES = {}


def _r(key, category, rank, protect, locked, label, summary, regenerate,
       consequence, confidence="haute"):
    RULES[key] = {
        "key": key, "category": category, "rank": rank, "protect": protect,
        "locked": bool(locked), "label": label, "summary": summary,
        "regenerate": regenerate, "consequence": consequence,
        "confidence": confidence,
        "cat_label": CATEGORIES.get(category, {}).get("label", category),
    }
    return key


# --- Structure & système ----------------------------------------------------
_r("root", "systeme", "F", 2, True, "Racine du disque",
   "Racine logique du volume de démarrage : ne peut jamais être supprimée.",
   "Non", "Rend le Mac inutilisable.", "haute")
_r("system_sealed", "systeme", "F", 2, True, "Système macOS scellé",
   "Fait partie du volume système scellé et signé par Apple (SIP). Modification impossible sans désactiver SIP, ce que cet outil refuse de faire.",
   "Non (réinstallation macOS uniquement)", "Casse macOS et empêche les mises à jour de sécurité.", "haute")
_r("system_var", "systeme", "F", 2, True, "Données système macOS",
   "Zone gérée par macOS (bases système, mémoire virtuelle, fichiers protégés). Ne se nettoie pas à la main.",
   "Non", "Peut corrompre le système ou la mémoire virtuelle.", "haute")
_r("system_temp", "temporaires", "F", 2, True, "Dossiers temporaires gérés par macOS",
   "Contient les fichiers temporaires par session, gérés par le système (/private/var/folders). macOS les purge seul ; les supprimer à la main casse les applications ouvertes.",
   "Oui, automatiquement par macOS", "Applications instables ou fermetures inattendues.", "haute")
_r("system_config", "systeme", "F", 2, True, "Configuration système",
   "Configuration critique de macOS (/private/etc, /Library/Preferences…).",
   "Non", "Réseau, comptes ou services peuvent ne plus démarrer.", "haute")
_r("structural", "autres", "D", 2, False, "Dossier structurel",
   "Dossier conteneur indispensable à l'organisation du disque. Sélectionnez ses enfants, pas le dossier lui-même.",
   "Non applicable", "Supprimer ce dossier casserait l'arborescence attendue par macOS ou les applications.", "haute")
_r("structural_locked", "applications", "F", 2, True, "Dossier de l'application Freebuff Desktop",
   "Contient Freebuff Desktop, ses runtimes et les projets locaux (dont cet outil d'audit). Protégé en dur tant que l'application peut être en cours d'exécution.",
   "Non (réinstallation de Freebuff Desktop)", "Casse Freebuff Desktop et les projets locaux qu'il héberge, y compris cet outil.", "haute")
_r("structural_soft", "autres", "D", 2, False, "Dossier conteneur",
   "Dossier conteneur : ses sous-éléments sont classés individuellement et peuvent être sélectionnés.",
   "Non applicable", "Supprimer le conteneur entier supprimerait aussi des données variées.", "haute")
_r("home_root", "autres", "C", 2, False, "Dossier personnel",
   "Votre dossier utilisateur complet. Il contient vos documents, réglages et projets : il n'est jamais supprimable en tant qu'ensemble.",
   "Non applicable", "Perte de toutes vos données personnelles.", "haute")
_r("library_root", "autres", "D", 2, False, "Bibliothèque utilisateur (~/Library)",
   "Ensemble des réglages, caches et données d'applications de votre compte. Chaque sous-dossier est classé séparément.",
   "Non applicable", "Supprimer ~/Library entier réinitialise les applications et peut effacer des données (trousseaux, mails).", "haute")
_r("volume_mount", "systeme", "D", 2, True, "Volume monté",
   "Point de montage d'un autre volume (image disque, volume externe ou runtime). Son contenu n'est pas supprimable ici.",
   "Non applicable", "Pilote ou volume externe : à gérer avec les outils dédiés (Xcode, Docker, Finder).", "haute")

# --- Identifiants -----------------------------------------------------------
_r("credentials", "identifiants", "F", 2, True, "Clés, jetons et identifiants",
   "Contient des clés privées, mots de passe ou jetons d'authentification. Protégé en dur : l'outil ne propose jamais de le supprimer.",
   "Non", "Perte définitive des accès (SSH, cloud, dépôts Git, comptes).", "haute")
_r("credentials_file", "identifiants", "F", 2, True, "Fichier de clé ou d'identifiant",
   "Fichier de clé privée ou de secrets (clé SSH, .pem, .key, auth.json, client_secrets…). Protégé en dur.",
   "Non (à sauvegarder ailleurs si nécessaire)", "Perte définitive des accès associés.", "haute")
_r("env_file", "identifiants", "D", 1, False, "Fichier de configuration sensible (.env)",
   "Fichier de variables d'environnement : contient souvent des secrets locaux. Déverrouillage explicite requis.",
   "Non", "Les applications ou scripts qui lisent ce fichier ne démarrent plus.", "haute")

# --- Corbeille --------------------------------------------------------------
_r("trash", "corbeille", "F", 2, True, "Corbeille macOS (~/.Trash)",
   "La corbeille est protégée par la confidentialité macOS : l'audit ne peut pas la lire. L'outil y déplace les éléments sélectionnés via le mécanisme natif et garde un journal pour permettre leur restauration.",
   "Non applicable", "Vider la corbeille est irréversible.", "haute")

# --- Applications -----------------------------------------------------------
_r("app", "applications", "B", 0, True, "Application installée",
   "Application présente dans /Applications. Sa suppression libère le paquet .app mais laisse ses données tant qu'elles ne sont pas aussi retirées.",
   "Oui (réinstallation depuis l'éditeur ou le site officiel)", "L'application disparaît. Ses préférences et données sont conservées sauf si vous les supprimez aussi.", "haute")
_r("app_active", "applications", "C", 0, True, "Application utilisée récemment",
   "Application lancée en ce moment ou utilisée récemment d'après Spotlight : à conserver de préférence.",
   "Oui (réinstallation)", "Perte de l'application et de son accès direct ; réinstallation nécessaire.", "haute")
_r("app_idle", "applications", "B", 0, True, "Application peu ou jamais utilisée",
   "Application installée mais jamais ouverte récemment (ou date d'utilisation inconnue). Suppression facultative.",
   "Oui (réinstallation depuis l'éditeur)", "L'application disparaît ; ses données associées restent jusqu'à leur suppression.", "moyenne")
_r("app_system", "applications", "F", 2, True, "Application système Apple",
   "Application fournie avec macOS (/System/Applications ou /Applications/Utilities). Protégée.",
   "Non (réinstallation macOS)", "Fonctions système indisponibles.", "haute")
_r("app_data", "donnees_apps", "D", 1, False, "Données d'application",
   "Données propres à une application : sessions, réglages, extensions ou fichiers locaux. Déverrouillage explicite requis.",
   "Non (les sessions, historiques et contenus ne se recréent pas)", "L'application perd ses réglages, sessions ouvertes ou contenus locaux.", "haute")
_r("app_support_generic", "donnees_apps", "D", 1, False, "Données d'application",
   "Sous-dossier de ~/Library/Application Support rattaché à une application. Peut contenir des réglages, sessions ou contenus locaux.",
   "Non en général", "Réglages, sessions ou contenus locaux perdus.", "moyenne")
_r("app_data_active", "donnees_apps", "C", 1, False, "Données d'application (active)",
   "Données d'une application lancée ou utilisée très récemment : à conserver de préférence.",
   "Non en général", "Sessions, réglages ou contenus locaux perdus.", "haute")
_r("app_cache_dir", "caches", "S", 0, False, "Cache d'application",
   "Sous-dossier de cache d'une application (Cache, Code Cache, GPUCache, Crashpad…). Régénéré par l'application.",
   "Oui (au prochain lancement, éventuellement plus lent au premier démarrage)", "Premier lancement plus lent ou reconnexion nécessaire pour certains contenus.", "haute")
_r("browser_cache", "navigateurs", "S", 0, False, "Cache de navigateur",
   "Cache HTTP, code compilé ou shaders du navigateur. Régénéré à la navigation.",
   "Oui (re-téléchargement des pages et ressources)", "Navigation initialement plus lente ; aucune perte d'historique, de mot de passe ni d'onglet.", "haute")
_r("browser_data", "navigateurs", "D", 1, False, "Données de navigateur",
   "Profil de navigateur : historique, favoris, mots de passe, cookies, extensions et onglets. Données personnelles sensibles.",
   "Non (les favoris et historiques ne se recréent pas)", "Perte des favoris, historiques, sessions ouvertes et extensions ; les mots de passe enregistrés dans le navigateur peuvent disparaître.", "haute")
_r("browser_data_test", "navigateurs", "B", 1, False, "Profil de navigateur de test",
   "Profil Chrome for Testing : utilisé par des scripts ou tests automatisés. Suppression facultative.",
   "Partiellement (recréé au prochain lancement d'un test)", "Les tests qui réutilisent ce profil repartent de zéro.", "moyenne")
_r("browser_backup", "navigateurs", "B", 1, False, "Sauvegarde de profil navigateur",
   "Copie de sauvegarde d'un profil de navigateur (favoris, extensions, sessions). Utile seulement si vous en avez besoin.",
   "Non", "La sauvegarde est perdue ; le navigateur actif n'est pas affecté.", "haute")
_r("orphan_browser_profile", "navigateurs", "B", 1, False, "Profil de navigateur orphelin",
   "Profil d'un navigateur qui n'est plus installé dans /Applications. Il peut contenir historique, favoris et mots de passe : vérifiez avant suppression.",
   "Non", "Historique, favoris et sessions de l'ancien navigateur perdus définitivement.", "moyenne")
_r("apple_app_data", "donnees_apps", "D", 1, False, "Données d'application Apple",
   "Conteneur ou données d'une application Apple (Maps, Photos, Notes…). Déverrouillage explicite requis.",
   "Non", "Données ou réglages de l'application Apple perdus.", "haute")
_r("container_data", "donnees_apps", "D", 1, False, "Conteneur d'application",
   "Conteneur sandbox d'une application : réglages, caches et documents locaux.",
   "Non", "L'application perd ses réglages et données locales.", "moyenne")
_r("prefs", "donnees_apps", "D", 1, False, "Préférences d'application",
   "Fichier de préférences (.plist). Se recrée avec les réglages par défaut.",
   "Oui (réglages par défaut)", "Les réglages personnalisés de l'application sont réinitialisés.", "haute")
_r("launch_agent", "donnees_apps", "D", 1, False, "Service en arrière-plan (LaunchAgent)",
   "Agent de lancement ou service d'arrière-plan. Le supprimer désactive le service au prochain démarrage.",
   "Seulement en réinstallant l'application", "Le service ne démarre plus (synchronisation, mises à jour, pilotes…).", "haute")
_r("app_script", "donnees_apps", "D", 1, False, "Scripts d'extension d'application",
   "Scripts autorisés pour une application (Application Scripts).",
   "Non", "Les automatisations ou extensions associées cessent de fonctionner.", "haute")
_r("http_storage", "caches", "A", 0, False, "Stockage HTTP (état de session)",
   "Cache d'état réseau par application (HTTPStorages). Régénéré par l'application.",
   "Oui (re-téléchargement)", "Reconnexion ou premier chargement plus lent.", "haute")
_r("webkit_data", "caches", "A", 0, False, "Données WebKit (cache)",
   "Cache de rendu WebKit par application. Régénéré.",
   "Oui", "Premier affichage plus lent.", "haute")
_r("saved_state", "temporaires", "S", 0, False, "État de restauration de fenêtres",
   "Mémorise la position des fenêtres à la réouverture (Saved Application State).",
   "Oui (au prochain lancement)", "Les fenêtres rouvrent à leur position par défaut.", "haute")
_r("cookies_data", "identifiants", "D", 1, False, "Cookies de session",
   "Cookies : sessions connectées et préférences de sites. Sensible.",
   "Non (reconnexion nécessaire)", "Déconnexion de sites et perte des préférences de navigation.", "haute")

# --- Caches -----------------------------------------------------------------
_r("cache_dir", "caches", "A", 0, False, "Caches utilisateur (~/Library/Caches)",
   "Caches régénérables des applications. Le premier lancement après nettoyage peut être plus lent ; certaines données (mises à jour, polices) seront re-téléchargées.",
   "Oui", "Applications plus lentes au premier lancement ; quelques re-téléchargements.", "haute")
_r("cache_generic", "caches", "S", 0, False, "Cache régénérable",
   "Cache d'application ou de système régénérable automatiquement.",
   "Oui", "Premier lancement plus lent ou re-téléchargement mineur.", "moyenne")
_r("cache_app", "caches", "A", 0, False, "Cache d'application",
   "Cache volumineux d'une application (ressources web, index, polices). Régénéré par l'application.",
   "Oui (re-téléchargement éventuel)", "Premier lancement plus lent ; l'application peut re-télécharger des ressources.", "haute")
_r("cache_updater", "caches", "S", 0, False, "Cache de mise à jour d'application",
   "Téléchargements et paquets de mise à jour déjà installés ou en attente (Sparkle/Squirrel).",
   "Oui (re-téléchargé à la prochaine mise à jour)", "Aucun effet sur l'application installée ; la prochaine mise à jour sera simplement re-téléchargée.", "haute")
_r("cache_system_user", "caches", "A", 0, False, "Cache système utilisateur (Apple)",
   "Cache propre à une fonction macOS (géolocalisation, Siri, App Store…). Régénéré par le système.",
   "Oui", "Re-téléchargement ou recalcul au prochain usage ; sans perte de données personnelles.", "moyenne")
_r("cache_homebrew", "dev", "A", 0, False, "Cache Homebrew",
   "Téléchargements d'archives et bouteilles Homebrew déjà installées. `brew cleanup` peut les retirer proprement.",
   "Oui (re-téléchargement depuis GitHub/ghcr.io)", "Les prochaines installations ou mises à jour de formules devront re-télécharger les archives.", "haute")
_r("cache_npm", "dev", "A", 0, False, "Cache npm (_cacache)",
   "Paquets npm déjà téléchargés. `npm cache clean --force` ou cet outil libère l'espace ; réinstallations plus lentes.",
   "Oui (re-téléchargement depuis le registre npm)", "Les prochains `npm install` re-téléchargent les paquets nécessaires.", "haute")
_r("cache_npx", "dev", "S", 0, False, "Cache npx",
   "Paquets éphémères téléchargés par `npx`. Re-téléchargés à l'usage.",
   "Oui", "Un `npx` ultérieur re-téléchargera le paquet.", "haute")
_r("cache_gradle", "dev", "A", 0, False, "Cache Gradle",
   "Dépendances et artefacts compilés mis en cache par Gradle. Régénérés au prochain build.",
   "Oui (re-téléchargement Maven/Google)", "Les prochains builds Android/Gradle seront plus longs et re-téléchargeront des dépendances.", "haute")
_r("cache_gradle_wrapper", "dev", "A", 0, False, "Distributions Gradle (wrapper)",
   "Distributions Gradle téléchargées par le wrapper. Re-téléchargées au prochain build.",
   "Oui (téléchargement Gradle)", "Le prochain build qui utilise le wrapper re-téléchargera la distribution.", "haute")
_r("cache_maven", "dev", "A", 0, False, "Cache Maven (~/.m2)",
   "Dépôt local Maven des dépendances Java. Re-téléchargé au prochain build.",
   "Oui (re-téléchargement Maven Central)", "Builds Java plus lents ; dépendances re-téléchargées.", "haute")
_r("cache_pip", "dev", "A", 0, False, "Cache pip",
   "Paquets Python téléchargés par pip. `pip cache purge` peut le vider.",
   "Oui (re-téléchargement PyPI)", "Les prochaines installations Python re-téléchargeront les paquets.", "haute")
_r("cache_uv", "dev", "A", 0, False, "Cache uv",
   "Paquets et environnements Python mis en cache par uv. `uv cache clean` peut le vider.",
   "Oui (re-téléchargement PyPI)", "Les prochaines résolutions/installations uv seront plus lentes.", "haute")
_r("cache_bun", "dev", "A", 0, False, "Cache Bun",
   "Paquets téléchargés par Bun. Re-téléchargés à l'installation.",
   "Oui", "Les prochaines installations Bun re-téléchargeront les paquets.", "moyenne")
_r("cache_agent", "agents_ia", "A", 0, False, "Cache d'outil d'agent IA",
   "Caches de paquets ou de navigateur d'un agent IA (pnpm, uv, runtimes). Régénérables.",
   "Oui (re-téléchargement)", "Les prochaines installations/installations d'outils de l'agent seront plus lentes.", "haute")
_r("ai_model_cache", "ia", "B", 0, False, "Modèles IA locaux",
   "Poids de modèles IA téléchargés. Taille importante et re-téléchargement long : suppression facultative.",
   "Oui (re-téléchargement long : plusieurs Go à plusieurs dizaines de Go)", "Les modèles devront être re-téléchargés avant réutilisation.", "haute")
_r("cache_playwright", "dev", "B", 0, False, "Navigateurs Playwright",
   "Navigateurs Chromium/Firefox/WebKit téléchargés pour Playwright. Volumineux et longs à re-télécharger.",
   "Oui (`npx playwright install`, plusieurs centaines de Mo à plusieurs Go)", "Les tests Playwright échouent jusqu'à la réinstallation des navigateurs.", "haute")
_r("cache_browser_automation", "agents_ia", "A", 0, False, "Navigateurs d'automatisation téléchargés",
   "Binaires de navigateur téléchargés par un outil d'agent (agent-browser). Re-téléchargeables.",
   "Oui (téléchargement réseau)", "L'outil devra re-télécharger son navigateur avant de fonctionner.", "haute")

# --- Dev / projets ----------------------------------------------------------
_r("node_modules", "dev", "A", 0, False, "Dépendances npm (node_modules)",
   "Dépendances réinstallables avec `npm install` / `pnpm install` / `yarn`. Aucun code source n'est perdu.",
   "Oui (`npm install` dans le projet, temps et réseau nécessaires)", "Le projet ne démarre plus tant que les dépendances ne sont pas réinstallées.", "haute")
_r("node_modules_active", "dev", "C", 0, False, "Dépendances npm (projet actif)",
   "Dépendances d'un projet actif (modifications Git non enregistrées ou activité récente). À conserver de préférence.",
   "Oui (`npm install`)", "Le projet actif cesse de fonctionner jusqu'à réinstallation des dépendances.", "haute")
_r("python_venv", "dev", "A", 0, False, "Environnement virtuel Python",
   "Environnement virtuel (venv) recréable depuis requirements.txt / pyproject.toml.",
   "Oui (recréation + réinstallation des paquets)", "Les scripts utilisant ce venv échouent jusqu'à sa recréation.", "haute")
_r("python_venv_active", "dev", "C", 0, False, "Environnement virtuel Python (projet actif)",
   "Environnement virtuel d'un projet actif. À conserver de préférence.",
   "Oui (recréation + réinstallation)", "Le projet actif perd son environnement Python.", "haute")
_r("build_output", "dev", "A", 0, False, "Artefact de build",
   "Dossier généré par un build (dist, build, target, .next, .output…). Se recrée en relançant le build.",
   "Oui (relancer le build)", "Le prochain déploiement ou build devra être régénéré.", "moyenne")
_r("build_output_active", "dev", "C", 0, False, "Artefact de build (projet actif)",
   "Résultat de build d'un projet actif, peut-être prêt à déployer. À conserver de préférence.",
   "Oui (relancer le build)", "Un build ou déploiement en cours peut en dépendre.", "moyenne")
_r("build_cache", "dev", "S", 0, False, "Cache de build",
   "Cache local d'outil de build (Next, Turbo, ESLint, pytest…). Régénéré automatiquement.",
   "Oui", "Build suivant légèrement plus lent.", "haute")
_r("pycache", "dev", "S", 0, False, "Cache Python (__pycache__)",
   "Bytecode Python compilé. Régénéré à l'exécution.",
   "Oui", "Aucun impact fonctionnel ; premier import un peu plus lent.", "haute")
_r("git_history", "projets", "D", 1, True, "Historique Git (.git)",
   "Historique complet du dépôt (commits, branches, remotes, fichiers non suivis). Suppression = perte de l'historique local.",
   "Non (sauf clone à partir d'un dépôt distant, sans les commits locaux non poussés)", "Perte de tout l'historique local, des branches et des modifications non poussées.", "haute")
_r("project", "projets", "C", 1, False, "Projet de développement",
   "Projet détecté (dépôt Git ou fichier de dépendances). Classement affiné après analyse de l'activité Git.",
   "Non (code source et historique)", "Perte du code local, des modifications non poussées et de la configuration du projet.", "haute")
_r("project_active", "projets", "C", 1, False, "Projet actif",
   "Projet avec activité récente ou modifications Git non enregistrées : à conserver de préférence.",
   "Non (code source)", "Perte de code, de l'historique local et des modifications non enregistrées.", "haute")
_r("project_idle", "projets", "B", 1, False, "Projet ancien / inactif",
   "Projet sans activité récente et sans modification Git en attente. Suppression facultative, après avoir vérifié qu'il est sauvegardé (dépôt distant ou sauvegarde).",
   "Non (code source)", "Perte du projet local et de son historique Git local.", "moyenne")
_r("projects_root", "projets", "D", 2, False, "Dossier de projets",
   "Conteneur de plusieurs projets. Sélectionnez les projets individuellement.",
   "Non applicable", "Supprimer le conteneur effacerait tous les projets qu'il contient.", "haute")
_r("github_root", "projets", "D", 2, False, "Dossier de projets GitHub",
   "Conteneur de projets. Chaque sous-dossier est classé comme projet indépendant.",
   "Non applicable", "Supprimer le conteneur effacerait tous les projets.", "haute")
_r("config_app", "donnees_apps", "D", 1, False, "Configuration d'outil",
   "Réglages d'un outil en ligne de commande ou d'un agent (fichiers de configuration). Rarement volumineux, souvent utile.",
   "Partiellement (réauthentification ou reconfiguration)", "L'outil perd ses réglages, sessions ou connexions.", "moyenne")
_r("agent_data", "agents_ia", "B", 1, False, "Données d'agent IA",
   "Données d'un agent IA : sessions, réglages, plugins ou historiques. Utile si l'agent est encore utilisé.",
   "Non (historique non reproductible)", "L'agent perd ses sessions, réglages ou plugins.", "moyenne")
_r("agent_runtime", "agents_ia", "C", 1, False, "Runtime / installation d'agent IA actif",
   "Installation d'un agent IA actif (processus en cours ou mis à jour récemment). À conserver de préférence.",
   "Oui (réinstallation longue)", "L'agent cesse de fonctionner jusqu'à réinstallation.", "haute")
_r("agent_install", "agents_ia", "B", 1, False, "Installation d'agent IA",
   "Composants installés par un agent IA. À conserver si l'agent est utilisé.",
   "Oui (réinstallation)", "L'agent peut nécessiter une réinstallation.", "moyenne")
_r("agent_archive", "agents_ia", "B", 0, False, "Archives de sessions d'agent IA",
   "Historique de conversations archivées d'un agent IA. Aucun autre fichier n'en dépend.",
   "Non", "Les conversations archivées sont perdues.", "haute")
_r("agent_history_db", "agents_ia", "B", 1, False, "Base d'historique d'agent IA",
   "Base de données d'historique/état d'un agent IA (volumineuse). Déverrouillage requis.",
   "Non", "Historique et état local de l'agent perdus.", "haute")
_r("agent_browser_data", "agents_ia", "B", 1, False, "Données de navigateur intégré d'agent IA",
   "Profil de navigateur utilisé par un agent IA (Codex…). Peut contenir des sessions connectées et des données de navigation.",
   "Non", "L'agent perd ses sessions web, cookies et données de navigation.", "moyenne")
_r("agent_browser_partitions", "agents_ia", "D", 1, False, "Partitions de navigateur d'agent IA",
   "Partitions de navigateur isolées (comptes et sessions web d'un agent IA).",
   "Non", "Les comptes connectés dans l'agent sont déconnectés.", "moyenne")
_r("agent_tool", "agents_ia", "B", 0, False, "Outil téléchargé par un agent IA",
   "Version active d'un outil téléchargé par un agent (navigateur, runtime Node, pilote). Re-téléchargeable.",
   "Oui (re-téléchargement)", "L'agent devra re-télécharger l'outil.", "moyenne")
_r("old_tool_version", "agents_ia", "A", 0, False, "Ancienne version d'un outil d'agent IA",
   "Version obsolète d'un outil téléchargé par un agent : une version plus récente est déjà présente.",
   "Oui (re-téléchargement si besoin)", "Aucun impact : la version courante reste installée.", "haute")
_r("agent_bin", "agents_ia", "B", 0, False, "Binaires d'outil d'agent IA",
   "Exécutables téléchargés par un agent IA. Re-téléchargeables si l'agent est encore utilisé.",
   "Oui (re-téléchargement)", "L'agent peut nécessiter une réinstallation.", "moyenne")
_r("uv_tools", "dev", "B", 0, False, "Outils Python installés par uv",
   "Outils et interpréteurs Python installés par uv (~/.local/share/uv). Réinstallables avec `uv tool install`.",
   "Oui (`uv tool install` / `uv python install`)", "Les outils uv disparaissent jusqu'à réinstallation.", "haute")
_r("xcode_clt", "dev", "D", 1, False, "Xcode Command Line Tools",
   "Outils de développement en ligne de commande (git, clang, make…). Nécessaires à de nombreux scripts, Homebrew et builds.",
   "Oui (xcode-select --install, téléchargement de plusieurs centaines de Mo)", "git, clang, make et les builds en ligne de commande ne fonctionnent plus jusqu'à réinstallation.", "haute")
_r("toolchain", "dev", "B", 0, False, "Toolchain de développement",
   "JDK ou outil de compilation téléchargé (Gradle, Android…). Re-téléchargeable.",
   "Oui (re-téléchargement)", "Les builds concernés nécessiteront un re-téléchargement.", "haute")
_r("dev_bin", "dev", "D", 1, False, "Binaires d'outils en ligne de commande",
   "Exécutables installés dans ~/.local/bin (Node, agents, outils). Nécessaires à vos scripts et applications.",
   "Oui (réinstallation via gestionnaire de paquets)", "Les commandes installées localement ne fonctionnent plus.", "haute")
_r("dev_tool_dir", "dev", "D", 2, False, "Environnement de développement",
   "Dossier d'outil de développement : ses sous-dossiers (caches, toolchains, SDK) sont classés séparément.",
   "Non applicable", "Supprimer l'ensemble casserait l'outil.", "haute")
_r("android_sdk", "dev", "D", 1, False, "SDK Android",
   "SDK Android installé localement (plateformes, build-tools). Re-téléchargeable mais nécessaire aux builds Android.",
   "Oui (Android Studio / sdkmanager)", "Les builds Android ne fonctionnent plus jusqu'à réinstallation.", "haute")
_r("android_avd", "dev", "D", 1, False, "Émulateur Android (AVD)",
   "Image et données d'un émulateur Android virtuel.",
   "Oui (recréation de l'émulateur)", "Les données de l'émulateur (applications installées, état) sont perdues.", "haute")
_r("xcode_derived_data", "dev", "A", 0, False, "Xcode DerivedData (cache de compilation)",
   "Index et produits intermédiaires de compilation Xcode. Xcode les recrée au prochain build.",
   "Oui (recompilation complète : 10 à 30 min selon le projet)", "Le prochain build Xcode sera complet et plus long.", "haute")
_r("xcode_device_support", "dev", "B", 0, False, "Xcode iOS DeviceSupport (symboles de débogage)",
   "Symboles de débogage copiés depuis un iPhone/iPad lors d'une connexion. Re-copiés automatiquement si l'appareil est reconnecté.",
   "Oui (re-copie depuis l'appareil, ou re-téléchargement)", "Déboguer sur cet appareil nécessitera de le reconnecter pour recopier les symboles.", "haute")
_r("xcode_archives", "dev", "D", 1, False, "Archives Xcode (builds livrés)",
   "Archives de builds Xcode (.xcarchive) : souvent la seule copie d'une version livrée et de ses symboles de crash.",
   "Non en général", "Impossible de re-signer ou re-soumettre ces versions ; symboles de crash perdus.", "haute")
_r("xcode_data", "dev", "D", 1, False, "Données Xcode",
   "Réglages, comptes et données de développement Xcode.",
   "Partiellement", "Xcode perd ses réglages, comptes ou index.", "moyenne")
_r("sim_device", "dev", "B", 0, False, "Simulateur iOS (données d'appareil)",
   "Données d'un simulateur iOS (applications installées, état). Suppression facultative ; `xcrun simctl delete` est la méthode propre.",
   "Oui (recréer un simulateur, réinstaller les apps)", "Les applications et données de ce simulateur sont perdues.", "haute")
_r("sim_device_unavailable", "dev", "A", 0, False, "Simulateur iOS obsolète",
   "Simulateur dont le runtime n'est plus disponible : ses données ne peuvent plus servir. `xcrun simctl delete unavailable` peut les retirer.",
   "Non pertinent (inutilisable)", "Aucun impact : le runtime nécessaire n'existe plus.", "haute")
_r("docker_data", "dev", "D", 1, False, "Données Docker Desktop",
   "Images, conteneurs, volumes et configurations Docker. Supprimer Docker.raw efface tout Docker (images, volumes, bases de données).",
   "Oui (re-téléchargement des images, mais volumes et données internes non)", "Perte définitive des volumes, bases de données et conteneurs Docker.", "haute")
_r("docker_disk", "dev", "D", 1, False, "Disque virtuel Docker (Docker.raw)",
   "Fichier creux (sparse) contenant tout le stockage Docker. Sa taille logique (245 Go) diffère de l'espace réel occupé (~17,8 Go). Préférez `docker system prune` puis une compaction via Docker Desktop si nécessaire.",
   "Oui pour les images (re-téléchargement), non pour les volumes", "Perte définitive de tous les conteneurs, images, volumes et bases de données Docker.", "haute")
_r("homebrew_cellar", "dev", "D", 2, True, "Homebrew : paquets installés",
   "Paquets gérés par Homebrew (Cellar/Caskroom). Ne se suppriment pas à la main : utilisez `brew uninstall` ou `brew autoremove`.",
   "Oui (brew install)", "Casser les liens et les reçus Homebrew ; des outils en ligne de commande cessent de fonctionner.", "haute")
_r("homebrew_root", "dev", "D", 2, False, "Homebrew (/opt/homebrew)",
   "Installation Homebrew : binaires, bibliothèques et paquets. Les sous-dossiers gérés par Homebrew sont protégés ; seuls les caches sont nettoyables ici.",
   "Oui (réinstallation via le site Homebrew)", "Tous les outils installés via Homebrew disparaissent.", "haute")
_r("brew_tmp", "dev", "A", 0, False, "Anciennes versions Homebrew en attente",
   "Anciennes versions de formules conservées temporairement par Homebrew (`brew cleanup`).",
   "Oui (re-téléchargement si nécessaire)", "Aucun impact sur les formules installées.", "haute")
_r("ios_runtime_asset", "dev", "C", 1, False, "Runtime iOS Simulator (image disque Apple)",
   "Image du runtime iOS utilisé par les simulateurs Xcode (~19 Go réels, montée comme volume scellé). Nécessaire pour lancer les simulateurs iOS ; gérez-la depuis Xcode › Réglages › Composants.",
   "Oui (re-téléchargement via Xcode, plusieurs Go)", "Les simulateurs iOS cessent de fonctionner jusqu'au re-téléchargement du runtime.", "haute")
_r("printer_drivers", "donnees_apps", "B", 1, False, "Pilotes d'imprimante",
   "Pilotes et logiciels d'imprimante (HP…). Ré-installables depuis le site du fabricant si l'imprimante est encore utilisée.",
   "Oui (pilote constructeur)", "L'imprimante peut nécessiter la réinstallation du pilote.", "moyenne")

# --- Logs & temporaires -----------------------------------------------------
_r("logs_dir", "logs", "S", 0, False, "Journaux",
   "Fichiers journaux des applications et du système. Aucun n'est nécessaire au fonctionnement ; les applications recréent leurs journaux.",
   "Oui (recréés à l'usage)", "Historique de diagnostic perdu ; les applications continuent de fonctionner.", "haute")
_r("log_file", "logs", "S", 0, False, "Fichier journal",
   "Fichier de journal. Peut être supprimé sans risque fonctionnel (sauf besoin de diagnostic).",
   "Oui", "Historique de diagnostic perdu.", "haute")
_r("crash_reports", "logs", "A", 0, False, "Rapports de plantage",
   "Rapports de plantage et diagnostics. Utiles seulement pour analyser un incident passé.",
   "Oui", "Rapports de diagnostic perdus.", "haute")
_r("tmp_old", "temporaires", "A", 0, False, "Fichier temporaire ancien",
   "Fichier temporaire non modifié depuis plus de 7 jours. Peu probable qu'il soit encore utilisé.",
   "Non (données de travail temporaires)", "Un programme pourrait encore s'attendre à ce fichier ; vérifiez le nom.", "moyenne")
_r("tmp_mid", "temporaires", "B", 0, False, "Fichier temporaire récent (1 à 7 jours)",
   "Fichier temporaire modifié il y a 1 à 7 jours : probablement résiduel, mais peut encore servir.",
   "Non", "Un programme pourrait encore s'attendre à ce fichier.", "moyenne")
_r("tmp_recent", "temporaires", "C", 0, False, "Fichier temporaire très récent",
   "Fichier temporaire modifié il y a moins de 24 h : peut appartenir à une tâche en cours. À conserver de préférence.",
   "Non", "Une tâche en cours peut échouer.", "moyenne")
_r("dsstore", "temporaires", "S", 0, False, "Métadonnées Finder (.DS_Store)",
   "Fichier de métadonnées du Finder (positions d'icônes). Recréé automatiquement.",
   "Oui", "Aucun impact : Finder recrée le fichier.", "haute")

# --- Documents & médias -----------------------------------------------------
_r("documents", "documents", "D", 1, False, "Documents personnels",
   "Vos documents personnels. Aucun outil ne peut savoir s'ils sont sauvegardés ailleurs : protection par défaut, déverrouillage explicite requis.",
   "Non", "Perte potentielle de données personnelles irremplaçables.", "haute")
_r("desktop", "documents", "D", 1, False, "Bureau",
   "Fichiers posés sur le Bureau. Données personnelles : protection par défaut.",
   "Non", "Perte potentielle de données personnelles.", "haute")
_r("downloads", "telechargements", "D", 1, False, "Téléchargements",
   "Fichiers téléchargés. Données personnelles : protection par défaut. Les anciens installateurs (.dmg, .pkg, archives) sont signalés séparément.",
   "Non (re-téléchargement parfois possible)", "Perte des fichiers téléchargés.", "haute")
_r("old_installer", "telechargements", "B", 0, False, "Installateur ou archive téléchargé ancien",
   "Installateur ou archive présent dans Téléchargements depuis plus de 30 jours. Ré-téléchargeable depuis le site de l'éditeur.",
   "Oui (re-téléchargement depuis l'éditeur)", "L'installateur n'est plus disponible localement ; l'application déjà installée n'est pas affectée.", "moyenne")
_r("media", "medias", "D", 1, False, "Photos, vidéos et musique",
   "Bibliothèque multimédia personnelle (Photos, Films, Musique). Protection par défaut, déverrouillage explicite requis.",
   "Non", "Perte potentielle de souvenirs et médias irremplaçables.", "haute")
_r("vault", "documents", "D", 1, False, "Coffre de notes / documents",
   "Coffre de notes ou de documents (Obsidian…). Données personnelles.",
   "Non", "Perte potentielle de notes et documents.", "haute")
_r("downloads_dmg_mounted", "telechargements", "D", 1, False, "Installateur ancien (image montée ?)",
   "Image disque téléchargée. Si elle est encore montée, sa suppression est bloquée.", "Oui", "Perte de l'installateur.", "moyenne")

# --- iCloud / sauvegardes ---------------------------------------------------
_r("icloud_data", "icloud", "D", 1, False, "Données iCloud Drive",
   "Contenu synchronisé avec iCloud (fichiers disponibles hors ligne et marqueurs .icloud). Supprimer un fichier ici le supprime aussi dans iCloud.",
   "Oui (re-téléchargement depuis iCloud si « Optimiser le stockage » est actif)", "Le fichier est supprimé de tous les appareils via iCloud.", "haute")
_r("iphone_backup", "sauvegardes", "D", 1, False, "Sauvegarde locale d'iPhone/iPad",
   "Sauvegarde locale d'un appareil iOS (MobileSync). Peut être la seule sauvegarde complète de l'appareil.",
   "Non (nouvelle sauvegarde locale nécessaire, si l'appareil est disponible)", "Perte de la sauvegarde locale de l'appareil.", "haute")
_r("browser_migration_backup", "sauvegardes", "B", 1, False, "Sauvegarde de migration navigateur",
   "Copies de profils créées lors d'une migration de navigateur (favoris, cookies, sessions). Utile uniquement si la migration n'est pas terminée ; peut contenir des données sensibles.",
   "Non", "Les sauvegardes de l'ancien navigateur sont perdues ; le navigateur actuel n'est pas affecté.", "moyenne")
_r("migration_work", "sauvegardes", "B", 1, False, "Dossier de travail de migration navigateur",
   "Scripts, journaux et rapports d'une migration de navigateur. Sans valeur une fois la migration validée.",
   "Non", "Les journaux de migration sont perdus.", "moyenne")

# --- Résidus ----------------------------------------------------------------
_r("residue_appdata", "residus", "B", 1, False, "Résidu : données d'application orpheline",
   "Données au nom d'une application qui ne figure plus dans /Applications. Qualification incertaine : un outil en ligne de commande ou un ancien usage peut encore s'appuyer dessus.",
   "Non", "Réglages, sessions ou contenus locaux de l'ancienne application perdus.", "moyenne")
_r("residue_cache", "residus", "A", 0, False, "Résidu : cache d'application désinstallée",
   "Cache d'une application qui n'est plus installée. Régénérable et sans usage actif identifié.",
   "Oui", "Aucun impact identifié.", "moyenne")
_r("residue_container", "residus", "B", 1, False, "Résidu : conteneur d'application désinstallée",
   "Conteneur d'une application qui n'est plus installée. Peut contenir des documents locaux : vérifiez avant suppression.",
   "Non", "Données locales de l'ancienne application perdues.", "moyenne")
_r("residue_other", "residus", "B", 1, False, "Résidu d'application",
   "Élément attribué à une application désinstallée. Confiance moyenne.",
   "Non", "Données de l'ancienne application perdues.", "moyenne")

# --- Défauts ----------------------------------------------------------------
_r("cache_generic_parent", "caches", "A", 0, False, "Dossier de caches",
   "Regroupe des caches d'applications régénérables. Le premier lancement après nettoyage peut être plus lent.",
   "Oui", "Applications plus lentes au premier lancement.", "haute")
_r("home_dir_active", "autres", "C", 1, False, "Dossier de travail récent",
   "Dossier non classé du dossier personnel, modifié récemment. À conserver par prudence.",
   "Non", "Perte potentielle de fichiers de travail.", "faible")
_r("home_dir_old", "autres", "B", 1, False, "Dossier de travail ancien",
   "Dossier non classé du dossier personnel, sans activité récente. Suppression facultative, à vérifier.",
   "Non", "Perte potentielle de fichiers de travail anciens.", "faible")
_r("dotdir_data", "autres", "B", 1, False, "Données d'outil (dossier caché)",
   "Dossier caché du dossier personnel, non reconnu précisément. Peut contenir la configuration ou l'état d'un outil.",
   "Non", "L'outil associé peut perdre ses réglages ou son état.", "faible")
_r("library_data", "donnees_apps", "D", 1, False, "Données de la bibliothèque utilisateur",
   "Sous-dossier de ~/Library non rattaché précisément à une application. Contient réglages ou données d'applications : prudence.",
   "Non", "Réglages ou données d'application perdus.", "faible")
_r("unknown_protected", "autres", "?", 1, False, "Élément non identifié",
   "Les informations disponibles ne permettent pas de déterminer l'usage de cet élément en confiance. À conserver jusqu'à vérification.",
   "Inconnue", "Conséquence inconnue : ne pas supprimer sans vérifier.", "faible")
_r("other_system_root", "systeme", "F", 2, True, "Élément racine système",
   "Répertoire ou fichier spécial à la racine du volume, géré par le système.",
   "Non", "Risque système.", "haute")
_r("win_system", "systeme", "F", 2, True, "Système Windows",
   "Composants du système d'exploitation Windows. Modification impossible : utilisez les outils Windows (nettoyage de disque, Dism).",
   "Non", "Casse Windows et empêche les mises à jour.", "haute")
_r("program_files", "applications", "D", 2, False, "Programmes installés",
   "Programmes installés sur la machine. Ne se suppriment pas à la main : utilisez la désinstallation native de chaque application.",
   "Oui (réinstallation depuis l'éditeur)", "L'application cesse de fonctionner et laisse des restes dans le registre.", "haute")
_r("recycle", "corbeille", "F", 2, True, "Corbeille Windows",
   "La corbeille système est gérée par Windows. Utilisez les paramètres Windows pour la vider.",
   "Non applicable", "Vider la corbeille est irréversible.", "haute")
_r("win_startup", "donnees_apps", "D", 1, False, "Programme lancé au démarrage",
   "Raccourci ou entrée lancée à l'ouverture de session. Supprimer le raccourci désactive le démarrage automatique (l'application elle-même reste installée).",
   "Seulement en réinstallant ou recréant le raccourci", "L'application ne se lance plus automatiquement au démarrage.", "haute")
_r("win_packages", "donnees_apps", "D", 1, False, "Données d'application du Store",
   "Données d'une application installée depuis le Microsoft Store. Peut contenir des réglages et fichiers locaux.",
   "Non en général", "L'application perd ses réglages et données locales.", "moyenne")

# ---------------------------------------------------------------------------
# Context helpers
# ---------------------------------------------------------------------------

def ctx_of(key):
    r = RULES[key]
    return (r["category"], r["rank"], r["protect"], key, r["locked"])


def node_rule(key):
    r = RULES[key]
    return r["category"], r["rank"], r["protect"], key


# Installed application index (set by apps.py before scanning)
APP_INDEX = {"ids": set(), "keys": {}, "names": {}, "installed": False}

# Exact-path rules that depend on the machine's home directory
def _build_path_rules():
    if IS_WIN:
        return _build_win_path_rules()
    return _build_mac_path_rules()


def _build_win_path_rules():
    r = ROOT
    h = HOME
    p = {}
    p[r] = "root"
    p[r + "Windows"] = "win_system"
    p[r + "Windows/Temp"] = "structural_soft"
    p[r + "Program Files"] = "program_files"
    p[r + "Program Files (x86)"] = "program_files"
    p[r + "ProgramData"] = "structural_soft"
    p[r + "Users"] = "structural"
    p[r + "Users/Public"] = "structural_soft"
    p[r + "$Recycle.Bin"] = "recycle"
    p[r + "System Volume Information"] = "win_system"
    p[r + "Recovery"] = "win_system"
    p[h] = "home_root"
    p[h + "/AppData"] = "structural_soft"
    p[h + "/AppData/Local"] = "structural_soft"
    p[h + "/AppData/LocalLow"] = "structural_soft"
    p[h + "/AppData/Roaming"] = "structural_soft"
    p[h + "/AppData/Local/Temp"] = "structural_soft"
    p[h + "/AppData/Local/Programs"] = "structural_soft"
    p[h + "/AppData/Local/Packages"] = "structural_soft"
    p[h + "/AppData/Local/Microsoft"] = "structural_soft"
    p[h + "/AppData/Local/Microsoft/Windows"] = "win_system"
    p[h + "/AppData/Local/Google"] = "structural_soft"
    p[h + "/AppData/Local/Google/Chrome"] = "structural_soft"
    p[h + "/AppData/Local/Google/Chrome/User Data"] = "browser_data"
    p[h + "/AppData/Local/Google/Chrome/Application"] = "program_files"
    p[h + "/AppData/Local/Google/Chrome for Testing"] = "browser_data_test"
    p[h + "/AppData/Local/Chromium"] = "browser_data"
    p[h + "/AppData/Local/Microsoft/Edge/User Data"] = "browser_data"
    p[h + "/AppData/Local/Mozilla/Firefox/Profiles"] = "browser_data"
    p[h + "/AppData/Local/BraveSoftware/Brave-Browser/User Data"] = "browser_data"
    p[h + "/AppData/Local/pip"] = "cache_pip"
    p[h + "/AppData/Local/pip/Cache"] = "cache_pip"
    p[h + "/AppData/Local/uv"] = "cache_uv"
    p[h + "/AppData/Local/npm-cache"] = "cache_npm"
    p[h + "/AppData/Local/Yarn"] = "cache_generic"
    p[h + "/AppData/Local/D3DSCache"] = "cache_generic"
    p[h + "/AppData/Local/CrashDumps"] = "cache_generic"
    p[h + "/AppData/Local/Docker"] = "docker_data"
    p[h + "/AppData/Roaming/Microsoft"] = "structural_soft"
    p[h + "/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"] = "structural_soft"
    p[h + "/AppData/Roaming/Microsoft/Windows/Recent"] = "temporaires"
    p[h + "/Documents"] = "documents"
    p[h + "/Desktop"] = "desktop"
    p[h + "/Downloads"] = "downloads"
    p[h + "/Pictures"] = "media"
    p[h + "/Videos"] = "media"
    p[h + "/Music"] = "media"
    p[h + "/Favorites"] = "structural_soft"
    p[h + "/.ssh"] = "credentials"
    p[h + "/.gnupg"] = "credentials"
    p[h + "/.aws"] = "credentials"
    p[h + "/.kube"] = "credentials"
    p[h + "/.config"] = "structural_soft"
    p[h + "/.config/gcloud"] = "credentials"
    p[h + "/.cache"] = "structural_soft"
    p[h + "/.cache/pip"] = "cache_pip"
    p[h + "/.cache/uv"] = "cache_uv"
    p[h + "/.npm"] = "dev_tool_dir"
    p[h + "/.npm/_cacache"] = "cache_npm"
    p[h + "/.gradle"] = "dev_tool_dir"
    p[h + "/.gradle/caches"] = "cache_gradle"
    p[h + "/.m2"] = "dev_tool_dir"
    p[h + "/.m2/repository"] = "cache_maven"
    p[h + "/.android"] = "dev_tool_dir"
    p[h + "/.android/avd"] = "android_avd"
    p[h + "/.cargo"] = "dev_tool_dir"
    p[h + "/.rustup"] = "toolchain"
    p[h + "/.ollama"] = "dev_tool_dir"
    p[h + "/.ollama/models"] = "ai_model_cache"
    p[h + "/.docker"] = "config_app"
    p[h + "/.vscode/extensions"] = "toolchain"
    p[h + "/OneDrive"] = "icloud_data"
    return p


def _build_mac_path_rules():
    h = HOME
    p = {}
    p["/"] = "root"
    p["/System"] = "system_sealed"
    p["/System/Library"] = "system_sealed"
    p["/System/Library/AssetsV2/com_apple_MobileAsset_iOSSimulatorRuntime"] = "ios_runtime_asset"
    p["/bin"] = "system_sealed"
    p["/sbin"] = "system_sealed"
    p["/usr"] = "structural"
    p["/usr/local"] = "structural"
    p["/private"] = "structural"
    p["/private/etc"] = "system_config"
    p["/private/var"] = "structural"
    p["/private/var/db"] = "system_var"
    p["/private/var/vm"] = "system_var"
    p["/private/var/protected"] = "system_var"
    p["/private/var/run"] = "system_var"
    p["/private/var/root"] = "system_var"
    p["/private/var/folders"] = "system_temp"
    p["/private/var/log"] = "logs_dir"
    p["/private/var/logs"] = "logs_dir"
    p["/private/var/tmp"] = "structural_soft"
    p["/private/tmp"] = "structural_soft"
    p["/Volumes"] = "structural"
    p["/Users"] = "structural"
    p["/Users/Shared"] = "structural_soft"
    p["/Library"] = "structural"
    p["/Library/Caches"] = "cache_dir"
    p["/Library/Logs"] = "logs_dir"
    p["/Library/Application Support"] = "structural_soft"
    p["/Library/Developer"] = "structural_soft"
    p["/Library/Developer/CommandLineTools"] = "xcode_clt"
    p["/Library/Developer/CoreSimulator"] = "system_var"
    p["/Library/Developer/DeveloperDiskImages"] = "xcode_data"
    p["/Library/Printers"] = "printer_drivers"
    p["/Library/Apple"] = "system_config"
    p["/Library/Keychains"] = "credentials"
    p["/Library/PrivilegedHelperTools"] = "system_config"
    p["/Library/Extensions"] = "system_config"
    p["/Library/Frameworks"] = "system_config"
    p["/Library/LaunchDaemons"] = "system_config"
    p["/Library/LaunchAgents"] = "system_config"
    p["/Library/Preferences"] = "system_config"
    p["/Library/User Template"] = "system_sealed"
    p["/Library/WebServer"] = "library_data"
    p["/Library/Image Capture"] = "system_config"
    p["/Library/Documentation"] = "system_config"
    p["/Library/Ruby"] = "system_config"
    p["/Library/Updates"] = "system_var"
    p["/Applications"] = "structural"
    p["/Applications/Utilities"] = "structural_soft"
    p["/opt"] = "structural"
    p["/opt/homebrew"] = "homebrew_root"
    for sub in ("Cellar", "Caskroom"):
        p["/opt/homebrew/" + sub] = "homebrew_cellar"
    p["/opt/homebrew/bin"] = "homebrew_cellar"
    p["/opt/homebrew/sbin"] = "homebrew_cellar"
    p["/opt/homebrew/lib"] = "homebrew_cellar"
    p["/opt/homebrew/opt"] = "homebrew_cellar"
    p["/opt/homebrew/share"] = "homebrew_cellar"
    p["/opt/homebrew/Library"] = "homebrew_cellar"
    p["/opt/homebrew/var"] = "structural_soft"
    p["/opt/homebrew/var/homebrew"] = "structural_soft"
    p["/opt/homebrew/var/homebrew/tmp"] = "structural_soft"
    p["/opt/homebrew/var/homebrew/tmp/.cellar"] = "brew_tmp"
    p["/opt/homebrew/var/homebrew/locks"] = "structural_soft"
    # Home
    p[h] = "home_root"
    p[h + "/Library"] = "library_root"
    p[h + "/Applications"] = "structural_soft"
    p[h + "/Documents"] = "documents"
    p[h + "/Documents/GitHub"] = "github_root"
    p[h + "/Documents/GitHub/Site Web"] = "projects_root"
    p[h + "/Documents/Codex"] = "structural_soft"
    p[h + "/dev"] = "projects_root"
    p[h + "/Desktop"] = "desktop"
    p[h + "/Downloads"] = "downloads"
    p[h + "/Pictures"] = "media"
    p[h + "/Movies"] = "media"
    p[h + "/Music"] = "media"
    p[h + "/Public"] = "structural_soft"
    p[h + "/Divers"] = "home_dir_old"
    p[h + "/Obsidian"] = "vault"
    p[h + "/.Trash"] = "trash"
    p[h + "/.ssh"] = "credentials"
    p[h + "/.gnupg"] = "credentials"
    p[h + "/.aws"] = "credentials"
    p[h + "/.kube"] = "credentials"
    p[h + "/.config"] = "structural_soft"
    # ~/.config children
    p[h + "/.config/gcloud"] = "credentials"
    p[h + "/.config/freebuff-desktop"] = "structural_locked"
    p[h + "/.config/freebuff-desktop/local-projects"] = "structural_locked"
    p[h + "/.cache"] = "structural_soft"
    p[h + "/.npm"] = "dev_tool_dir"
    p[h + "/.npm/_cacache"] = "cache_npm"
    p[h + "/.npm/_npx"] = "cache_npx"
    p[h + "/.npm/_logs"] = "logs_dir"
    p[h + "/.gradle"] = "dev_tool_dir"
    p[h + "/.gradle/caches"] = "cache_gradle"
    p[h + "/.gradle/wrapper"] = "cache_gradle_wrapper"
    p[h + "/.gradle/jdks"] = "toolchain"
    p[h + "/.gradle/daemon"] = "logs_dir"
    p[h + "/.m2"] = "dev_tool_dir"
    p[h + "/.m2/repository"] = "cache_maven"
    p[h + "/.android"] = "dev_tool_dir"
    p[h + "/.android/avd"] = "android_avd"
    p[h + "/.android/cache"] = "cache_generic"
    p[h + "/.android/build-cache"] = "cache_generic"
    p[h + "/.bun"] = "dev_tool_dir"
    p[h + "/.bun/install/cache"] = "cache_bun"
    p[h + "/.bun/install/global"] = "dev_bin"
    p[h + "/.local"] = "structural_soft"
    p[h + "/.local/bin"] = "dev_bin"
    p[h + "/.local/share"] = "dev_tool_dir"
    p[h + "/.local/share/uv"] = "uv_tools"
    p[h + "/.local/share/opencode"] = "agent_data"
    p[h + "/.local/share/claude"] = "agent_data"
    p[h + "/.docker"] = "config_app"
    p[h + "/.docker/config.json"] = "credentials_file"
    p[h + "/.ollama"] = "dev_tool_dir"
    p[h + "/.ollama/models"] = "ai_model_cache"
    p[h + "/.ollama/logs"] = "logs_dir"
    p[h + "/.expo"] = "cache_generic"
    p[h + "/.platformio"] = "cache_generic"
    p[h + "/.platformio/platforms"] = "toolchain"
    p[h + "/.platformio/packages"] = "toolchain"
    p[h + "/.zsh_sessions"] = "agent_data"
    p[h + "/.mitmproxy"] = "credentials"
    p[h + "/.mcp-auth"] = "credentials"
    p[h + "/.supabase"] = "credentials"
    p[h + "/.cups"] = "system_config"
    p[h + "/.homebrew"] = "config_app"
    # agents
    p[h + "/.hermes"] = "structural_soft"
    p[h + "/.hermes/cache"] = "cache_agent"
    p[h + "/.hermes/hermes-agent"] = "agent_runtime"
    p[h + "/.hermes/hermes-agent/node_modules"] = "node_modules_active"
    p[h + "/.hermes/tools"] = "structural_soft"
    p[h + "/.hermes/installs"] = "agent_install"
    p[h + "/.hermes/node"] = "agent_install"
    p[h + "/.hermes/logs"] = "logs_dir"
    p[h + "/.hermes/skills"] = "agent_data"
    p[h + "/.codex"] = "structural_soft"
    p[h + "/.codex/archived_sessions"] = "agent_archive"
    p[h + "/.codex/sessions"] = "agent_history_db"
    p[h + "/.codex/cache"] = "cache_agent"
    p[h + "/.codex/auth.json"] = "credentials_file"
    p[h + "/.codex-chatgpt-web"] = "structural_soft"
    p[h + "/.codex-chatgpt-web/secrets"] = "credentials"
    p[h + "/.codex-chatgpt-web/versions"] = "structural_soft"
    p[h + "/.claude"] = "structural_soft"
    p[h + "/.gemini"] = "structural_soft"
    p[h + "/.gemini/bin"] = "agent_bin"
    p[h + "/.gemini/logs"] = "logs_dir"
    p[h + "/.gemini/antigravity"] = "agent_data"
    p[h + "/.antigravity-ide"] = "agent_data"
    p[h + "/.antigravity-cli"] = "agent_data"
    p[h + "/.opencode"] = "agent_data"
    p[h + "/.copilot"] = "agent_data"
    p[h + "/.agent-browser"] = "structural_soft"
    p[h + "/.agent-browser/browsers"] = "cache_browser_automation"
    p[h + "/.agents"] = "agent_data"
    p[h + "/.strix"] = "agent_data"
    p[h + "/.reverse-api"] = "agent_data"
    p[h + "/.g1-acq"] = "agent_data"
    p[h + "/.playwright-mcp"] = "agent_data"
    p[h + "/.n8n-mcp"] = "agent_data"
    p[h + "/.next-devtools-mcp"] = "agent_data"
    p[h + "/.impeccable"] = "agent_data"
    p[h + "/.mobilecli"] = "agent_data"
    p[h + "/.codex-chatgpt-web/bin"] = "agent_runtime"
    p[h + "/.codex-chatgpt-web/versions"] = "structural_soft"
    # Migration backups
    p[h + "/BrowserMigrationCometToChrome"] = "browser_migration_backup"
    p[h + "/Comet-Chrome-Migration-2026-11-06"] = "migration_work"
    # Library children
    p[h + "/Library/Caches"] = "cache_dir"
    p[h + "/Library/Logs"] = "logs_dir"
    p[h + "/Library/Logs/DiagnosticReports"] = "crash_reports"
    p[h + "/Library/Application Support"] = "structural_soft"
    p[h + "/Library/Application Support/MobileSync"] = "iphone_backup"
    p[h + "/Library/Containers"] = "structural_soft"
    p[h + "/Library/Group Containers"] = "structural_soft"
    p[h + "/Library/Preferences"] = "structural_soft"
    p[h + "/Library/LaunchAgents"] = "structural_soft"
    p[h + "/Library/Application Scripts"] = "structural_soft"
    p[h + "/Library/Saved Application State"] = "saved_state"
    p[h + "/Library/HTTPStorages"] = "http_storage"
    p[h + "/Library/WebKit"] = "webkit_data"
    p[h + "/Library/Cookies"] = "cookies_data"
    p[h + "/Library/Keychains"] = "credentials"
    p[h + "/Library/Mail"] = "apple_app_data"
    p[h + "/Library/Messages"] = "apple_app_data"
    p[h + "/Library/Mobile Documents"] = "icloud_data"
    p[h + "/Library/CloudStorage"] = "icloud_data"
    p[h + "/Library/Safari"] = "browser_data"
    p[h + "/Library/Developer"] = "structural_soft"
    p[h + "/Library/Developer/Xcode"] = "structural_soft"
    p[h + "/Library/Developer/Xcode/DerivedData"] = "xcode_derived_data"
    p[h + "/Library/Developer/Xcode/iOS DeviceSupport"] = "structural_soft"
    p[h + "/Library/Developer/Xcode/Archives"] = "xcode_archives"
    p[h + "/Library/Developer/Xcode/UserData"] = "xcode_data"
    p[h + "/Library/Developer/CoreSimulator"] = "structural_soft"
    p[h + "/Library/Developer/CoreSimulator/Devices"] = "structural_soft"
    p[h + "/Library/Developer/CoreSimulator/Caches"] = "cache_generic"
    p[h + "/Library/Developer/CoreSimulator/Temp"] = "tmp_old"
    p[h + "/Library/Android"] = "dev_tool_dir"
    p[h + "/Library/Android/sdk"] = "android_sdk"
    p[h + "/Library/Android/sdk/system-images"] = "android_sdk"
    return p


PATH_RULES = _build_path_rules()

# Not path-specific: dirname based rules
BUILD_OUTPUT_NAMES = {
    "dist", "build", "target", "out", "coverage", ".output", "storybook-static",
    "public/build",
}
BUILD_CACHE_NAMES = {
    ".next", ".nuxt", ".output", ".turbo", ".parcel-cache", ".svelte-kit",
    ".angular", ".astro", ".vercel", ".wrangler", ".expo", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".eslintcache", "__pycache__", ".cache-loader",
    ".docusaurus", ".vuepress", ".serverless", "coverage-cache",
}
CACHE_DIR_NAMES = {
    "Cache", "Caches", "cache", "caches", "Code Cache", "GPUCache", "DawnCache",
    "DawnGraphiteCache", "DawnWebGPUCache", "GrShaderCache", "ShaderCache",
    "GraphiteDawnCache", "component_crx_cache", "extensions_crx_cache",
    "Crashpad", "BrowserMetrics", "WasmTtsEngine", "CacheStorage",
    "OptimizationHints", "Safe Browsing", "Subresource Filter", "AutofillStates",
    "CertificateRevocation", "PKIMetadata", "FirstPartySetsPreloaded",
    "OnDeviceHeadSuggestModel", "Trust Tokens", "SSLErrorAssistant",
    "TpcdMetadata", "OpenCookieDatabase", "MEIPreload", "CookieReadinessList",
    "hyphen-data", "ZxcvbnData", "FileTypePolicies", "OriginTrials",
    "PrivacySandboxAttestationsPreloaded", "MaskedDomainList",
    "ScreenAI", "OptimizationGuideModelDownloading", "ProbabilisticRevealTokenRegistry",
    "CommerceHeuristics", "AmountExtractionHeuristicRegexes", "CaptchaProviders",
    "SafetyTips", "AutofillRegexes",
}


def _valid_app_key(k):
    return len(k) >= 4 and k not in ("app", "apps", "mac", "desktop", "client", "data", "local", "group", "com", "org", "net", "io", "ai")


def match_app_by_name(name):
    """Return (bundle_id, matched_key) for an application name / bundle id."""
    if not APP_INDEX["installed"]:
        return None
    low = name.strip().lower()
    if low in APP_INDEX["ids"]:
        return low, low
    low = low.replace(".savedstate", "").replace(".plist", "").replace(".binarycookies", "")
    if low in APP_INDEX["ids"]:
        return low, low
    # normalize: letters+digits only
    norm = "".join(ch for ch in low if ch.isalnum())
    if not norm:
        return None
    keys = APP_INDEX["keys"]
    if norm in keys:
        return keys[norm], norm
    best = None
    for key, bid in keys.items():
        if not _valid_app_key(key) or len(key) < 6:
            continue
        if len(norm) >= 6 and (norm.startswith(key) or key.startswith(norm)):
            score = abs(len(norm) - len(key))
            if best is None or score < best[0]:
                best = (score, bid, key)
    if best:
        return best[1], best[2]
    # bundle-id prefix: io.esphome.builder.desktop -> io.esphome.builder
    for bid in APP_INDEX["ids"]:
        if low.startswith(bid + ".") or bid.startswith(low + "."):
            return bid, bid
    return None


def _caches_child(name, st, now):
    low = name.lower()
    norm = "".join(ch for ch in low if ch.isalnum())
    if name == "Homebrew":
        return "cache_homebrew"
    if name in ("ms-playwright", "ms-playwright-mcp"):
        return "cache_playwright"
    if low in ("pip", "pypoetry", "node-gyp", "node", "yarn", "pnpm", "pnpm-store", "deno", "electron", "electron-builder", "typescript", "tsx", "esbuild", "babel", "jest", "playwright", "playwright-download"):
        if low == "pip":
            return "cache_pip"
        return "cache_generic"
    if low in ("uv", "uv-cache"):
        return "cache_uv"
    if "updater" in low or "shipit" in low or name.endswith(".ShipIt"):
        return "cache_updater"
    if low == "google" or "chrome" in low or "comet" in low or "vivaldi" in low or "brave" in low or "firefox" in low or "arc" in low.split(".") or "safari" in low:
        return "browser_cache"
    if low.startswith("com.apple.") or low in ("geoservices", "cloudkit", "icloud"):
        return "cache_system_user"
    if low == "codex" or low.startswith("com.google.antigravity"):
        return "cache_app"
    m = match_app_by_name(name)
    if m:
        return "cache_app"
    # orphan reverse-DNS cache
    if "." in low and low.split(".")[0] in ("com", "org", "io", "ai", "net", "app", "dev", "me", "co", "fr") and not low.startswith("com.apple."):
        return "residue_cache"
    return "cache_generic"


def _appsupport_child(name, st, now):
    low = name.lower()
    if low == "mobilesync":
        return "iphone_backup"
    if low in ("google",):
        return "browser_data"
    if low in ("comet", "vivaldi", "brave", "firefox", "opera", "arc", "zen"):
        return "orphan_browser_profile"
    if name == "BrowserDataSyncBackups":
        return "browser_backup"
    if name == "Codex":
        return "agent_browser_data"
    if name == "Codex Web GPT":
        return "agent_data"
    if low in ("code", "code - insiders", "cursor", "zed", "windsurf"):
        return "config_app"
    m = match_app_by_name(name)
    if m:
        return "app_data"
    if low.startswith("com.apple."):
        return "apple_app_data"
    # Unknown named folder: likely an app/tool's data, maybe an orphan.
    if st is not None:
        age = age_days(st.st_mtime, now)
        if age is not None and age > 120:
            return "residue_appdata"
    return "app_support_generic"


def _containers_child(name, st, now):
    low = name.lower()
    if low == "com.docker.docker":
        return "docker_data"
    if low.startswith("com.apple.") or low.startswith("group.com.apple."):
        return "apple_app_data"
    m = match_app_by_name(name)
    if m:
        return "app_data"
    if st is not None and (age_days(st.st_mtime, now) or 0) > 60:
        return "residue_container"
    return "container_data"


def _tmp_ctx(st, now):
    age = age_days(st.st_mtime, now) if st else None
    if age is None or age > 7:
        return ctx_of("tmp_old")
    if age > 1:
        return ctx_of("tmp_mid")
    return ctx_of("tmp_recent")


def _win_child_ctx(path, name, parent, st, now, pctx):
    """Windows-specific child classification (AppData, Temp, startup, profiles)."""
    low = name.lower()
    if parent in (HOME + "/AppData/Local/Temp", ROOT + "Windows/Temp"):
        return _tmp_ctx(st, now)
    if parent in (HOME + "/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup",
                  ROOT + "ProgramData/Microsoft/Windows/Start Menu/Programs/StartUp"):
        return ctx_of("win_startup")
    if parent == HOME + "/AppData/Local":
        if low == "temp":
            return None  # children are classified by age
        if low in ("programs", "packages", "microsoft", "google", "mozilla", "bravesoftware",
                   "docker", "nvidia corporation", "apple computer", "intel", "connecteddevicesplatform"):
            return None
        if low == "crashdumps":
            return ctx_of("cache_generic")
        m = match_app_by_name(name)
        age = age_days(st.st_mtime, now) if st else None
        if age is not None and age > 180:
            return ctx_of("residue_appdata")
        if m:
            return ctx_of("app_data")
        return ctx_of("app_support_generic")
    if parent == HOME + "/AppData/Roaming":
        if low == "microsoft":
            return None
        if low == "npm-cache":
            return ctx_of("cache_npm")
        m = match_app_by_name(name)
        age = age_days(st.st_mtime, now) if st else None
        if age is not None and age > 180:
            return ctx_of("residue_appdata")
        if m:
            return ctx_of("app_data")
        return ctx_of("app_support_generic")
    if parent == HOME + "/AppData/Local/Packages":
        return ctx_of("win_packages")
    if parent == HOME + "/AppData/Local/Google":
        if low == "chrome":
            return None
        if low == "update":
            return ctx_of("cache_updater")
        return ctx_of("cache_generic")
    if parent == HOME + "/AppData/Local/Programs":
        return ctx_of("app")
    if parent in (ROOT + "Program Files", ROOT + "Program Files (x86)"):
        return ctx_of("app")
    return None


def _exact_ctx(path, name, parent, st, now):
    key = PATH_RULES.get(path)
    if key:
        return ctx_of(key)
    if not parent:
        return None
    if IS_WIN:
        if parent == HOME + "/AppData/Local/Temp" or parent == ROOT + "Windows/Temp":
            return _tmp_ctx(st, now)
        if parent == ROOT + "Users":
            return ctx_of("home_root")
        if parent == HOME:
            if name.lower().startswith("onedrive"):
                return ctx_of("icloud_data")
            if name.startswith("."):
                return ctx_of("config_app")
            if path not in PATH_RULES and name.lower() in ("ntuser.dat", "ntuser.ini"):
                return ctx_of("credentials")
            return None
        return None
    # /Users/<user>
    if parent == "/Users":
        return ctx_of("home_root")
    if parent == "/private/var":
        return ctx_of("system_var")
    if parent == "/private":
        return None
    if parent == "/System/Library/AssetsV2":
        return ctx_of("system_sealed")
    if parent == "/usr":
        return ctx_of("system_sealed")
    if parent == "/opt/homebrew/var":
        return ctx_of("structural_soft")
    if parent == "/opt/homebrew/var/homebrew":
        return ctx_of("structural_soft")
    if parent == "/opt/homebrew/var/homebrew/tmp":
        return ctx_of("brew_tmp")
    if parent == "/opt/homebrew/Cellar" or parent == "/opt/homebrew/Caskroom":
        return ctx_of("homebrew_cellar")
    if parent == "/Library":
        return ctx_of("system_config")
    if parent == "/Library/Application Support":
        return ctx_of("structural_soft")
    if parent == "/Library/Developer":
        return ctx_of("toolchain")
    if parent == "/Library/Caches":
        return ctx_of("cache_generic")
    if parent == "/Library/Logs" or parent == "/private/var/log":
        return ctx_of("log_file")
    if parent == "/private/var/tmp" or parent == "/private/tmp":
        age = age_days(st.st_mtime, now) if st else None
        if age is None or age > 7:
            return ctx_of("tmp_old")
        if age > 1:
            return ctx_of("tmp_mid")
        return ctx_of("tmp_recent")
    if parent == "/Applications":
        if name.endswith(".app"):
            return None  # handled with app index in resolve_dir
        return ctx_of("library_data")
    if parent == "/Applications/Utilities":
        if name.endswith(".app"):
            return None
        return ctx_of("library_data")
    if parent == "/System/Applications" or parent == "/System/Applications/Utilities":
        return ctx_of("app_system")
    if parent == "/Users/Shared":
        return ctx_of("unknown_protected")
    # Home children
    if parent == HOME:
        if path in PATH_RULES:
            return None
        if name == ".cache":
            return ctx_of("structural_soft")
        if name.startswith("."):
            # dotfile/dir in home
            if name in (".zshrc", ".zprofile", ".profile", ".bashrc", ".gitconfig", ".viminfo", ".zsh_history", ".bash_history", ".CFUserTextEncoding"):
                return ctx_of("config_app")
            if name.endswith(".json") or name.endswith(".plist"):
                return ctx_of("config_app")
            return None  # classified in resolve_dir (dotdir_data)
        return None
    if parent == h_path(".cache"):
        low = name.lower()
        if any(k in low for k in ("huggingface", "torch", "lm-studio", "whisper", "modelscope", "ollama")):
            return ctx_of("ai_model_cache")
        if low in ("uv", "pip", "pypoetry"):
            return ctx_of("cache_uv" if low == "uv" else "cache_pip")
        if low in ("mole", "codex-runtimes", "chrome-devtools-mcp"):
            return ctx_of("cache_generic")
        if "playwright" in low:
            return ctx_of("cache_playwright")
        return ctx_of("cache_generic")
    if parent == h_path(".npm"):
        return ctx_of("cache_npm")
    if parent == h_path(".gradle"):
        return None
    if parent == h_path(".m2"):
        return ctx_of("cache_maven")
    if parent == h_path(".android"):
        return ctx_of("agent_data")
    if parent == h_path(".bun/install"):
        return ctx_of("cache_bun")
    if parent == h_path(".local/share"):
        return ctx_of("agent_data")
    if parent == h_path(".local/bin"):
        return ctx_of("dev_bin")
    if parent == h_path(".config"):
        if name == "gcloud":
            return ctx_of("credentials")
        if name == "freebuff-desktop":
            return ctx_of("structural_locked")
        return ctx_of("config_app")
    if parent == h_path(".codex"):
        low = name.lower()
        if low in ("auth.json", "config.toml", "config.json"):
            return ctx_of("credentials_file")
        if low.endswith(".sqlite") or ".sqlite-" in low:
            return ctx_of("agent_history_db")
        if low == "cache":
            return ctx_of("cache_agent")
        if low in ("logs", "log"):
            return ctx_of("logs_dir")
        return ctx_of("agent_data")
    if parent == h_path(".hermes/tools"):
        return ctx_of("agent_tool")  # refined in enrichment (old versions)
    if parent == h_path(".hermes"):
        return ctx_of("agent_data")
    if parent == h_path(".hermes/cache"):
        return ctx_of("cache_agent")
    if parent == h_path(".codex-chatgpt-web/versions"):
        return ctx_of("agent_runtime")
    if parent == h_path(".config/freebuff-desktop") or parent.startswith(h_path(".config/freebuff-desktop/")):
        return ctx_of("structural_locked")
    if parent == h_path("Documents/Codex"):
        return ctx_of("documents")
    if parent == h_path("Library"):
        return _library_child_ctx(path, name, st, now)
    if parent == CACHES:
        return ctx_of(_caches_child(name, st, now))
    if parent == APPSUPPORT:
        return ctx_of(_appsupport_child(name, st, now))
    if parent == CONTAINERS:
        return ctx_of(_containers_child(name, st, now))
    if parent == GROUPCONTAINERS:
        low = name.lower()
        if low.startswith("group.com.apple."):
            return ctx_of("apple_app_data")
        m = match_app_by_name(name.split(".")[-1] if low.startswith("group.") else name)
        if m or match_app_by_name(name):
            return ctx_of("app_data")
        return ctx_of("residue_container")
    if parent == h_path("Library/Preferences"):
        return ctx_of("prefs")
    if parent == h_path("Library/LaunchAgents"):
        return ctx_of("launch_agent")
    if parent == h_path("Library/Application Scripts"):
        return ctx_of("app_script")
    if parent == h_path("Library/HTTPStorages"):
        return ctx_of("http_storage")
    if parent == h_path("Library/WebKit"):
        return ctx_of("webkit_data")
    if parent == h_path("Library/Saved Application State"):
        return ctx_of("saved_state")
    if parent == h_path("Library/Developer/Xcode/iOS DeviceSupport"):
        return ctx_of("xcode_device_support")
    if parent == h_path("Library/Developer/CoreSimulator/Devices"):
        return ctx_of("sim_device")
    if parent == h_path("Library/Developer/CoreSimulator/Devices") or parent.startswith(h_path("Library/Developer/CoreSimulator/Devices")):
        return ctx_of("sim_device")
    if parent == h_path("Library/Developer/Xcode/DerivedData"):
        return ctx_of("xcode_derived_data")
    if parent == h_path("Library/Developer/Xcode"):
        return ctx_of("xcode_data")
    if parent == h_path("Library/Developer/CoreSimulator"):
        return ctx_of("xcode_data")
    if parent == h_path("Library/Android"):
        return ctx_of("android_sdk")
    if parent == h_path("Library/Android/sdk"):
        return ctx_of("android_sdk")
    if parent == h_path("Library/Logs"):
        return ctx_of("log_file")
    if parent == h_path("Library/Mobile Documents") or parent.startswith(h_path("Library/Mobile Documents/")):
        return ctx_of("icloud_data")
    if parent == h_path("Library/Mail") or parent.startswith(h_path("Library/Mail/")):
        return ctx_of("apple_app_data")
    if parent == h_path("Library/Messages") or parent.startswith(h_path("Library/Messages/")):
        return ctx_of("apple_app_data")
    if parent == h_path("Library/Keychains"):
        return ctx_of("credentials")
    if parent == h_path("Library/Safari"):
        return ctx_of("browser_data")
    if parent == h_path("Library/CloudStorage"):
        return ctx_of("icloud_data")
    if parent == "/Library/Developer/CoreSimulator":
        return ctx_of("system_var")
    if parent == "/Library/Developer/CommandLineTools":
        return ctx_of("xcode_clt")
    if parent == "/Library/Printers":
        return ctx_of("printer_drivers")
    return None


def h_path(rel):
    return HOME + "/" + rel


def _library_child_ctx(path, name, st, now):
    if name in ("Caches", "Logs", "Application Support", "Containers", "Group Containers",
                "Preferences", "LaunchAgents", "Application Scripts", "Saved Application State",
                "HTTPStorages", "WebKit", "Cookies", "Keychains", "Mail", "Messages",
                "Mobile Documents", "CloudStorage", "Safari", "Developer", "Android", "CloudStorage"):
        return ctx_of(PATH_RULES.get(path, "library_data"))
    if name.startswith("com.apple.") or name in (
        "Accounts", "Assistant", "Biome", "Calendars", "CallServices", "IdentityServices",
        "IntelligencePlatform", "Metadata", "Shortcuts", "StatusKit", "Suggestions",
        "Trial", "Updates", "VoiceTrigger", "Weather", "com.apple.iTunesCloud", "Group Containers",
    ):
        return ctx_of("apple_app_data")
    if name == "Fonts":
        return ctx_of("library_data")
    if name in ("Scripts", "Services", "QuickLook", "Input Methods", "Screen Savers",
                "PreferencePanes", "Spotlight", "iTunes", "Accessibility", "Passes"):
        return ctx_of("library_data")
    return ctx_of("library_data")


def resolve_dir(path, name, pctx, markers, st, now, in_home=True):
    """Classify a directory. Returns ctx tuple (category, rank, protect, rule, locked)."""
    parent = parent_path(path) or ROOT
    c = _exact_ctx(path, name, parent, st, now)
    if c is not None:
        return c
    if pctx[4]:
        return pctx
    parent_rule = pctx[3]
    if IS_WIN:
        wc = _win_child_ctx(path, name, parent, st, now, pctx)
        if wc is not None:
            return wc
        if name == "node_modules":
            return ctx_of("node_modules")
        if name == ".git":
            return ctx_of("git_history")
        if name == "__pycache__":
            return ctx_of("pycache")
        if name in (".venv", "venv") or (name in ("virtualenv", "env") and "pyvenv" in markers):
            return ctx_of("python_venv")
        if name in CACHE_DIR_NAMES and parent_rule in (
                "app_data", "app_support_generic", "browser_data", "browser_data_test",
                "agent_browser_data", "agent_data", "win_packages", "residue_appdata"):
            return ctx_of("app_cache_dir")
        if parent_rule in ("app_data", "app_support_generic", "browser_data", "browser_data_test",
                           "win_packages", "apple_app_data", "container_data"):
            return pctx
        if parent_rule in ("project", "project_idle", "project_active"):
            if name in BUILD_OUTPUT_NAMES:
                return ctx_of("build_output")
            if name in BUILD_CACHE_NAMES or name in (".gradle", ".dart_tool", ".pub-cache", "Pods", ".terraform"):
                return ctx_of("build_cache")
        if pctx[0] in ("projets", "autres", "documents"):
            if "git" in markers or "pkg" in markers:
                if not under(path, HOME + "/AppData") and not under(path, ROOT + "Program Files") and not under(path, ROOT + "Windows"):
                    return ctx_of("project")
        if parent == HOME:
            age = age_days(st.st_mtime, now) if st else None
            if name.startswith("."):
                return ctx_of("dotdir_data")
            if age is not None and age < 45:
                return ctx_of("home_dir_active")
            return ctx_of("home_dir_old")
        return None
    # Application bundles
    if name.endswith(".app"):
        if parent in ("/System/Applications", "/System/Applications/Utilities", "/Applications/Utilities"):
            return ctx_of("app_system")
        if parent in ("/Applications", HOME + "/Applications"):
            return ctx_of("app")
    # Project containers: every direct child is a project root
    if parent in (h_path("Documents/GitHub"), h_path("dev"), h_path("Documents/GitHub/Site Web")):
        return ctx_of("project")
    # Specific subtrees
    if parent == h_path("Library/Developer/Xcode"):
        return ctx_of("xcode_data")
    if parent == h_path("Library/Developer/CoreSimulator"):
        return ctx_of("xcode_data")
    if parent.startswith(h_path("Library/Mobile Documents")):
        return ctx_of("icloud_data")
    if parent.startswith(h_path("Library/Mail")) or parent.startswith(h_path("Library/Messages")):
        return ctx_of("apple_app_data")
    if parent.startswith("/Library/Developer"):
        return ctx_of("toolchain")
    if parent.startswith("/Library/Application Support"):
        return ctx_of("library_data")
    # Temp directories: age based
    if under(path, "/private/tmp") or under(path, "/private/var/tmp"):
        age = age_days(st.st_mtime, now) if st else None
        if age is None or age > 7:
            return ctx_of("tmp_old")
        if age > 1:
            return ctx_of("tmp_mid")
        return ctx_of("tmp_recent")
    if pctx[3] == "sim_device":
        return pctx
    # Special sub-paths inside Application Support
    if path == APPSUPPORT + "/Google/Chrome Profile Backups" or path.startswith(APPSUPPORT + "/Google/Chrome Profile Backups/"):
        return ctx_of("browser_backup")
    if path == APPSUPPORT + "/Google/GoogleUpdater" or path.startswith(APPSUPPORT + "/Google/GoogleUpdater/"):
        return ctx_of("cache_updater")
    if path == APPSUPPORT + "/Google/Chrome for Testing" or path.startswith(APPSUPPORT + "/Google/Chrome for Testing/"):
        return ctx_of("browser_data_test")
    if path == APPSUPPORT + "/Codex/Partitions" or path.startswith(APPSUPPORT + "/Codex/Partitions/"):
        return ctx_of("agent_browser_partitions")
    # Caches nested in app data / browser profiles
    if name in CACHE_DIR_NAMES:
        if parent_rule in ("agent_browser_data", "browser_data", "orphan_browser_profile", "browser_data_test",
                           "app_data", "app_support_generic", "container_data", "apple_app_data",
                           "agent_browser_partitions", "agent_data", "residue_appdata", "residue_container"):
            return ctx_of("app_cache_dir")
        if parent_rule in ("project", "project_idle", "project_active"):
            return ctx_of("build_cache")
    # Build artifacts inside a project root
    if parent_rule in ("project", "project_idle", "project_active"):
        if name in BUILD_OUTPUT_NAMES:
            return ctx_of("build_output")
        if name in BUILD_CACHE_NAMES or name in (".gradle", ".dart_tool", ".pub-cache", "Pods", ".terraform", ".serverless"):
            return ctx_of("build_cache")
    # Application Support / Containers: inherit app-data context by default
    if under(path, APPSUPPORT) or under(path, CONTAINERS) or under(path, GROUPCONTAINERS):
        return pctx
    # ~/Library/Caches descendants
    if under(path, CACHES):
        if parent_rule == "cache_dir":
            return ctx_of("cache_generic")
        return pctx
    if pctx[0] == "logs":
        return pctx
    # Dependency and artifact directories (take precedence over project detection)
    if name == "node_modules":
        return ctx_of("node_modules")
    if name == ".git":
        return ctx_of("git_history")
    if name == "__pycache__":
        return ctx_of("pycache")
    if name in (".venv", "venv") or (name in ("virtualenv", "env") and "pyvenv" in markers):
        return ctx_of("python_venv")
    # Project detection (source trees)
    if pctx[0] in ("projets", "autres", "documents"):
        if "git" in markers or (markers & {"pkg"}):
            if not under(path, h_path("Library")) and not under(path, "/private") and not under(path, "/opt") and not under(path, "/Applications"):
                return ctx_of("project")
    # home unknown dirs
    if parent == HOME:
        age = age_days(st.st_mtime, now) if st else None
        if name.startswith("."):
            return ctx_of("dotdir_data")
        if age is not None and age < 45:
            return ctx_of("home_dir_active")
        return ctx_of("home_dir_old")
    return None


FILE_LOCKED_RULES = {
    "node_modules", "node_modules_active", "python_venv", "python_venv_active",
    "build_cache", "build_output", "build_output_active", "pycache", "dsstore",
    "cache_dir", "cache_generic", "cache_app", "cache_updater", "cache_browser",
    "cache_system_user", "cache_homebrew", "cache_npm", "cache_npx", "cache_gradle",
    "cache_gradle_wrapper", "cache_maven", "cache_pip", "cache_uv", "cache_bun",
    "cache_agent", "cache_playwright", "cache_browser_automation", "app_cache_dir",
    "browser_cache", "http_storage", "webkit_data", "residue_cache", "docker_data",
    "docker_disk", "ios_runtime_asset", "tmp_old", "tmp_mid", "tmp_recent",
    "xcode_derived_data", "sim_device", "sim_device_unavailable", "logs_dir",
    "log_file", "crash_reports", "residue_appdata", "residue_container", "trash",
    "credentials", "credentials_file", "env_file", "old_tool_version", "agent_archive",
}


def resolve_file(path, name, pctx, st, now):
    """Return ctx for a regular file or symlink. ctx = (cat, rank, protect, rule, locked)."""
    if pctx[4]:
        return pctx
    base = pctx[3]
    if name.lower() == "docker.raw" and base == "docker_data":
        return ctx_of("docker_disk")
    if base in FILE_LOCKED_RULES or under(path, LIB) or under(path, "/System") or (IS_WIN and under(path, ROOT + "Windows")):
        return pctx
    ext = posixpath.splitext(name)[1].lower()
    low = name.lower()
    # Credentials — protected in hard-to-replace places (home, projects, documents)
    if (low in ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "auth.json", "credentials.json",
                "client_secrets.json", "client-secret.json", ".netrc", ".npmrc", ".pypirc",
                ".git-credentials", "service-account.json", "secrets.json", "secrets.yaml",
                "secrets.toml", ".htpasswd")
            or (low.startswith("id_") and not low.endswith(".pub") and "." not in low.split("id_")[-1] and "known" not in low and "lunidex" not in low)
            or (low.startswith("gen-lang-client-") and low.endswith(".json"))
            or ext in (".pem", ".key", ".p12", ".pfx", ".keychain", ".keychain-db", ".jks", ".keystore")
            or low in ("client_secret.json",)):
        return ctx_of("credentials_file")
    if (low == ".env" or (low.startswith(".env.") and low not in (".env.example", ".env.sample", ".env.template"))
            or (low.endswith(".env") and low not in (".env.example",))):
        if pctx[0] in ("projets", "dev", "agents_ia", "autres") or parent_in_home_config(path):
            return ctx_of("env_file")
    if low in (".ds_store", ".localized", "desktop.ini", "thumbs.db"):
        return ctx_of("dsstore")
    if base == "downloads" and ext in (".dmg", ".pkg", ".iso", ".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".exe", ".msi") and st is not None:
        age = age_days(st.st_mtime, now)
        if age is not None and age > 3:
            # scripts/installers older than 3 days: candidate for optional cleanup
            return ctx_of("old_installer")
    return pctx


def parent_in_home_config(path):
    return path.startswith(HOME + "/.config/") or path.startswith(HOME + "/.")


def markers_for(names):
    s = set()
    if ".git" in names:
        s.add("git")
    if "package.json" in names or "pyproject.toml" in names or "requirements.txt" in names or "Cargo.toml" in names or "go.mod" in names or "composer.json" in names or "Gemfile" in names:
        s.add("pkg")
    if "pyvenv.cfg" in names:
        s.add("pyvenv")
    return s


def visible_rule_keys():
    return sorted(RULES.keys())
