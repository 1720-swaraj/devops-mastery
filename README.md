# DevOps Mastery — Principal-Level Revision Notes

> **Environment:** WSL2 Ubuntu (`blackpanther`, 4 GB RAM cap) | **User:** `devopslab` | **Budget:** $0  
> **Rule:** Understand the kernel/internals first, write every command and config from scratch, and never rely on blind copy-pasting.

---

## Stage 0: Linux Foundations & Sandbox Security (Pre-Docker)

Before touching containers, interviewers test whether you actually understand the Linux host underneath them.

### 1. `useradd` vs. `adduser` (Ubuntu/Debian)
| Command | Type | Behavior | When to Use |
|---|---|---|---|
| `useradd <user>` | Low-level Linux binary | Creates the user entry in `/etc/passwd`, but does **not** create `/home/<user>`, set Bash as the shell, or ask for a password unless flags are passed (`useradd -m -s /bin/bash <user>`). | Automation scripts and `Dockerfile`s (non-interactive). |
| `adduser <user>` | High-level Perl wrapper (Debian/Ubuntu) | Interactively creates `/home/<user>`, copies skeleton files (`/etc/skel`), sets `/bin/bash`, and prompts for a password. | Interactive server administration. |

### 2. Group Management & The `docker` Group Security Trap
* **Appending groups safely:**
  ```bash
  sudo usermod -aG sudo,docker devopslab
  ```
  * **`-aG` is mandatory:** `-G` alone *overwrites* a user's supplementary groups. Forgetting `-a` (append) can lock a user out of `sudo`.
  * **Verification:** `groups devopslab` and `grep devopslab /etc/passwd`.
* **20-Year Interviewer Trap — *"Is adding a user to the `docker` group safe on a shared production server?"***
  * **Answer:** **No.** The `docker` group grants **root-equivalent privileges** without a password. Any user in the `docker` group can mount the host's root filesystem (`docker run -v /:/host -it alpine chroot /host`) and take over the machine.
* **What the Industry Uses Instead:**

| Environment | Standard Practice | Why It Is Used |
|---|---|---|
| **Local Dev Laptop (Your WSL2)** | `usermod -aG docker <user>` | Single-user workstation where you already have `sudo`; avoids breaking local tools that talk to `/var/run/docker.sock`. |
| **Shared Linux Hosts** | **Rootless Docker** or **Podman** | Runs containers inside an unprivileged user namespace with no root daemon; mounting `/` yields only non-root permissions. |
| **Production Clusters** | **Kubernetes RBAC + GitOps (No SSH)** | Engineers never SSH into servers or touch the Docker socket. Deployments go through Git, and Kubernetes RBAC enforces least-privilege permissions. *(Hands-on lab scheduled in Stages 3 & 4.)* |

### 3. Shell Precision (Small Habits That Prevent Outages)
* **Overwrite (`>`) vs. Append (`>>`):**
  * `echo "text" > file` — Truncates the file to 0 bytes and writes fresh content.
  * `echo "text" >> file` — Appends to the end of the file without deleting existing lines.
* **Absolute vs. Relative Paths:**
  * Always use leading slashes for system paths (`/usr/share/nginx/html/index.html`). Relative paths (`usr/share/...`) only work by luck when `pwd` happens to be `/` and silently break scripts run from any other directory.

---

## Stage 1: Docker Mastery

### Lesson 1 — Container Architecture, Lifecycle & `CMD` vs. `ENTRYPOINT`

#### 1. Mental Model: Why Containers Are NOT Lightweight VMs
A Virtual Machine virtualizes hardware via a hypervisor and boots a **full guest OS kernel** (GBs of RAM, minutes to boot).  
A Docker container is an **isolated Linux process** sharing the **host's Linux kernel**, built on two kernel primitives:

| Linux Kernel Primitive | What It Controls | Practical Example |
|---|---|---|
| **Namespaces** | **Visibility** (what the process can *see*) | `PID` (own process tree; app sees itself as PID 1), `NET` (own IP & ports), `MNT` (own filesystem root), `UTS` (own hostname), `IPC`, `USER`. |
| **cgroups (Control Groups)** | **Resources** (what the process can *use*) | Hard caps on CPU shares and memory limits (exceeding memory cgroup triggers kernel `OOMKilled` / Exit Code 137). |

* **Image:** An immutable, read-only stack of filesystem layers (the blueprint).
* **Container:** A running process + a thin **read-write layer** mounted on top of the image layers (the live instance).

#### 2. The Golden `docker run` Syntax
```text
docker run [OPTIONS] IMAGE [COMMAND]
```
* **Position matters:** Every Docker flag (`-d`, `--name`, `-p`, `--rm`) **must** come *before* `IMAGE`. Anything after `IMAGE` is sent *into* the container as a command or argument.

#### 3. Core Lifecycle Commands & Production Flag Hygiene
| Command / Flag | Purpose | Pro Tip |
|---|---|---|
| `docker run -d -p 8081:80 --name web-lab nginx:latest` | Starts `nginx` in background, maps host port `8081` to container port `80`. | Do **not** attach `-it` to background daemons (`-d`). Use `-d -p`, not `-itdp`. |
| `docker ps` / `docker ps -a` | Lists running containers (`-a` includes exited/crashed ones). | Check `STATUS` for exit codes (`Exited (0)` = clean, `Exited (137)` = SIGKILL/OOM). |
| `docker logs <name>` | Reads `STDOUT` and `STDERR` of PID 1 inside the container. | Use the `--name` you assigned instead of random container IDs. Add `-f` to stream live logs. |
| `docker rm -f <name>` | Sends `SIGKILL` and removes the container + its writable layer. | In production, prefer `docker stop` (`SIGTERM` -> graceful shutdown -> 10s -> `SIGKILL`) before `docker rm`. |

#### 4. `CMD` vs. `ENTRYPOINT` (Top Docker Interview Question)
| Dockerfile Setup | `docker run myimg` | `docker run myimg 8.8.8.8` | Use Case |
|---|---|---|---|
| **`CMD ["ping", "google.com"]`** only | Runs `ping google.com` | **Completely replaces `CMD`** -> tries to execute `8.8.8.8` (fails) | Default command users can replace (e.g., running `/bin/bash` instead of a server). |
| **`ENTRYPOINT ["ping"]`** only | Runs `ping` (missing arg) | Appends arg -> runs `ping 8.8.8.8` | Fixed CLI executable (e.g., `trivy`, `gitleaks`). |
| **`ENTRYPOINT ["ping"]` + `CMD ["google.com"]`** | Runs `ping google.com` | `8.8.8.8` **overrides `CMD` only** -> runs `ping 8.8.8.8` | Fixed executable with overridable default arguments (best practice for tools). |

* **Override `ENTRYPOINT` explicitly:** Pass `--entrypoint` *before* the image name:
  ```bash
  docker run --rm --entrypoint /bin/sh myimg
  ```

---

### Lesson 2 — Inside a Running Container (`exec`, `inspect`, & Ephemeral Storage)

#### 1. Stepping Inside a Running Container (`docker exec`)
```bash
docker exec -it web-exec /bin/bash
```
* **Under the hood:** Spawns a **new secondary process** inside the *same* Linux namespaces as the running container.
* **Shell choice:** Debian/Ubuntu images include `/bin/bash`. Minimal `alpine` images only include `/bin/sh`. Hardened `distroless`/`scratch` images have **no shell at all**.
* **`docker exec` vs. `docker attach`:**
  * `exit` inside **`docker exec`** only closes your temporary shell; **PID 1** keeps running.
  * `exit` or `Ctrl+C` inside **`docker attach`** sends the signal directly to **PID 1**, **stopping the container**.

#### 2. Inspecting Container Internals (`docker inspect`)
```bash
# Full JSON metadata (mounts, env vars, restart policy, network, state)
docker inspect web-exec

# Extract internal IP on the default bridge network (note plural 'Networks' and single quotes)
docker inspect --format '{{.NetworkSettings.Networks.bridge.IPAddress}}' web-exec
```

#### 3. Copy-on-Write (CoW) & The Ephemeral Filesystem Rule
* Image layers are **read-only** and shared across all containers using that image.
* Editing a file inside a running container triggers **Copy-on-Write (`overlay2`)**, copying the file into the container's thin writable layer.
* Deleting the container (`docker rm`) permanently destroys that writable layer. Never "hotfix" a running container—bake changes into the `Dockerfile` or persist state in Volumes.

---

### Lesson 3 — Writing a `Dockerfile` from Scratch & "Cattle, Not Pets"

#### 1. Core `Dockerfile` Instructions
Always write instructions in **UPPERCASE** (industry standard; BuildKit/linters flag lowercase).

| Instruction | Purpose | Build Time or Run Time? | Principal-Level Nuance |
|---|---|---|---|
| **`FROM <image>`** | Sets the base image. | Build time | Always prefer minimal tags like `alpine` or `slim` over bloated default images. |
| **`WORKDIR <path>`** | Sets active directory for subsequent commands. | Build & Run time | Creates the directory automatically; never use `RUN cd /app` (each `RUN` runs in a fresh subshell). |
| **`COPY <src> <dest>`** | Copies files from local build context into the image. | Build time | Prefer `COPY` over `ADD` unless you specifically need auto-extraction of a local `.tar` archive. |
| **`EXPOSE <port>`** | Documents the listening port. | Metadata only | Does **not** open or publish the port on the host—you still need `-p <host>:<container>`. |
| **`CMD ["exec", "arg"]`** | Default startup command. | Run time | Use JSON **exec form** (`["python", "app.py"]`) so your app runs as PID 1 and receives `SIGTERM` cleanly. |

#### 2. Building Images & Build Context
```bash
docker build -t custom-web:v1 .
```
* **`-t <name>:<tag>`:** Tags the resulting image.
* **The trailing `.` (Build Context):** Docker tars up that directory and sends it to the Docker daemon before building. Never run `docker build` from `/` or `~`—it will try to tar your entire filesystem.

#### 3. Why We Delete Local Test Containers ("Cattle, Not Pets")
* **You ship the Image, never the Container:** Removing `c1` (`docker rm -f c1`) only deletes a temporary running test process—your `Dockerfile` and built image (`custom-web:v1`) remain intact.
* **Local vs. Production:** Locally, you test with `curl` and delete containers to protect RAM and avoid port/name collisions. In production, containers run 24/7 under an orchestrator (Kubernetes/Compose)—**until you ship `v2`**, at which point the old `v1` containers are destroyed and replaced with fresh `v2` containers. Containers are disposable ("cattle"), never long-lived machines you patch by hand ("pets").

---

### Lesson 4 — `RUN`, Layer Caching, and `.dockerignore`

#### 1. `RUN` vs. `CMD`
* **`RUN <command>`:** Executes at **build time** (`docker build`) and commits the resulting filesystem changes into a permanent read-only image layer (e.g., installing packages with `pip` or `apt`).
* **`CMD ["exec", "arg"]`:** Executes at **run time** (`docker run`) to launch the app.

#### 2. How Layer Caching Works (Top-Down Invalidation)
Docker caches each instruction as an immutable layer:
* If an instruction and its input files are unchanged, Docker reuses the cached layer (`CACHED`) in milliseconds.
* **The moment one layer changes, Docker invalidates that layer AND every layer below it.**

**The Golden Ordering Rule:** Place rarely changing steps at the **top** and frequently changing app code at the **bottom**.

```dockerfile
# GOOD ORDER — Editing app.py reuses the cached pip install layer (~1 second rebuild)
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 5000
CMD ["python", "app.py"]
```
* **Bad order:** Putting `COPY . .` *before* `RUN pip install` forces Docker to re-download and reinstall every dependency every time you edit a single line of `app.py`.
* **Why `--no-cache-dir`?** Prevents `pip` from storing downloaded `.whl` cache files inside the image layer, keeping the final image smaller.

#### 3. `.dockerignore`
Works like `.gitignore`, telling Docker which files to exclude **before** sending the build context to the daemon.
* Always exclude: `.git`, `__pycache__`, `.venv`, `node_modules`, `.env`, `*.log`.
* **Two critical benefits:** Faster builds (smaller context) and **security** (prevents `.env` secrets or `.git` history from leaking into image layers).

---

## 20+ Year DevOps Interviewer — Rapid-Fire Grill Sheet

1. **Q:** *"If a container doesn't have its own kernel, how can I run an Ubuntu container on an Alpine or Debian host?"*  
   **A:** Distros differ in **userspace** (`glibc` vs `musl`, `apt` vs `apk`, utilities) but make the same Linux kernel syscalls. The container brings its own userspace filesystem and shares the host's Linux kernel.
2. **Q:** *"Why did `docker run -d ubuntu` exit immediately with `Exited (0)`?"*  
   **A:** A container lives only while **PID 1** stays in the foreground. Ubuntu's default `CMD` is `/bin/bash`; without `-it`, Bash hits EOF on STDIN and exits immediately.
3. **Q:** *"Difference between `docker stop` and `docker kill` (`rm -f`)?"*  
   **A:** `docker stop` sends `SIGTERM` (15) to PID 1 for graceful shutdown (10s grace period) before `SIGKILL` (9). `docker kill` / `rm -f` sends `SIGKILL` immediately, risking dropped requests or corrupted writes.
4. **Q:** *"Does `EXPOSE 80` in a Dockerfile make my app reachable on port 80 of the host?"*  
   **A:** **No.** `EXPOSE` is purely documentation/metadata. You must explicitly publish the port at runtime with `-p <host_port>:<container_port>`.
5. **Q:** *"Why does `COPY requirements.txt .` come before `COPY . .` in a Python Dockerfile?"*  
   **A:** Layer cache optimization. Changing any layer invalidates all layers below it. Copying and installing dependencies first ensures that editing application code does not bust the `pip install` cache.
6. **Q:** *"Why shouldn't you rely on `.gitignore` alone to keep `.env` secrets out of a Docker image?"*  
   **A:** Docker ignores `.gitignore` completely. Without `.dockerignore`, `COPY . .` bakes your local `.env` file (and `.git` folder) straight into an immutable image layer.
7. **Q:** *"If we delete containers when updating apps, where does production database data go?"*  
   **A:** External persistent storage (**Docker Volumes** or managed databases)—never inside a container's ephemeral writable layer. *(Covered next in Lesson 5.)*

# Stage 1 — Lessons 5 & 6: Storage Persistence & Docker Networking

> **Environment:** WSL2 Ubuntu (`blackpanther`) | **User:** `devopslab`  
> **Scope:** Named Volumes, Bind Mounts, `tmpfs`, Custom Bridge DNS, All 6 Network Drivers, and Principal-Level Interview Traps.

---

## Lesson 5 — Storage Persistence (Named Volumes vs. Bind Mounts vs. `tmpfs`)

Containers have ephemeral writable layers (`overlay2`)—any data written inside them is permanently destroyed on `docker rm`. To persist database state or sync live code, mount storage outside the container's writable layer.

### 1. The 3 Docker Mount Types
| Mount Type | Host Location | Managed By | Survives `docker rm -f`? | Best Use Case |
|---|---|---|---|---|
| **Named Volume** | `/var/lib/docker/volumes/<name>/_data` | Docker daemon | **Yes** | Production databases (Postgres, MySQL, Redis) and persistent app state. |
| **Bind Mount** | Any exact host path (e.g., `$(pwd)`) | Host OS / You | **Yes** | Local live-coding (edit files on host, see changes instantly inside container). |
| **tmpfs** | Host **RAM** only (never touches disk) | Linux Kernel | **No** (wiped on stop) | Sensitive temporary data (secrets, session tokens, fast scratch caches). |

### 2. Core Storage Commands
```bash
# Create, list, and inspect named volumes
docker volume create app-data
docker volume ls
docker volume inspect app-data

# Attach a Named Volume (plain name before the colon)
docker run -d -p 8084:80 -v app-data:/usr/share/nginx/html --name vol-test-1 nginx:alpine

# Attach a Bind Mount (absolute host path before the colon; $(pwd) expands to current dir)
docker run -d -p 8085:80 -v $(pwd):/usr/share/nginx/html --name bind-test nginx:alpine

# Read-Only Mount (:ro) — prevents the container from modifying mounted config files
docker run -d -p 8086:80 -v $(pwd)/nginx.conf:/etc/nginx/conf.d/default.conf:ro nginx:alpine
```

### 3. Production Storage Nuances
* **`--mount` vs. `-v`:** If a host folder does not exist, `-v` silently creates an empty root-owned directory; `--mount` fails loudly with an error (safer in scripts/production).
* **Anonymous Volumes:** Official DB images declare `VOLUME` in their `Dockerfile`. Running them without `-v` creates an unnamed random-hash volume that can become orphaned and consume disk space.
* **Always use absolute paths inside `docker exec`:** Writing `echo "B1" > index.html` from `/` writes to the container's ephemeral layer (`/index.html`), **not** into the mounted volume (`/usr/share/nginx/html/index.html`).

### 4. Lesson 5 — Interviewer Traps
1. **Q:** *"If I mount an empty Named Volume vs. an empty Bind Mount over `/usr/share/nginx/html`, do both hide Nginx's default `index.html`?"*  
   **A:** **No.** Mounting a **brand-new empty Named Volume** over a non-empty container directory copies the container's existing files into the volume first. Mounting an **empty Bind Mount** immediately masks/hides the container's files (Nginx returns `403 Forbidden`).
2. **Q:** *"Does `docker rm -f` or `docker system prune` wipe my Named Volumes?"*  
   **A:** **No.** Docker protects persistent data by default. Volumes are only removed if you explicitly run `docker volume rm`, `docker volume prune`, or `docker system prune --volumes`.

---

## Lesson 6 — Docker Networking & Container-to-Container DNS

Never hardcode container IP addresses (e.g., `172.17.0.2`)—they change whenever containers are recreated.

### 1. Default `bridge` vs. Custom Bridge Network
| Feature | Default `bridge` Network | Custom (User-Defined) Bridge Network |
|---|---|---|
| **When used** | `docker run` without `--network`. | `docker network create <name>` + `--network <name>`. |
| **Container-to-container DNS** | **Disabled** (raw IPs only). | **Enabled automatically** via Docker's embedded DNS (`127.0.0.11`). |
| **Isolation** | All default containers share one flat network. | Only containers on the same custom network can reach each other. |

### 2. Core Networking Commands
```bash
# Create, list, inspect, and remove custom networks
docker network create app-net
docker network ls
docker network inspect app-net
docker network rm app-net

# Attach containers to a custom network (no -p needed for internal traffic)
docker run -d --network app-net --name web-server nginx:alpine
docker run -dit --network app-net --name client-box alpine

# Verify DNS resolution by container name from inside client-box
docker exec -it client-box sh -c "ping -c 3 web-server && wget -qO- http://web-server"
```

### 3. All 6 Docker Network Drivers
| Driver | Scope | How It Works | Real-World Use Case |
|---|---|---|---|
| **`bridge`** | Single host | Private virtual switch with NAT. Custom bridges add automatic DNS. | Default choice for standalone containers & `docker compose`. |
| **`host`** | Single host | Removes network isolation; container binds directly to host IP & ports. | Ultra-low-latency apps, monitoring agents (Node Exporter), zero NAT overhead. |
| **`none`** | Single host | Disables all external networking (loopback `127.0.0.1` only). | Air-gapped security for offline batch jobs or untrusted code. |
| **`overlay`** | Multi-host | Distributed VXLAN network across multiple Docker hosts. | Docker Swarm clusters *(replaced by Kubernetes CNI like Calico/Cilium in modern prod)*. |
| **`macvlan`** | Physical LAN | Assigns a real MAC address & LAN IP to each container. | Legacy apps requiring direct Layer-2 LAN presence without NAT. |
| **`ipvlan`** | Physical LAN | Shares the host's MAC address while giving containers unique LAN IPs. | High-density data centers where switches block unknown MAC addresses. |

### 4. Lesson 6 — Interviewer Traps
1. **Q:** *"My Flask and Postgres containers are running on the same host with default `docker run`, so why can't Flask connect to `postgres:5432`?"*  
   **A:** Both are on the **default `bridge` network**, which disables container DNS. Move both to a **custom bridge network** so Docker's embedded DNS (`127.0.0.11`) resolves container names.
2. **Q:** *"Do I need `-p 5432:5432` on Postgres so my Flask container on the same custom network can reach it?"*  
   **A:** **No—and you shouldn't in production.** `-p` exposes the database to the host/outside world. Containers on the same custom bridge network can already talk on all internal ports without `-p`.
3. **Q:** *"What happens if you run two Nginx containers with `--network host`?"*  
   **A:** Both share the host's network namespace and try to bind to host port `80`. The second container immediately crashes (`Exited`) with `Address in use`.

# Docker Notes — Activating Python `venv` in a `Dockerfile`

## 1. The Bug: Empty `/opt/venv/lib/python3.13/site-packages/`

```dockerfile
# BROKEN: pip installs into system Python, NOT /opt/venv
FROM python:3.13-slim AS builder
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
```

* **What goes wrong:** Creating `/opt/venv` does not automatically activate it. Without changing `PATH`, `RUN pip install` calls the **system `pip`** (`/usr/local/bin/pip`).
* **Result:** Packages like `flask` are installed into `/usr/local/lib/python3.13/site-packages/`, while `/opt/venv/lib/python3.13/site-packages/` stays empty. When Stage 2 copies `/opt/venv`, the app fails with `ModuleNotFoundError`.

---

## 2. The Fix

### Option A: Set `ENV PATH` (Recommended)
```dockerfile
FROM python:3.13-slim AS builder
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
```

### Option B: Call the `venv` `pip` Binary Directly (Without `ENV`)
```dockerfile
FROM python:3.13-slim AS builder
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN /opt/venv/bin/pip install --no-cache-dir -r requirements.txt
```

---

## 3. Why `ENV PATH` Works (and Why `source activate` Fails)

* **Fresh shell per `RUN`:** Every `RUN` instruction in a `Dockerfile` executes in a brand-new shell process. Running `RUN source /opt/venv/bin/activate` only activates the environment for that single line—it disappears before the next `RUN` starts.
* **Persistent environment:** `ENV` persists across every subsequent `RUN`, `CMD`, and `docker exec` session in that stage/image.
* **Left-to-right resolution:** Linux searches `PATH` from left to right and runs the **first** match:
  * **Before `ENV`:** `/usr/local/bin` → `/usr/bin` → `/bin` (finds system `/usr/local/bin/pip`)
  * **After `ENV`:** **`/opt/venv/bin`** → `/usr/local/bin` → `/usr/bin` → `/bin` (finds `/opt/venv/bin/pip` first)
* **Keeping `:$PATH`:** Appending `:$PATH` preserves the default system directories so standard Linux commands (`ls`, `sh`, `rm`) continue to work.

---

## 4. Verification

After rebuilding the image and running the container (`c1`), verify that packages were installed inside `/opt/venv`:

```bash
# Confirm Flask exists inside the venv's site-packages
docker exec -it c1 ls /opt/venv/lib/python3.13/site-packages | grep -i flask

# Expected output:
# flask
# flask-<version>.dist-info
```

Optional quick check to confirm `PATH` priority inside the container:

```bash
docker exec -it c1 sh -c 'echo $PATH && which python'
# Expected: PATH starts with /opt/venv/bin: and which python returns /opt/venv/bin/python
```   
# Stage 1 — Lesson 7 & Deployment Gauntlet: Multi-Stage Builds, Hardening & Docker Compose

> **Environment:** WSL2 Ubuntu (`blackpanther`) | **User:** `devopslab`  
> **Scope:** Reverse Proxy Architecture, Multi-Stage Non-Root `Dockerfile`, 3-Tier `compose.yaml`, Network Segmentation (`internal: true`), Healthcheck Readiness, `read_only: true` + `tmpfs`, `/run/secrets`, Resource Limits, and Deployment-Level Interview Traps.

---

## 1. Why Reverse Proxies & Docker Compose Exist

### The Restaurant Analogy (30-Second Interview Answer)
* **Backend API (`app` / Flask) = The Chef:** Built for business logic and database queries—not for handling thousands of slow client connections, TLS/SSL encryption, or direct internet attacks.
* **Reverse Proxy (`proxy` / Nginx) = The Front-Desk Manager:** Sits at the public entrance (`8089:80`), buffers slow connections, terminates HTTPS, and forwards clean requests over a private internal network (`http://app:5000`).

| Architecture | Pros | Cons |
|---|---|---|
| **Direct Access (No Proxy)**<br>`User -> Flask:5000` | Zero extra config; fast for local prototypes; fewer moving parts. | Exposes backend IP/port directly; weak concurrency; hard to manage SSL; cannot load-balance replicas. |
| **Reverse Proxy Stack**<br>`User -> Nginx:80 -> Flask:5000` | Hides backend on private network; handles 10k+ concurrent connections; centralizes SSL; enables horizontal scaling. | Extra config file (`nginx.conf`); one extra hop; misconfigurations cause `502 Bad Gateway`. |

---

## 2. Production-Hardened `Dockerfile` (Multi-Stage + Non-Root + Read-Only Ready)

```dockerfile
# Stage 1: Builder (compilers, pip, and build caches stay here)
FROM python:3.13-slim AS builder
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Stage 2: Minimal Runtime Image (shipped to production)
FROM python:3.13-slim
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd -m -u 1001 appuser
WORKDIR /app
COPY app.py .
RUN chown -R appuser:appuser /app

USER appuser
EXPOSE 5000
CMD ["python", "app.py"]
```

### Key Build & Security Rules
* **Only the last `FROM` becomes the final image:** `docker images` lists only Stage 2 (~150–230 MB vs. ~1 GB for full Debian `python:3.13`). Stage 1 stays in `Build Cache` (`docker system df`).
* **`PYTHONDONTWRITEBYTECODE=1`:** Prevents Python from trying to write `.pyc` files when the container runs with `read_only: true`.
* **`USER appuser` (UID `1001`):** Drops `root` (UID `0`) privileges before `CMD` executes.

---

## 3. Production 3-Tier `compose.yaml` Reference

```text
Internet ──(8089:80)──▶ [ proxy (read_only) ]
                               │
                        (frontend-net)
                               ▼
                        [  app (healthy)   ] ◀── /run/secrets/app_token
                               │
                  (backend-net: internal: true)
                               ▼
                        [ redis (air-gapped) ]
```

```yaml
services:
  redis:
    image: redis:alpine
    networks:
      - backend-net
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5

  app:
    build: .
    image: app:v1
    read_only: true
    tmpfs:
      - /tmp
    depends_on:
      redis:
        condition: service_healthy
    networks:
      - frontend-net
      - backend-net
    secrets:
      - app_token
    deploy:
      resources:
        limits:
          memory: 128M
          cpus: "0.5"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:5000/health')"]
      interval: 3s
      timeout: 3s
      retries: 3

  proxy:
    image: nginx:alpine
    read_only: true
    depends_on:
      app:
        condition: service_healthy
    networks:
      - frontend-net
    volumes:
      - ./nginx.conf:/etc/nginx/conf.d/default.conf:ro
    ports:
      - "8089:80"
    tmpfs:
      - /var/cache/nginx
      - /var/run

networks:
  frontend-net:
  backend-net:
    internal: true

secrets:
  app_token:
    file: ./api_token.txt
```

### 4 Production Code-Review Fixes Applied Above
1. **No hardcoded `container_name`:** Hardcoding `container_name` breaks `docker compose up -d --scale app=3` with a naming collision. Let Compose auto-name replicas so internal DNS load-balances across `app`.
2. **Accurate image tags:** `python:3.13-slim` is Debian-based, not Alpine—tag it `app:v1` or `app:slim` so teammates don't run `apk` commands against it.
3. **`tmpfs: [/tmp]` on `read_only` Python apps:** Prevents crashes when libraries write temporary files while keeping the root filesystem immutable.
4. **Strict 2-space YAML list indentation:** Every `-` item must be indented under its parent key (`networks:`, `ports:`, `volumes:`, `secrets:`) to pass strict CI/CD YAML linters.

---

## 4. Network Error Signatures & Essential Compose Commands

### The 3 Network Error Signatures
| Error Message | Root Cause |
|---|---|
| **`Connection refused`** | Host port is not open at all (`proxy` is stopped or `ports:` is missing). |
| **`Connection reset by peer`** | Host port is open, but nothing inside the container is listening on the mapped target port (e.g., port mismatch `"8088:8088"` vs. `listen 80;` or Nginx crashed on startup). |
| **`502 Bad Gateway`** | Nginx (`proxy`) is healthy and speaking HTTP, **but** cannot reach the upstream backend (`app:5000` crashed, wrong service name in `proxy_pass`, or Flask bound to `127.0.0.1` instead of `0.0.0.0`). |

### Core `docker compose` CLI Commands
```bash
docker compose config                  # Validate YAML syntax & merged configuration
docker compose up -d --build           # Build images, create networks, and start stack
docker compose up -d --force-recreate  # Recreate containers (fixes stale single-file bind mount inodes)
docker compose ps -a                   # Check container status and (healthy) state
docker compose logs -f proxy           # Stream logs for a specific service
docker compose exec app whoami         # Verify non-root execution (appuser)
docker compose down                    # Stop and remove containers + auto-created networks
```

---

## 5. Deployment-Level Interviewer Traps (Q&A)

### Trap 1: `depends_on` vs. `condition: service_healthy`
* **Q:** *"If I write `depends_on: [redis]` in `compose.yaml`, doesn't Docker already wait for Redis to be ready before starting Flask?"*
* **A:** **No.** Plain `depends_on` only waits for the container's **PID 1 process to launch** (`Started`), not for Redis or a database inside it to bind its port or finish loading data into RAM. Adding `condition: service_healthy` forces Compose to wait until the `healthcheck` probe (`redis-cli ping`) actually returns exit code `0`.

### Trap 2: `internal: true` Network vs. Published `ports:`
* **Q:** *"Your `redis` container is attached ONLY to `backend-net` with `internal: true`. If a developer accidentally adds `ports: ["6379:6379"]` to `redis`, is it still protected from the outside world?"*
* **A:** **No—and that is a critical security hole.** `internal: true` only blocks outbound internet routing and cross-network container traffic. Adding `ports:` creates an `iptables` DNAT rule directly on the host interface, exposing Redis to the outside world anyway. Never attach `ports:` to an internal data tier.

### Trap 3: `environment:` Variables vs. Docker `secrets:`
* **Q:** *"Why not just pass `API_TOKEN=prod-secret-9988` under `environment:` in `compose.yaml` instead of mounting `/run/secrets/app_token`?"*
* **A:** Environment variables leak across multiple surfaces: anyone with `docker inspect` sees them in plain text, child processes inherit them automatically, crash logs often dump `os.environ`, and `ENV` instructions inside a `Dockerfile` remain baked into image layer history. Docker `secrets:` mounts a file inside an **in-memory `tmpfs` (`/run/secrets/...`)**—it never touches disk, never appears in `docker inspect`, and vanishes when the container stops.

### Trap 4: `read_only: true` + `tmpfs` Forensics
* **Q:** *"Why combine `read_only: true` with `tmpfs` (RAM) for `/var/cache/nginx` and `/tmp` instead of attaching a regular writable volume?"*
* **A:** Two reasons: (1) **Zero persistence for attackers**—if an attacker exploits an app vulnerability and drops a payload into `/tmp`, restarting the container wipes RAM completely, whereas a persistent volume would retain the malicious file; (2) **I/O speed**—Nginx cache and PID files operate in memory with zero disk overhead.

### Trap 5: `deploy.resources.limits` & OOM Exit Code `137`
* **Q:** *"You capped `app` at `memory: 128M`. What happens if your Python code has a memory leak and tries to allocate 150 MB?"*
* **A:** `memory: 128M` enforces a hard **Linux cgroup** limit. The moment the container crosses 128 MB, the kernel's **OOM (Out-Of-Memory) Killer** immediately terminates the process with exit code **`137`** (`128 + 9 SIGKILL`).

### Trap 6: Read-Only Config Mounts (`:ro`) & Inode Staleness
* **Q:** *"Why mount `./nginx.conf:/etc/nginx/conf.d/default.conf:ro`, and why might editing `nginx.conf` on the host not immediately appear inside a running container?"*
* **A:** `:ro` prevents a compromised Nginx process from tampering with its own routing rules. Because Linux bind-mounts single files by **inode**, editors that save files via atomic rename create a new inode—requiring `docker compose restart proxy` or `docker compose up -d --force-recreate` to pick up the new inode.
---

## Progress Tracker
- [x] **Stage 0:** WSL2 sandbox user (`devopslab`), `useradd` vs `adduser`, `sudo`/`docker` group security
- [x] **Stage 1 — Lesson 1:** Container internals (namespaces/cgroups), `docker run` syntax, `CMD` vs `ENTRYPOINT`
- [x] **Stage 1 — Lesson 2:** `docker exec`, `docker inspect`, Copy-on-Write & ephemeral storage
- [x] **Stage 1 — Lesson 3:** Writing a `Dockerfile` from scratch (`FROM`, `WORKDIR`, `COPY`, `EXPOSE`, `docker build`, Cattle vs. Pets)
- [x] **Stage 1 — Lesson 4 (Theory done — hands-on drill next):** `RUN`, Layer Caching, and `.dockerignore`
- [x] **Stage 1 — Lesson 5:** Volumes & Bind Mounts (Storage Persistence)
- [x] **Stage 1 — Lesson 6:** Docker Networking & Container-to-Container DNS
- [ ] **Stage 1 — Lesson 7:** Multi-Stage Builds, Non-Root Security & `docker compose`
