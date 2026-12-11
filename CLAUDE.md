# tanafit-api

Backend de Tanafit, une application de suivi de musculation. L'API servira un front Vue, puis une application mobile Expo.

## Stack

- Python 3.13, Django 5.2 LTS, Django REST Framework
- djangorestframework-simplejwt pour l'authentification par JWT
- PostgreSQL 18, pilote psycopg 3 ; même version majeure en local, en CI et sur Coolify (`postgres:18-alpine`)
- Docker Compose : services `web` (Django), `db` (PostgreSQL, volume `postgres18_data` monté sur `/var/lib/postgresql`, le chemin attendu depuis la version 18) et `adminer` (interface web de la base, sur http://localhost:8080)
- gunicorn et whitenoise pour l'image de production
- uv pour les dépendances (`pyproject.toml`, `uv.lock`)
- ruff (lint et formatage), pre-commit
- pytest et pytest-django
- GitHub Actions : jobs `Lint`, `Tests` et `Image` (construction de l'image de prod et `check --deploy`) sur chaque pull request
- Hébergement : VPS avec Coolify ; staging déployé depuis `main`, production depuis la branche `production`

## Commandes

Le poste de développement est sous Windows avec Smart App Control activé : le pilote PostgreSQL est bloqué hors de Docker. Toute commande qui charge Django passe donc par le conteneur.

```powershell
docker compose up -d                 # lancer
docker compose up -d --build         # lancer après un changement de dépendances
docker compose down                  # arrêter
docker compose logs -f web           # logs
docker compose exec web pytest       # tests
docker compose exec web python manage.py makemigrations
docker compose exec web python manage.py migrate
docker compose exec web python manage.py shell
docker compose exec web python manage.py createsuperuser
docker compose exec -e DEBUG=False -e HTTPS=True web python manage.py check --deploy
docker build -t tanafit-api:prod .   # image de production
docker run --rm -p 8001:8000 --env-file .env -e DEBUG=False --network tanafit-api_default tanafit-api:prod
docker run --rm tanafit-api:prod curl --version   # curl présent pour le contrôle de santé de Coolify
```

Promouvoir en production une version validée sur le staging (c'est le développeur qui pousse) :

```powershell
git switch main
git pull
git push origin main:production
```

Dans PowerShell 5.1, `curl` est un alias d'`Invoke-WebRequest` : utiliser `curl.exe`. Une commande `sh -c '...'` avec des guillemets imbriqués passée à `docker` est mal transmise : la lancer depuis Bash.

Les outils sans base de données tournent sous Windows :

```powershell
uv add <paquet>                               # dépendance
uv add --dev <paquet>                         # outil de développement
uv run ruff check .
uv run ruff format .
uv run python -m pre_commit run --all-files   # pas `pre-commit` : le lanceur .exe est bloqué
```

`docker compose down -v` efface la base : ne pas l'utiliser sans demande explicite.

## Structure

- `config/` : `settings.py`, `urls.py`, points d'entrée WSGI et ASGI
- `Dockerfile` : cible `dev` (utilisée par docker compose) et cible `prod` (par défaut, construite par Coolify : `curl` installé, code copié, statiques collectés, migrations puis gunicorn)
- `apps/core/` : routes techniques, dont `/api/health/`, `OwnedModelViewSet` dans `viewsets.py`, les outils des sérialiseurs imbriqués dans `nested.py`, et la pagination dans `pagination.py`
- `apps/users/` : modèle `User` personnalisé, identifié par son e-mail (`AUTH_USER_MODEL = "users.User"`), et routes d'authentification sous `/api/auth/`
- `apps/workouts/` : catalogue d'exercices, templates, séances et séries ; les ViewSets sont enregistrés sur un `SimpleRouter` dans `urls.py`, inclus sous `/api/`
- `apps/<app>/tests/` : tests de chaque application, fichiers `test_*.py`
- `docs/` : notes techniques ; `git-et-github.md` (branches, pull requests, réglages du dépôt) et `deploiement.md` (environnements, Coolify, variables, promotion, retour arrière)

## Conventions

### Code

- Une nouvelle application va dans `apps/`, avec `name = "apps.<nom>"` dans son `apps.py`, et s'ajoute à `INSTALLED_APPS`.
- Les routes de l'API sont sous le préfixe `/api/`.
- Toute route exige un jeton d'accès par défaut (`IsAuthenticated`). Une route publique le déclare explicitement avec `AllowAny`, comme `/api/health/`.
- Toute liste est paginée et a un tri complet, terminé par `id` pour départager les égalités : sinon un élément peut apparaître sur deux pages ou n'apparaître sur aucune. pytest transforme en erreur l'avertissement `UnorderedObjectListWarning` de Django. Les tests lisent une liste dans `response.json()["results"]`.
- Un objet qui appartient à un compte (séance, template) : son ViewSet hérite d'`OwnedModelViewSet`, qui filtre sur le compte connecté et lui rattache les objets créés ; son sérialiseur exclut `user`. L'objet d'un autre compte répond `404`.
- Une clé étrangère vers un objet qui appartient à un compte est vérifiée dans le sérialiseur (`validate_<champ>`, comme `validate_template`) : sinon un compte peut pointer vers l'objet d'un autre.
- Pas de `PUT` : `http_method_names = ["get", "post", "patch", "delete"]`, les modifications passent par `PATCH`.
- Les objets enfants (les séries d'une séance, les exercices d'un template) s'écrivent par un sérialiseur imbriqué dans celui du parent, dans une transaction, avec les fonctions de `apps/core/nested.py` plutôt qu'une copie de leur logique. Quand l'ordre compte, l'enfant a un champ `position` en lecture seule, rempli par `with_positions`, et `ordering = ["position"]` dans sa `Meta`.
- Une action qui renvoie une liste d'un autre modèle que celui du ViewSet (comme `history` sur `ExerciseViewSet`, qui renvoie des séances) : `serializer_class=` dans le `@action`, puis `self.paginate_queryset`, `self.get_serializer(page, many=True)` et `self.get_paginated_response`, au lieu de `self.list`.
- Un sérialiseur par forme de réponse : une lecture qui n'a pas la forme d'un sérialiseur d'écriture a son propre sérialiseur en lecture seule (`ExerciseHistorySerializer`, `ExerciseHistorySetSerializer`) plutôt que de réutiliser celui d'écriture.
- Une action qui écrit plusieurs objets garde seulement le HTTP (récupérer l'objet, appeler, sérialiser, répondre) ; la création est dans des fonctions à part, comme `create_workout_from_template` et `empty_sets` pour `start`.
- Aucun secret dans le code : tout réglage sensible ou propre à un environnement est lu avec django-environ dans `config/settings.py`, et documenté dans `.env.example`.
- `DEBUG` vaut `False` et `HTTPS` vaut `True` par défaut. `SECRET_KEY` et `DATABASE_URL` n'ont pas de valeur de repli. `HTTPS=False` en développement et en CI, sinon chaque requête HTTP est redirigée. `HSTS_SECONDS` vaut 3600 par défaut, `ENVIRONMENT` vaut `local` (affiché dans l'en-tête de l'admin).
- Une migration doit rester compatible avec le code de la version précédente : au déploiement, le nouveau conteneur migre la base pendant que l'ancien répond encore. Renommer ou supprimer une colonne se fait en deux déploiements.
- ruff : lignes de 100 caractères, règles `E`, `F`, `I`, `UP`, `B`, `DJ`. Les migrations sont exclues.
- Le mot de passe de la base ne contient que des lettres et des chiffres, sinon `DATABASE_URL` est mal découpée.

### Git

- `main` est stable : jamais de commit direct. Branches `feat/`, `fix/`, `chore/`, `docs/`, fusionnées par pull request en squash.
- Messages de commit courts, en français, à l'impératif, préfixés `feat:`, `fix:`, `chore:` ou `docs:`.
- En squash, le titre de la pull request devient le message du commit sur `main` : il suit le même format.
- Un seul commit par branche : GitHub préremplit alors le titre de la pull request avec ce message. Avec plusieurs commits, il prend le nom de la branche (d'où les titres `Feat/…` des PR #21 à #24).
- `production` n'avance que par `git push origin main:production`, jamais par un commit direct ; elle est protégée contre la suppression et le force push.
- Pas de ligne `Co-Authored-By` dans les commits.
- Ne jamais pousser sur GitHub : c'est le développeur qui le fait.

Le détail est dans `docs/git-et-github.md`.

## État du projet

Comptes, profil, séances avec corbeille, catalogue avec historique d'un exercice, templates et démarrage d'une séance depuis un template, avec les valeurs de la dernière fois, en place, listes paginées. L'API est en ligne sur le VPS Coolify : staging (`api-staging.<domaine>`, branche `main`) et production (`api.<domaine>`, branche `production`), vérifiés le 2026-12-11.

En place, socle technique :

- squelette Django avec la route `GET /api/health/`, qui répond `{"status": "ok"}`
- modèle `User` identifié par son adresse e-mail, sans `username`, avec son manager (`User.objects.create_user(email=..., password=...)`) et son écran d'admin ; champ `indice_charge` : `RIR` par défaut, ou `RPE`
- environnement Docker de développement, avec rechargement automatique du code, et adminer pour consulter la base
- connexion par JWT : `POST /api/auth/login/` (e-mail et mot de passe, insensible à la casse de l'e-mail) renvoie un jeton d'accès de 15 minutes et un jeton de rafraîchissement de 30 jours ; `POST /api/auth/refresh/` renouvelle les deux
- inscription : `POST /api/auth/register/` (publique) crée un compte à partir d'un e-mail et d'un mot de passe, refuse un e-mail déjà pris quelle que soit la casse et un mot de passe rejeté par `AUTH_PASSWORD_VALIDATORS`, et renvoie le compte créé, sans jetons
- profil : `GET /api/auth/me/` renvoie le compte connecté (`id`, `email`, `first_name`, `last_name`, `indice_charge`) ; `PATCH /api/auth/me/` modifie `first_name`, `last_name` et `indice_charge`, `id` et `email` sont en lecture seule
- sérialiseurs dans `apps/users/serializers.py` : `UserSerializer` pour exposer un compte, `RegisterSerializer` pour l'inscription
- ruff, pre-commit, pytest, avec des tests sur la route de santé, le CORS, le modèle `User`, la connexion, l'inscription et le profil
- workflow de CI : `Lint`, `Tests`, et `Image`, qui construit l'image de prod et y lance `check --deploy` avec des valeurs factices (seul `W021` doit apparaître)
- CORS pour le front Vue
- image de production : gunicorn, fichiers statiques servis par whitenoise, logs sur la console, `curl` pour le contrôle de santé de Coolify ; gunicorn lit son nombre de processus dans `WEB_CONCURRENCY`
- réglages HTTPS activés par la variable `HTTPS` : redirection, HSTS (durée lue dans `HSTS_SECONDS`, 1 heure par défaut), cookies sécurisés, confiance dans l'en-tête `X-Forwarded-Proto` du proxy ; `/api/health/` reste accessible en HTTP
- `ENVIRONMENT` (`local`, `staging`, `production`) affiché dans l'en-tête et le titre de l'admin (`config/urls.py`)
- déploiement décrit dans `docs/deploiement.md` : staging depuis `main`, production depuis `production`, une base PostgreSQL par environnement, `localhost` dans `ALLOWED_HOSTS` pour le contrôle de santé
- en ligne sur Coolify : projet `tanafit`, environnements `staging` (`tanafit-db-staging`, `tanafit-api-staging`) et `production` (`tanafit-db-prod`, `tanafit-api-prod`) ; bases en `postgres:18-alpine`, privées, stockage sur `/var/lib/postgresql` ; déploiement automatique à chaque push sur la branche suivie ; contrôle de santé sur `/api/health/` ; `CORS_ALLOWED_ORIGINS` absente en production tant qu'il n'y a pas de front
- côté GitHub : `Image` obligatoire dans `protection-main` ; branche `production` protégée par le ruleset `protection-production`
- pagination : `StandardPagination` (`apps/core/pagination.py`), réglée par défaut dans `REST_FRAMEWORK` ; pages de 20 éléments, `?page_size=` jusqu'à 100 ; réponse `{count, next, previous, results}`

En place, application `workouts` :

- modèles : `MuscleGroup`, `Exercise` (rattaché à un groupe musculaire), `Template` (propre à un compte), `TemplateExercise` (exercice prévu dans un template : nombre de séries, fourchette de répétitions), `Workout` (séance d'un compte, éventuellement tirée d'un template), `Set` (série d'une séance ; `reps`, `weight` et `charge_index` acceptent `NULL` : une série vide est prévue mais pas encore faite ; `previous_reps`, `previous_weight` et `previous_charge_index` gardent les valeurs de la dernière fois, en lecture seule dans `SetSerializer`) ; tous enregistrés dans l'admin ; le champ `name` de `MuscleGroup`, `Exercise`, `Template` et `Workout` fait au plus 100 caractères (`max_length=100`), vérifié par DRF (réponse `400`) et par l'admin
- séances : `/api/workouts/` et `/api/workouts/<id>/` (`WorkoutViewSet`), liste triée de la plus récente à la plus ancienne, séries chargées par `prefetch_related("sets__exercise")`
- séries imbriquées dans `WorkoutSerializer` : créées avec la séance ; un `PATCH` avec `sets` remplace la liste (une série avec `id` est mise à jour, sans `id` elle est créée, absente elle est supprimée) ; `validate_sets` refuse l'`id` d'une série d'une autre séance ; l'ordre de la liste envoyée est gardé dans `Set.position` (lecture seule), et les séries sont renvoyées dans cet ordre
- outils partagés des sérialiseurs imbriqués dans `apps/core/nested.py` : `require_fields`, `check_item_ids`, `with_positions`, `sync_items` ; un nouveau parent avec enfants s'écrit avec eux, sur le modèle de `WorkoutSerializer`
- suppression douce d'une séance : `activate` passe à `False` (champ en lecture seule dans l'API) ; chaque compte ne garde que ses `MAX_INACTIVE_WORKOUTS` (3, dans `config/settings.py`) dernières séances supprimées, les plus anciennes sont effacées
- corbeille : actions `deleted` (`GET /api/workouts/deleted/`, liste paginée des séances supprimées) et `restore` (`POST /api/workouts/<id>/restore/`) sur `WorkoutViewSet` ; `get_queryset` filtre sur `activate=False` quand `self.action` vaut `deleted` ou `restore`, sur `activate=True` sinon
- catalogue en lecture seule : `/api/muscle-groups/` et `/api/exercises/` (`ReadOnlyModelViewSet`), alimenté depuis l'admin
- historique d'un exercice : action `history` sur `ExerciseViewSet` (`GET /api/exercises/<id>/history/`), liste paginée des séances actives du compte où l'exercice apparaît, de la plus récente à la plus ancienne ; `.distinct()` pour qu'une séance n'apparaisse qu'une fois, et `Prefetch("sets", queryset=...)` pour ne garder que les séries de l'exercice, triées par `position` ; les séries vides sont ignorées (`sets__reps__isnull=False` dans le même `filter` que `sets__exercise`, et `reps__isnull=False` dans le `Prefetch`) ; réponse décrite par `ExerciseHistorySerializer` (séance : `id`, `date`, `name`, `sets`) et `ExerciseHistorySetSerializer`
- templates : `/api/templates/` et `/api/templates/<id>/` (`TemplateViewSet`) ; une séance ne peut être rattachée qu'à un template de son compte (`validate_template`) ; supprimer un template garde ses séances (`Workout.template` en `SET_NULL`)
- exercices d'un template imbriqués dans `TemplateSerializer` (champ `exercises`, `TemplateExerciseSerializer`) : mêmes règles que les séries, ordre gardé dans `TemplateExercise.position` ; `set_amount`, `min_rep_amount` et `max_rep_amount` valent au moins 1, et le minimum ne dépasse pas le maximum quand les deux sont envoyés ; lignes chargées par `prefetch_related("exercises__exercise")`
- démarrage d'une séance : action `start` sur `TemplateViewSet` (`POST /api/templates/<id>/start/`, réponse `201` avec `WorkoutSerializer`) ; `create_workout_from_template` crée dans une transaction la séance (nom du template, date de l'instant) et ses séries, construites par `empty_sets` (pour chaque ligne du template, `set_amount` séries vides, `is_warmup=False`, positions continues sur toute la séance) et enregistrées en une requête par `bulk_create` ; ces fonctions sont dans `apps/workouts/views.py`
- valeurs de la dernière fois : `empty_sets` remplit `previous_reps`, `previous_weight` et `previous_charge_index` de chaque série vide, par rang, avec les séries renvoyées par `previous_sets(user, exercise)` ; celle-ci prend la séance active la plus récente du compte qui contient une série de travail remplie de l'exercice (trois conditions sur `sets__` dans le même `filter`), puis ses séries remplies de l'exercice hors échauffement, triées par `position` ; deux requêtes par exercice du template
- tests sur les séances, leur suppression, la corbeille, le catalogue, l'historique d'un exercice, les templates, le démarrage d'une séance et ses valeurs de la dernière fois, le profil, la pagination, le tri des listes et la longueur des noms : la suite compte 145 tests

Pas encore fait :

- production, si ce n'est pas encore fait : superuser (mot de passe enregistré dans le gestionnaire avant la saisie), `check --deploy`, catalogue saisi dans l'admin, test de persistance (redémarrer `tanafit-db-prod`), et une sauvegarde quotidienne planifiée dont une exécution réussie est visible dans *Backups*
- HSTS à passer à 1 an (`HSTS_SECONDS=31536000` dans les variables de `tanafit-api-prod`, puis redéployer) à partir du 2026-12-28, si HTTPS n'a posé aucun problème d'ici là
- stockage S3 hors du VPS pour les sauvegardes de la base de production (reporté), puis un test de restauration dans une base jetable
- vérifier que `protection-production` refuse bien un force push (`git push --force origin main~1:production`)
- catalogue (groupes musculaires, exercices) créé par une migration de données, pour qu'une base neuve l'ait dès le premier déploiement
- `CORS_ALLOWED_ORIGINS` du staging et de la production à compléter quand le front aura ses adresses

## Historique

Les pull requests fusionnées sur `main`, dans l'ordre.

### Préparation du poste

- Outils installés et vérifiés : Git, Python, uv, Docker Desktop (Windows a dû redémarrer pour que `docker` soit reconnu).
- Smart App Control bloque sous Windows le pilote PostgreSQL et le lanceur de pre-commit. Décision : tout ce qui charge Django tourne dans Docker ; ruff et pre-commit passent par `uv run`.

### PR #1 : mise en place du projet

- Squelette Django 5.2 : `config/` pour les réglages, `apps/core` pour les routes techniques, `apps/users` pour les comptes.
- Réglages lus depuis `.env` avec django-environ, `.env.example` documenté, `.env` ignoré par Git.
- Modèle `User` personnalisé dès le départ, pour pouvoir le modifier plus tard sans migration douloureuse.
- Route `GET /api/health/`.
- Docker : Dockerfile Python 3.13 avec uv ; `docker-compose.yml` avec `web` et `db` (PostgreSQL 17), attente de la base, migrations au démarrage, rechargement du code.
- Qualité : ruff, pre-commit, pytest et pytest-django.
- CI GitHub Actions : jobs `Lint` et `Tests`, avec une base PostgreSQL.
- Git : `.gitignore`, `.gitattributes` (fins de ligne LF), GitHub Flow, convention de commits.
- Documentation : `README.md`, `CLAUDE.md`, `docs/git-et-github.md`.
- GitHub : `main` protégée par la règle `protection-main` (pull request obligatoire, `Lint` et `Tests` au vert, ni suppression ni force push).
- Problèmes rencontrés : un mot de passe de base avec des caractères spéciaux qui cassait `DATABASE_URL`, un bloc dupliqué dans le Dockerfile, un push parti par erreur sur `main` puis rattrapé par une pull request.

### PR #2 : CORS pour le front

- django-cors-headers, origines autorisées lues depuis `CORS_ALLOWED_ORIGINS` (`http://localhost:5173` pour Vue).
- Tests : une origine déclarée est acceptée, une origine inconnue est refusée.

### PR #3 : comptes identifiés par e-mail

- `UserManager` : `create_user` (e-mail obligatoire, nettoyé et passé en minuscules, mot de passe haché) et `create_superuser`.
- `User` sans `username`, e-mail unique comme identifiant ; écran d'admin adapté ; migration `0002`.
- Tests sur le modèle.

### PR #4 : connexion par JWT

- djangorestframework-simplejwt : jeton d'accès de 15 minutes, jeton de rafraîchissement de 30 jours, renouvelé à chaque usage.
- `IsAuthenticated` par défaut sur toutes les routes.
- Routes `POST /api/auth/login/` et `POST /api/auth/refresh/`.
- Connexion insensible à la casse de l'e-mail, via `UserManager.get_by_natural_key`.
- Tests sur la connexion et le rafraîchissement.

### PR #5 : inscription et profil

- `UserSerializer` pour exposer un compte ; `RegisterSerializer` qui vérifie l'unicité de l'e-mail sans tenir compte de la casse, applique les règles de mot de passe de Django et crée le compte avec `create_user`.
- Route publique `POST /api/auth/register/`, qui renvoie le compte créé (201).
- Route `GET /api/auth/me/`, qui renvoie le compte connecté.
- Tests sur l'inscription et le profil. La suite compte 16 tests.

### PR #6 : image et réglages de production

- gunicorn remplace `runserver` dans l'image de production ; whitenoise sert les statiques compressés, avec une empreinte dans leur nom.
- Dockerfile en deux cibles : `dev` pour docker compose, `prod` par défaut. `collectstatic` tourne à la construction avec des valeurs factices de `SECRET_KEY` et `DATABASE_URL`.
- Variable `HTTPS`, vraie par défaut : redirection, HSTS, cookies sécurisés, `SECURE_PROXY_SSL_HEADER`. Mise à `False` dans `.env` et dans la CI.
- Logs sur la console : avec `DEBUG=False`, Django n'affichait pas les erreurs 500.
- Avertissement de whitenoise sur l'absence de `staticfiles/` masqué dans pytest.
- Vérifié : `check --deploy` (seul reste `security.W021`, preload volontairement désactivé), image de production lancée en local, redirection, HSTS et cookie `Secure` contrôlés avec curl.
- Problèmes rencontrés : middlewares ajoutés en double en fin de liste, et `USER app` dans l'étape de base qui empêchait les étapes suivantes d'écrire dans l'image.

### PR #7 : application `workouts` et modèle de données

- Nouvelle application `apps/workouts` : `MuscleGroup`, `Exercise`, `Template`, `TemplateExercise`, `Workout`, `Set`, migration `0001`, tous enregistrés dans l'admin.
- Champ `indice_charge` sur `User` (`RIR` ou `RPE`), migration `users.0003`.
- Service `adminer` dans `docker-compose.yml`, limité à `127.0.0.1:8080`.

### PR #8 : création et liste des séances

- Premières routes, en vues fonctions `@api_view` : lister et créer les séances du compte connecté.
- `WorkoutSerializer` avec ses séries imbriquées (`SetSerializer`), créées dans la même requête que la séance ; `related_name="sets"` sur `Set.workout`.
- `SessionAuthentication` ajoutée à côté du JWT.
- Tests déplacés dans `apps/workouts/tests/`.

### PR #9 : modification d'une séance

- Route de modification en `PATCH` ; la séance d'un autre compte répond `404`.

### PR #10 : suppression d'une séance

- Suppression douce : la séance est désactivée (`activate=False`) et disparaît des réponses.
- `MAX_INACTIVE_WORKOUTS = 3` dans `config/settings.py` : au-delà, les séances supprimées les plus anciennes du compte sont effacées.
- Tests dans `test_workout_delete.py`.

### PR #11 : passage aux ViewSets

- `OwnedModelViewSet` dans `apps/core/viewsets.py`, base des ViewSets dont les objets appartiennent à un compte.
- `WorkoutViewSet` sur un `SimpleRouter` : les routes deviennent `/api/workouts/` et `/api/workouts/<id>/` ; `PUT` exclu.
- Mise à jour des séries dans `WorkoutSerializer.update` (avec `id` : mise à jour ; sans `id` : création ; absente : suppression), `validate_sets`, et champs obligatoires d'une nouvelle série vérifiés dans `SetSerializer.validate`.
- Noms corrigés : `Workout.user_id` devient `user`, `Set.wheight` devient `weight`, libellé de `charge_index` (migrations `0004` et `0005`).

### PR #12 : liste des séances optimisée et triée

- Liste triée par date décroissante ; `prefetch_related("sets__exercise")` évite une requête par séance et par série.
- `activate` vaut `True` par défaut et passe en lecture seule dans l'API (migration `0006`).

### PR #13 : documentation de l'API

- `README.md` : routes, exemple de création d'une séance, règles de modification des séries, modèle de données.

### PR #14 : catalogue en lecture seule

- `MuscleGroupViewSet` et `ExerciseViewSet` (`ReadOnlyModelViewSet`) : `/api/muscle-groups/` et `/api/exercises/`.
- Le routeur enregistre chaque ViewSet avec son préfixe ; `apps.workouts.urls` est inclus sous `/api/` au lieu de `/api/workouts/`.
- Tests dans `test_catalogue.py` : lecture, et refus de la création, de la modification et de la suppression.

### PR #15 : templates

- `TemplateViewSet` (hérite d'`OwnedModelViewSet`) et `TemplateSerializer` : `/api/templates/`, chaque compte ne voit que ses templates.
- `validate_template` dans `WorkoutSerializer` : une séance ne peut pas être rattachée au template d'un autre compte.
- `Workout.template` passe de `CASCADE` à `SET_NULL` : supprimer un template ne supprime plus ses séances (migration `0007`).
- Tests dans `test_templates.py`, et quatre tests sur le template d'une séance dans `test_workouts.py`. La suite compte 67 tests.

### PR #16 : exercices d'un template

- `apps/core/nested.py` : `require_fields`, `check_item_ids`, `with_positions` et `sync_items`, tirées de `WorkoutSerializer` pour servir à tous les sérialiseurs imbriqués ; `SetSerializer` et `WorkoutSerializer` les utilisent.
- `TemplateExercise` : `related_name="exercises"`, champ `position`, `ordering = ["position"]` (migration `0008`).
- `TemplateExerciseSerializer` imbriqué dans `TemplateSerializer` (champ `exercises`, facultatif) : création, remplacement de la liste par `PATCH`, ordre de la liste gardé dans `position` ; au moins 1 pour les trois nombres, minimum de répétitions inférieur ou égal au maximum.
- `TemplateViewSet` : `prefetch_related("exercises__exercise")`, vérifié par un test qui compte les requêtes SQL.
- Problème rencontré : le hook `ruff format` qui échoue au commit parce que la correction faite par `uv run ruff format .` n'avait pas été ajoutée avec `git add`.

### PR #17 : indice de charge dans le profil

- `UserSerializer` expose `indice_charge` ; `id` et `email` en lecture seule.
- `/api/auth/me/` accepte `PATCH` : `first_name`, `last_name` et `indice_charge` (`RIR` ou `RPE`, toute autre valeur répond `400`).

### PR #18 : ordre des séries

- `Set` : champ `position` et `ordering = ["position"]` (migration `0009`).
- `WorkoutSerializer` remplit `position` avec `with_positions` à la création et au `PATCH` : les séries gardent l'ordre de la liste envoyée.

### PR #19 : documentation à jour

- `README.md` : routes du catalogue et des templates, exercices d'un template, profil modifiable, ordre des séries.
- `CLAUDE.md` : état du projet, conventions des sérialiseurs imbriqués, historique des PR #7 à #19. La suite compte 88 tests.

### PR #20 : pagination

- `StandardPagination` dans `apps/core/pagination.py`, réglée par défaut dans `REST_FRAMEWORK` : pages de 20 éléments, `?page_size=` jusqu'à 100. Les listes renvoient `{count, next, previous, results}`.
- Tri complet de chaque liste : séances par date décroissante puis `id` décroissant, templates, groupes musculaires et exercices par nom puis `id`.
- pytest transforme en erreur `django.core.paginator.UnorderedObjectListWarning` : une liste paginée sans tri fait échouer les tests.
- Tests dans `apps/core/tests/test_pagination.py` ; les tests qui lisent une liste lisent `["results"]`. La suite compte 100 tests.
- Problème rencontré : le filtre d'avertissement visait d'abord `rest_framework.pagination`, que pytest ne peut pas importer avant que Django soit configuré ; l'avertissement vient en fait de `django.core.paginator`.

### PR #21 : corbeille des séances

- Actions sur `WorkoutViewSet`, déclarées avec `@action` : `deleted` (`GET /api/workouts/deleted/`) renvoie `self.list(request)`, et `restore` (`POST /api/workouts/<id>/restore/`) remet `activate` à `True` et renvoie la séance.
- `get_queryset` choisit les séances actives ou la corbeille selon `self.action` : `get_object` et `list` servent ainsi les deux cas, et une séance hors de la corbeille du compte répond `404` à `restore`.
- Tests dans `test_workout_delete.py`. La suite compte 107 tests.
- Problème rencontré : une faute de frappe dans un import (`rest_framewors`) empêchait `views.py` de se charger, et faisait échouer tous les tests du fichier d'un coup.

### PR #22 : historique d'un exercice

- Action `history` sur `ExerciseViewSet` (`GET /api/exercises/<id>/history/`, `detail=True`) : les séances actives du compte connecté où l'exercice apparaît, de la plus récente à la plus ancienne, chacune avec les séries de cet exercice uniquement. Paginée à la main dans l'action, avec `serializer_class=ExerciseHistorySerializer` dans le décorateur.
- Séances filtrées par `sets__exercise`, avec `.distinct()` ; séries filtrées par `Prefetch("sets", queryset=Set.objects.filter(exercise=...))`. Le nombre de requêtes SQL ne grossit pas avec le nombre de séances.
- `ExerciseHistorySerializer` (séance : `id`, `date`, `name`, `sets`) et `ExerciseHistorySetSerializer` (série sans `exercise` ni `workout`), en lecture seule, plutôt que `WorkoutSerializer` et `SetSerializer` : pas de champs répétés, pas de requête par série pour `exercise_name`, pas de logique d'écriture.
- Tests dans `test_exercise_history.py`. La suite compte 118 tests.
- Problèmes rencontrés : depuis un exercice, le chemin vers les séries s'appelle `set` et non `sets` (`sets` est le `related_name` de `Set.workout`, valable depuis une séance) ; et `sets` cité dans les `fields` d'un `ModelSerializer` sans sérialiseur déclaré ne renvoie que des `id`, et toutes les séries de la séance.

### PR #23 : démarrer une séance depuis un template

- `Set.reps`, `Set.weight` et `Set.charge_index` acceptent `NULL` (`null=True, blank=True`, migration `0010`) : une série vide est prévue mais pas encore faite. `POST /api/workouts/` accepte donc une série envoyée avec ces clés à `null`.
- Action `start` sur `TemplateViewSet` (`POST /api/templates/<id>/start/`) : crée la séance du template avec ses séries vides et la renvoie (`201`). Le template d'un autre compte répond `404`, par `get_object`.
- Logique sortie de l'action : `create_workout_from_template` (transaction, séance, `bulk_create` des séries) et `empty_sets` (séries non enregistrées, `position=len(sets)` pour numéroter toute la séance).
- Historique d'un exercice : les séries vides sont ignorées, et une séance qui n'a que des séries vides de l'exercice n'apparaît pas.
- Tests dans `test_template_start.py`, plus deux tests dans `test_exercise_history.py` et un dans `test_workouts.py`. La suite compte 130 tests.
- Problèmes rencontrés : `date` oublié à la création de la séance (`IntegrityError`, `Workout.date` n'a pas de valeur par défaut) ; `position=i` qui repartait de 0 à chaque exercice ; dans l'historique, `workout__sets__reps__isnull` (aller-retour par la séance) au lieu de `reps__isnull` sur la série, et le filtre des séries vides à mettre aussi dans le `Prefetch`.

### PR #24 : valeurs de la dernière fois

- `Set` : champs `previous_reps`, `previous_weight` et `previous_charge_index`, vides par défaut (migration `0011`), en lecture seule dans `SetSerializer`.
- `previous_sets(user, exercise)` : séries de travail remplies de la dernière séance active du compte sur l'exercice, dans l'ordre, ou liste vide. `empty_sets` les copie par rang dans les séries vides d'une séance démarrée ; les séries en trop restent à `NULL`.
- Choix : correspondance par rang plutôt qu'une seule valeur par exercice, pour rester fidèle aux séries qui diffèrent (pyramide, répétitions qui baissent) ; valeurs copiées au démarrage, qui ne bougent plus ensuite.
- Tests dans `test_template_start.py`. La suite compte 138 tests.
- Problème rencontré : une première version renvoyait une seule série (la dernière de la dernière séance) sans exclure la corbeille ni les échauffements.

### PR #25 : préparation du déploiement sur Coolify

- `Dockerfile` : `curl` installé dans la cible `prod`, pour le contrôle de santé de Coolify, lancé dans le conteneur.
- `config/settings.py` : `HSTS_SECONDS` (1 heure par défaut) remplace la durée HSTS écrite en dur ; `ENVIRONMENT` (`local` par défaut), affiché dans l'en-tête et le titre de l'admin par `config/urls.py`.
- `.env.example` : `ENVIRONMENT`, `HSTS_SECONDS`, `WEB_CONCURRENCY`, et `localhost` à garder dans `ALLOWED_HOSTS` sur Coolify.
- CI : job `Image`, qui construit la cible `prod` et y lance `check --deploy`.
- `docs/deploiement.md` : environnements, branches `main` (staging) et `production`, configuration de Coolify, variables, règles, retour arrière. `docs/git-et-github.md` : job `Image`, promotion, ruleset de `production`.
- Choix : promotion par une branche `production` qui n'avance qu'en avance rapide sur `main`, plutôt qu'une image construite par la CI ou un déploiement manuel ; un seul commit par branche, pour que GitHub préremplisse le titre de la pull request.
- Problèmes rencontrés : les balises ```` ```dockerfile ```` d'un bloc de code copiées dans le `Dockerfile` ; `check --deploy` qui signalait aussi `W009` et `W020` avec une clé factice trop courte et `ALLOWED_HOSTS` vide.

### PR #26 : passage à PostgreSQL 18

- `docker-compose.yml` : image `postgres:18`, volume `postgres18_data` monté sur `/var/lib/postgresql`. Depuis la version 18, l'image range ses données dans `/var/lib/postgresql/18/docker` ; et un volume de la 17 ne peut pas être relu par la 18, d'où un nouveau nom. L'ancien volume `tanafit-api_postgres_data` est gardé, inutilisé.
- CI : service `postgres:18`.
- Coolify : bases en `postgres:18-alpine` ; Coolify monte déjà le stockage sur `/var/lib/postgresql`.
- Choix : la même version majeure partout, pour que les tests vérifient la version qui tourne en staging et en production.
- Problème rencontré : `psql` lancé par `docker compose exec` sans `-T` ouvre un afficheur (`(END)`), dont on sort avec `q`.

### PR #27 : doc après la mise en ligne

- `CLAUDE.md` : état du projet en ligne (staging et production sur Coolify), ressources Coolify, protections GitHub, « Pas encore fait » réécrit.
- `docs/deploiement.md` : réglage des variables dans Coolify (runtime seulement), `CORS_ALLOWED_ORIGINS` absente en production sans front, sauvegardes, mot de passe du superuser et `changepassword`, test de persistance, section « Dépannage ».
- Mise en place faite à la main, hors code : branche `production` et son ruleset, DNS `api` et `api-staging`, GitHub App de Coolify, projet `tanafit` avec ses deux environnements, bases PostgreSQL 18, applications, variables, contrôles de santé ; sur le staging, superuser, catalogue saisi dans l'admin et test de persistance réussi.
- Problèmes rencontrés : `DATABASE_URL` laissée au texte d'exemple, qui faisait échouer le contrôle de santé avec des erreurs `fields.E120` trompeuses (moteur factice) ; mot de passe du superuser non enregistré, réinitialisé avec `changepassword`.

### PR #33 : longueur des noms limitée

- `max_length=100` sur le champ `name` de `MuscleGroup`, `Exercise`, `Template` et `Workout` (migration `0012`, colonnes en `varchar(100)`). Le `ModelSerializer` de DRF en déduit la validation : un nom plus long répond `400`, en création comme en `PATCH` ; l'admin le refuse aussi.
- Jusqu'ici, PostgreSQL acceptait un `CharField` sans `max_length` (colonne sans limite) : l'API acceptait n'importe quelle longueur.
- Tests dans `test_workouts.py`, `test_templates.py` et `test_catalogue.py` (`full_clean`). La suite compte 145 tests.
- Premier changement mené avec le GitHub Project : issue #32, branche créée depuis l'issue, `Closes #32` dans la pull request.
