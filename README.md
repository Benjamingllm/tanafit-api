# tanafit-api

Backend de **Tanafit**, une application de suivi de musculation. Cette API servira d'abord un front Vue, puis une application mobile Expo.

Ce qui est en place :

- comptes identifiés par leur e-mail : inscription, connexion par JWT, profil modifiable ;
- séances d'entraînement : création, lecture, modification et suppression, avec leurs séries dans l'ordre, et corbeille pour restaurer une séance supprimée ;
- catalogue des groupes musculaires et des exercices, en lecture seule ;
- historique d'un exercice : les séances où il a été fait, avec leurs séries ;
- modèles d'entraînement (templates), avec leurs exercices prévus dans l'ordre, et démarrage d'une séance depuis un template ;
- listes paginées ;
- déploiement prêt pour Coolify, avec un staging et une production.

## Stack

| Rôle | Outil |
|---|---|
| Langage | Python 3.13 |
| Framework | Django 5.2 LTS, Django REST Framework |
| Authentification | djangorestframework-simplejwt (JWT) |
| Base de données | PostgreSQL 18, pilote psycopg 3 |
| Environnement | Docker et Docker Compose |
| Production | gunicorn, whitenoise pour les fichiers statiques |
| Dépendances | uv (`pyproject.toml` et `uv.lock`) |
| Qualité | ruff (lint et formatage), pre-commit |
| Tests | pytest, pytest-django |
| Intégration continue | GitHub Actions |
| Hébergement | VPS avec Coolify : staging (branche `main`) et production (branche `production`) |

## Prérequis

- [Git](https://git-scm.com/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), avec le moteur WSL 2 sous Windows
- [uv](https://docs.astral.sh/uv/), pour gérer les dépendances et lancer ruff et pre-commit

Python n'a pas besoin d'être installé à part : l'application tourne dans Docker, et uv télécharge lui-même la bonne version pour les outils locaux.

## Installation

**1. Récupérer le projet**

```powershell
git clone <url-du-depot>
cd tanafit-api
```

**2. Créer le fichier de configuration**

```powershell
copy .env.example .env
```

Ouvrir `.env` et remplacer les deux valeurs factices :

- `SECRET_KEY` : générer une clé avec
  `uv run python -c "import secrets; print(secrets.token_urlsafe(50))"`
- le mot de passe de la base, à l'identique dans `POSTGRES_PASSWORD` et dans `DATABASE_URL`. Utiliser uniquement des lettres et des chiffres : les caractères spéciaux cassent l'URL de connexion.

Le fichier `.env` contient des secrets et n'est jamais commité.

**3. Lancer l'application**

```powershell
docker compose up -d --build
```

Docker construit l'image, démarre PostgreSQL, attend que la base soit prête, applique les migrations puis lance le serveur.

**4. Vérifier**

Ouvrir <http://localhost:8000/api/health/> : la réponse doit être `{"status": "ok"}`.

**5. Installer les outils de développement**

```powershell
uv sync
uv run python -m pre_commit install
```

À partir de là, ruff vérifie et met en forme le code à chaque `git commit`.

## API

Toutes les routes sont sous `/api/`. Sauf mention contraire, elles exigent un jeton d'accès dans l'en-tête :

```
Authorization: Bearer <jeton d'accès>
```

Sans jeton valide, l'API répond `401`.

### Listes paginées

Toutes les routes qui renvoient une liste la découpent en pages de 20 éléments :

```json
{
  "count": 42,
  "next": "http://localhost:8000/api/workouts/?page=2",
  "previous": null,
  "results": [...]
}
```

- `count` est le nombre total d'éléments, `results` ceux de la page ; `next` et `previous` donnent l'adresse de la page suivante et de la précédente, ou `null`.
- `?page=2` demande la deuxième page, `?page_size=50` change la taille des pages, dans la limite de 100.
- Chaque liste a un ordre fixe, indiqué dans sa description : un élément ne peut pas apparaître sur deux pages ni en sauter une.

### Santé

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/health/` | Répond `{"status": "ok"}`. Publique. |

### Comptes : `/api/auth/`

| Méthode | Route | Rôle |
|---|---|---|
| `POST` | `/api/auth/register/` | Crée un compte à partir de `email` et `password`. Publique. Renvoie le compte créé (`201`), sans jetons. |
| `POST` | `/api/auth/login/` | Échange `email` et `password` contre un jeton d'accès (`access`) et un jeton de rafraîchissement (`refresh`). Publique. |
| `POST` | `/api/auth/refresh/` | Échange un `refresh` contre une nouvelle paire de jetons. Publique. |
| `GET` | `/api/auth/me/` | Renvoie le compte connecté : `id`, `email`, `first_name`, `last_name`, `indice_charge`. |
| `PATCH` | `/api/auth/me/` | Modifie `first_name`, `last_name` et `indice_charge`. Renvoie le compte à jour. |

- `indice_charge` vaut `RIR` (répétitions en réserve, par défaut) ou `RPE` (effort perçu) ; toute autre valeur répond `400`. `id` et `email` ne se modifient pas : s'ils sont envoyés, ils sont ignorés.
- Le jeton d'accès dure 15 minutes, le jeton de rafraîchissement 30 jours. Chaque rafraîchissement renvoie un nouveau `refresh`, que le client doit conserver à la place de l'ancien.
- L'e-mail ne tient pas compte de la casse : `Alice@Example.com` et `alice@example.com` désignent le même compte.
- L'inscription refuse un e-mail déjà pris et un mot de passe trop faible selon les règles de Django : moins de 8 caractères, mot de passe courant, ou uniquement des chiffres.

### Séances : `/api/workouts/`

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/workouts/` | Liste les séances du compte connecté, la plus récente en premier, avec leurs séries. Paginée. |
| `POST` | `/api/workouts/` | Crée une séance et ses séries. |
| `GET` | `/api/workouts/<id>/` | Renvoie une séance. |
| `PATCH` | `/api/workouts/<id>/` | Modifie une séance et, si `sets` est envoyé, ses séries. |
| `DELETE` | `/api/workouts/<id>/` | Supprime une séance (`204`) : elle passe dans la corbeille. |
| `GET` | `/api/workouts/deleted/` | Liste la corbeille : les séances supprimées du compte connecté, la plus récente en premier. Paginée. |
| `POST` | `/api/workouts/<id>/restore/` | Restaure une séance de la corbeille et la renvoie (`200`). |

Un compte ne voit et ne modifie que ses propres séances : la séance d'un autre compte répond `404`. `PUT` n'est pas accepté, les modifications passent par `PATCH`.

Exemple de création :

```json
{
  "name": "Push",
  "date": "2026-12-04T18:30:00Z",
  "sets": [
    {"exercise": 1, "reps": 10, "weight": 40.0, "charge_index": 2, "is_warmup": true},
    {"exercise": 1, "reps": 8, "weight": 60.0, "charge_index": 1, "is_warmup": false}
  ]
}
```

- `template` (l'`id` d'un modèle d'entraînement) est facultatif.
- `name` fait au plus 100 caractères ; au-delà, l'API répond `400`.
- Pour chaque nouvelle série, les clés `exercise`, `reps`, `weight` et `charge_index` sont obligatoires. `reps`, `weight` et `charge_index` peuvent valoir `null` : la série est alors vide, prévue mais pas encore faite. En lecture, chaque série porte aussi `exercise_name`.
- Les séries gardent l'ordre de la liste envoyée : la première reçoit `position` 0, la suivante 1, et ainsi de suite. Elles sont renvoyées dans cet ordre.
- Les champs `activate`, `position`, `previous_reps`, `previous_weight` et `previous_charge_index` sont en lecture seule. Les trois derniers ne sont remplis que pour une séance démarrée depuis un template (voir plus bas).

Modification des séries avec `PATCH` : la liste `sets` envoyée remplace celle de la séance.

- une série avec un `id` est mise à jour ; cet `id` doit appartenir à la séance ;
- une série sans `id` est créée ;
- une série existante absente de la liste est supprimée ;
- sans clé `sets`, les séries ne sont pas touchées ;
- l'ordre de la nouvelle liste devient celui des séries : pour réordonner, il suffit d'envoyer les `id` dans le nouvel ordre.

La suppression est douce : la séance est désactivée et disparaît des réponses, mais reste en base, dans la corbeille. La corbeille ne garde que les trois dernières séances supprimées de chaque compte (`MAX_INACTIVE_WORKOUTS` dans `config/settings.py`) : au-delà, les plus anciennes sont effacées pour de bon.

- `GET /api/workouts/deleted/` liste la corbeille, avec le même format que la liste des séances.
- `POST /api/workouts/<id>/restore/` remet la séance parmi les séances actives, avec ses séries. Une séance qui n'est pas dans la corbeille du compte connecté (séance active, séance d'un autre compte, séance effacée) répond `404`.
- Une séance de la corbeille ne se lit, ne se modifie ni ne se supprime par `/api/workouts/<id>/` : ces routes répondent `404` tant qu'elle n'est pas restaurée.

### Catalogue : `/api/muscle-groups/` et `/api/exercises/`

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/muscle-groups/` | Liste les groupes musculaires par nom. Paginée. |
| `GET` | `/api/muscle-groups/<id>/` | Renvoie un groupe musculaire. |
| `GET` | `/api/exercises/` | Liste les exercices par nom, chacun avec l'`id` de son groupe musculaire (`muscle_group`). Paginée. |
| `GET` | `/api/exercises/<id>/` | Renvoie un exercice. |
| `GET` | `/api/exercises/<id>/history/` | Historique de l'exercice pour le compte connecté : ses séances où l'exercice apparaît, la plus récente en premier, avec les séries de cet exercice. Paginée. |

Le catalogue est commun à tous les comptes et en lecture seule : `POST`, `PATCH` et `DELETE` répondent `405`. Il s'alimente depuis l'admin Django.

Exemple de réponse de `GET /api/exercises/1/history/` :

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 11,
      "date": "2026-11-24T18:30:00Z",
      "name": "Push",
      "sets": [
        {"id": 3, "position": 0, "reps": 12, "weight": 40.0, "charge_index": 3, "is_warmup": true},
        {"id": 4, "position": 1, "reps": 8, "weight": 80.0, "charge_index": 2, "is_warmup": false}
      ]
    }
  ]
}
```

- L'historique ne contient que les séances du compte connecté, hors corbeille.
- Chaque séance apparaît une fois, avec uniquement les séries de l'exercice demandé, dans leur ordre (`position`). Les échauffements sont inclus, repérables par `is_warmup`.
- Les séries vides (`reps` à `null`) sont ignorées : une séance démarrée depuis un template et pas encore remplie n'apparaît pas.
- Un exercice jamais fait renvoie une liste vide ; un exercice inconnu répond `404`.

### Templates : `/api/templates/`

Un template est un modèle d'entraînement : la liste des exercices prévus, avec pour chacun un nombre de séries et une fourchette de répétitions.

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/templates/` | Liste les templates du compte connecté par nom, avec leurs exercices. Paginée. |
| `POST` | `/api/templates/` | Crée un template et ses exercices. |
| `GET` | `/api/templates/<id>/` | Renvoie un template. |
| `PATCH` | `/api/templates/<id>/` | Modifie un template et, si `exercises` est envoyé, ses exercices. |
| `DELETE` | `/api/templates/<id>/` | Supprime un template et ses exercices (`204`). Les séances tirées de ce template sont gardées, sans template. |
| `POST` | `/api/templates/<id>/start/` | Démarre une séance depuis le template et la renvoie (`201`). |

Comme pour les séances, un compte ne voit que ses templates : celui d'un autre compte répond `404`, et `PUT` n'est pas accepté.

Exemple de création :

```json
{
  "name": "Push",
  "exercises": [
    {"exercise": 1, "set_amount": 4, "min_rep_amount": 6, "max_rep_amount": 10},
    {"exercise": 5, "set_amount": 3, "min_rep_amount": 10, "max_rep_amount": 15}
  ]
}
```

- `exercises` est facultatif : un template peut être créé sans exercices.
- `name` fait au plus 100 caractères, comme celui d'une séance.
- Pour chaque exercice, `exercise`, `set_amount`, `min_rep_amount` et `max_rep_amount` sont obligatoires, valent au moins 1, et `min_rep_amount` ne dépasse pas `max_rep_amount`. En lecture, chaque ligne porte aussi `id`, `exercise_name` et `position`.
- L'ordre de la liste est gardé dans `position`, en lecture seule, comme pour les séries.
- Avec `PATCH`, la liste `exercises` remplace celle du template, avec les mêmes règles que `sets` pour une séance : une ligne avec `id` est mise à jour, sans `id` elle est créée, absente elle est supprimée ; sans clé `exercises`, rien ne change.

Une séance peut indiquer le template dont elle est tirée avec son champ `template`, à condition que ce template appartienne au même compte.

Démarrer une séance avec `POST /api/templates/<id>/start/` (sans corps) :

- crée une séance du compte connecté, nommée comme le template, rattachée à lui et datée de l'instant du démarrage ;
- y ajoute, pour chaque exercice du template et dans son ordre, `set_amount` séries vides : `reps`, `weight` et `charge_index` à `null`, `is_warmup` à `false` ;
- remplit `previous_reps`, `previous_weight` et `previous_charge_index` de chaque série vide avec les valeurs de la dernière fois, pour que le front les affiche en grisé ;
- renvoie la séance au même format que `GET /api/workouts/<id>/`.

Le front remplit ensuite les séries au fil de l'entraînement avec `PATCH /api/workouts/<id>/`. Le template d'un autre compte répond `404`.

Les valeurs de la dernière fois se calculent par exercice :

- la dernière fois, c'est la séance la plus récente du compte, hors corbeille, qui contient au moins une série remplie de l'exercice, hors échauffement ;
- on en garde les séries remplies de l'exercice, sans les échauffements, dans leur ordre ;
- la correspondance se fait par rang : la première série vide reçoit les valeurs de la première série de la dernière fois, la deuxième celles de la deuxième, et ainsi de suite ;
- s'il y avait moins de séries la dernière fois, ou si l'exercice n'a jamais été fait, les séries en trop gardent ces trois champs à `null`.

Ces valeurs sont copiées au démarrage et ne changent plus ensuite.

### Modèle de données

L'application `workouts` définit :

| Modèle | Rôle |
|---|---|
| `MuscleGroup` | groupe musculaire (pectoraux, dos…) |
| `Exercise` | exercice, rattaché à un groupe musculaire |
| `Template` | modèle d'entraînement, propre à un compte |
| `TemplateExercise` | exercice prévu dans un modèle : nombre de séries, fourchette de répétitions, position |
| `Workout` | séance d'un compte, à une date, éventuellement tirée d'un modèle |
| `Set` | série d'une séance : exercice, répétitions, charge, indice de charge (vides tant que la série n'est pas faite), échauffement ou non, position, valeurs de la dernière fois (`previous_*`) |

Chaque compte choisit aussi son indice de charge (`indice_charge` sur `User`) : `RIR` par défaut, ou `RPE`.

L'API ne fait que lire les groupes musculaires et les exercices : on les crée depuis l'admin Django (<http://localhost:8000/admin/>), avec un superuser.

## Commandes utiles

### Au quotidien

| Action | Commande |
|---|---|
| Lancer | `docker compose up -d` |
| Arrêter | `docker compose down` |
| Voir les logs | `docker compose logs -f web` |
| Lancer les tests | `docker compose exec web pytest` |
| Ouvrir un shell Django | `docker compose exec web python manage.py shell` |
| Créer un superuser | `docker compose exec web python manage.py createsuperuser` |

L'admin Django est ensuite disponible sur <http://localhost:8000/admin/>.

Le code est monté dans le conteneur : le serveur redémarre tout seul quand un fichier change.

### Base de données et migrations

| Action | Commande |
|---|---|
| Créer une migration après un changement de modèle | `docker compose exec web python manage.py makemigrations` |
| Appliquer les migrations | `docker compose exec web python manage.py migrate` |
| Repartir d'une base vide | `docker compose down -v` |

Les migrations sont aussi appliquées automatiquement à chaque démarrage.

`docker compose down -v` supprime le volume PostgreSQL : **toutes les données de la base sont effacées**.

Depuis le passage à PostgreSQL 18, la base utilise le volume `postgres18_data`, monté sur `/var/lib/postgresql` (et non plus `/var/lib/postgresql/data`, comme le demande l'image de la version 18). Une installation qui date d'avant garde son ancien volume `tanafit-api_postgres_data`, devenu inutile : la version 18 ne peut pas relire les données de la 17. Une fois sûr de ne plus en avoir besoin, il se supprime avec `docker volume rm tanafit-api_postgres_data`.

### Dépendances

| Action | Commande |
|---|---|
| Ajouter une dépendance | `uv add <paquet>` |
| Ajouter un outil de développement | `uv add --dev <paquet>` |
| Reconstruire l'image après un ajout | `docker compose up -d --build` |

### Qualité du code

| Action | Commande |
|---|---|
| Vérifier le code | `uv run ruff check .` |
| Mettre en forme | `uv run ruff format .` |
| Lancer tous les hooks | `uv run python -m pre_commit run --all-files` |

### Image de production

`docker compose` construit la cible `dev` du Dockerfile. La cible `prod`, construite par défaut, copie le code dans l'image, collecte les fichiers statiques et lance gunicorn. Elle contient aussi `curl`, qui sert au contrôle de santé de Coolify. La CI la construit à chaque pull request (job `Image`) et y lance `check --deploy`.

| Action | Commande |
|---|---|
| Construire l'image de production | `docker build -t tanafit-api:prod .` |
| La lancer sur la base locale, port 8001 | `docker run --rm -p 8001:8000 --env-file .env -e DEBUG=False --network tanafit-api_default tanafit-api:prod` |
| Vérifier les réglages de production | `docker compose exec -e DEBUG=False -e HTTPS=True web python manage.py check --deploy` |

`check --deploy` signale `security.W021` (HSTS preload) : c'est voulu, l'inscription sur la liste de preload des navigateurs est quasi irréversible.

### Déploiement

| Action | Commande |
|---|---|
| Déployer sur le staging | fusionner une pull request dans `main` : Coolify déploie tout seul |
| Promouvoir en production | `git switch main`, `git pull`, puis `git push origin main:production` |

Les environnements, la configuration de Coolify, les variables de chaque environnement et le retour arrière sont décrits dans [docs/deploiement.md](docs/deploiement.md).

### Ménage

`docker system prune` supprime les images et le cache de build inutilisés, qui s'accumulent avec le temps.

## Particularité sous Windows : Smart App Control

Si Smart App Control est activé, Windows bloque certains fichiers non signés, dont le pilote PostgreSQL de Python. Deux conséquences :

- les commandes Django (`manage.py`, `pytest`) se lancent **dans le conteneur**, avec `docker compose exec web ...`, et non directement sous Windows ;
- pre-commit s'appelle avec `uv run python -m pre_commit ...`, la forme courte `pre-commit` étant bloquée.

Les commandes de ce README tiennent déjà compte de ces deux points.

## Organisation du projet

```
tanafit-api/
├── .github/workflows/   # intégration continue
├── apps/                # les applications Django
│   ├── core/            # routes techniques (/api/health/), OwnedModelViewSet, sérialiseurs imbriqués, pagination
│   ├── users/           # modèle User personnalisé, routes /api/auth/
│   └── workouts/        # catalogue, templates, séances et séries, routes /api/workouts/, /api/templates/…
├── config/              # réglages, routes principales, points d'entrée
├── docs/                # notes techniques : git et GitHub, déploiement
├── Dockerfile
├── docker-compose.yml
├── manage.py
└── pyproject.toml       # dépendances, configuration de ruff et de pytest
```

Les tests de chaque application sont dans son dossier `tests/`.

`apps/core/viewsets.py` fournit `OwnedModelViewSet`, la base des ViewSets dont les objets appartiennent à un compte : il ne renvoie que les objets du compte connecté et rattache à ce compte ceux qu'il crée.

`apps/core/nested.py` regroupe les fonctions des sérialiseurs imbriqués, qui écrivent un parent avec la liste de ses enfants (une séance et ses séries, un template et ses exercices) : vérifier les champs d'un nouvel enfant, vérifier que les `id` envoyés appartiennent au parent, numéroter les positions, et faire correspondre les enfants en base à la liste reçue.

Tous les réglages sensibles sont lus dans les variables d'environnement. Si la variable est absente, `DEBUG` vaut `False`, `HTTPS` vaut `True`, `HSTS_SECONDS` vaut 3600 et `ENVIRONMENT` vaut `local`, et l'application refuse de démarrer sans `SECRET_KEY` ni `DATABASE_URL`.

`HTTPS` active la redirection vers HTTPS, l'en-tête HSTS (pendant `HSTS_SECONDS` secondes) et les cookies sécurisés. Le certificat, lui, est géré par le proxy de l'hébergeur, qui transmet les requêtes à gunicorn en HTTP. En développement et en CI, `HTTPS` vaut `False`.

`ENVIRONMENT` (`local`, `staging` ou `production`) s'affiche dans l'en-tête de l'admin, pour ne pas confondre les environnements.

## Branches et commits

`main` est toujours stable. On n'y commite jamais directement : chaque changement passe par une branche courte et une pull request. `main` est déployée sur le staging ; la branche `production`, qui ne fait qu'avancer sur `main` lors d'une promotion, est déployée en production.

| Préfixe de branche | Usage | Exemple |
|---|---|---|
| `feat/` | nouvelle fonctionnalité | `feat/creation-seance` |
| `fix/` | correction de bug | `fix/calcul-volume` |
| `chore/` | outillage, configuration, maintenance | `chore/mise-a-jour-django` |
| `docs/` | documentation | `docs/guide-installation` |

Les messages de commit sont courts, en français, à l'impératif présent, et commencent par le même préfixe :

```
feat: ajoute la création d'une séance
fix: corrige le calcul du volume total
chore: met à jour Django
docs: complète le guide d'installation
```

Avec un seul commit sur la branche, GitHub préremplit le titre de la pull request avec son message ; avec plusieurs, il prend le nom de la branche, et il faut corriger le titre avant la fusion. C'est ce titre qui devient le commit sur `main` à la fusion en squash.

Le cycle de travail complet et les réglages du dépôt GitHub sont décrits dans [docs/git-et-github.md](docs/git-et-github.md).
