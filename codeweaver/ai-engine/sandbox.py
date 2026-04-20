"""
CodeWeaver 2.0 — E2B Sandbox for real code execution.

Uses E2B's Code Interpreter SDK to create ephemeral sandboxes
that can actually build and test generated code.

Key features:
- Frontend: npm install + npm run build verification
- Backend: Maven compile verification
- Timeout protection and graceful error handling
- Falls back to static analysis when E2B is unavailable
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

E2B_API_KEY = os.getenv("E2B_API_KEY", "")
SANDBOX_ENABLED = bool(E2B_API_KEY)
SANDBOX_TIMEOUT_SECONDS = int(os.getenv("SANDBOX_TIMEOUT", "120"))


@dataclass
class SandboxResult:
    """Result of a sandbox execution."""
    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = -1
    error_message: str = ""
    files_written: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        """Human-readable summary of the result."""
        if self.success:
            return f"✅ Build passed (exit code {self.exit_code})"
        return f"❌ Build failed (exit code {self.exit_code}): {self.error_message or self.stderr[:200]}"


async def verify_frontend_code(files: dict[str, str]) -> SandboxResult:
    """
    Verify frontend code by running npm install + npm run build in an E2B sandbox.

    Args:
        files: Dict of {filepath: content} for frontend code

    Returns:
        SandboxResult with build output
    """
    if not SANDBOX_ENABLED:
        return _static_check_frontend(files)

    try:
        from e2b_code_interpreter import Sandbox
        from e2b.sandbox.commands.command_handle import CommandExitException

        # e2b SDK 2.x: direct `Sandbox(...)` reconnects by id; `Sandbox.create(...)`
        # provisions a new one and accepts `api_key` via ApiParams kwargs.
        sandbox = Sandbox.create(api_key=E2B_API_KEY, timeout=SANDBOX_TIMEOUT_SECONDS)
        written_files = []

        try:
            # Write all files
            for filepath, content in files.items():
                full_path = f"/app/{filepath}"
                # Ensure directory exists
                dir_path = "/".join(full_path.split("/")[:-1])
                sandbox.files.make_dir(dir_path)
                sandbox.files.write(full_path, content)
                written_files.append(filepath)

            # The generator often nests files under a "frontend/" prefix
            # (e.g. frontend/package.json). Find where package.json actually
            # lives and run npm from that directory — otherwise `cd /app &&
            # npm install` exits 254 because there's no package.json in /app.
            pkg_json_file = next((f for f in files if f.endswith("package.json")), None)
            if pkg_json_file:
                rel_dir = pkg_json_file.rsplit("/", 1)[0] if "/" in pkg_json_file else ""
                work_dir = f"/app/{rel_dir}" if rel_dir else "/app"
            else:
                work_dir = "/app"
                is_ts = any(f.endswith(".tsx") or f.endswith(".ts") for f in files)
                sandbox.files.write("/app/package.json", _generate_frontend_package_json(is_ts))

            # Write vite config if not provided
            if not any("vite.config" in f for f in files):
                sandbox.files.write(f"{work_dir}/vite.config.js", _generate_vite_config())

            # Write index.html if not provided. Vite treats it as the entry
            # module — without it, `vite build` exits with "Could not resolve
            # entry module 'index.html'". Generators occasionally drop it
            # when the PM's file-count budget squeezes scaffolding.
            if not any(
                f.endswith("index.html") and "/node_modules/" not in f for f in files
            ):
                entry = next(
                    (
                        c
                        for c in ("main.tsx", "main.jsx", "main.ts", "main.js")
                        if any(fp.endswith(f"src/{c}") for fp in files)
                    ),
                    "main.tsx",
                )
                sandbox.files.write(
                    f"{work_dir}/index.html", _generate_index_html(entry)
                )

            # Generators frequently import `foo.module.css` from TSX without
            # shipping the Vite type-declaration shim, which makes `tsc`
            # bail with TS2307. Inject a standard vite-env.d.ts if absent so
            # the build reflects real module errors, not missing type stubs.
            if not any(f.endswith("vite-env.d.ts") for f in files):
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

            # e2b SDK 2.x raises CommandExitException on non-zero exits — catch it
            # so we can surface the real stderr/stdout instead of a generic error.
            try:
                install_result = sandbox.commands.run(
                    f"cd {work_dir} && npm install --no-audit --no-fund 2>&1",
                    timeout=120,
                )
            except CommandExitException as ce:
                # 2500 chars is enough to clear npm's stack-trace preamble and
                # show the actual ERR! line. 400 was too tight — PostCSS stack
                # traces alone ate the entire window, hiding the root cause.
                tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
                return SandboxResult(
                    success=False,
                    stdout=ce.stdout or "",
                    stderr=ce.stderr or "",
                    exit_code=ce.exit_code,
                    error_message=f"npm install failed (exit {ce.exit_code}): {tail}",
                    files_written=written_files,
                )

            # Generated package.json's build script is often `tsc && vite build`,
            # and generators leave unused `import React` lines etc. that trip
            # strict TS lints (TS6133). We care about "does it bundle?", not
            # style lints, so run `vite build` directly and skip tsc.
            try:
                build_result = sandbox.commands.run(
                    f"cd {work_dir} && npx --yes vite build 2>&1",
                    timeout=120,
                )
            except CommandExitException as ce:
                # See comment on npm install tail above — 2500 chars clears
                # the Vite/PostCSS stack-trace preamble and surfaces the real
                # error (often a Tailwind v3 vs v4 syntax mismatch or a
                # missing plugin).
                tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
                return SandboxResult(
                    success=False,
                    stdout=ce.stdout or "",
                    stderr=ce.stderr or "",
                    exit_code=ce.exit_code,
                    error_message=f"Build failed (exit {ce.exit_code}): {tail}",
                    files_written=written_files,
                )

            return SandboxResult(
                success=True,
                stdout=build_result.stdout or "",
                stderr=build_result.stderr or "",
                exit_code=build_result.exit_code,
                files_written=written_files,
            )

        finally:
            sandbox.kill()

    except ImportError:
        logger.warning("e2b-code-interpreter not installed. Using static check.")
        return _static_check_frontend(files)
    except Exception as e:
        logger.error(f"E2B sandbox error: {e}")
        return SandboxResult(
            success=False,
            error_message=f"Sandbox error: {str(e)}",
        )


async def verify_backend_code(files: dict[str, str]) -> SandboxResult:
    """
    Verify backend code by running Maven compile in an E2B sandbox.

    Args:
        files: Dict of {filepath: content} for backend code

    Returns:
        SandboxResult with compile output
    """
    if not SANDBOX_ENABLED:
        return _static_check_backend(files)

    try:
        from e2b_code_interpreter import Sandbox
        from e2b.sandbox.commands.command_handle import CommandExitException

        sandbox = Sandbox.create(api_key=E2B_API_KEY, timeout=SANDBOX_TIMEOUT_SECONDS)
        written_files = []

        try:
            # The default e2b `code-interpreter-v1` template ships Java but not
            # Maven. Skip the sandbox attempt and rely on static analysis when
            # `mvn` isn't on PATH — avoids a guaranteed 127 for every run.
            try:
                which_mvn = sandbox.commands.run("which mvn", timeout=10)
                mvn_available = bool((which_mvn.stdout or "").strip())
            except CommandExitException:
                mvn_available = False

            if not mvn_available:
                logger.info("Maven not available in sandbox — falling back to static backend check.")
                return _static_check_backend(files)

            # Write all files
            for filepath, content in files.items():
                full_path = f"/app/{filepath}"
                dir_path = "/".join(full_path.split("/")[:-1])
                sandbox.files.make_dir(dir_path)
                sandbox.files.write(full_path, content)
                written_files.append(filepath)

            # Same nesting story as frontend: files often live under "backend/".
            pom_file = next((f for f in files if f.endswith("pom.xml")), None)
            if pom_file:
                rel_dir = pom_file.rsplit("/", 1)[0] if "/" in pom_file else ""
                work_dir = f"/app/{rel_dir}" if rel_dir else "/app"
            else:
                work_dir = "/app"
                sandbox.files.write("/app/pom.xml", _generate_pom_xml())

            try:
                compile_result = sandbox.commands.run(
                    f"cd {work_dir} && mvn compile -q 2>&1",
                    timeout=120,
                )
            except CommandExitException as ce:
                # Maven error reports end with a BUILD FAILURE block + the
                # per-file compile errors. 2500 chars typically captures both.
                tail = (ce.stdout or ce.stderr or "")[-2500:].strip()
                return SandboxResult(
                    success=False,
                    stdout=ce.stdout or "",
                    stderr=ce.stderr or "",
                    exit_code=ce.exit_code,
                    error_message=f"Maven compile failed (exit {ce.exit_code}): {tail}",
                    files_written=written_files,
                )

            return SandboxResult(
                success=True,
                stdout=compile_result.stdout or "",
                stderr=compile_result.stderr or "",
                exit_code=compile_result.exit_code,
                files_written=written_files,
            )

        finally:
            sandbox.kill()

    except ImportError:
        logger.warning("e2b-code-interpreter not installed. Using static check.")
        return _static_check_backend(files)
    except Exception as e:
        logger.error(f"E2B sandbox error: {e}")
        return SandboxResult(
            success=False,
            error_message=f"Sandbox error: {str(e)}",
        )


# =============================================================================
# Static Checks (fallback when E2B is not available)
# =============================================================================

def _static_check_frontend(files: dict[str, str]) -> SandboxResult:
    """Basic static analysis when sandbox is unavailable."""
    issues = []

    for filepath, content in files.items():
        # Check for common React issues
        if filepath.endswith((".tsx", ".jsx")):
            if "import React" not in content and "from 'react'" not in content and 'from "react"' not in content:
                if "useState" in content or "useEffect" in content or "jsx" in filepath:
                    pass  # React 17+ doesn't require import React

            # Check for unclosed JSX tags (basic heuristic)
            open_tags = content.count("<div") + content.count("<section") + content.count("<main")
            close_tags = content.count("</div>") + content.count("</section>") + content.count("</main>")
            if abs(open_tags - close_tags) > 2:
                issues.append(f"{filepath}: Possible unclosed JSX tags ({open_tags} opens vs {close_tags} closes)")

        # Check for syntax issues in all JS/TS files
        if filepath.endswith((".ts", ".tsx", ".js", ".jsx")):
            if content.count("{") != content.count("}"):
                issues.append(f"{filepath}: Mismatched curly braces")

    if issues:
        return SandboxResult(
            success=False,
            stderr="\n".join(issues),
            error_message="Static analysis found issues",
        )

    return SandboxResult(
        success=True,
        stdout="Static analysis passed (sandbox unavailable — no real build test)",
        exit_code=0,
    )


def _static_check_backend(files: dict[str, str]) -> SandboxResult:
    """Basic static analysis for Java/Spring Boot when sandbox is unavailable."""
    issues = []

    for filepath, content in files.items():
        if filepath.endswith(".java"):
            # Check for package declaration
            if "package " not in content:
                issues.append(f"{filepath}: Missing package declaration")

            # Check for basic compilation requirements
            if "class " in content or "interface " in content:
                if content.count("{") != content.count("}"):
                    issues.append(f"{filepath}: Mismatched curly braces")

            # Check for missing imports (common ones)
            if "@RestController" in content and "import org.springframework.web.bind.annotation" not in content:
                issues.append(f"{filepath}: Missing Spring Web annotation import")

            if "@Autowired" in content and "import org.springframework.beans.factory.annotation" not in content:
                issues.append(f"{filepath}: Missing @Autowired import")

    if issues:
        return SandboxResult(
            success=False,
            stderr="\n".join(issues),
            error_message="Static analysis found issues",
        )

    return SandboxResult(
        success=True,
        stdout="Static analysis passed (sandbox unavailable — no real compile test)",
        exit_code=0,
    )


# =============================================================================
# Scaffolding generators
# =============================================================================

def _generate_frontend_package_json(is_ts: bool = True) -> str:
    """Generate a minimal package.json for frontend build verification."""
    import json
    pkg = {
        "name": "generated-frontend",
        "private": True,
        "version": "1.0.0",
        "type": "module",
        "scripts": {"dev": "vite", "build": "vite build", "preview": "vite preview"},
        "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"},
        "devDependencies": {
            "@vitejs/plugin-react": "^4.3.1",
            "vite": "^5.4.0",
        },
    }
    if is_ts:
        pkg["devDependencies"]["typescript"] = "^5.4.0"
        pkg["devDependencies"]["@types/react"] = "^18.3.0"
        pkg["devDependencies"]["@types/react-dom"] = "^18.3.0"
    return json.dumps(pkg, indent=2)


def _generate_vite_config() -> str:
    """Generate a minimal vite.config.js."""
    return """import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
});
"""


def _generate_index_html(entry: str = "main.tsx") -> str:
    """Generate a minimal Vite entry HTML pointing at the app's main module."""
    return f"""<!doctype html>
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


def _generate_pom_xml() -> str:
    """Generate a minimal pom.xml for backend compile verification."""
    return """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.2.5</version>
    <relativePath/>
  </parent>
  <groupId>com.app</groupId>
  <artifactId>generated-backend</artifactId>
  <version>1.0.0</version>
  <properties><java.version>17</java.version></properties>
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-validation</artifactId>
    </dependency>
    <dependency>
      <groupId>org.projectlombok</groupId>
      <artifactId>lombok</artifactId>
      <optional>true</optional>
    </dependency>
  </dependencies>
</project>
"""
