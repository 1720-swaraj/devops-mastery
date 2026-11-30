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
  * **Answer:** **No.** The `docker` group grants **root-equivalent privileges** without a password. Any user in the `docker` group can mount the host's root filesystem (`docker run -v /:/host -it alpine chroot /host`) and take over the machine. It is fine on a local dev workstation, but never handed out casually in production.

### 3. Shell Precision (Small Habits That Prevent Outages)
* **Overwrite (`>`) vs. Append (`>>`):**
  * `echo "text" > file` — Truncates the file to 0 bytes and writes fresh content.
  * `echo "text" >> file` — Appends to the end of the file without deleting existing lines.
* **Absolute vs. Relative Paths:**
  * Always use leading slashes for system paths (`/usr/share/nginx/html/index.html`). Relative paths (`usr/share/...`) only work by luck when `pwd` happens to be `/` and will silently break scripts executed from any other directory.

---

## Stage 1: Docker Mastery

### Lesson 1 — Container Architecture, Lifecycle & `CMD` vs. `ENTRYPOINT`

#### 1. Mental Model: Why Containers Are NOT Lightweight VMs
A Virtual Machine virtualizes hardware via a hypervisor and boots a **full guest OS kernel** (GBs of RAM, minutes to boot).  
A Docker container is simply an **isolated Linux process** sharing the **host's Linux kernel**, built on two kernel primitives:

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
| `docker ps` / `docker ps -a` | Lists running containers (`-a` includes exited/crashed ones). | Check the `STATUS` column for exit codes (`Exited (0)` = clean, `Exited (137)` = SIGKILL/OOM). |
| `docker logs <name>` | Reads `STDOUT` and `STDERR` of PID 1 inside the container. | Use the container `--name` you assigned instead of copying random hashes. Add `-f` to stream live logs. |
| `docker rm -f <name>` | Sends `SIGKILL` and removes the container + its writable layer. | In production, prefer `docker stop` (sends `SIGTERM` for graceful shutdown, waits 10s, then `SIGKILL`) before `docker rm`. |

#### 4. `CMD` vs. `ENTRYPOINT` (Top Docker Interview Question)
Both define what runs when a container starts, but they behave very differently when you pass `[COMMAND]` after `IMAGE`:

| Dockerfile Setup | `docker run myimg` | `docker run myimg 8.8.8.8` | Use Case |
|---|---|---|---|
| **`CMD ["ping", "google.com"]`** only | Runs `ping google.com` | **Completely replaces `CMD`** -> tries to execute `8.8.8.8` (fails) | Default command that users are allowed to replace (e.g., running `/bin/bash` instead of a server). |
| **`ENTRYPOINT ["ping"]`** only | Runs `ping` (missing arg) | Appends arg -> runs `ping 8.8.8.8` | Turns a container into a fixed CLI executable (e.g., `trivy`, `gitleaks`). |
| **`ENTRYPOINT ["ping"]` + `CMD ["google.com"]`** | Runs `ping google.com` | `8.8.8.8` **overrides `CMD` only** -> runs `ping 8.8.8.8` | Fixed executable with overridable default arguments (best practice for tools). |

* **How to override `ENTRYPOINT` if you ever must:** Pass `--entrypoint` *before* the image name:
  ```bash
  docker run --rm --entrypoint /bin/sh myimg
  ```

---

### Lesson 2 — Inside a Running Container (`exec`, `inspect`, & Ephemeral Storage)

#### 1. Stepping Inside a Running Container (`docker exec`)
```bash
docker exec -it web-exec /bin/bash
```
* **What happens under the hood:** Docker spawns a **new secondary process** (`/bin/bash`) inside the *same* Linux namespaces as the running container.
* **Flag breakdown:**
  * `-i` (`--interactive`): Keeps `STDIN` open so your keyboard input reaches the shell.
  * `-t` (`--tty`): Allocates a pseudo-terminal so you get a formatted prompt and line editing.
* **Shell choice:** Debian/Ubuntu-based images usually include `/bin/bash`. Minimal images like `alpine` only include `/bin/sh`. Ultra-minimal `distroless` or `scratch` images have **no shell at all** (so `docker exec` fails by design for security).
* **Critical distinction — `docker exec` vs. `docker attach`:**
  * Typing `exit` inside **`docker exec`** only terminates your temporary shell process. The container stays alive because **PID 1** (e.g., Nginx) is untouched.
  * Typing `exit` or `Ctrl+C` inside **`docker attach`** sends the signal directly to **PID 1**, which **stops the entire container**.

#### 2. Inspecting Container Internals (`docker inspect`)
```bash
# Full JSON metadata (mounts, env vars, restart policy, network, state)
docker inspect web-exec

# Extract a specific field using Go templates (essential for scripts & debugging)
docker inspect --format '{{.NetworkSettings.IPAddress}}' web-exec
```

#### 3. Copy-on-Write (CoW) & The Ephemeral Filesystem Rule
* Image layers are **read-only** and shared across all containers using that image.
* When a container modifies an existing file (like `/usr/share/nginx/html/index.html`), the storage driver (`overlay2`) copies that file up into the container's **thin writable layer** and edits the copy (**Copy-on-Write**).
* **Consequence:** When the container is removed (`docker rm`), its writable layer is **permanently destroyed**.
* **Production rule:** Containers must be **stateless and disposable**. Never "fix" a running container by `exec`-ing in and editing files—that causes configuration drift and vanishes on the next restart. Bake config/code into the image (`Dockerfile`), or persist state externally (Volumes / Bind Mounts).

---

## 20+ Year DevOps Interviewer — Rapid-Fire Grill Sheet

Test yourself by answering these out loud without looking up:

1. **Q:** *"If a container doesn't have its own kernel, how can I run an Ubuntu container on an Alpine or Debian host?"*  
   **A:** Linux distributions (Ubuntu, Debian, Alpine) differ in **userspace** (libraries like `glibc` vs `musl`, package managers like `apt` vs `apk`, utilities). They all speak the same Linux kernel system calls (`syscalls`). The container brings its own userspace filesystem and shares the host's Linux kernel.
2. **Q:** *"Why did my container exit immediately with `Exited (0)` right after `docker run -d ubuntu`?"*  
   **A:** A container only lives as long as its **PID 1 process** stays running in the foreground. Ubuntu's default `CMD` is `/bin/bash`; without `-it` (an attached interactive terminal), Bash sees EOF on STDIN and exits immediately, stopping the container.
3. **Q:** *"What is the difference between `docker stop` and `docker kill` (or `docker rm -f`)?"*  
   **A:** `docker stop` sends `SIGTERM` (15) to PID 1, giving the app a grace period (default 10s) to finish active requests and close DB connections cleanly before sending `SIGKILL` (9). `docker kill` / `rm -f` sends `SIGKILL` immediately, risking corrupted writes or dropped requests.
4. **Q:** *"You edited `index.html` inside a running Nginx container and verified it with `curl`. Two days later the host reboots and the container is recreated—your change is gone. Why?"*  
   **A:** The edit lived only in the container's ephemeral writable layer (`overlay2`). Recreating the container creates a fresh writable layer from the original read-only image. Permanent changes belong in a rebuilt image (`Dockerfile`) or a mounted volume.
5. **Q:** *"Why does `docker exec -it <container> /bin/bash` fail on some production containers?"*  
   **A:** Either the base image is Alpine (uses `/bin/sh`, not Bash) or it is a hardened `distroless`/`scratch` image with no shell binary installed to reduce the attack surface.

---

## Progress Tracker
- [x] **Stage 0:** WSL2 sandbox user (`devopslab`), `useradd` vs `adduser`, `sudo`/`docker` groups
- [x] **Stage 1 — Lesson 1:** Container internals (namespaces/cgroups), `docker run` syntax, `CMD` vs `ENTRYPOINT`
- [x] **Stage 1 — Lesson 2:** `docker exec`, `docker inspect`, Copy-on-Write & ephemeral storage
- [ ] **Stage 1 — Lesson 3 (Next):** Writing your first `Dockerfile` from scratch (`FROM`, `WORKDIR`, `COPY`, `EXPOSE`, `docker build`)
- [ ] **Stage 1 — Lesson 4:** `RUN`, Layer Caching, and `.dockerignore`
- [ ] **Stage 1 — Lesson 5:** Volumes & Bind Mounts (Storage Persistence)
- [ ] **Stage 1 — Lesson 6:** Docker Networking & Container-to-Container DNS
- [ ] **Stage 1 — Lesson 7:** Multi-Stage Builds, Non-Root Security & `docker compose`
