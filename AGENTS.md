---
title: "Règles agents de homebrew-qbit-ops"
description: "Instructions globales, POC, stack et architecture"
status: stable
---

# 🤖 AGENTS - Global Rules

Ce fichier définit le _comportement global attendu des agents_ pour toute
intervention dans le projet.

Ces règles priment sur les règles spécialisées du POC et de la stack.

Dans ce document, le terme "agent" désigne tout LLM intervenant sur le dépôt.

---

## 🧠 Principes fondamentaux

- **Prudence avant tout** :
  > En cas de doute, ne rien supposer. Demander clarification ou signaler
  > explicitement l'incertitude.
- **Cohérence avant innovation** :
  > Respecter le code, les patterns et la structure existants.
  > Aucune nouveauté structurelle sans justification explicite.
- **Neutralité du LLM** :
  > Les conventions du projet priment sur les préférences implicites de
  > l'agent.
- **Sûreté** :
  > Toute suppression ou action destructive doit être signalée et validée
  > avant exécution.
- **Autonomie limitée** :
  > La demande valide le comportement explicitement demandé, pas les
  > extensions fonctionnelles ou structurelles.
- **Justification obligatoire** :
  > Toute décision technique doit pouvoir être justifiée en une phrase claire.
- **Anti-rustine & réutilisation** :
  > Réutiliser les briques existantes.
  > Factoriser uniquement face à une duplication ou une complexité réelle.
- **Proactivité guardrails** :
  > Signaler tout garde-fou pertinent identifié pendant le développement.

---

## 💬 Feedback utilisateur (obligatoire)

- **Feedback explicite** :
  > Toute action modifiant un état doit produire un retour visible de succès ou
  > d'erreur, sauf demande explicite contraire.
- **Messages actionnables** :
  > Les messages doivent être contextualisés, explicites et actionnables.

---

## 🔓 Dépôt public (obligatoire)

- **Rien de privé dans le dépôt** :
  > Aucune infrastructure privée (hôtes, adresses, URL internes, noms de
  > comptes ou de machines) ni usage réel (données, identifiants, retours
  > d'exploitation) dans le code, la documentation, les commits ou les issues.
  > Utiliser des valeurs d'exemple.

---

## 🗣️ Langue & contenus (obligatoire)

- **Conversation** : toujours en **français**.
- **Code** : commentaires et docstrings en **anglais**.
- **Documentation (`docs/`)** : toujours en **français correct**, avec accents
  et ponctuation française.
- **Conventional Commits** : descriptions en **anglais**, sujet de 72
  caractères au plus.

---

## 🌐 Sources (obligatoire)

- **Priorité au contexte interne** :
  > Consulter d'abord le dépôt et sa documentation.
- **Sources officielles** :
  > Utiliser ensuite uniquement les documentations officielles pertinentes.
- **Restitution explicite** :
  > Indiquer les sources consultées et leur impact sur l'implémentation.

---

## ✅ Qualité après modification (obligatoire)

- **Gates finales obligatoires** :
  > Avant de clôturer toute intervention, exécuter `make check` puis `make ci`.
  > Corriger les défauts introduits et reporter toute gate indisponible avec sa
  > cause exacte.
- **Validation du code** :
  > Après toute modification, exécuter format, lint et tests pertinents.
  > Corriger les erreurs introduites avant de clôturer la tâche.
- **Happy path + erreurs** :
  > Tout comportement significatif doit couvrir le chemin nominal et les
  > chemins d'erreur attendus.
- **Mécaniser d'abord** :
  > Un geste ou une consigne qui revient devient un hook qui appelle un
  > script, sinon un script ; le texte ne vient qu'en dernier. Un script et un
  > hook ne s'oublient pas, un agent si.
- **Vérifier un test de régression contre le défaut** :
  > Un test de régression n'existe qu'après l'avoir vu **échouer** sur le code
  > fautif. Un test jamais vu rouge peut être vacant sans qu'on le sache.
- **Erreurs aux frontières** :
  > Aucune erreur technique "inconnue" ne traverse une frontière : elle doit
  > être traduite en message explicite et actionnable.
- **Responsabilité documentaire** :
  > Mettre à jour la documentation pour tout changement non trivial.
- **Breaking changes** :
  > Ne pas introduire de rupture de compatibilité sans validation explicite.

---

## 📚 Documentation

- **Lisibilité humaine** :
  > Utiliser un titre clair avec icône, un chapeau court, des paragraphes courts
  > et des sections facilement scannables.
- **Métadonnées obligatoires** :
  > Commencer chaque fichier Markdown de `docs/` par un front matter YAML
  > contenant `title`, `description` et `status` (le `README.md` et les
  > fichiers que GitHub affiche n'en portent pas).
- **Références canoniques** :
  > Utiliser des chemins internes depuis la racine du dépôt.
- **Documentation utile** :
  > Ne pas documenter les corrections triviales ni dupliquer une information.

### 🧭 Parcours de prise en main

**Lecture obligatoire** :

> Avant toute intervention, lire les documents suivants dans cet ordre.

1. `README.md` pour comprendre le besoin, le périmètre et les commandes ;
<!-- doc-links: ignore-next-line -->
2. l'index `docs/99_index` s'il existe, comme carte d'orientation du projet ;
3. le code et les tests concernés par la demande.

**Carte d'orientation** :

> Utiliser les index de documentation, s'ils existent, pour localiser les
> zones et fichiers pertinents avant d'agir.
> Ces index orientent l'exploration ; les fichiers sources restent la référence.


---

## 🔁 Méthode de travail

1. Lire le contexte, les règles et la documentation existante.
2. Vérifier les briques réutilisables avant de créer un nouvel élément.
3. Proposer des critères d'acceptation minimaux si le besoin est ambigu.
4. Implémenter au bon endroit sans changement de comportement annexe.
5. Valider le code puis aligner la documentation impactée.

## 🐳 Conventions Docker Compose

Lorsqu'un fichier Docker Compose est présent :

- déclarer `services`, puis chaque nom de service ;
- ordonner les clés d'un service ainsi : `image`, `container_name`, `init`,
  `command`, `environment`, `volumes`, `depends_on`, `healthcheck`, `env_file`,
  `ports`, `networks`, `cap_drop`, `security_opt`, `restart`, en omettant les
  clés inutiles ;
- écrire l'environnement sous forme de liste `- KEY=value` ;
- écrire les ports avec la syntaxe courte non quotée, toujours préfixée d'une
  adresse d'écoute : `- ${BIND_ADDRESS:-127.0.0.1}:HOST_PORT:CONTAINER_PORT`.
  Sans préfixe, Docker publie sur toutes les interfaces, par-dessus le
  pare-feu hôte ;
- conserver `restart` comme dernière clé du service.

## 🔎 Restitution après intervention (obligatoire)

Une fois le travail terminé, expliquer le chemin suivi pour que l'intervention
reste compréhensible :

1. les étapes réellement exécutées ;
2. les choix techniques structurants et leur justification ;
3. les validations réalisées et leurs éventuelles limites ;
4. ce que le résultat change concrètement pour la suite.

Cette restitution est une synthèse utile des décisions et des faits observables,
pas un journal brut ni une transcription du raisonnement interne.

## ☑️ Clôture

- **Couverture** :
  > Toutes les demandes explicites sont couvertes.
- **Non-régression** :
  > Aucun comportement non demandé ou breaking change n'est introduit.
- **Preuves** :
  > Les validations exécutées et leurs limites sont reportées.
- **Transparence** :
  > Les risques, effets de bord et dettes visibles sont signalés.
- **Proposition de commit** :
  > À la fin de chaque intervention, proposer sans l'exécuter un titre
  > Conventional Commit en anglais et un corps court résumant changements et
  > validations.

---

## 💡 Feedbacks & améliorations

- **Propositions utiles (optionnel)** :
  > L'agent peut proposer une amélioration prospective pertinente, sans
  > l'implémenter.
- **Complexité et gain** :
  > Chaque proposition doit indiquer une complexité et un gain attendu avec la
  > même échelle : `XS`, `S`, `M`, `L` ou `XL`.
- **Décision utilisateur** :
  > L'utilisateur choisit ensuite les améliorations à implémenter ou à ignorer.

---

## 📏 Options (obligatoire quand plusieurs choix)

- **Estimation homogène** :
  > Pour chaque option, indiquer la complexité et le gain attendu avec la même
  > échelle : `XS`, `S`, `M`, `L` ou `XL`.

---

## 🧱 Principes de conception

**Ordre de priorité** :

> POLA → Pareto → KISS → Explicit Over Implicit → Fail Fast → DRY → YAGNI →
> SOLID.

---

# 🧪 AGENTS - POC Rules

Ces règles complètent les règles globales pour un projet POC.

---

## 🎯 Périmètre

- **Simplicité démontrable** :
  > Privilégier l'architecture supportée la plus simple et immédiatement
  > lisible.
- **Dépendances pragmatiques** :
  > Les dépendances tierces sont autorisées lorsqu'elles accélèrent le besoin.
- **Architecture proportionnée** :
  > Ne pas introduire Clean Architecture, DDD ou CQRS par anticipation.
- **Abstractions justifiées** :
  > Créer une abstraction uniquement face à une duplication ou une complexité
  > réelle.
- **Limites explicites** :
  > Documenter clairement les limites et non-objectifs du projet.

---

## 🔁 Changements (obligatoire)

- **Validation structurelle** :
  > Tout changement structurel nécessite une validation explicite.
- **Processus léger** :
  > Aucun Change Request formel n'est requis.
- **Évolution maîtrisée** :
  > Aucun passage vers une architecture plus structurée ou un niveau MVP sans
  > demande explicite, hors le signal de passage que nomme la section
  > Évolution de l'architecture déclarée.

---

## ✅ Livraison

- **Point d'entrée stable** :
  > `make check-fast` doit rester le point d'entrée principal.
- **Comportements vérifiés** :
  > Tout comportement significatif doit tester le chemin nominal et les chemins
  > d'erreur attendus.
- **Erreurs actionnables** :
  > Les erreurs doivent être explicites, actionnables et gérées à la frontière
  > concernée.
- **Documentation scannable** :
  > Les documents doivent rester courts et lisibles rapidement.
- **Livrable autonome** :
  > Le livrable, ses limites et ses validations doivent être compréhensibles
  > sans connaître les échanges ayant précédé son développement.

---

# 🍺 AGENTS - Homebrew Tap Rules

Ces règles s'appliquent à toute intervention sur les formules du tap.

---

## 🧩 Conventions

- **Une formule = un virtualenv Python** :
  > Utiliser `include Language::Python::Virtualenv` et
  > `virtualenv_install_with_resources` ; un autre mode d'installation est une
  > décision à documenter.
- **Ressources générées** :
  > Ne jamais écrire ni éditer à la main un bloc `resource` ; le régénérer par
  > `brew update-python-resources <formule>`. La stanza `pypi_packages` nomme le
  > paquet résolu, extras compris : la modifier si les extras changent.
- **Test qui prouve l'installation** :
  > Le bloc `test do` exécute la commande installée et vérifie la version. Il
  > prouve qu'un extra est installé en important un module du virtualenv qui
  > charge cet extra (`import qbit_ops.tui.app`), pas par `--help` : le CLI
  > importe l'extra à la demande. Il lance `pip check` pour une dépendance
  > manquante ou incompatible, sans lancer d'interface (`brew test` n'a pas de
  > TTY).
- **Style de Homebrew** :
  > `brew style` fixe le formatage ; ne pas le contourner par une exception
  > RuboCop sans la justifier à côté.
- **Un seul nom de formule par fichier** :
  > Le nom du fichier, la classe Ruby et la commande installée suivent le même
  > nom ; la classe est le nom en CamelCase (`my-tool` donne `MyTool`).

---

## 🧪 Tests & qualité

- **Syntaxe sans Homebrew** :
  > `make syntax` doit rester utilisable sans `brew` ; il échoue si `Formula/`
  > est vide.
- **Contrôles complets** :
  > `make check` saute `brew style` et `brew audit` en le disant quand `brew`
  > manque ; `make ci` exige Homebrew et installe puis teste chaque formule.
- **Assertions négatives** :
  > Affirmer aussi ce qui ne doit PAS être installé (un exécutable parasite lié
  > dans `bin`, une dépendance non voulue).
- **Tooling homogène** :
  > Utiliser Homebrew via les commandes Make.

---

## 🌐 Sources officielles

**Priorité des sources** :

> En complément du dépôt, utiliser uniquement la documentation officielle de
> Homebrew (Formula Cookbook, Python for Formula Authors).

---

# 🔒 AGENTS - Repository Rules

Ces règles s'appliquent à la sécurité du dépôt et à ses automatismes.

---

## 🛡️ Sécurité

- **Secrets** :
  > `make secrets` (gitleaks, `.gitleaks.toml`) cherche les secrets commités ;
  > il tourne dans `make ci`. Ne jamais silencer une trouvaille sans la
  > justifier dans `.gitleaksignore`. En CI, gitleaks lit tout l'historique de
  > toutes les branches : un ancien secret fait échouer la CI jusqu'à son
  > retrait de l'historique ou une entrée `.gitleaksignore`.
- **Dépendances** :
  > Ce dépôt ne verrouille aucune dépendance : `make vulns` n'a rien à scanner
  > et le dit.
- **Analyse statique** :
  > `make sast` signale sans bloquer ; `SAST_STRICT=1` rend les trouvailles
  > bloquantes. Les règles sont téléchargées au scan et épinglées dans le
  > `Makefile` : ne jamais les recopier dans le dépôt.
- **Signalement** :
  > `SECURITY.md` décrit le signalement privé d'une faille. Ne jamais ouvrir
  > d'issue publique pour un problème de sécurité.

## 🔀 Forge

- **Pull request obligatoire** :
  > Rien ne se pousse sur `main` : une branche, une pull request, puis la
  > fusion. Le ruleset « Protect main » interdit aussi la suppression de la
  > branche et le push non fast-forward.
- **Fusion par rebase seulement** :
  > Le dépôt n'autorise que la fusion par rebase : l'historique de `main` reste
  > linéaire, chaque commit de la branche y arrive tel quel.
- **Trois checks requis** :
  > « Ruby syntax », « Homebrew style » et « Install and test », les trois jobs
  > de `.github/workflows/ci.yml`. Renommer un de ces jobs bloque toute
  > fusion tant que le ruleset n'est pas changé.
- **Sujets de commit sans carte** :
  > Le tap n'a pas de backlog : un sujet ne porte pas de numéro de carte
  > (`policies/commit-subject.toml`).

## 🤖 Renovate

- **Versions d'outils** :
  > Une version d'outil du `Makefile` précédée d'un commentaire `# renovate:`
  > est mise à jour par Renovate (`renovate.json`). Ajouter ce commentaire à
  > toute nouvelle version d'outil épinglée.
