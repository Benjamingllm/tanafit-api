# tanafit-api

Backend de **Tanafit**, une application de suivi de musculation. Cette API servira d'abord un front Vue, puis une application mobile Expo.

Ce qui est en place :

- comptes identifiés par leur e-mail : inscription, connexion par JWT, profil ;
- séances d'entraînement : création, lecture, modification et suppression, avec leurs séries.

Les modèles d'entraînement (templates), le catalogue d'exercices et la pagination n'ont pas encore de routes.

## Stack

| Rôle | Outil |
|---|---|
| Langage | Python 3.13 |
| Framework | Django 5.2 LTS, Django REST Framework |
| Authentification | djangorestframework-simplejwt (JWT) |
| Base de données | PostgreSQL 17, pilote psycopg 3 |
| Environnement | Docker et Docker Compose |
| Production | gunicorn, whitenoise pour les fichiers statiques |
| Dépendances | uv (`pyproject.toml` et `uv.lock`) |
| Qualité | ruff (lint et formatage), pre-commit |
| Tests | pytest, pytest-django |
| Intégration continue | GitHub Actions |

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
| `GET` | `/api/auth/me/` | Renvoie le compte connecté : `id`, `email`, `first_name`, `last_name`. |

- Le jeton d'accès dure 15 minutes, le jeton de rafraîchissement 30 jours. Chaque rafraîchissement renvoie un nouveau `refresh`, que le client doit conserver à la place de l'ancien.
- L'e-mail ne tient pas compte de la casse : `Alice@Example.com` et `alice@example.com` désignent le même compte.
- L'inscription refuse un e-mail déjà pris et un mot de passe trop faible selon les règles de Django : moins de 8 caractères, mot de passe courant, ou uniquement des chiffres.

### Séances : `/api/workouts/`

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/workouts/` | Liste les séances du compte connecté, la plus récente en premier, avec leurs séries. |
| `POST` | `/api/workouts/` | Crée une séance et ses séries. |
| `GET` | `/api/workouts/<id>/` | Renvoie une séance. |
| `PATCH` | `/api/workouts/<id>/` | Modifie une séance et, si `sets` est envoyé, ses séries. |
| `DELETE` | `/api/workouts/<id>/` | Supprime une séance (`204`). |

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
- Pour chaque série, `exercise`, `reps`, `weight` et `charge_index` sont obligatoires. En lecture, chaque série porte aussi `exercise_name`.
- Le champ `activate` est en lecture seule.

Modification des séries avec `PATCH` : la liste `sets` envoyée remplace celle de la séance.

- une série avec un `id` est mise à jour ; cet `id` doit appartenir à la séance ;
- une série sans `id` est créée ;
- une série existante absente de la liste est supprimée ;
- sans clé `sets`, les séries ne sont pas touchées.

La suppression est douce : la séance est désactivée et disparaît des réponses, mais reste en base. Seules les trois dernières séances supprimées de chaque compte sont conservées (`MAX_INACTIVE_WORKOUTS` dans `config/settings.py`), les plus anciennes sont effacées pour de bon. Aucune route ne permet encore de les lister ni de les restaurer.

### Modèle de données

L'application `workouts` définit :

| Modèle | Rôle |
|---|---|
| `MuscleGroup` | groupe musculaire (pectoraux, dos…) |
| `Exercise` | exercice, rattaché à un groupe musculaire |
| `Template` | modèle d'entraînement, propre à un compte |
| `TemplateExercise` | exercice prévu dans un modèle : nombre de séries, fourchette de répétitions |
| `Workout` | séance d'un compte, à une date, éventuellement tirée d'un modèle |
| `Set` | série d'une séance : exercice, répétitions, charge, indice de charge, échauffement ou non |

Chaque compte choisit aussi son indice de charge (`indice_charge` sur `User`) : `RIR` par défaut, ou `RPE`.

Les groupes musculaires et les exercices n'ont pas encore de route : on les crée depuis l'admin Django (<http://localhost:8000/admin/>), avec un superuser.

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

`docker compose` construit la cible `dev` du Dockerfile. La cible `prod`, construite par défaut, copie le code dans l'image, collecte les fichiers statiques et lance gunicorn.

| Action | Commande |
|---|---|
| Construire l'image de production | `docker build -t tanafit-api:prod .` |
| La lancer sur la base locale, port 8001 | `docker run --rm -p 8001:8000 --env-file .env -e DEBUG=False --network tanafit-api_default tanafit-api:prod` |
| Vérifier les réglages de production | `docker compose exec -e DEBUG=False -e HTTPS=True web python manage.py check --deploy` |

`check --deploy` signale `security.W021` (HSTS preload) : c'est voulu, l'inscription sur la liste de preload des navigateurs est quasi irréversible.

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
│   ├── core/            # routes techniques (/api/health/), OwnedModelViewSet
│   ├── users/           # modèle User personnalisé, routes /api/auth/
│   └── workouts/        # exercices, modèles d'entraînement, séances et séries, routes /api/workouts/
├── config/              # réglages, routes principales, points d'entrée
├── docs/                # notes techniques
├── Dockerfile
├── docker-compose.yml
├── manage.py
└── pyproject.toml       # dépendances, configuration de ruff et de pytest
```

Les tests de chaque application sont dans son dossier `tests/`.

`apps/core/viewsets.py` fournit `OwnedModelViewSet`, la base des ViewSets dont les objets appartiennent à un compte : il ne renvoie que les objets du compte connecté et rattache à ce compte ceux qu'il crée.

Tous les réglages sensibles sont lus dans les variables d'environnement. Si la variable est absente, `DEBUG` vaut `False` et `HTTPS` vaut `True`, et l'application refuse de démarrer sans `SECRET_KEY` ni `DATABASE_URL`.

`HTTPS` active la redirection vers HTTPS, l'en-tête HSTS et les cookies sécurisés. Le certificat, lui, est géré par le proxy de l'hébergeur, qui transmet les requêtes à gunicorn en HTTP. En développement et en CI, `HTTPS` vaut `False`.

## Branches et commits

`main` est toujours stable. On n'y commite jamais directement : chaque changement passe par une branche courte et une pull request.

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

Le cycle de travail complet et les réglages du dépôt GitHub sont décrits dans [docs/git-et-github.md](docs/git-et-github.md).
