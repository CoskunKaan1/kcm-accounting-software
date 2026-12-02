"""Zero-mutation Flutter / Dart / Android APK E2E test bridge.

CRITICAL INVARIANT:
Never create, modify, or delete any file under ``mobile/``. All generated Dart
test files, temporary ``pubspec.yaml`` harnesses, and fixture JSON files live
strictly inside external temporary directories cleaned up at process exit.
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
MOBILE_DIR = os.path.join(REPO_ROOT, "mobile")
DEFAULT_APK_PATH = os.path.join(
    MOBILE_DIR, "build", "app", "outputs", "flutter-apk", "app-release.apk"
)
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def _resolve_executable(candidates: list[str], fallback_paths: list[str]) -> str:
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    for path in fallback_paths:
        if path and os.path.isfile(path):
            return path
    raise FileNotFoundError(
        f"Required executable not found in PATH or defaults: {candidates + fallback_paths}"
    )


def find_flutter_bin() -> str:
    return _resolve_executable(
        ["flutter.bat", "flutter"],
        [r"C:\Users\Kaan\dev\flutter\bin\flutter.bat"],
    )


def find_dart_bin() -> str:
    return _resolve_executable(
        ["dart.bat", "dart"],
        [r"C:\Users\Kaan\dev\flutter\bin\dart.bat"],
    )


def get_android_home_env() -> str:
    """Return raw ANDROID_HOME / ANDROID_SDK_ROOT env var without fallback."""
    val = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
    return val.strip().strip('"').strip("'")


def find_android_home() -> str:
    candidates = [
        get_android_home_env(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"),
        r"C:\Android\Sdk",
    ]
    for path in candidates:
        if path and os.path.isdir(path):
            return path
    raise FileNotFoundError(
        "Android SDK directory not found (checked ANDROID_HOME, ANDROID_SDK_ROOT, LocalAppData\\Android\\Sdk)"
    )


def find_java_bin() -> str:
    java_home = (os.environ.get("JAVA_HOME") or "").strip().strip('"').strip("'")
    if java_home:
        candidate = os.path.join(java_home, "bin", "java.exe" if os.name == "nt" else "java")
        if os.path.isfile(candidate):
            return candidate
    return _resolve_executable(
        ["java.exe", "java"] if os.name == "nt" else ["java"],
        [r"C:\Program Files\Java\latest\bin\java.exe"],
    )


def find_build_tools_binary(binary_names: list[str]) -> str:
    sdk_root = find_android_home()
    bt_dir = os.path.join(sdk_root, "build-tools")
    if not os.path.isdir(bt_dir):
        raise FileNotFoundError(f"Android build-tools directory missing: {bt_dir}")
    versions = sorted(
        [d for d in os.listdir(bt_dir) if os.path.isdir(os.path.join(bt_dir, d))],
        reverse=True,
    )
    for ver in versions:
        for bname in binary_names:
            cand = os.path.join(bt_dir, ver, bname)
            if os.path.isfile(cand):
                return cand
    raise FileNotFoundError(f"None of {binary_names} found under {bt_dir}")


def parse_pubspec(pubspec_path: str | None = None) -> dict[str, Any]:
    """Parse key metadata and dependency maps from mobile/pubspec.yaml without PyYAML."""
    path = pubspec_path or os.path.join(MOBILE_DIR, "pubspec.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"pubspec.yaml not found at: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()

    result: dict[str, Any] = {
        "name": "",
        "version": "",
        "environment": {},
        "dependencies": {},
        "dev_dependencies": {},
        "dependency_overrides": {},
    }
    section: str | None = None
    current_dep: str | None = None
    for raw_line in lines:
        stripped = raw_line.split("#", 1)[0].rstrip()
        if not stripped.strip():
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        content = stripped.strip()
        if indent == 0 and ":" in content:
            key, _, val = content.partition(":")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            current_dep = None
            if key in ("name", "version"):
                result[key] = val
                section = None
            elif key in ("environment", "dependencies", "dev_dependencies", "dependency_overrides"):
                section = key
            else:
                section = None
        elif section and indent >= 2 and ":" in content:
            sub_key, _, sub_val = content.partition(":")
            sub_key = sub_key.strip()
            sub_val = sub_val.strip().strip('"').strip("'")
            if indent <= 3:
                current_dep = sub_key
                result[section][sub_key] = sub_val if sub_val else {}
            elif current_dep and isinstance(result[section].get(current_dep), dict):
                result[section][current_dep][sub_key] = sub_val
    return result


def get_mobile_package_name() -> str:
    data = parse_pubspec()
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("mobile/pubspec.yaml does not define a package 'name:'")
    return name


def get_material_import() -> str:
    """Return the Material UI import URI used by mobile/lib/ (material_ui or flutter/material)."""
    main_path = os.path.join(MOBILE_DIR, "lib", "main.dart")
    if os.path.isfile(main_path):
        with open(main_path, "r", encoding="utf-8") as fh:
            if "package:material_ui/material_ui.dart" in fh.read():
                return "package:material_ui/material_ui.dart"
    return "package:flutter/material.dart"


def read_mobile_file(rel_path: str) -> str:
    full = os.path.join(MOBILE_DIR, rel_path)
    if not os.path.isfile(full):
        raise FileNotFoundError(f"Required mobile file missing: {full}")
    with open(full, "r", encoding="utf-8") as fh:
        return fh.read()


def mobile_lib_files() -> list[str]:
    lib_dir = os.path.join(MOBILE_DIR, "lib")
    if not os.path.isdir(lib_dir):
        raise FileNotFoundError(f"mobile/lib directory missing: {lib_dir}")
    out: list[str] = []
    for root, _, files in os.walk(lib_dir):
        for fn in sorted(files):
            if fn.endswith(".dart"):
                out.append(os.path.join(root, fn))
    return out


def find_main_activity_kt() -> tuple[str, str]:
    kotlin_root = os.path.join(MOBILE_DIR, "android", "app", "src", "main", "kotlin")
    if not os.path.isdir(kotlin_root):
        raise FileNotFoundError(f"Kotlin source directory missing: {kotlin_root}")
    for root, _, files in os.walk(kotlin_root):
        for fn in files:
            if fn == "MainActivity.kt":
                full = os.path.join(root, fn)
                with open(full, "r", encoding="utf-8") as fh:
                    return full, fh.read()
    raise FileNotFoundError(f"MainActivity.kt not found under {kotlin_root}")


def parse_android_manifest() -> dict[str, Any]:
    manifest_path = os.path.join(
        MOBILE_DIR, "android", "app", "src", "main", "AndroidManifest.xml"
    )
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"AndroidManifest.xml missing: {manifest_path}")
    tree = ET.parse(manifest_path)
    root = tree.getroot()
    permissions = [
        elem.attrib.get(f"{ANDROID_NS}name", "")
        for elem in root.findall("uses-permission")
    ]
    app_elem = root.find("application")
    app_attrs: dict[str, str] = {}
    if app_elem is not None:
        for k, v in app_elem.attrib.items():
            short_k = k.replace(ANDROID_NS, "android:")
            app_attrs[short_k] = v

    query_schemes: list[str] = []
    query_packages: list[str] = []
    for q in root.findall("queries"):
        for pkg in q.findall("package"):
            pname = pkg.attrib.get(f"{ANDROID_NS}name", "")
            if pname:
                query_packages.append(pname)
        for intent in q.findall("intent"):
            for data in intent.findall("data"):
                scheme = data.attrib.get(f"{ANDROID_NS}scheme", "")
                if scheme:
                    query_schemes.append(scheme)
    with open(manifest_path, "r", encoding="utf-8") as fh:
        raw_manifest = fh.read()
    return {
        "path": manifest_path,
        "raw": raw_manifest,
        "permissions": permissions,
        "application_attrs": app_attrs,
        "query_schemes": query_schemes,
        "query_packages": query_packages,
    }


def _find_class_name(src: str, preferred: list[str]) -> str:
    classes = re.findall(r"class\s+([A-Za-z_][A-Za-z0-9_]*)", src)
    for pref in preferred:
        if pref in classes:
            return pref
    if classes:
        return classes[0]
    raise AssertionError(f"No Dart class found (expected one of {preferred})")


def _detect_member_call(src: str, class_name: str, candidate_names: list[str]) -> dict[str, Any] | None:
    """Inspect public Dart method or top-level function signature (read-only)."""
    for name in candidate_names:
        # Match static or instance method inside class or top-level function (including nested generic return types)
        pattern = re.compile(
            rf"(?P<static>static\s+)?(?P<ret>Future\s*<(?:[^<>]|<[^>]*>)*>|[\w<>?\[\]]+)\s+{re.escape(name)}\s*\((?P<params>[^)]*)\)",
            re.MULTILINE,
        )
        m = pattern.search(src)
        if m:
            params_raw = m.group("params").strip()
            is_named = "{" in params_raw
            is_static = bool(m.group("static"))
            prefix = src[: m.start()]
            is_top_level = prefix.count("{") == prefix.count("}")
            param_names = re.findall(r"(?:required\s+)?[\w<>?]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:=[^,}]*)?(?:,|\}|$)", params_raw)
            ret_type = m.group("ret")
            return {
                "name": name,
                "class_name": class_name,
                "is_static": is_static,
                "is_top_level": is_top_level,
                "is_named": is_named,
                "param_names": param_names,
                "is_async": ret_type.lstrip().startswith("Future"),
            }
    return None


def build_dart_crypto_adapter() -> str:
    """Inspect mobile/lib/services/crypto_service.dart and generate typed Dart E2E adapter helpers."""
    pkg = get_mobile_package_name()
    src = read_mobile_file("lib/services/crypto_service.dart")
    cls = _find_class_name(src, ["CryptoService"])
    has_default_ctor = f"{cls}(" not in src or bool(re.search(rf"\b{cls}\s*\(\s*\)", src))

    decode_key = _detect_member_call(src, cls, ["decodeMasterKey", "decodeKey", "parseMasterKey"])
    decrypt_bytes = _detect_member_call(src, cls, ["decryptBytes", "decrypt"])
    decrypt_snap = _detect_member_call(src, cls, ["decryptSnapshot", "decryptGzipJson", "decryptAndDecompress"])
    hash_path = _detect_member_call(src, cls, ["hashRelPath", "hashPath"])
    sha_bytes = _detect_member_call(src, cls, ["sha256Bytes", "sha256Hex", "computeSha256"])

    if not decrypt_bytes and not decrypt_snap:
        raise AssertionError(
            f"{cls} in crypto_service.dart exposes neither decryptBytes/decrypt nor decryptSnapshot"
        )

    def _target(meta: dict[str, Any] | None) -> str:
        if not meta:
            return ""
        if meta["is_top_level"]:
            return meta["name"]
        if meta["is_static"]:
            return f"{cls}.{meta['name']}"
        return f"{cls}().{meta['name']}"

    def _call_decrypt_bytes() -> str:
        if not decrypt_bytes:
            return "throw UnimplementedError('decryptBytes missing');"
        t = _target(decrypt_bytes)
        pnames = decrypt_bytes["param_names"]
        if decrypt_bytes["is_named"]:
            # Map nonce, ciphertext/payload, key/masterKey
            args = []
            for p in pnames:
                pl = p.lower()
                if "nonce" in pl or "iv" in pl:
                    args.append(f"{p}: nonce")
                elif "key" in pl:
                    args.append(f"{p}: keyB64")
                elif "cipher" in pl or "payload" in pl or "data" in pl or "bytes" in pl:
                    args.append(f"{p}: ciphertext")
            return f"return {'await ' if decrypt_bytes['is_async'] else ''}{t}({', '.join(args)});"
        # Positional: standard contract is (nonce, ciphertext, keyB64) or (ciphertext, nonce, keyB64)
        if len(pnames) >= 3 and "key" in pnames[0].lower():
            return f"return {'await ' if decrypt_bytes['is_async'] else ''}{t}(keyB64, nonce, ciphertext);"
        if len(pnames) >= 3 and ("cipher" in pnames[0].lower() or "payload" in pnames[0].lower()):
            return f"return {'await ' if decrypt_bytes['is_async'] else ''}{t}(ciphertext, nonce, keyB64);"
        return f"return {'await ' if decrypt_bytes['is_async'] else ''}{t}(nonce, ciphertext, keyB64);"

    def _call_decrypt_snap() -> str:
        if decrypt_snap:
            t = _target(decrypt_snap)
            pnames = decrypt_snap["param_names"]
            if decrypt_snap["is_named"]:
                args = []
                for p in pnames:
                    pl = p.lower()
                    if "nonce" in pl or "iv" in pl:
                        args.append(f"{p}: nonce")
                    elif "key" in pl:
                        args.append(f"{p}: keyB64")
                    elif "cipher" in pl or "payload" in pl or "data" in pl:
                        args.append(f"{p}: ciphertext")
                return (
                    f"final dynamic res = {'await ' if decrypt_snap['is_async'] else ''}{t}({', '.join(args)});\n"
                    f"  if (res is Map<String, dynamic>) return res;\n"
                    f"  if (res is Map) return Map<String, dynamic>.from(res);\n"
                    f"  if (res is String) return Map<String, dynamic>.from(jsonDecode(res) as Map);\n"
                    f"  return Map<String, dynamic>.from(jsonDecode(utf8.decode(res as List<int>)) as Map);"
                )
            if len(pnames) >= 3 and "key" in pnames[0].lower():
                call_expr = f"{t}(keyB64, nonce, ciphertext)"
            else:
                call_expr = f"{t}(nonce, ciphertext, keyB64)"
            return (
                f"final dynamic res = {'await ' if decrypt_snap['is_async'] else ''}{call_expr};\n"
                f"  if (res is Map<String, dynamic>) return res;\n"
                f"  if (res is Map) return Map<String, dynamic>.from(res);\n"
                f"  if (res is String) return Map<String, dynamic>.from(jsonDecode(res) as Map);\n"
                f"  return Map<String, dynamic>.from(jsonDecode(utf8.decode(res as List<int>)) as Map);"
            )
        return (
            "final gz = await e2eDecryptBytes(nonce, ciphertext, keyB64);\n"
            "  final raw = gzip.decode(gz);\n"
            "  return Map<String, dynamic>.from(jsonDecode(utf8.decode(raw)) as Map);"
        )

    def _call_decode_key() -> str:
        if decode_key:
            t = _target(decode_key)
            return f"return {t}(keyB64);"
        return (
            "final raw = base64Url.decode(base64Url.normalize(keyB64.trim()));\n"
            "  if (raw.length != 32) throw ArgumentError('Expected 32-byte key');\n"
            "  return Uint8List.fromList(raw);"
        )

    def _call_hash_path() -> str:
        if not hash_path:
            raise AssertionError(f"{cls} in crypto_service.dart missing hashRelPath")
        return f"return {_target(hash_path)}(relPath);"

    def _call_sha_bytes() -> str:
        if not sha_bytes:
            return "return sha256.convert(data).toString();"
        return f"return {_target(sha_bytes)}(data);"

    _ = has_default_ctor
    return f"""
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:crypto/crypto.dart';
import 'package:{pkg}/services/crypto_service.dart';

Uint8List e2eDecodeKey(String keyB64) {{
  {_call_decode_key()}
}}

Future<Uint8List> e2eDecryptBytes(Uint8List nonce, Uint8List ciphertext, String keyB64) async {{
  {_call_decrypt_bytes()}
}}

Future<Map<String, dynamic>> e2eDecryptSnapshot(Uint8List nonce, Uint8List ciphertext, String keyB64) async {{
  {_call_decrypt_snap()}
}}

String e2eHashRelPath(String relPath) {{
  {_call_hash_path()}
}}

String e2eSha256Hex(List<int> data) {{
  {_call_sha_bytes()}
}}
"""


def build_dart_tr_utils_adapter() -> str:
    """Inspect mobile/lib/utils/tr_utils.dart and emit uniform Dart wrappers."""
    pkg = get_mobile_package_name()
    src = read_mobile_file("lib/utils/tr_utils.dart")
    cls = "TrUtils" if "class TrUtils" in src else ""

    def _wrap_expr(candidates: list[str], pos_args: str, named_args: str, fallback_err: str) -> str:
        meta = _detect_member_call(src, cls or "TrUtils", candidates)
        if not meta:
            raise AssertionError(f"tr_utils.dart missing {fallback_err}")
        target = (
            meta["name"]
            if meta["is_top_level"]
            else (
                f"{meta['class_name']}.{meta['name']}"
                if meta["is_static"]
                else f"{meta['class_name']}().{meta['name']}"
            )
        )
        args = named_args if meta["is_named"] else pos_args
        return f"{target}({args})"

    tr_lower_call = _wrap_expr(["trLower", "tr_lower"], "text", "text", "trLower")
    fmt_curr_call = _wrap_expr(
        ["formatCurrency", "format_currency"],
        "amount, currency",
        "amount, currency: currency",
        "formatCurrency",
    )
    clean_phone_call = _wrap_expr(
        ["cleanPhoneForWhatsapp", "cleanPhoneForWhatsApp", "clean_phone_for_whatsapp"],
        "phone",
        "phone",
        "cleanPhoneForWhatsapp",
    )
    due_status_meta = _detect_member_call(src, cls or "TrUtils", ["computeDueStatus", "dueStatus", "compute_due_status"])
    due_block = "throw UnimplementedError('computeDueStatus missing');"
    if due_status_meta:
        target = (
            due_status_meta["name"]
            if due_status_meta["is_top_level"]
            else (
                f"{due_status_meta['class_name']}.{due_status_meta['name']}"
                if due_status_meta["is_static"]
                else f"{due_status_meta['class_name']}().{due_status_meta['name']}"
            )
        )
        due_block = f"final res = {target}(endDate);\n  return res == null ? '' : (res is String ? res : res.label);"

    return f"""
import 'package:{pkg}/utils/tr_utils.dart';

String e2eTrLower(String text) => {tr_lower_call};
String e2eFormatCurrency(num? amount, [String currency = 'TRY']) => {fmt_curr_call};
String e2eCleanPhone(String? phone) => {clean_phone_call};
dynamic e2eComputeDueStatus(String? endDate) {{
  {due_block}
}}
"""


def _extract_constructor_params(src: str, class_name: str) -> tuple[bool, list[tuple[str, str]]]:
    """Return (is_named, [(type_or_empty, param_name), ...]) for the primary constructor."""
    m = re.search(rf"\b{re.escape(class_name)}\s*\(([^)]*)\)", src, re.DOTALL)
    if not m:
        return False, []
    raw = m.group(1).strip()
    if not raw:
        return False, []
    is_named = "{" in raw
    cleaned = raw.replace("{", "").replace("}", "")
    params: list[tuple[str, str]] = []
    for part in cleaned.split(","):
        tok = part.strip()
        if not tok:
            continue
        tok = re.sub(r"\brequired\s+", "", tok)
        tok = tok.split("=")[0].strip()
        tok = re.sub(r"\bthis\.", "", tok)
        words = tok.split()
        if len(words) == 1:
            params.append(("", words[0]))
        else:
            params.append((" ".join(words[:-1]), words[-1]))
    return is_named, params


def build_dart_turso_adapter() -> str:
    """Inspect mobile/lib/services/turso_client.dart and emit uniform Dart wrappers."""
    pkg = get_mobile_package_name()
    src = read_mobile_file("lib/services/turso_client.dart")
    cls = _find_class_name(src, ["TursoClient"])
    is_named, ctor_params = _extract_constructor_params(src, cls)

    has_allow_insecure = any(p[1] == "allowInsecureForTesting" for p in ctor_params)

    def _ctor_expr(url_var: str, tok_var: str, client_var: str | None = None) -> str:
        if not ctor_params:
            return f"{cls}()"
        if is_named:
            parts = []
            for ptype, pname in ctor_params:
                pl = pname.lower()
                if "url" in pl or "endpoint" in pl or "host" in pl:
                    parts.append(f"{pname}: {url_var}")
                elif "token" in pl or "auth" in pl:
                    parts.append(f"{pname}: {tok_var}")
                elif pname == "allowInsecureForTesting":
                    parts.append(f"{pname}: {url_var}.startsWith('http://')")
                elif client_var and ("client" in pl or "http" in ptype.lower()):
                    parts.append(f"{pname}: {client_var}")
            return f"{cls}({', '.join(parts)})"
        pos = []
        for ptype, pname in ctor_params:
            pl = pname.lower()
            if "url" in pl or "endpoint" in pl:
                pos.append(url_var)
            elif "token" in pl or "auth" in pl:
                pos.append(tok_var)
            elif client_var and ("client" in pl or "http" in ptype.lower()):
                pos.append(client_var)
        return f"{cls}({', '.join(pos)})"

    norm_meta = _detect_member_call(
        src, cls, ["normalizePipelineUri", "normalizeUrl", "normalizePipelineUrl", "toPipelineUrl"]
    )
    if norm_meta:
        t = (
            norm_meta["name"]
            if norm_meta["is_top_level"]
            else (
                f"{cls}.{norm_meta['name']}"
                if norm_meta["is_static"]
                else f"e2eMakeTursoClient('https://example.turso.io', 'tok').{norm_meta['name']}"
            )
        )
        if has_allow_insecure:
            norm_body = f"return {t}(rawUrl, allowInsecureForTesting: rawUrl.trim().startsWith('http://')).toString();"
        else:
            norm_body = f"return {t}(rawUrl).toString();"
    else:
        norm_body = "return e2eMakeTursoClient(rawUrl, 'tok').pipelineUri.toString();"

    exec_meta = _detect_member_call(
        src, cls, ["executePipeline", "query", "execute", "executeOne", "executeBatch", "pipeline"]
    )
    if not exec_meta:
        raise AssertionError(f"{cls} in turso_client.dart exposes no query/execute method")

    exec_name = exec_meta["name"]
    if exec_name == "executePipeline" and "HranaStmt" in src:
        exec_body = (
            "final hArgs = <HranaArg>[\n"
            "    for (final a in (args ?? const []))\n"
            "      if (a == null) HranaArg.nullValue()\n"
            "      else if (a is int) HranaArg.integer(a)\n"
            "      else if (a is double) HranaArg.float(a)\n"
            "      else HranaArg.text(a.toString()),\n"
            "  ];\n"
            "  return await client.executePipeline([HranaStmt(sql, hArgs)]);"
        )
    elif exec_name == "executeBatch":
        exec_body = "return await client.executeBatch([{'sql': sql, 'args': args ?? const []}]);"
    elif exec_meta["is_named"]:
        exec_body = f"return await client.{exec_name}(sql: sql, args: args ?? const []);"
    elif len(exec_meta["param_names"]) >= 2:
        exec_body = f"return await client.{exec_name}(sql, args ?? const []);"
    else:
        exec_body = f"return await client.{exec_name}(sql);"

    return f"""
import 'package:http/http.dart' as http;
import 'package:{pkg}/services/turso_client.dart';

{cls} e2eMakeTursoClient(String url, String token, [http.Client? httpClient]) {{
  return {_ctor_expr('url', 'token', 'httpClient')};
}}

String e2eNormalizeTursoUrl(String rawUrl) {{
  {norm_body}
}}

Future<dynamic> e2eExecuteTursoSql({cls} client, String sql, [List<dynamic>? args]) async {{
  {exec_body}
}}
"""


def build_dart_sync_repo_adapter() -> str:
    """Inspect sync_repository.dart + secure_store.dart and emit uniform Dart helpers."""
    pkg = get_mobile_package_name()
    repo_src = read_mobile_file("lib/services/sync_repository.dart")
    turso_src = read_mobile_file("lib/services/turso_client.dart")
    cls = _find_class_name(repo_src, ["SyncRepository"])
    is_named, ctor_params = _extract_constructor_params(repo_src, cls)
    param_names = {p[1] for p in ctor_params}
    has_allow_insecure = "allowInsecureForTesting" in turso_src

    if "secureStore" in param_names and "fetchAndDecryptSnapshot" in repo_src:
        allow_arg = ", allowInsecureForTesting: u.startsWith('http://')" if has_allow_insecure else ""
        return f"""
import 'dart:typed_data';
import 'package:{pkg}/models/snapshot_models.dart';
import 'package:{pkg}/services/crypto_service.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/services/sync_repository.dart';

class _E2eMemSecureBackend implements SecureStorageBackend {{
  _E2eMemSecureBackend(String url, String token, String masterKey)
      : _map = {{
          SecureStore.keyTursoUrl: url,
          SecureStore.keyReadOnlyToken: token,
          SecureStore.keyMasterKey: masterKey,
        }};
  final Map<String, String> _map;
  @override
  Future<String?> read(String key) async => _map[key];
  @override
  Future<void> write(String key, String value) async => _map[key] = value;
  @override
  Future<void> delete(String key) async => _map.remove(key);
}}

{cls} e2eMakeSyncRepoForCreds(String url, String roToken, String masterKeyB64) {{
  final store = SecureStore(backend: _E2eMemSecureBackend(url, roToken, masterKeyB64));
  return {cls}(
    secureStore: store,
    cryptoService: const CryptoService(),
    clientFactory: (u, t) => TursoClient(tursoUrl: u, readOnlyToken: t{allow_arg}),
  );
}}

Future<SnapshotPayload> e2eFetchSnapshot(String url, String roToken, String masterKeyB64) async {{
  final repo = e2eMakeSyncRepoForCreds(url, roToken, masterKeyB64);
  final res = await repo.fetchAndDecryptSnapshot();
  return res.snapshot;
}}

Future<Uint8List> e2eFetchPdfBytes(String url, String roToken, String masterKeyB64, String relPath) async {{
  final repo = e2eMakeSyncRepoForCreds(url, roToken, masterKeyB64);
  return await repo.fetchAndDecryptPdf(relPath);
}}
"""

    raise AssertionError(f"Unsupported SyncRepository signature in sync_repository.dart: {ctor_params}")



@dataclass
class FlutterTestHarness:
    """Session-scoped external temp Flutter test package referencing mobile/ via path:."""

    mobile_dir: str
    pubspec_mtime: float
    harness_dir: str = field(init=False)
    package_name: str = field(init=False)
    flutter_bin: str = field(init=False)
    _initialized: bool = False

    def __post_init__(self) -> None:
        self.flutter_bin = find_flutter_bin()
        self.package_name = get_mobile_package_name()
        self.harness_dir = tempfile.mkdtemp(prefix="kcm_e2e_flutter_")
        atexit.register(self.cleanup)

    def cleanup(self) -> None:
        if os.path.isdir(self.harness_dir):
            shutil.rmtree(self.harness_dir, ignore_errors=True)

    def ensure_ready(self) -> None:
        if self._initialized:
            return
        pubspec = parse_pubspec(os.path.join(self.mobile_dir, "pubspec.yaml"))
        mobile_path_posix = self.mobile_dir.replace("\\", "/")
        dep_lines = [
            "  flutter:",
            "    sdk: flutter",
            f"  {self.package_name}:",
            f'    path: "{mobile_path_posix}"',
        ]
        for dep, spec in (pubspec.get("dependencies") or {}).items():
            if dep in ("flutter", self.package_name):
                continue
            if isinstance(spec, str) and spec:
                dep_lines.append(f'  {dep}: "{spec}"')
            elif isinstance(spec, dict) and "sdk" in spec:
                dep_lines.append(f"  {dep}:")
                dep_lines.append(f"    sdk: {spec['sdk']}")
            else:
                dep_lines.append(f"  {dep}: any")

        sdk_constraint = (pubspec.get("environment") or {}).get("sdk") or "^3.10.0"
        yaml_text = "\n".join(
            [
                "name: kcm_e2e_harness",
                "description: External zero-mutation E2E harness for mobile/",
                "publish_to: none",
                "environment:",
                f'  sdk: "{sdk_constraint}"',
                "dependencies:",
                *dep_lines,
                "dev_dependencies:",
                "  flutter_test:",
                "    sdk: flutter",
                "flutter:",
                "  uses-material-design: true",
                "",
            ]
        )
        with open(os.path.join(self.harness_dir, "pubspec.yaml"), "w", encoding="utf-8") as fh:
            fh.write(yaml_text)
        os.makedirs(os.path.join(self.harness_dir, "test"), exist_ok=True)

        proc = subprocess.run(
            [self.flutter_bin, "pub", "get", "--offline"],
            cwd=self.harness_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                "External Flutter harness 'flutter pub get --offline' failed.\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        self._initialized = True

    def run_test_code(
        self,
        test_code: str,
        test_name: str | None = None,
        fixture_data: dict[str, Any] | None = None,
        timeout: int = 120,
    ) -> dict[str, Any]:
        self.ensure_ready()
        uid = uuid.uuid4().hex[:10]
        fname = test_name or f"e2e_{uid}_test.dart"
        if not fname.endswith("_test.dart"):
            fname = f"{fname}_test.dart"
        test_file = os.path.join(self.harness_dir, "test", fname)
        fixture_file: str | None = None
        env = os.environ.copy()

        try:
            # Hoist and deduplicate Dart import directives above any declarations
            import_lines: list[str] = []
            seen_imports: set[str] = set()
            body_lines: list[str] = []
            for raw_line in test_code.splitlines():
                stripped = raw_line.strip()
                if stripped.startswith("import ") and stripped.endswith(";"):
                    if stripped not in seen_imports:
                        seen_imports.add(stripped)
                        import_lines.append(stripped)
                else:
                    body_lines.append(raw_line)
            normalized_code = "\n".join(import_lines) + "\n\n" + "\n".join(body_lines) + "\n"
            with open(test_file, "w", encoding="utf-8") as fh:
                fh.write(normalized_code)

            cmd = [self.flutter_bin, "test", "--no-pub", "--reporter", "json"]
            if fixture_data is not None:
                fixture_file = os.path.join(self.harness_dir, f"fixture_{uid}.json")
                with open(fixture_file, "w", encoding="utf-8") as fh:
                    json.dump(fixture_data, fh, ensure_ascii=False)
                env["KCM_E2E_FIXTURE"] = fixture_file
                cmd.append(f"--dart-define=KCM_E2E_FIXTURE={fixture_file}")
            cmd.append(os.path.join("test", fname))

            proc = subprocess.run(
                cmd,
                cwd=self.harness_dir,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            events: list[dict[str, Any]] = []
            prints: list[str] = []
            errors: list[str] = []
            passed_tests = 0
            failed_tests = 0
            skipped_tests = 0

            for line in proc.stdout.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                events.append(ev)
                etype = ev.get("type")
                if etype == "print":
                    prints.append(str(ev.get("message", "")))
                elif etype == "error":
                    errors.append(
                        f"{ev.get('error', '')}\n{ev.get('stackTrace', '')}".strip()
                    )
                elif etype == "testDone" and not ev.get("hidden", False):
                    if ev.get("skipped"):
                        skipped_tests += 1
                    elif ev.get("result") == "success":
                        passed_tests += 1
                    else:
                        failed_tests += 1

            if (
                proc.returncode != 0
                or failed_tests > 0
                or skipped_tests > 0
                or passed_tests == 0
                or errors
            ):
                raise AssertionError(
                    f"Flutter E2E test '{fname}' failed (rc={proc.returncode}, "
                    f"passed={passed_tests}, failed={failed_tests}, skipped={skipped_tests}).\n"
                    f"Errors:\n" + "\n---\n".join(errors) + "\n"
                    f"Prints:\n" + "\n".join(prints) + "\n"
                    f"STDERR:\n{proc.stderr}\n"
                    f"RAW STDOUT (tail):\n{proc.stdout[-2000:]}"
                )
            return {
                "passed": passed_tests,
                "failed": failed_tests,
                "skipped": skipped_tests,
                "prints": prints,
                "events": events,
            }
        finally:
            if os.path.isfile(test_file):
                try:
                    os.remove(test_file)
                except OSError:
                    pass
            if fixture_file and os.path.isfile(fixture_file):
                try:
                    os.remove(fixture_file)
                except OSError:
                    pass


_SESSION_HARNESS: FlutterTestHarness | None = None


def get_session_harness() -> FlutterTestHarness:
    global _SESSION_HARNESS
    pubspec_path = os.path.join(MOBILE_DIR, "pubspec.yaml")
    if not os.path.isfile(pubspec_path):
        raise FileNotFoundError(f"mobile/pubspec.yaml missing at {pubspec_path}")
    mtime = os.path.getmtime(pubspec_path)
    if (
        _SESSION_HARNESS is None
        or _SESSION_HARNESS.mobile_dir != MOBILE_DIR
        or _SESSION_HARNESS.pubspec_mtime != mtime
    ):
        _SESSION_HARNESS = FlutterTestHarness(mobile_dir=MOBILE_DIR, pubspec_mtime=mtime)
    return _SESSION_HARNESS


def run_flutter_test_code(
    test_code: str,
    test_name: str | None = None,
    fixture_data: dict[str, Any] | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    return get_session_harness().run_test_code(
        test_code=test_code,
        test_name=test_name,
        fixture_data=fixture_data,
        timeout=timeout,
    )


def run_dart_probe(
    dart_code: str,
    args: list[str] | None = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess:
    dart_bin = find_dart_bin()
    pkg_cfg = os.path.join(MOBILE_DIR, ".dart_tool", "package_config.json")
    if not os.path.isfile(pkg_cfg):
        raise FileNotFoundError(f"mobile/.dart_tool/package_config.json missing: {pkg_cfg}")
    with tempfile.TemporaryDirectory(prefix="kcm_dart_probe_") as tmp_dir:
        probe_file = os.path.join(tmp_dir, "probe.dart")
        with open(probe_file, "w", encoding="utf-8") as fh:
            fh.write(dart_code)
        cmd = [dart_bin, "run", f"--packages={pkg_cfg}", probe_file, *(args or [])]
        return subprocess.run(
            cmd,
            cwd=tmp_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )


def run_mobile_flutter_command(
    args: list[str],
    timeout: int = 180,
) -> subprocess.CompletedProcess:
    if not os.path.isdir(MOBILE_DIR):
        raise FileNotFoundError(f"mobile/ directory missing: {MOBILE_DIR}")
    flutter_bin = find_flutter_bin()
    return subprocess.run(
        [flutter_bin, *args],
        cwd=MOBILE_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def inspect_apk(apk_path: str | None = None) -> dict[str, Any]:
    target = apk_path or DEFAULT_APK_PATH
    if not os.path.isfile(target):
        raise FileNotFoundError(f"Release APK not found: {target}")
    size_bytes = os.path.getsize(target)
    with zipfile.ZipFile(target, "r") as zf:
        bad_entry = zf.testzip()
        namelist = zf.namelist()
    native_libs = [n for n in namelist if n.startswith("lib/") and n.endswith(".so")]
    flutter_assets = [n for n in namelist if n.startswith("assets/flutter_assets/")]
    sig_files = [
        n
        for n in namelist
        if n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC", ".SF"))
    ]

    xmltree_out = ""
    badging_out = ""
    apksigner_rc: int | None = None
    apksigner_out = ""

    try:
        aapt2 = find_build_tools_binary(["aapt2.exe", "aapt2"])
        p_xml = subprocess.run(
            [aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml", target],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if p_xml.returncode == 0:
            xmltree_out = p_xml.stdout
        p_bad = subprocess.run(
            [aapt2, "dump", "badging", target],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if p_bad.returncode == 0:
            badging_out = p_bad.stdout
    except FileNotFoundError:
        pass

    try:
        apksigner = find_build_tools_binary(["apksigner.bat", "apksigner"])
        p_sig = subprocess.run(
            [apksigner, "verify", "--verbose", target],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        apksigner_rc = p_sig.returncode
        apksigner_out = (p_sig.stdout + "\n" + p_sig.stderr).strip()
    except FileNotFoundError:
        pass

    is_signed = bool(sig_files) or (apksigner_rc == 0)

    return {
        "path": target,
        "size_bytes": size_bytes,
        "bad_zip_entry": bad_entry,
        "namelist": namelist,
        "native_libs": native_libs,
        "flutter_assets": flutter_assets,
        "sig_files": sig_files,
        "is_signed": is_signed,
        "manifest_xmltree": xmltree_out,
        "badging": badging_out,
        "apksigner_rc": apksigner_rc,
        "apksigner_out": apksigner_out,
    }
