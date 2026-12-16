# Troubleshooting : lab supply chain « zéro confiance »

Treize incidents rencontrés pendant l'accompagnement en visio (12, 15 et 16 octobre 2026). Les commandes ont été exécutées par le candidat sur sa VM Kali ; le diagnostic s'est fait à partir de ses messages d'erreur et de ses captures d'écran.

Le champ **Statut** indique si la correction a été confirmée par un résultat vu en session.

---

## 1. Minikube et kubectl introuvables

- **Symptôme** : `kubectl` affiche « Couldn't get the correct server API group list … did you specify the right host or port ? » puis `minikube: not found`.
- **Diagnostic** : `minikube status`, `minikube version`, `uname -m` (réponse `x86_64`, donc amd64).
- **Cause racine** : Minikube et kubectl n'étaient pas installés. Sans cluster ni contexte, kubectl vise `localhost:8080` par défaut.
- **Correction** : installation des binaires amd64 (`curl` puis `sudo install`), voir l'étape 0 du README.
- **Statut** : confirmé (Minikube v1.39.0 visible sur une capture ultérieure).
- **Leçon retenue** : l'erreur `localhost:8080 refused` signifie « pas de cluster », pas « kubectl cassé ». Vérifier d'abord que les outils existent avec `which`.

## 2. Minikube refuse de démarrer : `docker` est une émulation podman

- **Symptôme** : capture de la VM : message « Emulate Docker CLI using podman », puis `Exiting due to PROVIDER_DOCKER_VERSION_EXIT_125`.
- **Diagnostic** : `docker ps`, `docker version`, lecture du message d'émulation.
- **Cause racine** : le paquet `podman-docker` installe un faux binaire `docker` qui redirige vers podman. Minikube y lit une version invalide.
- **Correction** :
  ```bash
  sudo apt remove -y podman-docker
  sudo apt update
  sudo apt install -y docker.io
  sudo systemctl enable --now docker
  sudo usermod -aG docker $USER
  newgrp docker
  docker version
  ```
- **Statut** : confirmé (docker 28.5.2+dfsg4 relevé ; Minikube démarré ensuite).
- **Leçon retenue** : un message de la CLI vaut toujours plus que le code d'erreur. Lire la première ligne affichée.

## 3. VM sous-dimensionnée

- **Symptôme** : `free -h` : 3,8 Gio de RAM au total, 1,6 Gio utilisés, 2,3 Gio disponibles, swap de 4 Gio, alors que Minikube tournait déjà.
- **Diagnostic** : `nproc`, `free -h`, `df -h /`.
- **Cause racine** : VM trop petite pour Minikube, Kyverno et les outils prévus ensuite (Falco, Wazuh).
- **Correction** : démarrage allégé `minikube delete --all --purge` puis `minikube start --driver=docker --cpus=2 --memory=2200` ; ensuite, VM éteinte et RAM augmentée dans l'hyperviseur (7,8 Gio au total, 5,7 Gio libres relevés).
- **Statut** : confirmé pour le démarrage allégé et pour la RAM.
- **Leçon retenue** : dimensionner la VM avant le lab, et éteindre complètement la VM (pas de veille) pour que le changement s'applique.

## 4. Après redémarrage de la VM : démon Docker arrêté et contexte kubectl périmé

- **Symptôme** : `Exiting due to PROVIDER_DOCKER_NOT_RUNNING … Cannot connect to the Docker daemon at unix:///var/run/docker.sock` ; `kubectl` : `dial tcp 192.168.49.2:8443: connect: no route to host`. Le message `zsh: corrupt history file` apparaît aussi (sans gravité).
- **Diagnostic** : `systemctl status docker`, `docker ps`, `kubectl config current-context`.
- **Cause racine** : démon Docker non démarré ; le kubeconfig pointait vers l'ancien cluster arrêté (`192.168.49.2`).
- **Correction** :
  ```bash
  sudo systemctl enable --now docker
  minikube delete
  minikube start --driver=docker --cpus=4 --memory=4144
  minikube update-context
  kubectl config use-context minikube
  ```
- **Statut** : la relance a révélé l'incident n°5 ; le démarrage final avec 4 CPU / 4144 Mo n'a pas été confirmé.
- **Leçon retenue** : après un redémarrage, vérifier dans l'ordre Docker, puis Minikube, puis le contexte kubectl.

## 5. `DOCKER_HOST` pointe vers le socket de podman

- **Symptôme** : `Cannot connect to the Docker daemon at unix:///run/user/1000/podman/podman.sock` (Minikube le 12/10, `docker pull` le 15/10). Sur la capture du 16/10, `env` contient `DOCKER_HOST=unix:///run/user/1000/podman/podman.sock`.
- **Diagnostic** :
  ```bash
  env | grep -i -E "docker|podman"
  which docker              # /usr/bin/docker
  docker context ls         # default * → unix:///var/run/docker.sock
  systemctl status docker   # active (running)
  grep -rn "podman" ~/.zshrc ~/.zprofile ~/.profile ~/.bashrc /etc/environment
  ```
  Le vrai démon tournait, le contexte était correct, et la recherche dans les fichiers de configuration n'a rien trouvé.
- **Cause racine** : variable d'environnement `DOCKER_HOST` héritée de la session, qui détourne le client Docker vers podman. **Origine exacte non identifiée.**
- **Correction** :
  ```bash
  unset DOCKER_HOST                                  # immédiat, par terminal
  echo 'unset DOCKER_HOST' >> ~/.zshrc               # persistance proposée
  systemctl --user disable --now podman.socket podman.service
  systemctl --user unset-environment DOCKER_HOST
  ```
- **Statut** : contournement par `unset` proposé ; la persistance après ouverture d'un nouveau terminal n'a pas été confirmée.
- **Leçon retenue** : un client qui parle au mauvais démon se repère avec `env`, pas avec `systemctl`.

## 6. GitHub ne détecte pas le workflow (404 et redirection vers `actions/new`)

- **Symptôme** : l'onglet *Actions* redirige vers `actions/new` ; l'URL `…/tree/main/.github/workflows` renvoie 404 alors que `…/tree/main/app/.github/workflows` s'ouvre.
- **Diagnostic** :
  ```bash
  find . -name "build-sign.yml" -not -path "./.git/*"
  git ls-files
  ```
  `git ls-files` montrait `app/.github/workflows/build-sign.yml`.
- **Cause racine** : le dossier `.github` avait été créé dans `app/` (commande lancée depuis ce dossier). GitHub ne lit les workflows qu'à la racine du dépôt.
- **Correction** :
  ```bash
  mkdir -p .github/workflows
  git mv app/.github/workflows/build-sign.yml .github/workflows/build-sign.yml
  rm -rf app/.github
  git add -A && git commit -m "fix(ci): workflow à la racine" && git push -u origin main
  ```
- **Statut** : confirmé indirectement (pipeline vert déclaré le 16/10).
- **Leçon retenue** : toujours vérifier `pwd` avant `mkdir`, et contrôler `git ls-files` avant de chercher ailleurs.

## 7. Confusion de pseudo GitHub (404, `denied`)

- **Symptôme** : 404 sur l'onglet *Actions* ; `docker pull` : `denied`.
- **Diagnostic** : `git remote -v`, ouverture de l'URL réelle dans le navigateur.
- **Cause racine** : plusieurs graphies différentes du pseudo utilisées successivement dans les URL et les commandes, dont une seule correspondait au vrai compte.
- **Correction** : `git remote set-url origin https://github.com/COMPTE_GITHUB/zt-supply-chain.git` puis `export GH_USER=COMPTE_GITHUB`.
- **Statut** : confirmé (`git remote -v` correct ; pipeline vert ensuite).
- **Leçon retenue** : ne jamais retaper un pseudo ; le copier depuis `git remote -v`. Les noms d'image GHCR sont en minuscules.

## 8. Push rejeté : jeton sans le droit `workflow`

- **Symptôme** :
  ```
  ! [remote rejected] main -> main (refusing to allow a Personal Access Token to
  create or update workflow `.github/workflows/build-sign.yml` without `workflow` scope)
  ```
- **Diagnostic** : lecture du message ; vérification du contenu avec `git ls-files`.
- **Cause racine** : le jeton d'accès n'avait pas le scope `workflow`, obligatoire pour créer ou modifier un fichier sous `.github/workflows/`.
- **Correction** : jeton *classic* avec `repo` et `workflow`, ou jeton *fine-grained* (permissions *Contents* et *Workflows* en lecture/écriture, ajoutées une par une), ou clé SSH :
  ```bash
  ssh-keygen -t ed25519 -C "kali-zt" -f ~/.ssh/id_ed25519 -N ""
  git remote set-url origin git@github.com:COMPTE_GITHUB/zt-supply-chain.git
  ssh -T git@github.com
  git credential reject <<EOF
  protocol=https
  host=github.com
  EOF
  ```
  Difficulté rencontrée : l'interface du jeton n'acceptait qu'une case à la fois.
- **Statut** : push abouti (pipeline vert).
- **Leçon retenue** : pousser un workflow demande un droit spécifique. Ne jamais coller un jeton dans un chat ni le montrer en partage d'écran.

## 9. `gh` (CLI GitHub) introuvable

- **Symptôme** : `Unable to locate package gh`.
- **Diagnostic** : `sudo apt update` puis nouvelle tentative.
- **Cause racine** : paquet absent des dépôts configurés sur la VM.
- **Correction** : contournement sans `gh` : dépôt créé sur le site GitHub, puis `git remote add` et `git push` avec un jeton (voir n°8).
- **Statut** : contournement appliqué ; `gh` non installé.
- **Leçon retenue** : prévoir une voie de repli quand un outil de confort manque.

## 10. `docker pull` : `invalid reference format`

- **Symptôme** : `invalid reference format`. Capture : `echo "[$GH_USER]"` affiche `[]`, puis la commande `export $GH_USER` liste toutes les variables.
- **Diagnostic** : `echo "[$GH_USER]"`, lecture de la capture.
- **Cause racine** : variable `GH_USER` vide (non persistante d'un terminal à l'autre) et erreur de syntaxe `export $GH_USER` au lieu de `export GH_USER=valeur`. Docker recevait `ghcr.io//zt-app`.
- **Correction** : `export GH_USER=COMPTE_GITHUB` (sans `$`), ou pseudo écrit en dur ; persistance avec `echo 'export GH_USER=COMPTE_GITHUB' >> ~/.zshrc`.
- **Statut** : non confirmé : le dernier `echo` relevé affichait encore `[]`.
- **Leçon retenue** : le `$` sert à lire une variable, pas à la définir.

## 11. Commandes collées absorbées par `sudo`, guillemet non fermé (`dquote>`)

- **Symptôme** : après `sudo apt install -y jq`, les commandes collées en dessous (`chmod`, `./scripts/audit-image.sh`) ne s'exécutent pas ; l'invite `dquote>` apparaît après `./scripts/audit-image.sh nginx:latest`.
- **Diagnostic** : lecture de la sortie du terminal.
- **Cause racine** : collage multi-lignes pendant l'invite du mot de passe sudo ; guillemet non fermé dans une commande collée.
- **Correction** : `Ctrl+C`, puis relancer les commandes une par une, tapées à la main.
- **Statut** : le test `nginx:latest` n'a pas été rejoué en session.
- **Leçon retenue** : en accompagnement, donner les commandes une par une, surtout celles qui demandent un mot de passe.

## 12. Devin CLI : `devin not found`

- **Symptôme** : `devin not found` ; `curl: (6) Could not resolve host: cli.devin.sh` ; `which devin.sh` ne renvoie rien.
- **Diagnostic** : `ls`, `ls -la install-devin.sh`, `which devin`.
- **Cause racine** : faute de frappe dans le domaine (`.sh` au lieu de `.ai`), puis script téléchargé mais jamais exécuté, et recherche d'un binaire nommé `devin.sh`.
- **Correction** :
  ```bash
  curl -fsSL https://cli.devin.ai/install.sh -o install-devin.sh
  bash install-devin.sh
  source ~/.zshrc
  which devin
  ```
- **Statut** : confirmé (`/home/candidat/.local/bin/devin`).
- **Leçon retenue** : télécharger un script ne l'installe pas. Le lire avant de l'exécuter.

## 13. Rapport d'audit incohérent

- **Symptôme** : dans `reports/audit-2026-10-16.md`, le champ *Digest* contient un tag de signature (`…sha256-….sig`), le nombre de paquets vaut 0 alors que la vérification SBOM est OK, et le nom d'image affiché contient un pseudo GitHub différent de celui du compte.
- **Diagnostic** : lecture du rapport et de la sortie du script.
- **Cause racine** : **non diagnostiquée**. Hypothèses à vérifier : digest lu dans le mauvais champ de la sortie de `cosign verify` ; contenu de l'attestation encodé en base64 non décodé avant le comptage ; pseudo mal recopié dans la capture ou dans le script.
- **Correction** : prompt de correction fourni à Devin (digest réel `sha256:…`, décodage base64 puis comptage avec `jq`, vérification du pseudo, code de sortie non nul en cas d'échec). Application et test non relevés.
- **Statut** : non résolu.
- **Leçon retenue** : un « OK » n'a de valeur que si le script est testé sur un cas qui doit échouer (ici `nginx:latest`) et si les champs du rapport sont plausibles.
