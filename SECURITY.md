# Sécurité

## Versions prises en charge

| Version | Mises à jour de sécurité |
|---|---|
| 1.0.x | Oui |

## Signaler une vulnérabilité

N'ouvrez pas d'issue publique pour une faille.

Utilisez le dépôt GitHub : onglet **Security** → **Report a vulnerability** (alertes privées). Décrivez l'impact, les étapes pour reproduire et la version concernée.

## Modèle de sécurité de l'application

- **Hors ligne** : Stockage ne contacte aucun serveur distant et n'envoie aucune donnée.
- **Lecture seule pendant l'audit** : le scan ne modifie ni ne supprime aucun fichier.
- **Aucune suppression automatique** : chaque suppression exige une simulation, une confirmation explicite par maintien du bouton, puis une re-vérification juste avant l'opération.
- **Double barrière** : les chemins supprimables doivent être dans le périmètre autorisé (`ALLOWED_ROOTS`) et hors liste de refus (`DENY_PREFIXES`, non modifiable depuis l'interface).
- **Serveur local** : écoute uniquement sur `127.0.0.1`, vérifie l'hôte, exige un jeton de session pour chaque POST et refuse les origines externes.
- **Corbeille** : macOS utilise la corbeille native (`/usr/bin/trash`) ; Windows utilise une corbeille applicative réversible dans `%LOCALAPPDATA%\Stockage\trash`.
- **Aucune exécution arbitraire** : seules les actions de nettoyage prédéfinies et le désinstalleur natif enregistré par Windows peuvent être lancés.
