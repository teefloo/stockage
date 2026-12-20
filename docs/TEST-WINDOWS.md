# Test manuel Windows — Stockage 1.0.0

Procédure à suivre sur un vrai PC Windows 10 ou 11 (64 bits), hors ligne si possible.
Durée : environ 15 minutes. Aucune donnée ne doit quitter la machine.

Résultat attendu à chaque étape : cocher la case si le comportement est conforme.

## 0. Préparer

- [ ] Sur la page Releases, télécharger `Stockage-Setup-1.0.0.exe`.
- [ ] Noter la version de Windows (Paramètres → Système → À propos).
- [ ] Choisir **une application de test** à désinstaller (petite, inutile, non système). Ne pas choisir une application Microsoft ni un pilote.
- [ ] Créer le dossier `C:\Temp` s'il n'existe pas, puis le fichier témoin `C:\Temp\stockage-test.txt` (contenu libre). Il servira au test du panier.
- [ ] Ouvrir la Corbeille de Windows et compter les éléments (elle ne doit **pas** changer pendant le test).

## 1. Installer

- [ ] Double-cliquer sur `Stockage-Setup-1.0.0.exe`.
- [ ] SmartScreen peut s'afficher : cliquer sur **Informations supplémentaires**, puis **Exécuter quand même** (l'installateur n'est pas signé).
- [ ] L'installateur est en français. Cliquer sur **Suivant** jusqu'à l'installation. Aucune demande de droits administrateur ne doit apparaître.
- [ ] À la fin, la case **Lancer Stockage** est cochée. Terminer.
- [ ] **Attendu** : le navigateur par défaut s'ouvre sur Stockage. La barre latérale affiche « Audit local · hors ligne » et « Aucun index ».
- [ ] Vérifier dans le menu Démarrer : un raccourci **Stockage** existe. Si la case « Créer un raccourci sur le Bureau » était cochée, le raccourci est aussi sur le Bureau.
- [ ] Fermer le navigateur. Dans la barre latérale, cliquer sur **Quitter l'application**.
- [ ] **Attendu** : dans le Gestionnaire des tâches (onglet Détails), aucun processus `Stockage.exe` ne reste.
- [ ] Relancer Stockage par le raccourci du menu Démarrer. **Attendu** : l'application rouvre, sans l'installateur.

## 2. Lancer le scan

- [ ] Sur **Tableau de bord**, cliquer sur **Démarrer l'analyse**.
- [ ] **Attendu** : la pastille en bas de la barre latérale indique « Analyse en cours… », puis « Index prêt · N entrées » à la fin.
- [ ] Pendant et après le scan, aucun fichier n'est modifié ni supprimé.
- [ ] Attendre la fin complète. Relever la durée et le nombre d'entrées.

## 3. Désinstaller une application

- [ ] Dans le menu **Applications**, rechercher l'application de test (champ « Rechercher une application… »).
- [ ] Cliquer sur sa carte pour ouvrir son panneau.
- [ ] **Attendu** : le bouton **Désinstaller (désinstalleur natif)** est affiché (si l'application n'a pas de désinstalleur enregistré, le bouton s'appelle « Désinstaller l'application » et ajoute l'application au panier : passer à l'étape 5).
- [ ] Si l'application est « En cours d'exécution », la fermer, puis cliquer sur le bouton.
- [ ] Confirmer avec **Lancer le désinstalleur**.
- [ ] **Attendu** : le désinstalleur officiel de l'application s'ouvre. Suivre ses fenêtres jusqu'à la fin. Un message de Stockage indique « Désinstalleur natif exécuté. » et la liste se recharge.
- [ ] Dans le **Tableau de bord**, cliquer sur **Relancer une analyse complète** (ou attendre la fin de la mise à jour). **Attendu** : l'application de test n'apparaît plus dans **Applications**.
- [ ] Vérifier dans Windows (Paramètres → Applications) que l'application de test a bien disparu.
- [ ] Vérifier dans le **Journal** : une entrée « Désinstaller… » de type « Action contrôlée » est présente.

## 4. Panier et corbeille de l'application

- [ ] Dans l'**Explorateur**, rechercher `stockage-test.txt` (ou naviguer jusqu'à `C:\Temp`).
- [ ] Cliquer sur l'élément, puis sur **Ajouter au panier** (ou sur le bouton « + » de la ligne).
- [ ] **Attendu** : le compteur du **Panier** augmente de 1, et un message confirme l'ajout.
- [ ] Ouvrir le **Panier de nettoyage**. **Attendu** dans le **Récapitulatif** :
  - l'élément est listé dans « Éléments du panier » avec son niveau de couleur et son explication ;
  - l'estimation de l'espace récupérable est affichée, avec le niveau de risque ;
  - le bouton indique **Maintenir pour exécuter · …**.
- [ ] Maintenir le bouton enfoncé **2 secondes** (sans relâcher).
- [ ] **Attendu** : une barre de progression s'affiche, puis « Nettoyage terminé : 1 élément(s) déplacé(s) vers la corbeille. » et « **1** élément(s) déplacé(s) vers la corbeille. »
- [ ] Vérifier que `C:\Temp\stockage-test.txt` n'existe plus à son emplacement d'origine.
- [ ] Ouvrir `%LOCALAPPDATA%\Stockage\trash` dans l'Explorateur Windows. **Attendu** : un fichier `<identifiant>__stockage-test.txt` est présent.
- [ ] Ouvrir la Corbeille de Windows. **Attendu** : elle est **inchangée** (Stockage utilise sa propre corbeille, réversible, pas celle de l'Explorateur).
- [ ] Cliquer sur **Voir le journal & restaurer**.

## 5. Journal : restaurer, puis supprimer définitivement

- [ ] Dans le **Journal**, repérer l'entrée `stockage-test.txt` avec le badge bleu **Dans la corbeille**.
- [ ] Cliquer sur **Restaurer** sur cette ligne.
- [ ] **Attendu** : un message indique « 1 élément restauré à son emplacement d'origine », le badge passe à **Restauré**, et `C:\Temp\stockage-test.txt` est de nouveau présent avec le même contenu.
- [ ] Vérifier que `%LOCALAPPDATA%\Stockage\trash` ne contient plus ce fichier.
- [ ] Recommencer l'étape 4 (ajouter `stockage-test.txt` au panier, maintenir 2 secondes).
- [ ] Dans le **Journal**, cocher la case de la nouvelle entrée **Dans la corbeille**, puis cliquer sur **Supprimer définitivement la sélection…**.
- [ ] Dans la fenêtre de confirmation, saisir `SUPPRIMER`, puis confirmer.
- [ ] **Attendu** : le badge passe à **Supprimé définitivement**, le fichier n'est ni à son emplacement d'origine ni dans `%LOCALAPPDATA%\Stockage\trash`.

## 6. Vérifier le nettoyage et quitter

- [ ] Dans le **Panier**, cliquer sur **Vider le panier** s'il reste des éléments. **Attendu** : le panier est vide, aucun fichier n'est supprimé.
- [ ] Cliquer sur **Quitter l'application** dans la barre latérale.
- [ ] **Attendu** : le serveur s'arrête, `Stockage.exe` disparaît du Gestionnaire des tâches, et plus rien n'écoute sur le port local.
- [ ] Désinstaller Stockage (Paramètres → Applications → Stockage → Désinstaller). **Attendu** : pas de demande de droits administrateur, le dossier d'installation et les raccourcis sont supprimés. `%LOCALAPPDATA%\Stockage` peut rester (données et journal) : le noter.

## 7. Relevé en cas d'anomalie

Pour chaque case non cochée, noter :

| Élément | Réponse |
|---|---|
| Version de Windows et architecture | |
| Étape de la procédure | |
| Texte exact du message ou capture d'écran | |
| Le fichier concerné existe-t-il encore ? Où ? | |
| Contenu de `%LOCALAPPDATA%\Stockage` (noms des fichiers) | |

Ne pas joindre de chemin personnel ni de contenu de fichier sensible.
