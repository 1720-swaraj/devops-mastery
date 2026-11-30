# Stage 1 — Lesson 4: `RUN`, Layer Caching, and `.dockerignore`

> **Lab Folder:** `~/devops-mastery/lesson4-caching` | **Goal:** Optimize Docker build times with layer caching and prevent secret/bloat leaks with `.dockerignore`.

---

## 1. `RUN` vs. `CMD`
| Instruction | When It Runs | What It Does | Example |
|---|---|---|---|
| **`RUN`** | **Build time** (`docker build`) | Executes commands and commits filesystem changes into a permanent read-only image layer. | `RUN pip install --no-cache-dir -r requirements.txt` |
| **`CMD`** | **Run time** (`docker run`) | Defines the default process that starts when a container launches from the image. | `CMD ["python", "app.py"]` |

---

## 2. How Layer Caching Works (Top-Down Invalidation)
Docker caches every instruction in a `Dockerfile` as an immutable layer:
* If an instruction and its input files have **not changed**, Docker reuses the cached layer (`CACHED`) in milliseconds.
* **The moment one layer changes, Docker invalidates that layer AND every layer below it.**

### The Golden Ordering Rule
Place steps that change **rarely** (base image, dependency installation) at the **top**, and steps that change **frequently** (application source code) at the **bottom**.

```dockerfile
# GOOD ORDER — Editing app.py reuses the cached pip install layer (~1s rebuild)
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
EXPOSE 5000
CMD ["python", "app.py"]
```

* **Bad Order:** Putting `COPY . .` *before* `RUN pip install` forces Docker to re-download and reinstall all dependencies every time you edit a single line of `app.py`.
* **Why `--no-cache-dir`?** Stops `pip` from saving downloaded `.whl` cache files inside the image layer, keeping the final image smaller.

---

## 3. `.dockerignore`
Works like `.gitignore`, excluding local files **before** Docker sends the build context (`.`) to the daemon.

```text
__pycache__
.git
.env
```

* **Performance:** Prevents sending gigabytes of local folders (`.venv`, `node_modules`, `.git`) to the Docker daemon on every build.
* **Security:** Docker ignores `.gitignore` completely. Without `.dockerignore`, `COPY . .` bakes local `.env` secrets and `.git` history directly into immutable image layers.

---

## 4. Commands Used in This Lab
```bash
# Build #1 (Cold build — installs Flask from scratch)
docker build -t flask-cache:v1 .

# Edit app.py ("Hello v1" -> "Hello v2"), then Build #2 (Hits CACHED on RUN pip install)
docker build -t flask-cache:v2 .

# Run, verify, and clean up
docker run -d -p 5000:5000 --name flask-test flask-cache:v2
curl http://localhost:5000
docker rm -f flask-test
```

---

## 5. Interview Rapid-Fire Check
1. **Q:** *Why does `COPY requirements.txt .` come before `COPY . .`?*  
   **A:** Layer cache optimization. Invalidating any layer invalidates all layers below it. Installing dependencies before copying app code keeps dependency layers cached during frequent code edits.
2. **Q:** *Why isn't `.gitignore` enough to protect `.env` files during a Docker build?*  
   **A:** `docker build` does not read `.gitignore`. You must list `.env` in `.dockerignore` to prevent it from entering the build context and image layers.
