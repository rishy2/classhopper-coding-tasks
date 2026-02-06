#!/usr/bin/env python3
"""
Grading runner script for agent patch testing.

This script:
1. Creates a copy of the git repo at baseline commit in /tmp
2. Applies test.patch to this repo (tests should fail)
3. Applies agent.patch to this repo (tests should pass)
4. Generates JUnit XML report at /tmp/grading_results.xml
"""

import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from packaging import version

from .constants import SAMPLE_REPO_URL
from .utils import merge_junits

logger = logging.getLogger(__name__)

def debug_print(msg):
    """Print debug message to stderr so it always shows."""
    print(f"[GRADING DEBUG] {msg}", file=sys.stderr, flush=True)

class GradingRunner:
    """Handles the grading workflow for agent patch testing."""

    def __init__(
        self,
        base: str,
        test: str,
        golden: str,
        playwright_test_files: list[str] | None = None,
        mocha_test_files: list[str] | None = None,  # Warning: ignored for now
        test_files: list[str] | None = None,
        problem_id: str | None = None,
        patches_base_dir: str = "/home/root/patches",
        only_server: bool = False,
    ):
        """
        Initialize the grading runner.

        Args:
            base: The baseline branch name (for logging/metadata)
            test: The test branch name (for logging/metadata)
            golden: The golden branch name (for logging/metadata)
            test_files: List of test files to run
            problem_id: Problem ID to select patches from patches_base_dir.
                       If not provided, falls back to PROBLEM_ID env var.
            patches_base_dir: Base directory containing problem patches
                             (default: /home/root/patches)
            only_server: Whether to only start the server without running tests
        """
        # Determine what to use - branches take precedence
        self.use_base = base
        self.use_test = test
        self.use_golden = golden
        self.test_files = test_files or []
        self.only_server = only_server
        self.grade_working_dir = "/tmp/grading_workspace_" + str(uuid.uuid4())
        self.original_repo_path = os.environ.get("REPO_PATH", f"/home/ubuntu/{os.environ.get('FOLDER_NAME')}")

        # Resolve problem_id from parameter or environment
        self.problem_id = problem_id or os.environ.get("PROBLEM_ID")

        if not self.problem_id:
            raise ValueError(
                "problem_id is required. Set PROBLEM_ID env var or pass problem_id parameter."
            )

        # Derive patch paths from problem_id
        self.test_patch_path = os.path.join(
            patches_base_dir, self.problem_id, "test.patch"
        )
        self.golden_patch_path = os.path.join(
            patches_base_dir, self.problem_id, "golden.patch"
        )
        logger.info(f"Using patches for problem '{self.problem_id}' from {patches_base_dir}")
        
        # Store references to server process and threads for cleanup
        self.server_process = None
        self.server_threads = []
        self.stop_threads = threading.Event()


    def _format_junit_xml(self, test_name: str, message: str, stdout: str, stderr: str) -> str:
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="{test_name}" tests="1" failures="1" errors="0" skipped="0">
    <testcase classname="{test_name}" name="test{test_name}" time="0.0">
      <failure type="TestFailure">\n{message}\n</failure>
      <system-out>\n{stdout}\n</system-out>
      <system-err>\n{stderr}\n</system-err>
    </testcase>
  </testsuite>
</testsuites>"""

    def run_tests(self) -> str:
        """
        Run tests and return JUnit XML output.

        Automatically detects test framework based on file path and extension:
        - .py files: pytest
        - frontend/**/*.ts or frontend/**/*.tsx files: vitest
        - backend/**/*.ts files: jest
        """
        debug_print("=" * 60)
        debug_print("RUNNING TESTS")
        debug_print("=" * 60)
        debug_print(f"Working dir: {self.grade_working_dir}")
        debug_print(f"Test files to run: {self.test_files}")

        # Detect test framework based on file path and extension
        is_frontend_ts = any(
            f.startswith('frontend/') and f.endswith(('.ts', '.tsx', '.js', '.jsx'))
            for f in self.test_files
        )
        is_backend_ts = any(
            f.startswith('backend/') and f.endswith(('.ts', '.tsx', '.js', '.jsx'))
            for f in self.test_files
        )
        is_python = any(f.endswith('.py') for f in self.test_files)

        if is_frontend_ts:
            # Frontend TypeScript: vitest configuration
            xml_file = "vitest_results.xml"
            frontend_dir = Path(self.grade_working_dir) / "frontend"
            test_command = f"cd {frontend_dir} && npm install --legacy-peer-deps && npx vitest run --reporter=junit --outputFile={xml_file}"
            working_dir = frontend_dir
        elif is_backend_ts:
            # Backend TypeScript: jest configuration
            xml_file = "jest_results.xml"
            backend_dir = Path(self.grade_working_dir) / "backend"
            # Jest with junit reporter for JUnit XML output
            test_command = f"cd {backend_dir} && npm install && npm run test -- --ci --reporters=default --reporters=jest-junit"
            working_dir = backend_dir
        else:
            # Python: pytest configuration
            xml_file = "pytest_results.xml"
            test_command = f"/mcp_server/.venv/bin/python -m pytest -v --junit-xml={xml_file} {' '.join(self.test_files)}"
            working_dir = Path(self.grade_working_dir)

        debug_print(f"Test command: {test_command}")
        debug_print(f"Running from: {working_dir}")

        # Verify test files exist right before running
        for test_file in self.test_files:
            full_path = os.path.join(self.grade_working_dir, test_file)
            debug_print(f"Pre-test check - {test_file}: exists={os.path.exists(full_path)}")

        result = subprocess.run(
            ["sudo", "-u", "ubuntu", "bash", "-lc", test_command],
            cwd=working_dir,
            capture_output=True,
            text=True,
        )

        debug_print(f"Tests completed with exit code: {result.returncode}")
        debug_print("=" * 40)
        debug_print("TEST STDOUT:")
        debug_print("=" * 40)
        debug_print(result.stdout)
        debug_print("=" * 40)
        debug_print("TEST STDERR:")
        debug_print("=" * 40)
        debug_print(result.stderr)

        # Read the XML results file
        xml_path = working_dir / xml_file
        debug_print(f"Looking for XML results at: {xml_path}")
        if not xml_path.exists():
            debug_print(f"Not found at {xml_path}, checking fallback locations...")
            # Fallback: try to find it in the grade_working_dir
            xml_path = Path(self.grade_working_dir) / xml_file
            if not xml_path.exists():
                # Jest-junit default location
                xml_path = working_dir / "junit.xml"
            if not xml_path.exists():
                xml_path = Path(self.grade_working_dir) / "junit.xml"

        try:
            with open(xml_path) as f:
                xml_content = f.read()
            debug_print("=" * 40)
            debug_print(f"JUNIT XML RESULTS ({xml_path}):")
            debug_print("=" * 40)
            debug_print(xml_content)
            return xml_content
        except FileNotFoundError:
            debug_print(f"ERROR: Test results file not found: {xml_path}")
            # List directory contents to debug
            debug_print(f"Contents of working_dir ({working_dir}): {os.listdir(working_dir) if os.path.exists(working_dir) else 'DIR NOT FOUND'}")
            debug_print(f"Contents of grade_working_dir ({self.grade_working_dir}): {os.listdir(self.grade_working_dir) if os.path.exists(self.grade_working_dir) else 'DIR NOT FOUND'}")
            return self._format_junit_xml("TestExecution", f"Test results file not found: {xml_path}", result.stdout, result.stderr)

    def _wait_for_server(self, host: str = "localhost", port: int = 3000, timeout: int = 600) -> bool:
        """Wait for server to be ready by checking if port is listening."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(1)
                    result = sock.connect_ex((host, port))
                    if result == 0:
                        logger.info(f"Server is ready on {host}:{port}")
                        return True
            except Exception:
                pass
            time.sleep(1)
        return False

    def _cleanup_generated_files(self):
        """
        Remove generated files that may interfere with the build.
        
        CUSTOMIZE THIS METHOD for your project's build artifacts.
        
        This is useful when agents generate intermediate files that conflict
        with the build system (e.g., compiling TypeScript to JavaScript when
        using a bundler, or generating .pyc files that should be cleaned).
        
        Examples:
        
        === TYPESCRIPT → JAVASCRIPT ===
        Remove .js files generated from .ts files in specific directories
        
        === PYTHON ===
        find . -type f -name "*.pyc" -delete
        find . -type d -name "__pycache__" -delete
        
        === JAVA ===
        find . -type f -name "*.class" -delete
        
        === C++ ===
        rm -rf build/ *.o *.out
        
        Leave empty if no cleanup needed.
        """
        logger.info("Cleaning up generated files")
        
        # [CUSTOMIZE] Add your cleanup logic here
        # Example: self._cleanup_typescript_js_files()
        
        pass  # Remove this when implementing cleanup

    def _needs_server_start(self) -> bool:
        """Check if current version needs server to be started for tests."""
        # No server needed for simple Python tasks
        return False

        try:
            # Read package.json version from the working directory
            package_json_path = Path(self.grade_working_dir) / "package.json"
            with open(package_json_path) as f:
                package_data = json.load(f)

            current_version = package_data.get("version", "0.0.0")

            # At least version 0.66.2 (may be larger, im using attachmentsvalidation_baseline as a reference)
            threshold_version = "0.66.2"

            needs_server = version.parse(current_version) <= version.parse(threshold_version)
            logger.info(f"Current version: {current_version}, Server needed: {needs_server} (version {'<=' if needs_server else '>'} {threshold_version})")
            return needs_server

        except Exception as e:
            logger.warning(f"Error checking package.json version: {e}, assuming server needed")
            return True

    def run_grading(self) -> tuple[bool, dict]:
        """Run the complete grading workflow."""
        debug_print("Starting grading workflow")
        # Step 1: Copy original repo to working dir (as root to access .git)
        debug_print(f"Copying original repo to {self.grade_working_dir}")
        # Use trailing slash to copy contents, not the directory itself
        subprocess.run(["cp", "-rT", self.original_repo_path, self.grade_working_dir], check=True)
        # Make the copy accessible to ubuntu for test execution
        subprocess.run(["chown", "-R", "ubuntu:ubuntu", self.grade_working_dir], check=True)
        debug_print(f"Copied original repo to {self.grade_working_dir}")

        # Step 2: Clean up any test files/directories the agent may have created
        # This prevents conflicts when applying the test patch
        debug_print("Cleaning up agent-created test files before applying test patch")
        test_dirs_to_clean = [
            os.path.join(self.grade_working_dir, "backend", "tests"),
            os.path.join(self.grade_working_dir, "frontend", "src", "__tests__"),
            os.path.join(self.grade_working_dir, "tests"),
        ]
        for test_dir in test_dirs_to_clean:
            if os.path.exists(test_dir):
                debug_print(f"Removing agent-created test directory: {test_dir}")
                subprocess.run(["rm", "-rf", test_dir], check=False)
            else:
                debug_print(f"Test directory does not exist (no cleanup needed): {test_dir}")

        # Step 3: apply test patch
        debug_print(f"Applying test patch to {self.grade_working_dir}")
        debug_print(f"Test patch path: {self.test_patch_path}")

        # Log what test files we expect to create
        with open(self.test_patch_path) as f:
            patch_content = f.read()

        # Log first 500 chars of patch for debugging
        debug_print(f"Test patch preview (first 500 chars):\n{patch_content[:500]}")

        # Try normal apply first, fall back to 3-way merge if it fails
        result = subprocess.run(
            ["git", "apply", "--check"],
            cwd=self.grade_working_dir,
            input=patch_content.encode("utf-8"),
            capture_output=True
        )
        if result.returncode != 0:
            debug_print(f"Patch check failed, trying with --3way: {result.stderr.decode()}")
            apply_result = subprocess.run(
                ["git", "apply", "--3way"],
                cwd=self.grade_working_dir,
                input=patch_content.encode("utf-8"),
                capture_output=True
            )
            debug_print(f"3-way patch apply result: returncode={apply_result.returncode}")
            if apply_result.stdout:
                debug_print(f"3-way patch stdout: {apply_result.stdout.decode()}")
            if apply_result.stderr:
                debug_print(f"3-way patch stderr: {apply_result.stderr.decode()}")
            if apply_result.returncode != 0:
                raise subprocess.CalledProcessError(apply_result.returncode, "git apply --3way")
        else:
            apply_result = subprocess.run(
                ["git", "apply"],
                cwd=self.grade_working_dir,
                input=patch_content.encode("utf-8"),
                capture_output=True
            )
            debug_print(f"Patch apply result: returncode={apply_result.returncode}")
            if apply_result.stdout:
                debug_print(f"Patch stdout: {apply_result.stdout.decode()}")
            if apply_result.stderr:
                debug_print(f"Patch stderr: {apply_result.stderr.decode()}")
            if apply_result.returncode != 0:
                raise subprocess.CalledProcessError(apply_result.returncode, "git apply")

        debug_print(f"Applied test patch to {self.grade_working_dir}")

        # Verify test files exist after patch
        for test_file in self.test_files:
            full_path = os.path.join(self.grade_working_dir, test_file)
            if os.path.exists(full_path):
                debug_print(f"Test file exists: {full_path}")
                # Log first few lines of test file
                with open(full_path) as tf:
                    content = tf.read()
                    debug_print(f"Test file {test_file} has {len(content)} bytes, starts with:\n{content[:300]}")
            else:
                debug_print(f"ERROR: Test file MISSING after patch: {full_path}")
                # List parent directory to debug
                parent_dir = os.path.dirname(full_path)
                if os.path.exists(parent_dir):
                    files = os.listdir(parent_dir)
                    debug_print(f"Contents of {parent_dir}: {files}")
                else:
                    debug_print(f"ERROR: Parent directory also missing: {parent_dir}")

        # Step 4: Clean up any generated files that might interfere with the build
        self._cleanup_generated_files()

        # Step 5: compile the project (should work if the agent code compiles)
        debug_print(f"Compiling project in {self.grade_working_dir}")
        
        # [CUSTOMIZE] Set your build command
        # Examples:
        #   Node.js: "NODE_OPTIONS=\"--max-old-space-size=4096\" yarn build" or "npm run build"
        #   Python: (often no build step needed)  or "python setup.py build"
        #   Java: "mvn package -DskipTests"
        #   Rust: "cargo build --release"
        #   C++: "cd build && cmake .. && make"

        # No build needed for Python
        build_command = "true"
        
        # Run build and stream output to stderr in real-time
        build_process = subprocess.Popen(
            ["sudo", "-u", "ubuntu", "bash", "-lc", build_command],
            cwd=self.grade_working_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        # Collect output for error reporting while streaming
        build_output = []
        
        def stream_build_stdout():
            """Stream stdout to stderr while collecting for error reporting."""
            for line in build_process.stdout:
                sys.stderr.write(line)
                sys.stderr.flush()
                build_output.append(line)
        
        def stream_build_stderr():
            """Stream stderr to stderr while collecting for error reporting."""
            for line in build_process.stderr:
                sys.stderr.write(line)
                sys.stderr.flush()
                build_output.append(line)
        
        # Start streaming threads
        stdout_thread = threading.Thread(target=stream_build_stdout)
        stderr_thread = threading.Thread(target=stream_build_stderr)
        
        stdout_thread.start()
        stderr_thread.start()
        
        # Wait for threads to complete
        stdout_thread.join()
        stderr_thread.join()
        
        # Wait for the process to complete
        build_result_code = build_process.wait()
        
        # Check exit code
        if build_result_code != 0:
            # Format compile error as JUnit XML
            xml_content = self._format_junit_xml("AgentPatchCompiles", "Agent patch compilation failed", "".join(build_output), "")
            debug_print(f"Compilation failed with exit code {build_result_code}")
            return False, {"junit": xml_content}

        debug_print(f"Compiled project successfully in {self.grade_working_dir}")

        # Step 6: Reset test database and run migrations
        db_name = os.environ.get("TEST_DB_NAME", "test_db")
        logger.info(f"Resetting {db_name} database via psql")
        drop_cmd = (
            f"PGPASSWORD=ubuntu psql -h localhost -U ubuntu -c \"DROP DATABASE IF EXISTS {db_name};\""
        )
        create_cmd = (
            f"PGPASSWORD=ubuntu psql -h localhost -U ubuntu -c \"CREATE DATABASE {db_name};\""
        )
        
        # [CUSTOMIZE] Set your migration command (or set to None if not needed)
        # Examples:
        #   Node.js/Sequelize: "export NODE_ENV=test && yarn db:migrate"
        #   Django: "python manage.py migrate --noinput"
        #   Rails: "bundle exec rake db:migrate"
        #   Prisma: "npx prisma migrate deploy"

        # No database migrations needed for simple Python tasks
        migrate_cmd = None

        if migrate_cmd:
            drop_res = subprocess.run(["bash", "-lc", drop_cmd], cwd=self.grade_working_dir, capture_output=True, text=True)
            logger.info(f"Drop DB exit: {drop_res.returncode}\n{drop_res.stdout}\n{drop_res.stderr}")
            create_res = subprocess.run(["bash", "-lc", create_cmd], cwd=self.grade_working_dir, capture_output=True, text=True)
            logger.info(f"Create DB exit: {create_res.returncode}\n{create_res.stdout}\n{create_res.stderr}")
            migrate_res = subprocess.run(["sudo", "-u", "ubuntu", "bash", "-lc", migrate_cmd], cwd=self.grade_working_dir, capture_output=True, text=True)
            logger.info(f"Migrate exit: {migrate_res.returncode}\n{migrate_res.stdout}\n{migrate_res.stderr}")
        else:
            logger.info("Skipping database setup (no migration command configured)")

        # Step 7: Conditionally start server based on version
        if self._needs_server_start():
            # [CUSTOMIZE] Set your server start command
            # Examples:
            #   Node.js: "yarn start" or "npm start"
            #   Django: "python manage.py runserver 3000"
            #   Flask: "flask run --port=3000"
            #   Spring Boot: "java -jar target/app.jar --server.port=3000"
            server_start_cmd = "[SERVER_START_COMMAND]"
            
            logger.info(f"Starting server with {server_start_cmd} (required for this version)")
            self.server_process = subprocess.Popen(
                ["sudo", "-u", "ubuntu", "bash", "-lc", server_start_cmd],
                cwd=self.grade_working_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            
            # Wait for server to be ready
            if not self._wait_for_server():
                logger.error("Server failed to start within timeout")
                if self.server_process:
                    self.server_process.terminate()
                xml_content = self._format_junit_xml("ServerStart", "Server failed to start within timeout", "", "")
                return False, {"junit": xml_content}
        else:
            logger.info("Skipping server start (not required for this version)")

        # Step 8: Run tests
        junit_xmls = [self.run_tests()]
        
        # Cleanup: Stop server if it was started
        if self.server_process:
            logger.info("Stopping server")
            self.server_process.terminate()
            try:
                self.server_process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.server_process.kill()

        merged_junit, full_success = merge_junits(junit_xmls)
        return full_success, {"junit": merged_junit}