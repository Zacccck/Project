"""
Live preview for generated full-stack apps (v2).

Launches an E2B sandbox that runs BOTH the generated frontend (Vite dev) and
backend (Spring Boot via Maven). Vite's proxy forwards `/api/*` to the
local Spring Boot on port 8080 so the iframe makes working API calls
against real generated backend code.

Architecture:
  [browser iframe]  →  [e2b host URL :5173]  →  [Vite dev]
                                                   │
                                         proxy /api/*, /actuator/*
                                                   ▼
                                            [Spring Boot :8080]

Cold-start cost: ~2–3 minutes on first launch. Maven isn't in the default
e2b `code-interpreter-v1` template, so we download a tarball into /opt on
each sandbox, then `mvn spring-boot:run` pulls Spring deps from Maven
Central. Subsequent requests (same sandbox) are warm.

Fail-soft: if backend install/boot fails, we still return the frontend-only
preview so the user sees the UI shell. `backend_running=false` is set on
the session so the panel can tell them "API calls won't work".
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

E2B_API_KEY = os.getenv("E2B_API_KEY", "")
PREVIEW_ENABLED = bool(E2B_API_KEY)
PREVIEW_TIMEOUT_SECONDS = int(os.getenv("PREVIEW_TIMEOUT", "900"))  # 15 min
VITE_PORT = 5173
BACKEND_PORT = 8080
MAVEN_VERSION = "3.9.9"
GRADLE_VERSION = "8.10.2"

# Defensive URL rewrite: generators sometimes hardcode
# http://localhost:8080 or http://127.0.0.1:8080 in the frontend code. From
# the iframe those resolve to the *user's* machine, not the sandbox. We
# strip the prefix so calls become relative `/api/...` and flow through the
# Vite proxy to the sandbox-local backend.
_LOCALHOST_BACKEND_RE = re.compile(
    r"https?://(?:localhost|127\.0\.0\.1)(?::8080)?(?=/)"
)


@dataclass
class PreviewSession:
    """A live preview instance tied to one project."""
    project_id: str
    url: str
    sandbox_id: str
    started_at: str
    expires_at: str
    backend_running: bool = False
    backend_error: str = ""
    sandbox: Any = field(repr=False, default=None)


_sessions: dict[str, PreviewSession] = {}
_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _rewrite_frontend_urls(files: dict[str, str]) -> dict[str, str]:
    """Rewrite absolute http://localhost:8080 references to relative paths."""
    patched: dict[str, str] = {}
    for path, content in files.items():
        if path.endswith((".ts", ".tsx", ".js", ".jsx", ".json", ".env", ".mjs")):
            patched[path] = _LOCALHOST_BACKEND_RE.sub("", content)
        else:
            patched[path] = content
    return patched


def _resolve_work_dir(files: dict[str, str], marker: str, default: str) -> str:
    """Find the directory containing a marker file (package.json / pom.xml)."""
    marker_file = next((f for f in files if f.endswith(marker)), None)
    if not marker_file:
        return default
    rel_dir = marker_file.rsplit("/", 1)[0] if "/" in marker_file else ""
    return f"/app/{rel_dir}" if rel_dir else "/app"


def _ensure_vite_env_dts(sandbox: Any, work_dir: str, files: dict[str, str]) -> None:
    if any(f.endswith("vite-env.d.ts") for f in files):
        return
    sandbox.files.write(
        f"{work_dir}/src/vite-env.d.ts",
        '/// <reference types="vite/client" />\n'
        "declare module '*.module.css' {\n"
        "  const classes: { readonly [key: string]: string };\n"
        "  export default classes;\n"
        "}\n"
        "declare module '*.module.scss' {\n"
        "  const classes: { readonly [key: string]: string };\n"
        "  export default classes;\n"
        "}\n",
    )


_DEFAULT_INDEX_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Preview</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/{entry}"></script>
  </body>
</html>
"""


def _ensure_package_json(sandbox: Any, work_dir: str, files: dict[str, str]) -> None:
    """Without package.json, `npm install` exits 254 with ENOENT. When the
    generator drops it entirely (common when the PM's file budget cuts
    scaffolding), inject a minimal React+Vite manifest covering the common
    deps the generator is likely importing."""
    if any(
        f.endswith("package.json") and "/node_modules/" not in f for f in files
    ):
        return
    import json

    is_ts = any(f.endswith((".tsx", ".ts")) for f in files)
    # Scan generated code for libs so the injected manifest actually resolves
    # what the app imports — otherwise the user sees "Cannot find module X".
    all_code = "\n".join(
        content for path, content in files.items()
        if path.endswith((".ts", ".tsx", ".js", ".jsx"))
    )
    optional_deps: dict[str, str] = {}
    if "framer-motion" in all_code:
        optional_deps["framer-motion"] = "^11.0.0"
    if "lucide-react" in all_code:
        optional_deps["lucide-react"] = "^0.400.0"
    if "react-router" in all_code:
        optional_deps["react-router-dom"] = "^6.26.0"
    if "axios" in all_code:
        optional_deps["axios"] = "^1.7.0"

    pkg: dict[str, Any] = {
        "name": "generated-frontend",
        "private": True,
        "version": "1.0.0",
        "type": "module",
        "scripts": {"dev": "vite", "build": "vite build"},
        "dependencies": {
            "react": "^18.3.1",
            "react-dom": "^18.3.1",
            **optional_deps,
        },
        "devDependencies": {
            "@vitejs/plugin-react": "^4.3.1",
            "vite": "^5.4.0",
        },
    }
    if is_ts:
        pkg["devDependencies"]["typescript"] = "^5.4.0"
        pkg["devDependencies"]["@types/react"] = "^18.3.0"
        pkg["devDependencies"]["@types/react-dom"] = "^18.3.0"
    if "tailwind" in all_code.lower() or any(
        "tailwind.config" in f for f in files
    ):
        pkg["devDependencies"]["tailwindcss"] = "^3.4.0"
        pkg["devDependencies"]["postcss"] = "^8.4.0"
        pkg["devDependencies"]["autoprefixer"] = "^10.4.0"
    sandbox.files.write(
        f"{work_dir}/package.json", json.dumps(pkg, indent=2)
    )


def _ensure_vite_index_html(sandbox: Any, work_dir: str, files: dict[str, str]) -> None:
    """Vite treats `index.html` as the entry module. Generated plans occasionally
    omit it (esp. when the PM's file-count budget squeezes out scaffolding),
    producing 'Could not resolve entry module "index.html"'. Inject a minimal
    default pointing at whichever main.* entry the frontend did generate so the
    app still boots. No-op when an index.html was already produced."""
    # Only consider top-level index.html inside the work dir — skip any that
    # ended up nested in node_modules or dist directories.
    if any(
        f.endswith("index.html") and "/node_modules/" not in f and "/dist/" not in f
        for f in files
    ):
        return
    entry_candidates = ("main.tsx", "main.jsx", "main.ts", "main.js")
    entry = next(
        (
            c
            for c in entry_candidates
            if any(f.endswith(f"src/{c}") for f in files)
        ),
        "main.tsx",
    )
    sandbox.files.write(
        f"{work_dir}/index.html",
        _DEFAULT_INDEX_HTML.format(entry=entry),
    )


JDK_HOME = "/usr/lib/jvm/java-21-openjdk-amd64"


def _install_jdk21(sandbox: Any) -> None:
    """Install OpenJDK 21 via apt. The e2b template ships JDK 11, but Spring
    Boot 3.x requires 17+. Debian 13 (trixie) ships 21 by default. The sandbox
    user has passwordless sudo."""
    from e2b.sandbox.commands.command_handle import CommandExitException

    try:
        check = sandbox.commands.run(
            f'test -x {JDK_HOME}/bin/java && echo ok || echo missing',
            timeout=10,
        )
        if "ok" in (check.stdout or ""):
            return
    except CommandExitException:
        pass

    try:
        sandbox.commands.run(
            "sudo -n apt-get update -qq && "
            "sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "
            "openjdk-21-jdk-headless ca-certificates-java",
            timeout=240,
        )
    except CommandExitException as ce:
        tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
        raise RuntimeError(f"JDK 21 install failed (exit {ce.exit_code}): {tail}")


def _install_maven(sandbox: Any) -> None:
    """Download and extract Apache Maven into $HOME/maven. Idempotent."""
    from e2b.sandbox.commands.command_handle import CommandExitException

    try:
        check = sandbox.commands.run(
            'test -x "$HOME/maven/bin/mvn" && echo ok || echo missing',
            timeout=10,
        )
        if "ok" in (check.stdout or ""):
            return
    except CommandExitException:
        pass

    url = (
        f"https://archive.apache.org/dist/maven/maven-3/{MAVEN_VERSION}/"
        f"binaries/apache-maven-{MAVEN_VERSION}-bin.tar.gz"
    )
    cmd = (
        'set -e && mkdir -p "$HOME/maven-install" && '
        f"curl -fsSL {url} -o $HOME/maven-install/maven.tar.gz && "
        'tar -xzf "$HOME/maven-install/maven.tar.gz" -C "$HOME/maven-install" && '
        f'ln -sfn "$HOME/maven-install/apache-maven-{MAVEN_VERSION}" "$HOME/maven" && '
        f'JAVA_HOME={JDK_HOME} "$HOME/maven/bin/mvn" -v'
    )
    try:
        sandbox.commands.run(cmd, timeout=180)
    except CommandExitException as ce:
        tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
        raise RuntimeError(f"Maven install failed (exit {ce.exit_code}): {tail}")


def _install_gradle(sandbox: Any) -> None:
    """Download Gradle tarball into $HOME/gradle. Debian's apt Gradle is
    ancient (4.x) and incompatible with Spring Boot 3.x, which requires
    Gradle 7.5+. Idempotent."""
    from e2b.sandbox.commands.command_handle import CommandExitException

    try:
        check = sandbox.commands.run(
            'test -x "$HOME/gradle/bin/gradle" && echo ok || echo missing',
            timeout=10,
        )
        if "ok" in (check.stdout or ""):
            return
    except CommandExitException:
        pass

    url = (
        f"https://services.gradle.org/distributions/"
        f"gradle-{GRADLE_VERSION}-bin.zip"
    )
    cmd = (
        'set -e && mkdir -p "$HOME/gradle-install" && '
        f"curl -fsSL {url} -o $HOME/gradle-install/gradle.zip && "
        '(command -v unzip >/dev/null 2>&1 || '
        ' sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq unzip) && '
        'unzip -q -o "$HOME/gradle-install/gradle.zip" -d "$HOME/gradle-install" && '
        f'ln -sfn "$HOME/gradle-install/gradle-{GRADLE_VERSION}" "$HOME/gradle" && '
        f'JAVA_HOME={JDK_HOME} "$HOME/gradle/bin/gradle" --version'
    )
    try:
        sandbox.commands.run(cmd, timeout=180)
    except CommandExitException as ce:
        tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
        raise RuntimeError(f"Gradle install failed (exit {ce.exit_code}): {tail}")


# --- Datasource rewrite ----------------------------------------------------
# Generated apps frequently hardcode Postgres/MySQL. The e2b sandbox has
# neither. We swap the JDBC driver to H2 (in-memory) at preview time so the
# app boots; schema is created on the fly via Hibernate ddl-auto=update.

_POSTGRES_DEP_RE = re.compile(
    r"""^[ \t]*(?:runtimeOnly|implementation|compile)\s*['"]org\.postgresql:postgresql[^'"]*['"].*\n""",
    re.MULTILINE,
)
_MYSQL_DEP_RE = re.compile(
    r"""^[ \t]*(?:runtimeOnly|implementation|compile)\s*['"](?:com\.mysql|mysql):(?:mysql-connector-j|mysql-connector-java)[^'"]*['"].*\n""",
    re.MULTILINE,
)
_POM_POSTGRES_RE = re.compile(
    r"<dependency>\s*<groupId>org\.postgresql</groupId>.*?</dependency>",
    re.DOTALL,
)
_POM_MYSQL_RE = re.compile(
    r"<dependency>\s*<groupId>(?:com\.mysql|mysql)</groupId>.*?</dependency>",
    re.DOTALL,
)

_H2_APPLICATION_YML = """\
server:
  port: 8080
spring:
  datasource:
    url: jdbc:h2:mem:preview;MODE=PostgreSQL;DB_CLOSE_DELAY=-1
    driver-class-name: org.h2.Driver
    username: sa
    password: ''
  jpa:
    hibernate:
      ddl-auto: update
    properties:
      hibernate:
        dialect: org.hibernate.dialect.H2Dialect
  h2:
    console:
      enabled: false
  sql:
    init:
      mode: never
"""

_H2_APPLICATION_PROPERTIES = """\
server.port=8080
spring.datasource.url=jdbc:h2:mem:preview;MODE=PostgreSQL;DB_CLOSE_DELAY=-1
spring.datasource.driver-class-name=org.h2.Driver
spring.datasource.username=sa
spring.datasource.password=
spring.jpa.hibernate.ddl-auto=update
spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.H2Dialect
spring.sql.init.mode=never
"""


def _rewrite_datasource_to_h2(files: dict[str, str]) -> dict[str, str]:
    """Swap Postgres/MySQL deps for H2 and overwrite application.yml/properties.

    Runs in-place on a copy. We overwrite rather than patch the config files
    because generated datasource blocks vary wildly (env vars, hosts, auth)
    and a surgical edit is brittle.
    """
    out: dict[str, str] = {}
    has_gradle = any(f.endswith("build.gradle") or f.endswith("build.gradle.kts") for f in files)
    has_pom = any(f.endswith("pom.xml") for f in files)

    for path, content in files.items():
        new = content

        if has_gradle and (path.endswith("build.gradle") or path.endswith("build.gradle.kts")):
            # Strip postgres/mysql, inject H2
            new = _POSTGRES_DEP_RE.sub("", new)
            new = _MYSQL_DEP_RE.sub("", new)
            if "com.h2database:h2" not in new:
                new = re.sub(
                    r"(dependencies\s*\{\s*\n)",
                    r"\1    runtimeOnly 'com.h2database:h2'\n",
                    new,
                    count=1,
                )

        if has_pom and path.endswith("pom.xml"):
            new = _POM_POSTGRES_RE.sub("", new)
            new = _POM_MYSQL_RE.sub("", new)
            if "com.h2database" not in new:
                h2_dep = (
                    "<dependency>"
                    "<groupId>com.h2database</groupId>"
                    "<artifactId>h2</artifactId>"
                    "<scope>runtime</scope>"
                    "</dependency>"
                )
                # Insert before the closing </dependencies> of the first deps block.
                new = re.sub(r"</dependencies>", h2_dep + "</dependencies>", new, count=1)

        # Replace application config wholesale.
        if path.endswith("application.yml") or path.endswith("application.yaml"):
            new = _H2_APPLICATION_YML
        elif path.endswith("application.properties"):
            new = _H2_APPLICATION_PROPERTIES
        # Profile variants (dev/prod) — same treatment, so generator-chosen profile still boots.
        elif re.search(r"application-[\w-]+\.(ya?ml)$", path):
            new = _H2_APPLICATION_YML
        elif re.search(r"application-[\w-]+\.properties$", path):
            new = _H2_APPLICATION_PROPERTIES

        out[path] = new

    return out


def _start_node_backend(
    sandbox: Any,
    backend_files: dict[str, str],
    pkg_json_file: str,
) -> tuple[bool, str]:
    """
    Write backend files and boot a Node.js (Express) server on :8080.

    Returns (success, error_tail). Mirrors `_start_backend`'s contract.

    Strategy:
      1. Write every file into /app/{path}.
      2. `npm install` in the backend work dir.
      3. Resolve entry: prefer `scripts.start`, else common conventions
         (src/server.ts → src/server.js → …). TS entries run via `npx tsx`.
      4. Poll curl :8080 + log regex for readiness. Node boots fast (~5s
         after deps install); 60s is generous.
    """
    from e2b.sandbox.commands.command_handle import CommandExitException
    import json as _json

    # Namespace defense: if the generator put backend files at /app root
    # (no `backend/` prefix), they'd collide with frontend package.json /
    # src/ / tsconfig.json when we write the frontend next. Auto-prefix
    # everything under `backend/` so the two stacks live side-by-side.
    # Relative imports inside the backend still resolve because all files
    # move together.
    root_work = _resolve_work_dir(backend_files, "package.json", "/app")
    if root_work == "/app":
        backend_files = {f"backend/{k}": v for k, v in backend_files.items()}
        pkg_json_file = f"backend/{pkg_json_file}"

    # Write files first so npm install has a manifest on disk.
    for filepath, content in backend_files.items():
        full_path = f"/app/{filepath}"
        dir_path = "/".join(full_path.split("/")[:-1])
        sandbox.files.make_dir(dir_path)
        sandbox.files.write(full_path, content)

    work_dir = _resolve_work_dir(backend_files, "package.json", "/app")

    try:
        sandbox.commands.run(
            f"cd {work_dir} && npm install --no-audit --no-fund 2>&1",
            timeout=240,
        )
    except CommandExitException as ce:
        tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
        return False, f"npm install failed (exit {ce.exit_code}): {tail}"

    # Parse package.json to inspect scripts / main.
    try:
        pkg = _json.loads(backend_files[pkg_json_file])
    except Exception:
        pkg = {}
    scripts = (pkg.get("scripts") or {}) if isinstance(pkg, dict) else {}
    start_script = scripts.get("start") or scripts.get("dev")

    # If the package.json has no runnable script, fall back to auto-detecting
    # an entry file. Covers generators that omit scripts but still produce
    # src/server.ts.
    rel_prefix = ""
    if work_dir != "/app":
        rel_prefix = work_dir[len("/app/"):]

    def _has(rel: str) -> bool:
        full = f"{rel_prefix}/{rel}" if rel_prefix else rel
        return any(f == full or f.endswith(f"/{full}") for f in backend_files)

    entry_candidates = (
        "src/server.ts", "src/index.ts", "src/app.ts",
        "src/server.js", "src/index.js", "src/app.js",
        "server.ts", "server.js", "index.ts", "index.js",
    )
    detected_entry = next((c for c in entry_candidates if _has(c)), None)
    is_ts = bool(detected_entry and detected_entry.endswith(".ts"))
    if not detected_entry:
        is_ts = any(f.endswith((".ts", ".tsx")) for f in backend_files)

    if start_script:
        launch_cmd = (
            f"cd {work_dir} && "
            f"PORT=8080 nohup npm run "
            f"{'start' if 'start' in scripts else 'dev'} "
            f"> /tmp/backend.log 2>&1 &"
        )
        launch_label = "npm run"
    elif is_ts:
        entry = detected_entry or "src/server.ts"
        launch_cmd = (
            f"cd {work_dir} && "
            f"PORT=8080 nohup npx --yes tsx {entry} "
            f"> /tmp/backend.log 2>&1 &"
        )
        launch_label = "tsx"
    else:
        entry = detected_entry or "src/server.js"
        launch_cmd = (
            f"cd {work_dir} && "
            f"PORT=8080 nohup node {entry} "
            f"> /tmp/backend.log 2>&1 &"
        )
        launch_label = "node"

    try:
        sandbox.commands.run(launch_cmd, background=True, timeout=10)
    except CommandExitException as ce:
        return False, f"{launch_label} launch failed (exit {ce.exit_code})"

    # Poll for readiness. We check (a) is :8080 answering? (b) log regex.
    # Node + Express typically binds within 2-5s after `npm install`.
    deadline = time.time() + 60
    last_tail = ""
    while time.time() < deadline:
        time.sleep(2)
        try:
            probe = sandbox.commands.run(
                "curl -s -o /dev/null -w '%{http_code}' "
                "--max-time 2 http://127.0.0.1:8080/ 2>/dev/null || true",
                timeout=5,
            )
            code = (probe.stdout or "").strip()
            # Any HTTP response (even 404) means the server is bound.
            if code and code != "000":
                return True, ""
        except Exception:
            pass
        try:
            log = sandbox.commands.run(
                "tail -n 200 /tmp/backend.log 2>/dev/null || true",
                timeout=5,
            )
            out = log.stdout or ""
            last_tail = out[-1500:]
            # Hard failure signals — bail early rather than waiting 60s.
            if (
                "MODULE_NOT_FOUND" in out
                or "Cannot find module" in out
                or "EADDRINUSE" in out
                or "SyntaxError" in out
                or "TSError" in out
            ):
                return False, last_tail.strip()
        except Exception:
            continue

    return False, f"timeout waiting for node backend to start. Last log:\n{last_tail}"


def _start_backend(sandbox: Any, backend_files: dict[str, str]) -> tuple[bool, str]:
    """
    Write backend files and boot the generated backend server.

    Supports:
      * Spring Boot via Maven (pom.xml) or Gradle (build.gradle[.kts])
      * Node.js / Express via package.json (delegates to `_start_node_backend`)

    Returns (success, error_tail).
    """
    from e2b.sandbox.commands.command_handle import CommandExitException

    if not backend_files:
        return False, "no backend files generated"

    pom_file = next((f for f in backend_files if f.endswith("pom.xml")), None)
    gradle_file = next(
        (f for f in backend_files
         if f.endswith("build.gradle") or f.endswith("build.gradle.kts")),
        None,
    )
    pkg_json_file = next(
        (f for f in backend_files
         if f.endswith("package.json") and "/node_modules/" not in f),
        None,
    )

    # Java manifests take precedence — a full-stack app can legitimately have
    # both a Spring Boot pom.xml and a Node frontend package.json in the
    # same backend_files slice only by mistake, but if so we still want the
    # real server (Java) to win.
    if not pom_file and not gradle_file and pkg_json_file:
        return _start_node_backend(sandbox, backend_files, pkg_json_file)

    if not pom_file and not gradle_file:
        return False, "no pom.xml, build.gradle, or package.json in backend files"

    # Swap Postgres/MySQL → H2 so the app boots without external DBs.
    backend_files = _rewrite_datasource_to_h2(backend_files)

    for filepath, content in backend_files.items():
        full_path = f"/app/{filepath}"
        dir_path = "/".join(full_path.split("/")[:-1])
        sandbox.files.make_dir(dir_path)
        sandbox.files.write(full_path, content)

    try:
        _install_jdk21(sandbox)
    except RuntimeError as e:
        return False, str(e)

    if pom_file:
        work_dir = _resolve_work_dir(backend_files, "pom.xml", "/app")
        try:
            _install_maven(sandbox)
        except RuntimeError as e:
            return False, str(e)
        env = (
            f'export JAVA_HOME={JDK_HOME} && '
            f'export PATH="$JAVA_HOME/bin:$HOME/maven/bin:$PATH" && '
        )
        launch_cmd = (
            f"{env}cd {work_dir} && "
            f"nohup mvn -q spring-boot:run -DskipTests "
            f"> /tmp/backend.log 2>&1 &"
        )
        launch_label = "mvn"
    else:
        marker = "build.gradle.kts" if gradle_file.endswith(".kts") else "build.gradle"
        work_dir = _resolve_work_dir(backend_files, marker, "/app")
        try:
            _install_gradle(sandbox)
        except RuntimeError as e:
            return False, str(e)
        env = (
            f'export JAVA_HOME={JDK_HOME} && '
            f'export PATH="$JAVA_HOME/bin:$HOME/gradle/bin:$PATH" && '
        )
        launch_cmd = (
            f"{env}cd {work_dir} && "
            f"nohup gradle bootRun -x test --no-daemon -q "
            f"> /tmp/backend.log 2>&1 &"
        )
        launch_label = "gradle"

    try:
        sandbox.commands.run(launch_cmd, background=True, timeout=10)
    except CommandExitException as ce:
        return False, f"{launch_label} launch failed (exit {ce.exit_code})"

    # Poll for Spring Boot readiness. First-run dep download + app start on
    # a cold sandbox is ~60-180s; give it generous headroom.
    deadline = time.time() + 360  # 6 min
    last_tail = ""
    while time.time() < deadline:
        time.sleep(3)
        try:
            log = sandbox.commands.run("tail -n 200 /tmp/backend.log 2>/dev/null || true", timeout=5)
            out = log.stdout or ""
            last_tail = out[-1500:]
            if re.search(r"Started \w+Application in [\d.]+ seconds", out):
                return True, ""
            if "APPLICATION FAILED TO START" in out or "BUILD FAILURE" in out:
                return False, last_tail.strip()
        except Exception:
            continue

    return False, f"timeout waiting for Spring Boot to start. Last log:\n{last_tail}"


def _write_vite_config(sandbox: Any, work_dir: str, backend_running: bool) -> None:
    """Write a preview-specific vite.config.mjs with allowedHosts + (optional) /api proxy."""
    proxy_block = ""
    if backend_running:
        proxy_block = (
            "    proxy: {\n"
            f"      '/api': {{ target: 'http://localhost:{BACKEND_PORT}', changeOrigin: true, secure: false }},\n"
            f"      '/actuator': {{ target: 'http://localhost:{BACKEND_PORT}', changeOrigin: true, secure: false }},\n"
            "    },\n"
        )
    sandbox.files.write(
        f"{work_dir}/preview.vite.config.mjs",
        "import { defineConfig } from 'vite';\n"
        "import react from '@vitejs/plugin-react';\n"
        "export default defineConfig({\n"
        "  plugins: [react()],\n"
        "  server: {\n"
        "    host: '0.0.0.0',\n"
        f"    port: {VITE_PORT},\n"
        "    strictPort: true,\n"
        "    allowedHosts: true,\n"
        "    hmr: false,\n"
        + proxy_block +
        "  },\n"
        "});\n",
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def launch_preview(
    project_id: str,
    frontend_files: dict[str, str],
    backend_files: dict[str, str] | None = None,
) -> PreviewSession:
    """
    Spin up a sandbox with Vite dev + (optionally) Spring Boot, return the URL.

    Backend is best-effort: if it fails to install/start, we still return the
    frontend-only preview with `backend_running=False` so callers can warn
    the user that API calls will 404.
    """
    if not PREVIEW_ENABLED:
        raise RuntimeError("Preview disabled: E2B_API_KEY is not set.")
    if not frontend_files:
        raise RuntimeError("No frontend files to preview.")

    from e2b_code_interpreter import Sandbox
    from e2b.sandbox.commands.command_handle import CommandExitException

    stop_preview(project_id)

    sandbox = Sandbox.create(api_key=E2B_API_KEY, timeout=PREVIEW_TIMEOUT_SECONDS)

    try:
        # 1. Start backend FIRST (slow) so Maven can download deps in
        # parallel with the Vite install below.
        backend_running = False
        backend_error = ""
        if backend_files:
            # Write backend files + launch mvn; _start_backend blocks on the
            # readiness poll inside, so we can't fully parallelize without
            # threads — but maven's dep DL happens while we continue setting
            # up frontend files below (file writes are fast either way).
            # For simplicity and clarity, serial call is fine; the cold start
            # is dominated by maven deps + spring startup regardless.
            backend_running, backend_error = _start_backend(sandbox, backend_files)
            if not backend_running:
                logger.warning("Backend preview did not start: %s", backend_error[:200])

        # 2. Frontend: rewrite absolute localhost:8080 URLs to relative,
        # then write files.
        patched_frontend = _rewrite_frontend_urls(frontend_files)
        for filepath, content in patched_frontend.items():
            full_path = f"/app/{filepath}"
            dir_path = "/".join(full_path.split("/")[:-1])
            sandbox.files.make_dir(dir_path)
            sandbox.files.write(full_path, content)

        work_dir = _resolve_work_dir(patched_frontend, "package.json", "/app")
        _ensure_package_json(sandbox, work_dir, patched_frontend)
        _ensure_vite_env_dts(sandbox, work_dir, patched_frontend)
        _ensure_vite_index_html(sandbox, work_dir, patched_frontend)

        try:
            sandbox.commands.run(
                f"cd {work_dir} && npm install --no-audit --no-fund 2>&1",
                timeout=180,
            )
        except CommandExitException as ce:
            # 2500 chars so PostCSS / Tailwind / missing-plugin stack traces
            # don't drown the actual ERR! line.
            tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
            sandbox.kill()
            raise RuntimeError(f"npm install failed (exit {ce.exit_code}): {tail}")

        _write_vite_config(sandbox, work_dir, backend_running)

        sandbox.commands.run(
            f"cd {work_dir} && nohup npx --yes vite "
            f"--config ./preview.vite.config.mjs "
            f"> /tmp/vite.log 2>&1 &",
            background=True,
            timeout=10,
        )

        # Wait for vite's ready banner.
        for _ in range(20):
            time.sleep(1)
            try:
                log_tail = sandbox.commands.run("tail -20 /tmp/vite.log || true", timeout=5)
                out = log_tail.stdout or ""
                if "ready in" in out or "Local:" in out:
                    break
            except Exception:
                continue

        host = sandbox.get_host(VITE_PORT)
        url = f"https://{host}"

        now = datetime.now(timezone.utc)
        session = PreviewSession(
            project_id=project_id,
            url=url,
            sandbox_id=sandbox.sandbox_id,
            started_at=now.isoformat(),
            expires_at=now.replace(microsecond=0).isoformat(),
            backend_running=backend_running,
            backend_error=backend_error[:1500],
            sandbox=sandbox,
        )

        with _lock:
            _sessions[project_id] = session

        return session

    except Exception:
        try:
            sandbox.kill()
        except Exception:
            pass
        raise


def stop_preview(project_id: str) -> bool:
    """Kill the preview sandbox if one exists. Returns True if something was stopped."""
    with _lock:
        session = _sessions.pop(project_id, None)
    if not session:
        return False
    try:
        if session.sandbox is not None:
            session.sandbox.kill()
    except Exception as e:
        logger.warning("Failed to kill preview sandbox for %s: %s", project_id, e)
    return True


def get_preview(project_id: str) -> PreviewSession | None:
    with _lock:
        return _sessions.get(project_id)
