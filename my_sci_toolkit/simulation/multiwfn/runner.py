"""Safe, provenance-preserving runner for the external Multiwfn executable."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from my_sci_toolkit.simulation.base import BaseRunner


def bind_menu_commands(
    commands: Sequence[str],
    parameters: Mapping[str, Any],
) -> tuple[Optional[List[str]], List[str]]:
    """Render required placeholders in a version-specific Multiwfn menu profile.

    Each scientific/workflow parameter must appear in the supplied template as
    a placeholder such as {atom_index} or {surface_isodensity}. Values are
    single-line tokens, preventing a parameter from injecting extra menu lines.
    """
    if not commands or any(not isinstance(command, str) for command in commands):
        return None, sorted(parameters)
    replacements: Dict[str, str] = {}
    for key, value in parameters.items():
        rendered_value = str(value)
        if not rendered_value or any(char in rendered_value for char in ("\n", "\r", "\x00")):
            return None, [key]
        replacements["{" + key + "}"] = rendered_value

    rendered_commands: List[str] = []
    used = set()
    for command in commands:
        if any(char in command for char in ("\n", "\r", "\x00")):
            return None, ["MENU_COMMAND_MUST_BE_SINGLE_LINE"]
        rendered = command
        for token, value in replacements.items():
            if token in rendered:
                rendered = rendered.replace(token, value)
                used.add(token[1:-1])
        if "{" in rendered or "}" in rendered:
            return None, ["UNKNOWN_MENU_PLACEHOLDER"]
        rendered_commands.append(rendered)
    missing = sorted(set(parameters) - used)
    if missing:
        return None, missing
    return rendered_commands, []


STATUSES = {
    "SUCCESS",
    "EXECUTABLE_NOT_FOUND",
    "INPUT_INVALID",
    "UNSUPPORTED_WORKFLOW",
    "PARAMETER_NOT_CONFIGURED",
    "TIMEOUT",
    "PROCESS_FAILED",
    "OUTPUT_MISSING",
    "OUTPUT_INVALID",
}


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_scalar_density_cube(path: str | Path) -> tuple[bool, str]:
    """Validate a scalar electron-density Cube header and complete numeric grid."""
    source = Path(path)
    if not source.is_file() or source.is_symlink():
        return False, "INPUT_NOT_A_REGULAR_FILE"
    try:
        with source.open("r", encoding="utf-8", errors="replace") as handle:
            header = [next(handle, "") for _ in range(6)]
            if not all(header[:2]):
                return False, "CUBE_HEADER_MISSING"
            atom_fields = header[2].split()
            if len(atom_fields) < 4:
                return False, "CUBE_ATOM_ORIGIN_INVALID"
            atom_count_signed = int(atom_fields[0])
            if atom_count_signed < 0:
                return False, "MULTIORBITAL_CUBE_NOT_ELECTRON_DENSITY"
            atom_count = atom_count_signed
            origin = [float(value) for value in atom_fields[1:4]]
            if not all(math.isfinite(value) for value in origin):
                return False, "CUBE_ORIGIN_NONFINITE"
            dimensions = []
            for line in header[3:6]:
                fields = line.split()
                if len(fields) < 4:
                    return False, "CUBE_GRID_HEADER_INVALID"
                count = abs(int(fields[0]))
                vector = [float(value) for value in fields[1:4]]
                if count <= 0 or not all(math.isfinite(value) for value in vector) or not any(value != 0 for value in vector):
                    return False, "CUBE_GRID_DIMENSION_OR_VECTOR_INVALID"
                dimensions.append(count)
            for _ in range(atom_count):
                atom_line = next(handle, "")
                if not atom_line:
                    return False, "CUBE_ATOM_BLOCK_TRUNCATED"
                fields = atom_line.split()
                if len(fields) < 5:
                    return False, "CUBE_ATOM_RECORD_INVALID"
                int(float(fields[0]))
                for value in fields[1:5]:
                    float(value)
            expected = dimensions[0] * dimensions[1] * dimensions[2]
            seen = 0
            for line in handle:
                for token in line.split():
                    value = float(token.replace("D", "E").replace("d", "e"))
                    if not math.isfinite(value):
                        return False, "CUBE_NONFINITE_DATA"
                    seen += 1
            if seen < expected:
                return False, "CUBE_DATA_TRUNCATED"
    except (OSError, ValueError, StopIteration):
        return False, "CUBE_HEADER_OR_DATA_INVALID"
    return True, "VALID_SCALAR_DENSITY_GRID"


def validate_wavefunction_file(path: str | Path) -> tuple[bool, str]:
    """Validate common text signatures for wavefunction-bearing Multiwfn inputs."""
    source = Path(path)
    if not source.is_file() or source.is_symlink():
        return False, "INPUT_NOT_A_REGULAR_FILE"
    suffix = source.suffix.casefold()
    try:
        if suffix == ".molden":
            content = source.read_text(encoding="utf-8", errors="replace")[:100000].casefold()
            if "[molden format]" not in content:
                return False, "MOLDEN_SIGNATURE_MISSING"
            if "[mo]" not in content or "[atoms]" not in content:
                return False, "MOLDEN_ORBITAL_OR_ATOM_BLOCK_MISSING"
        elif suffix in {".fchk", ".fch"}:
            content = source.read_text(encoding="utf-8", errors="replace")[:500000].casefold()
            required = ("number of atoms", "number of electrons", "atomic numbers", "number of basis functions")
            if not all(item in content for item in required):
                return False, "FORMATTED_CHECKPOINT_WAVEFUNCTION_FIELDS_MISSING"
            if "alpha mo coefficients" not in content and "beta mo coefficients" not in content:
                return False, "FORMATTED_CHECKPOINT_MO_COEFFICIENTS_MISSING"
        elif suffix == ".wfn":
            content = source.read_bytes()[:8192].upper()
            if b"WFN" not in content and b"GAUSSIAN" not in content:
                return False, "WFN_SIGNATURE_MISSING"
        elif suffix == ".wfx":
            content = source.read_text(encoding="utf-8", errors="replace")[:500000].casefold()
            required = ("<number of nuclei>", "<number of primitives>", "<number of occupied molecular orbitals>", "<atomic numbers>")
            if not all(item in content for item in required):
                return False, "WFX_WAVEFUNCTION_FIELDS_MISSING"
        elif suffix == ".mwfn":
            content = source.read_text(encoding="utf-8", errors="replace")[:200000].casefold()
            required = ("naelec", "nbelec", "$centers")
            if not all(item in content for item in required):
                return False, "MWFN_ELECTRON_OR_CENTRE_FIELDS_MISSING"
        else:
            return False, "UNSUPPORTED_WAVEFUNCTION_EXTENSION"
    except (OSError, UnicodeError):
        return False, "WAVEFUNCTION_INPUT_UNREADABLE"
    return True, "VALID_WAVEFUNCTION_SIGNATURE"


def _validate_output(path: Path, kind: str = "auto") -> tuple[bool, str]:
    if not path.is_file() or path.is_symlink():
        return False, "OUTPUT_NOT_A_REGULAR_FILE"
    if path.stat().st_size <= 0:
        return False, "OUTPUT_EMPTY"

    selected = kind.casefold()
    suffix = path.suffix.casefold()
    if selected == "auto":
        selected = {
            ".cube": "cube",
            ".cub": "cube",
            ".molden": "molden",
            ".wfn": "wfn",
            ".wfx": "wfx",
            ".inp": "cp2k_input",
            ".txt": "text",
            ".dat": "numeric_table",
            ".csv": "numeric_table",
        }.get(suffix, "nonempty")

    try:
        if selected == "cube":
            valid, reason = validate_scalar_density_cube(path)
            if not valid:
                return False, reason
        elif selected == "molden":
            valid, reason = validate_wavefunction_file(path)
            if not valid:
                return False, reason
        elif selected == "wfn":
            head = path.read_bytes()[:256].upper()
            if b"WFN" not in head and b"GAUSSIAN" not in head:
                return False, "WFN_SIGNATURE_MISSING"
        elif selected == "wfx":
            head = path.read_text(encoding="utf-8", errors="replace")[:4096].casefold()
            if "<wfx" not in head and "<number of atoms>" not in head:
                return False, "WFX_SIGNATURE_MISSING"
        elif selected == "cp2k_input":
            text = path.read_text(encoding="utf-8", errors="replace")
            upper = text.upper()
            required = ("&GLOBAL", "&FORCE_EVAL", "&SUBSYS")
            end_sections = re.findall(r"^\s*&END(?:\s+[A-Z0-9_+-]+)?\s*$", upper, flags=re.MULTILINE)
            if not all(token in upper for token in required) or len(end_sections) < 3:
                return False, "CP2K_INPUT_REQUIRED_SECTIONS_MISSING"
        elif selected in {"text", "nonempty"}:
            # Non-empty, UTF-8-decodable text is the minimum integrity check.
            path.read_text(encoding="utf-8", errors="replace")
        else:
            return False, f"UNKNOWN_OUTPUT_VALIDATOR:{selected}"
    except OSError as exc:
        return False, f"OUTPUT_READ_FAILED:{type(exc).__name__}"
    return True, "VALID"


def _extract_version(text: str) -> Optional[str]:
    patterns = (
        r"(?im)^\s*Multiwfn(?:\s+program)?\s*(?:version\s*)?([0-9]+(?:\.[0-9A-Za-z]+)+(?:\s*\([^)]*\))?)",
        r"(?im)^\s*Version\s*[:=]\s*([0-9]+(?:\.[0-9A-Za-z]+)+(?:\s*\([^)]*\))?)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return " ".join(match.group(1).split())
    return None


class MultiwfnRunner(BaseRunner):
    """Run Multiwfn in an isolated working directory and validate declared outputs.

    Executable resolution order is explicit constructor path, MULTIWFN_EXECUTABLE,
    then PATH. No machine-specific installation paths are embedded in the package.
    """

    def _find_executable(self, custom_path: Optional[str | Path] = None) -> Optional[Path]:
        candidate = str(custom_path) if custom_path is not None else os.environ.get("MULTIWFN_EXECUTABLE")
        if candidate:
            path = Path(candidate).expanduser()
            if path.is_file() and not path.is_symlink():
                return path.resolve()
            # A bare executable name may be configured instead of an absolute path.
            if not path.is_absolute() and len(path.parts) == 1:
                found = shutil.which(candidate)
                if found and Path(found).is_file():
                    return Path(found).resolve()
            # An explicitly configured path is authoritative; don't silently choose
            # another installation that may have a different menu layout.
            return None

        for name in ("Multiwfn", "Multiwfn.exe", "Multiwfn_noGUI", "Multiwfn_noGUI.exe"):
            found = shutil.which(name)
            if found:
                path = Path(found).resolve()
                if path.is_file():
                    return path
        return None

    @staticmethod
    def _failure(status: str, message: str, **extra: Any) -> Dict[str, Any]:
        return {"status": status, "message": message, **extra}


    def identify_version(
        self,
        input_file: str | Path,
        *,
        output_dir: Optional[str | Path] = None,
        timeout_sec: int = 60,
    ) -> Dict[str, Any]:
        """Start an isolated read-only session, send only quit, and capture version.

        This preflight does not run a scientific menu workflow. A version-specific
        menu sequence can therefore be rejected before any menu index is sent.
        """
        source = Path(input_file).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            return self._failure("INPUT_INVALID", "Version preflight input must be a regular file.", input_file=str(source))
        if not self.executable_path:
            return self._failure("EXECUTABLE_NOT_FOUND", "Multiwfn executable was not found for version preflight.", input_file=str(source))
        if int(timeout_sec) < 1:
            return self._failure("INPUT_INVALID", "Version probe timeout must be positive.")
        base_dir = Path(output_dir).expanduser().resolve() if output_dir else source.parent / "multiwfn_version_probes"
        base_dir.mkdir(parents=True, exist_ok=True)
        run_dir = Path(tempfile.mkdtemp(prefix=f"version-probe-{uuid.uuid4().hex[:8]}-", dir=str(base_dir)))
        command = [str(self.executable_path), str(source), "-silent"]
        started_at = datetime.now(timezone.utc).isoformat()
        stdout = ""
        stderr = ""
        returncode = None
        status = "PROCESS_FAILED"
        message = ""
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(run_dir),
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
            try:
                stdout, stderr = process.communicate(input="q\n", timeout=int(timeout_sec))
                returncode = int(process.returncode)
                version = _extract_version((stdout or "") + "\n" + (stderr or ""))
                if returncode != 0:
                    status = "PROCESS_FAILED"
                    message = f"Multiwfn version preflight exited with return code {returncode}."
                elif not version:
                    status = "OUTPUT_INVALID"
                    message = "Multiwfn version banner could not be identified from the read-only preflight."
                else:
                    status = "SUCCESS"
                    message = "Multiwfn version identified; no scientific menu command was executed."
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                returncode = process.returncode
                version = None
                status = "TIMEOUT"
                message = f"Multiwfn version preflight exceeded timeout_sec={timeout_sec}."
        except OSError as exc:
            version = None
            status = "PROCESS_FAILED"
            message = f"Could not start Multiwfn version preflight: {type(exc).__name__}: {exc}"

        stdout_path = run_dir / "stdout.txt"
        stderr_path = run_dir / "stderr.txt"
        stdout_path.write_text(stdout or "", encoding="utf-8")
        stderr_path.write_text(stderr or "", encoding="utf-8")
        result = {
            "status": status,
            "message": message,
            "tool_name": "Multiwfn",
            "tool_path": str(self.executable_path),
            "tool_version": version,
            "workflow": "read-only-version-preflight",
            "input_file": str(source),
            "input_sha256": sha256_file(source),
            "command": command,
            "command_sequence": ["q"],
            "stdout": stdout or "",
            "stderr": stderr or "",
            "returncode": returncode,
            "run_directory": str(run_dir),
            "stdout_path": str(stdout_path),
            "stdout_sha256": sha256_file(stdout_path),
            "stderr_path": str(stderr_path),
            "stderr_sha256": sha256_file(stderr_path),
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
        }
        record_path = run_dir / "version_probe.json"
        record_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["run_record_path"] = str(record_path)
        result["run_record_sha256"] = sha256_file(record_path)
        return result

    def run_commands(
        self,
        input_file: str | Path,
        commands: Sequence[str],
        output_dir: Optional[str | Path] = None,
        timeout_sec: int = 300,
        *,
        expected_version: Optional[str] = None,
        expected_outputs: Optional[Sequence[str | Path]] = None,
        output_validators: Optional[Mapping[str, str]] = None,
        success_markers: Optional[Sequence[str]] = None,
        stdout_is_result: bool = False,
        workflow: str = "custom",
        effective_configuration: Optional[Mapping[str, Any]] = None,
        provenance_files: Optional[Mapping[str, str | Path]] = None,
        append_quit: bool = True,
    ) -> Dict[str, Any]:
        """Execute a version-specific menu sequence using Multiwfn's -silent mode.

        A zero return code is necessary but not sufficient: declared result files
        must exist and pass their validators. Console-report workflows must opt in
        via stdout_is_result=True and, where appropriate, success_markers.
        """
        started_at = datetime.now(timezone.utc).isoformat()
        source = Path(input_file).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            return self._failure(
                "INPUT_INVALID",
                "Input must be an existing regular file (symlinks are not accepted).",
                input_file=str(source),
            )
        if not commands or any(not isinstance(item, str) for item in commands):
            return self._failure("INPUT_INVALID", "A non-empty sequence of string menu commands is required.")
        if int(timeout_sec) < 1:
            return self._failure("INPUT_INVALID", "timeout_sec must be a positive integer.")
        if expected_version is not None and not str(expected_version).strip():
            return self._failure("PARAMETER_NOT_CONFIGURED", "expected_version cannot be blank.")
        provenance_artifacts = []
        for role, provenance_path in (provenance_files or {}).items():
            source_artifact = Path(provenance_path).expanduser().resolve()
            if not str(role).strip() or not source_artifact.is_file() or source_artifact.is_symlink():
                return self._failure(
                    "INPUT_INVALID",
                    f"Provenance source {role!r} must be an existing regular file.",
                    provenance_file=str(source_artifact),
                )
            provenance_artifacts.append({
                "role": str(role),
                "path": str(source_artifact),
                "sha256": sha256_file(source_artifact),
                "size_bytes": source_artifact.stat().st_size,
            })
        if not self.executable_path:
            return self._failure(
                "EXECUTABLE_NOT_FOUND",
                "Multiwfn was not found; set MULTIWFN_EXECUTABLE or provide multiwfn_path.",
                input_file=str(source),
                input_files=[
                    {"role": "analysis_input", "path": str(source), "sha256": sha256_file(source)},
                    *provenance_artifacts,
                ],
            )

        base_dir = Path(output_dir).expanduser().resolve() if output_dir else source.parent / "multiwfn_runs"
        base_dir.mkdir(parents=True, exist_ok=True)
        version_probe = None
        if expected_version is not None:
            version_probe = self.identify_version(
                source, output_dir=base_dir, timeout_sec=min(int(timeout_sec), 90)
            )
            if version_probe.get("status") != "SUCCESS":
                return {
                    "status": version_probe.get("status", "PROCESS_FAILED"),
                    "message": "Multiwfn menu execution was blocked because read-only version preflight did not succeed.",
                    "version_probe": version_probe,
                    "input_files": [
                        {"role": "analysis_input", "path": str(source), "sha256": sha256_file(source)},
                        *provenance_artifacts,
                    ],
                    "workflow": workflow,
                    "command_sequence": list(commands),
                    "expected_multiwfn_version": expected_version,
                }
            if str(expected_version).casefold() not in str(version_probe.get("tool_version") or "").casefold():
                return {
                    "status": "UNSUPPORTED_WORKFLOW",
                    "message": f"Installed Multiwfn version {version_probe.get('tool_version')!r} does not match required menu profile version {expected_version!r}; no menu commands were executed.",
                    "version_probe": version_probe,
                    "input_files": [
                        {"role": "analysis_input", "path": str(source), "sha256": sha256_file(source)},
                        *provenance_artifacts,
                    ],
                    "workflow": workflow,
                    "command_sequence": list(commands),
                    "expected_multiwfn_version": expected_version,
                }
        run_dir = Path(tempfile.mkdtemp(prefix=f"{workflow[:24]}-{uuid.uuid4().hex[:8]}-", dir=str(base_dir)))
        stream = list(commands)
        if append_quit:
            stream.append("q")
        stdin_text = "\n".join(stream) + "\n"
        command = [str(self.executable_path), str(source), "-silent"]
        result: Dict[str, Any] = {
            "tool_name": "Multiwfn",
            "tool_path": str(self.executable_path),
            "tool_version": None,
            "workflow": workflow,
            "input_files": [
                {"role": "analysis_input", "path": str(source), "sha256": sha256_file(source), "size_bytes": source.stat().st_size},
                *provenance_artifacts,
            ],
            "command": command,
            "command_sequence": list(commands),
            "effective_configuration": dict(effective_configuration or {}),
            "run_directory": str(run_dir),
            "started_at": started_at,
            "timeout_seconds": int(timeout_sec),
            "expected_multiwfn_version": expected_version,
            "version_probe": version_probe,
            "stdout": "",
            "stderr": "",
            "returncode": None,
            "output_artifacts": [],
            "validation_report": {"passed": False, "checks": []},
        }
        stdout_path = run_dir / "stdout.txt"
        stderr_path = run_dir / "stderr.txt"
        process = None
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(run_dir),
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
            try:
                stdout, stderr = process.communicate(input=stdin_text, timeout=int(timeout_sec))
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                result.update({
                    "status": "TIMEOUT",
                    "message": f"Multiwfn exceeded timeout_sec={timeout_sec}.",
                    "stdout": stdout or "",
                    "stderr": stderr or "",
                    "returncode": process.returncode,
                })
                return self._finalize_record(result, stdout_path, stderr_path)
            result["stdout"] = stdout or ""
            result["stderr"] = stderr or ""
            result["returncode"] = int(process.returncode)
        except OSError as exc:
            result.update({
                "status": "PROCESS_FAILED",
                "message": f"Could not start Multiwfn: {type(exc).__name__}: {exc}",
            })
            return self._finalize_record(result, stdout_path, stderr_path)

        combined = result["stdout"] + "\n" + result["stderr"]
        result["tool_version"] = _extract_version(combined)
        if expected_version is not None and (
            not result["tool_version"] or
            str(expected_version).casefold() not in str(result["tool_version"]).casefold()
        ):
            result.update({
                "status": "UNSUPPORTED_WORKFLOW",
                "message": "Multiwfn version changed or became unidentifiable after the read-only preflight; the output is not accepted.",
            })
            return self._finalize_record(result, stdout_path, stderr_path)
        if result["returncode"] != 0:
            result.update({
                "status": "PROCESS_FAILED",
                "message": f"Multiwfn exited with return code {result['returncode']}.",
            })
            return self._finalize_record(result, stdout_path, stderr_path)

        checks: List[Dict[str, Any]] = []
        output_specs = list(expected_outputs or [])
        if output_specs:
            for output in output_specs:
                raw = Path(output)
                target = raw if raw.is_absolute() else run_dir / raw
                target = target.resolve()
                try:
                    target.relative_to(run_dir)
                except ValueError:
                    checks.append({"path": str(target), "passed": False, "reason": "OUTPUT_OUTSIDE_RUN_DIRECTORY"})
                    continue
                kind = (output_validators or {}).get(str(output), "auto")
                passed, reason = _validate_output(target, kind)
                checks.append({"path": str(target), "passed": passed, "reason": reason})
                if passed:
                    result["output_artifacts"].append({
                        "path": str(target),
                        "sha256": sha256_file(target),
                        "size_bytes": target.stat().st_size,
                        "validator": kind,
                    })
        elif stdout_is_result:
            if not result["stdout"].strip():
                checks.append({"path": str(stdout_path), "passed": False, "reason": "STDOUT_EMPTY"})
            elif success_markers and not all(marker.casefold() in result["stdout"].casefold() for marker in success_markers):
                checks.append({"path": str(stdout_path), "passed": False, "reason": "EXPECTED_RESULT_MARKER_MISSING"})
            else:
                checks.append({"path": str(stdout_path), "passed": True, "reason": "CAPTURED_CONSOLE_RESULT"})
                result["output_artifacts"].append({
                    "path": str(stdout_path),
                    "sha256": hashlib.sha256(result["stdout"].encode("utf-8")).hexdigest(),
                    "size_bytes": len(result["stdout"].encode("utf-8")),
                    "validator": "captured_stdout",
                })
        else:
            checks.append({"passed": False, "reason": "NO_EXPECTED_OUTPUTS_DECLARED"})

        if not checks or not all(item.get("passed") for item in checks):
            missing = any(item.get("reason") == "OUTPUT_NOT_A_REGULAR_FILE" for item in checks)
            result.update({
                "status": "OUTPUT_MISSING" if missing or not output_specs and not stdout_is_result else "OUTPUT_INVALID",
                "message": "Multiwfn returned zero but the declared output contract was not satisfied.",
            })
        else:
            result["status"] = "SUCCESS"
            result["message"] = "Multiwfn completed and all declared outputs passed validation."
        result["validation_report"] = {"passed": result["status"] == "SUCCESS", "checks": checks}
        return self._finalize_record(result, stdout_path, stderr_path)

    def _finalize_record(self, result: Dict[str, Any], stdout_path: Path, stderr_path: Path) -> Dict[str, Any]:
        stdout = str(result.get("stdout") or "")
        stderr = str(result.get("stderr") or "")
        stdout_path.write_text(stdout, encoding="utf-8")
        stderr_path.write_text(stderr, encoding="utf-8")
        result.setdefault("output_artifacts", [])
        for path in (stdout_path, stderr_path):
            result["output_artifacts"].append({
                "path": str(path),
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
                "validator": "captured_process_stream",
            })
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        record_path = stdout_path.parent / "run_record.json"
        result["run_record_path"] = str(record_path)
        record_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["run_record_sha256"] = sha256_file(record_path)
        result["output_artifacts"].append({
            "path": str(record_path),
            "sha256": result["run_record_sha256"],
            "size_bytes": record_path.stat().st_size,
            "validator": "json_run_record",
        })
        return result

    def run(self, *args, **kwargs) -> Dict[str, Any]:
        return self.run_commands(*args, **kwargs)
