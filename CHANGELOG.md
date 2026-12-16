# Changelog

Évolution du lab « supply chain zéro confiance », classée par date. Format inspiré de *Keep a Changelog*.

## 2026-11-25

### Ajouté
- Dossier de documentation : `README.md`, `troubleshooting.md`, `CHANGELOG.md`.

## 2026-10-16

### Ajouté
- Pipeline GitHub Actions `build-sign` confirmé vert.
- Installation de Devin CLI sur la VM Kali.
- Script `scripts/audit-image.sh` (branche `devin-audit`) : vérification de la signature et de l'attestation SBOM, rapport Markdown. Résultat sur l'image du lab : OK / OK.

### Corrigé
- Erreur `invalid reference format` : variable `GH_USER` vide et syntaxe `export` erronée.
- Origine du détournement vers le socket podman identifiée comme variable `DOCKER_HOST` visible dans `env`.

### Connu
- Rapport d'audit : digest incorrect, nombre de paquets à 0, pseudo différent affiché.

## 2026-10-15

### Ajouté
- Dépôt GitHub `zt-supply-chain` et push du code.

### Corrigé
- Workflow déplacé de `app/.github/workflows/` vers `.github/workflows/` à la racine : GitHub le détecte.
- Pseudo GitHub unifié et URL du dépôt corrigée.
- Push rejeté faute de scope `workflow` sur le jeton : nouvelle authentification (jeton avec droits suffisants ou SSH).

## 2026-10-12

### Ajouté
- Choix du projet parmi trois idées (supply chain zéro confiance retenue) et plan en six étapes.
- Installation de Minikube, kubectl et Helm.
- Docker remplacé par le vrai `docker.io` (suppression de `podman-docker`).
- Cluster Minikube démarré (2 CPU, 2200 Mo).
- RAM de la VM portée de 3,8 Gio à 7,8 Gio.
- Dépôt Git local initialisé ; application, Dockerfile et workflow rédigés.

### Corrigé
- Échecs de démarrage de Minikube liés à l'émulation podman et à l'arrêt du démon Docker après redémarrage de la VM.
