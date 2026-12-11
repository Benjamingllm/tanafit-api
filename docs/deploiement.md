# Déploiement

Cette note décrit les environnements de l'API, le chemin d'une modification jusqu'à la production, et la configuration de Coolify sur le VPS.

## Les environnements

| Environnement | Où | Base de données | Rôle |
|---|---|---|---|
| local | poste de développement, `docker compose` | conteneur `db` | écrire et essayer le code |
| CI | GitHub Actions | PostgreSQL jetable | vérifier chaque pull request : `Lint`, `Tests`, `Image` |
| staging | VPS, Coolify | PostgreSQL staging, données fictives | valider une version ; brancher le front en développement |
| production | VPS, Coolify | PostgreSQL production, sauvegardée chaque jour | les vrais utilisateurs |

Le staging utilise la même image et les mêmes réglages que la production. Seules les données et quelques variables changent.

## Branches et promotion

- **`main`** est déployée sur le staging. Chaque fusion de pull request y part automatiquement.
- **`production`** est déployée en production. Elle n'avance que lors d'une promotion :

```powershell
git switch main
git pull
git push origin main:production
```

`production` est protégée contre la suppression et le force push : elle ne peut qu'avancer en avance rapide (fast-forward) sur `main`. La production reçoit donc exactement les commits validés en staging.

```mermaid
flowchart LR
    A["branche feat/…"] -->|pull request| B{"CI : Lint, Tests, Image"}
    B -->|vert, squash| C["main"]
    C -->|déploiement auto| D["staging"]
    D -->|validé| E["git push origin main:production"]
    E -->|déploiement auto| F["production"]
```

## Ce que fait un déploiement

1. Coolify reçoit le webhook de GitHub et construit l'image avec le `Dockerfile`. Il prend la dernière cible, `prod` : le code est copié et les fichiers statiques sont collectés.
2. Il démarre un nouveau conteneur, qui applique les migrations puis lance gunicorn.
3. Il appelle `http://localhost:8000/api/health/` dans le conteneur, avec `curl`, installé dans l'image pour ça.
4. Si la route répond `200`, le trafic passe au nouveau conteneur et l'ancien est arrêté. Sinon, le nouveau est arrêté et l'ancien continue de servir.

Coolify ne regarde pas la CI : il déploie dès que la branche bouge. La CI a déjà validé la pull request avant la fusion.

## Configuration de Coolify

Un projet `tanafit` avec deux environnements, `staging` et `production`. Dans chacun :

**Base de données**

- PostgreSQL, image `postgres:18-alpine` (même version majeure qu'en local et en CI), base initiale `tanafit` ;
- stockage persistant monté sur `/var/lib/postgresql` : depuis la version 18, l'image range ses données dans `/var/lib/postgresql/18/docker`. Avec l'ancien chemin `/var/lib/postgresql/data`, les données seraient hors du volume et perdues au redémarrage. Coolify met déjà le bon chemin, mais il se vérifie dans la section *Persistent storage* de la base ;
- mot de passe en lettres et chiffres seulement, sinon `DATABASE_URL` est mal découpée ;
- pas de port public ; l'application utilise l'URL **interne** donnée par Coolify ;
- en production : sauvegardes quotidiennes (section *Backups* de la base : planification `0 3 * * *`, conservation d'environ 14 sauvegardes), de préférence envoyées vers un stockage S3 hors du VPS (Backblaze B2, Scaleway, Cloudflare R2, OVH…), déclaré dans *Storages* de Coolify. Sans S3, les sauvegardes restent sur le disque du VPS : elles protègent d'une erreur, pas d'une panne du serveur.

**Application**

- source : le dépôt GitHub, par la GitHub App de Coolify ; branche `main` en staging, `production` en production ;
- build pack : Dockerfile ; port exposé : `8000` ;
- domaine avec `https://`, pour que Coolify obtienne le certificat Let's Encrypt ;
- déploiement automatique activé ;
- contrôle de santé : `GET http://localhost:8000/api/health/`, code attendu `200`.

**Variables**

| Variable | staging | production |
|---|---|---|
| `ENVIRONMENT` | `staging` | `production` |
| `SECRET_KEY` | clé propre au staging | autre clé, propre à la production |
| `DEBUG` | `False` | `False` |
| `HTTPS` | `True` | `True` |
| `HSTS_SECONDS` | `3600` | `3600`, puis `31536000` une fois HTTPS validé |
| `ALLOWED_HOSTS` | `api-staging.<domaine>,localhost` | `api.<domaine>,localhost` |
| `DATABASE_URL` | URL interne de la base staging | URL interne de la base production |
| `CORS_ALLOWED_ORIGINS` | front staging, `http://localhost:5173` | front production ; absente tant qu'il n'y a pas de front |
| `WEB_CONCURRENCY` | `2` | `3` |

- Dans Coolify, chaque variable est réglée sur *Runtime : available in the container* et *Build time : not available during build*. Les variables affichées sous « Production » sont celles des déploiements normaux de l'application, quel que soit son environnement ; celles sous « Preview deployments » ne servent qu'aux déploiements de prévisualisation, non utilisés.
- `CORS_ALLOWED_ORIGINS` absente ou vide donne une liste vide : aucune origine n'est autorisée, ce qui convient tant qu'aucun front n'appelle l'API.
- `localhost` est nécessaire dans `ALLOWED_HOSTS` : le contrôle de santé appelle le conteneur sous ce nom. Sans lui, Django répond `400` et chaque déploiement est annulé.
- Ces variables servent à l'exécution. L'image se construit sans elles : `collectstatic` utilise des valeurs factices.
- `WEB_CONCURRENCY` est lu par gunicorn : c'est le nombre de processus. Sans lui, il n'y en a qu'un.
- Une clé secrète se génère avec `uv run python -c "import secrets; print(secrets.token_urlsafe(50))"`.

**Après le premier déploiement**

Dans le terminal de l'application, sur Coolify :

```bash
python manage.py createsuperuser
python manage.py check --deploy
```

L'en-tête de l'admin affiche le nom de l'environnement (`Tanafit · staging`), pour ne pas confondre les deux. Le mot de passe du superuser est fort, propre à l'environnement, et enregistré dans un gestionnaire de mots de passe **avant** d'être saisi. S'il est perdu : `python manage.py changepassword <e-mail>`.

Ensuite, tester la persistance : redémarrer la base dans Coolify, puis vérifier que le compte existe toujours.

## Vérifications

```powershell
curl.exe -i https://api-staging.<domaine>/api/health/   # 200 et Strict-Transport-Security
curl.exe -i http://api-staging.<domaine>/api/workouts/  # redirection vers https://
curl.exe -i https://api-staging.<domaine>/api/workouts/ # 401 sans jeton
```

La redirection de HTTP vers HTTPS est un `302` renvoyé par Traefik, avant Django.

## Dépannage

| Symptôme | Cause | Correction |
|---|---|---|
| Page « 503 Service Unavailable » de Coolify | aucune application saine derrière le domaine : déploiement en cours, conteneur arrêté ou contrôle de santé en échec | lire la fin des logs du déploiement et du conteneur |
| `Engine not recognized from url`, suivi d'erreurs `fields.E120` (« CharFields must define a 'max_length' ») | `DATABASE_URL` invalide (par exemple le texte d'exemple laissé tel quel) : Django se rabat sur un moteur factice, qui exige `max_length` | coller l'URL interne de la base, puis redéployer ; les modèles n'y sont pour rien, PostgreSQL accepte un `CharField` sans `max_length` |
| Déploiement annulé, contrôle de santé « unhealthy » | `curl` absent de l'image, `localhost` absent d'`ALLOWED_HOSTS`, ou mauvais port | vérifier le `Dockerfile`, les variables et le port `8000` |
| `Bad Request (400)` dans le navigateur | domaine absent d'`ALLOWED_HOSTS` | l'ajouter, sans `https://` |
| Erreur CORS dans la console du front | origine absente de `CORS_ALLOWED_ORIGINS` | ajouter l'origine exacte, avec le schéma et sans `/` final |

## Règles

- **Rien ne va en production sans être passé par le staging.**
- **Pas de données de production dans le staging.**
- **Des migrations compatibles avec l'ancien code** : le nouveau conteneur migre la base pendant que l'ancien répond encore. Renommer ou supprimer une colonne se fait en deux déploiements : d'abord ajouter la nouvelle colonne et faire écrire le code dans les deux, ensuite supprimer l'ancienne.
- **Une `SECRET_KEY` par environnement** : un jeton du staging ne doit pas être accepté en production.
- **Tester les sauvegardes** : de temps en temps, restaurer la dernière dans une base jetable.

## Revenir en arrière

- **En urgence** : l'onglet Rollback de Coolify relance l'image du déploiement précédent. Il ne défait pas les migrations.
- **Ensuite** : une pull request qui annule (`git revert`) ou corrige, le staging, puis une nouvelle promotion. La branche `production` ne recule jamais.

## Passer HSTS à 1 an

Une fois HTTPS validé en production depuis une à deux semaines, mettre `HSTS_SECONDS=31536000` dans les variables de la production et redéployer. Les navigateurs refuseront alors le HTTP sur ce domaine pendant un an : il n'y a pas de retour arrière rapide.
