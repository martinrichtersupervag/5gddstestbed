#!/usr/bin/env python3
"""Sync & compile per-node NGVA 1.0 XCDR2 IDL schemas and Python bindings.

Source: external `IDL_FILES.git` checkout (default: `./idl`).
Target per NGVA node (`Decosis_Registry`, `Decosis_gateway`, `Decosis_CID`,
`Decosis_HMI`, `Decosis_HUMS`):
  - `Decosis_<Node>/IDL/*.idl`   -> ONLY the XCDR2-converted `.idl` files needed by that node
  - `Decosis_<Node>/src/P_*/`    -> CycloneDDS `idlc` Python packages compiled from `Decosis_<Node>/IDL/`
  - `Decosis_<Node>/src/ngva_xcdr2_common.py` -> synced byte-identical XCDR2 runtime helper

`Decosis_ROS2` is outside the NGVA bus (external 5G segment) and receives no NGVA IDL/DDS files.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC_IDL_DIR = REPO_ROOT / "idl"
TEMPLATE_COMMON_PY = REPO_ROOT / "scripts" / "_ngva_xcdr2_common_template.py"

# Exact minimal set of NGVA 1.0 IDL files required by each Decosis node
NODE_IDL_REQUIREMENTS: Dict[str, List[str]] = {
    "Decosis_Registry": [
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "Alarms_PSM.idl",
    ],
    "Decosis_gateway": [
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "Video_PSM.idl",
        "Alarms_PSM.idl",
    ],
    "Decosis_CID": [
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "Video_PSM.idl",
        "VideoTracking_PSM.idl",
        "Tactical_Sensor_PSM.idl",
        "Navigation_Reference_PSM.idl",
        "Routes_PSM.idl",
        "Alarms_PSM.idl",
    ],
    "Decosis_HMI": [
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "HMI_Presentation_PSM.idl",
        "Video_PSM.idl",
        "VideoTracking_PSM.idl",
        "Navigation_Reference_PSM.idl",
        "Routes_PSM.idl",
    ],
    "Decosis_HUMS": [
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "Alarms_PSM.idl",
        "Video_PSM.idl",
        "VideoTracking_PSM.idl",
        "Tactical_Sensor_PSM.idl",
        "Navigation_Reference_PSM.idl",
        "Routes_PSM.idl",
        "HMI_Presentation_PSM.idl",
    ],
}


def discover_canonical_rti_idls(src_idl_dir: Path) -> Dict[str, Path]:
    """Return {filename: path} from external IDL_FILES.git checkout."""
    found: Dict[str, Path] = {}
    for pkg in sorted(p for p in src_idl_dir.iterdir() if p.is_dir() and p.name != "XCDR2"):
        rti_dir = pkg / "IDL" / "RTI"
        if not rti_dir.is_dir():
            continue
        for idl_path in sorted(rti_dir.glob("*.idl")):
            found.setdefault(idl_path.name, idl_path)
    if "LDM_Common.idl" not in found:
        raise FileNotFoundError(f"LDM_Common.idl not found under {src_idl_dir}")
    return found


def _decode_clean_utf8(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufffd", "")


def convert_idl_to_xcdr2(filename: str, raw_bytes: bytes) -> Tuple[str, Dict[str, int]]:
    """Transform one legacy NGVA 1.0 RTI IDL file into standard OMG IDL 4.2 XCDR2."""
    text = _decode_clean_utf8(raw_bytes)
    stats = {"enums": 0, "topic_structs": 0, "nested_structs": 0, "keys": 0}

    def _repl_enum(match: re.Match) -> str:
        indent, name = match.group(1), match.group(2)
        stats["enums"] += 1
        return f"{indent}@appendable\n{indent}enum {name}"

    text = re.sub(r"^([ \t]*)enum\s+(\w+)\b", _repl_enum, text, flags=re.M)

    def _repl_struct(match: re.Match) -> str:
        indent = match.group(1)
        sname = match.group(2)
        body = match.group(3)
        tail = match.group(4) or ""
        is_nested = bool(re.search(r"//@top-level\s+false\b", tail))

        def _repl_key_field(fmatch: re.Match) -> str:
            findent, decl = fmatch.group(1), fmatch.group(2).rstrip()
            stats["keys"] += 1
            return f"{findent}@key {decl}"

        new_body = re.sub(
            r"^([ \t]*)([^/\n;]+;)[ \t]*//@key\b[^\n]*",
            _repl_key_field,
            body,
            flags=re.M,
        )

        if is_nested:
            stats["nested_structs"] += 1
            header = f"{indent}@appendable\n{indent}@nested\n{indent}struct {sname}"
        else:
            stats["topic_structs"] += 1
            header = f"{indent}@appendable\n{indent}struct {sname}"

        return f"{header}\n{indent}{{{new_body}}};"

    text = re.sub(
        r"^([ \t]*)struct\s+(\w+)\s*\{([^}]*)\};([ \t]*//@top-level[^\n]*)?",
        _repl_struct,
        text,
        flags=re.M | re.S,
    )

    guard = re.sub(r"[^A-Z0-9_]", "_", filename.upper())
    header_comment = (
        f"// OMG IDL 4.2 / DDS-XTypes 1.3 XCDR2 schema generated from NGVA 1.0 ({filename})\n"
        f"// Extensibility: @appendable | Nested value types: @nested | Keys: @key\n"
    )
    wrapped = (
        f"#ifndef NGVA_XCDR2_{guard}\n"
        f"#define NGVA_XCDR2_{guard}\n\n"
        f"{header_comment}\n"
        f"{text.strip()}\n\n"
        f"#endif // NGVA_XCDR2_{guard}\n"
    )
    return wrapped, stats


def resolve_cyclonedds_idlc() -> Tuple[List[str], Dict[str, str]]:
    """Locate synchronous CycloneDDS idlc binary + Python backend plugin."""
    env = os.environ.copy()
    try:
        import cyclonedds
        from cyclonedds.__idlc__ import idlpy_path
        from cyclonedds.__library__ import library_path

        cdds_dir = Path(cyclonedds.__file__).resolve().parent
        bin_name = "idlc.exe" if os.name == "nt" else "idlc"
        bundled_idlc = cdds_dir / ".libs" / bin_name
        lib_dir = str(library_path.parent)
        if os.name == "nt":
            env["PATH"] = lib_dir + os.pathsep + env.get("PATH", "")
        elif sys.platform == "darwin":
            env["DYLD_LIBRARY_PATH"] = lib_dir + os.pathsep + env.get("DYLD_LIBRARY_PATH", "")
        else:
            env["LD_LIBRARY_PATH"] = lib_dir + os.pathsep + env.get("LD_LIBRARY_PATH", "")

        if bundled_idlc.is_file():
            return [str(bundled_idlc), "-l", str(idlpy_path)], env
    except Exception:
        pass

    sys_idlc = shutil.which("idlc")
    if not sys_idlc:
        raise RuntimeError("CycloneDDS `idlc` compiler not found.")
    return [sys_idlc, "-l", "py"], env


def compile_node_idl_to_src(node_idl_dir: Path, node_src_dir: Path) -> List[str]:
    """Compile all `.idl` files in `Decosis_<Node>/IDL/` into `Decosis_<Node>/src/P_*/`."""
    cmd_prefix, env = resolve_cyclonedds_idlc()

    for child in list(node_src_dir.iterdir()):
        if child.is_dir() and child.name.startswith("P_"):
            shutil.rmtree(child)

    idl_files = [node_idl_dir / "LDM_Common.idl"] + sorted(
        p for p in node_idl_dir.glob("*.idl") if p.name != "LDM_Common.idl"
    )
    for idl_file in idl_files:
        cmd = cmd_prefix + [
            "-W",
            "no-enum-consecutive",
            "-I",
            str(node_idl_dir),
            "-o",
            str(node_src_dir),
            str(idl_file),
        ]
        res = subprocess.run(cmd, cwd=str(node_src_dir), env=env, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(
                f"idlc failed for {node_idl_dir.parent.name}/{idl_file.name} "
                f"(rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
            )

    # Work around cyclonedds-python 0.10.5 16-bit sequence bound limit (> 65535) in generated Python
    # (e.g. Video_PSM.T_PictureDataType = 2500000), while keeping IDL/*.idl 100% untouched.
    for py_file in node_src_dir.glob("P_*/_*.py"):
        src = py_file.read_text(encoding="utf-8")
        patched = re.sub(
            r"types\.sequence\[([^\],]+),\s*(\d+)\]",
            lambda m: f"types.sequence[{m.group(1)}]" if int(m.group(2)) > 65535 else m.group(0),
            src,
        )
        if patched != src:
            py_file.write_bytes(patched.encode("utf-8"))

    return sorted(p.name for p in node_src_dir.iterdir() if p.is_dir() and p.name.startswith("P_"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Populate per-node Decosis_*/IDL and Decosis_*/src/P_* XCDR2 files")
    parser.add_argument("--src-dir", type=Path, default=DEFAULT_SRC_IDL_DIR)
    parser.add_argument("--no-compile", action="store_true")
    args = parser.parse_args()

    sources = discover_canonical_rti_idls(args.src_dir)
    converted_cache: Dict[str, bytes] = {}
    for req_files in NODE_IDL_REQUIREMENTS.values():
        for fname in req_files:
            if fname not in converted_cache:
                if fname not in sources:
                    raise FileNotFoundError(f"Required IDL {fname} missing in {args.src_dir}")
                xcdr2_text, _ = convert_idl_to_xcdr2(fname, sources[fname].read_bytes())
                converted_cache[fname] = xcdr2_text.encode("utf-8")

    common_bytes = TEMPLATE_COMMON_PY.read_bytes() if TEMPLATE_COMMON_PY.is_file() else b""

    for node_name, req_files in NODE_IDL_REQUIREMENTS.items():
        node_dir = REPO_ROOT / node_name
        legacy_idl_files = node_dir / "IDL_FILES"
        if legacy_idl_files.exists():
            shutil.rmtree(legacy_idl_files)

        node_idl_dir = node_dir / "IDL"
        if node_idl_dir.exists():
            shutil.rmtree(node_idl_dir)
        node_idl_dir.mkdir(parents=True, exist_ok=True)

        for fname in req_files:
            (node_idl_dir / fname).write_bytes(converted_cache[fname])

        node_src_dir = node_dir / "src"
        if common_bytes:
            (node_src_dir / "ngva_xcdr2_common.py").write_bytes(common_bytes)

        pkgs: List[str] = []
        if not args.no_compile:
            pkgs = compile_node_idl_to_src(node_idl_dir, node_src_dir)

        print(
            f"[{node_name}] IDL/ ({len(req_files)} files: {', '.join(req_files)}) "
            f"-> src/ ({len(pkgs)} packages: {', '.join(pkgs)})"
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
