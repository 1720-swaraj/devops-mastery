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

---

## Progress Tracker
- [x] **Stage 0:** WSL2 sandbox user (`devopslab`), `useradd` vs `adduser`, `sudo`/`docker` group security
- [x] **Stage 1 — Lesson 1:** Container internals (namespaces/cgroups), `docker run` syntax, `CMD` vs `ENTRYPOINT`
- [x] **Stage 1 — Lesson 2:** `docker exec`, `docker inspect`, Copy-on-Write & ephemeral storage
- [x] **Stage 1 — Lesson 3:** Writing a `Dockerfile` from scratch (`FROM`, `WORKDIR`, `COPY`, `EXPOSE`, `docker build`, Cattle vs. Pets)
- [ ] **Stage 1 — Lesson 4 (Theory done — hands-on drill next):** `RUN`, Layer Caching, and `.dockerignore`
- [ ] **Stage 1 — Lesson 5:** Volumes & Bind Mounts (Storage Persistence)
- [ ] **Stage 1 — Lesson 6:** Docker Networking & Container-to-Container DNS
- [ ] **Stage 1 — Lesson 7:** Multi-Stage Builds, Non-Root Security & `docker compose`
