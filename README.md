# Two-Tier Cloud Native Web Application (MEPG2W)

Két-rétegű webalkalmazás Kubernetes környezetben Nginx reverse proxy frontenddel, Python Flask backenddel, különálló terhelésgenerátorral, Horizontal Pod Autoscaling (HPA) automatikus skálázással és Helm chart csomagolással.

- **Neptun-kód / Namespace:** `MEPG2W` (`mepg2w`)
- **Docker Hub image (public):** `sdanpal/python-homework` (`1.0` és `2.0` tagek)
- **Klaszter környezet:** Lokális `minikube v1.38.1` (Docker driver, `--cpus=2 --memory=4096`, `metrics-server:v0.8.1` addon) Arch Linux rendszeren. *(Megjegyzés: a közös egyetemi klaszteren a `node-1`–`node-4` csomópontok beteltek — `FailedScheduling: 4 Insufficient cpu, 1 Too many pods` —, ezért a 10.3. pont alapján saját lokális Kubernetes klaszteren hajtottam végre a feladatot.)*

---

## 1. Application overview

Az alkalmazás három együttműködő komponensből áll, amelyek mind a `mepg2w` névtérben futnak:

1. **Nginx frontend (`nginx-frontend`):** A hivatalos `nginx:alpine` image-et használja. ConfigMapből csatolt HTML felületet (`index.html`) szolgál ki, és reverse proxyként továbbítja a `/api/` és `/health` kéréseket a backend Service felé. Külső elérését `NodePort` típusú Service (`30969`) biztosítja.
2. **Python backend (`python-backend`):** Egyedi Python Flask alkalmazás (`APP_MODE=server`), amely 2 kezdeti replikával indul és `ClusterIP` Service-en (`5000`) keresztül érhető el a klaszteren belül. Négy végpontot biztosít:
   - `GET /api/message` – JSON üzenet visszaadása.
   - `GET /api/info` – dinamikus konténer `hostname` és `version` visszaadása (a terheléselosztás igazolásához).
   - `GET /api/compute?seconds=N` – CPU-intenzív prímszám-számítás (maximum 15 másodpercig).
   - `GET /health` – HTTP `200` válasz a Kubernetes `readinessProbe` és `livenessProbe` ellenőrzéseihez.
3. **Python load generator (`python-load-generator`):** Ugyanazt a `sdanpal/python-homework` Docker image-et futtatja `APP_MODE=load-generator` módban. A `load-generator-config` ConfigMapból beolvasott paraméterekkel, `ThreadPoolExecutor` segítségével párhuzamos HTTP kéréseket küld közvetlenül a `python-backend` Service `/api/compute` végpontjára, generálva a HPA teszteléséhez szükséges CPU-terhelést.

### Projektstruktúra

```text
.
├── python-app/
│   ├── app.py
│   ├── Dockerfile
│   └── requirements.txt
├── nginx/
│   ├── index.html
│   └── nginx.conf
├── k8s/
│   ├── python-backend.yaml
│   ├── nginx-frontend.yaml
│   ├── load-generator.yaml
│   └── python-hpa.yaml
├── helm/webapp/
│   ├── Chart.yaml
│   ├── values.yaml
│   ├── README.md
│   └── templates/
│       ├── python-deployment.yaml
│       ├── python-service.yaml
│       ├── python-hpa.yaml
│       ├── nginx-configmap.yaml
│       ├── nginx-deployment.yaml
│       ├── nginx-service.yaml
│       ├── load-generator-configmap.yaml
│       └── load-generator-deployment.yaml
├── screenshots/
├── deploy.sh
├── README.txt
└── README.md
```

---

## 2. Architecture

Az összes alkalmazás-erőforrás a `mepg2w` névtérben fut, a komponensek közötti kommunikáció pedig kizárólag Kubernetes Service DNS-neveken keresztül történik (beégetett Pod IP-címek nélkül):

```text
                 Böngésző / curl (külső kliens)
                               │
                     HTTP :<node-ip>:30969
                               ▼
                 ┌───────────────────────────┐
                 │  Service: nginx-frontend  │
                 │   (NodePort: 80 → 30969)  │
                 └─────────────┬─────────────┘
                               ▼
                 ┌───────────────────────────┐   ConfigMap: nginx-config
                 │Deployment: nginx-frontend │◄── (nginx.conf, index.html)
                 │       (1 replika)         │
                 └─────────────┬─────────────┘
                               │ http://python-backend:5000
                               ▼
                 ┌───────────────────────────┐
                 │  Service: python-backend  │◄───────────────────────────┐
                 │  (ClusterIP: 5000 → 5000) │                            │
                 └─────────────┬─────────────┘                            │
                               ▼                                          │ http://python-backend:5000/api/compute
                 ┌───────────────────────────┐    ┌───────────────────────┴───────────┐
                 │Deployment: python-backend │    │ Deployment: python-load-generator │
                 │     (2–5 replika)         │    │            (1 replika)            │
                 └─────────────▲─────────────┘    └───────────────────────▲───────────┘
                               │ skálázás                                 │ envFrom
                 ┌─────────────┴─────────────┐    ┌───────────────────────┴───────────┐
                 │    HPA: python-hpa        │    │ ConfigMap: load-generator-config  │
                 │   (2–5 Pod, CPU cél 50%)  │    │ (URL, interval, duration, conc.)  │
                 └───────────────────────────┘    └───────────────────────────────────┘
```

---

## 3. Docker image creation

A `python-backend` és a `python-load-generator` ugyanazt a Docker image-et használja; a működési módot az `APP_MODE` környezeti változó (`server` vagy `load-generator`) határozza meg.

A `python-app/Dockerfile` alapja a hivatalos `python:3.11-slim` image, telepíti a `flask==3.0.3` és `requests==2.32.3` csomagokat, átmásolja az `app.py` fájlt, publikálja az `5000`-es portot, és a `python -u app.py` paranccsal indítja az alkalmazást a pufferelés nélküli naplózásért.

Image buildelése és feltöltése Docker Hubra:

```bash
# 1.0 verzió (alap)
docker login
docker build -t sdanpal/python-homework:1.0 ./python-app
docker push sdanpal/python-homework:1.0

# 2.0 verzió (gördülő frissítés tesztjéhez, a /api/message üzenet módosítása után)
docker build -t sdanpal/python-homework:2.0 ./python-app
docker push sdanpal/python-homework:2.0
```

A repó nyilvános (`public`), így a Kubernetes node-ok `imagePullSecret` nélkül le tudják tölteni az image-et.

---

## 4. Kubernetes deployment

A Helm csomagolás előtt elkészítettem a natív Kubernetes YAML manifesteket a `k8s/` könyvtárban:

- `k8s/python-backend.yaml` – `Deployment` (2 replika, `APP_MODE=server`, `/health` readiness/liveness probe) és `ClusterIP` `Service` (`5000` → `5000`).
- `k8s/nginx-frontend.yaml` – `ConfigMap` (`nginx.conf` és `index.html`), `Deployment` (1 replika) és `NodePort` `Service` (`80` → `80`, NodePort `30969`).
- `k8s/load-generator.yaml` – `load-generator-config` `ConfigMap` és `Deployment` (1 replika, `APP_MODE=load-generator`, `envFrom`).
- `k8s/python-hpa.yaml` – `autoscaling/v2` `HorizontalPodAutoscaler` (`minReplicas: 2`, `maxReplicas: 5`, CPU cél: `50%`).

Lokális klaszter indítása és a manifestek alkalmazása:

```bash
minikube start --driver=docker --cpus=2 --memory=4096
minikube addons enable metrics-server

kubectl create namespace mepg2w
kubectl config set-context --current --namespace=mepg2w
kubectl apply -f k8s/
kubectl get all -n mepg2w
```

Elérési teszt:

```bash
URL="http://$(minikube ip):30969"
curl -s "$URL" | head -n 15
curl -s "$URL/api/message"
for i in {1..6}; do curl -s "$URL/api/info"; echo ""; done
curl -s "$URL/api/compute?seconds=3"
curl -i -s "$URL/health"
```

---

## 5. Load generation

A terhelésgenerátor konfigurációja teljes egészében a `load-generator-config` ConfigMapban található, és `envFrom` segítségével környezeti változókként kerül be a konténerbe:

| Paraméter | Leírás | Kezdeti érték |
| :--- | :--- | :--- |
| `BACKEND_URL` | A Python backend Service belső URL-je | `http://python-backend:5000` |
| `REQUEST_INTERVAL` | Szünet a kéréskötegek között (másodperc) | `1` |
| `COMPUTE_DURATION` | Egy `/api/compute` számítás hossza (másodperc) | `5` |
| `CONCURRENT_REQUESTS` | Egy kötegben indított párhuzamos kérések száma | `3` |

Mivel a ConfigMapból betöltött környezeti változók nem frissülnek automatikusan egy már futó konténerben, a natív Kubernetes manifest módosítása után kötelező a `kubectl rollout restart deployment/python-load-generator -n mepg2w` parancs kiadása.

### Elvégzett terhelési kísérletek

| Kísérlet | `REQUEST_INTERVAL` | `COMPUTE_DURATION` | `CONCURRENT_REQUESTS` | Mért backend CPU (HPA target) | Eredmény |
| :--- | :---: | :---: | :---: | :--- | :--- |
| **Low load** | `15` | `1` | `1` | `8% / 50%` (5 Podon: `19m`, `18m`, `1m`, `1m`, `1m`) | A stabilizációs ablak lejárta után visszaskálázott **`2`** replikára |
| **Medium load** | `5` | `2` | `1` | `64% / 50%` (2 Podon: `77m`, `52m`) | Felskálázott **`3`** replikára (`nginx`: `0m`, `load-gen`: `6m`) |
| **High load** | `1` | `5` | `3` | `211% (211m) / 50%` (5 Podon: `169m`–`254m`) | Elérte a **`5`** replikás felső korlátot (`nginx`: `1m`, `load-gen`: `2m`) |

---

## 6. Resource management

Mindhárom Deployment tartalmaz CPU és memória `requests` és `limits` beállításokat:

| Komponens | CPU request | CPU limit | Memory request | Memory limit |
| :--- | :---: | :---: | :---: | :---: |
| `python-backend` | `100m` | `500m` | `128Mi` | `256Mi` |
| `nginx-frontend` | `50m` | `250m` | `64Mi` | `128Mi` |
| `python-load-generator` | `50m` | `200m` | `64Mi` | `128Mi` |

### Elméleti kérdések válaszai

1. **Mi a különbség a CPU request és a CPU limit között?**
   A `request` az a garantált minimális CPU-kapacitás, amelyet a Kubernetes ütemező (`kube-scheduler`) lefoglal a Pod számára a csomópont kiválasztásakor; a `limit` pedig az a felső korlát, amelynél több CPU-időt a konténer nem fogyaszthat.
2. **Mi történik, ha egy konténer túllépi a CPU limitjét?**
   A CPU összenyomható (compressible) erőforrás, így a limit elérésekor a Linux kernel visszafogja (**CPU throttling**) a konténer végrehajtását, de nem állítja le azt.
3. **Mi történik, ha egy konténer túllépi a memória limitjét?**
   A memória nem összenyomható erőforrás, ezért a limit túllépésekor a kernel OOM Killer folyamata azonnal leállítja a konténert (**OOMKilled**, exit code `137`).
4. **Miért fontosak a CPU requestek a HPA számára?**
   A HPA a százalékos CPU-kihasználtságot a mért aktuális CPU-használat és a konfigurált CPU `request` hányadosaként számolja ki (`current CPU / CPU request`). Request nélkül nem számolható százalékos kihasználtság, és a HPA nem tud skálázni.
5. **Melyik komponens fogyasztja a legtöbb CPU-t a magas terheléses kísérlet alatt?**
   A `python-backend` Podok, mivel ezek végzik a prímszám-számítást. Az Nginx csak továbbítja a kéréseket, a load generator pedig döntően hálózati válaszra várakozik. A mérés is ezt igazolta: `python-backend` összesen **1055m** (átlag **211m**/Pod), `python-load-generator` **2m**, `nginx-frontend` **1m**.

---

## 7. HPA (Horizontal Pod Autoscaling)

A `k8s/python-hpa.yaml` (`autoscaling/v2`) a `Deployment/python-backend` replikaszámát szabályozza **2 és 5** között **`50%`**-os átlagos CPU-kihasználtsági célértékkel.

### Kapcsolat a CPU request, a kihasználtság és a skálázás között

A `python-backend` CPU `request` értéke `100m`. A HPA a következő logika alapján számolja ki a kívánt replikaszámot:

`desiredReplicas = ceil(currentReplicas × (currentUtilization / targetUtilization))`

- **Magas terhelésnél (`211m` átlag):** a `100m` requesthez képest ez `211%` kihasználtság (`211% / 50%`), ami a 5-ös felső korlát fölé mutatna, így a HPA a `maxReplicas: 5` értéknél megállt (`ScalingLimited: True – TooManyReplicas`).
- **Közepes terhelésnél (`64%` átlag, 2 Pod):** `ceil(2 × 64 / 50) = ceil(2.56) = 3` → a HPA 3 replikára skálázott.
- **Alacsony terhelésnél (`8%` átlag, 5 Pod):** `ceil(5 × 8 / 50) = ceil(0.8) = 1`, amelyet a `minReplicas: 2` korlát 2-re emelt; a Kubernetes alapértelmezett 5 perces visszaskálázási stabilizációs ablaka (`ScaleDownStabilized`) letelte után a replikaszám visszaállt **2**-re.

### Kísérletek összefoglalása

- **Experiment A (Minimum replikaszám):** Alacsony terhelésen a `python-backend` **2** replikán fut.
- **Experiment B (Scale up):** Magas terhelésen a `describe hpa` eseményei alapján a HPA **`New size: 4`**, majd **`New size: 5`** lépésekkel skálázott, és nem lépte túl az 5 replikás korlátot.
- **Experiment C (Scale down):** A terhelés csökkentése (`REQUEST_INTERVAL=15`, `COMPUTE_DURATION=1`, `CONCURRENT_REQUESTS=1`) után a CPU `8%`-ra esett, majd a stabilizációs idő leteltével a Deployment visszatért **2** replikára.

---

## 8. Fault tolerance

Mind a `python-backend`, mind az `nginx-frontend` esetén teszteltem a Pod kézi törlését (`kubectl delete pod <pod-name> -n mepg2w`). Mindkét esetben a Kubernetes azonnal új Podot indított a törölt helyett, és az alkalmazás elérhető maradt a Service-eken keresztül.

![Fault tolerance - Backend Pod törlés és helyreállítás](screenshots/05a-fault-backend.png)
![Fault tolerance - Nginx Pod törlés és helyreállítás](screenshots/05b-fault-nginx.png)

### Elméleti kérdések válaszai (7.3.)

1. **Mi a Deployment szerepe?**
   Deklaratívan leírja az alkalmazás kívánt állapotát (image, replikaszám, környezeti változók, erőforrások), kezeli a gördülő frissítéseket (rolling update) és szükség esetén a visszagörgetést (rollback), a háttérben pedig ReplicaSeteken keresztül tartja fenn a futó példányokat.
2. **Mi a ReplicaSet szerepe?**
   Folyamatosan figyeli a hozzá tartozó címkéjű (selector) Podok számát, és biztosítja, hogy pontosan a kívánt mennyiségű Pod fusson a klaszteren.
3. **Mi a Service szerepe?**
   Stabil virtuális IP-címet és belső DNS-nevet (valamint `NodePort` esetén külső portot) ad a dinamikusan változó Pod-IP-k fölé, és csak az egészséges (`Ready`) Podokra irányítja a forgalmat.
4. **Miért nem rontja el tartósan az alkalmazást egy Pod törlése?**
   Mert a Podot a ReplicaSet menedzseli: amint egy példány eltűnik, a ReplicaSet azonnal észleli az eltérést a kívánt és a tényleges állapot között, és létrehoz egy új Podot. A forgalmat a Service az egészséges replikák felé irányítja (egy-replikás komponensnél, mint az Nginx, csak a rövid újraindulás idejéig szünetel a kiszolgálás).
5. **Mi történik a HPA replikaszámával egy Python Pod törlésekor?**
   A HPA a Deployment `spec.replicas` (kívánt) értékét tartja nyilván, így egy Pod törlése nem csökkenti a HPA célzott replikaszámát. A ReplicaSet azonnal pótolja a kieső Podot, a HPA pedig továbbra is az aktív Podok mért CPU-terhelése alapján szabályozza a példányszámot.

---

## 9. Helm
7;6uA teljes alkalmazást a `helm/webapp/` könyvtárban található **`mepg2whw`** (`version: 1.0.0`, `appVersion: "1.0"`) Helm chartba csomagoltam. Mind a 8 erőforrás (`python-backend` Deployment/Service, `python-hpa`, `nginx-frontend` Deployment/Service, `nginx-config`, `python-load-generator` Deployment, `load-generator-config`) a `values.yaml` fájlból paraméterezhető.

A névtér nem a chart sablonjainak része, hanem a Helm `--create-namespace` kapcsolójával kerül kezelésre.

### Két fontos technikai megoldás a sablonokban

1. **Helm 4 Server-Side Apply + HPA konfliktus feloldása:** Az első `upgrade` próbálkozáskor a Helm 4 hibával leállt, mert a HPA által 5-re skálázott `python-backend` `.spec.replicas` mezőjét már a `kube-controller-manager` kezelte (`conflict with "kube-controller-manager" with subresource "scale" using apps/v1: .spec.replicas`). A `python-deployment.yaml` sablonban a `{{- if not (lookup "apps/v1" "Deployment" .Release.Namespace "python-backend") }}` feltétellel értem el, hogy a kezdeti `replicas: 2` csak az első telepítéskor kerüljön alkalmazásra, frissítéskor pedig a Helm ne írja felül a HPA által kezelt példányszámot.
2. **Automatikus ConfigMap-újraindítás:** A `nginx-deployment.yaml` és a `load-generator-deployment.yaml` fájlok `checksum/config` annotációja miatt a `values.yaml` (és így a ConfigMap) változásakor a `helm upgrade` kézi `rollout restart` nélkül gördülő frissítéssel újraindítja az érintett Podokat.

### `deploy.sh` és Helm parancsok

A `deploy.sh` ellenőrzi a Helm meglétét, a `helm upgrade --install webapp ./helm/webapp --namespace mepg2w --create-namespace` paranccsal telepíti vagy frissíti az alkalmazást, majd kiírja a release státuszát és a futó erőforrásokat:

```bash
# Validálás és renderelés
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace mepg2w

# Telepítés / frissítés egyetlen paranccsal
./deploy.sh

# Állapot ellenőrzése
helm list -n mepg2w
helm status webapp -n mepg2w
helm get values webapp -n mepg2w

# Konfiguráció módosítása és upgrade (pl. requestInterval: 3)
sed -i 's/requestInterval: 2/requestInterval: 3/' helm/webapp/values.yaml
./deploy.sh

# Eltávolítás és újbóli telepítés
helm uninstall webapp -n mepg2w
./deploy.sh
```

*(A tesztelés befejezése után a `helm/webapp/values.yaml` fájlban visszaállítottam a kezdeti `requestInterval: 1` értéket, hogy megfeleljen a 9.2. pont alapértelmezett paramétereinek.)*

### Mi történik `helm uninstall` esetén?

A `helm uninstall webapp -n mepg2w` eltávolítja a chart által telepített összes alkalmazás-erőforrást (mindhárom Deploymentet és azok Podjait/ReplicaSetjeit, mindkét Service-t, a két saját ConfigMapet, a `python-hpa`-t) és a Helm release metaadatait. A klaszter beépített `kube-root-ca.crt` ConfigMapja és maga a **`mepg2w` névtér (`Active`) megmarad** — a Helm a `--create-namespace` kapcsolóval létrehozott névteret sem törli —, így a `./deploy.sh` újbóli futtatásával az alkalmazás bármikor tisztán újratelepíthető.

---

## 10. Test results

### A 16 teszteset összefoglalója

| Nr. | Teszt | Elvárt eredmény | Állapot |
| :-: | :--- | :--- | :---: |
| 1 | Frontend elérése (`/`) | Nginx visszaadja a HTML oldalt | Megfelelt |
| 2 | `/api/message` hívása | Python JSON választ ad | Megfelelt |
| 3 | `/api/info` többszöri hívása | Eltérő backend `hostname`-ek jelennek meg (`nkv7t`, `zvklw`, `dxq7t`) | Megfelelt |
| 4 | `/api/compute?seconds=3` | CPU-intenzív számítás lefut (`execution time: 3.0`, `result: 32713`) | Megfelelt |
| 5 | Backend replikák ellenőrzése | Kezdetben 2 `python-backend` Pod fut | Megfelelt |
| 6 | Erőforrás-fogyasztás | CPU és memória metrikák elérhetők (`kubectl top pods`) | Megfelelt |
| 7 | Terhelés növelése | Backend CPU kihasználtság megnő (`211m` átlag, `211%`) | Megfelelt |
| 8 | HPA felskálázás | Backend replikák száma nő, max. 5-ig (`2 → 4 → 5`, közepesen `2 → 3`) | Megfelelt |
| 9 | Terhelés csökkentése | CPU `8%`-ra esik, a replikák visszatérnek 2-re | Megfelelt |
| 10 | Python Pod törlése | Kubernetes automatikusan pótolja a Podot | Megfelelt |
| 11 | Nginx Pod törlése | Kubernetes automatikusan pótolja a Podot | Megfelelt |
| 12 | ConfigMap módosítása | Frissített HTML / load-generator konfiguráció érvénybe lép | Megfelelt |
| 13 | Python image frissítése | Gördülő frissítés `sdanpal/python-homework:2.0`-ra, v2.0 üzenet | Megfelelt |
| 14 | Helm telepítés | Mind a 8 erőforrás települ (`REVISION: 1`, `deployed`) | Megfelelt |
| 15 | Helm upgrade | `requestInterval: 3` frissülés (`REVISION: 2`), `5/5` Pod megmaradt, 8s log ciklus | Megfelelt |
| 16 | Helm uninstall | Release és erőforrások eltávolítva, `mepg2w` névtér megmaradt, újratelepíthető | Megfelelt |

### Válogatott mért terminálkimenetek

#### API és terheléselosztás teszt

```text
$ curl -s "$URL/api/message"; echo ""
{"application":"Kubernetes homework","message":"Hello from Python!"}

$ for i in {1..6}; do curl -s "$URL/api/info"; echo ""; done
{"hostname":"python-backend-778444bd57-nkv7t","version":"1.0"}
{"hostname":"python-backend-778444bd57-zvklw","version":"1.0"}
{"hostname":"python-backend-778444bd57-zvklw","version":"1.0"}
{"hostname":"python-backend-778444bd57-dxq7t","version":"1.0"}
{"hostname":"python-backend-778444bd57-dxq7t","version":"1.0"}
{"hostname":"python-backend-778444bd57-zvklw","version":"1.0"}

$ curl -s "$URL/api/compute?seconds=3"; echo ""
{"calculation":"prime numbers","execution time":3.0,"hostname":"python-backend-778444bd57-zvklw","result":32713}

$ curl -i -s "$URL/health"
HTTP/1.1 200 OK
...
{"status":"healthy"}
```

#### CPU-fogyasztás és HPA skálázás

```text
$ kubectl top pods -n mepg2w   # magas terhelés
NAME                                     CPU(cores)   MEMORY(bytes)
nginx-frontend-7dc8d7d7c9-xpr9w          1m           10Mi
python-backend-778444bd57-76cjt          211m         29Mi
python-backend-778444bd57-dxq7t          254m         28Mi
python-backend-778444bd57-nkv7t          169m         29Mi
python-backend-778444bd57-rzvt6          210m         27Mi
python-backend-778444bd57-zvklw          211m         28Mi
python-load-generator-7545595d9d-q2cxl   2m           30Mi

$ kubectl describe hpa python-hpa -n mepg2w
Metrics:
  resource cpu on pods  (as a percentage of request):  211% (211m) / 50%
Min replicas: 2 | Max replicas: 5 | Deployment pods: 5 current / 5 desired
ScalingLimited  True  TooManyReplicas
Events:
  Normal  SuccessfulRescale  New size: 4; reason: cpu resource utilization (percentage of request) above target
  Normal  SuccessfulRescale  New size: 5; reason: cpu resource utilization (percentage of request) above target

# Alacsony terhelés (stabilizációs ablak alatt, ezt követően visszaállt 2 replikára)
python-hpa   Deployment/python-backend   cpu: 8%/50%   2   5   5

# Közepes terhelés (2 replikáról 3-ra skálázott)
python-backend-778444bd57-dxq7t   77m   27Mi
python-backend-778444bd57-nkv7t   52m   29Mi
python-hpa   Deployment/python-backend   cpu: 64%/50%   2   5   3
```

#### Helm lint, install, upgrade és uninstall

```text
$ helm lint ./helm/webapp
==> Linting ./helm/webapp
[INFO] Chart.yaml: icon is recommended
1 chart(s) linted, 0 chart(s) failed

$ ./deploy.sh   # első telepítés (REVISION: 1)
Release "webapp" does not exist. Installing it now.
NAME: webapp
LAST DEPLOYED: Thu Dec 17 12:27:03 2026
NAMESPACE: mepg2w
STATUS: deployed
REVISION: 1
DESCRIPTION: Install complete

$ helm list -n mepg2w
NAME    NAMESPACE  REVISION  UPDATED                                 STATUS    CHART           APP VERSION
webapp  mepg2w     1         2026-12-17 12:27:03.986482361 +0100 CET deployed  mepg2whw-1.0.0  1.0

$ helm uninstall webapp -n mepg2w
release "webapp" uninstalled
# kubectl get all,cm,hpa -n mepg2w -> csak configmap/kube-root-ca.crt maradt (Podok Terminating)
# kubectl get ns mepg2w -> mepg2w Active

$ ./deploy.sh   # upgrade a lookup javítás és requestInterval: 3 után (REVISION: 2)
Release "webapp" has been upgraded. Happy Helming!
NAME: webapp
LAST DEPLOYED: Thu Dec 17 12:35:13 2026
NAMESPACE: mepg2w
STATUS: deployed
REVISION: 2
DESCRIPTION: Upgrade complete
# python-backend 5/5 megmaradt; cpu: 170%/50% -> 147%/50%

$ kubectl get cm load-generator-config -n mepg2w -o jsonpath='{.data}{"\n"}'
{"BACKEND_URL":"http://python-backend:5000","COMPUTE_DURATION":"5","CONCURRENT_REQUESTS":"3","REQUEST_INTERVAL":"3"}

$ kubectl logs deployment/python-load-generator -n mepg2w --tail=4
2026-12-17 11:38:08,435 [INFO] OK -> host=python-backend-778444bd57-mzlls | time=5.03s | primes=35320
2026-12-17 11:38:16,441 [INFO] OK -> host=python-backend-778444bd57-wc5b9 | time=5.0s | primes=60243
2026-12-17 11:38:24,480 [INFO] OK -> host=python-backend-778444bd57-pb988 | time=5.0s | primes=57185
2026-12-17 11:38:24,498 [INFO] OK -> host=python-backend-778444bd57-wc5b9 | time=5.0s | primes=35022
# (8 másodperces ciklus = 5s számítás + 3s intervallum)
```

### Képernyőmentések

#### Alapállapot és API-tesztek
![Alapállapot és kubectl get all](screenshots/01-k8s-deploy.png)
![Backend API és terheléselosztás tesztek](screenshots/02-curl-tests.png)

#### Nginx frontend működése
![Frontend alapnézet](screenshots/03a-frontend-home.png)
![Frontend /api/message](screenshots/03b-frontend-message.png)
![Frontend /api/info](screenshots/03c-frontend-info.png)
![Frontend /api/compute](screenshots/03d-frontend-compute.png)
![Frontend /health](screenshots/03e-frontend-health.png)

#### CPU-terhelés és HPA skálázás
![HPA felskálázva 5 Podra](screenshots/04a-hpa-scaled-up.png)
![Magas CPU terhelés - top pods](screenshots/04b-hpa-top-pods.png)
![HPA describe](screenshots/04c-hpa-describe.png)
![Node terhelés - top nodes](screenshots/04d-top-nodes.png)
![Alacsony terhelés - stabilizációs ablak](screenshots/04e-hpa-cooldown.png)
![Visszaskálázva 2 Podra](screenshots/04f-hpa-scaled-down.png)
![Közepes terhelés - 3 Pod](screenshots/04g-hpa-medium-load.png)

#### Konfiguráció- és verziófrissítés (v2.0 rolling update)
![Nginx ConfigMap frissítés](screenshots/06-configmap-update.png)
![Python backend v2.0 rolling update](screenshots/06b-rolling-update-v2.png)

#### Helm életciklus
![Helm struktúra és lint](screenshots/07a-helm-lint.png)
![Helm install (REVISION: 1)](screenshots/07b-helm-install.png)
![Helm upgrade (REVISION: 2)](screenshots/07c-helm-upgrade.png)
![Helm upgrade log - 8s ciklus](screenshots/07d-helm-upgrade-logs.png)
![Helm uninstall és megmaradó névtér](screenshots/07e-helm-uninstall.png)
