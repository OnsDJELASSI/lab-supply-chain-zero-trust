# Supply chain « zéro confiance » : build signé, SBOM et contrôle d'admission Kubernetes

> **Résumé.** Lab DevSecOps guidé : un pipeline GitHub Actions construit une image conteneur, la signe (Cosign keyless) et lui attache son SBOM.
> Un contrôle d'admission Kyverno sur Minikube doit refuser toute image qui n'est pas prouvée par ce pipeline.
> Réalisé par un candidat sur sa VM Kali, accompagné à distance en visio. **État : pipeline vert, signature et SBOM vérifiés ; contrôle d'admission et démo à finaliser.**

| | |
|---|---|
| **Statut** | En cours : cœur du pipeline validé, contrôle d'admission Kyverno non validé |
| **Période des échanges** | 12, 15 et 16 octobre 2026 |

---

## 1. Contexte et objectifs pédagogiques

Principe du lab : **aucune image non prouvée ne doit pouvoir tourner dans le cluster.**

Objectifs visés (à valider ou corriger) :

- Construire un pipeline CI qui produit une image, son SBOM et sa signature.
- Comprendre la signature **keyless** (identité OIDC de GitHub Actions, Sigstore).
- Vérifier une signature et une attestation SBOM avec Cosign.
- Poser un contrôle d'admission Kyverno qui n'accepte que les images signées par le pipeline.
- Diagnostiquer les pannes d'environnement (Docker, Minikube, authentification GitHub, CI).

Idées écartées au départ : pipeline qui se répare seul (EPSS / CISA KEV), pipeline avec leurres (honeytokens, Falco, Wazuh).

## 2. Architecture

```mermaid
flowchart LR
  C["Candidat<br/>VM Kali"] -->|git push main| GH["Depot GitHub<br/>zt-supply-chain"]
  GH --> GA["GitHub Actions<br/>workflow build-sign"]
  GA -->|push image| R[("GHCR<br/>zt-app")]
  GA -->|signature keyless + attestation SBOM| R
  GA -. identite OIDC .-> S["Sigstore<br/>Fulcio / Rekor"]
  R -->|cosign verify| A["Script audit-image.sh"]
  R -->|admission des Pods| K["Kyverno<br/>Minikube, namespace prod"]
```

### Machines, outils et versions relevées

| Élément | Rôle | Détail relevé dans la session |
|---|---|---|
| Poste du candidat | Hôte de la VM | Windows ; hyperviseur Oracle VirtualBox |
| VM Kali | Poste de travail | kali-rolling, amd64 ; RAM 3,8 Gio au départ puis 7,8 Gio |
| Docker | Moteur de conteneurs | docker.io 28.5.2+dfsg4 |
| Minikube | Cluster Kubernetes local | v1.39.0, driver `docker` ; démarrage confirmé avec `--cpus=2 --memory=2200` |
| Helm | Installation de Kyverno | v3.22.0 (lu sur une capture) |
| Kyverno | Contrôle d'admission | Installation par Helm (étape 2) |
| Cosign | Signature / vérification | v3.1.3 |
| GitHub Actions | CI | runner `ubuntu-latest` |
| GHCR | Registre d'images | `ghcr.io/<compte>/zt-app` |
| Devin CLI | Agent de code local | installé sur Kali (`~/.local/bin/devin`) |
| Visio | Accompagnement | Google Meet, partage d'écran du candidat |

## 3. Prérequis

- VM Linux (Kali) avec au moins 4 Go de RAM libres pour Minikube seul ; 8 Go conseillés (7,8 Gio dans ce lab).
- Compte GitHub, dépôt public, GitHub Actions activé.
- Accès internet depuis la VM (GitHub, GHCR, Sigstore).
- Docker (le vrai, pas l'émulation podman), Minikube, kubectl, Helm, Cosign.

## 4. Description détaillée, étape par étape

> Légende : ✅ confirmé par un résultat vu en visio · ⚠️ commandes fournies, résultat non relevé · ⏳ à faire

### Étape 0 : outils de base ✅

```bash
uname -m   # x86_64 attendu (amd64)

# Minikube
curl -LO https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
sudo install minikube-linux-amd64 /usr/local/bin/minikube
rm minikube-linux-amd64
minikube version

# kubectl
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl
rm kubectl
kubectl version --client

# Helm
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
helm version
```

Ces blocs installent les trois outils en ligne de commande. Voir aussi l'incident n°1 du `troubleshooting.md`.

### Étape 0 bis : le vrai Docker ✅

Sur la VM, la commande `docker` était une émulation podman (paquet `podman-docker`).

```bash
sudo apt remove -y podman-docker
sudo apt update
sudo apt install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker $USER
newgrp docker
docker version
docker ps
```

### Étape 1 : cluster Minikube ✅ (démarrage) / ⚠️ (suite)

```bash
minikube delete --all --purge
minikube start --driver=docker --cpus=2 --memory=2200
kubectl get nodes
kubectl create namespace prod
```

Le démarrage de Minikube avec 2 CPU et 2200 Mo a été confirmé. La sortie de `kubectl get nodes` et la création du namespace `prod` n'ont pas été relevées.

### Étape 2 : Kyverno ⚠️

```bash
helm repo add kyverno https://kyverno.github.io/kyverno/
helm repo update
helm install kyverno kyverno/kyverno -n kyverno --create-namespace
kubectl get pods -n kyverno
```

### Étape 3 : application et Dockerfile ✅

`app/app.py` :

```python
from http.server import BaseHTTPRequestHandler, HTTPServer

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Hello, supply chain zero trust!")

HTTPServer(("", 8080), H).serve_forever()
```

`app/Dockerfile` :

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY app.py .
USER 1000
EXPOSE 8080
CMD ["python", "app.py"]
```

### Étape 4 : workflow GitHub Actions ✅

Le fichier doit se trouver à la **racine** du dépôt : `.github/workflows/build-sign.yml` (voir incident n°6).

```yaml
name: build-sign
on:
  push:
    branches: [main]

permissions:
  contents: read
  packages: write
  id-token: write      # indispensable pour la signature keyless

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Nom d'image en minuscules
        run: echo "IMAGE=ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/zt-app" >> $GITHUB_ENV

      - uses: docker/setup-buildx-action@v3

      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - id: build
        uses: docker/build-push-action@v6
        with:
          context: ./app
          push: true
          provenance: false
          tags: ${{ env.IMAGE }}:latest

      - uses: sigstore/cosign-installer@v3

      - name: Signer l'image
        run: cosign sign --yes ${IMAGE}@${{ steps.build.outputs.digest }}

      - name: Générer le SBOM
        uses: anchore/sbom-action@v0
        with:
          image: ${{ env.IMAGE }}@${{ steps.build.outputs.digest }}
          format: spdx-json
          output-file: sbom.spdx.json

      - name: Attacher le SBOM signé
        run: |
          cosign attest --yes --type spdxjson \
            --predicate sbom.spdx.json \
            ${IMAGE}@${{ steps.build.outputs.digest }}
```

### Étape 5 : dépôt GitHub et push ✅

```bash
git init -b main
git config --global user.name "NOM"
git config --global user.email "email@exemple.com"
git add -A
git commit -m "feat(ci): app et pipeline signé"
git remote add origin https://github.com/COMPTE_GITHUB/zt-supply-chain.git
git push -u origin main
```

Authentification : jeton d'accès avec les droits `repo` et `workflow` (ou jeton fine-grained avec *Contents* et *Workflows* en lecture/écriture), ou clé SSH. Voir l'incident n°8.

Rendre ensuite le package public : GitHub → Packages → `zt-app` → Package settings → Change visibility → Public.

### Étape 6 : vérification de la signature ✅ (via le script d'audit)

```bash
curl -O -L "https://github.com/sigstore/cosign/releases/latest/download/cosign-linux-amd64"
sudo install cosign-linux-amd64 /usr/local/bin/cosign
rm cosign-linux-amd64
cosign version

export GH_USER=COMPTE_GITHUB_EN_MINUSCULES
cosign verify ghcr.io/$GH_USER/zt-app:latest \
  --certificate-identity-regexp "https://github.com/$GH_USER/zt-supply-chain/.*" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

La vérification manuelle avec sortie JSON n'a pas été relevée ; la vérification par le script d'audit (étape 9) a renvoyé OK.

### Étape 7 : policy Kyverno ⏳ (non appliquée à ce jour)

`policy-verify.yaml` :

```yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: verify-signed-images
spec:
  validationFailureAction: Enforce
  webhookTimeoutSeconds: 30
  rules:
    - name: verify-cosign-keyless
      match:
        any:
          - resources:
              kinds: [Pod]
              namespaces: [prod]
      verifyImages:
        - imageReferences: ["*"]
          mutateDigest: true
          required: true
          attestors:
            - entries:
                - keyless:
                    subject: "https://github.com/COMPTE_GITHUB/zt-supply-chain/.github/workflows/*"
                    issuer: "https://token.actions.githubusercontent.com"
                    rekor:
                      url: https://rekor.sigstore.dev
```

```bash
kubectl apply -f policy-verify.yaml
kubectl get clusterpolicy
```

### Étape 8 : démonstration `bad` / `good` ⏳

```bash
# Image non signée : doit être rejetée
kubectl run bad --image=nginx:latest -n prod

# Image signée par le pipeline : doit être acceptée
kubectl run good --image=ghcr.io/$GH_USER/zt-app:latest -n prod
kubectl get pods -n prod
```

Résultat attendu : rejet de `bad` par Kyverno, pod `good` en `Running`. **Non réalisé à ce jour.**

### Étape 9 : Devin CLI et script d'audit ✅ (partiel)

Installation de l'agent de code local sur la VM :

```bash
curl -fsSL https://cli.devin.ai/install.sh -o install-devin.sh
less install-devin.sh        # relecture du script avant exécution
bash install-devin.sh
source ~/.zshrc
which devin                  # /home/candidat/.local/bin/devin
cd ~/zt-supply-chain
git checkout -b devin-audit
devin
```

Prompt fourni pour générer `scripts/audit-image.sh` : vérification de la signature, vérification de l'attestation SBOM, rapport Markdown daté dans `reports/`, code de sortie non nul en cas d'échec.

Utilisation :

```bash
sudo apt install -y jq
chmod +x scripts/audit-image.sh
./scripts/audit-image.sh
cat reports/audit-*.md
./scripts/audit-image.sh nginx:latest   # test négatif, non conclu
```

Sortie observée sur l'image du lab :

```
Vérification de la signature... OK
Vérification de l'attestation SBOM... OK
Rapport généré : ./scripts/../reports/audit-2026-10-16.md
code de sortie : 0
```

## 5. Vérifications

| Étape | Comment valider | Résultat relevé |
|---|---|---|
| Docker | `docker version` affiche Client et Server, sans le message « Emulate Docker CLI using podman » | Version 28.5.2+dfsg4 relevée |
| Minikube | `minikube start` aboutit, `kubectl get nodes` montre `Ready` | Démarrage confirmé |
| Kyverno | Pods du namespace `kyverno` en `Running` | Non relevé |
| Pipeline | Onglet *Actions* : run `build-sign` vert | Vert (déclaré le 16/10) |
| Signature et SBOM | `cosign verify` / `audit-image.sh` | OK / OK sur l'image du lab |
| Policy | `kubectl get clusterpolicy` : `READY: True` | Non appliquée |
| Démo | `bad` rejeté, `good` accepté | Non réalisée |

## 6. Mesures d'avancement

- [x] Choix du projet parmi trois idées
- [x] Docker réparé (podman-docker retiré, docker.io installé)
- [x] Minikube installé et démarré (2 CPU, 2200 Mo)
- [x] VM redimensionnée (3,8 Gio → 7,8 Gio de RAM)
- [x] Application, Dockerfile et workflow écrits
- [x] Dépôt GitHub créé, workflow à la racine, push réussi
- [x] Pipeline GitHub Actions vert
- [x] Signature Cosign et attestation SBOM vérifiées (script d'audit : OK / OK)
- [x] Devin CLI installé sur la VM
- [ ] Cluster Minikube redémarré et validé après redimensionnement de la VM
- [ ] Kyverno installé et pods `Running` (commandes fournies, résultat non relevé)
- [ ] Policy Kyverno appliquée
- [ ] Démo `bad` / `good` avec captures
- [ ] Test négatif `nginx:latest` du script d'audit
- [ ] Correction du rapport d'audit (digest, nombre de paquets, pseudo affiché)
- [ ] Protection de la branche `main` (recommandée, non confirmée)
- [ ] Extensions optionnelles : Trivy dans le pipeline, règle Kyverno sur l'attestation SBOM, Falco puis Wazuh

Points ouverts relevés dans le rapport d'audit du 16/10 : le champ *Digest* contient le tag de signature (`...sig`), le nombre de paquets du SBOM vaut 0 malgré un résultat OK, et le nom d'image affiché comporte un pseudo GitHub différent de celui du compte. Ces trois points sont à diagnostiquer.

## 7. Mon rôle dans le projet

- **Conception** du lab : choix du scénario, découpage en étapes, rédaction des commandes et des fichiers.
- **Accompagnement à distance** en visio : envoi des commandes, observation du partage d'écran du candidat.
- **Diagnostic et correction en direct** : lecture des erreurs, correction des commandes, relance par le candidat.
- Les commandes ont été **exécutées par le candidat sur sa propre machine**, pas par moi.

## 8. Compétences démontrées

- Conception d'un lab DevSecOps de bout en bout (CI, signature, SBOM, admission control)
- Sécurisation d'une chaîne d'approvisionnement logicielle : Sigstore / Cosign keyless, SBOM SPDX
- GitHub Actions : permissions minimales, OIDC, registre GHCR
- Kubernetes : Minikube, Helm, Kyverno (policies `verifyImages`)
- Diagnostic Linux et conteneurs : conflit Docker / podman, variables d'environnement, droits
- Gestion de l'authentification Git : jetons (scopes), SSH
- Encadrement technique à distance et documentation d'incidents

## 9. Arborescence du dépôt du candidat

```
zt-supply-chain/
├── app/
│   ├── app.py
│   └── Dockerfile
├── .github/workflows/build-sign.yml
├── scripts/audit-image.sh
├── reports/audit-AAAA-MM-JJ.md
├── policy-verify.yaml          (à ajouter après validation)
├── README.md
├── troubleshooting.md
└── CHANGELOG.md
```
