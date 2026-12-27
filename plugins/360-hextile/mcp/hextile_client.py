"""Thin HTTP client for the local 360 Hextile backend.

Stdlib only (urllib). The live MCP client reads local-endpoint.json and does
not assume port 8000. DEFAULT_BASE_URL is only the explicit Client() default.
No app logic — pure proxy helpers for the MCP server and Codex install.
"""

from __future__ import annotations

import http.client
import hashlib
import io
import json
import math
import os
import re
import select
import socket
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from fractions import Fraction
from contextlib import contextmanager
from contextvars import ContextVar
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Collection, Literal, Mapping, Optional

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_S = 30.0
LONG_OPERATION_TIMEOUT_S = 300.0  # Export, sequence extraction, and local vision
_LIBRARY_LOADING_DEADLINE_S = 30.0
_ENDPOINT_LEAF = "360-hextile"
_ENDPOINT_HOST = "127.0.0.1"
_ENDPOINT_MIN_PORT = 1024
_ENDPOINT_MAX_PORT = 65535
_ENDPOINT_MAX_RECEIPTS = 8
_ENDPOINT_MAX_BYTES = 65536
_ENDPOINT_CONNECT_TIMEOUT_S = 0.4
_ENDPOINT_QUERY_TIMEOUT_S = 5.0
ENDPOINT_UNVERIFIED = "endpoint_unverified"
UNSUPPORTED_CONNECTIVITY = "unsupported_connectivity"
_ENDPOINT_MESSAGES = {
    ENDPOINT_UNVERIFIED: "The local endpoint record is missing, foreign, or unverified.",
    UNSUPPORTED_CONNECTIVITY: "The Windows loopback endpoint cannot be reached.",
}


@dataclass(frozen=True)
class LocalEndpointResolution:
    """One bootstrap-record result. ``base`` is set only when ``status`` is ok."""

    status: str
    base: str | None = None
    instance_id: str | None = None
    generation: int | None = None
    receipts: tuple[Mapping[str, Any], ...] = ()
    directory: str | None = None


def _endpoint_unverified(directory: str | None = None) -> LocalEndpointResolution:
    return LocalEndpointResolution(status=ENDPOINT_UNVERIFIED, directory=directory)


def _one_line(text: str) -> str | None:
    """Reject empty, relative-looking multi-line, and multiple command results."""
    if type(text) is not str or "\x00" in text:
        return None
    lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    lines = [line for line in lines if line]
    if len(lines) != 1:
        return None
    return lines[0]


def _absolute_windows_path(value: str) -> bool:
    if any(char in value for char in "\r\n"):
        return False
    if value.startswith("\\\\"):
        parts = [part for part in value[2:].replace("/", "\\").split("\\") if part]
        return len(parts) >= 2
    return len(value) >= 3 and value[0].isalpha() and value[1] == ":" and value[2] in "\\/"


def _windows_endpoint_dir(appdata: str) -> str | None:
    cleaned = appdata.strip()
    if not _absolute_windows_path(cleaned):
        return None
    trimmed = cleaned.rstrip("\\/")
    if len(trimmed) < 3:
        return None
    joined = trimmed + "\\" + _ENDPOINT_LEAF
    leaf = joined.replace("/", "\\").rstrip("\\").split("\\")[-1]
    if leaf != _ENDPOINT_LEAF:
        return None
    return joined


def _translated_leaf(path: str) -> bool:
    pure = PurePosixPath(path)
    return (
        pure.is_absolute()
        and pure.name == _ENDPOINT_LEAF
        and ".." not in pure.parts
        and "." not in pure.parts
    )


def _run_command_text(args: list[str]) -> str:
    try:
        completed = subprocess.run(
            args,
            # Never inherit the MCP stdio pipe: under WSL, cmd.exe would read
            # (and swallow) the client's JSON-RPC messages.
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=_ENDPOINT_QUERY_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout or ""


def _query_appdata_command() -> str:
    """One process, one APPDATA query. No second lookup."""
    return _run_command_text(["cmd.exe", "/d", "/c", "echo %APPDATA%"])


def _wslpath_command(windows_dir: str) -> str:
    """One translation of one absolute Windows path."""
    return _run_command_text(["wslpath", "-u", windows_dir])


def _discover_endpoint_directory(
    env: Mapping[str, str],
    *,
    query_appdata: Callable[[], str] | None,
    translate_windows_path: Callable[[str], str] | None,
) -> str | None:
    bootstrap = env.get("HEXTILE_BOOTSTRAP_DIR")
    if type(bootstrap) is str and bootstrap.strip():
        return bootstrap.strip()
    appdata = env.get("APPDATA")
    if type(appdata) is str and _absolute_windows_path(appdata.strip()):
        windows_appdata = appdata.strip()
    else:
        raw = query_appdata() if query_appdata is not None else _query_appdata_command()
        windows_appdata = _one_line(raw)
        if windows_appdata is None:
            return None
    windows_dir = _windows_endpoint_dir(windows_appdata)
    if windows_dir is None:
        return None
    if os.name == "nt" and translate_windows_path is None:
        return windows_dir
    translator = translate_windows_path or _wslpath_command
    translated = _one_line(translator(windows_dir))
    if translated is None or not _translated_leaf(translated):
        return None
    return translated


def _endpoint_port(value: object) -> int | None:
    if type(value) is not int or not _ENDPOINT_MIN_PORT <= value <= _ENDPOINT_MAX_PORT:
        return None
    return value


def _endpoint_receipt(item: object, instance_id: str) -> bool:
    if type(item) is not dict:
        return False
    change_id = item.get("change_id")
    expected_generation = item.get("expected_generation")
    expected_instance = item.get("expected_instance_id")
    return bool(
        item.get("instance_id") == instance_id
        and type(change_id) is str
        and 1 <= len(change_id) <= 128
        and _endpoint_port(item.get("port")) is not None
        and type(expected_generation) is int
        and expected_generation >= 1
        and type(expected_instance) is str
        and expected_instance
    )


def _validated_endpoint_record(data: object) -> dict[str, Any] | None:
    """Port and literal host only. Any base, url, or origin string is ignored."""
    if type(data) is not dict:
        return None
    port = _endpoint_port(data.get("actual_port"))
    if port is None or _endpoint_port(data.get("desired_port")) != port:
        return None
    if data.get("host") != _ENDPOINT_HOST:
        return None
    generation = data.get("generation")
    instance_id = data.get("instance_id")
    pid = data.get("pid")
    receipts = data.get("receipts")
    if (
        type(generation) is not int or generation < 1
        or type(instance_id) is not str or not instance_id or len(instance_id) > 80
        or type(pid) is not int or pid < 0
        or type(receipts) is not list or len(receipts) > _ENDPOINT_MAX_RECEIPTS
        or not all(_endpoint_receipt(item, instance_id) for item in receipts)
    ):
        return None
    return {
        "port": port,
        "generation": generation,
        "instance_id": instance_id,
        "receipts": tuple(receipts),
    }


def _read_endpoint_record(directory: str) -> dict[str, Any] | None:
    path = Path(directory) / "local-endpoint.json"
    try:
        if not path.is_file() or path.stat().st_size > _ENDPOINT_MAX_BYTES:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return _validated_endpoint_record(data)


def _probe_loopback(host: str, port: int) -> bool:
    """One connect to the derived Windows loopback. Not a port scan."""
    if host != _ENDPOINT_HOST:
        return False
    try:
        with socket.create_connection((host, port), timeout=_ENDPOINT_CONNECT_TIMEOUT_S):
            return True
    except OSError:
        return False


def resolve_local_endpoint(
    *,
    environ: Mapping[str, str] | None = None,
    directory: str | None = None,
    trusted_instance_id: str | None = None,
    query_appdata: Callable[[], str] | None = None,
    translate_windows_path: Callable[[str], str] | None = None,
    probe_reachability: Callable[[str, int], bool] | None = None,
) -> LocalEndpointResolution:
    """Resolve the bootstrap record. Never fall back to port 8000.

    ``HEXTILE_BOOTSTRAP_DIR`` wins. Otherwise one absolute Windows APPDATA,
    then ``APPDATA/360-hextile``. From WSL that path is translated once.
    A missing file, a failed check, or a foreign instance_id is
    ``endpoint_unverified``. An unreachable ``127.0.0.1`` port is
    ``unsupported_connectivity``.
    """
    env = os.environ if environ is None else environ
    if trusted_instance_id is None:
        given = env.get("HEXTILE_TRUSTED_INSTANCE_ID")
        if type(given) is str and given:
            trusted_instance_id = given
    bootstrap = env.get("HEXTILE_BOOTSTRAP_DIR")
    if type(bootstrap) is str and bootstrap.strip():
        folder: str | None = bootstrap.strip()
    elif directory:
        folder = directory
    else:
        folder = _discover_endpoint_directory(
            env,
            query_appdata=query_appdata,
            translate_windows_path=translate_windows_path,
        )
    if not folder:
        return _endpoint_unverified()
    record = _read_endpoint_record(folder)
    if record is None:
        return _endpoint_unverified(folder)
    if trusted_instance_id is not None and trusted_instance_id != record["instance_id"]:
        return _endpoint_unverified(folder)
    port = int(record["port"])
    probe = probe_reachability or _probe_loopback
    if not probe(_ENDPOINT_HOST, port):
        return LocalEndpointResolution(
            status=UNSUPPORTED_CONNECTIVITY,
            instance_id=record["instance_id"],
            generation=record["generation"],
            receipts=record["receipts"],
            directory=folder,
        )
    return LocalEndpointResolution(
        status="ok",
        base=f"http://{_ENDPOINT_HOST}:{port}",
        instance_id=record["instance_id"],
        generation=record["generation"],
        receipts=record["receipts"],
        directory=folder,
    )


APP_DOWN_MSG = (
    "360 Hextile isn't running. Launch 360 Hextile, then retry."
)
UPGRADE_MSG = (
    "Upgrade 360 Hextile (needs workflows/run). "
    "This plugin requires a build with POST /api/workflows/run."
)
BATCH_UNAVAILABLE_MSG = (
    "Batch workflows are unavailable. Enable Batch in 360 Hextile "
    "(HEXTILE_BATCH_WORKFLOWS_ENABLED), then retry."
)
_BATCH_KNOWN_404 = (
    "unknown_preflight",
    "unknown_job",
    "unknown_workflow",
    "preview_unavailable",
)

_ERROR_BODY_SNIPPET = 800
_SHADER_PREFLIGHT_ERROR_CAP = 8 * 1024
_REQUEST_HEADERS: ContextVar[Mapping[str, str]] = ContextVar(
    "hextile_request_headers", default={}
)

_WORKSPACE_HANDLE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_WORKSPACE_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
_WORKSPACE_SUFFIX = re.compile(r"[1-9][0-9]{0,15}\Z")
MAX_WORKSPACE_GENERATION = 2**53 - 1
# APP keeps every loss row and only folds kept/clamped into the leftover room
# under a 64-row cap. Drivers cap at 1024, so 512 would refuse a legal delete.
_MERGE_MAX_ENTRIES = 2048
# Each key is its own result row and the package budget allows 8,192 keys, so
# timeline rows use the same units cap as timeline reads.
_TIMELINE_UNITS_MAX = 16384
# Gesture report lines name every muted channel or left-out curve in one line.
_GESTURE_MAX_LINES = 4096
_GESTURE_MAX_LINE = 16384
_MERGE_MAX_FAMILY = 64
_MERGE_MAX_ID = 256
_MERGE_MAX_FIELD = 64
_MERGE_OUTCOMES = frozenset({
    "kept", "clamped", "fell_back", "disabled", "removed", "rewritten", "skipped", "lost_to_human",
})
_COMPILE_STATUS = frozenset({"pending", "passed", "failed", "not_observed"})
_PACKAGE_ADDRESS = re.compile(r"^[A-Za-z0-9_.-]{1,128}\Z")
_SHADER_MEMBER = re.compile(r"(?:scene\.json|presets/[A-Za-z0-9_-]{1,128}\.json|timelines/[A-Za-z0-9_-]{1,128}\.json)")
_SHADER_CHANNEL = re.compile(r"(?:param|reframe)/(?:[^/~\x00-\x20]|~[01])+(?:/(?:[^/~\x00-\x20]|~[01])+)*")
_SHADER_TIME = re.compile(r"(?:0|-?[1-9][0-9]{0,31})(?:/[1-9][0-9]{0,31})?")
_SHADER_GESTURE_OPS = frozenset({
    "timeline_new", "timeline_duplicate", "timeline_rename", "timeline_delete",
    "timeline_select", "timeline_on", "timeline_length", "timeline_return_length",
    "scene_range_set", "selected_range_set", "selected_range_i", "selected_range_o",
    "selected_range_clear", "key_first", "key_add", "key_update", "key_move",
    "key_delete", "key_ease", "key_handles", "key_stop", "row_key", "row_ease", "row_handles", "row_stop",
    "row_distribute", "value_set", "own_value", "return_value", "keys_mute",
    "return_keys", "source_choose", "hold_steady", "return_driver", "driver_edit",
    "curve_read_insert", "timeline_audio", "item_duplicate", "curve_apply", "curves_paste",
    "curves_import", "detached_attach", "transfer_send", "timeline_import",
    "preset_apply", "preset_save", "look_make", "look_save",
})


def _shader_format_refusal(*, reply: bool = False) -> HextileClientError:
    return HextileClientError(
        "This Shader was made with an older version." if not reply else
        "Update 360 Hextile to use the Shader format-2 MCP contract.",
        kind="unsupported" if reply else "other", status_code=409 if reply else 422, code="unsupported_version",
        next_step="Use the current Shader format-2 schema and member addresses.",
    )


def _shader_exact_time(value: Any, *, signed: bool = True) -> bool:
    if type(value) is not str or not _SHADER_TIME.fullmatch(value):
        return False
    time = Fraction(value)
    return str(time) == value and (signed or time >= 0) and abs(time) <= 10**9


def _shader_channel(value: Any) -> bool:
    return type(value) is str and len(value) <= 512 and _SHADER_CHANNEL.fullmatch(value) is not None


def _shader_generation(value: Any) -> bool:
    return type(value) is int and 0 <= value <= 2**53 - 1


def _shader_fps(value: Any) -> bool:
    return (type(value) is list and len(value) == 2
            and all(_shader_generation(part) and part > 0 for part in value))


def _preset_witness(row: Any) -> bool:
    return (type(row) is dict and set(row) == {"id", "revision", "preset_hash"}
            and type(row["id"]) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", row["id"]) is not None
            and type(row["revision"]) is int and row["revision"] >= 1 and _creation_digest(row["preset_hash"]))

_OUTPUT_PROFILES = {"png-master/1", "shader-linear-rgba-exr/1", "dome-png/1",
                    "shader-raster-still/1"}
_OUTPUT_OWNER = {"request_id", "shader", "project_context_witness", "base",
                 "studio_surface_id"}
# These work on the saved Shader when no surface is open.
_OPEN_SURFACE_OPTIONAL = {"preview", "preflight", "still", "bundle", "project"}
_SHADER_INPUTS_HEADERS = {"X-Hextile-Shader-Inputs": "1"}
# Exports, imports, previews and still checks: also running jobs, sizes, the clip choice and inputs_from_proxy.
_SHADER_SHARING_HEADERS = {"X-Hextile-Shader-Inputs": "2"}
_CLIP_CHOICES = ("originals", "proxy", "link")


def _absolute_task_path(value: Any) -> bool:
    """Native task syntax is independent of the MCP host filesystem."""
    return type(value) is str and (PureWindowsPath(value).is_absolute()
                                  or PurePosixPath(value).is_absolute())


def _safe_output_leaf(name: Any, suffixes: set[str]) -> bool:
    """The native writer's portable leaf rule, with a profile-specific suffix."""
    if (type(name) is not str or not 1 <= len(name) <= 255
            or name[-1] in {".", " "}
            or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in name)
            or PureWindowsPath(name).is_reserved()
            or re.match(r"^(?:COM|LPT)[1-9¹²³](?:\.|$)", name, re.I)):
        return False
    return PureWindowsPath(name).suffix.lower() in suffixes


def _safe_task_output_path(value: Any, suffixes: set[str]) -> bool:
    if not _absolute_task_path(value) or len(value) > 4096:
        return False
    native = PureWindowsPath(value) if PureWindowsPath(value).is_absolute() else PurePosixPath(value)
    return _safe_output_leaf(native.name, suffixes)


def _native_pose(output: Mapping[str, Any]) -> bool:
    return all(type(output[key]) in (int, float) and math.isfinite(output[key])
               and lo <= output[key] <= hi for key, lo, hi in
               (("fov_deg", 10, 360), ("pan", -180, 180), ("tilt", -90, 90), ("roll", -180, 180))
               if key in output)



def _valid_preservation(output: Mapping[str, Any]) -> bool:
    fields = {"preserve_360", "preserve_360_profile"} & output.keys()
    if not fields:
        return True
    if (output.get("projection") not in {"fulldome", "fulldome_angular"}
            or type(output.get("preserve_360")) is not bool):
        return False
    if output["preserve_360"]:
        return output.get("preserve_360_profile", "shader-dome-from-360/1") == "shader-dome-from-360/1"
    return "preserve_360_profile" not in output


def _dome_preservation(output: Mapping[str, Any]) -> bool:
    """Dome preservation discovery; a Reframe preserve_360 never asks for it."""
    return "preserve_360" in output and output.get("projection") != "reframe"


def _reframe_direct(output: Mapping[str, Any]) -> bool:
    """A Direct Reframe request needs shader_reframe_render discovery; true is today's method."""
    return output.get("projection") == "reframe" and output.get("preserve_360") is False

_RASTER_PROFILES = {"rgb8": "shader-rgb8-bounded/1", "area": "unit-linear-area/1",
                    "reference": "shader-cpu-rgb8/1", "draw_geometry": "native-guarded-tiles/1"}


def _valid_raster_policy(value: Any, format: str | None) -> bool:
    fields = {"profile", "processing"} | ({"png_compress_level"} if format == "PNG" else set())
    return (type(value) is dict and set(value) == fields and value["profile"] == "shader-raster-policy/1"
            and type(value["processing"]) is str and value["processing"] in {"auto", "cpu"}
            and format in {None, "PNG", "JPG"} and (format != "PNG"
                or type(value["png_compress_level"]) is int and value["png_compress_level"] in {0, 6}))


def _closed_native_execution(policy: Mapping[str, Any], execution: Any) -> bool:
    """Completed automatic receipt. Flags are that job's bools.

    A request cannot set them. A CPU outcome cannot claim either flag. A native
    pair may carry true or false so a stored receipt stays readable after the
    production gates change.
    """
    if type(execution) is not dict or set(execution) != {
            "profile", "requested_processing", "actual_processing", "reason", "profiles",
            "gpu_qualified", "production_activated", "repair_fraction"}:
        return False
    fraction = execution["repair_fraction"]
    qualified = execution["gpu_qualified"]
    activated = execution["production_activated"]
    if (policy.get("processing") != "auto" or execution["requested_processing"] != "auto"
            or execution["profile"] != policy["profile"] or execution["profiles"] != _RASTER_PROFILES
            or type(qualified) is not bool or type(activated) is not bool
            or isinstance(fraction, bool) or type(fraction) not in (int, float)
            or not math.isfinite(fraction) or not 0 <= fraction <= 1):
        return False
    pair = (execution["actual_processing"], execution["reason"])
    if pair[0] == "cpu" and (qualified or activated):
        return False
    if pair == ("retained_native", "unreviewed"):
        return fraction == 0
    if pair == ("retained_native_with_cpu_repair", "cpu_repair"):
        return 0 < fraction <= 1
    return pair in {("cpu", "dense_cpu_fallback"), ("cpu", "cpu_fallback")}


def _valid_raster_evidence(value: Mapping[str, Any], format: str | None) -> bool:
    if "raster_policy" not in value:
        return "raster_execution" not in value
    policy, execution = value["raster_policy"], value.get("raster_execution")
    if not _valid_raster_policy(policy, format) or "raster_execution" not in value:
        return False
    if execution is None:
        return True
    cpu = {"profile": policy["profile"], "requested_processing": policy["processing"],
           "actual_processing": "cpu", "reason": "forced_cpu" if policy["processing"] == "cpu" else "gpu_unqualified",
           "profiles": _RASTER_PROFILES}
    return execution == cpu or _closed_native_execution(policy, execution)



def _valid_shader_scale(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 1


# Static Shader Reframe. The camera pose lives in the saved document; a request
# names the camera and the output choices only. preserve_360 false is Direct
# (shader-reframe-direct/1, no source/softness); omitted or true is Preserve 360°
# (shader-reframe/1).
_REFRAME_PROFILE = "shader-reframe/1"
_REFRAME_DIRECT_PROFILE = "shader-reframe-direct/1"
_REFRAME_PROFILES = frozenset({_REFRAME_PROFILE, _REFRAME_DIRECT_PROFILE})
_REFRAME_CAMERA_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_REFRAME_FITS = frozenset({"keep_fov", "match_width", "match_height"})
_REFRAME_PROJECTIONS = frozenset({"gnomonic", "stereographic"})
_REFRAME_BLOCK = frozenset({"profile", "camera_id", "camera_name", "width", "height", "fit", "pose",
                            "output_fov", "source", "softness"})
_REFRAME_DIRECT_BLOCK = _REFRAME_BLOCK - {"source", "softness"}
_REFRAME_SUMMARY = frozenset({"camera_id", "camera_name", "width", "height", "fit", "first_pose",
                              "output_fov_range", "source", "softness"})
_REFRAME_CAMERA = frozenset({"name", "pan", "tilt", "roll", "fov", "projection", "frame"})


def _reframe_side(value: Any) -> bool:
    return type(value) is int and 2 <= value <= 16384 and value % 2 == 0


def _reframe_camera_id(value: Any) -> bool:
    return type(value) is str and _REFRAME_CAMERA_ID.fullmatch(value) is not None


def _valid_reframe_intent(output: Any, extra: frozenset | set = frozenset()) -> bool:
    """Request shape: camera id, output size, fit and method. Pose fields are refused."""
    return (type(output) is dict and output.get("projection") == "reframe"
            and {"projection", "camera_id", "width", "height"} <= output.keys()
            and not set(output) - {"projection", "camera_id", "width", "height", "fit", "preserve_360"} - set(extra)
            and type(output.get("preserve_360", True)) is bool
            and _reframe_camera_id(output["camera_id"])
            and _reframe_side(output["width"]) and _reframe_side(output["height"])
            and output.get("fit", "keep_fov") in _REFRAME_FITS)


def _reframe_pose(pose: Any) -> bool:
    return (type(pose) is dict and set(pose) == {"pan", "tilt", "roll", "fov", "projection", "frame"}
            and pose["projection"] in _REFRAME_PROJECTIONS
            and all(type(pose[key]) in (int, float) and math.isfinite(pose[key]) for key in ("pan", "tilt", "roll", "fov"))
            and type(pose["frame"]) is dict and set(pose["frame"]) == {"width", "height"}
            and _reframe_side(pose["frame"]["width"]) and _reframe_side(pose["frame"]["height"]))


def _reframe_source(source: Any, softness: Any) -> bool:
    if (type(source) is not dict or set(source) != {"width", "height"}
            or any(type(source[key]) is not int or source[key] < 2 for key in source)):
        return False
    return softness is None or (type(softness) is dict and softness == {
        "source_width": source["width"], "source_height": source["height"]})


def _valid_reframe_block(block: Any, *, ss: bool = False) -> bool:
    """The closed frozen block admission resolved (either profile); ``ss`` adds the preview's scale."""
    direct = type(block) is dict and block.get("profile") == _REFRAME_DIRECT_PROFILE
    keys = _REFRAME_DIRECT_BLOCK if direct else _REFRAME_BLOCK
    if type(block) is not dict or set(block) != (keys | ({"ss"} if ss else set())):
        return False
    return (block["profile"] in _REFRAME_PROFILES and _reframe_camera_id(block["camera_id"])
            and type(block["camera_name"]) is str and 1 <= len(block["camera_name"]) <= 64
            and _reframe_side(block["width"]) and _reframe_side(block["height"])
            and block["fit"] in _REFRAME_FITS and _reframe_pose(block["pose"])
            and type(block["output_fov"]) in (int, float) and math.isfinite(block["output_fov"]) and block["output_fov"] > 0
            and (direct or _reframe_source(block["source"], block["softness"]))
            and (not ss or _valid_shader_scale(block["ss"])))


def _valid_reframe_summary(summary: Any) -> bool:
    """Bounded preflight/inspect echo: first pose, constant FOV range, source and softness.

    A Direct summary carries preserve_360 false with null source and softness.
    """
    direct = type(summary) is dict and summary.get("preserve_360") is False
    if type(summary) is not dict or set(summary) != _REFRAME_SUMMARY | ({"preserve_360"} if direct else set()):
        return False
    fovs = summary["output_fov_range"]
    return (_reframe_camera_id(summary["camera_id"]) and type(summary["camera_name"]) is str
            and 1 <= len(summary["camera_name"]) <= 64
            and _reframe_side(summary["width"]) and _reframe_side(summary["height"])
            and summary["fit"] in _REFRAME_FITS and _reframe_pose(summary["first_pose"])
            and type(fovs) is list and len(fovs) == 2
            and all(type(value) in (int, float) and math.isfinite(value) and value > 0 for value in fovs)
            and (summary["source"] is None and summary["softness"] is None if direct
                 else _reframe_source(summary["source"], summary["softness"])))


def _valid_reframe_cameras(rows: Any) -> bool:
    """Ordered saved cameras from shader_get_asset_state: at most 16, unique ids."""
    if type(rows) is not list or not 1 <= len(rows) <= 16:
        return False
    seen = set()
    for row in rows:
        if (type(row) is not dict or set(row) != _REFRAME_CAMERA | {"id"} or not _reframe_camera_id(row["id"])
                or row["id"] in seen or type(row["name"]) is not str or not 1 <= len(row["name"]) <= 64
                or not _reframe_pose({key: row[key] for key in _REFRAME_CAMERA - {"name"}})):
            return False
        seen.add(row["id"])
    return True


def _valid_reframe_job_output(output: Any, *, raster: bool) -> bool:
    """A still job's frozen block plus its native encoding/file evidence."""
    if type(output) is not dict:
        return False
    block = {key: value for key, value in output.items() if key not in {"encoding", "file"}}
    if not raster and {"encoding", "file"} & output.keys():
        return False
    encoding = output.get("encoding", "png")
    return (_valid_reframe_block(block) and encoding in {"png", "jpg"}
            and ("file" not in output or _safe_output_leaf(output["file"],
                 {".png"} if encoding == "png" else {".jpg", ".jpeg"})))

def _valid_raster_still_output(output: Mapping[str, Any]) -> bool:
    if 'supersampling' in output:
        if not _valid_shader_scale(output['supersampling']):
            return False
        output = {key: value for key, value in output.items() if key != 'supersampling'}
    if "raster_policy" in output:
        if not _valid_raster_policy(output["raster_policy"], str(output.get("encoding", "")).upper()):
            return False
        output = {key: value for key, value in output.items() if key != "raster_policy"}
    if (not {"projection", "encoding", "output_path"} <= set(output)
            or output["encoding"] not in {"png", "jpg"}):
        return False
    if not _safe_task_output_path(output["output_path"],
                                  {".png"} if output["encoding"] == "png" else {".jpg", ".jpeg"}):
        return False
    if output["projection"] == "reframe":
        return _valid_reframe_intent(output, {"encoding", "output_path"})
    if output["projection"] == "equirectangular":
        return (set(output) == {"projection", "encoding", "output_path", "width", "height"}
                and type(output["width"]) is int and output["width"] >= 2
                and type(output["height"]) is int and output["height"] >= 1 and output["height"] * 2 == output["width"])
    return (output["projection"] in {"fulldome", "fulldome_angular"}
            and set(output) <= {"projection", "encoding", "output_path", "diameter",
                                "fov_deg", "pan", "tilt", "roll", "preserve_360", "preserve_360_profile"}
            and type(output.get("diameter")) is int
            and output["diameter"] >= 2
            and _native_pose(output) and _valid_preservation(output))


def _valid_linear_exr_output(output: Mapping[str, Any]) -> bool:
    if 'supersampling' in output:
        if not _valid_shader_scale(output['supersampling']):
            return False
        output = {key: value for key, value in output.items() if key != 'supersampling'}
    if output.get("projection") == "reframe":
        return (_valid_reframe_intent(output, {"output_path"})
                and _safe_task_output_path(output.get("output_path"), {".exr"}))
    if (not {"width", "height"} <= set(output)
            or set(output) - {"width", "height", "projection", "fov_deg", "pan", "tilt", "roll", "output_path", "preserve_360", "preserve_360_profile"}
            or type(output["width"]) is not int or type(output["height"]) is not int):
        return False
    projection = output.get("projection", "equirectangular")
    if projection == "equirectangular":
        # Size admission belongs to the APP. This check keeps the equirect shape.
        return (output["width"] >= 2
                and output["height"] >= 1
                and output["width"] == output["height"] * 2
                and not {"fov_deg", "pan", "tilt", "roll", "preserve_360", "preserve_360_profile"} & set(output))
    return (projection in {"fulldome", "fulldome_angular"}
            and output["width"] == output["height"]
            and output["width"] >= 2
            and _safe_task_output_path(output.get("output_path"), {".exr"})
            and _native_pose(output) and _valid_preservation(output))


def _valid_dome_job_output(output: Any, *, raster: bool) -> bool:
    if type(output) is dict and 'supersampling' in output:
        if not _valid_shader_scale(output['supersampling']):
            return False
        output = {key: value for key, value in output.items() if key != 'supersampling'}
    if type(output) is dict and {"raster_policy", "raster_execution"} & output.keys():
        if not _valid_raster_evidence(output, str(output.get("encoding", "png")).upper()):
            return False
        output = {key: value for key, value in output.items() if key not in {"raster_policy", "raster_execution"}}
    if type(output) is dict and output.get("profile") in _REFRAME_PROFILES:
        return _valid_reframe_job_output(output, raster=raster)
    if type(output) is not dict or output.get("projection") not in {
            "equirectangular", "fulldome", "fulldome_angular"}:
        return False
    if raster:
        if output.get("encoding", "png") not in {"png", "jpg"}:
            return False
        if output["projection"] == "equirectangular":
            if (not {"width", "height"} <= set(output)
                    or set(output) - {"projection", "encoding", "width", "height", "file"}
                    or type(output["width"]) is not int or output["width"] < 2
                    or type(output["height"]) is not int or output["height"] * 2 != output["width"]):
                return False
        elif (type(output.get("diameter")) is not int
                or output["diameter"] < 2
                or set(output) - {"projection", "encoding", "diameter", "fov_deg", "pan", "tilt", "roll", "file", "preserve_360", "preserve_360_profile"}):
            return False
    else:
        if (output["projection"] == "equirectangular" or type(output.get("diameter")) is not int
                or output["diameter"] < 2
                or "fov_deg" not in output
                or set(output) - {"projection", "diameter", "fov_deg", "pan", "tilt", "roll", "file", "preserve_360", "preserve_360_profile"}):
            return False
    if not _native_pose(output) or not _valid_preservation(output):
        return False
    if "file" not in output:
        return True
    file = output["file"]
    if raster:
        suffixes = {".png"} if output.get("encoding", "png") == "png" else {".jpg", ".jpeg"}
        return _safe_output_leaf(file, suffixes)
    return (type(file) is str and (re.fullmatch(r"domes/[A-Za-z0-9_-]{1,64}\.png", file) is not None
            or _safe_output_leaf(file, {".png"})))


def _valid_preview_sample(sample: Any) -> bool:
    if type(sample) is not dict or set(sample) != {"start_time", "end_time", "frame_rate", "frame_count", "index"}:
        return False
    try:
        points = []
        for key in ("start_time", "end_time"):
            value = sample[key]
            if (type(value) is not dict or set(value) != {"num", "den"}
                    or type(value["num"]) is not str or re.fullmatch(r"0|[1-9][0-9]{0,31}", value["num"]) is None
                    or type(value["den"]) is not str or re.fullmatch(r"[1-9][0-9]{0,31}", value["den"]) is None):
                return False
            point = Fraction(int(value["num"]), int(value["den"]))
            if point.denominator != int(value["den"]):
                return False
            points.append(point)
        rate = sample["frame_rate"]
        if (type(rate) is not dict or set(rate) != {"num", "den"}
                or any(type(rate[key]) is not int or not 1 <= rate[key] <= 1_000_000 for key in rate)):
            return False
        fps = Fraction(rate["num"], rate["den"])
        count = (points[1] - points[0]) * fps
        expected = -(-count.numerator // count.denominator)
        return (fps.denominator == rate["den"] and fps >= 1 and 0 <= points[0] < points[1] <= 86400
                and type(sample["frame_count"]) is int and sample["frame_count"] == expected
                and expected >= 1 and type(sample["index"]) is int and 0 <= sample["index"] < expected)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return False


def _valid_preview_selection(args: Mapping[str, Any]) -> bool:
    mode, width, height = (args.get(key) for key in ("mode", "width", "height"))
    output, sample = args.get("output"), args.get("sequence_sample")
    if type(output) is dict and "raster_policy" in output:
        if not _valid_raster_policy(output["raster_policy"], None):
            return False
        output = {key: value for key, value in output.items() if key != "raster_policy"}
    if (type(mode) is not str or mode not in {"still", "sequence"} or type(width) is not int or type(height) is not int
            or width < 2 or height < 1 or type(output) is not dict
            or (mode == "sequence") != (sample is not None)
            or sample is not None and not _valid_preview_sample(sample)):
        return False
    scale = output.get("supersampling", 1)
    if not _valid_shader_scale(scale):
        return False
    projection = output.get("projection")
    if projection == "reframe":
        return (_valid_reframe_intent(output, {"supersampling"})
                and width == output["width"] and height == output["height"])
    fields = {"projection", "pan", "tilt", "roll", "supersampling"}
    if projection == "equirectangular":
        return (fields - {"supersampling"} <= output.keys() and not set(output) - fields
                and all(type(output[key]) in (int, float) and output[key] == 0 for key in ("pan", "tilt", "roll"))
                and width == height * 2)
    required = fields - {"supersampling"}
    fields |= {"diameter", "fov_deg", "preserve_360", "preserve_360_profile"}
    return (type(projection) is str and projection in {"fulldome", "fulldome_angular"}
            and required | {"diameter", "fov_deg"} <= output.keys() and not set(output) - fields
            and width == height == output.get("diameter") and type(output["diameter"]) is int
            and width >= 2 and _native_pose(output) and _valid_preservation(output))


def _valid_render_timing(value: Any) -> bool:
    return (type(value) is dict and set(value) == {
        "profile", "startup_ms", "frame_work_ms", "history_replay_ms", "history_frame_count"}
        and value["profile"] == "shader-render-timing/1"
        and all(type(value[key]) is int and 0 <= value[key] <= 3_600_000
                for key in ("startup_ms", "frame_work_ms", "history_replay_ms"))
        and type(value["history_frame_count"]) is int and 0 <= value["history_frame_count"] < 2 ** 31
        and (value["history_frame_count"] != 0 or value["history_replay_ms"] == 0))


def _valid_render_estimate(value: Any) -> bool:
    """Validate bounded native evidence; the proxy never estimates GPU cost.

    Counts need a safe representation only: Shader has no agent-level total-frame
    policy, so a 10,000-frame or larger sequence keeps its native estimate.
    """
    return (type(value) is dict and set(value) == {
        "profile", "basis", "approximate", "frame_count", "remaining_frames",
        "total_ms", "remaining_ms", "sample_count", "includes_output"}
        and value["profile"] == "shader-render-estimate/1"
        and value["basis"] in ("preview", "saved_frames") and value["approximate"] is True
        and type(value["frame_count"]) is int and 1 <= value["frame_count"] <= 2**53 - 1
        and type(value["remaining_frames"]) is int and 0 <= value["remaining_frames"] <= value["frame_count"]
        and all(type(value[key]) is int and 0 <= value[key] <= 36_003_600_000
                for key in ("total_ms", "remaining_ms"))
        and value["remaining_ms"] <= value["total_ms"]
        and type(value["sample_count"]) is int and 0 <= value["sample_count"] <= 2**53 - 1
        and type(value["includes_output"]) is bool)


def _valid_display_processing(value: Any, *, width=None, height=None) -> bool:
    """Optional WebGL work evidence, separate from the native raster execution profile."""
    fields = {'profile', 'actual', 'kernel_sha256', 'reason', 'cpu_repair_rows',
              'float_readback_bytes', 'display_readback_bytes', 'packed_rgb_bytes',
              'owned_gpu_bytes', 'owned_host_calculated_bytes', 'frame_index'}
    if (type(value) is not dict or set(value) != fields
            or value['profile'] != 'shader-webgl-display-processing/1'
            or value['actual'] not in ('cpu', 'gpu', 'gpu_cpu_repair')
            or any(type(value[k]) is not int or not 0 <= value[k] < 2**53
                   for k in fields - {'profile', 'actual', 'kernel_sha256', 'reason'})):
        return False
    if type(width) is int and type(height) is int:
        if value['packed_rgb_bytes'] != width * height * 3 or value['cpu_repair_rows'] > height:
            return False
    if value['actual'] == 'cpu':
        return (value['kernel_sha256'] is None and value['cpu_repair_rows'] == 0
                and value['display_readback_bytes'] == 0
                and value['reason'] in ('forced_cpu', 'postpass_unissued', 'gpu_residency', 'gpu_initialization'))
    repaired = value['actual'] == 'gpu_cpu_repair'
    return (type(value['kernel_sha256']) is str and re.fullmatch(r'[0-9a-f]{64}', value['kernel_sha256']) is not None
            and repaired == (value['cpu_repair_rows'] > 0) and repaired == (value['float_readback_bytes'] > 0)
            and value['reason'] == ('exceptional_source' if repaired else None)
            and (not (type(width) is int and type(height) is int)
                 or value['display_readback_bytes'] == width * height * 4))


def _valid_preview_receipt(result: dict) -> bool:
    common = {"request_id", "state", "status", "progress", "error"}
    if "reframe" in result:
        if not _valid_reframe_block(result["reframe"], ss=True):
            return False
        common.add("reframe")
    if 'display_processing' in result:
        if not _valid_display_processing(result['display_processing'], width=result.get('width'), height=result.get('height')):
            return False
        common.add('display_processing')
    if (not _valid_raster_evidence(result, None) or result.get("status") == "completed"
            and "raster_policy" in result and result["raster_execution"] is None):
        return False
    common |= {"raster_policy", "raster_execution"} & result.keys()
    if not common <= result.keys() or result["status"] not in {
            "pending", "preparing", "cancel_pending", "running", "completed", "failed", "cancelled", "released", "refused", "unknown"}:
        return False
    error, progress = result["error"], result["progress"]
    if error is not None and (type(error) is not str or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", error) is None):
        return False
    if progress is not None and (type(progress) is not dict or not {"phase", "index"} <= progress.keys()
            or set(progress) - {"phase", "index", "frac"} or progress["phase"] not in {"compiling", "replaying", "rendering"}
            or type(progress["index"]) is not int or not 0 <= progress["index"] < 1_000_000
            or "frac" in progress and (type(progress["frac"]) not in (int, float)
                or not math.isfinite(progress["frac"]) or not 0 <= progress["frac"] <= 1)):
        return False
    if result["state"] in {"pending", "unavailable"}:
        return set(result) == common
    fields = {"width", "height", "stride", "size", "sha256", "format", "profile", "mode", "supersampling",
              "physical_width", "physical_height", "index", "time", "frame_rate", "sample", "output",
              "document_hash", "source_hash", "resource_manifest_hash"}
    optional = {"timing", "estimate"}
    if (result["state"] != "ready" or set(result) - optional != common | fields
            or result["status"] != "completed"):
        return False
    timing, estimate = result.get("timing"), result.get("estimate")
    if timing is not None and not _valid_render_timing(timing):
        return False
    if estimate is not None:
        if (not _valid_render_estimate(estimate) or not _valid_render_timing(timing)
                or estimate["basis"] != "preview" or estimate["includes_output"]
                or estimate["sample_count"] != 1 or timing["frame_work_ms"] <= 0
                or result.get("mode") != "sequence" or type(result.get("sample")) is not dict
                or estimate["frame_count"] != result["sample"].get("frame_count")
                or estimate["remaining_frames"] != estimate["frame_count"]
                or estimate["remaining_ms"] != estimate["total_ms"]
                or estimate["total_ms"] != timing["startup_ms"] + estimate["frame_count"] * timing["frame_work_ms"]):
            return False
    if (type(result["output"]) is not dict or not _valid_preview_selection({
            **{key: result[key] for key in ("mode", "width", "height")}, "sequence_sample": result["sample"],
            "output": {**result["output"], "supersampling": result["supersampling"]}})
            or any(type(result[key]) is not int for key in ("stride", "size", "index", "physical_width", "physical_height"))
            or result["stride"] != result["width"] * 3 or result["size"] != result["stride"] * result["height"]
            or not 0 <= result["index"] < 1_000_000
            or result["format"] != "rgb8-srgb-top-origin" or result["profile"] != "shader-export-preview/2"
            or any(type(result[key]) is not str or _WORKSPACE_DIGEST.fullmatch(result[key]) is None
                   for key in ("sha256", "document_hash", "source_hash"))
            or result["resource_manifest_hash"] is not None and (type(result["resource_manifest_hash"]) is not str
                or _WORKSPACE_DIGEST.fullmatch(result["resource_manifest_hash"]) is None)):
        return False
    rate = result["frame_rate"]
    if (type(rate) is not dict or set(rate) != {"num", "den"}
            or any(type(rate[key]) is not int or not 1 <= rate[key] <= 1_000_000 for key in rate)
            or type(result["time"]) is not str or re.fullmatch(r"[0-9]{1,64}/[1-9][0-9]{0,63}", result["time"]) is None):
        return False
    physical_height = math.ceil(result["height"] * result["supersampling"])
    if result["output"]["projection"] == "reframe":
        # Reframe is rectangular: ceil(W*s) x ceil(H*s), never the 2:1 or square recipe.
        if (result["physical_height"] != physical_height
                or result["physical_width"] != math.ceil(result["width"] * result["supersampling"])):
            return False
    elif (result["physical_height"] != physical_height or result["physical_width"] !=
            (physical_height * 2 if result["output"]["projection"] == "equirectangular" else physical_height)):
        return False
    if timing is not None and timing["history_frame_count"] > result["index"]:
        return False
    if result["mode"] == "sequence":
        sample = result["sample"]
        expected_time = Fraction(int(sample["start_time"]["num"]), int(sample["start_time"]["den"])) + Fraction(
            sample["index"] * rate["den"], rate["num"])
        if result["index"] != sample["index"] or rate != sample["frame_rate"] or Fraction(result["time"]) != expected_time:
            return False
    return True


def _bounded_job_route(job: Mapping[str, Any]) -> bool:
    """Optional admitted-route projection. A path or source inside it is not a receipt."""
    if "render_route" in job and not _checked_render_route(job.get("render_route")):
        return False
    state = job.get("producer_state")
    if "producer_state" in job and (type(state) is not str or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", state) is None):
        return False
    cursor = job.get("published_cursor")
    if "published_cursor" in job and (type(cursor) is not int or cursor < 0):
        return False
    return True


_SHADER_DIAGNOSTICS_HEADERS = {"X-Hextile-Shader-Diagnostics": "1"}
# Public text comes from the client vocabulary. The host supplies only checked evidence.
_SHADER_ROUTE_REASONS = frozenset({
    "band", "browser_host", "combination_unqualified", "desktop_only", "display", "display_host",
    "display_preserve360_unmapped", "gpu", "history", "history_direct_dome_unsupported",
    "implementation_identity_mismatch", "mapped", "max_texture_size", "no_capable_client", "presentation",
    "raw_float_sequence_unsupported", "raw_host", "route_unqualified",
    "route_unsupported_for_profile", "runtime_evidence_missing", "runtime_identity_mismatch",
    "source", "temporal_passes_unsupported", "tile", "unsupported_runtime",
})
_SHADER_DIAGNOSTIC_PHASES = {"preflight", "preparing", "checking", "starting", "compiling", "replaying",
           "rendering", "verifying", "publishing", "unknown"}
_SHADER_SOURCE_POLICY_RULES = frozenset({
    "atomic", "buffer", "call_nesting", "directive", "discard", "function_count",
    "generated_interface", "host_declaration", "image", "layout", "loop_nesting",
    "loop_trip_count", "main", "non_fragment_stage", "recursion", "reserved_identifier",
    "sampler", "source_encoding", "source_size", "string_literal", "syntax",
    "temporal_entry", "unbounded_loop", "unknown_call", "unsupported_overload",
})
_SHADER_FAILURE_GUIDANCE = {
    "source_policy": ("edit_source", "The native source policy refused this Shader.",
                    "Open the reported source location, correct the shader, then preflight the saved revision."),
    "gl_compile_failed": ("edit_source", "The native Shader program did not compile.",
                          "Open the saved Shader and check its source before exporting again."),
    "compile_failed": ("edit_source", "The native Shader did not compile.",
                       "Open the saved Shader and check its source before exporting again."),
    "storage_no_space": ("check_destination", "The destination device ran out of space.",
                         "Free up space at the selected destination, then recheck this export."),
    "storage_permission_denied": ("check_destination", "The destination or work folder could not be written.",
                                  "Check the selected destination and its write permissions."),
    "storage_unavailable": ("check_destination", "The native output storage became unavailable.",
                            "Check that the selected folder is still available and writable."),
    "publication_conflict": ("check_destination", "The output conflicts with an existing file or publication receipt.",
                             "Inspect the destination and preserve existing output before choosing how to proceed."),
    "worker_missing": ("check_worker", "The native Shader worker is unavailable.",
                       "Check the 360 Hextile installation for the Shader worker."),
    "codec_unavailable": ("check_worker", "The OpenEXR codec is unavailable.",
                          "Check the 360 Hextile installation for the OpenEXR codec."),
    "gpu_busy": ("check_worker", "The GPU is busy with another job.",
                 "Wait for the current GPU job to finish before checking the export again."),
    "stop_requested": ("stop_polling", "This export attempt stopped.", "Stop polling this attempt."),
    "ownership_lost": ("inspect_output", "This attempt no longer has a live render owner.",
                        "Inspect the existing output before deciding whether to continue."),
    "output_owner_changed": ("refresh_context", "The mounted Shader owner changed.",
                              "Refresh live context and match the requested Shader before trying again."),
    "video_encode_failed": ("retry_encode", "Frames complete · MP4 not created",
                            "Retry encode with control_shader_sequence (action retry_encode); the frames are kept."),
    "unknown_failure": ("check_diagnostic_log", "The Shader export failed without a confirmed cause.",
                        "Find the diagnostic ID in the local backend log."),
}
_SHADER_FAILURE_MESSAGE = {
    "deadline_exceeded": "The Shader worker exceeded its deadline.",
    "draw_failed": "The Shader worker could not draw the output.",
    "frame_deadline_exceeded": "The Shader worker exceeded the deadline for a frame.",
    "gl_allocation_failed": "The Shader worker could not allocate GPU resources.",
    "gl_context_unavailable": "The Shader worker could not open a graphics context.",
    "hash_quarantined": "The Shader worker blocked this source after a previous worker failure.",
    "invalid_sequence": "The Shader worker refused the sequence inputs.",
    "license_required": "The selected Shader export requires a valid license.",
    "progress_stalled": "The Shader worker stopped reporting progress.",
    "resource_limit": "The Shader worker reached a resource limit.",
    "sequence_publish_failed": "The Shader worker could not publish the sequence output.",
    "shader_source_format_retired": "The saved Shader source format is no longer supported.",
    "shader_source_unavailable": "The saved Shader source could not be read.",
    "worker_crash": "The Shader worker exited unexpectedly.",
    "worker_failed": "The Shader worker reported a failure.",
    "worker_protocol_error": "The Shader worker returned an invalid response.",
}

# Owner-neutral sequence guidance (design §8): the shared T1.1 encode core and the
# sequence lifecycle. Every owner's sequence guidance map includes this one.
_CORE_SEQUENCE_REFUSAL_GUIDANCE = {
    "video_unavailable": ("MP4 video output is unavailable on this install.",
                          "Install or configure FFmpeg, or render frames without video, then preflight again."),
    "video_size_unsupported": ("No installed encoder can write this frame size as video.",
                               "Choose a smaller frame size or render PNG/JPG frames without video."),
    "video_depth_unsupported": ("10-bit video needs HEVC.",
                                "Select 8-bit depth or HEVC, then preflight again."),
    "video_encoder_unavailable": ("The requested video encoder is unavailable.",
                                  "Choose encoder auto or cpu (or another codec), then preflight again."),
    "video_params_invalid": ("The video settings are invalid.",
                             "Fix the reported video field and preflight again."),
    "video_loop_inexact": ("Loops need an exact loop length.",
                           "Set the render length to one of loop_fit, or use loops 1."),
    "video_publish_in_progress": ("The MP4 is being published and cannot be cancelled.",
                                  "Wait for the publish to finish, then read get_shader_sequence again."),
    "sequence_frames_removed": ("The frames were removed after the MP4 was verified.",
                                "Use the MP4, or render the frames again to export them."),
}

# Code-only native sequence refusals (Audio readiness, frozen Audio, soundtrack companions; T8g.2).
# Consulted only for refusal text; render-diagnostic causes stay closed to the native set above.
_SHADER_SEQUENCE_REFUSAL_GUIDANCE = {
    **_CORE_SEQUENCE_REFUSAL_GUIDANCE,
    "provider_unavailable": ("Audio is unavailable, so its curves cannot be frozen.",
                             "Check the Audio provider, then preflight the sequence again."),
    "audio_curve_not_ready": ("An Audio curve is not ready; the render was not admitted.",
                              "Read audio_get_preparation, then preflight again when every curve is ready. After the app "
                              "was restarted, first send audio_prepare_signal for each signal shader_get_audio calls "
                              "unavailable, under its own id."),
    "audio_identity": ("This Shader's Audio sources no longer match its tracks.",
                       "Save the Shader again, then preflight the sequence."),
    "audio_frozen_invalid": ("The Audio curves could not be frozen for this render.",
                             "Prepare the Audio sources again, then preflight the sequence."),
    "audio_accumulation_unsupported": ("A Shader that builds frames from earlier frames cannot replay Audio.",
                                       "Remove the sampled input or choose a Shader without frame history."),
    "audio_sample_unavailable": ("The acknowledged sample's frozen Audio is unavailable.",
                                 "Capture the sample again, then preflight the sequence."),
    "audio_sample_stale": ("The acknowledged sample's Audio identity changed.",
                           "Capture a new sample, then preflight the sequence."),
    "frozen_missing": ("This job's frozen Audio is missing.",
                       "Saved frames are unaffected; use start_over to render with the current Audio."),
    "frozen_corrupt": ("This job's frozen Audio is damaged.",
                       "Saved frames are unaffected; use start_over to render with the current Audio."),
    "frozen_identity": ("The frozen Audio no longer matches this render.",
                        "Read get_shader_sequence again; use start_over if it persists."),
    "frozen_unavailable": ("The frozen Audio cannot be read right now.",
                           "Check the Audio installation, then try again."),
    "frozen_mismatch": ("The Audio changed while it was being frozen.",
                        "Preflight and render the sequence again."),
    "companion_collision": ("Soundtrack files with these names exist and were not made by this render.",
                            "Move or rename them, or choose another folder."),
    "companion_conflict": ("A soundtrack file differs from this render's frozen Audio.",
                           "Move or rename it, then retry_companions."),
    "companion_root_changed": ("The export folder changed since the frames were saved.",
                               "Restore the original folder, then retry_companions."),
    "companion_destination_unavailable": ("The soundtrack destination is unavailable.",
                                          "Check the folder and drive, then retry_companions."),
    "companion_retry_stale": ("The soundtrack state changed.",
                              "Read get_shader_sequence again before retrying the soundtrack files."),
    "companion_frames_incomplete": ("Not every frame is published yet.",
                                    "Finish the frames before retrying the soundtrack files."),
    "companion_not_required": ("This render has no soundtrack files.",
                               "No soundtrack retry is needed."),
    "companion_cancelled": ("Writing the soundtrack files was cancelled.",
                            "Read get_shader_sequence, then retry_companions."),
    "companion_staging_cleanup": ("A temporary soundtrack file could not be removed.",
                                  "Check the folder, then retry_companions."),
    "companion_receipt_mismatch": ("The soundtrack record belongs to another render.",
                                   "Read get_shader_sequence again; frames are unaffected."),
    "companion_status_unavailable": ("The soundtrack record could not be read.",
                                     "Read get_shader_sequence again; frames are unaffected."),
    "shader_sequence_busy": ("This sequence is busy.",
                             "Wait for the current operation to finish, then read get_shader_sequence again."),
    "frozen_conflict": ("This job already froze different Audio.",
                        "Read get_shader_sequence again; use start_over to render with the current Audio."),
    "shader_sequence_recipe_corrupt": ("This job's saved render recipe is damaged.",
                                       "Saved frames are unaffected; use start_over to render again."),
    "video_intermediate_unsupported": ("MP4 output needs JPG or PNG intermediate frames.",
                                       "Choose JPG or PNG frames, then preflight again."),
    "video_route_unsupported": ("This render route cannot write MP4.",
                                "Choose the native route or a WebGL display/browser route with JPG or PNG frames."),
    "soundtrack_incomplete": ("The soundtrack files are not ready.",
                              "run retry_companions, then retry_encode."),
    "soundtrack_digest_mismatch": ("The soundtrack files do not match this render.",
                                   "run retry_companions, then retry_encode."),
    "soundtrack_sync_mismatch": ("The soundtrack timing does not match the rendered frames.",
                                 "run retry_companions, then retry_encode; if it persists, render the sequence again."),
}


def _shader_output_status_action(args: Mapping[str, Any]) -> dict:
    return {"tool": "shader_get_output_job", "arguments": {key: args[key] for key in
            ("request_id", "profile", "shader", "project_context_witness")}}


def _transfer_status_action(args: Mapping[str, Any]) -> dict:
    """The call that reads an export or import again. With cancel true it stops it."""
    owner = {"scope": "output", "shader": args["shader"]} if "shader" in args else {"scope": "creation"}
    return {"tool": "shader_get_operation", "arguments": {
        "request_id": args["request_id"], "project_context_witness": args["project_context_witness"], **owner}}


def _valid_transfer_facts(result: Mapping[str, Any]) -> bool:
    """The progress and the error of an export or import, when it has them."""
    progress, error = result.get("progress"), result.get("error")
    return (("progress" not in result or type(progress) is dict and set(progress) == {"step", "done", "total"}
             and progress["step"] in ("proxy", "file")
             and all(type(progress[key]) is int and progress[key] >= 0 for key in ("done", "total")))
            and ("error" not in result or type(error) is dict
                 and set(error) <= {"code", "message", "next_step", "choices"}
                 and all(type(error[key]) is str and error[key].strip() for key in set(error) - {"choices"})
                 and _valid_clip_choices(error.get("choices", []))))


def _valid_clip_choices(value: Any) -> bool:
    """The clip choices that can be made instead, each with the size of its file: null when that is not known yet."""
    return type(value) is list and all(
        type(row) is dict and set(row) == {"id", "bytes"} and row["id"] in _CLIP_CHOICES and _size_or_none(row["bytes"])
        for row in value)


def _size_or_none(value: Any) -> bool:
    return value is None or type(value) is int and value >= 0


def _checked_export_sizes(result: Any) -> dict:
    """What sizes_only answers: the file as it would be, and one row for each clip choice when a clip is only linked."""
    facts = {"can", "bytes", "problems"}

    def valid(row: Any, keys: set[str]) -> bool:
        return (type(row) is dict and set(row) == facts | keys and type(row["can"]) is bool
                and _size_or_none(row["bytes"]) and type(row["problems"]) is list
                and all(type(problem) is dict and set(problem) == {"input", "name", "reason"}
                        and all(type(text) is str for text in problem.values()) for problem in row["problems"]))
    if (not valid(result, {"choices", "suggested"}) or type(result["choices"]) is not list
            or not all(valid(row, {"id"}) and row["id"] in _CLIP_CHOICES for row in result["choices"])
            or result["suggested"] is not None and result["suggested"] not in _CLIP_CHOICES
            or not _small_json(result, 65536)):
        raise HextileClientError("Invalid Shader export sizes", kind="other")
    return result


def _checked_export_status(args: Mapping[str, Any], result: Any) -> dict:
    """An export as the app reports it: running, or how it ended."""
    expected = {"schema", "request_id", "operation", "state", "shader", "project_context_witness", "scope"}
    if (type(result) is not dict or not expected <= set(result)
            or set(result) - expected - {"receipt", "error", "progress", "output_path", "destination_project"}
            or result["schema"] != 1 or result["request_id"] != args["request_id"]
            or result["scope"] != "output" or result["shader"] != args["shader"]
            or result["project_context_witness"] != args["project_context_witness"]
            or result["operation"] not in ("shader_export_bundle", "shader_export_to_project")
            or result["state"] not in ("running", "saved", "refused", "cancelled", "interrupted")
            or (result["state"] == "saved") != ("receipt" in result)
            or not _small_json(result, 65536) or not _valid_transfer_facts(result)):
        raise HextileClientError("Invalid Shader output status", kind="other")
    if "receipt" in result:
        _shader_output_receipt("bundle" if result["operation"] == "shader_export_bundle" else "project",
                               args, result["receipt"])
    return result


def _shader_uncertain_output(operation: str, args: Mapping[str, Any]) -> dict:
    receipt = {"request_id": args["request_id"]}
    if operation in {"bundle", "project"}:
        receipt["next_action"] = _transfer_status_action(args)
    if operation in {"still", "stop_job"}:
        receipt["next_action"] = _shader_output_status_action(args)
    return receipt


def _shader_render_diagnostic(value: Any, *, sequence_id: str | None = None,
                              still_args: Mapping[str, Any] | None = None) -> dict | None:
    if type(value) is not dict:
        return None
    required = {"cause", "phase", "terminal", "output", "message", "next_action"}
    if not required <= value.keys() or value.keys() - required - {"id", "attempt_id", "source"}:
        return None
    cause, phase = value["cause"], value["phase"]
    if (type(cause) is not str or cause not in _SHADER_FAILURE_GUIDANCE
            and cause not in _SHADER_FAILURE_MESSAGE and cause not in {"active", "pending", "complete"}
            or type(phase) is not str or phase not in _SHADER_DIAGNOSTIC_PHASES
            or type(value["terminal"]) is not bool
            or value["terminal"] == (cause in {"active", "pending"})):
        return None
    output = value["output"]
    if (type(output) is not dict or not {"published", "verified", "basis"} <= output.keys()
            or output.keys() - {"rendered", "published", "verified", "basis"}
            or output["basis"] not in ("unknown", "last_reported", "publication_receipt", "not_started")
            or any(count is not None and (type(count) is not int or not 0 <= count <= 1_000_000)
                   for key, count in output.items() if key != "basis")):
        return None
    for key in ("id", "attempt_id"):
        if key in value and (type(value[key]) is not str or re.fullmatch(
                r"(?:attempt_)?[0-9a-f]{32}" if key == "attempt_id" else r"[0-9a-f]{32}", value[key]) is None):
            return None
    loc = value.get("source")
    if "source" in value:
        if (cause != "source_policy" or type(loc) is not dict
                or set(loc) not in ({"rule"}, {"rule", "member", "line", "column"})
                or type(loc["rule"]) is not str or loc["rule"] not in _SHADER_SOURCE_POLICY_RULES):
            return None
        if "member" in loc and (type(loc["member"]) is not str or len(loc["member"]) > 255
                or re.fullmatch(r"source\.glsl|modules/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.glsl", loc["member"]) is None
                or any(part in (".", "..") for part in loc["member"].split("/"))
                or any(type(loc[key]) is not int or not 1 <= loc[key] < 2**31 for key in ("line", "column"))):
            return None
    if cause in {"active", "pending"}:
        action, step = "poll_original", "Check this same export handle again."
        message = ("This export has a live owner." if cause == "active"
                   else "This export is awaiting a confirmed outcome.")
    elif cause == "complete":
        action = "show_output"
        if sequence_id and output.get("rendered") is not None and output["published"] is None:
            message = "The managed render is complete."
            step = "Preflight a folder export if you need a separate output folder."
        else:
            message, step = "This export finished.", "Open the recorded output."
    else:
        action, message, step = _SHADER_FAILURE_GUIDANCE.get(cause, _SHADER_FAILURE_GUIDANCE["unknown_failure"])
        message = _SHADER_FAILURE_MESSAGE.get(cause, message)
        if action == "check_diagnostic_log" and "id" not in value:
            action, step = "inspect_output", "Check the original output and local backend log."
        if cause == "source_policy" and loc and loc["rule"] == "unbounded_loop":
            message = "Native export requires a loop with a proven maximum iteration count."
    next_action = {"kind": action, "message": step}
    if action == "poll_original":
        if sequence_id is not None:
            next_action.update(tool="get_shader_sequence", arguments={"sequence_id": sequence_id})
        elif still_args is not None:
            next_action.update(_shader_output_status_action(still_args))
    elif action == "refresh_context":
        next_action.update(tool="get_live_context", arguments={"view": "shader"})
    return {**value, "message": message, "next_action": next_action}


def _shader_preflight_guidance(reply: Mapping[str, Any]) -> dict:
    result: dict[str, Any] = {}
    checks = reply.get("checks")
    if (type(checks) is dict and set(checks) == {"native_source_policy", "gpu_compile"}
            and checks["native_source_policy"] in ("passed", "not_applicable", "existing_attempt")
            and checks["gpu_compile"] == "not_run"):
        result["checks"] = checks
    discovery = reply.get("route_discovery")
    if (type(discovery) is not dict or set(discovery) != {"selected", "routes"}
            or type(discovery["selected"]) is not str or discovery["selected"] not in _RENDER_ROUTE_NAMES
            or type(discovery["routes"]) is not list or not 1 <= len(discovery["routes"]) <= len(_RENDER_ROUTE_NAMES)):
        return result
    rows = []
    for row in discovery["routes"]:
        if (type(row) is not dict or type(row.get("route")) is not str or row["route"] not in _RENDER_ROUTE_NAMES
                or type(row.get("available")) is not bool):
            continue
        if row["available"]:
            options = row.get("codec_options")
            if type(options) is not list or not 1 <= len(options) <= 16:
                continue
            clean = []
            for option in options:
                if (type(option) is not dict or set(option) - {"format", "jpeg_quality", "png_compress_level"}
                        or option.get("format") not in ("png", "jpg", "jpeg", "exr")):
                    continue
                quality = option.get("jpeg_quality")
                level = option.get("png_compress_level")
                valid_quality = quality is None or (
                    option["format"] == "jpg" and type(quality) is int and 1 <= quality <= 100
                    or option["format"] == "jpeg" and type(quality) in (int, float) and .5 <= quality <= 1)
                valid_level = level is None or (option["format"] == "png" and type(level) is int and 0 <= level <= 6)
                if valid_quality and valid_level:
                    clean.append(option)
            if clean:
                rows.append({"route": row["route"], "available": True, "codec_options": clean})
        elif type(row.get("reason")) is str and row["reason"] in _SHADER_ROUTE_REASONS:
            rows.append({"route": row["route"], "available": False, "reason": row["reason"]})
    if rows:
        result["route_discovery"] = {"selected": discovery["selected"], "routes": rows}
    return result


def _valid_sequence_schedule(value: Any) -> bool:
    """The resolved exact schedule of one scoped or explicit render request."""
    def pair(item: Any, strings: bool) -> bool:
        if type(item) is not dict or set(item) != {"num", "den"}:
            return False
        if strings:
            return (type(item["num"]) is str and re.fullmatch(r"(?:0|-?[1-9][0-9]{0,31})", item["num"]) is not None
                    and type(item["den"]) is str and re.fullmatch(r"[1-9][0-9]{0,31}", item["den"]) is not None)
        return (type(item["num"]) is int and item["num"] > 0
                and type(item["den"]) is int and item["den"] > 0)
    return (type(value) is dict
            and set(value) == {"start_time", "end_time", "frame_rate", "frame_count"}
            and pair(value["start_time"], True) and pair(value["end_time"], True)
            and pair(value["frame_rate"], False)
            and type(value["frame_count"]) is int and 1 <= value["frame_count"] <= 2**53 - 1)


def _shader_guided_refusal(detail: Mapping[str, Any]) -> dict | None:
    if "diagnostic" not in detail and "route_discovery" not in detail:
        return None
    diagnostic = _shader_render_diagnostic(detail.get("diagnostic"))
    result = _shader_preflight_guidance(detail)
    code = detail.get("code")
    if type(code) is not str or (code not in _SHADER_ROUTE_REASONS and code not in _SHADER_FAILURE_GUIDANCE
            and code not in _SHADER_FAILURE_MESSAGE and code not in {
                "dome_storage_unavailable", "export_failed", "import_failed", "still_failed",
                "import_stopped", "dome_stopped", "export_stopped",
            }):
        code = diagnostic["cause"] if diagnostic else "shader_refused"
    if diagnostic is not None:
        message, step = diagnostic["message"], diagnostic["next_action"]["message"]
        result["diagnostic"] = diagnostic
    elif "route_discovery" in result:
        message = "The requested render route is unavailable for this output on the current host."
        step = "Check the route reasons and codec options before selecting a qualified route and preflighting again."
    else:
        message, step = "Shader output was refused.", "Check the original output and local backend log."
    return {**result, "code": code, "message": message, "next_step": step}


_COMPANION_STATES = frozenset({"pending", "partial", "ready", "error"})
_COMPANION_FILE = re.compile(r"(?:soundtrack-[a-z]+_[0-9a-f]{24}\.wav|timing\.json)")
_COMPANION_KEYS = frozenset({"state", "error", "revision", "closure_sha256", "destination",
                             "files", "attempt_id", "frames_complete", "retry_allowed", "publishing"})
_COMPANION_RETRY_STEP = ('Pass sequence_id, action "retry_companions" and the companions status fields '
                         "closure_sha256, receipt_revision, attempt_id and destination.")


def _shader_companion_file(value: Any) -> dict[str, Any] | None:
    """One bounded soundtrack artifact row; exact frozen bytes identity, never a path."""
    if (type(value) is not dict or not {"name", "published"} <= set(value) <= {"name", "published", "sha256", "size"}
            or type(value["name"]) is not str or _COMPANION_FILE.fullmatch(value["name"]) is None
            or type(value["published"]) is not bool):
        return None
    out = {"name": value["name"], "published": value["published"]}
    if "sha256" in value:
        if type(value["sha256"]) is not str or re.fullmatch(r"[0-9a-f]{64}", value["sha256"]) is None:
            return None
        out["sha256"] = value["sha256"]
    if "size" in value:
        if type(value["size"]) is not int or not 1 <= value["size"] <= 2**53 - 1:
            return None
        out["size"] = value["size"]
    return out


def _shader_companion_status(value: Any) -> dict[str, Any] | None:
    """Recorded soundtrack delivery for one job: state, frozen identity and retry fields.

    The admitted destination is retained because a retry pins it; artifact rows stay relative
    names. Any unknown field, state or out-of-bound value drops the whole projection instead of
    exposing unvalidated native data.
    """
    if (type(value) is not dict
            or not _COMPANION_KEYS - {"publishing"} <= set(value) <= _COMPANION_KEYS
            or value["state"] not in _COMPANION_STATES
            or type(value["frames_complete"]) is not bool or type(value["retry_allowed"]) is not bool
            or "publishing" in value and type(value["publishing"]) is not bool):
        return None
    error, revision, closure = value["error"], value["revision"], value["closure_sha256"]
    destination, attempt, files = value["destination"], value["attempt_id"], value["files"]
    if (error is not None and (type(error) is not str or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", error) is None)
            or revision is not None and (type(revision) is not int or revision < 0)
            or closure is not None and (type(closure) is not str or re.fullmatch(r"[0-9a-f]{64}", closure) is None)
            or type(destination) is not str or not _absolute_task_path(destination)
            or len(destination) > 4096 or "\x00" in destination
            or attempt is not None and (type(attempt) is not str
                or re.fullmatch(r"attempt_[0-9a-f]{32}", attempt) is None)
            or type(files) is not list or len(files) > 260):
        return None
    rows = [_shader_companion_file(row) for row in files]
    if any(row is None for row in rows):
        return None
    return {"state": value["state"], "error": error, "revision": revision, "closure_sha256": closure,
            "destination": destination, "files": rows, "attempt_id": attempt,
            "frames_complete": value["frames_complete"], "retry_allowed": value["retry_allowed"],
            "publishing": value.get("publishing", False)}


def _valid_shared_size(receipt: Mapping[str, Any]) -> bool:
    """The size of the file, and the clip choice it was made with: null when no clip was only linked."""
    return (type(receipt["bytes"]) is int and receipt["bytes"] >= 0
            and (receipt["clips"] is None or receipt["clips"] in _CLIP_CHOICES))


def _shader_output_receipt(operation: str, args: Mapping[str, Any], result: Any,
                           *, mutation: bool = False) -> dict:
    """Close the native output boundary, retaining its actual task destination."""
    def invalid() -> HextileClientError:
        return HextileClientError("Invalid bounded Shader output receipt",
            kind="shader_output_outcome_unknown" if mutation else "other",
            receipt=_shader_uncertain_output(operation, args) if mutation else None)

    try:
        if type(result) is not dict or len(json.dumps(result, ensure_ascii=False,
                                                      allow_nan=False).encode("utf-8")) > 32768:
            raise invalid()
        if result.get("request_id") != args["request_id"]:
            raise invalid()
        keys = set(result)
        for field in ("output_path", "destination_project"):
            if field in result and not _absolute_task_path(result[field]):
                raise invalid()

        if operation in {"preview", "preflight", "sequence_input"}:
            if operation == "preflight":
                # Reframe preflight echoes the resolver's frozen block (pose, output_fov, source, softness).
                frozen = result.get("reframe")
                if "reframe" in result and not _valid_reframe_block(frozen):
                    raise invalid()
                keys -= {"checks", "route_discovery", "reframe"}
                result = ({key: result[key] for key in keys} | _shader_preflight_guidance(result)
                          | ({"reframe": frozen} if frozen is not None else {}))
            inputs_fields: dict[str, Any] = {}
            if operation in {"preview", "preflight"}:
                for field, check in (("inputs_updated", _valid_inputs_updated),
                                     ("inputs_failed", _valid_inputs_failed),
                                     ("inputs_from_proxy", _valid_inputs_from_proxy)):
                    if field in result:
                        if not check(result[field]):
                            raise invalid()
                        inputs_fields[field] = result[field]
                if "base" in result:
                    if not _valid_reply_base(result["base"]):
                        raise invalid()
                    inputs_fields["base"] = _normalized_reply_base(result["base"])
                keys -= set(inputs_fields)
            full = {"schema", "request_id", "operation", "state", "shader",
                    "project_context_witness"}
            if ((keys != {"request_id", "state"} and
                 (not full <= keys or keys - full - {"transition", "reason"}))
                    or result["state"] not in {"pending", "applied", "refused", "unknown", "expired"}):
                raise invalid()
            if inputs_fields:
                result = {**result, **inputs_fields}
            if "schema" in result and (result["schema"] != 1
                    or result["operation"] != "shader_capture_output"
                    or result["shader"] != args["shader"]
                    or result["project_context_witness"] != args["project_context_witness"]):
                raise invalid()
            if "reason" in result and (type(result["reason"]) is not str
                    or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", result["reason"]) is None):
                raise invalid()
            if "transition" in result:
                transition = result["transition"]
                base = {key: args["base"][key] for key in
                        ("working_revision", "document_hash", "source_hash")}
                if (type(transition) is not dict or not {"from_edit_sequence", "to_edit_sequence",
                        "from_base", "to_base"} <= set(transition)
                        or set(transition) - {"from_edit_sequence", "to_edit_sequence", "from_base",
                            "to_base", "from_doc_generation", "to_doc_generation"}
                        or any(type(transition[key]) is not int or transition[key] < 0
                               for key in ("from_edit_sequence", "to_edit_sequence"))
                        or any(type(transition[key]) is not dict
                               or any(transition[key].get(field) != value for field, value in base.items())
                               or set(transition[key]) - set(base) - {"manifest_hash"}
                               for key in ("from_base", "to_base"))
                        or any(type(transition[key]) is not str or len(transition[key]) > 128
                               for key in ("from_doc_generation", "to_doc_generation") if key in transition)):
                    raise invalid()
        elif operation == "get_preview":
            if not _valid_preview_receipt(result):
                raise invalid()
        elif operation == "release_preview":
            if not (keys == {"request_id", "released"} and result["released"] is True
                    or keys == {"request_id", "released", "status", "cleanup"}
                    and result["released"] is False and result["status"] == "cancel_pending" and result["cleanup"] == "pending"):
                raise invalid()
        elif operation in {"still", "get_job", "stop_job"}:
            offered = "diagnostic" in result
            diagnostic = _shader_render_diagnostic(result.get("diagnostic"), still_args=args)
            keys -= {"diagnostic"}
            result = {key: result[key] for key in keys}
            if diagnostic is not None:
                result["diagnostic"] = diagnostic
            if offered:
                result.pop("reason", None)
                keys.discard("reason")
                if "error" in result:
                    old_error = result["error"]
                    refusal = _shader_guided_refusal({
                        "code": old_error.get("code") if type(old_error) is dict else None,
                        "diagnostic": diagnostic,
                    })
                    result["error"] = {key: refusal[key] for key in ("code", "message", "next_step")}
            allowed = {"request_id", "profile", "job", "publication", "state", "output_name", "output_path", "reason",
                       "route", "producer_state", "published_cursor", "error", "companions"}
            if (not {"request_id", "profile", "job"} <= keys or keys - allowed
                    or "error" in result and (type(result["error"]) is not dict
                        or set(result["error"]) != {"code", "message", "next_step"}
                        or type(result["error"]["code"]) is not str
                        or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", result["error"]["code"]) is None
                        or type(result["error"]["message"]) is not str or not result["error"]["message"].strip()
                        or type(result["error"]["next_step"]) is not str or not result["error"]["next_step"].strip())
                    or operation == "still" and "state" not in result
                    or result["profile"] != args["profile"]
                    or result["profile"] not in _OUTPUT_PROFILES
                    or "state" in result and result["state"] not in {"recovered", "queued", "processing",
                         "completed", "publication_failed", "failed", "cancelled", "stop_requested",
                         "stopped", "Interrupted"}
                    or "publication" in result and result["publication"] not in {
                         "unknown", "complete", "failed", "queued", "processing", "completed",
                         "cancelled", "stop_requested", "stopped", "Interrupted"}
                    or "output_name" in result and type(result["output_name"]) is not str
                    or "route" in result and result["route"] not in _RENDER_ROUTE_NAMES
                    or "producer_state" in result and (type(result["producer_state"]) is not str
                        or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", result["producer_state"]) is None)
                    or "published_cursor" in result and (type(result["published_cursor"]) is not int
                        or result["published_cursor"] < 0)):
                raise invalid()
            if "companions" in result:
                companions = _shader_companion_status(result["companions"])
                if companions is None:
                    raise invalid()
                result["companions"] = companions
            job = result["job"]
            if operation in {"get_job", "still"} and job is None:
                if (result.get("state") != "failed" or result.get("publication") != "failed"
                        or "error" not in result or "output_path" not in result):
                    raise invalid()
                return result
            if type(job) is not dict:
                raise invalid()
            state = job.get("state")
            if state not in {"queued", "processing", "completed", "failed", "cancelled",
                             "stop_requested", "stopped", "Interrupted"}:
                raise invalid()
            profile = result["profile"]
            if profile == "png-master/1":
                if (set(job) != {"id", "shader_ref", "state", "progress", "output_identity"}
                        or job["shader_ref"] != args["shader"]
                        or job["output_identity"] is not None and (type(job["output_identity"]) is not dict
                            or set(job["output_identity"]) != {"render_id", "node_id"}
                            or type(job["output_identity"]["render_id"]) is not str
                            or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", job["output_identity"]["render_id"]) is None
                            or job["output_identity"]["node_id"] is not None
                            and (type(job["output_identity"]["node_id"]) is not str
                                 or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", job["output_identity"]["node_id"]) is None))):
                    raise invalid()
                job_id = job["id"]
            elif profile == "shader-linear-rgba-exr/1":
                if (set(job) - {"accepted_settings", "render_route", "producer_state", "published_cursor"}
                        != {"job_id", "state", "progress", "profile", "output"}
                        or not _bounded_job_route(job)
                        or job["profile"] != profile or job["output"] is not None
                        and not _safe_output_leaf(job["output"], {".exr"})):
                    raise invalid()
                if "accepted_settings" in job:
                    settings = job["accepted_settings"]
                    if (type(settings) is not dict or "output" not in settings or set(settings) - {"output", "supersampling"}
                            or ("supersampling" in settings and not _valid_shader_scale(settings["supersampling"]))
                            or type(settings["output"]) is not dict
                            or {"raster_policy", "raster_execution"} & settings["output"].keys()
                            or not (_valid_linear_exr_output(settings["output"])
                                    if settings["output"].get("projection") == "equirectangular"
                                    else _valid_reframe_block(settings["output"])
                                    if settings["output"].get("profile") in _REFRAME_PROFILES
                                    else _valid_dome_job_output(settings["output"], raster=False))):
                        raise invalid()
                job_id = job["job_id"]
            else:
                if (set(job) - {"render_route", "producer_state", "published_cursor", "display_processing"}
                        != {"job_id", "state", "progress", "idempotency_key", "output"}
                        or not _bounded_job_route(job)
                        or job["idempotency_key"] != args["request_id"]):
                    raise invalid()
                output = job["output"]
                if 'display_processing' in job:
                    size = output if isinstance(output, dict) else {}
                    diameter = size.get('diameter')
                    if not _valid_display_processing(job['display_processing'],
                            width=diameter or size.get('width'), height=diameter or size.get('height')):
                        raise invalid()
                if output is not None and not _valid_dome_job_output(output, raster=profile == "shader-raster-still/1"):
                    raise invalid()
                job_id = job["job_id"]
            if (type(job_id) is not str or re.fullmatch(r"[0-9a-f]{32}", job_id) is None
                    or type(job["progress"]) not in (int, float)
                    or not math.isfinite(job["progress"]) or not 0 <= job["progress"] <= 1):
                raise invalid()
            suffixes = ({".exr"} if profile == "shader-linear-rgba-exr/1" else
                        {".png"} if profile in {"png-master/1", "dome-png/1"} else
                        {".png"} if type(job.get("output")) is dict and job["output"].get("encoding") == "png"
                        else {".jpg", ".jpeg"} if type(job.get("output")) is dict and job["output"].get("encoding") == "jpg"
                        else {".png", ".jpg", ".jpeg"})
            if ("output_name" in result and not _safe_output_leaf(result["output_name"], suffixes)
                    or "output_path" in result and not _safe_task_output_path(result["output_path"], suffixes)):
                raise invalid()
        elif operation == "bundle":
            if (keys != {"request_id", "state", "stack", "output_name", "output_path", "resource_count",
                         "resource_bytes", "bytes", "clips"}
                    or result["stack"] != "v2" or not _valid_shared_size(result)
                    or result["state"] != "saved" or type(result["output_name"]) is not str
                    or re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]{1,240}\.hexshader', result["output_name"], re.I) is None
                    or type(result["resource_count"]) is not int or result["resource_count"] < 0
                    or type(result["resource_bytes"]) is not int or result["resource_bytes"] < 0):
                raise invalid()
        elif operation == "project":
            if (keys != {"request_id", "state", "shader_id", "target_name", "destination_project", "bytes", "clips",
                         "replaced"}
                    or result["state"] != "accepted" or not _valid_shared_size(result)
                    or type(result["replaced"]) is not bool
                    or type(result["shader_id"]) is not str
                    or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", result["shader_id"]) is None
                    or type(result["target_name"]) is not str or not 1 <= len(result["target_name"]) <= 256
                    or any(ch in result["target_name"] for ch in "/\\:\r\n\x00")):
                raise invalid()
        else:
            raise invalid()
        return result
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise invalid() from exc


def _creation_shader_ref(shader: Any) -> bool:
    return (type(shader) is dict and set(shader) == {"origin", "shaderId"}
            and shader["origin"] in {"user", "project"}
            and type(shader["shaderId"]) is str
            and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", shader["shaderId"]) is not None)


def _creation_digest(value: Any) -> bool:
    return type(value) is str and _WORKSPACE_DIGEST.fullmatch(value) is not None


def _valid_creation_receipt(receipt: Any, operation: str) -> bool:
    """Closed legacy receipt, or the v2 library receipt (stack, no source/manifest hash)."""
    if type(receipt) is not dict or not _creation_shader_ref(receipt.get("shader")):
        return False
    if "base" in receipt:
        if not _reply_base(receipt["base"]):
            return False
        receipt = {key: value for key, value in receipt.items() if key != "base"}
    if operation == "shader_duplicate_asset" and "folder_id" in receipt:
        # Present only when the request named a folder: where the copy landed, None = top level.
        folder = receipt["folder_id"]
        if folder is not None and (type(folder) is not str or not folder):
            return False
        receipt = {key: value for key, value in receipt.items() if key != "folder_id"}
    revision = receipt.get("working_revision")
    if type(revision) is not int or revision < 1 or not _creation_digest(receipt.get("document_hash")):
        return False
    keys = set(receipt)
    legacy = {"shader", "working_revision", "document_hash", "source_hash", "manifest_hash"}
    if operation == "shader_import_bundle":
        legacy = legacy | {"bundle_sha256"}
    if keys == legacy:
        manifest = receipt["manifest_hash"]
        return (revision == 1 and _creation_digest(receipt["source_hash"])
                and (manifest is None or _creation_digest(manifest))
                and (operation != "shader_import_bundle" or _creation_digest(receipt["bundle_sha256"])))
    live = {"stack", "shader", "working_revision", "document_hash"}
    if operation == "shader_import_bundle" and "bundle_sha256" in receipt:  # Not known after a restart.
        live = live | {"bundle_sha256"}
    if operation == "shader_duplicate_asset":
        live = live | {"origin", "shaderId", "title"}
    if operation in {"shader_create_asset", "shader_fork_asset"}:
        live = live | {"title"}
    if keys != live or receipt.get("stack") != "v2":
        return False
    if "bundle_sha256" in receipt and not _creation_digest(receipt["bundle_sha256"]):
        return False
    if operation == "shader_duplicate_asset":
        title = receipt.get("title")
        return (receipt.get("origin") == receipt["shader"]["origin"]
                and receipt.get("shaderId") == receipt["shader"]["shaderId"]
                and type(title) is str and bool(title.strip()) and len(title) <= 256
                and "\n" not in title and "\\" not in title)
    return True


_RENAME_RECEIPT_FIELDS = {"stack", "shader_id", "title", "tags", "revision", "commit", "digest", "lease"}


def _reply_base(value: Any) -> bool:
    """The saved base a write reply hands the next write."""
    return (type(value) is dict and set(value) == {"kind", "working_revision", "document_hash", "source_hash"}
            and value["kind"] == "saved" and type(value["working_revision"]) is int and value["working_revision"] >= 1
            and all(type(value[key]) is str and _WORKSPACE_DIGEST.fullmatch(value[key]) is not None
                    for key in ("document_hash", "source_hash")))
_DELETE_RECEIPT_FIELDS = {"stack", "deleted", "shader_id", "origin"}


def _target_shader(args: Mapping[str, Any]) -> Mapping[str, Any] | None:
    shader = args.get("shader")
    return shader if isinstance(shader, Mapping) else None


def _accepted_rename_receipt(receipt: Any, args: Mapping[str, Any]) -> bool:
    """POST /rename returns rename_shader: title plus shader id. No request-id shortcut."""
    if (type(receipt) is not dict or set(receipt) - {"base"} != _RENAME_RECEIPT_FIELDS
            or "base" in receipt and not _reply_base(receipt["base"])):
        return False
    shader = _target_shader(args)
    tags = receipt.get("tags")
    return (shader is not None and shader.get("origin") == "user" and receipt.get("stack") == "v2"
            and receipt.get("shader_id") == shader.get("shaderId")
            and receipt.get("title") == args.get("title")
            and type(tags) is list and len(tags) <= 64
            and all(type(tag) is str and len(tag) <= 256 for tag in tags)
            and type(receipt.get("revision")) is int and receipt["revision"] >= 1
            and type(receipt.get("commit")) is int and receipt["commit"] >= 1
            and _creation_digest(receipt.get("digest")) and _shader_lease(receipt.get("lease")))


def _accepted_delete_receipt(receipt: Any, args: Mapping[str, Any]) -> bool:
    """POST /delete returns delete_shader. Origin and shader id match the request."""
    if type(receipt) is not dict or set(receipt) != _DELETE_RECEIPT_FIELDS:
        return False
    shader = _target_shader(args)
    return (shader is not None and receipt.get("stack") == "v2" and receipt.get("deleted") is True
            and receipt.get("shader_id") == shader.get("shaderId")
            and receipt.get("origin") == shader.get("origin"))


def _valid_shader_creation_status(result: Any, args: Mapping[str, Any], *, complete: bool) -> bool:
    if type(result) is not dict:
        return False
    common = {"schema", "request_id", "operation", "scope", "state", "project_context_witness"}
    try:
        if (not common <= set(result) or set(result) - common - {"receipt", "error", "progress"}
                or type(result["schema"]) is not int or result["schema"] != 1 or result["request_id"] != args["request_id"]
                or result["operation"] not in {"shader_create_asset", "shader_fork_asset", "shader_import_bundle",
                                               "shader_duplicate_asset"} or result["scope"] != "creation"
                or result["project_context_witness"] != args["project_context_witness"]
                or type(result["state"]) is not str
                or result["state"] not in {"pending", "unknown", "refused", "expired", "saved",
                                           "running", "cancelled", "interrupted"}
                or not _valid_transfer_facts(result)
                or complete and result["state"] != "saved"
                or len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 32768):
            return False
        if "error" in result and result["state"] not in {"refused", "interrupted"}:
            return False
        if result["state"] != "saved":
            return "receipt" not in result
        receipt = result.get("receipt")
        return _valid_creation_receipt(receipt, result["operation"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


_DUPLICATE_LEAKS = {"ticket_id", "lease_id", "mutation", "authority", "authority_ticket",
                    "path", "output_path", "native_path", "source"}


def _duplicate_ref(value: Any, *, destination: bool) -> bool:
    if type(value) is not dict or set(value) != {"origin", "shaderId"}:
        return False
    origin, shader_id = value.get("origin"), value.get("shaderId")
    allowed = {"user", "project"} if destination else {"builtin", "user", "project"}
    return (type(origin) is str and origin in allowed and type(shader_id) is str
            and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", shader_id) is not None)


def _duplicate_digest(value: Any, *, null: bool = False) -> bool:
    if null and value is None:
        return True
    return type(value) is str and _WORKSPACE_DIGEST.fullmatch(value) is not None


def _duplicate_identity(value: Any) -> bool:
    if type(value) is not dict or set(value) - {"shader", "working_revision", "document_hash", "source_hash", "manifest_hash"}:
        return False
    revision = value.get("working_revision")
    return (set(value) == {"shader", "working_revision", "document_hash", "source_hash", "manifest_hash"}
            and _duplicate_ref(value.get("shader"), destination=True)
            and type(revision) is int and revision >= 1
            and _duplicate_digest(value.get("document_hash")) and _duplicate_digest(value.get("source_hash"))
            and _duplicate_digest(value.get("manifest_hash"), null=True))


def _valid_shader_duplicate_status(result: Any, args: Mapping[str, Any]) -> bool:
    """Closed saved, unknown-with-created, unknown, and refused duplicate envelopes."""
    common = {"schema", "request_id", "operation", "state", "shader", "project_context_witness"}
    try:
        if (type(result) is not dict or not common <= set(result) or _DUPLICATE_LEAKS & set(result)
                or type(result.get("schema")) is not int or result.get("schema") != 1
                or result.get("request_id") != args.get("request_id")
                or result.get("operation") != "shader_duplicate_asset"
                or result.get("shader") != args.get("shader")
                or result.get("project_context_witness") != args.get("project_context_witness")
                or not _duplicate_ref(result.get("shader"), destination=False)
                or type(result.get("state")) is not str
                or len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 32768):
            return False
        state = result["state"]
        error = result.get("error")
        honest_error = ("error" not in result or type(error) is dict and set(error) <= {"message", "code"}
                        and type(error.get("message", "")) is str and len(error.get("message", "")) <= 256
                        and type(error.get("code", "")) is str and len(error.get("code", "")) <= 64
                        and not _DUPLICATE_LEAKS & set(error))
        if state == "saved":
            receipt = result.get("receipt")
            return (set(result) == common | {"receipt"} and honest_error and type(receipt) is dict
                    and not _DUPLICATE_LEAKS & set(receipt)
                    and _duplicate_identity({key: receipt.get(key) for key in
                                             ("shader", "working_revision", "document_hash", "source_hash", "manifest_hash")})
                    and set(receipt) == {"shader", "working_revision", "document_hash", "source_hash", "manifest_hash", "placement"}
                    and receipt.get("placement") in {"placed", "unavailable"})
        if state == "refused":
            return set(result) == common | {"error"} and type(error) is dict and "message" in error and honest_error
        if state == "unknown" and "created" in result:
            created = result.get("created")
            return (set(result) == common | {"created", "placement"} and honest_error
                    and type(created) is dict and not _DUPLICATE_LEAKS & set(created)
                    and _duplicate_identity(created) and result.get("placement") == "unavailable")
        if state == "unknown":
            allowed = common | ({"error"} if "error" in result else set())
            return set(result) == allowed and "receipt" not in result and "placement" not in result and honest_error
        return False
    except (KeyError, TypeError, ValueError, OverflowError, UnicodeError):
        return False


def _shader_output_args(operation: str, args: Mapping[str, Any]) -> None:
    common = {"shader", "project_context_witness", "request_id"}
    fields = {
        "sequence_input": (_OUTPUT_OWNER, {"expected_edit_sequence"}),
        "preview": (_OUTPUT_OWNER | {"output", "mode", "width", "height"}, {"sequence_sample", "render_route", "saved_sequence", "expected_edit_sequence"}),
        "preflight": (_OUTPUT_OWNER | {"profile", "output"}, {"allow_unpreviewed_revision", "render_route", "expected_edit_sequence"}),
        "still": (_OUTPUT_OWNER | {"preflight_request_id", "profile"}, {"render_route", "expected_edit_sequence"}),
        "get_preview": (common, {"image"}),
        "release_preview": (common, set()),
        "get_job": (common | {"profile"}, set()),
        "stop_job": (common | {"profile"}, set()),
        "bundle": (_OUTPUT_OWNER, {"expected_presets", "expected_provenance_hash", "output_path", "clips",
                                   "sizes_only", "expected_edit_sequence"}),
        "project": (_OUTPUT_OWNER, {"destination_project", "clips", "sizes_only", "expected_edit_sequence"}),
    }
    required, optional = fields[operation]
    if operation in _OPEN_SURFACE_OPTIONAL:
        required, optional = required - {"studio_surface_id"}, optional | {"studio_surface_id"}
    if not isinstance(args, Mapping) or required - args.keys() or set(args) - required - optional:
        missing = sorted(required - args.keys()) if isinstance(args, Mapping) else []
        extra = sorted(set(args) - required - optional) if isinstance(args, Mapping) else []
        named = "; ".join(part for part in (missing and "missing " + _refusal_names(missing),
                                            extra and "unknown " + _refusal_names(extra)) if part)
        next_step = (
            "Pass shader {origin, shaderId}, project_context_witness, profile, and the request_id given to shader_export_still."
            if operation == "get_job" else
            "Call shader_preflight_still_export, then pass its request_id as preflight_request_id to shader_export_still with shader, project_context_witness, base, profile, and a new request_id (optional studio_surface_id)."
            if operation == "still" else None
        )
        raise HextileClientError("Expected closed Shader output arguments" + (f" ({named})" if named else ""),
                                 status_code=422, kind="other",
                                 code="invalid_arguments" if next_step else None, next_step=next_step)
    if "render_route" in args and not _checked_render_route(args["render_route"]):
        raise HextileClientError("Expected a closed render_route", status_code=422, kind="other")
    _native_shader_args("state", {key: args[key] for key in ("shader", "project_context_witness")})
    for key in ("request_id", "preflight_request_id"):
        if key in args:
            try:
                valid = type(args[key]) is str and str(uuid.UUID(args[key])) == args[key] and uuid.UUID(args[key]).version == 4
            except (TypeError, ValueError, AttributeError):
                valid = False
            if not valid:
                raise HextileClientError("Expected canonical output UUID", status_code=422, kind="other")
    if operation in {"preview", "preflight", "still", "bundle", "project", "sequence_input"}:
        base = args["base"]
        if (not isinstance(base, Mapping) or set(base) != {"kind", "working_revision", "document_hash", "source_hash"}
                or base["kind"] != "saved" or type(base["working_revision"]) is not int or base["working_revision"] < 1
                or any(type(base[key]) is not str or not _WORKSPACE_DIGEST.fullmatch(base[key]) for key in
                       ("document_hash", "source_hash"))
                or ("studio_surface_id" in args and (type(args["studio_surface_id"]) is not str
                    or not args["studio_surface_id"]))
                or ("expected_edit_sequence" in args and (type(args["expected_edit_sequence"]) is not int
                    or args["expected_edit_sequence"] < 0))):
            raise HextileClientError("Invalid saved output owner", status_code=422, kind="other")
    if operation == "bundle":
        presets = args.get("expected_presets", [])
        if type(presets) is list and any(type(row) is dict and "envelope_hash" in row for row in presets):
            raise _shader_format_refusal()
        if (type(presets) is not list or len(presets) > 32 or not all(map(_preset_witness, presets))
                or "expected_provenance_hash" in args and not _creation_digest(args["expected_provenance_hash"])):
            raise HextileClientError("Invalid Shader bundle witnesses", status_code=422, kind="other")
    if "clips" in args and args["clips"] not in _CLIP_CHOICES:
        raise HextileClientError("clips takes originals, proxy or link", status_code=422, kind="other",
                                 code="invalid_choice", next_step="Send clips originals, proxy or link, or leave it out.")
    if type(args.get("sizes_only", False)) is not bool:
        raise HextileClientError("sizes_only takes true or false", status_code=422, kind="other")
    if operation in {"preflight", "still", "get_job", "stop_job"} and (
            type(args["profile"]) is not str or args["profile"] not in _OUTPUT_PROFILES):
        raise HextileClientError("Unsupported Shader still profile", status_code=422, kind="other")
    if "saved_sequence" in args and (operation != "preview" or args.get("mode") != "sequence"
            or not _valid_saved_sequence(args["saved_sequence"])):
        raise HextileClientError("Invalid frozen sequence selector", status_code=422, kind="other")
    if operation in {"preview", "preflight"}:
        output = args["output"]
        if not isinstance(output, Mapping):
            raise HextileClientError("Invalid Shader output settings", status_code=422, kind="other")
        if operation == "preview":
            valid = _valid_preview_selection(args)
        else:
            if args["profile"] == "shader-raster-still/1":
                valid = _valid_raster_still_output(output)
            elif args["profile"] == "shader-linear-rgba-exr/1":
                valid = _valid_linear_exr_output(output)
            else:
                shape = {"png-master/1": ({"width", "height"}, {"supersampling", "output_path"}),
                         "dome-png/1": ({"projection", "diameter", "fov_deg", "pan", "tilt", "roll"},
                                        {"output_path", "preserve_360", "preserve_360_profile", "raster_policy"})}[args["profile"]]
                valid = shape[0] <= output.keys() and set(output) <= shape[0] | shape[1]
                if args["profile"] == "dome-png/1":
                    valid = valid and _valid_preservation(output) and ("raster_policy" not in output
                        or _valid_raster_policy(output["raster_policy"], "PNG"))
        if not valid:
            example = ("" if operation == "preflight" else
                       ' For a 360 picture send {"projection":"equirectangular","pan":0,"tilt":0,"roll":0}.')
            raise HextileClientError(f"Unsupported output: use one form from the tool's schema.{example}",
                                     status_code=422, kind="other")
    for field in ("output_path", "destination_project"):
        value = args.get("output", {}).get(field) if operation == "preflight" else args.get(field)
        if value is not None and not _absolute_task_path(value):
            raise HextileClientError("Expected absolute task destination", status_code=422, kind="other")
        if operation == "preflight" and field == "output_path" and value is not None:
            profile = args["profile"]
            suffixes = ({".exr"} if profile == "shader-linear-rgba-exr/1" else
                        {".png"} if profile in {"png-master/1", "dome-png/1"} else
                        {".png"} if args["output"]["encoding"] == "png" else {".jpg", ".jpeg"})
            if not _safe_task_output_path(value, suffixes):
                raise HextileClientError("Invalid native output filename", status_code=422, kind="other")
    if operation == "get_preview" and "image" in args and type(args["image"]) is not bool:
        raise HextileClientError("Image opt-in must be boolean", status_code=422, kind="other")
    if "allow_unpreviewed_revision" in args and type(args["allow_unpreviewed_revision"]) is not bool:
        raise HextileClientError("Native unpreviewed revision confirmation must be boolean", status_code=422, kind="other")


def _default_working_digest(args: Mapping[str, Any]) -> Mapping[str, Any]:
    """Fill an omitted expected_working_digest from base.document_hash; the _v2_agent routes (presets, apply, rename, delete, restore, resources) check only this digest for freshness, not base."""
    if isinstance(args, Mapping) and "expected_working_digest" not in args:
        base = args.get("base")
        digest = base.get("document_hash") if isinstance(base, Mapping) else None
        if type(digest) is str:
            return {**args, "expected_working_digest": digest}
    return args


def _native_shader_args(operation: str, args: Mapping[str, Any]) -> None:
    common = {"shader", "project_context_witness"}
    expected = (common if operation == "state" else
                common | {"request_id"} if operation == "status" else
                common | {"request_id", "base", "expected_working_digest", "confirmation_scope"} |
                ({"title"} if operation == "rename" else set()))
    optional = {"expected_owner_generation", "library_intent"} if operation in {"rename", "delete"} else set()
    if isinstance(args, Mapping) and "base" in expected and "base" not in args:
        raise HextileClientError(_BASE_REQUIRED, status_code=422, kind="other")
    if not isinstance(args, Mapping) or expected - args.keys() or set(args) - expected - optional:
        if operation != "state":
            raise HextileClientError("Expected closed native Shader operation arguments", status_code=422, kind="other")
        missing = sorted(expected - args.keys()) if isinstance(args, Mapping) else sorted(expected)
        unknown = sorted(set(args) - expected - optional) if isinstance(args, Mapping) else []
        named = "; ".join(part for part in (missing and "missing " + _refusal_names(missing),
                                            unknown and "unknown " + _refusal_names(unknown)) if part)
        raise HextileClientError("Expected closed native Shader operation arguments" + f" ({named})",
                                 status_code=422, kind="other", code="invalid_arguments",
                                 next_step=("Pass shader {origin, shaderId} and project_context_witness from "
                                            "shader_list_assets or get_live_context(view=\"shader\")."))
    ref = args["shader"]
    if (not isinstance(ref, Mapping) or set(ref) != {"origin", "shaderId"}
            or type(ref.get("origin")) is not str or ref["origin"] not in {"builtin", "user", "project"}
            or type(ref["shaderId"]) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ref["shaderId"])
            or type(args["project_context_witness"]) is not str or not args["project_context_witness"]):
        raise HextileClientError("Invalid native Shader target", status_code=422, kind="other")
    if operation in {"rename", "delete"} and ref.get("origin") != "user":
        raise HextileClientError("Shader rename and delete write only a user Shader.",
                                  status_code=422, kind="other")
    if operation in {"status", "rename", "delete"}:
        try:
            valid = (type(args["request_id"]) is str and str(uuid.UUID(args["request_id"])) == args["request_id"]
                     and uuid.UUID(args["request_id"]).version == 4)
        except (ValueError, AttributeError):
            valid = False
        if not valid:
            raise HextileClientError("Invalid native Shader request_id", status_code=422, kind="other")
    if operation in {"rename", "delete"}:
        base = args["base"]
        if (not isinstance(base, Mapping) or set(base) != {"kind", "working_revision", "document_hash", "source_hash"}
                or base["kind"] != "saved" or type(base["working_revision"]) is not int
                or base["working_revision"] < 1 or any(type(base[key]) is not str or not _WORKSPACE_DIGEST.fullmatch(base[key])
                                                        for key in ("document_hash", "source_hash"))
                or type(args["expected_working_digest"]) is not str
                or not _WORKSPACE_DIGEST.fullmatch(args["expected_working_digest"])
                or (operation == "rename" and (type(args["title"]) is not str or not args["title"] or len(args["title"]) > 256))
                or args.get("library_intent") not in {None, "saved"}
                or args.get("confirmation_scope") != {"operation": operation, "shader": dict(ref)}
                or ("expected_owner_generation" in args and
                    (type(args["expected_owner_generation"]) is not str or not args["expected_owner_generation"]))):
            raise HextileClientError("Invalid native Shader rename", status_code=422, kind="other")


def _refusal_names(names: Any) -> str:
    """Echo at most 8 argument names, each a bounded identifier; others are counted, not echoed."""
    shown = [name[:64] for name in sorted(str(n) for n in names) if re.fullmatch(r"[A-Za-z0-9_]+", name)][:8]
    extra = len(names) - len(shown)
    return ", ".join(shown + ([f"{extra} more"] if extra else []))


def _closed_argument_error(label: str, args: Mapping[str, Any], required: set[str], optional: set[str],
                           *, next_step: Optional[str] = None, name_allowed: bool = False) -> None:
    """Name the missing and unknown fields on a closed argument object."""
    if not isinstance(args, Mapping):
        raise HextileClientError(f"{label}: arguments must be an object", status_code=422, kind="other",
                                 code="invalid_arguments" if next_step else None, next_step=next_step)
    missing = sorted(required - set(args))
    unknown = sorted(set(args) - required - optional)
    if missing or unknown:
        parts = []
        if missing:
            parts.append("missing " + _refusal_names(missing))
        if unknown:
            parts.append("unknown " + _refusal_names(unknown))
            if name_allowed:
                parts.append("it takes " + ", ".join(sorted(required | set(optional))))
        hint = " (" + _BASE_REQUIRED + ")" if "base" in missing else ""
        code = "invalid_arguments" if next_step else None
        raise HextileClientError(label + ": " + "; ".join(parts) + hint, status_code=422, kind="other",
                                 code=code, next_step=next_step)


def _native_read_args(args: Mapping[str, Any], required: set[str], optional: set[str] = frozenset()) -> None:
    _closed_argument_error("Expected closed Shader read arguments", args, required, set(optional), name_allowed=True)
    # Asset discovery may omit the witness; every other read still requires it.
    if "project_context_witness" in required or "project_context_witness" in args:
        witness = args.get("project_context_witness")
        if type(witness) is not str or not 1 <= len(witness) <= 256:
            raise HextileClientError("Invalid Project witness", status_code=422, kind="other")
    else:
        witness = None
    if "shader" in required:
        _native_shader_args("state", {"shader": args["shader"], "project_context_witness": witness})
    if "limit" in args:
        cap = 50 if "shelf" in optional else 20
        if type(args["limit"]) is not int or not 1 <= args["limit"] <= cap:
            raise HextileClientError(f"Invalid page limit: limit must be an integer from 1 to {cap}",
                                     status_code=422, kind="other")
    if "cursor" in args and (type(args["cursor"]) is not str or len(args["cursor"]) > 8192):
        raise HextileClientError("Invalid page cursor", status_code=422, kind="other")
    if "search" in args and (type(args["search"]) is not str or len(args["search"]) > 128):
        raise HextileClientError("Invalid discovery search", status_code=422, kind="other")
    if "refresh" in args and (type(args["refresh"]) is not str or not 1 <= len(args["refresh"]) <= 6449):
        raise HextileClientError("Invalid library refresh", status_code=422, kind="other")
    if "shelf" in args and args["shelf"] not in {"builtin", "user", "project"}:
        raise HextileClientError("Invalid discovery shelf", status_code=422, kind="other")
    if "kind" in args and args["kind"] not in {"revisions", "checkpoints"}:
        raise HextileClientError("Invalid history kind", status_code=422, kind="other")


_BASE_REQUIRED = ("base is required: use base from the previous write reply, shader_get_asset_state "
                  "or shader_list_assets.")
# Writes that may omit base and run against the saved head: per-unit merge keeps the person's edits.
_HEAD_BASE_OPERATIONS = {"shader_save_preset", "shader_apply_preset", "shader_rename_preset", "shader_delete_preset",
                         "shader_checkpoint_save", "shader_checkpoint_rename", "shader_checkpoint_remove",
                         "shader_restore_revision"}
def _native_history_args(operation: str, args: Mapping[str, Any]) -> None:
    common = {"shader", "project_context_witness", "base", "expected_working_digest"}
    owner = {"library_intent", "confirmation_scope", "studio_surface_id", "expected_edit_sequence"}
    fields = {
        "shader_save_preset": ({"name"}, {"include_overrides", "preset_id", "expected_preset_hash"}),
        "shader_apply_preset": ({"preset_id", "expected_preset_hash"}, set()),
        "shader_rename_preset": ({"preset_id", "expected_preset_hash", "new_name"}, set()),
        "shader_delete_preset": ({"preset_id", "expected_preset_hash"}, set()),
        "shader_checkpoint_save": (set(), {"title", "target"}),
        "shader_checkpoint_rename": ({"checkpoint_id", "expected_name", "title"}, set()),
        "shader_checkpoint_remove": ({"checkpoint_id", "expected_name"}, set()),
        "shader_restore_revision": (set(), {"target", "checkpoint_id"}),
        "shader_copy_revision": ({"destination_origin"}, {"target", "checkpoint_id", "title"}),
        "shader_history_preview": ({"mode"}, {"preview_operation", "request_id"}),
        "shader_history_compact": ({"mode", "preview_token"}, set()),
    }
    if operation not in fields or not isinstance(args, Mapping):
        raise HextileClientError("Unknown Shader history operation", status_code=422, kind="other")
    required, optional = fields[operation]
    if operation == "shader_restore_revision":
        optional = optional | {"steps_back"}
    required = common | required | (set() if operation == "shader_history_preview" else {"request_id"})
    if operation in _HEAD_BASE_OPERATIONS and "base" not in args:
        # The saved head: these writes merge per unit (the person's edits win), so no base is needed.
        if "expected_working_digest" in args:
            raise HextileClientError("expected_working_digest needs the base it came from", status_code=422, kind="other")
        required = required - {"base", "expected_working_digest"}
    elif "base" not in args:
        raise HextileClientError(_BASE_REQUIRED, status_code=422, kind="other")
    presets = {"shader_save_preset", "shader_apply_preset", "shader_rename_preset", "shader_delete_preset"}
    if operation in presets:
        optional = optional | {"seen"}
    _closed_argument_error("Invalid Shader history fields", args, required, optional | owner)
    _check_shader_seen(args)
    _native_shader_args("state", {key: args[key] for key in ("shader", "project_context_witness")})
    base = args.get("base")
    if "base" in args and (not isinstance(base, Mapping) or set(base) != {"kind", "working_revision", "document_hash", "source_hash"}
            or base["kind"] != "saved" or type(base["working_revision"]) is not int or base["working_revision"] < 1
            or any(type(base[key]) is not str or not _WORKSPACE_DIGEST.fullmatch(base[key])
                   for key in ("document_hash", "source_hash"))
            or type(args["expected_working_digest"]) is not str
            or not _WORKSPACE_DIGEST.fullmatch(args["expected_working_digest"])):
        raise HextileClientError("Invalid Shader history base", status_code=422, kind="other")
    if operation != "shader_history_preview":
        try:
            valid_id = str(uuid.UUID(args["request_id"])) == args["request_id"] and uuid.UUID(args["request_id"]).version == 4
        except (ValueError, TypeError, AttributeError):
            valid_id = False
        if not valid_id:
            raise HextileClientError("Invalid Shader history request_id", status_code=422, kind="other")
    saved = args.get("library_intent") == "saved"
    if saved:
        scope = args.get("confirmation_scope")
        # The tool documents confirmation operation shader_history_retention for preview and compact.
        if (operation == "shader_history_compact" and isinstance(scope, Mapping)
                and scope.get("operation") == "shader_history_retention"):
            scope = {**dict(scope), "operation": operation}
        if (scope != {"operation": operation if operation != "shader_history_preview"
                else "shader_history_retention", "shader": dict(args["shader"])}
                or any(key in args for key in ("studio_surface_id", "lease_id", "expected_edit_sequence"))):
            raise HextileClientError("Invalid saved history confirmation", status_code=422, kind="other")
    elif ("library_intent" in args or "confirmation_scope" in args
          or "studio_surface_id" not in args
          or any(type(args[key]) is not str or not args[key] for key in ("studio_surface_id",))
          or ("expected_edit_sequence" in args and (type(args["expected_edit_sequence"]) is not int
                    or args["expected_edit_sequence"] < 0))):
        raise HextileClientError("Invalid mounted history owner", status_code=422, kind="other")
    for key in ("title", "expected_name", "name", "new_name"):
        if key in args and (type(args[key]) is not str or not 1 <= len(args[key]) <= 256):
            raise HextileClientError("Invalid Shader history name", status_code=422, kind="other")
    for key in ("preset_id", "checkpoint_id"):
        if key in args and (type(args[key]) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args[key])):
            raise HextileClientError("Invalid Shader history ID", status_code=422, kind="other")
    for key in ("expected_preset_hash", "preview_token"):
        if key in args and (type(args[key]) is not str or not _WORKSPACE_DIGEST.fullmatch(args[key])):
            raise HextileClientError("Invalid Shader history hash", status_code=422, kind="other")
    if "target" in args and (not isinstance(args["target"], Mapping)
            or set(args["target"]) != {"document_ref", "document_hash"}
            or type(args["target"]["document_ref"]) is not str
            or type(args["target"]["document_hash"]) is not str
            or not _WORKSPACE_DIGEST.fullmatch(args["target"]["document_hash"])):
        raise HextileClientError("Invalid Shader history target", status_code=422, kind="other")
    if operation in {"shader_restore_revision", "shader_copy_revision"} and (
            sum(key in args for key in ("target", "checkpoint_id", "steps_back")) != 1):
        raise HextileClientError("Send exactly one of target, checkpoint_id or steps_back (restore only)",
                                 status_code=422, kind="other")
    if "steps_back" in args and (type(args["steps_back"]) is not int or not 1 <= args["steps_back"] <= 1000):
        raise HextileClientError("steps_back must be a whole number from 1 (1 = the revision before the current one)",
                                 status_code=422, kind="other")
    if operation == "shader_save_preset" and (("preset_id" in args) != ("expected_preset_hash" in args)):
        raise HextileClientError("Preset replacement needs its canonical member hash", status_code=422, kind="other")
    if "include_overrides" in args and type(args["include_overrides"]) is not bool:
        raise HextileClientError("Invalid Preset overrides choice", status_code=422, kind="other")
    if "mode" in args and args["mode"] not in {"current", "checkpoints"}:
        raise HextileClientError("Invalid history retention mode", status_code=422, kind="other")
    if "preview_operation" in args and args["preview_operation"] not in {"compact", "uncompact"}:
        raise HextileClientError("Invalid recoverable history preview", status_code=422, kind="other")
    if "destination_origin" in args and args["destination_origin"] not in {"user", "project"}:
        raise HextileClientError("Invalid copy destination", status_code=422, kind="other")


_INPUT_REF = re.compile(r"(?:input[1-9][0-9]{0,5}|new:[^\x00-\x1f]{1,64})\Z")
_INPUT_SLOT = re.compile(r"input[1-9][0-9]{0,5}\Z")
_INPUT_MODES = frozenset({"copy", "linked", "direct"})
_INPUT_STATES = frozenset({"current", "behind", "offline", "missing"})
_INPUT_READS = frozenset({"yes", "no", "unknown"})
_INPUT_RESOLUTIONS = frozenset({"full", "4k", "8k", "12k", "16k"})
_INPUT_PROJECTIONS = frozenset({"equirectangular", "flat"})
_INPUT_FILTERS = frozenset({"linear", "nearest", "mipmap"})
_INPUT_EDGES = frozenset({"clamp", "repeat"})
_INPUT_ACTIONS = frozenset({"use", "mode", "automatic", "update", "unlink", "settings", "remove", "locate",
                            "range", "time"})
_INPUT_ROW_KEYS = frozenset({"input", "new", "kind", "name", "mode", "automatic", "source",
                             "taken", "size", "state", "reads"})
_COPY_JOB_STATES = frozenset({"copying", "saving", "saved", "cancelled", "failed"})


def _valid_input_source(value: Any) -> bool:
    """A hit's source object, sent back unchanged."""
    return type(value) is dict and _small_json(value, 4096)


def _small_json(value: Any, limit: int) -> bool:
    try:
        return len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) <= limit
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return False


def _valid_input_size(value: Any) -> bool:
    return value is None or (type(value) is dict and set(value) == {"width", "height"}
                             and all(type(value[key]) is int and value[key] > 0 for key in ("width", "height")))


def _valid_row_number(value: Any) -> bool:
    return (type(value) in (int, float) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0)


def _valid_row_place(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"frame", "seconds"}
            and type(value["frame"]) is int and value["frame"] >= 0
            and (value["seconds"] is None or _valid_row_number(value["seconds"])))


def _valid_row_speed(value: Any) -> bool:
    return (type(value) in (int, float) and not isinstance(value, bool)
            and math.isfinite(value) and value != 0)


def _valid_slider_span(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"min", "max"}
            and all(value[key] is None or type(value[key]) in (int, float)
                    and not isinstance(value[key], bool) and math.isfinite(value[key])
                    for key in ("min", "max")))


def _valid_clip_facts(row: Mapping[str, Any]) -> bool:
    """The clip, range and time a video or sequence row carries. Seconds may be null when it is away."""
    if "clip" in row:
        clip = row["clip"]
        if clip is not None and not (type(clip) is dict and set(clip) == {"frames", "seconds"}
                                     and type(clip["frames"]) is int and clip["frames"] >= 0
                                     and (clip["seconds"] is None or _valid_row_number(clip["seconds"]))):
            return False
    if "range" in row:
        rng = row["range"]
        if not (type(rng) is dict and set(rng) == {"in", "out"}
                and all(rng[end] is None or _valid_row_place(rng[end]) for end in ("in", "out"))):
            return False
    if "time" in row:
        time = row["time"]
        if type(time) is not dict or time.get("mode") not in {"play", "hold", "param"}:
            return False
        controlled = time.get("controlled_by")
        if time["mode"] == "hold":
            if controlled not in (None, "hold"):
                return False
            if set(time) - {"controlled_by"} != {"mode", "at"} or not _valid_row_place(time["at"]):
                return False
        elif time["mode"] == "param":
            if controlled not in (None, "slider", "keys", "driver"):
                return False
            if not set(time) <= {"mode", "speed", "end", "param", "controlled_by", "value"}:
                return False
            if time.get("end") not in {"loop", "hold"}:
                return False
            if not _valid_row_speed(time.get("speed", 1)):
                return False
            if type(time.get("param")) is not str or not 0 < len(time["param"]) <= 128:
                return False
            if "value" in time and not _valid_slider_span(time["value"]):
                return False
        else:
            if controlled not in (None, "play"):
                return False
            if not set(time) <= {"mode", "speed", "end", "controlled_by"}:
                return False
            if not _valid_row_speed(time.get("speed")):
                return False
            if time.get("end") not in {"loop", "hold"}:
                return False
    return True


def _valid_proxy_facts(value: Any) -> bool:
    """What asset state says about one clip's proxy: saved choice, build state and finished file facts."""
    if type(value) is not dict or set(value) != {"choice", "state", "progress", "width", "height", "bytes"}:
        return False
    choice = value["choice"]
    if choice not in ("full", "half") and (type(choice) is not int or choice < 2):
        return False
    if value["state"] not in {"none", "not_needed", "building", "ready", "failed"}:
        return False
    progress = value["progress"]
    if progress is not None and not (type(progress) in (int, float) and not isinstance(progress, bool)
                                     and math.isfinite(progress) and 0 <= progress <= 1):
        return False
    return all(value[key] is None or (type(value[key]) is int and value[key] >= 0)
               for key in ("width", "height", "bytes"))


def _valid_input_row(row: Any, *, state: bool = False) -> bool:
    """One Shader input row. Asset state adds actions, now and, when offline or missing, reason.

    A field this client does not know is let through: a newer app must not make a saved edit look failed.
    """
    if type(row) is not dict or not _INPUT_ROW_KEYS <= row.keys() or not _small_json(row, 16384):
        return False
    if any(key in row and row[key] is not None and type(row[key]) is not dict for key in ("settings", "now")):
        return False
    if state and "actions" not in row:
        return False
    reason = row.get("reason")
    if reason is not None and (type(reason) is not str or not 0 < len(reason) <= 300):
        return False
    return (type(row["input"]) is str and _INPUT_SLOT.fullmatch(row["input"]) is not None
            and type(row["new"]) is bool
            and type(row["kind"]) is str and 0 < len(row["kind"]) <= 64
            and (row["name"] is None or type(row["name"]) is str and len(row["name"]) <= 256)
            and row["mode"] in _INPUT_MODES
            and (row["automatic"] is None or type(row["automatic"]) is bool)
            and (row["source"] is None or _valid_input_source(row["source"]))
            and (row["taken"] is None or _valid_input_source(row["taken"]))
            and _valid_input_size(row["size"])
            and row["state"] in _INPUT_STATES
            and row["reads"] in _INPUT_READS
            and _valid_clip_facts(row)
            and ("proxy" not in row or _valid_proxy_facts(row["proxy"]))
            and (not state or type(row.get("actions")) is list and len(row["actions"]) <= 32
                 and all(type(action) is str and action in _INPUT_ACTIONS for action in row["actions"])))


def _valid_state_inputs(value: Any) -> bool:
    """Full rows, or the id, member and filter of an app from before shader_edit_input."""
    return type(value) is list and len(value) <= 64 and all(
        _valid_input_row(row, state=True) or _valid_compact_input(row) for row in value)


def _valid_compact_input(row: Any) -> bool:
    return (type(row) is dict and set(row) == {"id", "member", "filter"}
            and type(row["id"]) is str and 1 <= len(row["id"]) <= 64
            and type(row["member"]) is str and 1 <= len(row["member"]) <= 128
            and row["filter"] in {"linear", "nearest", "mipmap", None})


def _valid_input_rows(value: Any) -> bool:
    return type(value) is list and len(value) <= 64 and all(_valid_input_row(row) for row in value)


def _valid_inputs_updated(value: Any) -> bool:
    """Automatic input updates the app saved before a preview, still preflight or sequence preflight."""
    return (type(value) is list and len(value) <= 64
            and all(type(row) is dict and set(row) == {"id", "name", "version"}
                    and type(row["id"]) is str and 0 < len(row["id"]) <= 128
                    and type(row["name"]) is str and 0 < len(row["name"]) <= 256
                    and (type(row["version"]) is int and row["version"] >= 0
                         or type(row["version"]) is str and 0 < len(row["version"]) <= 128)
                    for row in value))


def _valid_inputs_failed(value: Any) -> bool:
    return (type(value) is list and len(value) <= 64
            and all(type(row) is dict and set(row) == {"id", "reason", "message"}
                    and type(row["id"]) is str and 0 < len(row["id"]) <= 128
                    and type(row["reason"]) is str and _REFUSAL_CODE.fullmatch(row["reason"]) is not None
                    and type(row["message"]) is str and 0 < len(row["message"]) <= 300
                    for row in value))


def _valid_inputs_from_proxy(value: Any) -> bool:
    """Inputs that draw from the proxy that came with the Shader."""
    return (type(value) is list and len(value) <= 64
            and all(type(row) is dict and set(row) == {"id", "name", "message"}
                    and all(type(text) is str and text for text in row.values()) for row in value))


def _valid_reply_base(value: Any) -> bool:
    """The saved base a write reply hands the next write; kind may be omitted by the app."""
    return (type(value) is dict and set(value) <= {"kind", "working_revision", "document_hash", "source_hash"}
            and {"working_revision", "document_hash", "source_hash"} <= value.keys()
            and value.get("kind", "saved") == "saved"
            and type(value["working_revision"]) is int and value["working_revision"] >= 1
            and all(type(value[key]) is str and _WORKSPACE_DIGEST.fullmatch(value[key]) is not None
                    for key in ("document_hash", "source_hash")))


def _normalized_reply_base(value: Mapping[str, Any]) -> dict[str, Any]:
    return {"kind": "saved", "working_revision": value["working_revision"],
            "document_hash": value["document_hash"], "source_hash": value["source_hash"]}


def _input_place_ok(value: Any) -> bool:
    """One picture position: {"seconds": number} or {"frame": whole number}, from 0."""
    if type(value) is not dict or len(value) != 1:
        return False
    [(unit, number)] = value.items()
    if unit == "seconds":
        return _valid_row_number(number)
    return unit == "frame" and type(number) is int and number >= 0


def _input_edit_problem(value: Any) -> str | None:
    """What is wrong with one closed Shader input edit, or None."""
    forms = {
        "use": ({"op", "input", "source"}, {"mode", "automatic", "resolution", "projection"}),
        "mode": ({"op", "input", "mode"}, {"automatic"}),
        "automatic": ({"op", "input", "on"}, set()),
        "update": ({"op", "input"}, set()),
        "unlink": ({"op", "input"}, set()),
        "settings": ({"op", "input"}, {"filter", "edge_u", "edge_v", "proxy"}),
        "remove": ({"op", "input"}, set()),
        "range": ({"op", "input"}, {"in", "out"}),
        "time": ({"op", "input", "mode"}, {"speed", "end", "at", "param", "driver", "keys", "now"}),
    }
    if type(value) is not dict:
        return "it is not an object"
    op = value.get("op")
    if type(op) is not str or op not in forms:
        return f"op is one of {', '.join(forms)}"
    required, optional = forms[op]
    if missing := sorted(required - value.keys()):
        hint = "; input is input1, input2 ... or new:<name> to make a new one" if "input" in missing else ""
        return f"{op} needs {', '.join(missing)}{hint}"
    if unknown := sorted(str(key)[:40] for key in value.keys() - required - optional):
        return f"{op} does not take {', '.join(unknown[:4])}"
    if type(value["input"]) is not str or _INPUT_REF.fullmatch(value["input"]) is None:
        return "input is input1, input2 ... or new:<name> to make a new one"
    if "source" in value and not _valid_input_source(value["source"]):
        return "source is a hit's source from find_shader_media, unchanged"
    for key in ("automatic", "on", "driver"):
        if key in value and type(value[key]) is not bool:
            return f"{key} is true or false"
    if "proxy" in value:
        proxy = value["proxy"]
        if proxy not in ("full", "half") and (type(proxy) is not int or proxy < 2):
            return "proxy is full, half, or the longer side in pixels, 2 or more"
    for key, allowed in (("mode", _INPUT_MODES), ("resolution", _INPUT_RESOLUTIONS),
                         ("projection", _INPUT_PROJECTIONS), ("filter", _INPUT_FILTERS),
                         ("edge_u", _INPUT_EDGES), ("edge_v", _INPUT_EDGES)):
        if op == "time" and key == "mode":
            continue
        if key in value and (type(value[key]) is not str or value[key] not in allowed):
            return f"{key} is one of {', '.join(sorted(allowed))}"
    if op == "range":
        if "in" not in value and "out" not in value:
            return "range needs in or out: send one of them or both"
        for end in ("in", "out"):
            if end in value and value[end] is not None and not _input_place_ok(value[end]):
                return f"{end} is {{\"seconds\": number}}, {{\"frame\": whole number}} or null"
    if op == "time":
        mode = value.get("mode")
        if mode not in {"play", "hold", "param"}:
            return "mode is play, hold or param"
        allowed = {"op", "input", "mode"} | ({"speed", "end"} if mode == "play" else
                                             {"at"} if mode == "hold" else
                                             {"param", "end", "driver", "keys", "now"})
        if extra := sorted(str(key)[:40] for key in value.keys() - allowed):
            return f"time with mode {mode} does not take {', '.join(extra[:4])}"
        if "at" in value and not _input_place_ok(value["at"]):
            return "at is {\"seconds\": number} or {\"frame\": whole number}"
        if "end" in value and value["end"] not in {"loop", "hold"}:
            return "end is loop or hold"
        if "speed" in value:
            speed = value["speed"]
            if (type(speed) not in (int, float) or isinstance(speed, bool)
                    or not math.isfinite(speed) or speed == 0):
                return "speed is a number other than 0; below 0 plays backwards"
        if mode == "hold" and "at" not in value:
            return "hold needs at: the picture to hold"
        if mode == "param":
            name = value.get("param")
            if type(name) is not str or not name:
                return "param is a float parameter id, or new:<name> to make one"
            if name.startswith("new:") and not (
                    1 <= len(name[4:].strip()) <= 60 and name.isprintable()):
                return "new parameter name is 1 to 60 characters after new:"
            if "keys" in value and (value["keys"] != "keep" or name.startswith("new:")
                                    or value.get("driver") is not True):
                return 'keys is "keep", for a parameter that is there and will get a driver'
            if "now" in value and not name.startswith("new:"):
                return "now is the Shader time in seconds, for a new parameter"
            if "now" in value:
                now = value["now"]
                if (type(now) not in (int, float) or isinstance(now, bool)
                        or not math.isfinite(now) or now < 0):
                    return "now is the Shader time in seconds, from 0"
    return None


_SEAL_REASONS = {"create", "checkpoint", "output", "agent_handoff", "restore", "legacy",
                 "destructive", "input_update"}


def _valid_saved_receipt(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"changed", "revision", "commit", "digest"}
            and type(value["changed"]) is bool
            and type(value["revision"]) is int and value["revision"] >= 0
            and type(value["commit"]) is int and value["commit"] >= 0
            and type(value["digest"]) is str and (value["digest"] == "" or _WORKSPACE_DIGEST.fullmatch(value["digest"]) is not None
                                                  or re.fullmatch(r"[0-9a-f]{64}", value["digest"]) is not None))


def _valid_how_to_show(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"function", "argument", "example"}
            and type(value["function"]) is str and 0 < len(value["function"]) <= 128
            and type(value["argument"]) is str and 0 < len(value["argument"]) <= 128
            and type(value["example"]) is str and 0 < len(value["example"]) <= 512)


def _valid_reply_lines(value: Any) -> bool:
    return (type(value) is list and len(value) <= 64
            and all(type(line) is str and 0 < len(line) <= 500 for line in value))


def _valid_copy_view(value: Any, *, job: bool = False) -> bool:
    """One video copy job, as the job list and the copy status answer carry it."""
    if type(value) is not dict or value.get("state") not in _COPY_JOB_STATES or not _small_json(value, 65536):
        return False
    allowed = {"state", "inputs", "name", "bytes", "done", "error"}
    if job:
        allowed |= {"request_id", "answer"}
    if set(value) - allowed:
        return False
    if "request_id" in value and (type(value["request_id"]) is not str or not 1 <= len(value["request_id"]) <= 128):
        return False
    if "inputs" in value and (type(value["inputs"]) is not list or len(value["inputs"]) > 16
                              or not all(type(name) is str and _INPUT_REF.fullmatch(name) for name in value["inputs"])):
        return False
    for key in ("name",):
        if key in value and (type(value[key]) is not str or not 0 < len(value[key]) <= 256):
            return False
    for key in ("bytes", "done"):
        if key in value and (type(value[key]) is not int or value[key] < 0):
            return False
    error = value.get("error")
    if error is not None and (type(error) is not dict or set(error) != {"code", "message"}
                              or type(error["code"]) is not str or _REFUSAL_CODE.fullmatch(error["code"]) is None
                              or type(error["message"]) is not str or not 0 < len(error["message"]) <= 500):
        return False
    if job and value.get("answer") is not None and type(value["answer"]) is not dict:
        return False
    return True


def _shader_input_receipt(body: Mapping[str, Any], result: Any) -> dict:
    """Close the edit-input reply: edits save and hand back a base; locate reports whether it found the file."""
    if type(result) is not dict or result.get("request_id") != body["request_id"]:
        raise HextileClientError("Malformed Shader input edit reply", kind="other")
    if "copy" in body:
        copy = result.get("copy")
        if not _valid_copy_view(copy) or not _valid_reply_lines(result.get("reply")) or not _small_json(result, 65536):
            raise HextileClientError("Malformed Shader input copy reply", kind="other")
        if set(result) == {"request_id", "copy", "reply"}:
            return result
        if (set(result) == {"request_id", "copy", "inputs", "reply", "visible", "how_to_show"}
                and _valid_input_rows(result["inputs"])
                and result["visible"] in {"yes", "no", "unknown"}
                and (result["how_to_show"] is None or _valid_how_to_show(result["how_to_show"]))):
            return result
        raise HextileClientError("Malformed Shader input copy reply", kind="other")
    if "located" in result:
        if (set(result) != {"request_id", "located", "inputs", "reply"} or type(result["located"]) is not bool
                or not _valid_input_rows(result["inputs"]) or not _valid_reply_lines(result["reply"])):
            raise HextileClientError("Malformed Shader input locate reply", kind="other")
        return result
    saved = result.get("saved")
    base = result.get("base")
    if (set(result) != {"request_id", "saved", "base", "inputs", "reply", "visible", "how_to_show", "jobs"}
            or not _valid_saved_receipt(saved) or base is not None and not _valid_reply_base(base)
            or not _valid_input_rows(result["inputs"]) or not _valid_reply_lines(result["reply"])
            or result["visible"] not in {"yes", "no", "unknown"}
            or result["how_to_show"] is not None and not _valid_how_to_show(result["how_to_show"])
            or type(result["jobs"]) is not list or len(result["jobs"]) > 16
            or not all(_valid_copy_view(job, job=True) for job in result["jobs"])):
        raise HextileClientError("Malformed Shader input edit reply", kind="other")
    return {**result, "base": None if base is None else _normalized_reply_base(base)}


def _history_seal(seal: Any) -> bool:
    """A history row's seal: null, or exactly {reason, actor, at} with a known reason."""
    return seal is None or (type(seal) is dict and set(seal) == {"reason", "actor", "at"}
                            and seal["reason"] in _SEAL_REASONS
                            and all(type(seal[key]) is str and 0 < len(seal[key]) <= 64 for key in ("actor", "at")))


def _native_read_result(data: Any, *, kind: str, entries: int | None = None, limit: int = 32768) -> dict:
    try:
        size = len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise HextileClientError("Malformed Shader read result", kind="other") from exc
    allowed = {
        "state": {"schema", "shader", "project_context_witness", "status", "provenance", "base",
                  "capability", "working_digest", "owner_generation", "name", "tags",
                  "document_schema", "draft_state", "writable", "save_state", "reasons",
                  "saved_values", "unaccepted_values", "mounted_values",
                  "range", "selected_range", "range_owner", "units",
                  "on", "selected", "timelines", "timeline_count", "key_count", "timeline_content",
                  "timeline_content_read", "selection_fallback",
                  "bundle_state", "human_only", "inputs", "source", "source_omitted", "parameters",
                  "reframe_cameras", "input_sources"},
        "assets": {"schema", "project_context_witness", "entries", "next_cursor", "project"},
        "history": {"schema", "shader", "project_context_witness", "kind", "current",
                    "inventory_generation", "entries", "next_cursor", "total"},
        "presets": {"schema", "shader", "project_context_witness", "provenance", "entries"},
        "conventions": {"schema", "project_context_witness", "digest", "writable",
                        "default_profile_id", "profiles", "reason"},
    }[kind]
    required = {
        "state": {"schema", "shader", "project_context_witness", "status", "provenance", "base",
                  "capability", "writable", "save_state"},
        "assets": {"schema", "project_context_witness", "entries", "next_cursor", "project"},
        "history": {"schema", "shader", "project_context_witness", "kind", "entries", "next_cursor"},
        "presets": {"schema", "shader", "project_context_witness", "provenance", "entries"},
        "conventions": {"schema", "project_context_witness", "digest", "writable", "profiles"},
    }[kind]
    entry_allowed = {
        "assets": {"shader", "id", "name", "status", "reasons", "base", "migration_status", "reason"},
        "history": {"document_ref", "document_hash", "ordinal", "integrity", "publication",
                    "schema", "timestamp", "hash_suffix", "restore_eligible", "copy_eligible",
                    "eligibility_reason", "id", "name", "actor", "error", "target_family", "seal",
                    "package_missing", "changed", "changed_count", "restored_from", "thumbnail"},
        "presets": {"id", "name", "revision", "preset_hash", "member", "manifest_hash",
                  "frozen_document_revision", "frozen_document_hash"},
    }.get(kind)
    schema = 2 if kind in {"state", "assets", "presets"} else 1
    if type(data) is dict and schema == 2 and not _current_shader_schema(data):
        raise _shader_format_refusal(reply=True)
    if (type(data) is not dict or size > limit or type(data.get("schema")) is not int or data["schema"] != schema or
            (kind == "state" and ("source" in data and (type(data["source"]) is not dict or any(
                type(name) is not str or type(text) is not str for name, text in data["source"].items()))
                or "parameters" in data and not _valid_shader_declarations(data["parameters"])
                or "input_sources" in data and type(data["input_sources"]) is not dict
                or "source_omitted" in data and type(data["source_omitted"]) is not str)) or
            set(data) - allowed or required - set(data) or
            (kind == "state" and "inputs" in data and not _valid_state_inputs(data.get("inputs"))) or
            (kind == "state" and "reframe_cameras" in data and not _valid_reframe_cameras(data["reframe_cameras"])) or
            (kind == "state" and (data.get("status") not in {"saved", "unaccepted", "incomplete"}
                                  or data.get("provenance") not in {"saved", "mounted", "unaccepted", "incomplete"}
                                  or type(data.get("writable")) is not bool
                                  or ("human_only" in data and (type(data["human_only"]) is not dict
                                      or set(data["human_only"]) != {"permanent_history_purge",
                                          "developer_builtin_authoring", "physical_input"}
                                      or any(type(reason) is not str or len(reason) > 256
                                             for reason in data["human_only"].values())))

                                      or ("bundle_state" in data and (type(data["bundle_state"]) is not dict
                                          or set(data["bundle_state"]) != {"expected_presets", "expected_provenance_hash"}
                                          or type(data["bundle_state"]["expected_presets"]) is not list
                                          or len(data["bundle_state"]["expected_presets"]) > 32
                                          or not all(map(_preset_witness, data["bundle_state"]["expected_presets"]))
                                          or data["bundle_state"]["expected_provenance_hash"] is not None
                                          and (type(data["bundle_state"]["expected_provenance_hash"]) is not str
                                               or _WORKSPACE_DIGEST.fullmatch(data["bundle_state"]["expected_provenance_hash"]) is None))))) or
            (entries is not None and (type(data.get("entries")) is not list or
                                      len(data["entries"]) > entries or
                                      any(type(row) is not dict or set(row) - entry_allowed
                                          for row in data["entries"]))) or
            (kind == "history" and "total" in data and (type(data["total"]) is not int or data["total"] < 0)) or
            (kind == "history" and any(not _history_seal(row.get("seal")) for row in data.get("entries") or []
                                       if type(row) is dict and "seal" in row)) or
            (kind == "history" and any(type(row.get("package_missing")) is not bool
                                       for row in data.get("entries") or []
                                       if type(row) is dict and "package_missing" in row)) or
            (kind == "conventions" and (type(data.get("profiles")) is not list or
                                         len(data["profiles"]) > 8)) or
            ("next_cursor" in data and data["next_cursor"] is not None and
             (type(data["next_cursor"]) is not str or len(data["next_cursor"]) > 8192))):
        raise HextileClientError("Malformed or unbounded Shader read result", kind="other")
    if kind == "state" and (not _valid_shader_read_view(data)
            or any(type(data[key]) is not dict or any(not _shader_channel(address) for address in data[key])
                   for key in ("saved_values", "unaccepted_values", "mounted_values") if key in data)):
        raise HextileClientError("Invalid current Shader state", kind="other")
    if kind == "assets" and any(not _valid_migration_row(row) for row in data["entries"]
                                if {"migration_status", "reason"} & set(row)):
        raise HextileClientError("Invalid Shader migration row", kind="other")
    if kind == "presets" and any(not _valid_preset_row(row) for row in data["entries"]):
        raise HextileClientError("Invalid Shader preset member row", kind="other")
    return data


def _current_shader_schema(data: Mapping[str, Any]) -> bool:
    return type(data.get("schema")) is int and data["schema"] == 2


def _valid_shader_declarations(value: Any) -> bool:
    return (type(value) is list and len(value) <= 1024
            and all(type(row) is dict and type(row.get("id")) is str
                    and _PACKAGE_ADDRESS.fullmatch(row["id"]) is not None
                    and not ({"label", "control", "order", "option_labels"} & row.keys())
                    and ("options" not in row or type(row["options"]) is list
                         and all(type(option) is dict and "value" in option
                                 and set(option) <= {"value", "name"}
                                 and type(option["value"]) is int
                                 and ("name" not in option or type(option["name"]) is str)
                                 for option in row["options"]))
                    for row in value))


_TIMELINE_STATE_FIELDS = ("on", "selected", "timelines", "timeline_count", "key_count")
_TIMELINE_ID_TEXT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_TIMELINE_CURSOR = re.compile(r"[0-9a-f]{64}:[0-9]+\Z")
_STATE_DEFAULT_LIMIT = 32768
_STATE_INCLUDE_LIMIT = 256 * 1024
# APP agent_library keeps timeline unit generations and timeline replies under a
# 1 MiB ceiling (_STATE_TIMELINE_LIMIT); match it so valid replies are not refused.
_STATE_TIMELINE_LIMIT = 1024 * 1024


def _valid_timeline_id(value: Any) -> bool:
    return type(value) is str and _TIMELINE_ID_TEXT.fullmatch(value) is not None


def _valid_timeline_summary(row: Any) -> bool:
    if (type(row) is not dict or not _valid_timeline_id(row.get("id"))
            or "name" not in row or row["name"] is not None and (
                type(row["name"]) is not str or len(row["name"]) > 128)
            or type(row.get("readable")) is not bool):
        return False
    if row["readable"]:
        return (set(row) == {"id", "name", "readable", "key_count"}
                and type(row["key_count"]) is int and row["key_count"] >= 0)
    return ("reason" in row and type(row["reason"]) is str and 0 < len(row["reason"]) <= 300
            and set(row) <= {"id", "name", "readable", "reason", "message"}
            and ("message" not in row or type(row["message"]) is str and len(row["message"]) <= 300))


def _valid_timeline_content(page: Any) -> bool:
    if (type(page) is not dict or set(page) != {"entries", "total", "next_cursor"}
            or type(page["entries"]) is not list or len(page["entries"]) > 1000
            or type(page["total"]) is not int or page["total"] < 0):
        return False
    cursor = page["next_cursor"]
    if cursor is not None and (type(cursor) is not str or len(cursor) > 160
                               or _TIMELINE_CURSOR.fullmatch(cursor) is None):
        return False
    for row in page["entries"]:
        if (type(row) is not dict or not _valid_timeline_id(row.get("timeline"))
                or type(row.get("path")) is not list or not 1 <= len(row["path"]) <= 8
                or any(type(part) is not str and not (type(part) is int and part >= 0)
                       for part in row["path"])):
            return False
        if "value" in row and "text" not in row:
            if (set(row) - {"handles"} != {"timeline", "path", "value"}
                    or "handles" in row and row["handles"] is not None
                    and row["handles"] not in ("auto", "aligned", "free")):
                return False
        elif "text" in row and "value" not in row:
            if (set(row) != {"timeline", "path", "part", "of", "text"}
                    or type(row["part"]) is not int or type(row["of"]) is not int
                    or not 0 <= row["part"] < row["of"] or type(row["text"]) is not str):
                return False
        else:
            return False
    return True


def _valid_timeline_content_read(read: Any) -> bool:
    return (type(read) is dict and {"tool", "include", "paged"} <= set(read) <= {
                "tool", "include", "paged", "over_bound"}
            and read.get("tool") == "shader_get_asset_state" and read.get("include") == ["timelines"]
            and read.get("paged") is True
            and ("over_bound" not in read or read["over_bound"] is True))


def _valid_selection_fallback(value: Any) -> bool:
    """The selected timeline is missing or unreadable; the scene plays instead."""
    if (type(value) is not dict or not {"reason", "selected", "message"} <= set(value)
            or set(value) - {"reason", "selected", "message", "path", "member_reason"}
            or value.get("reason") != "missing_selected_timeline"
            or not _valid_timeline_id(value.get("selected"))
            or type(value.get("message")) is not str or not 1 <= len(value["message"]) <= 1024):
        return False
    if "path" in value and value["path"] != f"timelines/{value['selected']}.json":
        return False
    if "member_reason" in value and (type(value["member_reason"]) is not str
                                     or not 1 <= len(value["member_reason"]) <= 300):
        return False
    return True


def _valid_timeline_state(data: Mapping[str, Any]) -> bool:
    present = {key for key in _TIMELINE_STATE_FIELDS if key in data}
    if not present:
        return not ({"timeline_content", "timeline_content_read", "selection_fallback"} & data.keys())
    if present != set(_TIMELINE_STATE_FIELDS):
        return False
    timelines = data["timelines"]
    if (type(data["on"]) is not bool
            or data["selected"] is not None and not _valid_timeline_id(data["selected"])
            or type(timelines) is not list or len(timelines) > 128
            or not all(map(_valid_timeline_summary, timelines))
            or type(data["timeline_count"]) is not int or data["timeline_count"] != len(timelines)
            or type(data["key_count"]) is not int or data["key_count"] < 0
            or sum(row["key_count"] for row in timelines if row["readable"]) != data["key_count"]):
        return False
    if "timeline_content" in data and not _valid_timeline_content(data["timeline_content"]):
        return False
    if "timeline_content_read" in data and not _valid_timeline_content_read(data["timeline_content_read"]):
        return False
    return "selection_fallback" not in data or _valid_selection_fallback(data["selection_fallback"])


def _valid_shader_read_view(data: Mapping[str, Any]) -> bool:
    for field in ("range", "selected_range"):
        span = data.get(field)
        if span is not None and (type(span) is not dict or set(span) != {"start", "end"}
                or not all(_shader_exact_time(time) for time in span.values())
                or Fraction(span["start"]) >= Fraction(span["end"])):
            return False
    owner = data.get("range_owner")
    units = data.get("units", [])
    # Each key is a unit (8192 keys in the model budget) beside entries, drivers and parameters;
    # the 256 KiB reply bound stays the practical ceiling.
    return ((owner is None or type(owner) is str
             and (owner == "scene.json" or owner.startswith("timelines/") and _SHADER_MEMBER.fullmatch(owner)))
            and type(units) is list and len(units) <= _TIMELINE_UNITS_MAX
            and all(type(row) is dict and "address" in row and set(row) <= {"address", "human", "born", "placement"}
                    and _shader_address(row["address"]) and not _shader_retired_address(row["address"])
                    and all(_shader_generation(value) for key, value in row.items() if key != "address")
                    for row in units)
            and _valid_timeline_state(data))


def _valid_migration_row(row: Mapping[str, Any]) -> bool:
    return (row.get("migration_status") == "needs_update"
            and type(row.get("id")) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", row["id"]) is not None
            and type(row.get("name")) is str and 1 <= len(row["name"]) <= 256
            and type(row.get("reason")) is str and 1 <= len(row["reason"]) <= 300
            and row.get("base") is None)


def _valid_preset_row(row: Mapping[str, Any]) -> bool:
    preset_id = row.get("id")
    return (type(preset_id) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", preset_id) is not None
            and type(row.get("name")) is str and 1 <= len(row["name"]) <= 256
            and row.get("member") == f"presets/{preset_id}.json"
            and _creation_digest(row.get("preset_hash")))


# ── Audio (T8g.1): closed adapters over the native Audio preparation and edit doors ──────────
# Native validates every value and receipt. The proxy closes each object, checks identities and
# the MCP read budgets, and closes reply envelopes: no paths, media, private leases or full curves.
_AUDIO_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_AUDIO_REF = re.compile(r"[A-Za-z0-9_-]{16,128}")
_AUDIO_ID = re.compile(r"[a-z]+_[0-9a-f]{24}")
_AUDIO_MAX_POINTS = 128
_AUDIO_STEP = "Read shader_get_audio for the current owner witness and IDs, then send the documented fields."
_AUDIO_OWNER = frozenset({"kind", "origin", "shader_id", "expected_working_revision", "expected_document_hash",
                          "project_context_witness", "owner_generation"})
_AUDIO_TRIM = frozenset({"in_sample", "out_sample"})
_AUDIO_SHAPING = frozenset({"name", "output_min", "output_max"})


def _audio_time(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"num", "den"} and type(value["num"]) is str
            and type(value["den"]) is str and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", value["num"]) is not None
            and re.fullmatch(r"[1-9][0-9]{0,18}", value["den"]) is not None)


def _audio_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _audio_count(value: Any) -> bool:
    return type(value) is int and value >= 0


# Identity and bound checks on the fields the proxy closes; every other value is checked natively.
_AUDIO_VALUES: dict[str, Callable[[Any], bool]] = {
    **{key: lambda v: type(v) is str and _AUDIO_UUID.fullmatch(v) is not None for key in ("request_id", "demand_id")},
    **{key: lambda v: type(v) is str and _AUDIO_REF.fullmatch(v) is not None
       for key in ("receipt", "receipt_id", "curve_handle")},
    **{key: lambda v: type(v) is str and _AUDIO_ID.fullmatch(v) is not None
       for key in ("id", "track_id", "signal_id", "modulator_id", "resource_id")},
    "dependent_ids": lambda v: (type(v) is list and len(v) <= 256 and len(set(map(str, v))) == len(v)
                                and all(type(i) is str and _AUDIO_ID.fullmatch(i) for i in v)),
    "timeline_start": lambda v: _shader_exact_time(v, signed=False),
    **{key: _audio_time for key in ("time", "start", "end")},
    **{key: _audio_count for key in ("in_sample", "out_sample", "start_sample", "end_sample", "center_sample",
                                     "expected_working_revision", "owner_generation")},
    **{key: _audio_number for key in ("output_min", "output_max", "gain", "attack", "release")},
    "monitor_gain": lambda v: _audio_number(v) and 0 <= v <= 1,
    "muted": lambda v: type(v) is bool,
    "alias": lambda v: type(v) is str and "__" not in v and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", v) is not None,
    "name": lambda v: type(v) is str and 1 <= len(v) <= 128,
    "offset_ms": lambda v: type(v) is int and -1000 <= v <= 1000,
    "spectrum_history_ms": lambda v: v is None or type(v) is int and v in (1000, 2000, 4000, 8000),
    "kind": lambda v: type(v) is str,
    "origin": lambda v: v in {"builtin", "user", "project"},
    **{key: lambda v: type(v) is str and 1 <= len(v) <= 512 for key in ("shader_id", "project_context_witness")},
    "expected_document_hash": lambda v: type(v) is str and re.fullmatch(r"[0-9a-f]{64}", v) is not None,
    "path": lambda v: type(v) is str and 1 <= len(v) <= 4096 and not re.match(r"[A-Za-z][A-Za-z0-9+.-]+:", v),
}
# Closed variants: the value of the tag field selects alternative key sets (tag excluded).
_AUDIO_COMMANDS = {
    "attach_track": ({"receipt_id", "timeline_start"}, {"receipt_id", "timeline_start", *_AUDIO_TRIM}),
    "set_track": ({"track_id", "timeline_start"},
                  {"track_id", "timeline_start", *_AUDIO_TRIM, "monitor_gain", "muted"}),
    "replace_track": ({"track_id", "receipt_id", "timeline_start"},
                      {"track_id", "receipt_id", "timeline_start", *_AUDIO_TRIM}),
    "remove_track": ({"track_id", "dependent_ids"},),
    "create_signal": ({"receipt_id", "alias", *_AUDIO_SHAPING}, {"receipt_id", "alias", *_AUDIO_SHAPING, "spectrum_history_ms"}),
    # Shaping alone (no receipt_id) keeps the curve; spectrum_history rides only with a complete shaping.
    "edit_signal": ({"signal_id", "offset_ms"}, {"signal_id", "receipt_id"},
                    {"signal_id", "receipt_id", "modulator_id", *_AUDIO_SHAPING},
                    {"signal_id", "receipt_id", "modulator_id", *_AUDIO_SHAPING, "spectrum_history_ms"},
                    {"signal_id", "modulator_id", *_AUDIO_SHAPING},
                    {"signal_id", "modulator_id", *_AUDIO_SHAPING, "spectrum_history_ms"}),
    "create_set": ({"specs"},),
    "remove_signal": ({"signal_id", "dependent_ids"},),
}
_AUDIO_SOURCES = {"local_file": ({"path"},), "retained": ({"resource_id"},)}
_AUDIO_SELECTORS = {"time": ({"time"},), "window": ({"start", "end", "max_samples"},)}
_AUDIO_PREVIEWS = {"waveform": ({"receipt", "start_sample", "end_sample", "max_points"},),
                   "spectrum": ({"receipt", "center_sample"},), "data": ({"receipt", "start", "end", "max_points"},)}
_AUDIO_PREPARE_UNKNOWN = "Audio preparation outcome unknown; read audio_get_preparation with the original request_id."
_AUDIO_UNKNOWN_STEP = ("Read the outcome with the original request_id, or resend the same payload under the same "
                       "request_id; native replays it. Never use a new request_id.")


def _audio_details(exc: HextileClientError) -> Optional[dict]:
    """A native refusal's bounded details (for example alias_collision {track_id, aliases}); else None."""
    try:
        details = json.loads(exc.body or "")["detail"]["details"]
        size = len(json.dumps(details, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return None

    def scalar(value: Any) -> bool:
        return (type(value) is str and len(value) <= 128 and not _status_private_text(value)
                or type(value) in (int, bool) or type(value) is float and math.isfinite(value))

    if (type(details) is not dict or size > 4096 or len(details) > 16
            or any(type(key) is not str or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) is None
                   or not (scalar(value) or type(value) is list and len(value) <= 64 and all(map(scalar, value)))
                   for key, value in details.items())):
        return None
    return details


_AUDIO_SPEC = frozenset({"id", "track_id", "measurement", "gain", "attack", "release"})


def _audio_refused(message: str, next_step: str = _AUDIO_STEP, code: str = "invalid_arguments") -> HextileClientError:
    return HextileClientError(message, status_code=422, kind="other", code=code, next_step=next_step)


def _audio_closed(label: str, value: Any, required: set[str], optional: set[str] = frozenset(),
                  next_step: str = _AUDIO_STEP) -> dict:
    """Closed keys through the Wave B helper, then the identity/bound checks above."""
    _closed_argument_error(label, value, set(required), set(optional), next_step=next_step)
    for key, item in value.items():
        check = _AUDIO_VALUES.get(key)
        if check is not None and not check(item):
            raise _audio_refused(f"{label}: invalid {_refusal_names([key])}", next_step)
    return dict(value)


def _audio_variant(label: str, value: Any, tag: str, variants: Mapping[str, tuple], next_step: str) -> dict:
    """One closed tagged variant; a near miss names the fields of the closest variant."""
    if isinstance(value, Mapping) and tag not in value:
        _audio_closed(label, value, {tag, *set.intersection(*(set(s) for v in variants.values() for s in v))},
                      set().union(*(s for v in variants.values() for s in v)), next_step)
    if not isinstance(value, Mapping) or value.get(tag) not in variants:
        raise _audio_refused(f"{label}: {tag} must be one of " + ", ".join(variants), next_step)
    keys = set(value) - {tag}
    options = variants[value[tag]]
    shape = next((s for s in options if s == keys), None) or next(
        (s for s in sorted(options, key=len) if keys <= s), max(options, key=len))
    return _audio_closed(label, value, {tag, *shape}, set(), next_step)


def _audio_budget(value: Any, label: str) -> int:
    if type(value) is not int or value < 1:
        raise _audio_refused(f"{label} must be a positive integer", f"Request 1 to {_AUDIO_MAX_POINTS} {label}.")
    if value > _AUDIO_MAX_POINTS:
        raise _audio_refused(f"MCP reads at most {_AUDIO_MAX_POINTS} {label}",
                             f"Request at most {_AUDIO_MAX_POINTS} {label} and read again for the rest.", "budget")
    return value


def _audio_owner_request(label: str, args: Any, required: set[str], step: str, *, write: bool = True) -> dict:
    """A closed native envelope with the exact owner witness; writes require their caller request_id."""
    body = _audio_closed(label, args, {"owner", *required, *(("request_id",) if write else ())}, set(), step)
    body["owner"] = _audio_closed("Audio owner witness", body["owner"], set(_AUDIO_OWNER), set(),
                                  "Pass the owner witness shader_get_audio returns, unchanged.")
    if body["owner"]["kind"] != "shader":
        raise _audio_refused("Audio owner witness: kind must be shader")
    return {"schema": 1, **body}


def _audio_signal_spec(value: Any) -> dict:
    step = ("Pass the complete signal_spec: id, track_id, measurement, gain, attack, release, optional "
            "normalization (omit it: track for rms/band, fixed_full_scale otherwise), optional offset_ms "
            "(-1000..1000) and, for rolling only, optional window_s (0.5..30, default 4).")
    spec = _audio_closed("Audio signal_spec", value, set(_AUDIO_SPEC), {"normalization", "offset_ms", "window_s"},
                         step)
    if not isinstance(spec["measurement"], Mapping) or type(spec["measurement"].get("kind")) is not str:
        raise _audio_refused("Audio signal_spec: measurement must be a closed object with kind", step)
    # An omitted normalization is track for rms/band (the Audio UI's default), fixed_full_scale otherwise.
    spec.setdefault("normalization", "track" if spec["measurement"]["kind"] in ("rms", "band") else "fixed_full_scale")
    return spec


def _audio_reply(value: Any, keys: set[str] | frozenset[str], label: str, *, schema: int = 1) -> dict:
    """A closed reply within the 32 KiB MCP result budget; nonfinite numbers refuse."""
    try:
        size = len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError, UnicodeError, RecursionError):
        size = None
    if type(value) is dict and schema == 2 and not _current_shader_schema(value):
        raise _shader_format_refusal(reply=True)
    if type(value) is not dict or size is None or type(value.get("schema")) is not int or value["schema"] != schema or set(value) - keys:
        raise HextileClientError(f"Malformed Audio {label}", kind="other")
    if size > 32768:
        raise HextileClientError(f"Audio {label} exceeds the 32 KiB result limit", kind="other", code="budget",
                                 next_step="Request a smaller page, window or preview range.")
    return value


_AUDIO_RECEIPT = frozenset({"schema", "kind", "receipt_id", "request_id", "owner_generation", "source_generation",
                            "state", "progress", "error", "result"})
_AUDIO_RESULTS = {
    "resource": frozenset({"id", "kind", "display_name", "original_sha256", "original_ext", "canonical_sha256",
                           "pcm_profile", "sample_rate", "sample_count", "channels", "decoder", "parser_version",
                           "duration", "note_count", "row_count", "label_count", "columns"}),
    "analysis": frozenset({"resource_id", "canonical_sha256", "profile_id"}),
    "signal": frozenset({"signal_id", "resource_id", "canonical_sha256", "spec", "curve_sha256", "curve_handle",
                         "profile_id", "parser_version"}),
}


def _audio_receipt(value: Any, request_id: Optional[str] = None) -> dict:
    """Pending, ready, error and cancelled are real states; ready carries a result, never a ready zero."""
    receipt = _audio_reply(value, _AUDIO_RECEIPT, "preparation receipt")
    state, result, error, progress = (receipt.get(key) for key in ("state", "result", "error", "progress"))
    if (set(receipt) != _AUDIO_RECEIPT or receipt["kind"] not in _AUDIO_RESULTS
            or state not in {"pending", "ready", "error", "cancelled"}
            or not _AUDIO_VALUES["receipt_id"](receipt["receipt_id"])
            or not _AUDIO_VALUES["request_id"](receipt["request_id"])
            or request_id is not None and receipt["request_id"] != request_id
            or not all(_audio_count(receipt[key]) for key in ("owner_generation", "source_generation"))
            or progress is not None and not (_audio_number(progress) and 0 <= progress <= 1)
            or (state == "ready") != (result is not None) or (state == "error") != (error is not None)
            or result is not None and (type(result) is not dict or set(result) - _AUDIO_RESULTS[receipt["kind"]])
            or error is not None and (type(error) is not dict or set(error) != {"code", "message"})):
        raise HextileClientError("Malformed Audio preparation receipt", kind="other")
    return receipt


_AUDIO_PAGE = frozenset({"schema", "shader", "project_context_witness", "selector", "provenance", "owner", "base",
                         "entries", "total", "next_cursor", "suggestion"})
_AUDIO_ROWS = {
    "tracks": frozenset({"id", "kind", "name", "resource_id", "timeline_start", "in_sample", "out_sample", "monitor_gain",
                         "muted", "lane", "resource", "signal_ids"}),
    "signals": frozenset({"id", "track_id", "measurement", "gain", "attack", "release", "normalization",
                          "offset_ms", "window_s", "readiness", "modulators"}),
}
# Native agent_operations._RESOURCE_FIELDS: the source-free projection of a track's resource.
_AUDIO_TRACK_RESOURCE = frozenset({"kind", "name", "original_ext", "sample_rate", "sample_count", "channel_count",
                                   "pcm_profile", "parser_version", "duration", "note_count", "row_count",
                                   "label_count", "columns"})
_AUDIO_MODULATOR = frozenset({"id", "alias", "name", "on", "output_min", "output_max", "mapped_targets",
                              "interface"})
_SOUNDTRACK_KINDS = {"sound", "midi", "curve", "labels"}
# A Spectrum modulator's generated GLSL surface (public names only, never the hx... internals).
_AUDIO_INTERFACE = frozenset({"type", "names", "peak", "bands", "history", "units"})
_AUDIO_BAND_COUNTS = (8, 16, 31, 32, 64)  # native SPECTRUM_BAND_COUNTS


def _audio_unit_levels(levels: Any, count: int) -> bool:
    return (type(levels) is list and len(levels) == count and all(map(_audio_number, levels))
            and all(0 <= level <= 1 for level in levels))


def _audio_frame_ok(reply: Mapping[str, Any]) -> bool:
    """A ready Spectrum frame as native validate_signal_frame closes it: bands, [0,1] levels, peaks, u == max."""
    values, peaks = reply["values"], reply["peaks"]
    return (type(values) is list and len(values) in _AUDIO_BAND_COUNTS and _audio_unit_levels(values, len(values))
            and (peaks is None or _audio_unit_levels(peaks, len(values))) and reply["u"] == max(values))


def _audio_interface_ok(interface: Any) -> bool:
    """One Spectrum modulator's GLSL surface as the APP projects it: every key, typed, public names only."""
    if type(interface) is not dict or set(interface) != _AUDIO_INTERFACE:
        return False
    history, names = interface["history"], interface["names"]
    return (interface["type"] == "spectrum" and type(names) is list and bool(names)
            and all(type(name) is str and name and not name.startswith("hx") for name in names)
            and type(interface["peak"]) is bool and interface["bands"] in _AUDIO_BAND_COUNTS
            and type(interface["bands"]) is int and _audio_count(interface["units"])
            and (history is None or type(history) is dict and set(history) == {"length_ms", "rows", "spacing_ms"}
                 and _audio_count(history["length_ms"]) and _audio_count(history["rows"])
                 and _audio_number(history["spacing_ms"])))


_AUDIO_PROPOSAL = frozenset({"alias", "name", "output_min", "output_max", "signal_spec"})


def _audio_track_row(row: Mapping[str, Any]) -> bool:
    resource, kind = row.get("resource"), row.get("kind")
    if (type(kind) is not str or kind not in _SOUNDTRACK_KINDS
            or type(resource) is not dict or set(resource) - _AUDIO_TRACK_RESOURCE
            or resource.get("kind") != kind
            or not _shader_exact_time(row.get("timeline_start"), signed=False)):
        return False
    if kind != "sound":
        return not {"in_sample", "out_sample", "monitor_gain", "muted"} & row.keys() and _shader_exact_time(
            resource.get("duration"), signed=False)
    return type(resource.get("channel_count")) is int and resource["channel_count"] > 0


def _audio_page(value: Any, args: Mapping[str, Any], selector: str, limit: int) -> dict:
    page = _audio_reply(value, _AUDIO_PAGE, "page", schema=2)
    owner = page.get("owner")
    if (page.get("shader") != args["shader"] or page.get("project_context_witness") != args["project_context_witness"]
            or page.get("selector") != selector or page.get("provenance") not in {"saved", "mounted"}
            or type(owner) is not dict or set(owner) != _AUDIO_OWNER
            or owner.get("shader_id") != args["shader"]["shaderId"] or owner.get("origin") != args["shader"]["origin"]
            or "base" in page and not _reply_base(page["base"])):
        raise HextileClientError("Malformed Audio page", kind="other")
    if selector == "set_suggestion":
        suggestion = page.get("suggestion")
        if ({"entries", "total", "next_cursor"} & set(page) or type(suggestion) is not dict
                or set(suggestion) != {"track_id", "lane", "proposals", "modulator_slots", "available"}
                or type(suggestion["proposals"]) is not list or len(suggestion["proposals"]) != 4
                or any(type(row) is not dict or set(row) != _AUDIO_PROPOSAL for row in suggestion["proposals"])):
            raise HextileClientError("Malformed Audio page", kind="other")
        return page
    if "suggestion" in page or "total" not in page or "next_cursor" not in page:
        # An older APP returns every row: an explicit page must be honored, never sliced here.
        raise HextileClientError("Update 360 Hextile to read bounded Audio pages.", kind="unsupported",
                                 status_code=409)
    entries, cursor = page.get("entries"), page["next_cursor"]
    if (type(entries) is not list or len(entries) > limit or not _audio_count(page["total"])
            or any(type(row) is not dict or set(row) - _AUDIO_ROWS[selector]
                   or selector == "tracks" and not _audio_track_row(row)
                   or selector == "signals" and (type(row.get("modulators")) is not list or any(
                       type(mod) is not dict or set(mod) - _AUDIO_MODULATOR
                       or type(mod.get("mapped_targets")) is not list
                       or not all(map(_shader_channel, mod["mapped_targets"]))
                       or "interface" in mod and not _audio_interface_ok(mod["interface"])
                       for mod in row["modulators"]))
                   for row in entries)
            or cursor is not None and (type(cursor) is not str or not 1 <= len(cursor) <= 160 or not entries
                                       or cursor == args.get("cursor"))):
        raise HextileClientError("Malformed Audio page", kind="other")
    return page


_AUDIO_EDIT = frozenset({"schema", "request_id", "operation", "state", "save", "shader", "receipt", "base"})
_AUDIO_EDIT_RECEIPT = frozenset({"commit", "revision", "digest", "command", "track_id", "signal_ids",
                                 "modulator_ids", "aliases"})
_AUDIO_PREVIEW_REPLIES = {
    "waveform": frozenset({"schema", "canonical_sha256", "pcm_profile", "sample_rate", "start_sample", "end_sample",
                           "buckets"}),
    "spectrum": frozenset({"schema", "resource_id", "canonical_sha256", "profile_id", "center", "sample_rate",
                           "fft_size", "powers"}),
    "data": frozenset({"schema", "canonical_sha256", "kind", "parser_version", "buckets"}),
}
_AUDIO_SIGNAL_REPLIES = {
    "time": frozenset({"schema", "signal_id", "time", "source_generation", "curve_sha256", "state", "u"}),
    "window": frozenset({"schema", "signal_id", "resource_id", "canonical_sha256", "profile_id", "curve_sha256",
                         "source_generation", "spec", "offset_ms", "track", "sample_rate", "hop", "start", "end",
                         "rows", "neighbors"}),
}


_PACKAGE_CREDIT_KEYS = {"licenses_append", "contributor", "contribution", "record", "retained", "lineage", "text"}


def _credit_changes(value: Any) -> bool:
    return type(value) is dict and bool(value) and set(value) <= _PACKAGE_CREDIT_KEYS


def _valid_credit_distribution(distribution: Any) -> bool:
    """Legacy schema-1 summary, an opaque marker, or the live rights/code/original summary."""
    if type(distribution) is not dict:
        return False
    keys = set(distribution)
    legacy = {"schema", "rights", "source_hash", "original_sha256", "licenses_total"}
    if legacy <= keys:
        return (keys <= legacy | {"has_opaque_fields"} and distribution["schema"] == 1
                and distribution["rights"] in {"declared", "unresolved"}
                and _creation_digest(distribution["source_hash"])
                and (distribution["original_sha256"] is None or _creation_digest(distribution["original_sha256"]))
                and type(distribution["licenses_total"]) is int
                and 0 <= distribution["licenses_total"] <= 100000
                and ("has_opaque_fields" not in distribution or distribution["has_opaque_fields"] is True))
    if distribution == {"has_opaque_fields": True}:
        return True
    if keys == {"schema", "has_opaque_fields"}:
        return (type(distribution["schema"]) is int and distribution["schema"] > 0
                and distribution["has_opaque_fields"] is True)
    live = {"rights", "code", "original", "licenses_total"}
    if live <= keys <= live | {"has_opaque_fields"}:
        original = distribution["original"]
        return (distribution["rights"] in {"declared", "unresolved"}
                and _creation_digest(distribution["code"])
                and (original is None or _creation_digest(original))
                and type(distribution["licenses_total"]) is int
                and 0 <= distribution["licenses_total"] <= 100000
                and ("has_opaque_fields" not in distribution or distribution["has_opaque_fields"] is True))
    return False


def _valid_host_profile(value: Any) -> bool:
    if (type(value) is not dict or set(value) - {"source", "state", "automatic_credit", "profile", "frozen"}
            or value.get("source") not in {"local", "gallery", "none"}
            or value.get("state") not in {"available", "missing"}
            or type(value.get("automatic_credit")) is not bool):
        return False
    profile = value.get("profile")
    if profile is not None and (type(profile) is not dict
            or set(profile) - {"version", "name", "links", "bio", "avatar"}
            or profile.get("version") not in {1, 2}):
        return False
    return value.get("frozen") is None or type(value.get("frozen")) is dict


def validate_shader_doctor(operation: str, args: Mapping[str, Any]) -> None:
    """Validate the exact request identity before contacting the mounted Studio."""
    required = ({"request_id", "origin", "shader_id", "project_context_witness", "studio_surface_id"}
                if operation == "request" else {"request_id", "project_context_witness"})
    if not isinstance(args, Mapping) or set(args) != required:
        raise HextileClientError("Expected closed Shader Doctor arguments", kind="other", status_code=422)
    request_id = args["request_id"]
    try:
        valid_id = type(request_id) is str and str(uuid.UUID(request_id)) == request_id
    except (ValueError, AttributeError):
        valid_id = False
    if not valid_id or any(type(args[key]) is not str or not 1 <= len(args[key]) <= 256
                           for key in required - {"request_id"}):
        raise HextileClientError("Invalid Shader Doctor request identity", kind="other", status_code=422)
    if operation == "request" and (args["origin"] not in {"builtin", "user", "project"}
                                   or len(args["shader_id"]) > 128):
        raise HextileClientError("Invalid Shader Doctor shader identity", kind="other", status_code=422)


def _shader_address(value: Any) -> bool:
    """Member paths and channel addresses are each a single address step."""
    return (type(value) is list and 1 <= len(value) <= 8
            and all(type(part) is str and (
                (_PACKAGE_ADDRESS.fullmatch(part) is not None and part not in {".", ".."})
                or index == 0 and _SHADER_MEMBER.fullmatch(part) is not None
                or index == 2 and value[1] == "channels" and _SHADER_MEMBER.fullmatch(value[0]) is not None
                and _shader_channel(part)
            ) for index, part in enumerate(value))
            and (len(value) < 3 or value[1] != "channels" or not _SHADER_MEMBER.fullmatch(value[0])
                 or _shader_channel(value[2])))


def _shader_retired_address(address: Any) -> bool:
    if type(address) is not list or not address:
        return type(address) is str
    root = address[0]
    return (root in ("values", "drivers", "order", "timeline", "presets", "audio")
            or address[:2] == ["meta", "title"] or address[:2] == ["capture", "frame_rate"]
            or address[:2] == ["animation", "version"] or address[:2] == ["passes", "passes"]
            or root == "reframe" and len(address) > 2 and address[2] in ("pan", "tilt", "roll", "fov")
            or root == "parameters" and len(address) > 2 and address[2] in ("label", "control", "order", "option_labels")
            or root == "modulators" and len(address) > 2 and address[2] in ("label", "enabled", "input", "spectrum_history")
            or root == "controls" and len(address) > 1 and address[-1] in ("label", "channel")
            or type(root) is str and _SHADER_MEMBER.fullmatch(root) is not None and len(address) >= 3
            and address[1] == "channels" and not _shader_channel(address[2]))


def _shader_driver_refs(value: Any) -> bool:
    if type(value) is not dict or "expression" not in value:
        return True
    expression = value["expression"]
    if (type(expression) is not dict or set(expression) - {"formula", "refs"}
            or type(expression.get("formula")) is not str or type(expression.get("refs", {})) is not dict):
        return False
    for ref in expression.get("refs", {}).values():
        if type(ref) is not dict or len(ref) != 1:
            return False
        kind, target = next(iter(ref.items()))
        if kind in {"value", "curve"}:
            if not _shader_channel(target):
                return False
        elif kind in {"modulator", "control"}:
            if type(target) is not str or not _PACKAGE_ADDRESS.fullmatch(target):
                return False
        elif kind != "broken" or type(target) is not dict:
            return False
    return True


def _check_shader_member_edit(address: list[str], value: Any) -> None:
    root, field = address[0], address[-1]
    if root == "upgrade":
        raise HextileClientError("Shader upgrade evidence is read-only.", kind="other", status_code=422)
    member = _SHADER_MEMBER.fullmatch(root)
    if not member and root != "clock":
        if type(value) is dict and any(_shader_retired_address([*address, key]) for key in value):
            raise _shader_format_refusal()
        if root in {"playback", "capture"}:
            fps = value.get("fps") if type(value) is dict else value if field == "fps" else None
            if fps is not None and not _shader_fps(fps):
                raise _shader_format_refusal()
        if root in {"parameters", "modulators", "inputs", "reframe"} and len(address) == 1 and type(value) is dict:
            raise _shader_format_refusal()
        return
    if member:
        if field == "value" and _retired_shader_value(value):
            raise _shader_format_refusal()
        if field == "driver":
            _check_shader_entry(value)
        elif field == "channels" and type(value) is dict:
            _check_shader_channels(value)
        elif len(address) == 1 and type(value) is dict:
            if value.get("version") != 1 or {"values", "drivers"} & value.keys():
                raise _shader_format_refusal()
            _check_shader_channels(value.get("channels", {}))
            for key in ("range", "selected_range"):
                if key in value:
                    _check_shader_member_edit([root, key], value[key])
            if type(value.get("audio")) is dict:
                for track_id, clip in value["audio"].items():
                    _check_shader_member_edit([root, "audio", track_id], clip)
            if type(value.get("motion")) is dict and "range" in value["motion"]:
                _check_shader_member_edit([root, "motion", "range"], value["motion"]["range"])
    if value is None:
        return
    if field in {"range", "selected_range"}:
        times = (value.get("start"), value.get("end")) if type(value) is dict else (None, None)
    elif root == "clock" and address[1:] == ["anchor", "time"] or member and field in {"start", "end", "timeline_start"}:
        times = (value,)
    elif root == "clock" and field == "clock" and type(value) is dict and "anchor" in value:
        _check_shader_member_edit(["clock", "anchor"], value["anchor"])
        return
    elif root == "clock" and field == "anchor" or member and address[1:2] == ["audio"] and len(address) == 3:
        times = (value.get("time" if root == "clock" else "timeline_start"),) if type(value) is dict else (None,)
    else:
        times = ()
    for time in times:
        if isinstance(time, (dict, list, int, float)):
            raise _shader_format_refusal()
        if not _shader_exact_time(time, signed=field != "timeline_start" and address[1:2] != ["audio"]):
            raise HextileClientError("Expected a canonical exact time.", kind="other", status_code=422)


def _retired_shader_value(value: Any) -> bool:
    return (type(value) is dict and "srgb" in value
            or type(value) is list and any(type(stop) is dict and "srgb" in stop for stop in value))


def _check_shader_channels(channels: Any) -> None:
    if type(channels) is not dict or any(not _shader_channel(address) for address in channels):
        raise _shader_format_refusal()
    for entry in channels.values():
        _check_shader_entry(entry)


def _check_shader_entry(value: Any) -> None:
    if type(value) is not dict:
        return
    mappings = value.get("mappings", [])
    if (not _shader_driver_refs(value) or _retired_shader_value(value.get("value"))
            or type(mappings) is not list or any(type(mapping) is not dict
                or set(mapping) - {"id", "modulator", "control", "range", "add"} for mapping in mappings)):
        raise _shader_format_refusal()


def _shader_seen(value: Any) -> bool:
    """The pairs in this request. A unit no human has edited needs none."""
    return (type(value) is list and len(value) <= 256
            and all(type(row) is dict and set(row) == {"address", "human"}
                    and _shader_address(row["address"])
                    and _shader_generation(row["human"])
                    for row in value))


def _shader_lease(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"holder", "generation"}
            and value["holder"] in {"human", "agent"}
            and type(value["generation"]) is int and value["generation"] >= 0)


def _shader_package_edit(value: Any) -> bool:
    if type(value) is not dict or not _shader_address(value.get("address")):
        return False
    op = value.get("op")
    if op == "move":
        required = {"op", "address", "born", "placement", "before"}
        before = value.get("before")
        anchor = {"before_born", "before_placement"} if before is not None else set()
        return (len(value["address"]) >= 2 and set(value) == required | anchor
                and (before is None or type(before) is str and _PACKAGE_ADDRESS.fullmatch(before) is not None
                     and before not in {".", "..", value["address"][-1]})
                and all(_shader_generation(value[key]) for key in {"born", "placement"} | anchor))
    if op not in ("set", "create", "reshape", "delete") or set(value) - {"op", "address", "value", "born"}:
        return False
    return (("value" in value or op == "delete")
            and ("born" not in value or _shader_generation(value["born"])))


def _shader_gesture_edit(value: Any) -> bool:
    """A timeline gesture edit: op, address and value only; gestures never mix with unit edits."""
    return (type(value) is dict and set(value) == {"op", "address", "value"}
            and value["op"] in _SHADER_GESTURE_OPS
            and _shader_address(value["address"]) and not _shader_retired_address(value["address"])
            and type(value["value"]) is dict)


def validate_shader_workspace(operation: str, args: Mapping[str, Any]) -> None:
    """Closed admission for package open, register, the recorded read and shader_edit."""
    def refuse(message: str = "Expected closed Shader workspace arguments") -> None:
        raise HextileClientError(message, kind="other", status_code=422)

    if not isinstance(args, Mapping):
        refuse()
    shader_id, request_id = args.get("shader_id"), args.get("request_id")
    if type(shader_id) is not str or re.fullmatch(r"[A-Za-z0-9_-]+", shader_id) is None:
        refuse("shader_id must be letters, digits, underscore or hyphen")
    if type(request_id) is not str or not request_id or len(request_id) > 128:
        refuse("Expected a request_id")
    if operation in {"open", "get"}:
        if set(args) != {"shader_id", "request_id"}:
            missing = sorted({"shader_id", "request_id"} - set(args))
            unknown = sorted(set(args) - {"shader_id", "request_id"})
            parts = []
            if missing:
                parts.append("missing " + ", ".join(missing))
            if unknown:
                parts.append("unknown " + ", ".join(unknown))
            refuse("Open and get take only shader_id and request_id: " + "; ".join(parts))
        return
    if operation == "register":
        if not _current_shader_schema(args):
            raise _shader_format_refusal()
        if (set(args) - {"shader_id", "request_id", "schema", "digest", "lease", "seen"}
                or not {"digest", "lease"} <= set(args)):
            refuse("Register takes shader_id, request_id, digest, lease and optional seen")
        if type(args["digest"]) is not str or _WORKSPACE_DIGEST.fullmatch(args["digest"]) is None:
            refuse("Expected a sha256 package digest")
        if not _shader_lease(args["lease"]):
            refuse("Malformed code lease")
        _check_shader_seen(args)
        return
    if operation == "edit":
        if not _current_shader_schema(args):
            raise _shader_format_refusal()
        edits = args.get("edits")
        if type(edits) is list and any(type(row) is dict and _shader_retired_address(row.get("address")) for row in edits):
            raise _shader_format_refusal()
        gestures = (type(edits) is list
                    and any(type(row) is dict and row.get("op") in _SHADER_GESTURE_OPS for row in edits))
        if (set(args) - {"shader_id", "request_id", "schema", "edits", "lease", "seen", "expected_working_digest", "origin"}
                or type(edits) is not list or not 1 <= len(edits) <= 64
                or any(not (_shader_gesture_edit(row) if gestures else _shader_package_edit(row)) for row in edits)):
            refuse("shader_edit takes shader_id, request_id, 1 to 64 edits, and optional origin, lease, seen "
                   "and expected_working_digest")
        if "origin" in args and args["origin"] not in {"builtin", "user", "project"}:
            refuse("origin must be builtin, user or project")
        if not gestures:
            for row in edits:
                _check_shader_member_edit(row["address"], row.get("value"))
        if "lease" in args and not _shader_lease(args["lease"]):
            refuse("Malformed code lease")
        digest = args.get("expected_working_digest")
        if "expected_working_digest" in args and (type(digest) is not str or _WORKSPACE_DIGEST.fullmatch(digest) is None):
            refuse("Expected a sha256 expected_working_digest")
        if digest is None and any(row["address"][0] == "reframe" or
                                  len(row["address"]) >= 3 and row["address"][:2] == ["scene.json", "channels"]
                                  and row["address"][2].startswith("reframe/") for row in edits):
            refuse("Camera edits need expected_working_digest: send base.document_hash from the last "
                   "write reply or shader_get_asset_state")
        _check_shader_seen(args)
        return
    refuse()


def _check_shader_seen(args: Mapping[str, Any]) -> None:
    if "seen" not in args:
        return
    seen = args["seen"]
    if type(seen) is list and any(type(row) is dict and _shader_retired_address(row.get("address")) for row in seen):
        raise _shader_format_refusal()
    if not _shader_seen(seen):
        raise HextileClientError("Malformed seen evidence", kind="other", status_code=422)


def _layer_transport_unknown(exc: BaseException) -> bool:
    return isinstance(exc, http.client.HTTPException) or (
        isinstance(exc, HextileClientError) and exc.kind == "app_down"
    )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HextileClientError(RuntimeError):
    """HTTP or transport failure talking to the local backend."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        body: Optional[str] = None,
        kind: str = "http",
        receipt: Optional[Mapping[str, Any]] = None,
        code: Optional[str] = None,
        next_step: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body
        self.kind = kind  # app_down | upgrade | http | other | endpoint_unverified | unsupported_connectivity
        self.receipt = dict(receipt) if receipt is not None else None
        self.code = code
        self.next_step = next_step


_SHADER_SEQUENCE_REQUIRED = {
    "shader_ref", "project_context_witness", "working_revision", "document_hash",
    "source_hash", "idempotency_key", "name", "width", "height", "seed", "output",
}
_SHADER_SEQUENCE_SHORT_REQUIRED = {"name", "width", "height", "seed", "output"}
_SHADER_SEQUENCE_TIMING = frozenset({"start_time", "end_time", "frame_rate", "frame_count"})
_SHADER_SEQUENCE_OPTIONAL = {"resource_manifest_hash", "selected_resource_frames",
                             "supersampling", "folder_export", "publication_mode", "input_capture_id", "raster_policy",
                             "render_route", "saved_sequence", "video",
                             *_SHADER_SEQUENCE_TIMING, "scope", "timeline_id"}
_RENDER_ROUTE_NAMES = {
    "native", "webgl-raw-float", "webgl-display-native-encode",
    "webgl-browser-encode-desktop", "webgl-browser-encode-backend",
}
_BROWSER_ROUTES = {"webgl-browser-encode-desktop", "webgl-browser-encode-backend"}


def _checked_render_route(value: Any) -> bool:
    """Closed route record. Absent on the request means native and is not this object."""
    if type(value) is not dict or value.get("profile") != "shader-render-route/1":
        return False
    route = value.get("route")
    if route not in _RENDER_ROUTE_NAMES:
        return False
    browser = route in _BROWSER_ROUTES
    if set(value) != ({"profile", "route", "browser_codec"} if browser else {"profile", "route"}):
        return False
    if not browser:
        return True
    codec = value["browser_codec"]
    if type(codec) is not dict or codec.get("format") not in ("png", "jpeg", "exr"):
        return False
    if codec["format"] in ("png", "exr"):
        return set(codec) == {"format"}
    quality = codec.get("jpeg_quality")
    return (set(codec) == {"format", "jpeg_quality"} and type(quality) in (int, float)
            and not isinstance(quality, bool) and 0.50 <= float(quality) <= 1.00)


def _shader_folder_intent(value: Any) -> bool:
    """PNG, JPG, or EXR. JPG requires quality; PNG and EXR keep quality null."""
    if type(value) is not dict or not {"destination_folder", "format"} <= set(value) <= {
            "destination_folder", "format", "quality_if_jpg"}:
        return False
    folder, encoding, quality = value["destination_folder"], value["format"], value.get("quality_if_jpg")
    return (type(folder) is str and 1 <= len(folder) <= 4096 and _absolute_task_path(folder)
            and "\x00" not in folder
            and encoding in {"PNG", "JPG", "EXR"}
            and ((encoding == "JPG" and type(quality) is int and 1 <= quality <= 100)
                 or (encoding in {"PNG", "EXR"} and quality is None)))


_VIDEO_SOURCE_FORMATS = ("equirectangular", "fulldome", "fulldome_angular", "cubemap_cross", "flat")
_VIDEO_INTENT_KEYS = frozenset({"format", "codec", "encoder", "rate_control", "quality", "bitrate",
                                "loops", "keep_frames", "include_soundtrack", "advanced"})
_VIDEO_ADVANCED_KEYS = frozenset({"depth", "speed", "keyframe_interval_s", "audio_kbps", "soundtrack_limiter"})
_V1_VIDEO_ENCODERS = frozenset({"h264_nvenc", "hevc_nvenc", "libx264", "libx265"})
_VIDEO_PIXEL_FORMATS = frozenset({"yuv420p", "yuv420p10le", "p010le"})
_VIDEO_OPTION_REASONS = frozenset({"video_unavailable", "video_size_unsupported",
                                   "video_depth_unsupported", "video_encoder_unavailable"})
_VIDEO_OUTPUT_STATUSES = frozenset({"pending", "queued", "encoding", "verifying",
                                    "completed", "failed", "cancelled", "interrupted"})
_ENCODE_ID = re.compile(r"enc_[0-9a-f]{32}")


def _shader_number(value: Any, lo: float, hi: float) -> bool:
    return (type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi)


def _shader_video_intent(value: Any, folder: Any, mode: Any) -> bool:
    """The closed design §3 MP4 intent plus the direct JPG/PNG destination rule."""
    if type(value) is not dict or value.get("format") != "MP4" or set(value) - _VIDEO_INTENT_KEYS:
        return False
    if mode == "deferred" or type(folder) is not dict or folder.get("format") not in {"PNG", "JPG"}:
        return False
    codec = value.get("codec")
    if codec not in (None, "h264", "hevc") or value.get("encoder", "auto") not in {"auto", "gpu", "cpu"}:
        return False
    rate_control = value.get("rate_control", "quality")
    if rate_control not in {"quality", "bitrate"}:
        return False
    quality, bitrate = value.get("quality"), value.get("bitrate")
    if quality is not None:
        if (type(quality) is not dict or set(quality) - {"preset", "value"}
                or quality.get("preset", "high") not in {"standard", "high", "max"}):
            return False
        item = quality.get("value")
        if item is not None and (type(item) is not int or not 10 <= item <= 40):
            return False
    if bitrate is not None:
        if type(bitrate) is not dict or set(bitrate) - {"target_mbps", "max_mbps"}:
            return False
        for key, hi in (("target_mbps", 400), ("max_mbps", 800)):
            if key in bitrate and not _shader_number(bitrate[key], 1, hi):
                return False
        target = bitrate.get("target_mbps", 50)
        maximum = bitrate.get("max_mbps", target * 1.5)
        if maximum < target:  # design §3: max_mbps >= target_mbps (client-checked)
            return False
    # The inactive rate-control branch never travels (design §3).
    if rate_control == "quality" and bitrate is not None:
        return False
    if rate_control == "bitrate" and quality is not None:
        return False
    loops = value.get("loops", 1)
    if type(loops) is not int or not 1 <= loops <= 100:
        return False
    if "keep_frames" in value and type(value["keep_frames"]) is not bool:
        return False
    if "include_soundtrack" in value and value["include_soundtrack"] is not None \
            and type(value["include_soundtrack"]) is not bool:
        return False
    advanced = value.get("advanced")
    if advanced is not None:
        if type(advanced) is not dict or set(advanced) - _VIDEO_ADVANCED_KEYS:
            return False
        if advanced.get("depth", "8bit") not in {"8bit", "10bit"}:
            return False
        if advanced.get("speed", "balanced") not in {"fast", "balanced", "slow"}:
            return False
        if "keyframe_interval_s" in advanced and not _shader_number(advanced["keyframe_interval_s"], 0.5, 10):
            return False
        audio_kbps = advanced.get("audio_kbps", 256)
        if type(audio_kbps) is bool or audio_kbps not in {192, 256, 320}:
            return False
        if "soundtrack_limiter" in advanced and type(advanced["soundtrack_limiter"]) is not bool:
            return False
        # An explicit H.264 request cannot carry 10-bit (auto switches to HEVC).
        if codec == "h264" and advanced.get("depth", "8bit") == "10bit":
            return False
    return True


def _shader_video_options(value: Any) -> dict[str, Any] | None:
    """The per-size ``{codec} × {class} × {depth}`` availability block (design §4)."""
    if type(value) is not dict or set(value) != {"h264", "hevc"}:
        return None
    out: dict[str, Any] = {}
    for codec in ("h264", "hevc"):
        classes = value[codec]
        if type(classes) is not dict or set(classes) != {"gpu", "cpu"}:
            return None
        row: dict[str, Any] = {}
        for class_name in ("gpu", "cpu"):
            leaves = classes[class_name]
            if type(leaves) is not dict or set(leaves) != {"8bit", "10bit"}:
                return None
            safe: dict[str, Any] = {}
            for depth in ("8bit", "10bit"):
                leaf = leaves[depth]
                if (type(leaf) is dict and leaf.get("available") is True
                        and set(leaf) == {"available", "encoder"} and leaf["encoder"] in _V1_VIDEO_ENCODERS):
                    safe[depth] = {"available": True, "encoder": leaf["encoder"]}
                elif (type(leaf) is dict and leaf.get("available") is False
                        and set(leaf) == {"available", "reason"} and leaf["reason"] in _VIDEO_OPTION_REASONS):
                    safe[depth] = {"available": False, "reason": leaf["reason"]}
                else:
                    return None
            row[class_name] = safe
        out[codec] = row
    return out


def _shader_video_plan(value: Any) -> dict[str, Any] | None:
    """The bounded preflight/inspect ``video`` block (design §4, §8)."""
    required = {"format", "codec", "encoder", "encoder_class", "is_gpu", "pixel_format",
                "rate_control", "depth", "speed", "keyframe_interval_s", "audio_kbps",
                "soundtrack_limiter", "loops", "keep_frames", "include_soundtrack",
                "soundtrack", "soundtrack_tracks", "options", "frames_bytes",
                "video_bytes_estimate", "video_bytes_bound", "estimate_kind",
                "peak_bytes", "final_bytes"}
    if type(value) is not dict or not required <= set(value):
        return None
    if (value["format"] != "MP4" or value["codec"] not in {"h264", "hevc"}
            or value["encoder"] not in _V1_VIDEO_ENCODERS
            or value["encoder_class"] not in {"auto", "gpu", "cpu"}
            or type(value["is_gpu"]) is not bool
            or value["pixel_format"] not in _VIDEO_PIXEL_FORMATS
            or value["rate_control"] not in {"quality", "bitrate"}
            or value["depth"] not in {"8bit", "10bit"}
            or value["speed"] not in {"fast", "balanced", "slow"}
            or not _shader_number(value["keyframe_interval_s"], 0.5, 10)
            or type(value["audio_kbps"]) is not int or value["audio_kbps"] not in {192, 256, 320}
            or type(value["soundtrack_limiter"]) is not bool
            or type(value["loops"]) is not int or not 1 <= value["loops"] <= 100
            or type(value["keep_frames"]) is not bool
            or value["include_soundtrack"] is not None and type(value["include_soundtrack"]) is not bool
            or value["soundtrack"] not in {"none", "included"}
            or type(value["soundtrack_tracks"]) is not int or value["soundtrack_tracks"] < 0
            or value["estimate_kind"] not in {"bitrate", "heuristic"}):
        return None
    for key in ("frames_bytes", "video_bytes_estimate", "video_bytes_bound", "peak_bytes", "final_bytes"):
        if type(value[key]) is not int or value[key] < 0:
            return None
    options = _shader_video_options(value["options"])
    if options is None:
        return None
    out: dict[str, Any] = {
        "format": "MP4", "codec": value["codec"], "encoder": value["encoder"],
        "encoder_class": value["encoder_class"], "is_gpu": value["is_gpu"],
        "pixel_format": value["pixel_format"], "rate_control": value["rate_control"],
        "depth": value["depth"], "speed": value["speed"],
        "keyframe_interval_s": value["keyframe_interval_s"],
        "audio_kbps": value["audio_kbps"], "soundtrack_limiter": value["soundtrack_limiter"],
        "loops": value["loops"], "keep_frames": value["keep_frames"],
        "include_soundtrack": value["include_soundtrack"], "soundtrack": value["soundtrack"],
        "soundtrack_tracks": value["soundtrack_tracks"], "options": options,
        "frames_bytes": value["frames_bytes"], "video_bytes_estimate": value["video_bytes_estimate"],
        "video_bytes_bound": value["video_bytes_bound"], "estimate_kind": value["estimate_kind"],
        "peak_bytes": value["peak_bytes"], "final_bytes": value["final_bytes"],
    }
    if value["rate_control"] == "quality":
        quality = value.get("quality")
        if (type(quality) is not dict or set(quality) - {"preset", "value"}
                or quality.get("preset", "high") not in {"standard", "high", "max"}):
            return None
        item = quality.get("value")
        if item is not None and (type(item) is not int or not 10 <= item <= 40):
            return None
        out["quality"] = {"preset": quality.get("preset", "high"), "value": item}
    else:
        bitrate = value.get("bitrate")
        if (type(bitrate) is not dict or set(bitrate) != {"target_mbps", "max_mbps"}
                or not _shader_number(bitrate["target_mbps"], 1, 400)
                or not _shader_number(bitrate["max_mbps"], 1, 800)):
            return None
        out["bitrate"] = {"target_mbps": bitrate["target_mbps"], "max_mbps": bitrate["max_mbps"]}
    return out


def _playable_video(data: Mapping[str, Any]) -> bool | None:
    """Whether a finished MP4 of this rendered sequence can play now. Never its path."""
    if "playback_video" not in data:
        return None
    video = data["playback_video"]
    return isinstance(video, Mapping) and video.get("online") is True


def _shader_video_output(value: Any) -> dict[str, Any] | None:
    """Closed status projection of the Shader ``video_output`` record (design §5, §8)."""
    if type(value) is not dict or value.get("status") not in _VIDEO_OUTPUT_STATUSES:
        return None
    out: dict[str, Any] = {"status": value["status"]}
    if "encode_id" in value:
        if type(value["encode_id"]) is not str or _ENCODE_ID.fullmatch(value["encode_id"]) is None:
            return None
        out["encode_id"] = value["encode_id"]
    for key in ("frames_encoded", "total_frames"):
        if key in value:
            item = value[key]
            if type(item) is not int or not 0 <= item <= 2**53 - 1:
                return None
            out[key] = item
    if "loops" in value:
        if type(value["loops"]) is not int or not 1 <= value["loops"] <= 100:
            return None
        out["loops"] = value["loops"]
    if "codec" in value:
        if value["codec"] is not None and value["codec"] not in {"h264", "hevc"}:
            return None
        out["codec"] = value["codec"]
    if "encoder" in value:
        if value["encoder"] is not None and value["encoder"] not in _V1_VIDEO_ENCODERS:
            return None
        out["encoder"] = value["encoder"]
    for key, allowed in (("rate_control", {"quality", "bitrate"}), ("depth", {"8bit", "10bit"}),
                         ("soundtrack", {"none", "included"}),
                         ("frames_removal", {"none", "in_progress", "done"})):
        if key in value:
            if value[key] not in allowed:
                return None
            out[key] = value[key]
    if "file" in value:
        name = value["file"]
        if type(name) is not str or re.fullmatch(r"[A-Za-z0-9._ -]+\.mp4", name) is None or len(name) > 124:
            return None
        out["file"] = name
    tracks = value.get("soundtrack_tracks")
    if tracks is not None:
        if (type(tracks) is not dict or set(tracks) != {"mixed", "dropped"}
                or type(tracks["mixed"]) is not int or tracks["mixed"] < 0
                or type(tracks["dropped"]) is not int or tracks["dropped"] < 0):
            return None
        out["soundtrack_tracks"] = {"mixed": tracks["mixed"], "dropped": tracks["dropped"]}
    elif "soundtrack" in out and type(value.get("soundtrack_track_count")) is int \
            and value["soundtrack_track_count"] >= 0:
        # Older records carry the plan's track count only, so every listed track
        # is projected as mixed.
        out["soundtrack_tracks"] = {"mixed": value["soundtrack_track_count"], "dropped": 0}
    reason = value.get("reason", value.get("error_code"))
    if reason is not None:
        if type(reason) is not str or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", reason) is None:
            return None
        out["reason"] = reason
    return out


def _shader_loop_fit(value: Any) -> dict[str, Any] | None:
    """The exact-loop alternatives in a ``video_loop_inexact`` refusal detail (design §5b)."""
    if type(value) is not dict or not value or set(value) - {"shorter", "longer"}:
        return None
    out: dict[str, Any] = {}
    for slot in ("shorter", "longer"):
        if slot not in value:
            continue
        row = value[slot]
        if (type(row) is not dict or set(row) != {"frame_count", "duration", "seconds"}
                or type(row["frame_count"]) is not int or not 1 <= row["frame_count"] <= 2**53 - 1):
            return None
        duration = row["duration"]
        if (type(duration) is not dict or set(duration) != {"num", "den"}
                or any(type(duration[part]) is not str
                       or re.fullmatch(r"[1-9][0-9]{0,31}", duration[part]) is None
                       for part in ("num", "den"))):
            return None
        seconds = row["seconds"]
        if (type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0):
            return None
        out[slot] = {"frame_count": row["frame_count"],
                     "duration": {"num": duration["num"], "den": duration["den"]},
                     "seconds": seconds}
    return out or None


def _native_folder_intent(value: Any) -> bool:
    if type(value) is not dict or not {"destination_folder", "format"} <= set(value) <= {
            "destination_folder", "format", "quality_if_jpg"}:
        return False
    folder, encoding, quality = value["destination_folder"], value["format"], value.get("quality_if_jpg")
    return (type(folder) is str and 1 <= len(folder) <= 4096 and _absolute_task_path(folder)
            and "\x00" not in folder
            and encoding in {"PNG", "JPG"}
            and ((encoding == "JPG" and type(quality) is int and 1 <= quality <= 100)
                 or (encoding == "PNG" and quality is None)))


def _same_native_intent(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return (left["destination_folder"] == right["destination_folder"]
            and left["format"] == right["format"]
            and left.get("quality_if_jpg") == right.get("quality_if_jpg"))


def _native_observation(value: Any) -> dict[str, Any] | None:
    if type(value) is not dict or len(value) > 16:
        return None
    out: dict[str, Any] = {}
    for key, pattern in (("run_id", r"[0-9a-f]{32}"),
                         ("phase", r"[a-z][a-z_]{0,31}"),
                         ("attempt_id", r"attempt_[0-9a-f]{32}"),
                         ("observed_at", r"[0-9T:+.Z-]{10,48}")):
        item = value.get(key)
        if type(item) is str and re.fullmatch(pattern, item):
            out[key] = item
    for key in ("revision", "verified_cursor", "sample_count", "active_elapsed_ms",
                "phase_elapsed_ms", "checked_count", "check_total"):
        item = value.get(key)
        if type(item) is int and item >= 0:
            out[key] = item
    index = value.get("active_frame_index")
    if index is None and "active_frame_index" in value:
        out["active_frame_index"] = None
    elif type(index) is int and index >= 0:
        out["active_frame_index"] = index
    fraction = value.get("frame_fraction")
    if fraction is None and "frame_fraction" in value:
        out["frame_fraction"] = None
    elif type(fraction) in (int, float) and math.isfinite(fraction) and 0 <= fraction <= 1:
        out["frame_fraction"] = fraction
    durations = value.get("durations_ms")
    if type(durations) is list and len(durations) <= 8 and all(type(item) is int and item >= 0 for item in durations):
        out["durations_ms"] = list(durations)
    return out if "run_id" in out and "revision" in out and "phase" in out else None


def _native_sequence_fields(data: Mapping[str, Any]) -> dict[str, Any]:
    """Bounded native evidence common to both producers; missing old-peer fields stay absent."""
    out: dict[str, Any] = {}
    if 'display_processing' in data:
        output = data.get('output') if isinstance(data.get('output'), dict) else {}
        diameter = output.get('diameter') if output.get('projection') in ('fulldome', 'fulldome_angular') else None
        if not _valid_display_processing(data['display_processing'], width=diameter or data.get('width'), height=diameter or data.get('height')):
            raise HextileClientError('Invalid display processing receipt', kind='other')
        out['display_processing'] = dict(data['display_processing'])
    route = data.get('render_route')
    if _checked_render_route(route):
        out['render_route'] = {**route, **({'browser_codec': dict(route['browser_codec'])} if 'browser_codec' in route else {})}
    if type(data.get("producer")) is str and data["producer"] in {"shader", "fractal"}:
        out["producer"] = data["producer"]
    if type(data.get("name")) is str and len(data["name"]) <= 128:
        out["name"] = data["name"]
    source = data.get("shader_source") if data.get("producer") == "shader" else data.get("fractal_source")
    if type(source) is dict:
        safe_source: dict[str, Any] = {}
        if data.get("producer") == "shader":
            for key in ("origin", "id"):
                if type(source.get(key)) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", source[key]):
                    safe_source[key] = source[key]
            if type(source.get("working_revision")) is int and source["working_revision"] >= 1:
                safe_source["working_revision"] = source["working_revision"]
            for key in ("document_hash", "source_hash", "resource_manifest_hash", "render_identity"):
                if type(source.get(key)) is str and _WORKSPACE_DIGEST.fullmatch(source[key]):
                    safe_source[key] = source[key]
        else:
            if type(source.get("scene_id")) is str and re.fullmatch(r"scn_[0-9a-f]{8}", source["scene_id"]):
                safe_source["scene_id"] = source["scene_id"]
            for key in ("scene_revision", "document_hash", "render_identity"):
                if type(source.get(key)) is str and _WORKSPACE_DIGEST.fullmatch(source[key]):
                    safe_source[key] = source[key]
        if safe_source:
            out["source"] = safe_source
    if type(data.get("error")) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,127}", data["error"]):
        out["error"] = data["error"]
        # The APP may omit producer_state on a stopped sequence; the error code is the reliable signal.
        # A stop racing the last frame records completed plus stop_requested; that is not a stop.
        if (data["error"] == "stop_requested" and data.get("status") == "incomplete"
                and data.get("producer_state") in (None, "stopped")):
            out["stopped_by_user"] = True
    if type(data.get("ownership_live")) is bool:
        out["ownership_live"] = data["ownership_live"]
    for key in ("render_files_available", "storage_available"):
        if type(data.get(key)) is bool:
            out[key] = data[key]
    observation = _native_observation(data.get("render_observation"))
    if observation is not None:
        out["render_observation"] = observation
    if data.get("producer") == "shader" and "render_estimate" in data:
        estimate = data["render_estimate"]
        # Keep unavailable explicit, and never expose arbitrary nested fields.
        out["render_estimate"] = (dict(estimate) if _valid_render_estimate(estimate)
                                  and estimate["basis"] == "saved_frames" and estimate["includes_output"] else None)
    receipt = data.get("continuation_receipt")
    if type(receipt) is dict and len(receipt) <= 8:
        projected = {}
        for key in ("key", "request_hash", "inspection_fingerprint", "run_id", "mode"):
            value = receipt.get(key)
            pattern = (r"sha256:[0-9a-f]{64}" if key in {"request_hash", "inspection_fingerprint"}
                       else r"[0-9a-f]{32}" if key == "run_id"
                       else r"[a-z_]{1,32}" if key == "mode"
                       else r"[^\x00-\x1f]{1,128}")
            if type(value) is str and re.fullmatch(pattern, value):
                projected[key] = value
        if {"key", "request_hash", "inspection_fingerprint", "run_id"} <= set(projected):
            out["continuation_receipt"] = projected
    storage = data.get("storage")
    if type(storage) is dict and storage.get("layout") in {"direct", "legacy", "deferred"}:
        safe = {"layout": storage["layout"]}
        if storage.get("ownership") in {"generated", "borrowed"}:
            safe["ownership"] = storage["ownership"]
        encoding = storage.get("encoding")
        if type(encoding) is dict and encoding.get("format") in {"PNG", "JPG"}:
            safe["encoding"] = {"format": encoding["format"], "quality_if_jpg": encoding.get("quality_if_jpg")}
            if (encoding["format"] == "PNG" and type(encoding.get("png_compress_level")) is int
                    and encoding["png_compress_level"] in {0, 6}):
                safe["encoding"]["png_compress_level"] = encoding["png_compress_level"]
        out["storage"] = safe
    settings = data.get("accepted_settings")
    if type(settings) is dict and len(settings) <= 20:
        safe_settings: dict[str, Any] = {}
        for key in ("name", "quality"):
            if type(settings.get(key)) is str and len(settings[key]) <= 128:
                safe_settings[key] = settings[key]
        for key in ("frame_count", "width", "height", "seed", "source_width", "source_height",
                    "output_width", "output_height"):
            if type(settings.get(key)) is int and settings[key] >= 0:
                safe_settings[key] = settings[key]
        if type(settings.get("supersampling")) in (int, float) and math.isfinite(settings["supersampling"]):
            safe_settings["supersampling"] = settings["supersampling"]
        rate = settings.get("frame_rate")
        if type(rate) is dict and set(rate) == {"num", "den"} and all(type(rate[key]) is int and rate[key] > 0 for key in rate):
            safe_settings["frame_rate"] = dict(rate)
        for key in ("start_time", "end_time"):
            value = settings.get(key)
            if type(value) is dict and set(value) == {"num", "den"} and all(
                    type(value[part]) is str and re.fullmatch(r"[0-9]{1,32}", value[part]) for part in value):
                safe_settings[key] = dict(value)
        output = settings.get("output")
        if _valid_reframe_block(output):
            # The admitted frozen camera block; recovery never re-reads the document.
            safe_settings["output"] = json.loads(json.dumps(output))
        elif type(output) is dict and output.get("projection") in {"equirectangular", "fulldome", "fulldome_angular"}:
            projected = {"projection": output["projection"]}
            for key in ("diameter", "fov_deg", "pan", "tilt", "roll"):
                value = output.get(key)
                if type(value) in (int, float) and math.isfinite(value):
                    projected[key] = value
            if _valid_preservation(output) and "preserve_360" in output:
                projected["preserve_360"] = output["preserve_360"]
                if output.get("preserve_360") is True:
                    projected["preserve_360_profile"] = output.get("preserve_360_profile", "shader-dome-from-360/1")
            safe_settings["output"] = projected
        destination = settings.get("destination_intent")
        if _native_folder_intent(destination):
            safe_settings["destination_intent"] = {"format": destination["format"],
                                                    "quality_if_jpg": destination.get("quality_if_jpg")}
        # Shader recipe settings have no destination_intent. The frozen direct
        # storage encoding is authoritative; folder_export is the older fallback.
        encoding = data.get("storage", {}).get("encoding") if type(data.get("storage")) is dict else None
        format = encoding.get("format") if type(encoding) is dict else None
        if format not in ("PNG", "JPG"):
            folder = data.get("folder_export")
            format = folder.get("format") if type(folder) is dict else None
        policy = settings.get("raster_policy")
        if (data.get("producer") == "shader" and format in ("PNG", "JPG") and _valid_raster_policy(policy, format)
                and settings.get("raster_profiles") == _RASTER_PROFILES):
            safe_settings.update(raster_policy=dict(policy), raster_profiles=dict(_RASTER_PROFILES))
            if ("raster_execution" in data and _valid_raster_evidence({
                    "raster_policy": policy, "raster_execution": data["raster_execution"]}, format)):
                out["raster_execution"] = data["raster_execution"]
        # The admitted MP4 intent in request form, so the original request can be rebuilt.
        video = settings.get("video")
        if data.get("producer") == "shader" and _shader_video_intent(video, {"format": format}, None):
            safe_settings["video"] = json.loads(json.dumps(video))
        out["accepted_settings"] = safe_settings
    return out


_SHADER_DIFFERENCE_LABELS = {
    "shader_ref": "Shader", "source": "Shader source", "resources": "Resources",
    "appearance": "Appearance", "frame_rate": "Frame rate", "frame_count": "Frame count",
    "interval": "Time range", "dimensions": "Dimensions", "output": "Projection and framing",
    "seed": "Seed", "supersampling": "Supersampling", "encoding": "Encoding",
    "raster_policy": "Processing", "render_route": "Render pipeline", "inputs": "Captured inputs",
}


def _valid_saved_sequence(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"sequence_id", "recipe_hash"}
            and type(value["sequence_id"]) is str
            and re.fullmatch(r"seq_[0-9a-f]{32}", value["sequence_id"]) is not None
            and type(value["recipe_hash"]) is str
            and _WORKSPACE_DIGEST.fullmatch(value["recipe_hash"]) is not None)


def _public_shader_setting(value: Any, depth: int = 0) -> Any:
    """Bound settings without copying private source, input bytes or filesystem paths."""
    if depth > 4:
        raise ValueError("setting depth")
    if value is None or type(value) is bool:
        return value
    if type(value) in (int, float) and math.isfinite(value):
        return value
    if type(value) is str and len(value) <= 256 and (
            re.fullmatch(r"[A-Za-z0-9 _.:+-]{0,256}", value)
            or re.fullmatch(r"[a-z][a-z0-9-]*/[0-9]+", value)):
        return value
    if type(value) is list and len(value) <= 64:
        return [_public_shader_setting(item, depth + 1) for item in value]
    if type(value) is dict and len(value) <= 24 and all(
            type(key) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", key) for key in value):
        return {key: _public_shader_setting(item, depth + 1) for key, item in value.items()}
    raise ValueError("private or oversized setting")


def _shader_identity_difference(value: Any) -> Any:
    if value is None or type(value) is bool:
        return value
    if type(value) is str and _WORKSPACE_DIGEST.fullmatch(value):
        return value
    if type(value) is dict and len(value) <= 8 and all(
            key in {"source_hash", "document_hash", "resource_manifest_hash", "input_hash", "changed"}
            for key in value):
        return {key: _shader_identity_difference(item) for key, item in value.items()}
    raise ValueError("private identity detail")


def _shader_setting_difference(field: str, value: Any) -> Any:
    if value is None:
        return None
    keys = {
        'shader_ref': {'origin', 'id'}, 'frame_rate': {'num', 'den'},
        'output': {'projection', 'diameter', 'fov_deg', 'pan', 'tilt', 'roll', 'preserve_360', 'preserve_360_profile',
                   'camera_id', 'width', 'height', 'fit'},
        'encoding': {'format', 'quality_if_jpg'},
        'raster_policy': {'profile', 'processing', 'png_compress_level'},
        'render_route': {'profile', 'route', 'browser_codec'},
    }
    if field in keys and (type(value) is not dict or set(value) - keys[field]):
        raise ValueError('private setting detail')
    if field == 'shader_ref' and (set(value) != keys[field] or value.get('origin') not in {'user', 'project', 'builtin'}
            or type(value.get('id')) is not str or re.fullmatch(r'[A-Za-z0-9_-]{1,256}', value['id']) is None):
        raise ValueError('invalid Shader identity')
    if field == 'frame_rate' and (set(value) != keys[field] or any(type(item) is not int or item <= 0 for item in value.values())):
        raise ValueError('invalid frame rate')
    if field == 'output' and value.get('projection') == 'reframe':
        if not _valid_reframe_intent(value):
            raise ValueError('invalid output geometry')
        # Effective method: true and omitted are both Preserve 360°.
        value = {key: item for key, item in value.items() if (key, item) != ('preserve_360', True)}
    elif field == 'output' and (value.get('projection') not in {'equirectangular', 'fulldome', 'fulldome_angular'}
            or {'camera_id', 'width', 'height', 'fit'} & value.keys()
            or not _valid_preservation(value) or any(type(item) not in (int, float) for key, item in value.items()
                if key not in {'projection', 'preserve_360', 'preserve_360_profile'})):
        raise ValueError('invalid output geometry')
    if field == 'encoding' and not _shader_folder_intent({'destination_folder': 'C:/selected', **value}):
        raise ValueError('invalid encoding')
    if field == 'raster_policy' and not _valid_raster_policy(value, 'PNG' if 'png_compress_level' in value else 'JPG'):
        raise ValueError('invalid raster policy')
    if field == 'render_route' and not _checked_render_route(value):
        raise ValueError('invalid render route')
    if field in {'frame_count', 'seed', 'supersampling'} and type(value) not in (int, float):
        raise ValueError('invalid numeric setting')
    if field in {'interval', 'dimensions'} and (type(value) is not list or len(value) != 2):
        raise ValueError('invalid paired setting')
    if field == 'dimensions' and any(type(item) is not int or item <= 0 for item in value):
        raise ValueError('invalid dimensions')
    if field == 'interval' and any(type(item) is not dict or set(item) != {'num', 'den'} or any(
            type(part) not in (int, str) or re.fullmatch(r'[0-9]{1,32}', str(part)) is None
            for part in item.values()) for item in value):
        raise ValueError('invalid interval')
    return _public_shader_setting(value)


def project_shader_sequence_recovery(data: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if type(data.get("counts_verified")) is bool:
        out["counts_verified"] = data["counts_verified"]
    capabilities = data.get("capabilities")
    if type(capabilities) is dict:
        safe = {key: capabilities[key] for key in ("use_saved_settings", "start_over", "recover_start_over")
                if type(capabilities.get(key)) is bool}
        reason = capabilities.get("start_over_reason")
        if type(reason) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,127}", reason):
            safe["start_over_reason"] = reason
        out["capabilities"] = safe
    replacement = data.get('replacement')
    if (type(replacement) is dict and {'sequence_id', 'new_sequence_id', 'request_hash', 'phase'} <= set(replacement)
            and all(type(replacement[key]) is str and re.fullmatch(r'seq_[0-9a-f]{32}', replacement[key])
                    for key in ('sequence_id', 'new_sequence_id'))
            and type(replacement['request_hash']) is str and _WORKSPACE_DIGEST.fullmatch(replacement['request_hash'])
            and type(replacement['phase']) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,63}', replacement['phase'])):
        out['replacement'] = {key: replacement[key] for key in ('sequence_id', 'new_sequence_id', 'request_hash', 'phase')}
    rows = data.get("differences")
    if type(rows) is list and len(rows) <= len(_SHADER_DIFFERENCE_LABELS):
        safe = []
        for row in rows:
            if type(row) is not dict or row.get("field") not in _SHADER_DIFFERENCE_LABELS:
                continue
            try:
                project = (_shader_identity_difference if row["field"] in {
                    "source", "resources", "appearance", "inputs"} else
                    lambda value: _shader_setting_difference(row['field'], value))
                saved, current = project(row.get("saved")), project(row.get("current"))
                if row["field"] == "output" and saved == current:
                    continue
                safe.append({"field": row["field"], "label": _SHADER_DIFFERENCE_LABELS[row["field"]],
                             "saved": saved, "current": current})
            except (ValueError, OverflowError):
                continue
        out["differences"] = safe
    settings = data.get("saved_settings")
    if type(settings) is dict:
        allowed = (_SHADER_SEQUENCE_REQUIRED | _SHADER_SEQUENCE_OPTIONAL) - {
            "project_context_witness", "idempotency_key", "input_capture_id", "name"}
        candidate = {key: settings[key] for key in allowed & settings.keys()}
        for key in ("start_time", "end_time"):
            value = candidate.get(key)
            if type(value) is dict and set(value) == {"num", "den"} and all(
                    type(value[part]) is int and value[part] >= (0 if part == "num" else 1)
                    for part in value):
                candidate[key] = {part: str(value[part]) for part in value}
        folder = candidate.get("folder_export")
        if type(folder) is dict:
            candidate["folder_export"] = {key: folder[key] for key in ("format", "quality_if_jpg") if key in folder}
            candidate["folder_export"]["destination_folder"] = "C:/selected"
        candidate.update(project_context_witness="projection", idempotency_key="projection", name="Saved render")
        try:
            validate_shader_sequence_request(candidate)
        except HextileClientError:
            return out
        safe = {}
        for key in allowed & candidate.keys():
            value = candidate[key]
            if key == "folder_export" and type(value) is dict:
                value = {part: value[part] for part in ("format", "quality_if_jpg") if part in value}
            try:
                safe[key] = _public_shader_setting(value)
            except (ValueError, OverflowError):
                continue
        if _valid_saved_sequence(safe.get("saved_sequence")):
            out["saved_settings"] = safe
    video = _shader_video_plan(data.get("video"))
    if video is not None:
        out["video"] = video
    return out


def _native_inspection_result(data: Any, producer: str) -> dict[str, Any]:
    if type(data) is not dict or data.get("status") not in {
            "new", "unfinished", "completed", "unavailable", "conflict"}:
        raise HextileClientError("Invalid native destination inspection", kind="other")
    result: dict[str, Any] = {"status": data["status"]}
    if producer == "shader":
        result.update(project_shader_sequence_recovery(data))
    if type(data.get("code")) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,127}", data["code"]):
        result["code"] = data["code"]
    if producer == "shader" and _valid_reframe_summary(data.get("reframe")):
        result["reframe"] = data["reframe"]
    if data["status"] in {"new", "unavailable"} or data["status"] == "conflict" and "sequence_id" not in data:
        return result
    required = ("sequence_id", "producer", "render_identity", "recipe_hash", "destination_folder",
                "format", "frames_completed", "frame_count", "native_status", "publication_state",
                "inspection_fingerprint")
    if (not all(key in data for key in required) or data["producer"] != producer
            or type(data["sequence_id"]) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", data["sequence_id"]) is None
            or any(type(data[key]) is not str or _WORKSPACE_DIGEST.fullmatch(data[key]) is None
                   for key in ("render_identity", "recipe_hash", "inspection_fingerprint"))
            or not _absolute_task_path(data["destination_folder"])
            or len(data["destination_folder"]) > 4096
            or data["format"] not in ({"PNG", "JPG", "EXR"} if producer == "shader" else {"PNG", "JPG"})
            or any(type(data[key]) is not int or data[key] < 0 for key in ("frames_completed", "frame_count"))
            or data["frames_completed"] > data["frame_count"]
            or data["publication_state"] not in {"direct", "admitted", "not_admitted", "legacy"}
            or type(data["native_status"]) is not str or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", data["native_status"]) is None):
        raise HextileClientError("Invalid native destination inspection", kind="other")
    quality = data.get("quality_if_jpg")
    if (data["format"] == "JPG" and (type(quality) is not int or not 1 <= quality <= 100)
            or data["format"] in {"PNG", "EXR"} and quality is not None):
        raise HextileClientError("Invalid native destination encoding", kind="other")
    result.update({key: data[key] for key in required if key != "destination_folder"})
    result["quality_if_jpg"] = quality
    for key, pattern in (("attempt_id", r"attempt_[0-9a-f]{32}"),):
        if data.get(key) is None and key in data:
            result[key] = None
        elif type(data.get(key)) is str and re.fullmatch(pattern, data[key]):
            result[key] = data[key]
        elif key in data:
            raise HextileClientError("Invalid native destination attempt", kind="other")
    if data.get("attempt_revision") is None and "attempt_revision" in data:
        result["attempt_revision"] = None
    elif type(data.get("attempt_revision")) is int and data["attempt_revision"] >= 0:
        result["attempt_revision"] = data["attempt_revision"]
    elif "attempt_revision" in data:
        raise HextileClientError("Invalid native destination attempt revision", kind="other")
    if type(data.get("ownership_live")) is bool:
        result["ownership_live"] = data["ownership_live"]
    elif "ownership_live" in data:
        raise HextileClientError("Invalid native destination ownership", kind="other")
    # The caller keeps its immutable selected locator; never echo APP absolute paths.
    return result


def _flat_sequence_base(body: Any) -> Any:
    """Accept the nested base every other Shader write takes; the APP reads the flat fields."""
    if not isinstance(body, Mapping) or "base" not in body:
        return body
    base = body["base"]
    if not _reply_base(base):
        raise HextileClientError("base must be {kind:\"saved\", working_revision, document_hash, source_hash}",
                                 kind="other", status_code=422)
    flat = {key: value for key, value in body.items() if key != "base"}
    for key in ("working_revision", "document_hash", "source_hash"):
        if key in flat and flat[key] != base[key]:
            raise HextileClientError(f"{key} disagrees with base.{key}; send base alone", kind="other", status_code=422)
        flat[key] = base[key]
    return flat


def validate_shader_sequence_request(body: Mapping[str, Any], *, allow_short: bool = False) -> None:
    """Closed transport guard; APP remains authoritative for saved identity and resources.

    With ``allow_short`` the agent form may send shader {origin, shaderId} and leave out the saved
    hashes, the witness and the idempotency key; the answer's request is the full form.
    """
    def refuse() -> None:
        raise HextileClientError("Expected a closed saved-native Shader sequence request", kind="other", status_code=422)

    def integer(value: Any, lo: int, hi: int) -> bool:
        return type(value) is int and lo <= value <= hi

    def text(value: Any, maximum: int) -> bool:
        return type(value) is str and 1 <= len(value) <= maximum

    def digest(value: Any) -> bool:
        return type(value) is str and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None

    def rational(value: Any) -> Fraction:
        if (type(value) is not dict or set(value) != {"num", "den"}
                or any(type(value[key]) is not str or re.fullmatch(
                    r"(0|[1-9][0-9]{0,31})" if key == "num" else r"[1-9][0-9]{0,31}",
                    value[key]) is None for key in ("num", "den"))):
            refuse()
        result = Fraction(int(value["num"]), int(value["den"]))
        if result.denominator != int(value["den"]):
            refuse()
        return result

    if not isinstance(body, Mapping):
        refuse()
    extra = set(body) - _SHADER_SEQUENCE_REQUIRED - _SHADER_SEQUENCE_OPTIONAL
    if extra - {"shader"} or (extra and not allow_short):
        refuse()
    if "shader" in body:
        if not allow_short or "shader_ref" in body:
            refuse()
        shader = body["shader"]
        if (type(shader) is not dict or set(shader) != {"origin", "shaderId"}
                or shader["origin"] not in ("builtin", "user", "project")
                or type(shader["shaderId"]) is not str
                or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", shader["shaderId"]) is None):
            refuse()
    if allow_short:
        if not _SHADER_SEQUENCE_SHORT_REQUIRED <= set(body) or not {"shader", "shader_ref"} & set(body):
            refuse()
    elif not _SHADER_SEQUENCE_REQUIRED <= set(body):
        refuse()
    if "scope" in body and body["scope"] not in ("whole", "selected"):
        refuse()
    if "timeline_id" in body and not text(body["timeline_id"], 256):
        refuse()
    if "render_route" in body and not _checked_render_route(body["render_route"]):
        refuse()
    if "saved_sequence" in body and not _valid_saved_sequence(body["saved_sequence"]):
        refuse()
    mode = body.get("publication_mode")
    folder = body.get("folder_export")
    if mode is None and folder is None:
        raise HextileClientError(
            "Say where the frames go: folder_export {destination_folder, format, quality_if_jpg}. Ask the person for "
            "the folder when they did not name one. publication_mode \"deferred\" keeps the frames in the app instead.",
            kind="other", status_code=422)
    if (mode not in (None, "deferred")
            or (mode == "deferred") != (folder is None)
            or (folder is not None and not _shader_folder_intent(folder))):
        refuse()
    output = body.get("output")
    reframe = type(output) is dict and output.get("projection") == "reframe"
    if body.get("video") is not None and not _shader_video_intent(body["video"], folder, mode):
        refuse()
    if "raster_policy" in body and (mode == "deferred" or folder is None
            or not _valid_raster_policy(body["raster_policy"], folder["format"])):
        refuse()
    scale = body.get("supersampling", 1.0)
    if not _valid_shader_scale(scale):
        refuse()
    if "shader_ref" in body:
        ref = body["shader_ref"]
        if (type(ref) is not dict or set(ref) != {"origin", "id"}
                or ref["origin"] not in ("builtin", "user", "project")
                or type(ref["id"]) is not str or re.fullmatch(r"[a-zA-Z0-9_-]+", ref["id"]) is None):
            refuse()
    if (not text(body["name"], 128)
            or "project_context_witness" in body and not text(body["project_context_witness"], 256)
            or "idempotency_key" in body and not text(body["idempotency_key"], 128)
            or "working_revision" in body and not integer(body["working_revision"], 1, 2**63 - 1)
            or "document_hash" in body and not digest(body["document_hash"])
            or "source_hash" in body and not digest(body["source_hash"])):
        refuse()
    if "resource_manifest_hash" in body and body["resource_manifest_hash"] is not None and not digest(body["resource_manifest_hash"]):
        refuse()
    if 'input_capture_id' in body:
        try:
            if (type(body['input_capture_id']) is not str
                    or str(uuid.UUID(body['input_capture_id'])) != body['input_capture_id']
                    or uuid.UUID(body['input_capture_id']).version != 4):
                refuse()
        except (ValueError, AttributeError):
            refuse()
    frames = body.get("selected_resource_frames")
    if frames is not None:
        if type(frames) is not list:
            refuse()
        for frame in frames:
            if (type(frame) is not dict or set(frame) != {"slot_id", "frame_hash", "index", "width", "height"}
                    or not text(frame["slot_id"], 256) or not digest(frame["frame_hash"])
                    or not integer(frame["index"], 0, 2**31 - 1)
                    or not integer(frame["width"], 1, 2**31 - 1)
                    or not integer(frame["height"], 1, 2**31 - 1)):
                refuse()
    given_timing = _SHADER_SEQUENCE_TIMING & set(body)
    scope_given = "scope" in body
    if scope_given and given_timing:
        refuse()
    if not scope_given and given_timing:
        if "start_time" in body or "end_time" in body:
            if not {"start_time", "end_time", "frame_rate", "frame_count"} <= set(body):
                refuse()
            start, end = rational(body["start_time"]), rational(body["end_time"])
            frame_rate = body["frame_rate"]
            if (type(frame_rate) is not dict or set(frame_rate) != {"num", "den"}
                    or not integer(frame_rate["num"], 1, 1_000_000)
                    or not integer(frame_rate["den"], 1, 1_000_000)):
                refuse()
            fps = Fraction(frame_rate["num"], frame_rate["den"])
            if fps.denominator != frame_rate["den"] or fps < 1:
                refuse()
            count = (end - start) * fps
            expected_count = -(-count.numerator // count.denominator)
            # Exact count-versus-interval only; counts and extents need a safe representation,
            # never an agent-level total-frame cap.
            if (not 0 <= start < end <= 86400
                    or not integer(body["frame_count"], 1, 2**53 - 1)
                    or body["frame_count"] != expected_count):
                refuse()
        else:
            if not {"frame_rate", "frame_count"} <= set(body):
                refuse()
            frame_rate = body["frame_rate"]
            if (type(frame_rate) is not dict or set(frame_rate) != {"num", "den"}
                    or not integer(frame_rate["num"], 1, 1_000_000)
                    or not integer(frame_rate["den"], 1, 1_000_000)):
                refuse()
            fps = Fraction(frame_rate["num"], frame_rate["den"])
            if fps.denominator != frame_rate["den"] or fps < 1:
                refuse()
            if (not integer(body["frame_count"], 1, 2**53 - 1)
                    or Fraction(body["frame_count"], 1) / fps > 86400):
                refuse()
    if (not integer(body["seed"], 0, 2**32 - 1)
            # Reframe admits a 2-pixel width; equirect and Dome keep their minimum.
            or not integer(body["width"], 2 if reframe else 4, 2**53 - 1)
            or not integer(body["height"], 2, 2**53 - 1)):
        refuse()
    if type(output) is not dict or "projection" not in output:
        refuse()
    projection = output["projection"]
    if reframe:
        if (not _valid_reframe_intent(output)
                or body["width"] != output["width"] or body["height"] != output["height"]):
            refuse()
    elif projection == "equirectangular":
        if (set(output) != {"projection", "pan", "tilt", "roll"}
                or any(type(output[key]) not in (int, float) or output[key] != 0 for key in ("pan", "tilt", "roll"))
                or body["width"] != 2 * body["height"] or body["height"] % 2):
            refuse()
    elif projection in ("fulldome", "fulldome_angular"):
        if (set(output) - {"preserve_360", "preserve_360_profile"} != {"projection", "diameter", "fov_deg", "pan", "tilt", "roll"}
                or type(output["diameter"]) is not int or output["diameter"] < 2
                or not _valid_preservation(output)
                or body["width"] != output["diameter"] or body["height"] != output["diameter"]):
            refuse()
        for key, lo, hi in (("fov_deg", 10, 360), ("pan", -180, 180), ("tilt", -90, 90), ("roll", -180, 180)):
            value = output[key]
            if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
                refuse()
    else:
        refuse()


# Transport shape only. The APP store alone resolves references, checks domains/current ownership,
# and materializes a canonical candidate; this proxy never generates IDs or replays edits.
_DISCOVERY_MAX_BYTES = 256 * 1024
_CONFIG_MODEL_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
_PIPELINE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_DISCOVERY_DROP = object()
_DISCOVERY_DROP_KEYS = frozenset({
    "installed_root", "fixture_root", "token", "secret", "password",
    "credential", "credentials", "authorization", "cookie", "pixels",
    "raster", "authority", "api_key", "apikey", "license_key",
})
_DISCOVERY_TOKEN_VALUE = re.compile(
    r"(?i)(?:bearer\s+)?(?:sk-|hf_|ghp_|glpat-|xai-)[A-Za-z0-9_.-]{8,}"
)
_PROCESSOR_KEYS = frozenset({
    "mode_id", "display_name", "short_name", "type", "description", "icon",
    "release_channel", "product_surface", "fresh_admission", "fresh_admission_reason",
})


# A drive letter is one letter. The s:/ inside https:// is a scheme separator.
_EMBEDDED_WIN_DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]")
_EMBEDDED_FILE_URI = re.compile(r"(?i)file:(?://|\\\\|/|[A-Za-z]:)")
_DISCOVERY_ROUTE_ROOTS = ("create", "api", "render", "sequence", "shader", "fractal", "project")
# A slash starts an absolute path unless it continues a token, the second slash
# of http:// or https://, or a known route. A later locator still matches.
_EMBEDDED_POSIX = re.compile(
    r"(?i)(?<![A-Za-z0-9._~:-])(?<!https:/)(?<!http:/)"
    r"/(?!(?:" + "|".join(_DISCOVERY_ROUTE_ROOTS) + r")(?:/|[^A-Za-z0-9._~-]|$))[A-Za-z0-9._~-]"
)
_CONFIG_SCHEMA_MARKERS = frozenset({
    "type", "properties", "$ref", "$defs", "allOf", "anyOf", "oneOf",
    "enum", "const", "$schema", "items", "prefixItems",
})


def _discovery_filesystem_locator(value: str) -> bool:
    """Absolute filesystem locators, including those embedded in freeform text.

    Whole-string known routes (including query and hash) and relative ids stay.
    """
    if "\\\\" in value or value.lower().startswith("file:") or _EMBEDDED_FILE_URI.search(value):
        return True
    if _EMBEDDED_WIN_DRIVE.search(value) or _EMBEDDED_POSIX.search(value):
        return True
    return value.startswith("/") and not any(
        value == f"/{root}" or value.startswith((f"/{root}/", f"/{root}?", f"/{root}#"))
        for root in _DISCOVERY_ROUTE_ROOTS
    )


def _project_discovery_public(value: Any) -> Any:
    if type(value) is dict:
        projected = {}
        for key, child in value.items():
            if type(key) is not str or key.lower() in _DISCOVERY_DROP_KEYS:
                continue
            safe = _project_discovery_public(child)
            if safe is _DISCOVERY_DROP:
                continue
            projected[key] = safe
        return projected
    if type(value) is list:
        return [
            item for child in value
            if (item := _project_discovery_public(child)) is not _DISCOVERY_DROP
        ]
    if type(value) is str:
        if _discovery_filesystem_locator(value) or _DISCOVERY_TOKEN_VALUE.search(value):
            return _DISCOVERY_DROP
        return value
    if value is None or type(value) in (bool, int, float):
        return value
    return _DISCOVERY_DROP


def _valid_shader_connection(result: Any) -> bool:
    """The compact format-2 Shader view, with the existing stack identity."""
    required = {"schema", "view", "stack", "connected", "shader", "lease", "commit", "revision", "mcp_enabled"}
    optional = {"name", "writable", "project_context_witness", "studio_surface_id", "agent_open",
                "saved_base", "next", "preview", "reframe_active_camera_id", "workshops",
                "range", "selected_range", "range_owner", "units", "provenance", "inputs_away",
                *_TIMELINE_STATE_FIELDS, "timeline_content", "timeline_content_read"}
    if (type(result) is not dict or not required <= set(result) <= required | optional
            or not _current_shader_schema(result) or result["view"] != "shader" or result["stack"] != "v2"
            or type(result["connected"]) is not bool or type(result["mcp_enabled"]) is not bool):
        return False
    if not _valid_shader_read_view(result):
        return False
    if "inputs_away" in result and (type(result["inputs_away"]) is not list or not _small_json(result["inputs_away"], 65536)):
        return False
    if "timeline_content_read" in result:
        read = result["timeline_content_read"]
        if (type(read) is not dict or not {"tool", "include", "paged"} <= set(read) <= {
                "tool", "include", "paged", "over_bound"}
                or read.get("tool") != "shader_get_asset_state" or read.get("include") != ["timelines"]
                or read.get("paged") is not True
                or ("over_bound" in read and read["over_bound"] is not True)
                or not all(key in result for key in _TIMELINE_STATE_FIELDS)):
            return False
    elif "timeline_content" in result:
        return False
    if "workshops" in result:
        states = result["workshops"]
        if (type(states) is not dict
                or set(states) != {"render", "sequence", "shader", "fractal"}
                or any(type(state) is not str or state not in {"open", "closed"}
                       for state in states.values())):
            return False
    if "name" in result and result["name"] is not None and (
            type(result["name"]) is not str or not result["name"].strip()
            or len(result["name"]) > 256):
        return False
    if "writable" in result and type(result["writable"]) is not bool:
        return False
    if "reframe_active_camera_id" in result and (result.get("shader") is None
            or not _reframe_camera_id(result["reframe_active_camera_id"])):
        return False
    if "next" in result and (type(result["next"]) is not str or not 0 < len(result["next"]) <= 300):
        return False
    if "agent_open" in result and result["agent_open"] is not None:
        policy = result["agent_open"]
        if (type(policy) is not dict
                or not {"policy", "allow_force_open", "blocked_for_session"} <= set(policy)
                <= {"policy", "allow_force_open", "blocked_for_session", "allow_apply_credits"}
                or policy["policy"] not in {"ask", "always_allow", "never"}
                or type(policy["allow_force_open"]) is not bool
                or type(policy["blocked_for_session"]) is not bool
                or type(policy.get("allow_apply_credits", False)) is not bool):
            return False
    if "saved_base" in result and result["saved_base"] is not None:
        saved = result["saved_base"]
        if (type(saved) is not dict
                or set(saved) != {"kind", "working_revision", "document_hash", "source_hash"}
                or saved["kind"] != "saved" or type(saved["working_revision"]) is not int
                or saved["working_revision"] < 1
                or type(saved["document_hash"]) is not str
                or _WORKSPACE_DIGEST.fullmatch(saved["document_hash"]) is None
                or type(saved["source_hash"]) is not str
                or _WORKSPACE_DIGEST.fullmatch(saved["source_hash"]) is None):
            return False
    for key in ("project_context_witness", "studio_surface_id"):
        if key in result and result[key] is not None and (
                type(result[key]) is not str or not result[key].strip() or len(result[key]) > 256):
            return False
    shader = result["shader"]
    if shader is None:
        if result["lease"] is not None or result["commit"] is not None or result["revision"] is not None:
            return False
    elif type(shader) is not dict:
        return False
    else:
        keys = set(shader)
        if not keys <= {"origin", "shader_id", "shaderId"} or "origin" not in keys:
            return False
        if "shaderId" in keys and "shader_id" in keys and shader["shaderId"] != shader["shader_id"]:
            return False
        shader_id = shader.get("shaderId", shader.get("shader_id"))
        if ("shaderId" not in keys and "shader_id" not in keys
                or shader["origin"] not in {"builtin", "user", "project"}
                or type(shader_id) is not str
                or re.fullmatch(r"[A-Za-z0-9_-]+", shader_id) is None):
            return False
    lease = result["lease"]
    if lease is not None and not _shader_lease(lease):
        return False
    for key in ("commit", "revision"):
        if result[key] is not None and (type(result[key]) is not int or result[key] < 0):
            return False
    if "preview" in result and not _valid_workshop_preview(result):
        return False
    return True


def _valid_workshop_preview(context: dict) -> bool:
    preview = context["preview"]
    identity = {"working_revision", "document_hash", "source_hash"}
    if (type(preview) is not dict
            or set(preview) != identity | {"state", "studio_surface_id", "showing_previous", "diagnostics"}
            or not context["connected"] or context["shader"] is None
            or not isinstance(context.get("studio_surface_id"), str)
            or preview["studio_surface_id"] != context["studio_surface_id"]
            or type(preview["working_revision"]) is not int
            or type(context.get("saved_base")) is not dict
            or any(preview[key] != context["saved_base"].get(key) for key in identity)
            or preview["state"] not in ("pending", "compiled", "presented", "failed", "unknown")
            or type(preview["showing_previous"]) is not bool
            or (preview["showing_previous"] and preview["state"] in ("presented", "unknown"))):
        return False
    diagnostics = preview["diagnostics"]
    return (type(diagnostics) is list and len(diagnostics) <= 8
            and (not diagnostics or preview["state"] == "failed")
            and all(type(row) is dict and "message" in row and set(row) <= {"message", "file", "line", "column"}
                    and type(row["message"]) is str and 0 < len(row["message"]) <= 240
                    and ("file" not in row or type(row["file"]) is str and 0 < len(row["file"]) <= 160)
                    and all(type(row[key]) is int and 1 <= row[key] <= 2**31 - 1
                            for key in ("line", "column") if key in row)
                    for row in diagnostics))


def _discovery_malformed(message: str) -> HextileClientError:
    return HextileClientError(message, kind="other", status_code=502)


def _require_config_index(payload: Any) -> Any:
    """Names-only index. Extra native keys stay. Error objects do not pass."""
    models = payload.get("models") if type(payload) is dict else None
    if type(payload) is not dict or "error" in payload or type(models) is not list:
        raise _discovery_malformed("Config schema is malformed")
    if any(type(name) is not str or _CONFIG_MODEL_NAME.fullmatch(name) is None for name in models):
        raise _discovery_malformed("Config schema is malformed")
    return payload


def _require_config_page(payload: Any, model: str) -> Any:
    """Named Pydantic page. Markers are accepted; contents are not re-evaluated."""
    schema = payload.get("schema") if type(payload) is dict else None
    if (
        type(payload) is not dict
        or "error" in payload
        or payload.get("model") != model
        or type(schema) is not dict
        or "error" in schema
        or not (_CONFIG_SCHEMA_MARKERS & schema.keys())
    ):
        raise _discovery_malformed("Config schema is malformed")
    return payload


def _require_processor_ui_schema(payload: Any, pipeline_id: str) -> Any:
    """Native UI schema envelope. Dynamic tabs, fields, and conditions stay intact."""
    capabilities = payload.get("capabilities") if type(payload) is dict else None
    tabs = payload.get("tabs") if type(payload) is dict else None
    if (
        type(payload) is not dict
        or "error" in payload
        or payload.get("mode_id") != pipeline_id
        or type(payload.get("display_name")) is not str
        or not payload.get("display_name")
        or type(payload.get("type")) is not str
        or not payload.get("type")
        or type(capabilities) is not dict
        or type(tabs) is not list
    ):
        raise _discovery_malformed("Processor schema is malformed")
    for tab in tabs:
        fields = tab.get("fields") if type(tab) is dict else None
        if type(tab) is not dict or type(fields) is not list:
            raise _discovery_malformed("Processor schema is malformed")
        for field in fields:
            if type(field) is not dict or type(field.get("id")) is not str:
                raise _discovery_malformed("Processor schema is malformed")
            if "condition" in field and type(field.get("condition")) is not dict:
                raise _discovery_malformed("Processor schema is malformed")
    return payload


def _project_processor_list(value: Any) -> Any:
    """Identity and admission fields only. Does not invent rows."""
    if (
        type(value) is not dict
        or "error" in value
        or type(value.get("processors")) is not list
    ):
        raise HextileClientError("Processor list is malformed", kind="other", status_code=502)
    rows = []
    for row in value["processors"]:
        if type(row) is not dict or type(row.get("mode_id")) is not str:
            raise HextileClientError("Processor list is malformed", kind="other", status_code=502)
        safe = {}
        for key, child in row.items():
            if key not in _PROCESSOR_KEYS:
                continue
            if type(child) is str and (
                _discovery_filesystem_locator(child) or _DISCOVERY_TOKEN_VALUE.search(child)
            ):
                continue
            safe[key] = child
        if "mode_id" not in safe:
            raise HextileClientError("Processor list is malformed", kind="other", status_code=502)
        rows.append(safe)
    return {"processors": rows}


def _checked_plugin_catalog(value: Any) -> dict[str, Any]:
    packages = value.get("packages") if type(value) is dict else None
    if (
        type(value) is not dict
        or "error" in value
        or type(packages) is not list
        or any(type(row) is not dict for row in packages)
    ):
        raise HextileClientError("Plugin catalog is malformed", kind="other", status_code=502)
    return value


def _project_plugin_catalog(value: Any) -> Any:
    """Metadata, availability, dependencies, and operations. No private locators."""
    projected = _project_discovery_public(_checked_plugin_catalog(value))
    if type(projected) is not dict or type(projected.get("packages")) is not list:
        raise HextileClientError("Plugin catalog is malformed", kind="other", status_code=502)
    return projected


_PREFERENCE_BOOLS = (
    "mcp_enabled",
    "create_pattern_enabled",
    "create_360_lora_enabled",
    "create_outpaint_enabled",
    "create_fractal_enabled",
    "create_shader_enabled",
    "edit_sd15_enabled",
    "edit_sd21_enabled",
    "edit_sdxl_enabled",
    "edit_sd35_enabled",
    "edit_telestyle_enabled",
    "edit_z_image_enabled",
    "edit_qwen_image_enabled",
    "edit_flux2_klein_enabled",
    "edit_chroma_enabled",
    "edit_flux_schnell_enabled",
    "edit_reframe_enabled",
    "edit_offset_enabled",
    "edit_mirror_enabled",
    "edit_depinch_enabled",
    "edit_mobius_warp_enabled",
    "edit_kaleidoscope_enabled",
    "show_chat_icon",
    "open_folder_on_complete",
    "export_sequential_naming",
    "torch_compile_enabled",
    "sage_attention_enabled",
    "patterns_favorites_per_project",
    "post_process_favorites_per_project",
    "color_swatches_favorites_per_project",
    "worlds_favorites_per_project",
    "error_reporting_enabled",
    "telemetry_enabled",
    "hdr_import_rolloff",
    "shader_revision_thumbnails",
)
_PREFERENCE_ENUMS = {
    "vision_mode": frozenset({"auto", "resident", "on_demand"}),
    "navigate_to_render_on_start": frozenset({"none", "renders_list", "render_details"}),
    "torch_compile_mode": frozenset({"default", "reduce-overhead", "max-autotune"}),
    "sd35_quantization": frozenset({"none", "fp8", "nf4"}),
}
_PREFERENCE_STRINGS = frozenset({"default_pipeline", "export_filename_prefix"})
# Timeline Shift / Ctrl+Shift arrow jumps, in seconds.
_PREFERENCE_JUMPS = frozenset({"timeline_jump_s", "timeline_big_jump_s"})
_PREFERENCE_UPDATE_FIELDS = frozenset(
    (*_PREFERENCE_BOOLS, *_PREFERENCE_ENUMS, *_PREFERENCE_STRINGS, "tile_history_keep_n",
     "audio_monitor_latency_ms", *_PREFERENCE_JUMPS)
)
_STATUS_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
_CLEAR_ERROR_CODES = frozenset({"protected", "live_owner", "os_error"})
_SETTINGS_UNKNOWN = (
    "Preference update outcome is unknown. Reread the selected preferences. Do not replay the change."
)
_CACHE_UNKNOWN = (
    "Cache clear outcome is unknown. Rereading bucket status cannot prove this clear. Do not replay it."
)


def _status_private_text(value: str) -> bool:
    return bool(_discovery_filesystem_locator(value) or _DISCOVERY_TOKEN_VALUE.search(value))


def _finite_number(value: Any) -> bool:
    if type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _preference_value(key: str, value: Any, *, write: bool) -> Any:
    """Selected null is forwarded unchanged. Native ignores it and does not clear."""
    if write and value is None:
        return None
    if value is None:
        raise HextileClientError(f"{key} cannot be null", kind="other", status_code=422)
    if key in _PREFERENCE_BOOLS:
        if type(value) is not bool:
            raise HextileClientError(f"{key} must be a boolean", kind="other", status_code=422)
        return value
    if key in _PREFERENCE_ENUMS:
        if type(value) is not str or value not in _PREFERENCE_ENUMS[key]:
            raise HextileClientError(f"{key} is not a supported value", kind="other", status_code=422)
        return value
    if key in _PREFERENCE_STRINGS:
        if type(value) is not str or (key == "default_pipeline" and value == "") or _status_private_text(value):
            raise HextileClientError(f"{key} is not a supported value", kind="other", status_code=422)
        return value
    if key == "tile_history_keep_n":
        if type(value) is int and value >= 0:
            return value
        if value == "all" or (not write and type(value) is str and value and len(value) <= 32 and not _status_private_text(value)):
            return value
        raise HextileClientError("tile_history_keep_n is not a supported value", kind="other", status_code=422)
    if key == "audio_monitor_latency_ms":
        # Per-machine monitor latency: an integer 0..500 ms, never a document or frozen value.
        if type(value) is int and 0 <= value <= 500:
            return value
        raise HextileClientError("audio_monitor_latency_ms must be an integer from 0 to 500",
                                 kind="other", status_code=422)
    if key in _PREFERENCE_JUMPS:
        if _finite_number(value) and 0.1 <= value <= 600:
            return value
        raise HextileClientError(f"{key} must be a number of seconds from 0.1 to 600",
                                 kind="other", status_code=422)
    raise HextileClientError("Unexpected preference field", kind="other", status_code=422)


def _preference_changes(value: Any) -> dict[str, Any]:
    """Closed nonempty partial object. Selected null is forwarded, not a clear."""
    if type(value) is not dict or not value or not set(value) <= _PREFERENCE_UPDATE_FIELDS:
        raise HextileClientError(
            "changes must be a nonempty partial preferences object", kind="other", status_code=422,
        )
    return {key: _preference_value(key, item, write=True) for key, item in value.items()}


# Preferences an older APP peer may not have; it ignores them in a PATCH.
_NEWER_PREFERENCES = frozenset({
    "edit_reframe_enabled", "edit_offset_enabled", "edit_mirror_enabled", "edit_depinch_enabled",
    "edit_mobius_warp_enabled", "edit_kaleidoscope_enabled",
    "edit_sd21_enabled", "edit_sdxl_enabled", "edit_sd35_enabled",
    "edit_telestyle_enabled", "edit_z_image_enabled",
    "edit_qwen_image_enabled", "edit_flux2_klein_enabled",
    "edit_chroma_enabled", "edit_flux_schnell_enabled",
    *_PREFERENCE_JUMPS,
})


def _project_preferences(payload: Any, *, required_fields: Collection[str] = ()) -> dict[str, Any]:
    if type(payload) is not dict or "error" in payload:
        raise _discovery_malformed("Preferences are malformed")
    projected = {}
    for key in _PREFERENCE_UPDATE_FIELDS:
        if key not in payload:
            if key in _NEWER_PREFERENCES and key not in required_fields:
                continue  # Older APP peers still expose the existing preferences.
            raise _discovery_malformed("Preferences are malformed")
        try:
            projected[key] = _preference_value(key, payload[key], write=False)
        except HextileClientError as exc:
            raise _discovery_malformed("Preferences are malformed") from exc
    effective = payload.get("effective_default_pipeline")
    if type(effective) is not str or not effective or _status_private_text(effective):
        raise _discovery_malformed("Preferences are malformed")
    projected["effective_default_pipeline"] = effective
    return projected


_AGENT_PREFERENCES_MAX_BYTES = 64 * 1024
_AGENT_PREFERENCES_VERSION = "Update 360 Hextile to use agent preferences."
_AGENT_PREFERENCES_NEXT_STEP = "Update 360 Hextile, then retry."


def _project_agent_preferences(payload: Any) -> dict[str, Any]:
    """Agent-preferences file {content, revision, file_invalid?}. The file path never leaves APP."""
    if (type(payload) is not dict or type(payload.get("content")) is not dict
            or type(payload.get("revision")) is not str or not 1 <= len(payload["revision"]) <= 512):
        raise _discovery_malformed("Agent preferences are malformed")
    projected: dict[str, Any] = {"content": payload["content"], "revision": payload["revision"]}
    if "file_invalid" in payload:
        if type(payload["file_invalid"]) is not bool:
            raise _discovery_malformed("Agent preferences are malformed")
        projected["file_invalid"] = payload["file_invalid"]
    return projected


def _agent_preferences_refusal(exc: HextileClientError) -> HextileClientError:
    """A 404 means an older APP; typed save refusals pass through with code, message and recovery."""
    if exc.kind == "http" and exc.status_code == 404:
        return HextileClientError(_AGENT_PREFERENCES_VERSION, kind="unsupported", status_code=404,
                                  next_step=_AGENT_PREFERENCES_NEXT_STEP)
    try:
        parsed = json.loads(exc.body or "")
    except (ValueError, TypeError):
        parsed = None
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    code = detail.get("code") if type(detail) is dict else None
    if exc.kind != "http" or type(code) is not str or _REFUSAL_CODE.fullmatch(code) is None:
        return exc
    message = detail.get("message")
    message = message if type(message) is str and message.strip() and len(message) <= 500 else code
    next_step = detail.get("next_step")
    next_step = next_step if type(next_step) is str and next_step.strip() and len(next_step) <= 300 else None
    if code == "preferences_changed":
        content, revision = detail.get("content"), detail.get("revision")
        if type(content) is dict and type(revision) is str and revision:
            receipt: dict[str, Any] = {"code": code, "message": message, "content": content, "revision": revision}
            if next_step:
                receipt["next_step"] = next_step
            error = HextileClientError(
                message, status_code=exc.status_code, kind="http", code=code, receipt=receipt,
                next_step=next_step or "Merge your change into this content and save once more with this revision.",
            )
            error.recovery_values = {"content": content, "revision": revision}
            return error
    elif code == "preferences_file_busy":
        next_step = next_step or "Close the agent-preferences file in the other program and try again."
    elif code == "preferences_invalid":
        next_step = next_step or "Fix the content (over 4 KB: prune or merge entries) and save again."
    receipt = {"code": code, "message": message}
    if next_step:
        receipt["next_step"] = next_step
    return HextileClientError(message, status_code=exc.status_code, kind="http", code=code,
                              receipt=receipt, next_step=next_step)


def _project_bucket(row: Any) -> dict[str, Any]:
    name = row.get("name") if type(row) is dict else None
    if type(name) is not str or _STATUS_TOKEN.fullmatch(name) is None:
        raise _discovery_malformed("Cache bucket is malformed")
    display = row.get("display_name")
    protection = row.get("protection")
    count = row.get("file_count")
    size = row.get("size_mb")
    if (
        type(display) is not str or not display or len(display) > 128 or _status_private_text(display)
        or type(protection) is not str or protection not in {"disposable", "protected", "mixed"}
        or type(count) is not int or count < 0
        or not _finite_number(size) or size < 0
    ):
        raise _discovery_malformed("Cache bucket is malformed")
    return {
        "name": name,
        "display_name": display,
        "size_mb": size,
        "file_count": count,
        "protection": protection,
    }


def _project_storage_summary(payload: Any) -> dict[str, Any]:
    disk = payload.get("disk") if type(payload) is dict else None
    classes = payload.get("classes") if type(payload) is dict else None
    if type(payload) is not dict or "error" in payload or type(disk) is not dict or type(classes) is not list:
        raise _discovery_malformed("Storage summary is malformed")
    free_gb, total_gb = disk.get("free_gb"), disk.get("total_gb")
    flags = ("is_default", "output_folder_is_default", "configured_root_available", "fallback_active")
    if not _finite_number(free_gb) or free_gb < 0 or not _finite_number(total_gb) or total_gb < 0:
        raise _discovery_malformed("Storage summary is malformed")
    if any(type(payload.get(key)) is not bool for key in flags):
        raise _discovery_malformed("Storage summary is malformed")
    projected_classes = []
    for row in classes:
        if type(row) is not dict:
            raise _discovery_malformed("Storage summary is malformed")
        bucket = _project_bucket(row)
        location = row.get("location")
        relocatable = row.get("relocatable")
        if type(location) is not str or location not in {"root", "external"} or type(relocatable) is not bool:
            raise _discovery_malformed("Storage summary is malformed")
        item = {**bucket, "relocatable": relocatable, "location": location}
        if "children" in row and row["children"] is not None:
            children = row["children"]
            if type(children) is not list:
                raise _discovery_malformed("Storage summary is malformed")
            item["children"] = [_project_bucket(child) for child in children]
        projected_classes.append(item)
    return {
        "disk": {"free_gb": free_gb, "total_gb": total_gb},
        "is_default": payload["is_default"],
        "output_folder_is_default": payload["output_folder_is_default"],
        "configured_root_available": payload["configured_root_available"],
        "fallback_active": payload["fallback_active"],
        "classes": projected_classes,
    }


def _project_cache_buckets(payload: Any) -> dict[str, Any]:
    buckets = payload.get("buckets") if type(payload) is dict else None
    total = payload.get("total_size_mb") if type(payload) is dict else None
    if type(payload) is not dict or "error" in payload or type(buckets) is not list or not _finite_number(total) or total < 0:
        raise _discovery_malformed("Cache buckets are malformed")
    return {"buckets": [_project_bucket(row) for row in buckets], "total_size_mb": total}


# Unstructured clear text is discarded whole. Parsing it leaks private path components.
_LEGACY_CLEAR_REPORTED = "Cache clear reported an error; private details omitted."


def _project_clear_result(payload: Any) -> dict[str, Any]:
    cleared = payload.get("cleared") if type(payload) is dict else None
    skipped = payload.get("skipped_protected") if type(payload) is dict else None
    raw_errors = payload.get("errors") if type(payload) is dict else None
    if (
        type(payload) is not dict or "error" in payload
        or type(cleared) is not list or type(skipped) is not list or type(raw_errors) is not list
        or any(type(name) is not str or _STATUS_TOKEN.fullmatch(name) is None for name in (*cleared, *skipped))
        or any(type(item) is not str for item in raw_errors)
    ):
        raise _discovery_malformed("Cache clear result is malformed")
    details = payload.get("error_details", [])
    if type(details) is not list or len(details) > len(raw_errors):
        raise _discovery_malformed("Cache clear result is malformed")
    errors: list[dict[str, str]] = []
    for item in details:
        bucket = item.get("bucket") if type(item) is dict else None
        code = item.get("code") if type(item) is dict else None
        reason = item.get("reason") if type(item) is dict else None
        if (
            type(bucket) is not str or _STATUS_TOKEN.fullmatch(bucket) is None
            or type(code) is not str or code not in _CLEAR_ERROR_CODES
            or type(reason) is not str or not reason or len(reason) > 180 or _status_private_text(reason)
        ):
            raise _discovery_malformed("Cache clear result is malformed")
        errors.append({"bucket": bucket, "code": code, "reason": reason})
    for _item in raw_errors[len(errors):]:
        errors.append({"reported": _LEGACY_CLEAR_REPORTED})
    return {"cleared": list(cleared), "skipped_protected": list(skipped), "errors": errors}


def _project_license_status(payload: Any) -> dict[str, Any]:
    data = payload.get("data") if type(payload) is dict else None
    if type(payload) is not dict or payload.get("success") is not True or type(data) is not dict or "error" in data:
        raise _discovery_malformed("License status is malformed")
    required = ("activated", "tier", "dev_override", "access_state", "access_source", "features")
    if any(key not in data for key in required):
        raise _discovery_malformed("License status is malformed")
    tier, source, state = data["tier"], data["access_source"], data["access_state"]
    features = data["features"]

    def _public_token(value: Any, *, allow_none: bool) -> bool:
        if allow_none and value is None:
            return True
        return type(value) is str and bool(value) and len(value) <= 64 and not _status_private_text(value)

    if type(data["activated"]) is not bool or type(data["dev_override"]) is not bool:
        raise _discovery_malformed("License status is malformed")
    if not _public_token(tier, allow_none=True) or not _public_token(source, allow_none=True) or not _public_token(state, allow_none=False):
        raise _discovery_malformed("License status is malformed")
    if type(features) is not dict or type(features.get("sequences_enabled")) is not bool or type(features.get("max_activations")) is not int:
        raise _discovery_malformed("License status is malformed")
    projected_features: dict[str, Any] = {}
    for key, item in features.items():
        if type(key) is not str or key.lower() in _DISCOVERY_DROP_KEYS or _status_private_text(key):
            continue
        if type(item) is bool or type(item) is int or item is None:
            projected_features[key] = item
        elif type(item) is str and item and len(item) <= 64 and not _status_private_text(item):
            projected_features[key] = item
        else:
            raise _discovery_malformed("License status is malformed")
    if "sequences_enabled" not in projected_features or "max_activations" not in projected_features:
        raise _discovery_malformed("License status is malformed")
    projected: dict[str, Any] = {
        "activated": data["activated"],
        "tier": tier,
        "dev_override": data["dev_override"],
        "access_state": state,
        "access_source": source,
        "features": projected_features,
    }
    optional_bool = ("machine_changed", "online_validated")
    optional_count = ("activation_count", "activation_limit")
    for key in optional_bool:
        if key not in data:
            continue
        if type(data[key]) is not bool:
            raise _discovery_malformed("License status is malformed")
        projected[key] = data[key]
    for key in optional_count:
        if key not in data:
            continue
        if data[key] is not None and (type(data[key]) is not int or data[key] < 0):
            raise _discovery_malformed("License status is malformed")
        projected[key] = data[key]
    if "last_killswitch_check" in data:
        stamp = data["last_killswitch_check"]
        if stamp is not None and (type(stamp) is not str or len(stamp) > 64 or _status_private_text(stamp)):
            raise _discovery_malformed("License status is malformed")
        projected["last_killswitch_check"] = stamp
    return projected


_REFUSAL_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_REFUSAL_FIELD = re.compile(r"\$[A-Za-z0-9_.\[\]]{0,159}")


def _refusal_text(value: Any, limit: int) -> Optional[str]:
    if type(value) is not str or not value or len(value) > limit or _status_private_text(value):
        return None
    if ":\\" in value or value.startswith("\\\\") or "\n" in value:
        return None
    return value


def workspace_unknown_receipt() -> dict:
    return {
        "code": "outcome_unknown",
        "message": "The workspace result is unknown.",
        "accepted": False,
        "files_preserved": True,
        "retry_unchanged": False,
        "next_action": "rediscover_current_authority",
        "recovery": "Rediscover the current attachment before another attempt. Do not assume nothing changed.",
    }


def workspace_refusal(detail: Any) -> Optional[dict]:
    """Bounded store/API refusal. English text is not the contract."""
    if type(detail) is not dict:
        return None
    code = detail.get("code")
    if type(code) is not str or _REFUSAL_CODE.fullmatch(code) is None:
        return None
    projected: dict[str, Any] = {"code": code}
    message = _refusal_text(detail.get("message"), 300)
    recovery = _refusal_text(detail.get("recovery"), 400)
    action = _refusal_text(detail.get("next_action"), 80)
    if message:
        projected["message"] = message
    next_step = _refusal_text(detail.get("next_step"), 300)
    if next_step:
        projected["next_step"] = next_step
    if recovery:
        projected["recovery"] = recovery
    if action and _REFUSAL_CODE.fullmatch(action):
        projected["next_action"] = action
    for key in ("accepted", "files_preserved", "retry_unchanged"):
        if type(detail.get(key)) is bool:
            projected[key] = detail[key]
    fields = detail.get("fields")
    if type(fields) is list:
        projected["fields"] = [item for item in fields if type(item) is str and _REFUSAL_FIELD.fullmatch(item)][:16]
    findings = detail.get("findings")
    if type(findings) is list:
        safe = []
        for item in findings[:16]:
            if type(item) is not dict:
                continue
            finding_code = item.get("code")
            field = item.get("field")
            finding_message = _refusal_text(item.get("message"), 300)
            if (type(finding_code) is not str or _REFUSAL_CODE.fullmatch(finding_code) is None
                    or type(field) is not str or _REFUSAL_FIELD.fullmatch(field) is None
                    or not finding_message):
                continue
            safe.append({"code": finding_code, "field": field, "message": finding_message})
        projected["findings"] = safe
    category = _refusal_text(detail.get("category"), 64)
    if category and _REFUSAL_CODE.fullmatch(category):
        projected["category"] = category
    rows = _refusal_diagnostics(detail.get("diagnostics"))
    if rows:
        projected["diagnostics"] = rows
    return projected


def _refusal_diagnostics(value: Any) -> list[dict]:
    """At most 20 located rows, in the shape register returns. Bad rows are dropped."""
    if type(value) is not list:
        return []
    rows: list[dict] = []
    for item in value:
        if len(rows) >= 20:
            break
        if type(item) is not dict:
            continue
        row: dict[str, Any] = {}
        for key, limit in (("code", 64), ("key", 128), ("path", 256), ("message", 300), ("file", 256), ("budget", 64)):
            if type(item.get(key)) is str:
                text = _refusal_text(item[key], limit)
                if text:
                    row[key] = text
        for key in ("line", "column"):
            if type(item.get(key)) is int and 0 <= item[key] <= 10_000_000:
                row[key] = item[key]
        if row:
            rows.append(row)
    return rows


def _safe_detail(body: Optional[str]) -> Optional[str]:
    if not body:
        return None
    try:
        parsed = json.loads(body)
    except ValueError:
        text = body.strip()
        if text and len(text) <= 180 and not _status_private_text(text):
            return text
        return None
    if type(parsed) is not dict:
        return None
    detail = parsed.get("detail")
    if type(detail) is dict:
        code = detail.get("code")
        if type(code) is str and code and len(code) <= 64 and not _status_private_text(code):
            return code
        return None
    if type(detail) is str and detail and len(detail) <= 180 and not _status_private_text(detail):
        return detail
    code = parsed.get("code")
    if type(code) is str and code and len(code) <= 64 and not _status_private_text(code):
        return code
    return None


def _public_status_error(exc: HextileClientError) -> HextileClientError:
    """Preserve the native status. Do not echo a private response body."""
    detail = _safe_detail(exc.body)
    status = exc.status_code
    if detail == "mcp_disabled":
        return HextileClientError(
            "MCP access is disabled in Settings", status_code=status or 403, kind="mcp_disabled",
        )
    if detail:
        return HextileClientError(detail, status_code=status, kind="http")
    if status:
        return HextileClientError(f"HTTP {status}", status_code=status, kind="http")
    return HextileClientError("Request failed", status_code=status, kind="http")


RENDER_TRANSFORM_ID_PATTERN = r"^[A-Za-z0-9_-]{1,128}$"
RENDER_TRANSFORM_NODE_ID_PATTERN = r"^[0-9a-f]{12}$"
RENDER_TRANSFORM_PAGE_SIZE = 20
RENDER_TRANSFORM_PAGE_MAX = 50
_RENDER_TRANSFORM_GRAPH_MAX_BYTES = 1024 * 1024
_RENDER_TRANSFORM_ACK_MAX_BYTES = 16 * 1024
_RENDER_TRANSFORM_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})?"
)
_MIRROR_MODES = ("fold", "reflect")
_MIRROR_DEFAULT_FORMAT = object()
_DEPINCH_PARAMS = ("pole", "strength", "curve", "radius")
_MOBIUS_WARP_NUMBER_FIELDS = ("yaw", "pitch", "zoom", "roll", "twist", "twist_reach", "twist_core")
_MOBIUS_WARP_CURVES = ("smooth", "linear", "soft", "sharp")
_MOBIUS_WARP_DEFAULTS = {
    "roll": 0, "twist": 0, "twist_reach": 0.5, "twist_curve": "smooth", "twist_core": 0,
}
_KALEIDOSCOPE_MODES = ("radial", "spherical")
_KALEIDOSCOPE_PRESETS = ("2_2_n", "2_3_3", "2_3_4", "2_3_5")
_KALEIDOSCOPE_SIGNED_ANGLES = ("aim_yaw", "phase", "source_angle")
_KALEIDOSCOPE_FIELDS = (
    "mode", "aim_pitch", *_KALEIDOSCOPE_SIGNED_ANGLES, "segments", "preset", "order_n",
)
_KALEIDOSCOPE_INACTIVE_SEGMENTS = 12
_KALEIDOSCOPE_INACTIVE_PRESET = "2_3_3"
_KALEIDOSCOPE_INACTIVE_ORDER = 6
_RenderTransform = Literal["offset", "mirror", "depinch", "mobius_warp", "kaleidoscope"]
_RENDER_TRANSFORMS_WITH_IMAGE_BAKE = ("depinch", "mobius_warp")
# These native edits commit final nodes whose parent is a same-graph node edge.
_RENDER_TRANSFORMS_WITH_NODE_PARENT = ("depinch", "mobius_warp", "kaleidoscope")
_RENDER_TRANSFORMS_REQUIRE_DISTINCT_CHILD = ("mobius_warp", "kaleidoscope")


def _render_transform_label(operation: _RenderTransform) -> str:
    return {"depinch": "De-Pinch", "mobius_warp": "Möbius Warp"}.get(operation, operation.capitalize())


def _render_transform_plural(operation: _RenderTransform) -> str:
    return f"{operation}es" if operation == "depinch" else f"{operation}s"


def _render_transform_id(value: Any, pattern: str = RENDER_TRANSFORM_ID_PATTERN) -> bool:
    return type(value) is str and re.fullmatch(pattern, value) is not None


def _render_transform_angle(value: Any) -> bool:
    # The native requests parse IEEE 754 doubles. Also reject JSON integers that overflow.
    return type(value) in {int, float} and -sys.float_info.max <= value <= sys.float_info.max


def _valid_depinch_params(pole: Any, strength: Any, curve: Any, radius: Any) -> bool:
    return (
        pole in ("north", "south")
        and _render_transform_angle(strength) and 0 <= strength <= 1
        and _render_transform_angle(curve) and curve >= 1
        and _render_transform_angle(radius) and 0 < radius <= 1
    )


def _valid_mobius_warp_params(params: dict[str, Any]) -> bool:
    return (
        all(_render_transform_angle(params.get(key)) for key in _MOBIUS_WARP_NUMBER_FIELDS)
        and params["zoom"] > 0
        and params.get("twist_curve") in _MOBIUS_WARP_CURVES
    )


def _legacy_mobius_warp_params(params: dict[str, Any]) -> dict[str, Any]:
    saved = {**_MOBIUS_WARP_DEFAULTS, **params}
    raw_curve = saved["twist_curve"]
    if _render_transform_angle(raw_curve):
        if params.get("twist_reach") is None:
            saved["twist_reach"] = raw_curve
        saved["twist_curve"] = "smooth"
    if saved["twist_reach"] is None:
        saved["twist_reach"] = _MOBIUS_WARP_DEFAULTS["twist_reach"]
    if saved["twist_core"] is None:
        saved["twist_core"] = _MOBIUS_WARP_DEFAULTS["twist_core"]
    return saved


def _normalize_saved_kaleidoscope_params(params: dict[str, Any]) -> dict[str, Any] | None:
    """Project historical graph values with the same semantics as native replay."""
    mode = params.get("mode")
    pitch = params.get("aim_pitch")
    if (
        mode not in _KALEIDOSCOPE_MODES
        or not _render_transform_angle(pitch) or not -90 <= pitch <= 90
        or not all(_render_transform_angle(params.get(key)) for key in _KALEIDOSCOPE_SIGNED_ANGLES)
    ):
        return None

    segments = _KALEIDOSCOPE_INACTIVE_SEGMENTS
    preset = _KALEIDOSCOPE_INACTIVE_PRESET
    order_n = _KALEIDOSCOPE_INACTIVE_ORDER
    if mode == "radial":
        segments = params.get("segments")
        if type(segments) is not int or not 4 <= segments <= 48 or segments % 2:
            return None
    else:
        preset = params.get("preset")
        if preset not in _KALEIDOSCOPE_PRESETS:
            return None
        if preset == "2_2_n":
            order_n = params.get("order_n")
            if type(order_n) is not int or not 2 <= order_n <= 24:
                return None

    angles = {}
    for key in _KALEIDOSCOPE_SIGNED_ANGLES:
        angle = params[key] % 360.0
        angles[key] = angle - 360.0 if angle > 180.0 else angle
    return {
        "mode": mode, "aim_pitch": pitch, **angles,
        "segments": segments, "preset": preset, "order_n": order_n,
    }


def _render_transform_dimensions(value: Any) -> bool:
    return all(type(value.get(key)) is int and value[key] > 0 for key in ("width", "height"))


def _render_transform_refusal(exc: HextileClientError, operation: _RenderTransform) -> HextileClientError:
    if exc.kind in {ENDPOINT_UNVERIFIED, UNSUPPORTED_CONNECTIVITY}:
        return exc
    label = _render_transform_label(operation)
    detail = _safe_detail(exc.body)
    status = exc.status_code
    native_refusals = {
        "license_required": f"Activate a license to apply {label}.",
        "license_revalidation_required": f"Revalidate the APP license before applying {label}.",
        "feature_not_licensed": "The APP license does not include this operation.",
        "mcp_disabled": "MCP access is disabled in Settings.",
        "plugin_operation_unavailable": f"{label} is unavailable. Check get_plugin_catalog for its availability.",
    }
    http_refusals = {
        401: (f"{operation}_forbidden", f"The APP did not authorize this {label} request."),
        402: ("license_required", f"Check the APP license before applying {label}."),
        404: (f"{operation}_source_unavailable", f"The render, source node, or {label} route is unavailable."),
        409: (f"{operation}_conflict", "The APP could not use this source now. Check the render and GPU activity."),
        422: (f"{operation}_invalid_request", f"The APP refused the {label} request as invalid."),
    }
    http_refusals[403] = http_refusals[401]
    if detail in native_refusals:
        code, message = detail, native_refusals[detail]
    else:
        code, message = http_refusals.get(status, (
            f"{operation}_refused", f"The APP could not complete the {label} request.",
        ))
    return HextileClientError(
        message, status_code=status, kind="mcp_disabled" if code == "mcp_disabled" else "http",
        code=code, body=json.dumps({"detail": {"code": code}}),
    )


_EFFECTS_GRAPH_MAX_BYTES = 8 * 1024 * 1024
_EFFECTS_NEXT_STEP = {
    "effects_changed_meanwhile": "Read the stack again with get_render_effects, then send your change with the new effects_counter and effects_boot.",
    "gpu_busy": "Wait for the graphics card to be free, then try again when it is done.",
    "nothing_on": "Turn on at least one effect with edit_render_effects before committing.",
    "effect_unavailable": "Turn off or remove the unavailable effect named in the message, then try again.",
    "layers_pending": "Commit Layers first, then try again.",
    "preview_open": "Commit or discard the open preview first, then try again.",
    "render_running": "Wait for the running render to finish, then try again.",
    "busy": "Another operation is running on this Render; try again when it is done.",
    "head_moved": "The current node changed: call look_at_render without node_id for the new one (its 'Version looked at' line), read the stack with get_render_effects, then try again.",
    "node_unavailable": "Call look_at_render without node_id and use its 'Version looked at' line as node_id; read the stack with get_render_effects, then try again.",
    "parent_gone": "Choose another baked node; the node this effect came from is gone.",
    "parent_draft": "Choose a final node to load from.",
    "parent_not_final": "Wait for the parent node to finish, then try again.",
    "no_recorded_effects": "Choose a committed node that was baked with effects.",
    "load_failed": "Read the stack again and check the app logs before trying again.",
    "commit_failed": "The commit may have landed all the same: read the stack with get_render_effects before trying again.",
    "effect_refused": "Fix the field named in path and send the request again.",
}


def _effects_refusal(exc: HextileClientError, *, action: str) -> HextileClientError:
    """Turn the effects wire refusal into code, message, next_step and the fields it named."""
    if exc.kind in {ENDPOINT_UNVERIFIED, UNSUPPORTED_CONNECTIVITY}:
        return exc
    if exc.kind == "app_down":
        if action in {"edit", "commit", "load"}:
            message = ("No answer came back, so it is not known whether the change landed. "
                       "Read the stack with get_render_effects before sending again.")
            return HextileClientError(
                message, status_code=None, kind="app_down", code="outcome_unknown",
                next_step="Read the stack with get_render_effects before sending again.")
        return exc
    if exc.kind != "http":
        return exc
    try:
        parsed = json.loads(exc.body or "")
        detail = parsed.get("detail") if isinstance(parsed, dict) else None
    except (ValueError, TypeError):
        detail = None
    status = exc.status_code
    extras: dict[str, Any] = {}
    code: Optional[str] = None
    message: Optional[str] = None
    if isinstance(detail, dict):
        raw_code = detail.get("code")
        code = raw_code if type(raw_code) is str and _REFUSAL_CODE.fullmatch(raw_code) else None
        raw_message = detail.get("message") or detail.get("error")
        message = raw_message if type(raw_message) is str and raw_message.strip() else None
        if type(detail.get("path")) is str:
            extras["path"] = detail["path"]
        for key in ("held_by", "effect_id", "name", "reason", "effects",
                    "effects_counter", "effects_boot"):
            if key in detail:
                extras[key] = detail[key]
    elif type(detail) is str and detail.strip():
        message = detail
    next_step: Optional[str] = None
    if status == 404:
        if code is None:
            code = "render_not_found" if message and "render" in message.lower() else "effects_unavailable"
        message = message or "Render not found"
        next_step = ("Check the render_id with list_runs."
                     if code == "render_not_found"
                     else "Update 360 Hextile to a version with effect stacks, then try again.")
    elif status == 402:
        code = code or "license_required"
        message = message or "The APP license does not allow this operation."
        next_step = "Check the license in 360 Hextile, then try again."
    elif status == 403:
        code = code or "mcp_disabled"
        message = message or "MCP access is disabled in Settings."
        next_step = "Enable MCP in 360 Hextile Settings, then try again."
    elif status == 400:
        code = code or "effect_refused"
        message = message or "The effect operation was refused"
        next_step = "Fix the field named in path and send the request again."
    elif status == 422:
        code = code or "invalid_request"
        message = message or "The APP refused the request as invalid."
        next_step = "Check the arguments and send again."
    elif status is not None and status >= 500:
        code = code or "effect_failed"
        message = message or "The effect operation failed."
        next_step = _EFFECTS_NEXT_STEP.get(code, "Read the stack again and check the app logs.")
    else:
        code = code or "effect_refused"
        message = message or "The effect operation was refused."
    next_step = (_EFFECTS_NEXT_STEP.get(code) or next_step
                 or "Read the stack with get_render_effects, then try again.")
    if code == "gpu_busy":
        message = message or "The graphics card is busy"
        next_step = "Wait for the graphics card to be free, then try again when it is done."
    elif not message:
        message = code
    receipt = {"code": code, "message": message, "next_step": next_step}
    error = HextileClientError(
        message, status_code=status, kind="http", body=exc.body,
        code=code, receipt=receipt, next_step=next_step)
    if extras:
        error.recovery_values = extras
    return error


def _valid_render_transform_operation_verdict(verdict: Any) -> bool:
    if type(verdict) is not dict or type(verdict.get("available")) is not bool or "reason" not in verdict:
        return False
    inventory = verdict.get("inventory_state")
    digest = verdict.get("snapshot_digest")
    blockers = verdict.get("blockers")
    if (
        verdict.get("policy_state") != "qualified"
        or inventory not in ("included", "omitted", "unknown", "stale", "legacy_uninventoried")
        or type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        or type(blockers) is not list or len(blockers) > 32
    ):
        return False
    if verdict["available"]:
        return verdict["reason"] is None and not blockers and inventory in ("included", "legacy_uninventoried")
    return (
        bool(blockers)
        and all(
            type(blocker) is dict
            and all(type(blocker.get(key)) is str and blocker[key] for key in ("class", "code", "target"))
            for blocker in blockers
        )
        and verdict["reason"] == blockers[0]["code"]
    )


def _render_transform_bake_access(catalog: dict[str, Any], operation: _RenderTransform) -> dict[str, Any] | None:
    package_id = f"hextile.edit.{operation.replace('_', '')}"
    adapter = operation.replace("_", "-")
    packages = [row for row in catalog["packages"] if row.get("id") == package_id]
    if len(packages) != 1 or packages[0].get("kind") != "bundled":
        return None
    package = packages[0]
    contributions = package.get("contributions")
    if type(contributions) is not list:
        return None
    tools = [row for row in contributions if type(row) is dict and row.get("id") == "tool"]
    if len(tools) != 1:
        return None
    tool = tools[0]
    access = tool.get("operation_access")
    bake = access.get("bake") if type(access) is dict else None
    if not (
        tool.get("type") == "viewer.tool"
        and tool.get("status") == "supported"
        and tool.get("native_adapter") == f"{adapter}.viewer.v1"
        and tool.get("contract_version") == "viewer-tool/1"
        and type(bake) is dict and type(bake.get("available")) is bool
        and bake.get("policy_state") == "qualified"
    ):
        return None
    if operation == "offset":
        return bake

    # The public catalog projects the source schema and descriptor version. It omits host_api.
    has_image_bake = operation in _RENDER_TRANSFORMS_WITH_IMAGE_BAKE
    expected_operations = {"bake", "bake-image"} if has_image_bake else {"bake"}
    if has_image_bake and not all(
        _valid_render_transform_operation_verdict(access.get(name)) for name in expected_operations
    ):
        return None
    if operation == "kaleidoscope" and not _valid_render_transform_operation_verdict(access.get("bake")):
        return None
    implementation = package.get("implementation")
    if (
        package.get("version") != "1" or type(package.get("schema_version")) is not int
        or package["schema_version"] != 1 or package.get("host_api", "1") != "1"
        or type(implementation) is not dict or implementation.get("kind") != "bundled"
        or implementation.get("descriptor_version") != "1" or type(package.get("enabled")) is not bool
        or len(contributions) != 1 or type(tool.get("schema_version")) is not int or tool["schema_version"] != 1
        or tool.get("enablement_setting") != f"edit_{operation}_enabled" or type(tool.get("available")) is not bool
        or access.keys() != expected_operations
    ):
        return None
    return {**bake, "available": (
        package["enabled"] and tool["available"] and bake["available"] and bake.get("inventory_state") == "included"
    )}


def _render_transform_update_required(operation: _RenderTransform) -> HextileClientError:
    return HextileClientError(
        f"Update 360 Hextile to use the supported {_render_transform_label(operation)} plugin operation.",
        status_code=501, kind="other", code=f"{operation}_update_required",
    )


def _project_render_transform_node(
    node: dict[str, Any], operation: _RenderTransform, parent: Any,
) -> dict[str, Any]:
    params = node.get("params")
    label = _render_transform_label(operation)
    created = node.get("created_at")
    if (not _render_transform_id(node.get("id"), RENDER_TRANSFORM_NODE_ID_PATTERN)
            or parent is not None and not _render_transform_id(parent)
            or operation in _RENDER_TRANSFORMS_REQUIRE_DISTINCT_CHILD and node.get("id") == parent
            or type(params) is not dict
            or not _render_transform_dimensions(node)
            or type(created) is not str or not _RENDER_TRANSFORM_TIMESTAMP.fullmatch(created)):
        raise HextileClientError(f"Invalid committed {label} node.", status_code=502, kind="other")
    if operation == "mirror":
        yaw = params.get("axis_yaw")
        pitch = params.get("axis_pitch")
        fields = ("mode", "axis_yaw", "axis_pitch")
        valid = (params.get("mode") in _MIRROR_MODES and _render_transform_angle(yaw) and -180 < yaw <= 180
                 and _render_transform_angle(pitch) and -90 <= pitch <= 90)
    elif operation == "depinch":
        fields = _DEPINCH_PARAMS
        valid = _valid_depinch_params(*(params.get(key) for key in fields))
    elif operation == "mobius_warp":
        params = _legacy_mobius_warp_params(params)
        fields = (*_MOBIUS_WARP_NUMBER_FIELDS, "twist_curve")
        valid = _valid_mobius_warp_params(params)
    elif operation == "kaleidoscope":
        params = _normalize_saved_kaleidoscope_params(params)
        fields = _KALEIDOSCOPE_FIELDS
        valid = params is not None
    else:
        fields = ("yaw", "pitch", "roll")
        valid = all(_render_transform_angle(params.get(key)) for key in fields)
    if not valid:
        raise HextileClientError(f"Invalid committed {label} node.", status_code=502, kind="other")
    return {
        "node_id": node["id"], "parent_id": parent, "created_at": created,
        **{key: params[key] for key in fields},
        "width": node["width"], "height": node["height"],
    }


def _malformed(message: str) -> None:
    raise HextileClientError(message, kind="other")


def _json_value(value: Any) -> bool:
    """A result value the package can carry. Non-finite numbers are refused."""
    if value is None or type(value) in {str, bool, int}:
        return type(value) is not str or len(value) <= 65536
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        return len(value) <= 256 and all(_json_value(item) for item in value)
    if type(value) is dict:
        return (len(value) <= 64 and all(type(key) is str and len(key) <= 128 and _json_value(item)
                                          for key, item in value.items()))
    return False


def _source_text(value: Any) -> bool:
    if type(value) is not str or len(value) < 32:
        return False
    if "\n" not in value and len(value) < 512:
        return False
    if any(mark in value for mark in ("void ", "#version", "hxMain", "gl_Frag", "precision ")):
        return True
    return len(value) > 512 and ";" in value and "{" in value


def _digest_blob(text: str) -> dict:
    raw = text.encode("utf-8")
    return {"sha256": "sha256:" + hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def _slim_source_value(value: Any, address: Any) -> Any:
    """Replace GLSL bodies with path, sha256 and byte length. Leave scalars."""
    if _source_text(value):
        slim = _digest_blob(value)
        if type(address) is list and address and type(address[-1]) is str and "." in address[-1]:
            slim = {"path": address[-1], **slim}
        return slim
    code = address == ["code"]
    if (type(value) is dict and value and all(type(key) is str and type(item) is str for key, item in value.items())
            and (code or any(key == "source.glsl" or key.endswith(".glsl") or key.startswith("modules/")
                             for key in value))):
        return {"files": [{"path": path, **_digest_blob(value[path])} for path in sorted(value)]}
    return value


_MERGE_APPLIED = frozenset({
    "kept", "clamped", "fell_back", "disabled", "removed", "rewritten",
})


def _slim_merge_row(row: dict) -> dict:
    """Drop GLSL on applied rows. Skipped and lost_to_human rows keep source within the merge cap."""
    if row.get("outcome") not in _MERGE_APPLIED:
        return dict(row)
    address = row.get("address")
    slim = dict(row)
    for key in ("before", "value"):
        if key in slim:
            slim[key] = _slim_source_value(slim[key], address)
    return slim


def _unchanged_kept(row: dict) -> bool:
    """APP uses kept for a successful edit. Omit it only when before and value match."""
    return (row.get("outcome") == "kept" and "before" in row and "value" in row
            and row["before"] == row["value"])


def _shape_merge_container(parent: Any) -> None:
    """Omit kept rows proven unchanged. A changed row keeps address, outcome and human."""
    if type(parent) is not dict:
        return
    for key in ("merge", "results"):
        rows = parent.get(key)
        if type(rows) is not list:
            continue
        unchanged = 0
        shaped = []
        for row in rows:
            if type(row) is dict and _unchanged_kept(row):
                unchanged += 1
                continue
            shaped.append(_slim_merge_row(row) if type(row) is dict else row)
        parent[key] = shaped
        if unchanged:
            parent["kept_count"] = unchanged
    receipt = parent.get("receipt")
    if type(receipt) is dict:
        _shape_merge_container(receipt)


def _compile_pending_note(compile: Any) -> bool:
    profiles = compile.get("profiles") if type(compile) is dict else None
    if type(profiles) is not list:
        return False
    return any(type(row) is dict and row.get("status") == "pending" and "ok" in row and row.get("ok") is None
               for row in profiles)


def _edit_rows_limit(rows: Any, *, gesture: bool = False) -> int:
    """Timeline rows may reach the units cap; every other edit result keeps the 2,048 bound."""
    if gesture:
        return _TIMELINE_UNITS_MAX
    if type(rows) is list and any(
            type(row) is dict and type(row.get("address")) is list and row["address"]
            and type(row["address"][0]) is str and row["address"][0].startswith("timelines/")
            for row in rows):
        return _TIMELINE_UNITS_MAX
    return _MERGE_MAX_ENTRIES


def _merge_rows(value: Any, *, limit: int = _MERGE_MAX_ENTRIES) -> list:
    """R4 rows: op, address, outcome, and the value fields a read actually returned."""
    if type(value) is not list or len(value) > limit:
        _malformed("Malformed Shader merge report")
    for row in value:
        if (type(row) is not dict or row.get("op") not in {"set", "create", "reshape", "delete", "move"}
                or row.get("outcome") not in _MERGE_OUTCOMES
                or not _shader_address(row.get("address")) or _shader_retired_address(row["address"])
                or set(row) - {"op", "address", "outcome", "before", "value", "human", "reason"}):
            _malformed("Malformed Shader merge report")
        if "reason" in row and (type(row["reason"]) is not str or not 0 < len(row["reason"]) <= 400):
            _malformed("Malformed Shader merge report")
        if "human" in row and (type(row["human"]) is not int or row["human"] < 0):
            _malformed("Malformed Shader merge report")
        for key in ("before", "value"):
            if key in row and not _json_value(row[key]):
                _malformed("Malformed Shader merge report")
    return value


def _not_adopted_rows(value: Any) -> list:
    if type(value) is not list or len(value) > _MERGE_MAX_ENTRIES:
        _malformed("Malformed not_adopted list")
    for row in value:
        if (type(row) is not dict or row.get("outcome") != "not_adopted"
                or not _shader_address(row.get("address")) or _shader_retired_address(row["address"])
                or set(row) - {"address", "outcome", "workspace", "value"}):
            _malformed("Malformed not_adopted list")
        for key in ("workspace", "value"):
            if key in row and not _json_value(row[key]):
                _malformed("Malformed not_adopted list")
    return value


def _compile_status_ok(row: dict) -> bool:
    """passed requires ok true and failed requires ok false. Null ok is only pending or not_observed."""
    status = row.get("status")
    present = "ok" in row
    ok = row.get("ok")
    if present and ok is not None and type(ok) is not bool:
        return False
    if status == "passed":
        return ok is True
    if status == "failed":
        return ok is False
    if present and ok is None:
        return status in {"pending", "not_observed"}
    return True


def _compile_view(value: Any) -> dict:
    profiles = value.get("profiles") if type(value) is dict else None
    if (type(value) is not dict or set(value) != {"revision", "profiles"}
            or type(value.get("revision")) is not int or value["revision"] < 0
            or type(profiles) is not list or len(profiles) > 8):
        _malformed("Malformed compile report")
    for row in profiles:
        if (type(row) is not dict or not {"profile", "status", "program_identity"} <= set(row)
                or set(row) - {"profile", "status", "program_identity", "diagnostics", "ok"}
                or type(row["profile"]) is not str or not row["profile"] or len(row["profile"]) > 64
                or row["status"] not in _COMPILE_STATUS
                or not (row["program_identity"] is None or type(row["program_identity"]) is str)
                or not _compile_status_ok(row)
                or ("diagnostics" in row and type(row["diagnostics"]) is not list)):
            _malformed("Malformed compile report")
    return value


def _workspace_path_text(value: Any) -> bool:
    return type(value) is str and 1 <= len(value) <= 1024 and not any(ord(ch) < 32 for ch in value)


def _open_result(value: Any) -> dict:
    if (type(value) is not dict or not {"lease", "commit", "revision"} <= set(value)
            or set(value) - {"schema", "lease", "commit", "revision", "not_adopted",
                             "workspace", "workspace_path", "workspace_paths"}
            or not _shader_lease(value["lease"])
            or type(value["commit"]) is not int or value["commit"] < 0
            or type(value["revision"]) is not int or value["revision"] < 0):
        _malformed("Malformed Shader open result")
    if not _current_shader_schema(value):
        raise _shader_format_refusal(reply=True)
    for key in ("workspace", "workspace_path"):
        if key in value and not _workspace_path_text(value[key]):
            _malformed("Malformed Shader open result")
    paths = value.get("workspace_paths")
    if "workspace_paths" in value and (type(paths) is not list or len(paths) > 8
                                       or any(not _workspace_path_text(path) for path in paths)):
        _malformed("Malformed Shader open result")
    if "not_adopted" in value:
        _not_adopted_rows(value["not_adopted"])
    return value


def _valid_edit_counts(counts: Any) -> bool:
    return (type(counts) is dict and set(counts) == {"kept", "skipped"}
            and all(type(count) is int and count >= 0 for count in counts.values())
            and 1 <= sum(counts.values()) <= 64)


def _saved_result(value: Any) -> dict:
    if type(value) is dict and value.get("save") == "unchanged":
        return _edit_result(value)  # A recorded shader_edit that changed nothing (no commit).
    if type(value) is dict and value.get("prepare") == "failed":
        if set(value) != {"prepare", "diagnostics"} or type(value.get("diagnostics")) is not list:
            _malformed("Malformed prepare failure")
        return value
    if (type(value) is not dict or value.get("save") != "saved"
            or not {"merge", "lease", "commit", "revision"} <= set(value)
            or set(value) - {"schema", "save", "merge", "not_adopted", "lease", "commit", "revision", "compile", "edit_counts"}
            or ("edit_counts" in value and not _valid_edit_counts(value["edit_counts"]))
            or not _shader_lease(value["lease"])
            or type(value["commit"]) is not int or value["commit"] < 0
            or type(value["revision"]) is not int or value["revision"] < 0):
        _malformed("Malformed Shader save result")
    if not _current_shader_schema(value):
        raise _shader_format_refusal(reply=True)
    _merge_rows(value["merge"], limit=_edit_rows_limit(value["merge"]))
    if "not_adopted" in value:
        _not_adopted_rows(value["not_adopted"])
    if "compile" in value:
        _compile_view(value["compile"])
        if _compile_pending_note(value["compile"]):
            value["compile_note"] = "compile pending; poll get_shader_update"
    _shape_merge_container(value)
    return value


def _gesture_reports(value: Any) -> bool:
    """Bounded per-gesture report rows from a timeline gesture shader_edit."""
    if type(value) is not list or len(value) > 64:
        return False
    try:
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 262144:
            return False
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return False
    for row in value:
        if (type(row) is not dict or row.get("op") not in _SHADER_GESTURE_OPS
                or not isinstance(row.get("address"), list)
                or type(row.get("action")) is not str or not 1 <= len(row["action"]) <= 64
                or type(row.get("changed")) is not bool
                or type(row.get("lines")) is not list or len(row["lines"]) > _GESTURE_MAX_LINES
                or any(type(line) is not str or len(line) > _GESTURE_MAX_LINE for line in row["lines"])
                or ("timeline" in row and row["timeline"] is not None
                    and (type(row["timeline"]) is not str or not 1 <= len(row["timeline"]) <= 128))):
            return False
    return True


def _edit_result(value: Any) -> dict:
    if (type(value) is not dict or value.get("save") not in {"saved", "unchanged"}
            or not {"save", "results", "commit", "revision"} <= set(value)
            or set(value) - {"schema", "save", "results", "commit", "revision", "compile", "changed",
                             "warning", "base", "edit_counts", "report"}
            or ("edit_counts" in value and not _valid_edit_counts(value["edit_counts"]))
            or ("report" in value and not _gesture_reports(value["report"]))
            or ("base" in value and not _reply_base(value["base"]))
            or ("changed" in value and type(value["changed"]) is not bool)
            or ("warning" in value and (type(value["warning"]) is not str or len(value["warning"]) > 300))
            or type(value.get("commit")) is not int or value["commit"] < 0
            or type(value.get("revision")) is not int or value["revision"] < 0):
        _malformed("Malformed Shader edit result")
    if not _current_shader_schema(value):
        raise _shader_format_refusal(reply=True)
    _merge_rows(value["results"], limit=_edit_rows_limit(value["results"], gesture="report" in value))
    if "compile" in value:
        _compile_view(value["compile"])
        if _compile_pending_note(value["compile"]):
            value["compile_note"] = "compile pending; poll get_shader_update"
    _shape_merge_container(value)
    return value

_KEEPALIVE_IDLE_S = 2.0  # Reuse only well inside the APP's 5 s uvicorn keep-alive window.
_KEEPALIVE_ERROR_CAP = 64 * 1024
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class _KeptResponse:
    """One response on a kept connection; drops the connection unless the body was fully read."""

    def __init__(self, owner: "Client", resp: http.client.HTTPResponse) -> None:
        self._owner, self._resp = owner, resp
        self.status, self.headers = resp.status, resp.headers

    def getcode(self) -> int:
        return self.status

    def read(self, amt: Optional[int] = None) -> bytes:
        return self._resp.read(amt)

    def __enter__(self) -> "_KeptResponse":
        return self

    def __exit__(self, *exc: Any) -> None:
        complete = self._resp.isclosed() and not self._resp.will_close
        self._resp.close()
        if complete:
            self._owner._kept.used = time.monotonic()
        else:
            self._owner._drop_kept()


class Client:
    """Sync HTTP wrapper around local APP routes (stdlib urllib)."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        timeout: float = DEFAULT_TIMEOUT_S,
        opener: Any = None,
        internal_mode: bool = False,
        follow_record: bool = False,
    ) -> None:
        self.timeout = timeout
        # Injectable for tests (callable urlopen or opener.open).
        self._opener = opener
        self.internal_mode = internal_mode
        self.follow_record = follow_record
        # The stdio server opts in: one keep-alive loopback connection per thread.
        self.keep_alive = False
        self._kept = threading.local()
        # One UUID per MCP process, sent on every app call (X-Hextile-Agent-Caller).
        self.agent_caller: Optional[str] = None
        self._bootstrap_dir: str | None = None
        self.endpoint_resolution: LocalEndpointResolution | None = None
        if follow_record:
            # A missing, foreign, or unreachable record is not port 8000.
            self.base_url = ""
            self._refresh_endpoint()
        else:
            self.base_url = base_url.rstrip("/")

    def _refresh_endpoint(self) -> LocalEndpointResolution:
        resolved = resolve_local_endpoint(directory=self._bootstrap_dir)
        if resolved.directory:
            self._bootstrap_dir = resolved.directory
        self.endpoint_resolution = resolved
        self.base_url = resolved.base or ""
        return resolved

    @contextmanager
    def request_headers(self, headers: Mapping[str, str]):
        """Bind private headers to one tools/call execution context."""
        token = _REQUEST_HEADERS.set(dict(headers))
        try:
            yield
        finally:
            _REQUEST_HEADERS.reset(token)

    def call_hextile_api(self, args: Mapping[str, Any]) -> Any:
        """One validated native JSON request, with the client's configured caller identity."""
        if (not isinstance(args, Mapping) or not {"method", "path"} <= args.keys()
                or set(args) - {"method", "path", "query", "body"}):
            raise HextileClientError("Expected method/path and optional query/body", kind="other", status_code=422)
        method, path = args["method"], args["path"]
        if (type(method) is not str or method not in {"GET", "POST", "PATCH", "PUT", "DELETE"}
                or type(path) is not str or not (path.startswith("/api/") or method == "GET" and path == "/openapi.json")
                or "\\" in path or any(ord(ch) < 33 for ch in path)
                or urllib.parse.urlsplit(path).path != path
                or any(part in {".", ".."} for part in path.split("/"))
                or "query" in args and type(args["query"]) is not dict):
            raise HextileClientError("Expected a relative native API path and supported method", kind="other", status_code=422)
        try:
            json.dumps(args.get("body"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise HextileClientError("Expected a JSON body", kind="other", status_code=422) from exc
        return self.request_json(method, path, args.get("body"), params=args.get("query"))

    def palette_request(self, method: str, path: str, body: Optional[Mapping[str, Any]] = None,
                        *, params: Optional[Mapping[str, Any]] = None) -> Any:
        """Proxy one Color Library route, preserving its typed refusal and current revision."""
        try:
            if params:
                # FastAPI's list[str] query parameter needs repeated ids= keys.
                query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, doseq=True)
                if query:
                    path = f"{path}?{query}"
            return self.request_json(method, f"/api/palettes{path}", body)
        except HextileClientError as exc:
            try:
                detail = json.loads(exc.body or "{}").get("detail")
            except (ValueError, TypeError):
                detail = None
            if isinstance(detail, dict):
                code = detail.get("code")
                if isinstance(code, str) and 0 < len(code) <= 64:
                    exc.code = code
                revision = detail.get("revision")
                if (exc.status_code == 409 and isinstance(revision, str)
                        and re.fullmatch(r"[0-9a-f]{64}", revision)):
                    exc.recovery_values = {"revision": revision}
            raise

    def curves_request(self, method: str, path: str, body: Optional[Mapping[str, Any]] = None) -> Any:
        """Proxy one saved-curve route, preserving its typed refusal code and message."""
        try:
            return self.request_json(method, f"/api/curves{path}", body)
        except HextileClientError as exc:
            try:
                detail = json.loads(exc.body or "{}").get("detail")
            except (ValueError, TypeError, AttributeError):
                detail = None
            if isinstance(detail, dict):
                code = detail.get("code")
                message = detail.get("message")
                if isinstance(code, str) and 0 < len(code) <= 64:
                    if isinstance(message, str) and message.strip() and len(message) <= 500:
                        raise HextileClientError(
                            message, status_code=exc.status_code, body=exc.body,
                            kind=exc.kind, code=code,
                        ) from exc
                    exc.code = code
            raise

    # ── low-level ───────────────────────────────────────────────────────

    def request_json(
        self,
        method: str,
        path: str,
        body: Optional[Mapping[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
        max_bytes: Optional[int] = None,
        too_large_code: str = "schema_too_large",
        follow_redirects: bool = True,
    ) -> Any:
        """HTTP JSON request. Raises HextileClientError on failure."""
        url = self._url(path)
        if params:
            qs = urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None}
            )
            if qs:
                url = url + ("&" if "?" in url else "?") + qs
        data: Optional[bytes] = None
        req_headers = {"Accept": "application/json", **_REQUEST_HEADERS.get()}
        if self.agent_caller and not any(key.lower() == "x-hextile-agent-caller" for key in req_headers):
            req_headers["X-Hextile-Agent-Caller"] = self.agent_caller
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        if headers:
            req_headers.update(dict(headers))
        # The APP gate must see every proxy request, including private Copilot calls.
        for key in tuple(req_headers):
            if key.lower() == "x-hextile-agent":
                del req_headers[key]
        req_headers["X-Hextile-Agent"] = "mcp"
        req = urllib.request.Request(
            url, data=data, headers=req_headers, method=method
        )
        per_request_timeout = self.timeout if timeout is None else timeout
        remaining = _LIBRARY_LOADING_DEADLINE_S
        deadline = time.monotonic() + remaining
        loading_error = None
        while True:
            try:
                # Only a resend after the loading gate is bounded by the shared deadline.
                attempt_timeout = per_request_timeout if loading_error is None else min(per_request_timeout, remaining)
                return self._request_json_once(
                    req, path, attempt_timeout,
                    max_bytes=max_bytes, too_large_code=too_large_code, follow_redirects=follow_redirects,
                )
            except HextileClientError as exc:
                if exc.status_code != 503 or exc.code != "library_loading":
                    if (loading_error is not None and req.get_method() == "GET" and exc.kind == "app_down"
                            and time.monotonic() >= deadline):
                        # A read's final attempt may run out of time before the gate responds.
                        # A write that timed out may have run, so it keeps its real error.
                        cause = exc.__cause__
                        if isinstance(cause, urllib.error.URLError):
                            cause = cause.reason
                        if isinstance(cause, TimeoutError):
                            raise loading_error from exc
                    raise
                loading_error = exc

            # The typed gate refused before dispatch, so even writes can be resent.
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(0.5, remaining))
                remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise loading_error

    def _request_json_once(
        self,
        req: urllib.request.Request,
        path: str,
        timeout: float,
        *,
        max_bytes: Optional[int],
        too_large_code: str,
        follow_redirects: bool,
    ) -> Any:
        method = req.get_method()
        try:
            if self._opener is not None:
                resp_cm = self._opener(req, timeout=timeout)
            elif not follow_redirects:
                resp_cm = urllib.request.build_opener(_NoRedirect()).open(req, timeout=timeout)
            elif self.keep_alive:
                resp_cm = self._open_kept(req, timeout)
            else:
                resp_cm = urllib.request.urlopen(req, timeout=timeout)
            with resp_cm as resp:
                raw = resp.read() if max_bytes is None else resp.read(max_bytes + 1)
                if max_bytes is not None and len(raw) > max_bytes:
                    raise HextileClientError(
                        too_large_code,
                        status_code=413,
                        body=json.dumps({"code": too_large_code}),
                        kind="other",
                    )
                code = getattr(resp, "status", None) or resp.getcode()
                if not raw:
                    return None
                try:
                    return json.loads(raw.decode("utf-8"))
                except ValueError as exc:
                    snippet = raw[:_ERROR_BODY_SNIPPET].decode("utf-8", "replace")
                    raise HextileClientError(
                        f"Invalid JSON from {path}: {snippet}",
                        status_code=code,
                        body=snippet,
                        kind="other",
                    ) from exc
        except HextileClientError:
            raise
        except urllib.error.HTTPError as exc:
            preflight = method == "POST" and path in (
                "/api/shaders/sequences/preflight", "/api/shaders/agent-operations/output/still/preflight",
            )
            if preflight:
                limit = _SHADER_PREFLIGHT_ERROR_CAP
            elif path in ("/api/shaders/agent-operations/edit-input", "/api/shaders/agent-operations/find-media",
                          "/api/shaders/agent-operations/output/bundle", "/api/shaders/agent-operations/output/project",
                          "/api/shaders/agent-operations/import-bundle"):
                limit = _SHADER_PREFLIGHT_ERROR_CAP  # Structured refusal: code, message, next_step and now.
            elif path.startswith("/api/reframe/"):
                limit = 1024 * 1024  # A revision_moved conflict lists every changed key.
            elif (path == "/api/agent/hotkeys/requests" or path == "/api/agent/preferences"
                  or path.startswith("/api/agent/shader-workspaces/")):
                limit = 64 * 1024  # Structured conflict details (preferences_changed carries the current document).
            else:
                limit = _ERROR_BODY_SNIPPET
            read_limit = limit + 1 if preflight or exc.code == 503 else limit
            try:
                with exc:
                    raw = exc.read(read_limit) or b""
            except Exception:
                raw = None
            if exc.code == 503 and raw and len(raw) <= limit:
                try:
                    data = json.loads(raw)
                except (ValueError, RecursionError):
                    data = None
                detail = data.get("detail") if isinstance(data, dict) else None
                if isinstance(detail, dict) and detail.get("code") == "library_loading":
                    raise HextileClientError(
                        "360 Hextile is still loading its library. Try again in a moment.",
                        status_code=503,
                        body=raw.decode("utf-8", "replace"),
                        code="library_loading",
                    ) from exc
            if preflight:
                error_body = None
                try:
                    if raw is not None and len(raw) <= _ERROR_BODY_SNIPPET:
                        error_body = raw.decode("utf-8", "replace")
                    elif raw is not None and len(raw) <= _SHADER_PREFLIGHT_ERROR_CAP:
                        # Extended bodies belong only to the checked diagnostic
                        # projection. Legacy plain refusals keep their old limit.
                        data = json.loads(raw)
                        detail = data.get("detail") if isinstance(data, dict) else None
                        if isinstance(detail, dict) and ({"diagnostic", "route_discovery"} & detail.keys()
                                                         or detail.get("code") == "shader_needs_workshop"):
                            error_body = raw.decode("utf-8")
                except Exception:
                    pass
                # A malformed, oversized or unsupported error must never
                # expose the raw host response through the public tool error.
                raise HextileClientError("Shader export preflight was refused.", status_code=exc.code,
                                         body=error_body, kind="http") from exc
            snippet = raw[:limit].decode("utf-8", "replace") if raw is not None else str(exc.reason or "")
            if exc.code == 404 and "/api/workflows/run" in path:
                raise HextileClientError(
                    UPGRADE_MSG,
                    status_code=404,
                    body=snippet,
                    kind="upgrade",
                ) from exc
            if "/api/batch-workflows" in path:
                blob = snippet.lower()
                if exc.code == 409 and "batch_unavailable" in blob:
                    raise HextileClientError(
                        BATCH_UNAVAILABLE_MSG,
                        status_code=409,
                        body=snippet,
                        kind="capability",
                    ) from exc
                if exc.code == 404 and not any(code in blob for code in _BATCH_KNOWN_404):
                    raise HextileClientError(
                        BATCH_UNAVAILABLE_MSG,
                        status_code=404,
                        body=snippet,
                        kind="capability",
                    ) from exc
            raise HextileClientError(
                f"HTTP {exc.code} {method} {path}: {snippet}",
                status_code=exc.code,
                body=snippet,
                kind="http",
            ) from exc
        except (urllib.error.URLError, ConnectionError, socket.timeout, TimeoutError, OSError) as exc:
            raise HextileClientError(APP_DOWN_MSG, status_code=None, body=str(exc), kind="app_down") from exc

    def _drop_kept(self) -> None:
        conn = getattr(self._kept, "conn", None)
        self._kept.conn = None
        if conn is not None:
            conn.close()

    def _open_kept(self, req: urllib.request.Request, timeout: float) -> Any:
        """Send req on this thread's kept loopback connection (urlopen for anything else)."""
        parts = urllib.parse.urlsplit(req.full_url)
        if parts.scheme != "http" or parts.hostname not in _LOOPBACK_HOSTS:
            return urllib.request.urlopen(req, timeout=timeout)
        key = (parts.hostname, parts.port or 80)
        target = parts.path + ("?" + parts.query if parts.query else "")
        method = req.get_method()
        while True:
            kept = self._kept
            conn = getattr(kept, "conn", None)
            # An idle socket that reads as ready has been closed by the APP: reconnect before sending.
            reused = (conn is not None and conn.sock is not None and kept.key == key
                      and time.monotonic() - kept.used < _KEEPALIVE_IDLE_S
                      and not select.select([conn.sock], [], [], 0)[0])
            if not reused:
                self._drop_kept()
                kept.conn, kept.key, kept.used = http.client.HTTPConnection(*key, timeout=timeout), key, 0.0
            conn = kept.conn
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
            try:
                conn.request(method, target, body=req.data, headers=dict(req.header_items()))
                resp = conn.getresponse()
            except ConnectionError:
                self._drop_kept()
                if reused and method == "GET":
                    continue  # The APP closed an idle socket; a read is safe to resend once, fresh.
                raise
            except http.client.HTTPException as exc:
                self._drop_kept()
                raise ConnectionError(str(exc)) from exc
            except BaseException:
                self._drop_kept()
                raise
            break
        if 300 <= resp.status < 400:
            resp.read()
            self._drop_kept()
            return urllib.request.urlopen(req, timeout=timeout)
        if resp.status >= 400:
            body = resp.read(_KEEPALIVE_ERROR_CAP + 1)
            _KeptResponse(self, resp).__exit__()
            raise urllib.error.HTTPError(req.full_url, resp.status, resp.reason, resp.headers,
                                         io.BytesIO(body[:_KEEPALIVE_ERROR_CAP]))
        return _KeptResponse(self, resp)

    def _shader_request(self, method: str, path: str, body: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> Any:
        """Shader agent HTTP. A 4xx {code, message, next_step} body replaces the raw HTTP text."""
        try:
            return self.request_json(method, path, body, **kwargs)
        except HextileClientError as exc:
            if exc.kind == "http" and exc.status_code is not None and exc.status_code < 500:
                _raise_plain_refusal(exc, shader_format=True)
            raise

    def request_shader_preview_image(self, request_id: str, params: Mapping[str, Any]) -> bytes | dict:
        """Explicit pixel opt-in; bytes never enter a JSON result."""
        path = "/api/shaders/agent-operations/output/preview/" + request_id
        url = self._url(path) + "?" + urllib.parse.urlencode({**params, "image": "true"})
        headers = {**_REQUEST_HEADERS.get(), "X-Hextile-Agent": "mcp", "Accept": "image/png"}
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            cm = self._opener(req, timeout=self.timeout) if self._opener is not None else urllib.request.urlopen(req, timeout=self.timeout)
            with cm as response:
                data = response.read(1024 * 1024 + 1)
                if len(data) > 1024 * 1024:
                    raise HextileClientError("Shader image exceeds bounded output", status_code=413, kind="other")
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                if content_type == "image/png":
                    if (len(data) < 33 or data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                            or not 1 <= int.from_bytes(data[16:20], "big") <= 512
                            or not 1 <= int.from_bytes(data[20:24], "big") <= 512
                            or response.headers.get("X-Hextile-Preview-Request-ID") != request_id
                            or response.headers.get("X-Hextile-Preview-Attachment") != "reduced-display/1"):
                        raise HextileClientError("Invalid Shader image bytes", status_code=502, kind="other")
                    return data
                if content_type == "application/json":
                    try:
                        result = json.loads(data.decode("utf-8"))
                    except (UnicodeError, ValueError) as exc:
                        raise HextileClientError("Invalid Shader image response", status_code=502,
                                                 kind="other") from exc
                    result = _shader_output_receipt("get_preview", {"request_id": request_id}, result)
                    if result["state"] in {"pending", "unavailable"}:
                        return result
                raise HextileClientError("Invalid Shader image response", status_code=502, kind="other")
        except HextileClientError:
            raise
        except urllib.error.HTTPError as exc:
            raise HextileClientError("Shader image unavailable", status_code=exc.code,
                                     body=(exc.read(800) or b"").decode("utf-8", "replace"), kind="http") from exc
        except (urllib.error.URLError, ConnectionError, socket.timeout, TimeoutError, OSError) as exc:
            raise HextileClientError(APP_DOWN_MSG, status_code=None, body=str(exc), kind="app_down") from exc

    def hotkeys_request(self, op: str, args: Mapping[str, Any]) -> Any:
        """Proxy the frontend-owned profile once; never replay an uncertain write."""
        mutating = op not in {"list", "inspect"}
        unknown_message = "Hotkeys outcome unknown; read the profile before approving another mutation."
        try:
            result = self.request_json(
                "POST", "/api/agent/hotkeys/requests", {"op": op, "args": dict(args)},
                timeout=30.0,
                headers=None if self.internal_mode else {"X-Hextile-Agent": "mcp"},
            )
            if not isinstance(result, dict) or result.get("ok") is not True or not isinstance(result.get("data"), dict):
                raise HextileClientError("Invalid Hotkeys acknowledgement", kind="other", status_code=200)
            return result["data"]
        except http.client.HTTPException as exc:
            raise HextileClientError(
                unknown_message if mutating else APP_DOWN_MSG,
                kind="hotkeys_outcome_unknown" if mutating else "app_down",
            ) from exc
        except HextileClientError as exc:
            try:
                detail = json.loads(exc.body or "{}").get("detail", {})
            except (ValueError, AttributeError):
                detail = {}
            if not isinstance(detail, dict):
                detail = {}
            code = detail.get("code")
            malformed_success = exc.kind == "other" and exc.status_code is not None and 200 <= exc.status_code < 300
            if mutating and (code == "outcome_unknown" or exc.kind == "app_down" or malformed_success):
                raise HextileClientError(unknown_message, kind="hotkeys_outcome_unknown", status_code=exc.status_code) from exc
            if isinstance(code, str):
                recovery = {
                    "stale_revision": "Read the profile again before proposing a new edit.",
                    "hotkey_conflict": "Inspect conflicts and resolve each action explicitly.",
                    "hotkeys_app_unavailable": "Open the app and read the profile again.",
                    "unsupported_hotkey_profile": "Only an explicitly approved reset can replace a future profile.",
                }.get(code, "Read or inspect Hotkeys before another edit." if mutating
                      else "The app did not answer this read. Make sure 360 Hextile is open, then read once more.")
                raise HextileClientError(
                    f"{code}: {recovery}", status_code=exc.status_code, kind=exc.kind,
                    receipt={key: detail[key] for key in ("code", "conflicts", "request_id") if key in detail},
                ) from exc
            raise

    def get_json(
        self,
        path: str,
        *,
        timeout: Optional[float] = None,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
        max_bytes: Optional[int] = None,
        too_large_code: str = "schema_too_large",
    ) -> Any:
        return self.request_json(
            "GET", path, timeout=timeout, params=params, headers=headers,
            max_bytes=max_bytes, too_large_code=too_large_code,
        )

    def post_json(
        self,
        path: str,
        body: Optional[Mapping[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> Any:
        return self.request_json(
            "POST", path, body, timeout=timeout, params=params, headers=headers
        )

    def delete_json(
        self,
        path: str,
        *,
        timeout: Optional[float] = None,
    ) -> Any:
        return self.request_json("DELETE", path, timeout=timeout)

    def post_activity(self, envelope: Mapping[str, Any]) -> Any:
        """POST /api/agent/events — 1s timeout. Caller swallows errors.

        An older APP rejects a client label it does not know (422); resend once
        as the generic "MCP client" so its activity still shows.
        """
        try:
            return self.request_json(
                "POST", "/api/agent/events", envelope, timeout=1
            )
        except HextileClientError as exc:
            if exc.status_code != 422 or envelope.get("client_name") in (None, "MCP client"):
                raise
            return self.request_json(
                "POST", "/api/agent/events", {**envelope, "client_name": "MCP client"}, timeout=1
            )

    @staticmethod
    def _canonical_uuid4(value: Any, *, field: str = "request_id") -> str:
        try:
            parsed = uuid.UUID(str(value))
        except (ValueError, AttributeError, TypeError):
            parsed = None
        if parsed is None or str(parsed) != value or parsed.version != 4:
            raise HextileClientError(
                f"{field} must be a canonical UUID", kind="other", status_code=422,
            )
        return value

    @staticmethod
    def _local_file_path(value: Any) -> str:
        if type(value) is not str or not 1 <= len(value) <= 4096:
            raise HextileClientError("path must be an absolute native filesystem path", kind="other", status_code=422)
        return value

    def get_local_access_status(self) -> dict[str, Any]:
        """GET /api/agent/mcp-status even with MCP OFF and no Studio."""
        data = self.get_json("/api/agent/mcp-status")
        if type(data) is not dict:
            raise HextileClientError("Invalid MCP status", kind="other")
        if type(data.get("enabled")) is not bool:
            raise HextileClientError("Invalid MCP connection status", kind="other")
        return {"enabled": data["enabled"]}

    def local_file_stat(self, path: Any) -> Any:
        """GET /api/agent/local-files/stat."""
        return self.get_json(
            "/api/agent/local-files/stat",
            params={"path": self._local_file_path(path)},
        )

    def local_file_read(
        self,
        path: Any,
        *,
        expected_version: Any,
        offset: Any,
        max_bytes: Any,
        encoding: Any = None,
    ) -> Any:
        """GET /api/agent/local-files/read."""
        if type(expected_version) is not str or not 1 <= len(expected_version) <= 256:
            raise HextileClientError("expected_version is required", kind="other", status_code=422)
        if type(offset) is not int or offset < 0:
            raise HextileClientError("offset must be a non-negative integer", kind="other", status_code=422)
        if type(max_bytes) is not int or not 1 <= max_bytes <= 32768:
            raise HextileClientError("max_bytes must be 1..32768", kind="other", status_code=422)
        if encoding is not None and encoding not in {"utf-8", "base64"}:
            raise HextileClientError("encoding must be utf-8 or base64", kind="other", status_code=422)
        params: dict[str, Any] = {
            "path": self._local_file_path(path),
            "expected_version": expected_version,
            "offset": offset,
            "max_bytes": max_bytes,
        }
        if encoding is not None:
            params["encoding"] = encoding
        return self.get_json("/api/agent/local-files/read", params=params)

    def local_file_write_begin(
        self,
        *,
        request_id: Any,
        path: Any,
        mode: Any,
        expected_sha256: Any,
        total_bytes: Any,
        session_id: str,
    ) -> Any:
        """POST /api/agent/local-files/writes."""
        request_id = self._canonical_uuid4(request_id)
        if mode not in {"create", "replace"}:
            raise HextileClientError("mode must be create or replace", kind="other", status_code=422)
        if type(total_bytes) is not int or total_bytes < 0:
            raise HextileClientError("total_bytes must be a non-negative integer", kind="other", status_code=422)
        if mode == "create":
            if expected_sha256 is not None:
                raise HextileClientError("create requires expected_sha256 null", kind="other", status_code=422)
        elif type(expected_sha256) is not str or re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None:
            raise HextileClientError("replace requires a 64-hex expected_sha256", kind="other", status_code=422)
        body = {
            "request_id": request_id,
            "path": self._local_file_path(path),
            "mode": mode,
            "expected_sha256": expected_sha256,
            "total_bytes": total_bytes,
        }
        return self.post_json(
            "/api/agent/local-files/writes",
            body,
            headers=self._shader_parameter_headers(session_id),
        )

    def local_file_write_append(
        self,
        *,
        write_id: Any,
        index: Any,
        data_base64: Any,
        session_id: str,
    ) -> Any:
        """POST /api/agent/local-files/writes/{write_id}/chunks."""
        if type(write_id) is not str or not 1 <= len(write_id) <= 128:
            raise HextileClientError("write_id is required", kind="other", status_code=422)
        if type(index) is not int or index < 0:
            raise HextileClientError("index must be a non-negative integer", kind="other", status_code=422)
        if type(data_base64) is not str or not 1 <= len(data_base64) <= 87384:
            raise HextileClientError("data_base64 must be a bounded Base64 chunk", kind="other", status_code=422)
        quoted = urllib.parse.quote(write_id, safe="")
        return self.post_json(
            f"/api/agent/local-files/writes/{quoted}/chunks",
            {"index": index, "data_base64": data_base64},
            headers=self._shader_parameter_headers(session_id),
        )

    def local_file_write_abort(self, write_id: Any, *, session_id: str) -> Any:
        """POST /api/agent/local-files/writes/{write_id}/abort."""
        if type(write_id) is not str or not 1 <= len(write_id) <= 128:
            raise HextileClientError("write_id is required", kind="other", status_code=422)
        quoted = urllib.parse.quote(write_id, safe="")
        return self.post_json(
            f"/api/agent/local-files/writes/{quoted}/abort",
            {},
            headers=self._shader_parameter_headers(session_id),
        )

    def local_file_write_commit(self, write_id: Any, *, session_id: str) -> Any:
        """POST /api/agent/local-files/writes/{write_id}/commit."""
        if type(write_id) is not str or not 1 <= len(write_id) <= 128:
            raise HextileClientError("write_id is required", kind="other", status_code=422)
        quoted = urllib.parse.quote(write_id, safe="")
        return self.post_json(
            f"/api/agent/local-files/writes/{quoted}/commit",
            {},
            headers=self._shader_parameter_headers(session_id),
        )

    def local_file_write_status(self, request_id: Any, *, session_id: str) -> Any:
        """GET /api/agent/local-files/writes/requests/{request_id} after trust or MCP OFF."""
        request_id = self._canonical_uuid4(request_id)
        quoted = urllib.parse.quote(request_id, safe="")
        data = self.get_json(
            f"/api/agent/local-files/writes/requests/{quoted}",
            headers=self._shader_parameter_headers(session_id),
        )
        if type(data) is not dict:
            raise HextileClientError(
                "Write outcome unknown. Read the original request_id; do not mint a new id.",
                kind="other",
                receipt={"request_id": request_id, "status": "outcome_unknown"},
            )
        allowed = ("request_id", "write_id", "status", "next_offset", "sha256", "size")
        return {key: data[key] for key in allowed if key in data}

    # ── workflows ───────────────────────────────────────────────────────

    def list_workflows(self) -> Any:
        """GET /api/workflows."""
        return self.get_json("/api/workflows")

    def get_workflow(self, origin: str, workflow_id: str) -> Any:
        """GET /api/workflows/{origin}/{id}."""
        o = urllib.parse.quote(origin, safe="")
        wid = urllib.parse.quote(workflow_id, safe="")
        return self.get_json(f"/api/workflows/{o}/{wid}")

    def get_capabilities(self) -> Any:
        """GET /api/workflows/capabilities."""
        return self.get_json("/api/workflows/capabilities")

    def get_config_schema(self, model: Optional[str] = None) -> Any:
        """GET /api/workflows/config-schema. Names, or one model schema. No current config."""
        if model is not None and (type(model) is not str or _CONFIG_MODEL_NAME.fullmatch(model) is None):
            raise HextileClientError("model must be a bounded config model name", kind="other", status_code=422)
        payload = self.get_json(
            "/api/workflows/config-schema",
            params=None if model is None else {"model": model},
            max_bytes=_DISCOVERY_MAX_BYTES,
        )
        if model is None:
            return _require_config_index(payload)
        return _require_config_page(payload, model)

    def list_processors(self) -> Any:
        """GET /api/processors. Metadata only; does not load or unload."""
        payload = self.get_json(
            "/api/processors", max_bytes=_DISCOVERY_MAX_BYTES, too_large_code="response_too_large",
        )
        return _project_processor_list(payload)

    def get_processor_schema(self, pipeline_id: str) -> Any:
        """GET /api/processors/{id}/schema. Native schema, or schema_too_large. No validate/unload."""
        if type(pipeline_id) is not str or _PIPELINE_ID.fullmatch(pipeline_id) is None:
            raise HextileClientError("pipeline_id is required", kind="other", status_code=422)
        quoted = urllib.parse.quote(pipeline_id, safe="")
        payload = self.get_json(
            f"/api/processors/{quoted}/schema", max_bytes=_DISCOVERY_MAX_BYTES,
        )
        return _require_processor_ui_schema(payload, pipeline_id)

    def get_plugin_catalog(self) -> Any:
        """GET /api/plugins/catalog. Metadata, availability, dependencies, and operations."""
        payload = self.get_json(
            "/api/plugins/catalog", max_bytes=_DISCOVERY_MAX_BYTES, too_large_code="response_too_large",
        )
        return _project_plugin_catalog(payload)

    def _read_status(self, path: str, *, params: Optional[Mapping[str, Any]] = None) -> Any:
        try:
            return self.get_json(
                path, params=params, max_bytes=_DISCOVERY_MAX_BYTES, too_large_code="response_too_large",
            )
        except HextileClientError as exc:
            if exc.kind == "app_down":
                raise
            if exc.kind == "other" and exc.status_code is not None and 200 <= exc.status_code < 300:
                raise _discovery_malformed("Response is malformed") from exc
            raise _public_status_error(exc) from exc

    def _write_status(
        self,
        method: str,
        path: str,
        body: Optional[Mapping[str, Any]],
        project: Callable[[Any], Any],
        *,
        unknown_message: str,
        unknown_kind: str,
    ) -> Any:
        try:
            payload = self.request_json(
                method, path, body, max_bytes=_DISCOVERY_MAX_BYTES, too_large_code="response_too_large",
            )
        except http.client.HTTPException as exc:
            raise HextileClientError(unknown_message, kind=unknown_kind) from exc
        except HextileClientError as exc:
            malformed = exc.kind == "other" and exc.status_code is not None and 200 <= exc.status_code < 300
            oversize = exc.status_code == 413 and exc.kind == "other"
            if exc.kind == "app_down" or malformed or oversize:
                raise HextileClientError(
                    unknown_message, kind=unknown_kind, status_code=exc.status_code,
                ) from exc
            raise _public_status_error(exc) from exc
        try:
            return project(payload)
        except HextileClientError as exc:
            raise HextileClientError(
                unknown_message, kind=unknown_kind, status_code=exc.status_code,
            ) from exc

    def get_app_preferences(self) -> Any:
        """GET /api/settings projected to the safe preference fields."""
        return _project_preferences(self._read_status("/api/settings"))

    def get_agent_preferences(self) -> dict[str, Any]:
        """GET /api/agent/preferences projected to {content, revision}; the file path is dropped."""
        try:
            payload = self.get_json(
                "/api/agent/preferences", max_bytes=_AGENT_PREFERENCES_MAX_BYTES,
                too_large_code="preferences_too_large",
            )
        except HextileClientError as exc:
            mapped = _agent_preferences_refusal(exc)
            if mapped is exc:
                raise
            raise mapped from exc
        return _project_agent_preferences(payload)

    def save_agent_preferences(self, content: Any, base_revision: Any) -> dict[str, Any]:
        """POST /api/agent/preferences: whole document replace checked against base_revision.

        No request_id: the revision check makes a resend harmless.
        """
        if type(content) is not dict:
            raise HextileClientError("content must be the whole agent-preferences JSON object",
                                     kind="other", status_code=422)
        if type(base_revision) is not str or not 1 <= len(base_revision) <= 512:
            raise HextileClientError("base_revision must come from get_agent_preferences or the last save",
                                     kind="other", status_code=422)
        try:
            payload = self.post_json(
                "/api/agent/preferences", {"content": content, "base_revision": base_revision},
            )
        except HextileClientError as exc:
            mapped = _agent_preferences_refusal(exc)
            if mapped is exc:
                raise
            raise mapped from exc
        return _project_agent_preferences(payload)

    def update_app_preferences(self, changes: Any) -> Any:
        """PATCH /api/settings with one closed partial object. Never replay an uncertain write."""
        body = _preference_changes(changes)
        newer = _NEWER_PREFERENCES & body.keys()
        if newer:
            # An older peer would apply the other keys and silently drop these.
            current = self.get_app_preferences()
            missing = sorted(key for key in newer if key not in current)
            if missing:
                raise HextileClientError(
                    "Preference unavailable on this APP peer: " + ", ".join(missing),
                    kind="other", status_code=501,
                )

        def project(result: Any) -> dict[str, Any]:
            preferences = _project_preferences(result, required_fields=body.keys())
            for tool in ("offset", "mirror", "depinch", "mobius_warp", "kaleidoscope"):
                key = f"edit_{tool}_enabled"
                requested = body.get(key)
                if requested is not None and preferences[key] is not requested:
                    raise _discovery_malformed(
                        f"{_render_transform_label(tool)} preference acknowledgement did not match the change",
                    )
            return preferences

        return self._write_status(
            "PATCH", "/api/settings", body, project,
            unknown_message=_SETTINGS_UNKNOWN, unknown_kind="settings_outcome_unknown",
        )

    def get_storage_summary(self, refresh: Any = False) -> Any:
        """GET /api/storage. Omitted refresh keeps the native memoized scan."""
        if refresh is False:
            params = None
        elif refresh is True:
            params = {"refresh": "true"}
        else:
            raise HextileClientError("refresh must be a boolean", kind="other", status_code=422)
        return _project_storage_summary(self._read_status("/api/storage", params=params))

    def get_cache_buckets(self) -> Any:
        """GET /api/cache/stats without cache directory locators."""
        return _project_cache_buckets(self._read_status("/api/cache/stats"))

    def clear_disposable_cache(self, bucket: Any = None) -> Any:
        """POST the existing disposable clear route. Do not replay an uncertain clear."""
        if bucket is None:
            path = "/api/cache/clear"
        elif type(bucket) is str and _STATUS_TOKEN.fullmatch(bucket) is not None:
            path = "/api/cache/clear/" + urllib.parse.quote(bucket, safe="")
        else:
            raise HextileClientError("bucket must be a cache bucket name", kind="other", status_code=422)
        return self._write_status(
            "POST", path, None, _project_clear_result,
            unknown_message=_CACHE_UNKNOWN, unknown_kind="cache_outcome_unknown",
        )

    def get_license_status(self) -> Any:
        """GET /api/license/status. Current entitlement only; no tier probe."""
        return _project_license_status(self._read_status("/api/license/status"))

    def search_docs(self, query: Any, limit: Any = None) -> Any:
        """GET /api/docs/search. Public docs bundled with this APP version."""
        if type(query) is not str or not 1 <= len(query) <= 200:
            raise HextileClientError(
                "query must be a string of 1..200 characters", kind="other", status_code=422,
            )
        params: dict[str, Any] = {"q": query}
        if limit is not None:
            if type(limit) is not int or not 1 <= limit <= 10:
                raise HextileClientError(
                    "limit must be an integer 1..10", kind="other", status_code=422,
                )
            params["limit"] = limit
        return self._read_status("/api/docs/search", params=params)

    def read_doc(self, path: Any, section: Any = None) -> Any:
        """GET /api/docs/read. One page, or one section when section is set."""
        if type(path) is not str or not 1 <= len(path) <= 200:
            raise HextileClientError(
                "path must be a non-empty string of at most 200 characters",
                kind="other", status_code=422,
            )
        params: dict[str, Any] = {"path": path}
        if section is not None:
            if type(section) is not str or len(section) > 200:
                raise HextileClientError(
                    "section must be a string of at most 200 characters",
                    kind="other", status_code=422,
                )
            params["section"] = section
        return self._read_status("/api/docs/read", params=params)

    def _require_native_render(self, *, still_profile: str | None = None,
                               fractal_still_capture: bool = False,
                               sequence_inputs: bool = False, preview_inspector: bool = False,
                               shader_recovery: bool = False,
                               preservation: bool = False, raster_policy: bool = False,
                               render_route: Mapping[str, Any] | None = None,
                               reframe: bool = False, reframe_direct: bool = False) -> None:
        """New native semantics require an explicitly advertised peer contract."""
        try:
            capabilities = self.get_capabilities()
        except HextileClientError as exc:
            if exc.status_code == 404:
                raise HextileClientError("Native render contract unavailable on this APP peer",
                                         kind="other", status_code=501) from exc
            raise
        native = capabilities.get("native_render") if type(capabilities) is dict else None
        if (type(native) is not dict or native.get("contract") != "native-render/1"
                or type(native.get("sequences")) is not dict
                or type(native.get("stills")) is not dict
                or preview_inspector and (type(native.get("shader_preview")) is not dict
                    or native["shader_preview"].get("profile") != "shader-export-preview/2")
                or shader_recovery and (type(native['sequences'].get('shader')) is not dict
                    or type(native['sequences']['shader'].get('recovery')) is not dict
                    or native['sequences']['shader']['recovery'].get('profile') != 'shader-sequence-recovery/1')
                or still_profile is not None and still_profile not in native["stills"]
                or raster_policy and (type(native.get("shader_raster_policy")) is not dict
                    or native["shader_raster_policy"].get("profile") != "shader-raster-policy/1")
                or reframe and (type(native.get("shader_reframe_output")) is not dict
                    or native["shader_reframe_output"].get("profile") != _REFRAME_PROFILE)
                or reframe_direct and (type(native.get("shader_reframe_render")) is not dict
                    or native["shader_reframe_render"].get("field") != "preserve_360"
                    or native["shader_reframe_render"].get("direct_profile") != _REFRAME_DIRECT_PROFILE)
                or preservation and (type(native.get("shader_dome_preservation")) is not dict
                    or native["shader_dome_preservation"].get("field") != "preserve_360"
                    or type(native["shader_dome_preservation"].get("profiles")) is not list
                    or "shader-dome-from-360/1" not in native["shader_dome_preservation"].get("profiles", []))
                or sequence_inputs and (type(native['sequences'].get('shader')) is not dict
                    or type(native['sequences']['shader'].get('input_snapshot')) is not dict
                    or native['sequences']['shader']['input_snapshot'].get('contract') != 'shader-sequence-input/1')
                or fractal_still_capture and native.get("fractal_still_capture") != {
                    "protocol": "fractal_capture/1", "producer": "mounted_finished_preview",
                    "static_frame": True, "animated_sample": True}):
            raise HextileClientError("Native render contract unavailable on this APP peer",
                                     kind="other", status_code=501)
        if render_route is None or render_route.get("route") == "native":
            return
        rows = native.get("render_routes")
        match = next((row for row in rows if isinstance(row, Mapping) and row.get("route") == render_route["route"]),
                     None) if isinstance(rows, list) else None
        if not isinstance(match, Mapping) or match.get("available") is not True:
            reason = match.get("reason") if isinstance(match, Mapping) and type(match.get("reason")) is str else "no_capable_client"
            raise HextileClientError(reason, kind="other", status_code=409)

    def describe_image(self, body: Mapping[str, Any]) -> Any:
        """Ask APP to caption one exact local source; never open image bytes here."""
        return self.post_json(
            "/api/prompts/describe-source", body, timeout=LONG_OPERATION_TIMEOUT_S
        )

    def _require_render_transform_contract(self, base: str, operation: _RenderTransform) -> None:
        # Legacy APPs expose these same routes. Qualify the peer before sending a write.
        try:
            response = self.request_json(
                "GET", base + "api/plugins/catalog", max_bytes=_DISCOVERY_MAX_BYTES,
                too_large_code="response_too_large", follow_redirects=False,
            )
            # Discovery redaction can obscure contradictory fields in a peer's catalog.
            catalog = _project_plugin_catalog(response) if operation == "offset" else _checked_plugin_catalog(response)
        except HextileClientError as exc:
            if exc.kind == "app_down":
                raise HextileClientError(APP_DOWN_MSG, kind="app_down") from exc
            if exc.kind == "http" and exc.status_code in {404, 405}:
                raise _render_transform_update_required(operation) from exc
            if exc.kind == "other" and exc.status_code != 413:
                raise _render_transform_update_required(operation) from exc
            raise _render_transform_refusal(exc, operation) from exc
        except http.client.HTTPException as exc:
            raise HextileClientError(
                "The APP did not return its plugin catalog.", status_code=502, kind="other",
            ) from exc
        access = _render_transform_bake_access(catalog, operation)
        if access is None:
            raise _render_transform_update_required(operation)
        if operation != "offset" and access["available"] is False:
            raise HextileClientError(
                f"{_render_transform_label(operation)} is unavailable. Check get_plugin_catalog for its availability.",
                status_code=409, kind="http", code="plugin_operation_unavailable",
            )

    def apply_render_offset(
        self, render_id: str, parent_id: str, yaw: float, pitch: float, roll: float = 0,
        output_format: str = "png",
    ) -> dict[str, Any]:
        """Make one native commit attempt from the specified saved graph node."""
        if not _render_transform_id(render_id) or not _render_transform_id(parent_id):
            raise HextileClientError("Offset needs an exact render_id and parent_id.", status_code=422, kind="other")
        if not all(_render_transform_angle(angle) for angle in (yaw, pitch, roll)):
            raise HextileClientError("Offset angles must be finite numbers in degrees.", status_code=422, kind="other")
        if output_format not in ("png", "jpg"):
            raise HextileClientError("Offset output_format must be png or jpg.", status_code=422, kind="other")
        return self._apply_render_transform("offset", render_id, {
            "parent_id": parent_id, "yaw": yaw, "pitch": pitch, "roll": roll, "output_format": output_format,
        })

    def apply_render_mirror(
        self, render_id: str, parent_id: str, mode: str, axis_yaw: float, axis_pitch: float,
        output_format: object = _MIRROR_DEFAULT_FORMAT,
    ) -> dict[str, Any]:
        """Bake a spherical Mirror from an exact saved source."""
        if not _render_transform_id(render_id) or not _render_transform_id(parent_id):
            raise HextileClientError("Mirror needs an exact render_id and parent_id.", status_code=422, kind="other")
        if mode not in _MIRROR_MODES:
            raise HextileClientError("Mirror mode must be fold or reflect.", status_code=422, kind="other")
        if (not _render_transform_angle(axis_yaw) or not _render_transform_angle(axis_pitch)
                or not -90 <= axis_pitch <= 90):
            raise HextileClientError("Mirror axes must be finite and axis_pitch must be within [-90, 90] degrees.",
                                     status_code=422, kind="other")
        body: dict[str, Any] = {"parent_id": parent_id, "mode": mode, "axis_yaw": axis_yaw, "axis_pitch": axis_pitch}
        if output_format is not _MIRROR_DEFAULT_FORMAT:
            if output_format not in ("png", "jpg"):
                raise HextileClientError("Mirror output_format must be png or jpg.", status_code=422, kind="other")
            body["output_format"] = output_format
        return self._apply_render_transform("mirror", render_id, body)

    def apply_render_depinch(
        self, render_id: str, parent_id: str, strength: float, curve: float,
        pole: str = "north", radius: float = 1, output_format: str = "png",
    ) -> dict[str, Any]:
        """Bake one De-Pinch edit from an exact saved source."""
        if not _render_transform_id(render_id) or not _render_transform_id(parent_id):
            raise HextileClientError("De-Pinch needs an exact render_id and parent_id.", status_code=422, kind="other")
        if not _valid_depinch_params(pole, strength, curve, radius):
            raise HextileClientError(
                "De-Pinch needs a north or south pole, strength in [0, 1], finite curve >= 1, and radius in (0, 1].",
                status_code=422, kind="other",
            )
        if output_format not in ("png", "jpg"):
            raise HextileClientError("De-Pinch output_format must be png or jpg.", status_code=422, kind="other")
        return self._apply_render_transform("depinch", render_id, {
            "parent_id": parent_id, "pole": pole, "strength": strength, "curve": curve,
            "radius": radius, "output_format": output_format,
        })

    def apply_render_mobius_warp(
        self, render_id: str, parent_id: str, yaw: float, pitch: float, zoom: float,
        roll: float = 0, twist: float = 0, twist_reach: float = 0.5, twist_curve: str = "smooth",
        twist_core: float = 0, output_format: str = "png",
    ) -> dict[str, Any]:
        """Bake one Möbius Warp edit from an exact saved source."""
        if not _render_transform_id(render_id) or not _render_transform_id(parent_id):
            raise HextileClientError("Möbius Warp needs an exact render_id and parent_id.", status_code=422, kind="other")
        params = {
            "yaw": yaw, "pitch": pitch, "zoom": zoom, "roll": roll, "twist": twist,
            "twist_reach": twist_reach, "twist_curve": twist_curve, "twist_core": twist_core,
        }
        if not _valid_mobius_warp_params(params):
            raise HextileClientError(
                "Möbius Warp needs finite numeric parameters, positive zoom, and a supported twist_curve.",
                status_code=422, kind="other",
            )
        if output_format not in ("png", "jpg"):
            raise HextileClientError("Möbius Warp output_format must be png or jpg.", status_code=422, kind="other")
        return self._apply_render_transform("mobius_warp", render_id, {
            "parent_id": parent_id, **params, "output_format": output_format,
        })

    def apply_render_kaleidoscope(
        self, render_id: str, parent_id: str, mode: str = "radial",
        aim_yaw: float = 0, aim_pitch: float = 0, phase: float = 0, source_angle: float = 0,
        segments: int = 12, preset: str = "2_3_3", order_n: int = 6,
        output_format: str = "png",
    ) -> dict[str, Any]:
        """Bake one Kaleidoscope edit from an exact saved source, in either shape mode."""
        if not _render_transform_id(render_id) or not _render_transform_id(parent_id):
            raise HextileClientError("Kaleidoscope needs an exact render_id and parent_id.",
                                     status_code=422, kind="other")
        if mode not in _KALEIDOSCOPE_MODES:
            raise HextileClientError("Kaleidoscope mode must be radial or spherical.",
                                     status_code=422, kind="other")
        if not all(_render_transform_angle(angle)
                   for angle in (aim_yaw, aim_pitch, phase, source_angle)):
            raise HextileClientError("Kaleidoscope angles must be finite numbers in degrees.",
                                     status_code=422, kind="other")
        if not -90 <= aim_pitch <= 90:
            raise HextileClientError("Kaleidoscope aim_pitch must be within [-90, 90] degrees.",
                                     status_code=422, kind="other")
        if type(segments) is not int or type(order_n) is not int:
            raise HextileClientError("Kaleidoscope segments and order_n must be integers.",
                                     status_code=422, kind="other")
        if type(preset) is not str or preset not in _KALEIDOSCOPE_PRESETS:
            raise HextileClientError(
                "Kaleidoscope preset must be 2_2_n, 2_3_3, 2_3_4, or 2_3_5.",
                status_code=422, kind="other",
            )
        if mode == "radial" and not (4 <= segments <= 48 and segments % 2 == 0):
            raise HextileClientError("Kaleidoscope radial segments must be an even integer from 4 to 48.",
                                     status_code=422, kind="other")
        if preset == "2_2_n" and not 2 <= order_n <= 24:
            raise HextileClientError("Kaleidoscope 2_2_n needs an order_n from 2 to 24.",
                                     status_code=422, kind="other")
        if output_format not in ("png", "jpg"):
            raise HextileClientError("Kaleidoscope output_format must be png or jpg.",
                                     status_code=422, kind="other")
        return self._apply_render_transform("kaleidoscope", render_id, {
            "parent_id": parent_id, "mode": mode, "aim_yaw": aim_yaw, "aim_pitch": aim_pitch,
            "phase": phase, "source_angle": source_angle, "segments": segments,
            "preset": preset, "order_n": order_n, "output_format": output_format,
        })

    def _apply_render_transform(
        self, operation: _RenderTransform, render_id: str, body: dict[str, Any],
    ) -> dict[str, Any]:
        base = self._url("/")
        self._require_render_transform_contract(base, operation)
        status = None
        route = operation.replace("_", "-")
        try:
            result = self.request_json(
                "POST", base + f"api/renders/{render_id}/{route}", body, timeout=LONG_OPERATION_TIMEOUT_S,
                max_bytes=_RENDER_TRANSFORM_ACK_MAX_BYTES, too_large_code=f"{operation}_ack_too_large",
                follow_redirects=False,
            )
            if (type(result) is dict and result.get("render_id") == render_id
                    and _render_transform_id(result.get("node_id"), RENDER_TRANSFORM_NODE_ID_PATTERN)
                    and (operation not in _RENDER_TRANSFORMS_REQUIRE_DISTINCT_CHILD
                         or result["node_id"] != body["parent_id"])
                    and _render_transform_dimensions(result)):
                return {
                    "render_id": render_id, "parent_id": body["parent_id"], "node_id": result["node_id"],
                    "width": result["width"], "height": result["height"],
                }
        except HextileClientError as exc:
            status = exc.status_code
            # A native 4xx refusal occurs before commit. A server error can occur after publication.
            if exc.kind == "http" and status is not None and 400 <= status < 500 and status != 408:
                raise _render_transform_refusal(exc, operation) from exc
            if exc.kind in {ENDPOINT_UNVERIFIED, UNSUPPORTED_CONNECTIVITY}:
                raise
        except http.client.HTTPException:
            pass
        kind = f"{operation}_outcome_unknown"
        reconcile = f"list_render_{_render_transform_plural(operation)}"
        raise HextileClientError(
            f"{_render_transform_label(operation)} outcome is unknown.", status_code=status, kind=kind, code=kind,
            next_step=f"Use {reconcile} with the original render_id and parent_id to check the "
                      "committed nodes. Use the node_id if known. Report any ambiguity. Do not replay the write.",
            receipt={"state": "unknown", "render_id": render_id, "parent_id": body["parent_id"],
                     "reconcile": reconcile},
        )

    def list_render_offsets(
        self, render_id: str, parent_id: str | None = None, node_id: str | None = None,
        limit: int = RENDER_TRANSFORM_PAGE_SIZE, after_node_id: str | None = None,
    ) -> dict[str, Any]:
        """Project a bounded page of final Offset nodes from the existing native graph."""
        return self._list_render_transforms("offset", render_id, parent_id, node_id, limit, after_node_id)

    def list_render_mirrors(
        self, render_id: str, parent_id: str | None = None, node_id: str | None = None,
        limit: int = RENDER_TRANSFORM_PAGE_SIZE, after_node_id: str | None = None,
    ) -> dict[str, Any]:
        """Project a bounded page of final Mirror nodes even when bake is disabled."""
        return self._list_render_transforms("mirror", render_id, parent_id, node_id, limit, after_node_id)

    def list_render_depinches(
        self, render_id: str, parent_id: str | None = None, node_id: str | None = None,
        limit: int = RENDER_TRANSFORM_PAGE_SIZE, after_node_id: str | None = None,
    ) -> dict[str, Any]:
        """Project a bounded page of committed De-Pinch nodes, including native image promotions."""
        return self._list_render_transforms("depinch", render_id, parent_id, node_id, limit, after_node_id)

    def list_render_mobius_warps(
        self, render_id: str, parent_id: str | None = None, node_id: str | None = None,
        limit: int = RENDER_TRANSFORM_PAGE_SIZE, after_node_id: str | None = None,
    ) -> dict[str, Any]:
        """Project a bounded page of committed Möbius Warp nodes."""
        return self._list_render_transforms("mobius_warp", render_id, parent_id, node_id, limit, after_node_id)

    def list_render_kaleidoscopes(
        self, render_id: str, parent_id: str | None = None, node_id: str | None = None,
        limit: int = RENDER_TRANSFORM_PAGE_SIZE, after_node_id: str | None = None,
    ) -> dict[str, Any]:
        """Project a bounded page of committed Kaleidoscope nodes, in either shape mode."""
        return self._list_render_transforms("kaleidoscope", render_id, parent_id, node_id, limit, after_node_id)

    def _list_render_transforms(
        self, operation: _RenderTransform, render_id: str, parent_id: str | None, node_id: str | None,
        limit: int, after_node_id: str | None,
    ) -> dict[str, Any]:
        label = _render_transform_label(operation)
        collection = _render_transform_plural(operation)
        if (not _render_transform_id(render_id)
                or parent_id is not None and not _render_transform_id(parent_id)
                or node_id is not None and not _render_transform_id(node_id, RENDER_TRANSFORM_NODE_ID_PATTERN)
                or after_node_id is not None and not _render_transform_id(after_node_id, RENDER_TRANSFORM_NODE_ID_PATTERN)
                or type(limit) is not int or not 1 <= limit <= RENDER_TRANSFORM_PAGE_MAX
                or node_id is not None and after_node_id is not None):
            raise HextileClientError(f"Invalid {label} graph filters or page size.", status_code=422, kind="other")
        try:
            graph = self.request_json(
                "GET", f"/api/renders/{render_id}/graph", max_bytes=_RENDER_TRANSFORM_GRAPH_MAX_BYTES,
                too_large_code=f"{operation}_graph_too_large", follow_redirects=False,
            )
        except HextileClientError as exc:
            if exc.kind == "app_down":
                raise HextileClientError(APP_DOWN_MSG, kind="app_down") from exc
            if exc.kind == "other" and exc.status_code == 413:
                raise HextileClientError(f"The render graph exceeds the {label} read limit.", status_code=413,
                                         kind="other", code=f"{operation}_graph_too_large") from exc
            if exc.kind == "other" and 200 <= (exc.status_code or 0) < 300:
                raise HextileClientError("Invalid render graph response.", status_code=502, kind="other") from exc
            raise _render_transform_refusal(exc, operation) from exc
        except http.client.HTTPException as exc:
            raise HextileClientError("The APP did not return the render graph.", status_code=502, kind="other") from exc
        if type(graph) is not dict or type(graph.get("nodes")) is not list:
            raise HextileClientError("Invalid render graph response.", status_code=502, kind="other")
        rows = []
        past_cursor = after_node_id is None
        # Historical graph writers could omit status on committed nodes.
        node_parent_edges = operation in _RENDER_TRANSFORMS_WITH_NODE_PARENT
        default_status = "final" if node_parent_edges else None
        for node in reversed(graph["nodes"]):
            if (type(node) is not dict or node.get("op") != operation
                    or node.get("status", default_status) != "final"
                    or node_id is not None and node.get("id") != node_id):
                continue
            parent = node.get("parent")
            if node_parent_edges and type(parent) is dict:
                # Keep same-graph edges and redact external lineage, including private paths.
                parent = parent.get("node_id") if parent.get("kind") == "node" else None
            if parent_id is not None and parent != parent_id:
                continue
            if not past_cursor:
                past_cursor = node.get("id") == after_node_id
                continue
            if len(rows) == limit:
                return {"render_id": render_id, collection: rows, "next_after_node_id": rows[-1]["node_id"]}
            rows.append(_project_render_transform_node(node, operation, parent))
        if not past_cursor:
            raise HextileClientError(f"{label} page cursor is stale. Start a new page.", status_code=409,
                                     kind="other", code=f"{operation}_cursor_stale")
        return {"render_id": render_id, collection: rows, "next_after_node_id": None}

    def _reframe_path(self, render_id: str, shot_id: str | None = None) -> str:
        path = f"/api/renders/{urllib.parse.quote(render_id, safe='')}/reframes"
        return f"{path}/{urllib.parse.quote(shot_id, safe='')}" if shot_id is not None else path

    @staticmethod
    def _reframe_refusal(exc: HextileClientError) -> HextileClientError:
        if exc.kind != "http" or not exc.body:
            return exc
        try:
            detail = json.loads(exc.body).get("detail")
        except (ValueError, AttributeError):
            return exc
        if detail is None:
            return exc
        code = detail.get("code") if isinstance(detail, dict) else None
        message = detail if isinstance(detail, str) else "Native Reframe operation refused."
        return HextileClientError(message, status_code=exc.status_code, kind=exc.kind,
                                  body=exc.body, code=code if isinstance(code, str) else None,
                                  receipt={"detail": detail})

    def _reframe_write(self, method: str, path: str, body: Mapping[str, Any] | None,
                       *, render_id: str, shot_id: str | None = None) -> Any:
        next_step = ("Read the same shot to check whether deletion completed before trying again."
                     if shot_id is not None else
                     "Use list_reframe_shots for this render, then read_reframe_shot to confirm a match. "
                     "Report ambiguity before trying again.")
        try:
            result = self.request_json(method, path, body, timeout=LONG_OPERATION_TIMEOUT_S,
                                       follow_redirects=False)
            if shot_id is not None:
                valid = (isinstance(result, dict) and result.get("success") is True
                         and result.get("data") == {"render_id": render_id, "shot_id": shot_id})
            else:
                valid = (isinstance(result, dict) and isinstance(result.get("id"), str)
                         and re.fullmatch(r"[0-9a-f]{12}", result["id"]) is not None
                         and result.get("source_node_id") == body["source_node_id"]
                         and {"file", "created_at", "projection", "fov", "pan", "tilt", "roll",
                              "width", "height", "encoding"} <= result.keys())
            if valid:
                return result
        except HextileClientError as exc:
            malformed_success = exc.kind == "other" and 200 <= (exc.status_code or 0) < 300
            if exc.kind != "app_down" and not malformed_success:
                raise self._reframe_refusal(exc)
        except http.client.HTTPException:
            pass
        raise HextileClientError("Reframe shot outcome unknown.", kind="reframe_shot_outcome_unknown",
                                 next_step=next_step)

    def capture_reframe_shot(self, render_id: str, body: Mapping[str, Any]) -> Any:
        return self._reframe_write("POST", self._reframe_path(render_id), body, render_id=render_id)

    def list_reframe_shots(self, render_id: str, limit: int = 50,
                           after_shot_id: str | None = None) -> Any:
        try:
            page = self.get_json(self._reframe_path(render_id),
                                 params={"limit": limit, "after_shot_id": after_shot_id},
                                 max_bytes=256 * 1024, too_large_code="reframe_page_too_large")
        except HextileClientError as exc:
            raise self._reframe_refusal(exc)
        if isinstance(page, dict) and isinstance(page.get("shots"), list) and "next_after_shot_id" not in page:
            raise HextileClientError("Update the APP to use bounded Reframe shot listing.", status_code=501,
                                     kind="other", code="reframe_update_required")
        if (not isinstance(page, dict) or not isinstance(page.get("shots"), list)
                or len(page["shots"]) > limit):
            raise HextileClientError("Invalid bounded Reframe shot page.", status_code=502, kind="other")
        return page

    def read_reframe_shot(self, render_id: str, shot_id: str, variant: str = "metadata") -> Any:
        path = self._reframe_path(render_id, shot_id)
        try:
            if variant == "metadata":
                return self.get_json(path, max_bytes=16 * 1024, too_large_code="reframe_shot_too_large")
            if variant != "preview":
                raise HextileClientError("Expected metadata or preview.", status_code=422, kind="other")
            headers = {**_REQUEST_HEADERS.get(), "X-Hextile-Agent": "mcp", "Accept": "image/jpeg"}
            request = urllib.request.Request(self._url(path + "/image?variant=preview"), headers=headers)
            opener = self._opener or urllib.request.urlopen
            cap = 1024 * 1024
            with opener(request, timeout=self.timeout) as response:
                data = response.read(cap + 1)
                if len(data) > cap:
                    raise HextileClientError("Reframe preview exceeds bounded output.", status_code=413,
                                             kind="other")
                if (response.headers.get("Content-Type", "").split(";", 1)[0].lower() != "image/jpeg"
                        or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9")):
                    raise HextileClientError("Invalid Reframe preview.", status_code=502, kind="other")
                return data
        except HextileClientError as exc:
            raise self._reframe_refusal(exc)
        except urllib.error.HTTPError as exc:
            failure = HextileClientError("Native Reframe preview refused.", status_code=exc.code, kind="http",
                                         body=(exc.read(_ERROR_BODY_SNIPPET) or b"").decode("utf-8", "replace"))
            raise self._reframe_refusal(failure) from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            raise HextileClientError(APP_DOWN_MSG, kind="app_down") from exc

    def delete_reframe_shot(self, render_id: str, shot_id: str) -> Any:
        return self._reframe_write("DELETE", self._reframe_path(render_id, shot_id), None,
                                   render_id=render_id, shot_id=shot_id)

    # Reframes and their renders (T3.12): the native /api/reframe routes, one call each.
    def _film_write(self, path: str, body: Mapping[str, Any], *, operation: str, next_step: str) -> Any:
        try:
            result = self.request_json("POST", path, body, timeout=LONG_OPERATION_TIMEOUT_S,
                                       follow_redirects=False, max_bytes=2 * 1024 * 1024,
                                       too_large_code="reframe_reply_too_large")
            if isinstance(result, dict):
                return result
        except HextileClientError as exc:
            malformed_success = exc.kind == "other" and 200 <= (exc.status_code or 0) < 300
            untyped_500 = exc.kind == "http" and (exc.status_code or 0) >= 500 and self._reframe_code(exc) is None
            if exc.kind != "app_down" and not malformed_success and not untyped_500:
                raise self._reframe_refusal(exc)
        except http.client.HTTPException:
            pass
        raise HextileClientError(f"Reframe {operation} outcome unknown.",
                                 kind=f"reframe_{operation}_outcome_unknown", next_step=next_step)

    def _film_read(self, method: str, path: str, body: Mapping[str, Any] | None = None, *,
                   params: Mapping[str, Any] | None = None, max_bytes: int = 512 * 1024) -> Any:
        try:
            return self.request_json(method, path, body, params=params, timeout=LONG_OPERATION_TIMEOUT_S,
                                     max_bytes=max_bytes, too_large_code="reframe_reply_too_large")
        except HextileClientError as exc:
            raise self._reframe_refusal(exc)

    @staticmethod
    def _reframe_code(exc: HextileClientError) -> Optional[str]:
        """The native refusal code in a structured error body, or None for an untyped failure."""
        try:
            detail = json.loads(exc.body or "").get("detail")
        except (ValueError, AttributeError):
            return None
        code = detail.get("code") if isinstance(detail, dict) else None
        return code if isinstance(code, str) else None

    @staticmethod
    def _film_id(value: str) -> str:
        return urllib.parse.quote(value, safe="")

    def create_reframe_sequence(self, body: Mapping[str, Any]) -> Any:
        """POST /api/reframe/sequences"""
        return self._film_write(
            "/api/reframe/sequences", body, operation="create",
            next_step="Send create_reframe_sequence again with the same request_id and retry true.")

    def get_reframe_sequence(self, sequence_id: str, query: Mapping[str, Any] | None = None) -> Any:
        """GET /api/reframe/sequences/{id}"""
        return self._film_read("GET", f"/api/reframe/sequences/{self._film_id(sequence_id)}", params=query)

    def edit_reframe_sequence(self, sequence_id: str, body: Mapping[str, Any]) -> Any:
        """POST /api/reframe/sequences/{id}/edits"""
        return self._film_write(
            f"/api/reframe/sequences/{self._film_id(sequence_id)}/edits", body, operation="edit",
            next_step="Send edit_reframe_sequence again with the same request_id and retry true, "
                      "or read get_reframe_sequence for the current revision.")

    def look_at_reframe(self, sequence_id: str, body: Mapping[str, Any]) -> Any:
        """POST /api/reframe/sequences/{id}/look (base64 JPEGs)"""
        return self._film_read("POST", f"/api/reframe/sequences/{self._film_id(sequence_id)}/look", body,
                               max_bytes=48 * 1024 * 1024)

    def preflight_reframe_render(self, body: Mapping[str, Any]) -> Any:
        """POST /api/reframe/renders/preflight"""
        return self._film_read("POST", "/api/reframe/renders/preflight", body)

    def render_reframe(self, body: Mapping[str, Any]) -> Any:
        """POST /api/reframe/renders"""
        return self._film_write(
            "/api/reframe/renders", body, operation="render",
            next_step="Send render_reframe again with the same request_id and retry true, "
                      "or read get_reframe_render.")

    def get_reframe_render(self, request_id: str) -> Any:
        """GET /api/reframe/renders/{request_id}"""
        return self._film_read("GET", f"/api/reframe/renders/{self._film_id(request_id)}")

    def cancel_reframe_render(self, request_id: str) -> Any:
        """POST /api/reframe/renders/{request_id}/cancel"""
        return self._film_write(
            f"/api/reframe/renders/{self._film_id(request_id)}/cancel", {}, operation="cancel",
            next_step="Read get_reframe_render to see whether the render stopped.")

    # Convert (T7.2): the native /api/convert routes, one call each. Every refusal is {code, message, next}.
    @staticmethod
    def _convert_refusal(exc: HextileClientError) -> HextileClientError:
        """The app's own refusal: its code, message and next step, not the raw HTTP text."""
        try:
            detail = json.loads(exc.body or "").get("detail") if exc.kind == "http" else None
        except (ValueError, AttributeError):
            return exc
        if isinstance(detail, str) and detail != "Not Found":
            detail = {"message": detail}
        if not isinstance(detail, dict) or type(detail.get("message")) is not str:
            return exc
        code, following = detail.get("code"), detail.get("next", detail.get("next_step"))
        return HextileClientError(detail["message"], status_code=exc.status_code, kind=exc.kind, body=exc.body,
                                  code=code if type(code) is str else None,
                                  next_step=following if type(following) is str else None)

    def _convert_read(self, path: str, body: Mapping[str, Any]) -> Any:
        try:
            result = self.request_json("POST", path, body, timeout=LONG_OPERATION_TIMEOUT_S,
                                       max_bytes=2 * 1024 * 1024, too_large_code="convert_reply_too_large")
        except HextileClientError as exc:
            raise self._convert_refusal(exc) from exc
        if not isinstance(result, dict):
            raise HextileClientError("Malformed Convert reply from the APP.", kind="other")
        return result

    def _convert_write(self, path: str, body: Mapping[str, Any], *, lost: str, next_step: str) -> Any:
        """A write whose reply was lost says so and how to find out; a refusal is passed on as it is."""
        try:
            result = self.request_json("POST", path, body, timeout=LONG_OPERATION_TIMEOUT_S, follow_redirects=False,
                                       max_bytes=2 * 1024 * 1024, too_large_code="convert_reply_too_large")
            if isinstance(result, dict):
                return result
        except HextileClientError as exc:
            malformed_success = exc.kind == "other" and 200 <= (exc.status_code or 0) < 300
            untyped_500 = exc.kind == "http" and (exc.status_code or 0) >= 500 and self._reframe_code(exc) is None
            too_large = exc.kind == "other" and exc.status_code == 413
            if exc.kind != "app_down" and not malformed_success and not untyped_500 and not too_large:
                raise self._convert_refusal(exc) from exc
        except http.client.HTTPException:
            pass
        raise HextileClientError(lost, kind="convert_outcome_unknown", code="convert_outcome_unknown",
                                 next_step=next_step)

    def inspect_sequence_convert(self, body: Mapping[str, Any]) -> Any:
        return self._convert_read("/api/convert/inspect", body)

    def preview_sequence_convert(self, body: Mapping[str, Any]) -> bytes:
        """One JPEG of the result."""
        headers = {**_REQUEST_HEADERS.get(), "X-Hextile-Agent": "mcp", "Accept": "image/jpeg",
                   "Content-Type": "application/json"}
        request = urllib.request.Request(self._url("/api/convert/picture"), data=json.dumps(body).encode("utf-8"),
                                         headers=headers, method="POST")
        opener = self._opener or urllib.request.urlopen
        cap = 16 * 1024 * 1024
        try:
            with opener(request, timeout=LONG_OPERATION_TIMEOUT_S) as response:
                data = response.read(cap + 1)
        except urllib.error.HTTPError as exc:
            raw = (exc.read(_ERROR_BODY_SNIPPET) or b"").decode("utf-8", "replace")
            raise self._convert_refusal(HextileClientError(
                f"HTTP {exc.code} POST /api/convert/picture: {raw}", status_code=exc.code, kind="http",
                body=raw)) from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            raise HextileClientError(APP_DOWN_MSG, kind="app_down") from exc
        if len(data) > cap or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
            raise HextileClientError("Malformed Convert picture from the APP.", kind="other")
        return data

    def show_sequence_convert(self, body: Mapping[str, Any]) -> Any:
        """Send these settings to the page that has the sequence open."""
        return self._convert_read("/api/convert/show", body)

    def convert_sequence(self, body: Mapping[str, Any]) -> Any:
        return self._convert_write(
            "/api/convert/requests", body, lost="No answer came back, so it is not known whether this was accepted.",
            next_step="Send exactly the same convert_sequence again with the same request_id: it is never made twice. "
                      "If the app was closed, open it first.")

    def get_sequence_convert_requests(self, body: Mapping[str, Any]) -> Any:
        return self._convert_read("/api/convert/requests/read", body)

    def stop_sequence_convert(self, body: Mapping[str, Any]) -> Any:
        return self._convert_write(
            "/api/convert/requests/stop", body, lost="No answer came back, so it is not known whether these stopped.",
            next_step="Read get_sequence_convert_requests with the same request_ids.")

    def get_unreal_export_catalog(self) -> Any:
        return self.get_json("/api/renders/unreal-export/catalog")

    def preflight_unreal_export(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        return self.post_json(f"/api/renders/{rid}/export/preflight", body)

    def preflight_file_export(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        return self.post_json(f"/api/renders/{rid}/export/file-preflight", body)

    def export_render_file(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        try:
            receipt = self.post_json(
                f"/api/renders/{rid}/export", body, timeout=LONG_OPERATION_TIMEOUT_S
            )
            destination = Path(str(body["destination"]))
            paths = receipt.get("paths") if isinstance(receipt, Mapping) else None
            expected_count = 6 if body.get("layout") == "six_faces" else 1
            valid_paths = (
                isinstance(paths, list)
                and len(paths) == expected_count
                and all(
                    isinstance(path, str)
                    and path
                    and Path(path).is_absolute()
                    and not path.endswith(("/", "\\"))
                    and Path(path).suffix
                    and Path(path).name == Path(path).name.rstrip(" .")
                    and not {".", ".."}.intersection(path.replace("\\", "/").split("/"))
                    for path in paths
                )
                and len({os.path.normcase(os.path.normpath(path)) for path in paths}) == expected_count
            )
            if (
                not isinstance(receipt, Mapping)
                or receipt.get("outcome") != "complete"
                or not valid_paths
                or (expected_count == 1 and paths[0] != str(destination))
                or (
                    expected_count == 6
                    and any(Path(path).parent != destination for path in paths)
                )
            ):
                raise HextileClientError(
                    "Export outcome unknown; inspect the destination before a new attempt.",
                    kind="file_outcome_unknown",
                )
            return receipt
        except http.client.HTTPException as exc:
            raise HextileClientError(
                "Export outcome unknown; inspect the destination before a new attempt.",
                body=str(exc),
                kind="file_outcome_unknown",
            ) from exc
        except HextileClientError as exc:
            malformed_2xx = (
                exc.kind == "other"
                and exc.status_code is not None
                and 200 <= exc.status_code < 300
            )
            if exc.kind == "app_down" or malformed_2xx:
                raise HextileClientError(
                    "Export outcome unknown; inspect the destination before a new attempt.",
                    status_code=exc.status_code,
                    body=None if malformed_2xx else exc.body,
                    kind="file_outcome_unknown",
                ) from exc
            raise

    def export_to_unreal_project(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        payload = dict(body)
        payload.pop("destination", None)
        try:
            return self.post_json(
                f"/api/renders/{rid}/export",
                payload,
                timeout=LONG_OPERATION_TIMEOUT_S,
            )
        except HextileClientError as exc:
            if exc.kind == "app_down":
                raise HextileClientError(
                    "Connection ended; check the folder before retry.",
                    status_code=exc.status_code,
                    body=exc.body,
                    kind="ue_outcome_unknown",
                ) from exc
            raise

    # ── saved Layers generation ─────────────────────────────────────────

    def get_layer_draft(self, render_id: str, parent_id: str) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        return self.get_json(f"/api/renders/{rid}/layers/agent-state", params={"parent_id": parent_id})

    def generate_layer(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.post_json(f"/api/renders/{rid}/layers/agent-generate", body)
        except (HextileClientError, http.client.HTTPException) as exc:
            if not _layer_transport_unknown(exc):
                raise
            try:
                observed = self.get_layer_generation(render_id, str(body["request_id"]))
                if (isinstance(observed, Mapping) and observed.get("job_id") == body["request_id"]
                        and observed.get("parent_id") == body.get("parent_id")):
                    return {"job_id": observed["job_id"], "draft_id": observed.get("package_id"),
                            "composition_id": observed.get("composition_id"), "head": observed["parent_id"],
                            "state": observed.get("state", "unknown")}
            except (HextileClientError, http.client.HTTPException):
                pass
            raise HextileClientError(
                "Generation submission outcome unknown. Read get_layer_generation with the same request_id; "
                "a missing RAM job after restart is not permission to submit a new id.",
                kind="layer_outcome_unknown",
                receipt={"state": "unknown", "render_id": render_id, "request_id": body["request_id"],
                         "reconcile": "get_layer_generation"},
            ) from exc

    def get_layer_generation(self, render_id: str, job_id: str) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        jid = urllib.parse.quote(job_id, safe="")
        return self.get_json(f"/api/renders/{rid}/layers/generate/{jid}")

    def cancel_layer_generation(self, render_id: str, job_id: str) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        jid = urllib.parse.quote(job_id, safe="")
        return self.post_json(f"/api/renders/{rid}/layers/generate/{jid}/agent-cancel")

    def rematte_layer(self, render_id: str, job_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        jid = urllib.parse.quote(job_id, safe="")
        try:
            return self.post_json(f"/api/renders/{rid}/layers/generate/{jid}/agent-rematte", body)
        except (HextileClientError, http.client.HTTPException) as exc:
            if not _layer_transport_unknown(exc):
                raise
            raise HextileClientError(
                "Re-matte outcome unknown and non-replayable: the server chooses its job id. "
                "Inspect local job activity before requesting a newly approved action.",
                kind="layer_outcome_unknown",
                receipt={"state": "unknown", "non_replayable": True, "render_id": render_id,
                         "parent_job_id": job_id},
            ) from exc

    def land_generated_layer(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.post_json(f"/api/renders/{rid}/layers/agent-land", body)
        except (HextileClientError, http.client.HTTPException) as exc:
            if not _layer_transport_unknown(exc):
                raise
            try:
                job = self.get_layer_generation(render_id, str(body["job_id"]))
                draft = self.get_layer_draft(render_id, str(body["expected_head"]))
                if (isinstance(job, Mapping) and job.get("state") == "ready"
                        and job.get("parent_id") == body["expected_head"]
                        and job.get("package_id") == body["draft_id"]
                        and job.get("composition_id") == body["composition_id"]
                        and isinstance(draft, Mapping) and draft.get("head") == body["expected_head"]
                        and draft.get("draft_id") == body["draft_id"]
                        and draft.get("composition_id") == body["composition_id"]):
                    for layer in draft.get("active_bag_layers", []):
                        if (isinstance(layer, Mapping) and layer.get("layer_id") == body["layer_id"]
                                and layer.get("asset") == job.get("asset")
                                and layer.get("recipeSource") == job.get("recipeSource")):
                            return {"draft_id": body["draft_id"], "composition_id": body["composition_id"],
                                    "mutation_rev": draft.get("mutation_rev"), "layer_id": body["layer_id"],
                                    "already_landed": True}
            except (HextileClientError, http.client.HTTPException):
                pass
            raise HextileClientError(
                "Layer landing outcome unknown. Inspect the exact saved draft and job before any repeat; "
                "never mint a new layer id to retry.",
                kind="layer_outcome_unknown",
                receipt={"state": "unknown", "render_id": render_id, "job_id": body["job_id"],
                         "layer_id": body["layer_id"], "draft_id": body["draft_id"],
                         "reconcile": "get_layer_draft and get_layer_generation"},
            ) from exc

    def commit_layer_draft(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.post_json(f"/api/renders/{rid}/layers/agent-commit", body, timeout=LONG_OPERATION_TIMEOUT_S)
        except (HextileClientError, http.client.HTTPException) as exc:
            if not _layer_transport_unknown(exc):
                raise
            try:
                rid = urllib.parse.quote(render_id, safe="")
                graph = self.get_json(f"/api/renders/{rid}/graph")
                if isinstance(graph, Mapping) and graph.get("head") == body["draft_id"]:
                    for node in graph.get("nodes", []):
                        if (isinstance(node, Mapping) and node.get("id") == body["draft_id"]
                                and node.get("op") == "layers" and node.get("parent") == body["parent_id"]):
                            return {"node_id": body["draft_id"], "head": body["draft_id"]}
            except (HextileClientError, http.client.HTTPException):
                pass
            raise HextileClientError(
                "Layer commit outcome unknown. Inspect the exact draft id in the render graph "
                "and HEAD before considering a new approval; do not replay blindly.",
                kind="layer_outcome_unknown",
                receipt={"state": "unknown", "render_id": render_id,
                         "draft_id": body["draft_id"], "parent_id": body["parent_id"],
                         "reconcile": "inspect render graph HEAD and draft node"},
            ) from exc

    def creative_live(self, tool_name: str, arguments: Mapping[str, Any]) -> Any:
        headers = _REQUEST_HEADERS.get()
        if not self.internal_mode or not headers.get("X-Hextile-Copilot-Token") or not headers.get("X-Hextile-Op"):
            raise HextileClientError("Live creative actions require an approved internal Copilot turn.",
                                     status_code=403, kind="http")
        try:
            return self.post_json("/api/agent/creative-live", {"tool_name": tool_name, "arguments": dict(arguments)})
        except (HextileClientError, http.client.HTTPException) as exc:
            if tool_name != "rematte_layer" or not _layer_transport_unknown(exc):
                raise
            raise HextileClientError(
                "Re-matte outcome unknown and non-replayable: the server chooses its job id. "
                "Inspect local job activity before requesting a newly approved action.",
                kind="layer_outcome_unknown",
                receipt={"state": "unknown", "non_replayable": True,
                         "render_id": arguments.get("render_id"), "parent_job_id": arguments.get("job_id")},
            ) from exc

    # ── saved Spot Clone ────────────────────────────────────────────────

    def preflight_spot_clone(self, render_id: str, parent_id: str) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        return self.get_json(f"/api/renders/{rid}/spot-clone/agent-preflight",
                             params={"parent_id": parent_id})

    def clone_spot(self, render_id: str, body: Mapping[str, Any]) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        try:
            result = self.post_json(f"/api/renders/{rid}/spot-clone/agent", body,
                                    timeout=LONG_OPERATION_TIMEOUT_S)
            if (not isinstance(result, Mapping) or result.get("node_id") != body["node_id"]
                    or result.get("state") != "complete"):
                raise HextileClientError("Spot Clone acknowledgement was incomplete",
                                         kind="spot_clone_outcome_unknown")
            return result
        except (HextileClientError, http.client.HTTPException) as exc:
            if not (_layer_transport_unknown(exc) or
                    isinstance(exc, HextileClientError) and exc.kind == "spot_clone_outcome_unknown"):
                raise
            raise HextileClientError(
                "Spot Clone outcome unknown. Read get_spot_clone with the same render_id "
                "and node_id; do not retry with a new id.",
                kind="spot_clone_outcome_unknown",
                receipt={"state": "unknown", "render_id": render_id,
                         "node_id": body["node_id"], "reconcile": "get_spot_clone"},
            ) from exc

    def get_spot_clone(self, render_id: str, node_id: str) -> Any:
        rid = urllib.parse.quote(render_id, safe="")
        nid = urllib.parse.quote(node_id, safe="")
        return self.get_json(f"/api/renders/{rid}/spot-clone/agent/{nid}")

    def apply_config_delta(
        self,
        *,
        config_partial: Mapping[str, Any],
        doc_generation: str,
        explanation: str = "",
    ) -> Any:
        """POST /api/agent/apply-live. No local merge. Never coerce {}."""
        if not isinstance(config_partial, Mapping):
            raise HextileClientError(
                "config_partial must be a JSON object",
                status_code=None,
                kind="other",
            )
        try:
            return self.post_json(
                "/api/agent/apply-live",
                {
                    "config_partial": dict(config_partial),
                    "doc_generation": str(doc_generation),
                    "explanation": explanation,
                },
                headers={"X-Hextile-Agent": "mcp"},
            )
        except HextileClientError as exc:
            _raise_plain_refusal(exc)

    @staticmethod
    def _shader_parameter_headers(session_id: str) -> dict[str, str]:
        """The stdio proxy supplies this origin; tool arguments never do."""
        try:
            valid = type(session_id) is str and str(uuid.UUID(session_id)) == session_id
        except (ValueError, AttributeError, TypeError):
            valid = False
        if not valid:
            raise HextileClientError("Invalid MCP session origin", kind="other", status_code=422)
        return {"X-Hextile-Agent": "mcp", "X-Hextile-Mcp-Session": session_id}

    def get_shader_parameters(self, *, session_id: str, page: Optional[Mapping[str, Any]] = None) -> Any:
        """Read one revision-bound page of mounted Shader controls."""
        page = {} if page is None else page
        _closed_argument_error("Expected Shader parameter page arguments", page, set(), {"cursor", "limit"},
                               next_step=("get_shader_parameters reads the on-screen Shader and takes no shader_id; "
                                          "open it or use shader_get_asset_state."
                                          if isinstance(page, Mapping) and "shader_id" in page
                                          else "Pass only cursor and limit (1 to 64)."))
        if "limit" in page and (type(page["limit"]) is not int or not 1 <= page["limit"] <= 64):
            raise HextileClientError("Parameter page limit must be an integer from 1 to 64", kind="other", status_code=422)
        if "cursor" in page and (type(page["cursor"]) is not str or not 1 <= len(page["cursor"]) <= 160):
            raise HextileClientError("Invalid parameter page cursor", kind="other", status_code=422)
        try:
            result = self.get_json("/api/agent/shader-parameters", params=page or None,
                                   headers=self._shader_parameter_headers(session_id),
                                   max_bytes=64 * 1024, too_large_code="parameter_page_too_large")
            if isinstance(result, dict) and not _current_shader_schema(result):
                raise _shader_format_refusal(reply=True)
            if not isinstance(result, dict) or not {"count", "max_parameters", "next_cursor"} <= result.keys():
                raise HextileClientError("Update 360 Hextile to read bounded Shader parameter pages.",
                                         kind="unsupported", status_code=409)
            rows, count, maximum = result.get("parameters"), result["count"], result["max_parameters"]
            next_cursor = result["next_cursor"]
            if (not _valid_shader_declarations(rows) or type(count) is not int or type(maximum) is not int
                    or not 0 <= len(rows) <= min(page.get("limit", 32), count) or maximum < count
                    or type(result.get("commit")) is not int or type(result.get("revision")) is not int
                    or not _valid_shader_read_view(result)
                    or any(row.get("address") != ["scene.json", "channels", f"param/{row['id']}", "value"]
                           or any(not _shader_generation(row[key]) for key in ("human", "born") if key in row)
                           for row in rows)
                    or (next_cursor is not None and (not isinstance(next_cursor, str) or not 1 <= len(next_cursor) <= 160
                                                     or not rows or next_cursor == page.get("cursor")))):
                raise HextileClientError("The APP returned an invalid Shader parameter page. Restart discovery or update 360 Hextile.",
                                         kind="unsupported", status_code=409)
            return result
        except HextileClientError as exc:
            if exc.kind == "http" and exc.status_code is not None and exc.status_code < 500:
                _raise_plain_refusal(exc)
            raise

    @staticmethod
    def _shader_sequence_error(exc: HextileClientError, *, uncertain: bool = False) -> HextileClientError:
        code = None
        detail = None
        try:
            detail = json.loads(exc.body or "").get("detail")
            if isinstance(detail, Mapping) and type(detail.get("code")) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", detail["code"]):
                code = detail["code"]
        except (ValueError, AttributeError, TypeError):
            pass
        if uncertain and (exc.kind == "app_down" or exc.status_code is None
                          or exc.status_code >= 500
                          or exc.kind == "other" and exc.status_code is not None and 200 <= exc.status_code < 300):
            return HextileClientError(
                "Shader sequence POST outcome unknown. GET the preflight-known sequence_id and compare request_hash; never mint a new ID or blindly repost.",
                status_code=exc.status_code, kind="shader_sequence_outcome_unknown",
                receipt={"status": "unknown"})
        if isinstance(detail, Mapping):
            guidance = _shader_guided_refusal(detail)
            if guidance is not None:
                return HextileClientError(guidance["message"], status_code=exc.status_code,
                                         kind=exc.kind, receipt=guidance)
        source_messages = {
            "shader_source_format_retired": "Frozen from the retired Shader format. Start a new render.",
            "shader_source_unavailable": "Frozen Shader source is unavailable. Start a new render.",
        }
        message = None
        next_step = None
        if isinstance(detail, Mapping):
            if type(detail.get("message")) is str and detail["message"].strip() and "\n" not in detail["message"]:
                message = detail["message"]
            if type(detail.get("next_step")) is str and detail["next_step"].strip() and "\n" not in detail["next_step"]:
                next_step = detail["next_step"]
        if code in _SHADER_SEQUENCE_REFUSAL_GUIDANCE:  # Closed vocabulary explains code-only native refusals.
            known_message, known_step = _SHADER_SEQUENCE_REFUSAL_GUIDANCE[code]
            message, next_step = message or known_message, next_step or known_step
        receipt = {"code": code or "shader_sequence_refused"}
        if message:
            receipt["message"] = message
        if next_step:
            receipt["next_step"] = next_step
        loop_fit = _shader_loop_fit(detail.get("loop_fit")) if isinstance(detail, Mapping) else None
        if loop_fit is not None:
            # Preflight, inspect and admission carry the exact alternatives (§5b).
            receipt["loop_fit"] = loop_fit
        text = message or source_messages.get(code, "Shader sequence refused or unavailable")
        if next_step:
            text = text + " " + next_step
        return HextileClientError(text, status_code=exc.status_code, kind=exc.kind, receipt=receipt)

    @staticmethod
    def _shader_sequence_receipt(data: Any, *, preflight: bool) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise HextileClientError("Invalid Shader sequence receipt", kind="other")
        allowed = ("sequence_id", "status", "request_hash", "recipe_hash")
        result = {key: data[key] for key in allowed if key in data and type(data[key]) is str}
        if (re.fullmatch(r"seq_[0-9a-f]{32}", result.get("sequence_id", "")) is None
                or re.fullmatch(r"sha256:[0-9a-f]{64}", result.get("request_hash", "")) is None
                or result.get("status") not in (("ready", "existing") if preflight else
                                                ("queued", "processing", "completed", "completed_with_errors",
                                                 "failed", "cancelled", "incomplete", "paused", "stopped"))):
            raise HextileClientError("Invalid Shader sequence receipt", kind="other")
        if "recipe_hash" in result and re.fullmatch(r"sha256:[0-9a-f]{64}", result["recipe_hash"]) is None:
            raise HextileClientError("Invalid Shader sequence receipt", kind="other")
        if preflight:
            result.update(_shader_preflight_guidance(data))
            if "scope" in data:
                if data["scope"] not in ("whole", "selected", None):
                    raise HextileClientError("Invalid Shader sequence receipt", kind="other")
                result["scope"] = data["scope"]
            if "timeline_id" in data:
                if data["timeline_id"] is not None and (type(data["timeline_id"]) is not str
                                                        or not 1 <= len(data["timeline_id"]) <= 256):
                    raise HextileClientError("Invalid Shader sequence receipt", kind="other")
                result["timeline_id"] = data["timeline_id"]
            if "schedule" in data:
                if not _valid_sequence_schedule(data["schedule"]):
                    raise HextileClientError("Invalid Shader sequence receipt", kind="other")
                result["schedule"] = data["schedule"]
            if _valid_reframe_summary(data.get("reframe")):
                result["reframe"] = data["reframe"]
            video = _shader_video_plan(data.get("video"))
            if video is not None:
                result["video"] = video
            for field, check in (("inputs_updated", _valid_inputs_updated),
                                 ("inputs_failed", _valid_inputs_failed),
                                 ("inputs_from_proxy", _valid_inputs_from_proxy)):
                if field in data:
                    if not check(data[field]):
                        raise HextileClientError("Invalid Shader sequence receipt", kind="other")
                    result[field] = data[field]
            if "request" in data:
                ready = data["request"]
                if type(ready) is not dict or not _small_json(ready, 65536):
                    raise HextileClientError("Invalid Shader sequence receipt", kind="other")
                try:
                    validate_shader_sequence_request(ready)
                except HextileClientError:
                    raise HextileClientError("Invalid Shader sequence receipt", kind="other") from None
                result["request"] = ready
            if "checks" in result:
                result["recovery_if_unconfirmed"] = {"tool": "get_shader_sequence",
                    "arguments": {"sequence_id": result["sequence_id"]}}
        return result

    def _shader_sequence_post(self, body: Mapping[str, Any], *, preflight: bool) -> dict[str, Any]:
        body = _flat_sequence_base(body)
        validate_shader_sequence_request(body, allow_short=preflight)
        route = body.get("render_route") if isinstance(body.get("render_route"), Mapping) else None
        reframe = body["output"].get("projection") == "reframe"
        if (body.get("publication_mode") != "deferred" or body.get("supersampling", 1) != 1
                or 'input_capture_id' in body or 'preserve_360' in body.get('output', {})
                or route is not None or 'saved_sequence' in body or reframe):
            self._require_native_render(shader_recovery='saved_sequence' in body, sequence_inputs='input_capture_id' in body, preservation=_dome_preservation(body.get('output', {})), raster_policy='raster_policy' in body, render_route=route, reframe=reframe,
                                        reframe_direct=_reframe_direct(body.get('output', {})))
        path = "/api/shaders/sequences/preflight" if preflight else "/api/shaders/sequences"
        headers = {"X-Hextile-Project-Witness": body["project_context_witness"]} if "project_context_witness" in body else None
        try:
            data = self.post_json(path, dict(body), headers=headers)
            return self._shader_sequence_receipt(data, preflight=preflight)
        except HextileClientError as exc:
            raise self._shader_sequence_error(exc, uncertain=not preflight) from exc
        except Exception as exc:  # Transport/read failures can include private exception text.
            safe = HextileClientError("Shader sequence transport failed", kind="other")
            raise self._shader_sequence_error(safe, uncertain=not preflight) from exc

    def preflight_shader_sequence(self, body: Mapping[str, Any]) -> dict[str, Any]:
        return self._shader_sequence_post(body, preflight=True)

    def inspect_shader_sequence_output(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(args, Mapping) or set(args) != {"request"}:
            raise HextileClientError("Expected a closed Shader destination inspection", kind="other", status_code=422)
        request = _flat_sequence_base(args["request"])
        validate_shader_sequence_request(request)
        if request.get("folder_export") is None:
            raise HextileClientError("Inspection needs a selected Shader destination", kind="other", status_code=422)
        self._require_native_render(shader_recovery='saved_sequence' in request, sequence_inputs='input_capture_id' in request, preservation=_dome_preservation(request.get('output', {})), raster_policy='raster_policy' in request,
                                    reframe=request["output"].get("projection") == "reframe", reframe_direct=_reframe_direct(request.get('output', {})))
        try:
            data = self.post_json("/api/shaders/sequences/inspect", {"request": dict(request)},
                                  headers={"X-Hextile-Project-Witness": request["project_context_witness"]},
                                  timeout=LONG_OPERATION_TIMEOUT_S)
            return _native_inspection_result(data, "shader")
        except HextileClientError as exc:
            raise self._shader_sequence_error(exc) from exc

    def render_shader_sequence(self, body: Mapping[str, Any]) -> dict[str, Any]:
        return self._shader_sequence_post(body, preflight=False)

    def get_shader_sequence(self, sequence_id: str, *, timeout: Optional[float] = None) -> dict[str, Any]:
        if type(sequence_id) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sequence_id) is None:
            raise HextileClientError("Expected a known Shader sequence ID", kind="other", status_code=422)
        try:
            data = self.get_json(f"/api/shaders/sequences/{sequence_id}", timeout=timeout)
        except HextileClientError as exc:
            if exc.status_code == 404:
                raise HextileClientError(
                    "Known Shader sequence ID is absent; an uncertain render POST remains outcome unknown. Do not blindly repost.",
                    status_code=404, kind="shader_sequence_outcome_unknown",
                    receipt={"sequence_id": sequence_id, "status": "unknown"}) from exc
            raise self._shader_sequence_error(exc) from exc
        except Exception as exc:  # Keep unexpected transport details out of MCP results.
            raise HextileClientError("Shader sequence status unavailable", kind="other") from exc
        if not isinstance(data, Mapping) or data.get("sequence_id") != sequence_id:
            raise HextileClientError("Invalid Shader sequence status", kind="other")
        result: dict[str, Any] = {"sequence_id": sequence_id}
        statuses = {"queued", "processing", "completed", "completed_with_errors", "failed",
                    "cancelled", "paused", "incomplete", "stopped"}
        if data.get("status") in statuses:
            result["status"] = data["status"]
        if data.get("publication_mode") == "deferred":
            result["publication_mode"] = "deferred"
        for key in ("request_hash", "recipe_hash", "render_identity"):
            if type(data.get(key)) is str and re.fullmatch(r"sha256:[0-9a-f]{64}", data[key]):
                result[key] = data[key]
        if type(data.get("attempt_id")) is str and re.fullmatch(r"attempt_[0-9a-f]{32}", data["attempt_id"]):
            result["attempt_id"] = data["attempt_id"]
        elif data.get("attempt_id") is None and "attempt_id" in data:
            result["attempt_id"] = None
        route = data.get("render_route")
        if isinstance(route, Mapping) and route.get("route") in _RENDER_ROUTE_NAMES and route.get("profile") == "shader-render-route/1":
            result["route"] = route["route"]
        elif type(data.get("route")) is str and data["route"] in _RENDER_ROUTE_NAMES:
            result["route"] = data["route"]
        if type(data.get("producer_state")) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", data["producer_state"]):
            result["producer_state"] = data["producer_state"]
        for key in ("frame_count", "width", "height", "published_cursor", "frames_pending",
                    "frames_queued", "frames_processing", "frames_completed", "frames_failed", "attempt_revision"):
            if type(data.get(key)) is int and data[key] >= 0:
                result[key] = data[key]
        if data.get("current_frame_index") is None and "current_frame_index" in data:
            result["current_frame_index"] = None
        elif type(data.get("current_frame_index")) is int and data["current_frame_index"] >= 0:
            result["current_frame_index"] = data["current_frame_index"]
        rate = data.get("frame_rate")
        if isinstance(rate, Mapping) and all(type(rate.get(key)) is int and rate[key] > 0 for key in ("num", "den")):
            result["frame_rate"] = {key: rate[key] for key in ("num", "den")}
        for key in ("start_time", "end_time"):
            value = data.get(key)
            if isinstance(value, Mapping) and all(type(value.get(part)) is str and re.fullmatch(r"[0-9]{1,32}", value[part]) for part in ("num", "den")):
                result[key] = {part: value[part] for part in ("num", "den")}
        # Soundtrack companion delivery is a separate recorded outcome from the frames.
        companions = _shader_companion_status(data.get("companions"))
        if companions is not None:
            result["companions"] = companions
        output = data.get("output")
        reframe = isinstance(output, Mapping) and output.get("projection") == "reframe"
        if reframe and _valid_reframe_intent(dict(output)):
            result["output"] = {key: output[key] for key in ("projection", "camera_id", "width", "height", "fit",
                                                             "preserve_360") if key in output}
        elif isinstance(output, Mapping) and output.get("projection") in ("equirectangular", "fulldome", "fulldome_angular"):
            projected = {"projection": output["projection"]}
            for key in ("diameter", "fov_deg", "pan", "tilt", "roll"):
                value = output.get(key)
                if type(value) in (int, float) and math.isfinite(value):
                    projected[key] = value
            if _valid_preservation(output) and "preserve_360" in output:
                projected["preserve_360"] = output["preserve_360"]
                if output.get("preserve_360") is True:
                    projected["preserve_360_profile"] = output.get("preserve_360_profile", "shader-dome-from-360/1")
            result["output"] = projected
        def attempt(source: Any) -> dict[str, Any] | None:
            if not isinstance(source, Mapping):
                return None
            projected: dict[str, Any] = {}
            for key in ("attempt_id", "transaction_fingerprint"):
                pattern = r"attempt_[0-9a-f]{32}" if key == "attempt_id" else r"sha256:[0-9a-f]{64}"
                if type(source.get(key)) is str and re.fullmatch(pattern, source[key]):
                    projected[key] = source[key]
            if source.get("status") in {"queued", "running", "interrupted", "completed", "failed", "cancelled"}:
                projected["status"] = source["status"]
            for key in ("attempt_revision", "frames_completed", "frames_failed", "quality_if_jpg"):
                if type(source.get(key)) is int and source[key] >= 0:
                    projected[key] = source[key]
            if source.get("format") in ("PNG", "JPG"):
                projected["format"] = source["format"]
            if type(source.get("destination_available")) is bool:
                projected["destination_available"] = source["destination_available"]
            observation = _native_observation(source.get("observation"))
            if observation is not None:
                projected["observation"] = observation
            # An MP4 export's encode state (same closed fields as a direct render's).
            video = _shader_video_output(source.get("video_output"))
            if video is not None:
                projected["video_output"] = video
            return projected
        if "folder_export" in data:
            result["folder_export"] = attempt(data["folder_export"])
        if isinstance(data.get("publication_attempts"), list):
            result["publication_attempts"] = [attempt(item) for item in data["publication_attempts"][:8]
                                              if isinstance(item, Mapping)]
        result.update(_native_sequence_fields(data))
        # MP4 work is a separate recorded outcome from the frames (design §5).
        video = _shader_video_output(data.get("video_output"))
        if video is not None:
            result["video_output"] = video
        if type(data.get("cancel_allowed")) is bool:
            result["cancel_allowed"] = data["cancel_allowed"]
        playable = _playable_video(data)
        if playable is not None:
            result["playable_video"] = playable
        diagnostic = _shader_render_diagnostic(data.get("diagnostic"), sequence_id=sequence_id)
        if diagnostic is not None:
            result["diagnostic"] = diagnostic
        return result

    @staticmethod
    def _shader_export_args(args: Mapping[str, Any], *, submit: bool) -> tuple[str, dict[str, Any]]:
        required = {"sequence_id", "destination_folder", "format"}
        optional = {"quality_if_jpg", "video"}
        if submit:
            required.add("transaction_fingerprint")
        if (not isinstance(args, Mapping) or not required <= args.keys()
                or args.keys() - required - optional):
            raise HextileClientError("Expected closed Shader folder export intent", kind="other", status_code=422)
        sid = args["sequence_id"]
        intent = {key: args[key] for key in ("destination_folder", "format", "quality_if_jpg") if key in args}
        if (type(sid) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sid) is None
                or intent.get("format") not in {"PNG", "JPG"} or not _shader_folder_intent(intent)):
            raise HextileClientError("Invalid Shader folder export intent", kind="other", status_code=422)
        body = {"destination_folder": intent["destination_folder"], "format": intent["format"],
                "quality_if_jpg": intent.get("quality_if_jpg")}
        video = args.get("video")
        if video is not None:
            # The direct-render MP4 intent; the export's PNG/JPG frames are its source.
            if not _shader_video_intent(video, {"format": intent["format"]}, None):
                raise HextileClientError("Invalid Shader export video intent", kind="other", status_code=422)
            body["video"] = json.loads(json.dumps(video))
        if submit:
            fingerprint = args["transaction_fingerprint"]
            if type(fingerprint) is not str or re.fullmatch(r"sha256:[0-9a-f]{64}", fingerprint) is None:
                raise HextileClientError("Invalid Shader export fingerprint", kind="other", status_code=422)
            body["transaction_fingerprint"] = fingerprint
        return sid, body

    @staticmethod
    def _shader_export_receipt(data: Any, sequence_id: str, *, preflight: bool) -> dict[str, Any]:
        if not isinstance(data, Mapping) or data.get("sequence_id") != sequence_id:
            raise HextileClientError("Invalid Shader export receipt", kind="other")
        result = {"sequence_id": sequence_id}
        patterns = {"attempt_id": r"attempt_[0-9a-f]{32}",
                    "transaction_fingerprint": r"sha256:[0-9a-f]{64}",
                    "recipe_hash": r"sha256:[0-9a-f]{64}"}
        for key, pattern in patterns.items():
            if type(data.get(key)) is str and re.fullmatch(pattern, data[key]):
                result[key] = data[key]
        if ("attempt_id" not in result or "transaction_fingerprint" not in result
                or result["attempt_id"] != "attempt_" + result["transaction_fingerprint"][7:39]):
            raise HextileClientError("Invalid Shader export receipt", kind="other")
        allowed_status = {"ready", "existing"} if preflight else {"queued", "existing"}
        if type(data.get("status")) is not str or data["status"] not in allowed_status:
            raise HextileClientError("Invalid Shader export receipt", kind="other", status_code=202)
        result["status"] = data["status"]
        if type(data.get("attempt_revision")) is int and data["attempt_revision"] >= 0:
            result["attempt_revision"] = data["attempt_revision"]
        # An MP4 export: the bounded plan, its deterministic file name and output size.
        video = _shader_video_plan(data.get("video"))
        if video is not None:
            result["video"] = video
            name = data.get("video_file")
            if type(name) is str and re.fullmatch(r"[A-Za-z0-9._ -]+\.mp4", name) and len(name) <= 124:
                result["video_file"] = name
            for key in ("width", "height"):
                if type(data.get(key)) is int and data[key] > 0:
                    result[key] = data[key]
        return result

    def preflight_shader_sequence_export(self, args: Mapping[str, Any]) -> dict[str, Any]:
        sid, body = self._shader_export_args(args, submit=False)
        try:
            data = self.post_json(f"/api/shaders/sequences/{sid}/export/preflight", body)
            return self._shader_export_receipt(data, sid, preflight=True)
        except HextileClientError as exc:
            raise self._shader_sequence_error(exc) from exc
        except Exception as exc:
            raise HextileClientError("Shader export preflight unavailable", kind="other") from exc

    def export_shader_sequence(self, args: Mapping[str, Any]) -> dict[str, Any]:
        sid, body = self._shader_export_args(args, submit=True)
        try:
            data = self.post_json(f"/api/shaders/sequences/{sid}/export", body)
            receipt = self._shader_export_receipt(data, sid, preflight=False)
            if receipt["transaction_fingerprint"] != body["transaction_fingerprint"]:
                raise HextileClientError("Invalid Shader export acknowledgement", kind="other", status_code=202)
            return receipt
        except HextileClientError as exc:
            if (exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500
                    or exc.kind == "other" and exc.status_code is not None and 200 <= exc.status_code < 300):
                raise HextileClientError(
                    "Shader export POST outcome unknown. GET the preflight-known sequence_id and compare "
                    "attempt_id and transaction_fingerprint; never blindly repost.",
                    status_code=exc.status_code, kind="shader_sequence_outcome_unknown",
                    receipt={"status": "unknown"}) from exc
            raise self._shader_sequence_error(exc) from exc
        except Exception as exc:
            raise HextileClientError(
                "Shader export POST outcome unknown. GET the preflight-known sequence_id and compare "
                "attempt_id and transaction_fingerprint; never blindly repost.",
                kind="shader_sequence_outcome_unknown", receipt={"status": "unknown"}) from exc

    def control_shader_sequence(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(args, Mapping) or not {"sequence_id", "action"} <= set(args):
            raise HextileClientError("Expected closed Shader sequence control", kind="other", status_code=422)
        sid, action = args["sequence_id"], args["action"]
        if type(sid) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sid) is None or type(action) is not str:
            raise HextileClientError("Invalid Shader sequence control target", kind="other", status_code=422)
        headers = None
        if action == "stop" and set(args) == {"sequence_id", "action", "run_id"}:
            if type(args["run_id"]) is not str or re.fullmatch(r"[0-9a-f]{32}", args["run_id"]) is None:
                raise HextileClientError("Stop requires the observed native run_id", kind="other", status_code=422)
            suffix, body = "stop", {"run_id": args["run_id"]}
        elif action == "resume" and set(args) == {"sequence_id", "action"}:
            suffix, body = "resume", None
        elif action == 'recover_start_over' and set(args) == {
                'sequence_id', 'action', 'new_sequence_id', 'confirmed', 'project_context_witness', 'destination_folder'}:
            if (args['confirmed'] is not True or type(args['new_sequence_id']) is not str
                    or re.fullmatch(r'seq_[0-9a-f]{32}', args['new_sequence_id']) is None
                    or type(args['project_context_witness']) is not str or not 1 <= len(args['project_context_witness']) <= 256
                    or not _absolute_task_path(args['destination_folder']) or len(args['destination_folder']) > 4096):
                raise HextileClientError('Invalid replacement recovery target', kind='other', status_code=422)
            self._require_native_render(shader_recovery=True)
            suffix, body = 'start-over/recover', {'new_sequence_id': args['new_sequence_id'], 'confirmed': True,
                'destination_folder': args['destination_folder']}
            headers = {'X-Hextile-Project-Witness': args['project_context_witness']}
        elif action in {"continue", "start_over"} and set(args) == {
                "sequence_id", "action", "request", "inspection_fingerprint"} | ({"confirmed"} if action == "start_over" else set()):
            request = _flat_sequence_base(args["request"])
            validate_shader_sequence_request(request)
            if (request.get("folder_export") is None or type(args["inspection_fingerprint"]) is not str
                    or _WORKSPACE_DIGEST.fullmatch(args["inspection_fingerprint"]) is None):
                raise HextileClientError("Continue requires the inspected Shader destination", kind="other", status_code=422)
            if action == "start_over" and args["confirmed"] is not True:
                raise HextileClientError("Start over requires explicit destination confirmation", kind="other", status_code=422)
            self._require_native_render(shader_recovery=action == "start_over" or 'saved_sequence' in request,
                sequence_inputs='input_capture_id' in request, preservation=_dome_preservation(request.get('output', {})), raster_policy='raster_policy' in request,
                reframe_direct=_reframe_direct(request.get('output', {})))
            suffix = "start-over" if action == "start_over" else "continue"
            body = {"request": dict(request), "inspection_fingerprint": args["inspection_fingerprint"]}
            if action == "start_over":
                body["confirmed"] = True
            headers = {"X-Hextile-Project-Witness": request["project_context_witness"]}
        elif action in {"cancel_export", "retry_export"} and set(args) == {"sequence_id", "action", "attempt_id"}:
            attempt = args["attempt_id"]
            if type(attempt) is not str or re.fullmatch(r"attempt_[0-9a-f]{32}", attempt) is None:
                raise HextileClientError("Invalid Shader export attempt", kind="other", status_code=422)
            suffix, body = {"cancel_export": "export/cancel", "retry_export": "export/retry"}[action], {"attempt_id": attempt}
        elif action in {"cancel_encode", "retry_encode"} and set(args) == {"sequence_id", "action", "encode_id"}:
            encode_id = args["encode_id"]
            if type(encode_id) is not str or _ENCODE_ID.fullmatch(encode_id) is None:
                raise HextileClientError("Encode control needs the observed encode_id", kind="other", status_code=422)
            suffix, body = {"cancel_encode": "video/cancel", "retry_encode": "video/retry"}[action], {"encode_id": encode_id}
        elif action == "retry_companions":
            # Same closed body as the native CompanionRetry: exact frozen closure, owned receipt
            # revision, observed attempt and pinned destination. Never starts rendering.
            _closed_argument_error("Expected retry_companions arguments", args,
                                   {"sequence_id", "action", "closure_sha256", "receipt_revision",
                                    "attempt_id", "destination"}, set(), next_step=_COMPANION_RETRY_STEP)
            closure, revision = args["closure_sha256"], args["receipt_revision"]
            attempt, destination = args["attempt_id"], args["destination"]
            if (type(closure) is not str or re.fullmatch(r"[0-9a-f]{64}", closure) is None
                    or type(revision) is not int or revision < 0
                    or (attempt is not None and (type(attempt) is not str
                        or re.fullmatch(r"attempt_[0-9a-f]{32}", attempt) is None))
                    or not _absolute_task_path(destination) or len(destination) > 4096
                    or "\x00" in destination):
                raise HextileClientError("Invalid companion retry intent", kind="other", status_code=422,
                                         code="invalid_arguments", next_step=_COMPANION_RETRY_STEP)
            suffix = "companions/retry"
            body = {"intent": "companions_only", "closure_sha256": closure,
                    "receipt_revision": revision, "attempt_id": attempt, "destination": destination}
        else:
            raise HextileClientError("Invalid closed Shader sequence control", kind="other", status_code=422)
        try:
            data = self.post_json(f"/api/shaders/sequences/{sid}/{suffix}", body, headers=headers,
                                  timeout=LONG_OPERATION_TIMEOUT_S if action in {"continue", "start_over", "recover_start_over"} else None)
            if action in {"start_over", "recover_start_over"}:
                result = self._shader_sequence_receipt(data, preflight=False)
                if (data.get("replaced_sequence_id") != sid or result["sequence_id"] == sid
                        or action == 'recover_start_over' and result['sequence_id'] != args['new_sequence_id']):
                    raise HextileClientError("Invalid replacement receipt", kind="other", status_code=202)
                return {**result, "action": action, "replaced_sequence_id": sid}
            if not isinstance(data, Mapping) or data.get("sequence_id") != sid:
                raise HextileClientError("Invalid Shader sequence control acknowledgement", kind="other", status_code=202)
            if action == "retry_companions":
                companions = _shader_companion_status(data.get("companions"))
                if companions is None:
                    raise HextileClientError("Invalid companion retry acknowledgement", kind="other", status_code=202)
                return {"sequence_id": sid, "action": action, "companions": companions}
            statuses = {"queued", "processing", "completed", "completed_with_errors", "failed",
                        "cancelled", "paused", "incomplete", "stopped"} if action not in {"cancel_export", "retry_export"} else {
                        "queued", "running", "completed", "failed", "cancelled", "interrupted"}
            if type(data.get("status")) is not str or data["status"] not in statuses:
                raise HextileClientError("Invalid Shader sequence control acknowledgement", kind="other", status_code=202)
            if action in {"cancel_export", "retry_export"}:
                folder = data.get("folder_export")
                if (not isinstance(folder, Mapping) or folder.get("attempt_id") != args["attempt_id"]
                        or folder.get("status") != data["status"]):
                    raise HextileClientError("Invalid Shader export control acknowledgement", kind="other", status_code=202)
            if action in {"cancel_encode", "retry_encode"}:
                video = _shader_video_output(data.get("video_output"))
                # Cancel must answer for the observed attempt; retry reports the
                # attempt it started (a new encode_id) or the adopted final.
                if video is None or (action == "cancel_encode"
                                     and video.get("encode_id") != args["encode_id"]):
                    raise HextileClientError("Invalid Shader encode control acknowledgement",
                                             kind="other", status_code=202)
                result = {"sequence_id": sid, "action": action, "status": data["status"],
                          "video_output": video}
                if "encode_id" in video:
                    result["encode_id"] = video["encode_id"]
                if type(data.get("cancel_allowed")) is bool:
                    result["cancel_allowed"] = data["cancel_allowed"]
                return result
            result = {"sequence_id": sid, "action": action, "status": data["status"]}
            if action in {"cancel_export", "retry_export"}:
                result["attempt_id"] = args["attempt_id"]
            if action == "stop":
                result["run_id"] = args["run_id"]
            if action == "continue":
                run_id = data.get("run_id")
                if run_id is not None and (type(run_id) is not str or re.fullmatch(r"[0-9a-f]{32}", run_id) is None):
                    raise HextileClientError("Invalid Shader Continue run receipt", kind="other", status_code=202)
                result["run_id"] = run_id
            return result
        except HextileClientError as exc:
            if (exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500
                    or exc.kind == "other" and 200 <= exc.status_code < 300):
                if action == 'recover_start_over':
                    raise HextileClientError('Replacement recovery outcome unknown. Repeat only this exact original recovery target, then GET the known new_sequence_id.',
                        status_code=exc.status_code, kind='shader_sequence_outcome_unknown',
                        receipt={'status': 'unknown', 'sequence_id': sid, 'new_sequence_id': args['new_sequence_id'], 'action': action}) from exc
                if action == "start_over":
                    raise HextileClientError(
                        "Start-over outcome unknown. Recover by replaying only the identical original start_over body, key and fingerprint against the original sequence_id; never mint a new key. Then GET its returned replacement sequence_id.",
                        status_code=exc.status_code, kind="shader_sequence_outcome_unknown",
                        receipt={"status": "unknown", "sequence_id": sid, "action": action,
                                 "inspection_fingerprint": args["inspection_fingerprint"],
                                 "idempotency_key": args["request"]["idempotency_key"]}) from exc
                if action in {"cancel_encode", "retry_encode"}:
                    raise HextileClientError(
                        "Shader encode control POST outcome unknown. GET the known sequence_id and compare "
                        "encode_id; never blindly repost.",
                        status_code=exc.status_code, kind="shader_sequence_outcome_unknown",
                        receipt={"status": "unknown", "sequence_id": sid,
                                 "encode_id": args["encode_id"], "action": action}) from exc
                raise HextileClientError(
                    "Shader control POST outcome unknown. GET the known sequence_id and original run/attempt/inspection receipt before another action.",
                    status_code=exc.status_code, kind="shader_sequence_outcome_unknown",
                    receipt={"status": "unknown", "sequence_id": sid,
                             **({"inspection_fingerprint": args["inspection_fingerprint"],
                                 "idempotency_key": args["request"]["idempotency_key"]} if action == "continue" else {})}) from exc
            if exc.status_code == 409 and self._fractal_code(exc) == "sequence_run_changed":
                raise HextileClientError("Native Shader run changed. GET fresh status; never retry Stop without its observed run_id.",
                                         status_code=409, kind="http", receipt={"sequence_id": sid, "code": "sequence_run_changed"}) from exc
            raise self._shader_sequence_error(exc) from exc
        except Exception as exc:
            if action == 'recover_start_over':
                raise HextileClientError('Replacement recovery outcome unknown. Repeat only this exact original recovery target.',
                    kind='shader_sequence_outcome_unknown', receipt={'status': 'unknown', 'sequence_id': sid,
                        'new_sequence_id': args['new_sequence_id'], 'action': action}) from exc
            if action == "start_over":
                raise HextileClientError(
                    "Start-over outcome unknown. Recover only the identical original start_over body/key/fingerprint against the original sequence_id.",
                    kind="shader_sequence_outcome_unknown", receipt={"status": "unknown", "sequence_id": sid,
                        "action": action, "inspection_fingerprint": args["inspection_fingerprint"],
                        "idempotency_key": args["request"]["idempotency_key"]}) from exc
            if action in {"cancel_encode", "retry_encode"}:
                raise HextileClientError(
                    "Shader encode control POST outcome unknown. GET the known sequence_id and compare "
                    "encode_id; never blindly repost.",
                    kind="shader_sequence_outcome_unknown",
                    receipt={"status": "unknown", "sequence_id": sid,
                             "encode_id": args["encode_id"], "action": action}) from exc
            raise HextileClientError(
                "Shader control POST outcome unknown. GET the known sequence_id and original intent before another action.",
                kind="shader_sequence_outcome_unknown", receipt={"status": "unknown", "sequence_id": sid}) from exc

    def request_shader_doctor(self, args: Mapping[str, Any]) -> Any:
        """Submit once; an uncertain outcome is reconciled only by exact-ID GET."""
        validate_shader_doctor("request", args)
        request_id = args["request_id"]
        try:
            receipt = self.request_json(
                "POST", "/api/agent/shader-doctor/requests", dict(args),
                headers={"X-Hextile-Agent": "mcp"},
            )
        except http.client.HTTPException as exc:
            raise HextileClientError(
                f"Shader Doctor outcome unknown for request_id={request_id}; poll get_shader_doctor with this ID. Do not resubmit automatically.",
                kind="shader_doctor_outcome_unknown", receipt={"request_id": request_id},
            ) from exc
        except HextileClientError as exc:
            if exc.kind == "app_down" or (exc.kind == "other" and exc.status_code is not None
                                          and 200 <= exc.status_code < 300):
                raise HextileClientError(
                    f"Shader Doctor outcome unknown for request_id={request_id}; poll get_shader_doctor with this ID. Do not resubmit automatically.",
                    kind="shader_doctor_outcome_unknown", receipt={"request_id": request_id},
                ) from exc
            raise
        if not isinstance(receipt, dict) or receipt.get("request_id") != request_id:
            raise HextileClientError(
                f"Shader Doctor acknowledgement unknown for request_id={request_id}; poll get_shader_doctor with this ID.",
                kind="shader_doctor_outcome_unknown", receipt={"request_id": request_id},
            )
        return receipt

    def get_shader_doctor(self, args: Mapping[str, Any]) -> Any:
        """Read the exact request receipt; this never starts another GPU pass."""
        validate_shader_doctor("get", args)
        return self.get_json(
            f"/api/agent/shader-doctor/requests/{args['request_id']}",
            params={"project_context_witness": args["project_context_witness"]},
            headers={"X-Hextile-Agent": "mcp"},
        )

    def get_shader_asset_state(self, args: Mapping[str, Any]) -> Any:
        include = args.get("include", []) if isinstance(args, Mapping) else []
        if (type(include) is not list or len(set(include)) != len(include)
                or any(item not in {"source", "parameters", "input_sources", "timelines"} for item in include)):
            raise HextileClientError(
                'include takes "source", "parameters", "input_sources" and/or "timelines"', status_code=422, kind="other")
        cursor = args.get("cursor") if isinstance(args, Mapping) else None
        if cursor is not None and (type(cursor) is not str or not 1 <= len(cursor) <= 160
                                   or "timelines" not in include):
            raise HextileClientError(
                "Pass cursor with include=timelines.", status_code=422, kind="other", code="invalid_cursor",
                next_step="Read timeline content with include=timelines, then pass next_cursor.")
        _native_shader_args("state", {key: value for key, value in args.items() if key not in {"include", "cursor"}})
        params = {"origin": args["shader"]["origin"], "shader_id": args["shader"]["shaderId"],
                  "project_context_witness": args["project_context_witness"]}
        if include:
            params["include"] = ",".join(include)
        if cursor is not None:
            params["cursor"] = cursor
        data = self._shader_request("GET", "/api/shaders/agent-operations/asset-state", params=params,
                                    headers=_SHADER_INPUTS_HEADERS)
        timeline_reply = "timelines" in include or isinstance(data, dict) and any(
            key in data for key in (*_TIMELINE_STATE_FIELDS, "timeline_content", "timeline_content_read",
                                    "selection_fallback"))
        limit = (_STATE_TIMELINE_LIMIT if timeline_reply
                 else _STATE_INCLUDE_LIMIT if include else _STATE_DEFAULT_LIMIT)
        return _native_read_result(data, kind="state", limit=limit)

    def list_shader_assets(self, args: Mapping[str, Any]) -> dict:
        _native_read_args(args, set(), {
            "project_context_witness", "shelf", "search", "cursor", "limit", "refresh"})
        params = {key: args[key] for key in (
            "project_context_witness", "shelf", "search", "cursor", "limit", "refresh") if key in args}
        return _native_read_result(self._shader_request("GET", "/api/shaders/agent-operations/assets",
                                                     params=params), kind="assets", entries=args.get("limit", 50))

    def retry_shader_migration(self, args: Mapping[str, Any]) -> dict:
        """Delegate one flagged id to the native operation shared with Try again."""
        _native_read_args(args, {"project_context_witness", "shader_id"})
        shader_id = args["shader_id"]
        if type(shader_id) is not str or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", shader_id) is None:
            raise HextileClientError("Invalid flagged Shader id", kind="other", status_code=422)
        reply = self._shader_request("POST", "/api/shaders/agent-operations/migration/retry", dict(args))
        if type(reply) is dict and not _current_shader_schema(reply):
            raise _shader_format_refusal(reply=True)
        required = {"schema", "id", "name", "migration_status"}
        if type(reply) is dict and reply.get("id") == shader_id:
            name = reply.get("name")
            if (set(reply) == required and reply.get("migration_status") == "updated"
                    and type(name) is str and 1 <= len(name) <= 256):
                return reply
            if (set(reply) == required | {"reason", "backup_location"} and _valid_migration_row(reply)
                    and _workspace_path_text(reply["backup_location"])
                    and _absolute_task_path(reply["backup_location"])):
                return reply
        raise HextileClientError("Invalid Shader migration result. Refresh shader_list_assets before retrying.",
                                 kind="other")

    def get_shader_history(self, args: Mapping[str, Any]) -> dict:
        _native_read_args(args, {"shader", "project_context_witness"}, {"kind", "cursor", "limit", "newest"})
        params = {"origin": args["shader"]["origin"], "shader_id": args["shader"]["shaderId"],
                  "project_context_witness": args["project_context_witness"]}
        params.update({key: args[key] for key in ("kind", "cursor", "limit", "newest") if key in args})
        try:
            data = self.request_json("GET", "/api/shaders/agent-operations/history", params=params)
        except HextileClientError as exc:
            _raise_plain_refusal(exc)
            raise
        return _native_read_result(data, kind="history", entries=20)

    def get_shader_revision_thumbnail(self, args: Mapping[str, Any], revision: int) -> bytes:
        """One bounded JPEG read of a revision thumbnail (192px wide); 404 becomes thumbnail_missing."""
        _native_read_args(args, {"shader", "project_context_witness"}, set())
        shader = args["shader"]
        url = self._url(f"/api/shaders/covers/{urllib.parse.quote(str(shader['origin']), safe='')}/"
                        f"{urllib.parse.quote(str(shader['shaderId']), safe='')}") + "?" + urllib.parse.urlencode(
            {"revision": revision, "w": 192})
        req = urllib.request.Request(url, headers={**_REQUEST_HEADERS.get(), "X-Hextile-Agent": "mcp",
                                                   "Accept": "image/jpeg"}, method="GET")
        try:
            cm = self._opener(req, timeout=self.timeout) if self._opener is not None else urllib.request.urlopen(req, timeout=self.timeout)
            with cm as response:
                data = response.read(256 * 1024 + 1)
                if len(data) > 256 * 1024 or data[:2] != b"\xff\xd8" or \
                        response.headers.get("Content-Type", "").split(";", 1)[0].lower() != "image/jpeg":
                    raise HextileClientError("Invalid revision thumbnail", status_code=502, kind="other")
                return data
        except HextileClientError:
            raise
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise HextileClientError("No thumbnail was saved for this revision.", status_code=404,
                                         kind="thumbnail_missing") from exc
            raise HextileClientError("Revision thumbnail unavailable", status_code=exc.code,
                                     body=(exc.read(800) or b"").decode("utf-8", "replace"), kind="http") from exc
        except (urllib.error.URLError, ConnectionError, socket.timeout, TimeoutError, OSError) as exc:
            raise HextileClientError(APP_DOWN_MSG, status_code=None, body=str(exc), kind="app_down") from exc

    def get_shader_presets(self, args: Mapping[str, Any]) -> dict:
        _native_read_args(args, {"shader", "project_context_witness"})
        return _native_read_result(self._shader_request("GET", "/api/shaders/agent-operations/presets", params={
            "origin": args["shader"]["origin"], "shader_id": args["shader"]["shaderId"],
            "project_context_witness": args["project_context_witness"]}), kind="presets", entries=128)

    def _shader_history_args(self, args: Mapping[str, Any], operation: str, *,
                             minted: bool = False) -> Mapping[str, Any]:
        """Fill what the Shader already says: Library owner fields, and a Preset named or listed by shader_get_presets."""
        if not isinstance(args, Mapping):
            return args
        args = dict(args)
        if operation in {"shader_apply_preset", "shader_rename_preset", "shader_delete_preset", "shader_save_preset"}:
            if {"envelope_hash", "expected_preset_envelope_hash", "title"} & args.keys():
                raise _shader_format_refusal()
            for alias, field in (("id", "preset_id"), ("preset_hash", "expected_preset_hash")):
                if alias in args:
                    value = args.pop(alias)
                    if field in args and args[field] != value:
                        raise HextileClientError(f"{alias} and {field} disagree; send one", status_code=422, kind="other")
                    args[field] = value
        if operation in {"shader_apply_preset", "shader_rename_preset", "shader_delete_preset"} and (
                "name" in args or "expected_preset_hash" not in args):
            args = self._resolve_preset(args, conflict_status=422 if minted else 409)
        if ("library_intent" not in args and "studio_surface_id" not in args
                and isinstance(args.get("shader"), Mapping)):
            args["library_intent"] = "saved"
        if args.get("library_intent") == "saved" and "confirmation_scope" not in args \
                and isinstance(args.get("shader"), Mapping):
            scope = "shader_history_retention" if operation.startswith("shader_history_") else operation
            args["confirmation_scope"] = {"operation": scope, "shader": dict(args["shader"])}
        return args

    def _resolve_preset(self, args: dict, *, conflict_status: int = 409) -> dict:
        """One Preset by preset_id or name, with its current member hash when none was sent."""
        name = args.pop("name", None)
        if name is not None and (type(name) is not str or not name.strip()):
            raise HextileClientError("name must be a Preset name", status_code=422, kind="other")
        if name is None and "preset_id" not in args:
            raise HextileClientError("Send preset_id or name (a Preset name from shader_get_presets)",
                                     status_code=422, kind="other")
        presets = self.get_shader_presets({key: args[key] for key in ("shader", "project_context_witness") if key in args})
        rows = [row for row in presets.get("entries", []) if isinstance(row, Mapping)]
        named: list = []
        if name is not None:
            named = [row for row in rows if row.get("name") == name] or [
                row for row in rows if isinstance(row.get("name"), str)
                and row["name"].casefold() == name.strip().casefold()]
        if "preset_id" in args:
            found = [row for row in rows if row.get("id") == args["preset_id"]]
            if name is not None and (found or conflict_status == 422):
                if len(named) > 1:
                    raise HextileClientError(
                        f"preset_id and name disagree: {len(named)} Presets are named {json.dumps(name)}; "
                        "send preset_id only", status_code=conflict_status, kind="other")
                if (found or named) and (not found or not named or named[0].get("id") != found[0].get("id")):
                    raise HextileClientError(
                        f"preset_id {json.dumps(args['preset_id'])} and name {json.dumps(name)} disagree; "
                        "send one of them or matching values", status_code=conflict_status, kind="other")
        else:
            found = named
        titles = ", ".join(json.dumps(row.get("name")) for row in rows[:20]) or "none"
        if not found:
            raise HextileClientError(f"No Preset {json.dumps(name or args['preset_id'])} on this Shader. Presets: {titles}",
                                     status_code=404, kind="other")
        if len(found) > 1:
            raise HextileClientError(f"{len(found)} Presets are named {json.dumps(name)}; send preset_id instead",
                                     status_code=409, kind="other")
        args["preset_id"] = found[0]["id"]
        args.setdefault("expected_preset_hash", found[0].get("preset_hash"))
        return args

    def _shader_history_write(self, args: Mapping[str, Any], operation: str, path: str, *,
                              minted: bool = False) -> dict:
        args = _default_working_digest(self._shader_history_args(args, operation, minted=minted))
        checked = dict(args)
        if operation.startswith("shader_checkpoint_"):
            if checked.pop("action", None) != operation.removeprefix("shader_checkpoint_"):
                raise HextileClientError("Invalid checkpoint action", status_code=422, kind="other")
        elif operation.startswith("shader_history_"):
            if checked.pop("action", None) != operation.removeprefix("shader_history_"):
                raise HextileClientError("Invalid retention action", status_code=422, kind="other")
        _native_history_args(operation, checked)
        # Only a handler-minted request_id (shader_apply_preset short form) gets recovery guidance;
        # an explicit request_id keeps the long form's replies unchanged.
        recovery = ('Recover with shader_get_operation {shader, scope:"asset", request_id, '
                    "project_context_witness} using the reply's values; never resend.")
        sent = {"request_id": checked["request_id"]}
        try:
            receipt = self._shader_request("POST", path, dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    "Shader history outcome unknown; " + recovery if minted else
                    "Shader history outcome unknown; read shader_get_operation by original request_id. Do not submit again.",
                    kind="shader_operation_outcome_unknown", receipt=sent,
                    next_step=recovery if minted else None) from exc
            if minted:
                exc.receipt = {**(exc.receipt or {}), **sent}
            raise
        except http.client.HTTPException as exc:
            if not minted:
                raise
            raise HextileClientError("Shader history outcome unknown; " + recovery,
                                     kind="shader_operation_outcome_unknown", receipt=sent,
                                     next_step=recovery) from exc
        if isinstance(receipt, dict):
            _shape_merge_container(receipt)
        if (not isinstance(receipt, dict) or receipt.get("request_id") != checked["request_id"]
                or receipt.get("operation") != operation
                or receipt.get("state") not in {"pending", "applied", "saved", "refused", "failed", "unknown", "expired"}):
            raise HextileClientError(
                "Shader history acknowledgement unknown; " + recovery if minted else
                "Shader history acknowledgement unknown; read shader_get_operation by original request_id.",
                kind="shader_operation_outcome_unknown", receipt=sent,
                next_step=recovery if minted else None)
        if len(json.dumps(receipt, ensure_ascii=False).encode("utf-8")) > 32768:
            if minted:
                raise HextileClientError("Shader history receipt exceeds result limit", kind="other",
                                         receipt=sent, next_step=recovery)
            raise HextileClientError("Shader history receipt exceeds result limit", kind="other")
        return receipt

    def save_shader_preset(self, args: Mapping[str, Any]) -> dict:
        return self._shader_history_write(args, "shader_save_preset", "/api/shaders/agent-operations/presets/save")

    def apply_shader_preset(self, args: Mapping[str, Any], *, minted: bool = False) -> dict:
        return self._shader_history_write(args, "shader_apply_preset", "/api/shaders/agent-operations/presets/apply",
                                          minted=minted)

    def rename_shader_preset(self, args: Mapping[str, Any]) -> dict:
        return self._shader_history_write(args, "shader_rename_preset", "/api/shaders/agent-operations/presets/rename")

    def delete_shader_preset(self, args: Mapping[str, Any]) -> dict:
        return self._shader_history_write(args, "shader_delete_preset", "/api/shaders/agent-operations/presets/delete")

    def shader_checkpoint(self, args: Mapping[str, Any]) -> dict:
        action = args.get("action")
        if action not in {"save", "rename", "remove"}:
            raise HextileClientError("Invalid checkpoint action", status_code=422, kind="other")
        return self._shader_history_write(args, "shader_checkpoint_" + action,
                                          "/api/shaders/agent-operations/checkpoint")

    def restore_shader_revision(self, args: Mapping[str, Any]) -> dict:
        return self._shader_history_write(args, "shader_restore_revision", "/api/shaders/agent-operations/revisions/restore")

    def copy_shader_revision(self, args: Mapping[str, Any]) -> dict:
        return self._shader_history_write(args, "shader_copy_revision", "/api/shaders/agent-operations/revisions/copy")

    def shader_history_retention(self, args: Mapping[str, Any]) -> dict:
        action = args.get("action")
        if action not in {"preview", "compact"}:
            raise HextileClientError("Permanent history purge is a human action", status_code=403, kind="other")
        if action == "preview":
            if args.get("preview_operation", "compact") != "compact":
                raise HextileClientError("Unsupported history preview operation", status_code=422, kind="other")
            args = _default_working_digest(self._shader_history_args(args, "shader_history_preview"))
            checked = {key: value for key, value in args.items() if key != "action"}
            _native_history_args("shader_history_preview", checked)
            result = self._shader_request("POST", "/api/shaders/agent-operations/history-retention", dict(args))
            if (not isinstance(result, dict) or not isinstance(result.get("preview_token"), str)
                    or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 32768):
                raise HextileClientError("Invalid Shader history preview", kind="other")
            return result
        if "preview_operation" in args:
            # Shared schema const. Compact builds history_compact itself and does not read this field.
            if args.get("preview_operation") != "compact":
                raise HextileClientError("Invalid recoverable history preview", status_code=422, kind="other")
            args = {key: value for key, value in args.items() if key != "preview_operation"}
        return self._shader_history_write(args, "shader_history_" + action,
                                          "/api/shaders/agent-operations/history-retention")

    def get_shader_project_conventions(self, args: Mapping[str, Any]) -> dict:
        _native_read_args(args, {"project_context_witness"})
        try:
            data = self.request_json("GET", "/api/shaders/agent-operations/project-conventions", params=dict(args))
        except HextileClientError as exc:
            _raise_plain_refusal(exc)
            raise
        return _native_read_result(data, kind="conventions")

    def stage_shader_resource(self, args: Mapping[str, Any]) -> dict:
        args = _default_working_digest(args)
        required = {"shader", "project_context_witness", "base", "expected_working_digest", "source"}
        optional = {"resolution", "reduced_copy", "projection", "filter", "edge_u", "edge_v"}
        _native_read_args(args, required, optional)
        source = args["source"]
        fields = {"render_node": {"render_id", "node_id", "artifact_witness"},
                  "sequence_range": {"sequence_id", "start_index", "end_index", "fps_num", "fps_den"},
                  "local_path": set()}
        if (not isinstance(source, Mapping) or source.get("kind") not in fields
                or fields[source["kind"]] - source.keys()
                or set(source) - fields[source["kind"]] - {"kind"}
                - ({"path", "paths", "fps_num", "fps_den"} if source["kind"] == "local_path" else set())):
            raise HextileClientError("Invalid closed Shader resource source", status_code=422, kind="other")
        if source["kind"] == "local_path":
            paths = [source["path"]] if "path" in source else source.get("paths")
            if (("path" in source) == ("paths" in source) or type(paths) is not list or not 1 <= len(paths) <= 1024
                    or any(not _absolute_task_path(path) for path in paths)
                    or any(type(source[k]) is not int or source[k] < 1 for k in ("fps_num", "fps_den") if k in source)):
                raise HextileClientError("Expected absolute local task paths and positive FPS", status_code=422, kind="other")
        if (source["kind"] == "sequence_range" and
                (type(source["start_index"]) is not int or type(source["end_index"]) is not int
                 or source["end_index"] < source["start_index"])):
            raise HextileClientError("Invalid complete sequence range", status_code=422, kind="other")
        if args.get("resolution", "full") not in {"full", "4k", "8k", "12k", "16k"} or type(args.get("reduced_copy", False)) is not bool:
            raise HextileClientError("Invalid resource resolution", status_code=422, kind="other")
        try:
            result = self._shader_request("POST", "/api/shaders/agent-operations/resources/stage", dict(args),
                                          timeout=LONG_OPERATION_TIMEOUT_S)
        except HextileClientError as exc:
            cause = exc.__cause__
            if isinstance(cause, urllib.error.URLError):
                cause = cause.reason
            if exc.kind == "app_down" and isinstance(cause, (TimeoutError, socket.timeout)):
                raise HextileClientError(
                    "360 Hextile is running, but preparing these frames took too long. It may still be finishing: "
                    "wait a few minutes before trying again, or stage a shorter frame range.",
                    kind="stage_timeout") from exc
            raise
        if (type(result) is not dict or result.get("schema") != 1
                or type(result.get("frames")) is not list or not 1 <= len(result["frames"]) <= 1024
                or result.get("frame_count") != len(result["frames"])
                or any(type(row) is not dict or set(row) != {"index", "sha256", "width", "height"}
                       or type(row["index"]) is not int or type(row["sha256"]) is not str
                       or _WORKSPACE_DIGEST.fullmatch(row["sha256"]) is None for row in result["frames"])
                or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 262144):
            raise HextileClientError("Shader resource stage acknowledgement is invalid", kind="other")
        return result

    def _shader_scoped_write(self, args: Mapping[str, Any], operation: str, path: str,
                             required: set[str], optional: set[str] = frozenset()) -> dict:
        _closed_argument_error("Invalid closed Shader operation", args, required, set(optional))
        _check_shader_seen(args)
        try:
            valid = type(args["request_id"]) is str and str(uuid.UUID(args["request_id"])) == args["request_id"] and uuid.UUID(args["request_id"]).version == 4
        except (ValueError, TypeError, KeyError):
            valid = False
        if not valid:
            raise HextileClientError("Invalid Shader request ID", status_code=422, kind="other")
        _native_read_args({key: args[key] for key in ("shader", "project_context_witness")}
                          if "shader" in required else {"project_context_witness": args["project_context_witness"]},
                          {"shader", "project_context_witness"} if "shader" in required else {"project_context_witness"})
        try:
            receipt = self._shader_request("POST", path, dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError("Shader operation outcome unknown; retry only the original request ID.",
                    kind="shader_operation_outcome_unknown", receipt={"request_id": args["request_id"]}) from exc
            raise
        if type(receipt) is dict:
            _shape_merge_container(receipt)
        if (type(receipt) is not dict or receipt.get("schema") != 1
                or receipt.get("request_id") != args["request_id"] or receipt.get("operation") != operation
                or receipt.get("state") not in {"pending", "applied", "saved", "refused", "failed", "unknown", "expired"}
                or len(json.dumps(receipt, ensure_ascii=False).encode("utf-8")) > 65536):
            raise HextileClientError("Shader operation acknowledgement unknown; use original request ID.",
                kind="shader_operation_outcome_unknown", receipt={"request_id": args["request_id"]})
        return receipt

    def set_shader_resource(self, args: Mapping[str, Any]) -> dict:
        args = _default_working_digest(args)
        required = {"shader", "project_context_witness", "request_id", "base", "expected_working_digest", "action", "slot_id"}
        optional = {"staged_token", "filter", "edge_u", "edge_v", "time_mode", "end_mode", "hold_index",
                    "library_intent", "confirmation_scope", "studio_surface_id", "expected_edit_sequence", "seen"}
        if args.get("action") not in {"attach", "replace", "locate", "remove", "settings"}:
            raise HextileClientError("Unknown resource action", status_code=422, kind="other")
        if (args["action"] in {"attach", "replace", "locate"}) != ("staged_token" in args):
            raise HextileClientError("Resource stage token mismatch", status_code=422, kind="other")
        return self._shader_scoped_write(args, "shader_set_resource", "/api/shaders/agent-operations/resources/set",
                                         required, optional)

    def find_shader_media(self, args: Mapping[str, Any]) -> dict:
        """Find an image, sequence or video for a Shader input. Read-only."""
        required = {"words", "kind", "where"}
        optional = {"cursor"}
        _closed_argument_error("Expected find_shader_media arguments", args, required, optional,
                               next_step="Pass words, kind and where; where may be here, recent or an absolute path.")
        where = args["where"]
        if (args["kind"] not in {"image", "sequence", "video", "all"}
                or type(args["words"]) is not str or len(args["words"]) > 128
                or type(where) is not str or not 1 <= len(where) <= 4096
                or not (where in {"here", "recent"} or _absolute_task_path(where))):
            raise HextileClientError("Invalid find_shader_media arguments", status_code=422, kind="other",
                                     code="invalid_arguments",
                                     next_step="Pass kind image, sequence, video or all and where here, recent or "
                                               "an absolute path.")
        if where.startswith("/mnt/"):
            raise HextileClientError("The app needs a Windows path such as E:\\media, not /mnt/e/...",
                                     status_code=422, kind="other", code="invalid_arguments",
                                     next_step="Send E:\\media\\... as the app sees it, or here or recent.")
        if "cursor" in args and (type(args["cursor"]) is not str or not 1 <= len(args["cursor"]) <= 4096):
            raise HextileClientError("Invalid find_shader_media cursor", status_code=422, kind="other",
                                     code="invalid_arguments", next_step="Pass next_cursor as returned, or omit it.")
        try:
            result = self.request_json("POST", "/api/shaders/agent-operations/find-media", dict(args))
        except HextileClientError as exc:
            _raise_shader_input_refusal(exc)
            raise
        if (type(result) is not dict or set(result) - {"next_step"} != {"hits", "next_cursor", "total", "skipped"}
                or type(result.get("next_step", {})) is not dict):
            raise HextileClientError("Invalid media search result", kind="other")
        hits = result["hits"]
        if (type(hits) is not list or len(hits) > 100
                or type(result["total"]) is not int or result["total"] < 0
                or type(result["skipped"]) is not list or not all(type(row) is dict for row in result["skipped"])
                or result["next_cursor"] is not None and (type(result["next_cursor"]) is not str
                                                          or len(result["next_cursor"]) > 4096)):
            raise HextileClientError("Invalid media search result", kind="other")
        for row in hits:
            what = row.get("why_not") if type(row) is dict else None
            if (type(row) is not dict
                    or not {"source", "name", "project", "kind", "versions", "frames", "fps", "width", "height",
                            "shape", "created_at", "usable"} <= row.keys()
                    or row["kind"] not in {"render", "image", "sequence", "video"}
                    or type(row["usable"]) is not bool
                    or any(key in row and (type(row[key]) is not int or row[key] < 0)
                           for key in ("bytes", "copy_bytes"))
                    or what is not None and (type(what) is not dict or set(what) != {"code", "message"})
                    or len(json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 8192):
                raise HextileClientError("Invalid media search result", kind="other")
        return result

    def edit_shader_input(self, args: Mapping[str, Any]) -> dict:
        """Change a Shader's inputs, locate the file behind one, or follow a video copy. Saves itself."""
        forms = {"request_id", "shader", "edits", "locate", "copy"}
        chosen = {"edits", "locate", "copy"} & set(args) if isinstance(args, Mapping) else set()
        if not isinstance(args, Mapping) or not ({"request_id", "shader"} <= args.keys()) or len(chosen) != 1:
            raise HextileClientError("Expected edit-input arguments", status_code=422, kind="other",
                                     code="invalid_arguments",
                                     next_step="Pass request_id, shader {origin, shaderId} and one of edits, locate or copy.")
        if set(args) != forms - ({"edits", "locate", "copy"} - chosen):
            raise HextileClientError("edit-input takes one of edits, locate or copy, not more or unknown keys",
                                     status_code=422, kind="other", code="invalid_arguments",
                                     next_step="Send one form: edits (1 to 16), locate {input, path}, or copy status or cancel.")
        shader = args["shader"]
        if (not isinstance(shader, Mapping) or set(shader) != {"origin", "shaderId"}
                or shader["origin"] not in {"builtin", "user", "project"}
                or type(shader["shaderId"]) is not str
                or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", shader["shaderId"]) is None):
            raise HextileClientError("Invalid Shader target", status_code=422, kind="other")
        try:
            valid = type(args["request_id"]) is str and str(uuid.UUID(args["request_id"])) == args["request_id"] \
                and uuid.UUID(args["request_id"]).version == 4
        except (ValueError, TypeError, AttributeError):
            valid = False
        if not valid:
            raise HextileClientError("Invalid request_id: pass a fresh canonical UUIDv4", status_code=422,
                                     kind="other")
        body: dict[str, Any] = {"request_id": args["request_id"], "shader": dict(shader)}
        if "copy" in args:
            if args["copy"] not in {"status", "cancel"}:
                raise HextileClientError("copy takes status or cancel, with the request_id of the edit that copies",
                                         status_code=422, kind="other")
            body["copy"] = args["copy"]
        elif "locate" in args:
            locate = args["locate"]
            if (not isinstance(locate, Mapping) or set(locate) != {"input", "path"}
                    or type(locate["input"]) is not str or _INPUT_SLOT.fullmatch(locate["input"]) is None
                    or type(locate["path"]) is not str or not _absolute_task_path(locate["path"])
                    or len(locate["path"]) > 4096 or "\x00" in locate["path"]):
                raise HextileClientError("Invalid locate: pass {input, path} with an absolute folder or file path as "
                                         "the app sees it (for example E:\\media\\sky.png, not /mnt/e/...).",
                                         status_code=422, kind="other")
            if type(locate["path"]) is str and locate["path"].startswith("/mnt/"):
                raise HextileClientError("The app needs a Windows path such as E:\\media\\sky.png, not /mnt/e/...",
                                         status_code=422, kind="other")
            body["locate"] = {"input": locate["input"], "path": locate["path"]}
        else:
            edits = args["edits"]
            if type(edits) is not list or not 1 <= len(edits) <= 16:
                raise HextileClientError("Invalid edits: pass a list of 1 to 16 input edits.", status_code=422,
                                         kind="other")
            for number, row in enumerate(edits, 1):
                if problem := _input_edit_problem(row):
                    raise HextileClientError(f"Edit {number} is wrong: {problem}. Nothing was changed.",
                                             status_code=422, kind="other")
            body["edits"] = [dict(row) for row in edits]
        try:
            result = self.request_json("POST", "/api/shaders/agent-operations/edit-input", body)
        except HextileClientError as exc:
            if exc.kind == "http" and exc.status_code is not None and 400 <= exc.status_code < 500:
                _raise_shader_input_refusal(exc)
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500:
                raise HextileClientError(
                    "Shader input edit outcome unknown; before another edit send the same call with the same "
                    "request_id (it is not saved twice), or read shader_get_operation with that request_id, scope "
                    '"asset" and the Shader.', kind="shader_input_outcome_unknown",
                    receipt={"request_id": body["request_id"]}) from exc
            raise
        return _shader_input_receipt(body, result)

    def register_sequence_folder(self, args: Mapping[str, Any]) -> dict:
        """Make a folder of finished pictures a sequence of the open Project. Writes one small file in it."""
        required = {"folder_path"}
        optional = {"name", "frame_rate", "files"}
        _closed_argument_error("Expected register_sequence_folder arguments", args, required, optional,
                               next_step="Pass folder_path, and optionally name, frame_rate {num, den} and files.")
        folder_path = args["folder_path"]
        name, rate, files = args.get("name"), args.get("frame_rate"), args.get("files")
        if (type(folder_path) is not str or not 1 <= len(folder_path) <= 4096 or "\x00" in folder_path
                or not _absolute_task_path(folder_path)):
            raise HextileClientError("folder_path must be an absolute folder path as the app sees it "
                                     "(for example E:\\Shots\\walk).", status_code=422, kind="other",
                                     code="invalid_arguments",
                                     next_step="Send the full Windows path of the folder.")
        if name is not None and (type(name) is not str or not 1 <= len(name) <= 128):
            raise HextileClientError("name must be 1 to 128 characters", status_code=422, kind="other",
                                     code="invalid_arguments")
        if rate is not None and (type(rate) is not dict or set(rate) != {"num", "den"}
                                 or any(type(rate[key]) is not int or not 1 <= rate[key] <= 1000000 for key in ("num", "den"))):
            raise HextileClientError("frame_rate must be {num, den} with whole numbers from 1 to 1000000",
                                     status_code=422, kind="other", code="invalid_arguments")
        if files is not None and (type(files) is not list or not 1 <= len(files) <= 10000
                                  or not all(type(item) is str and 1 <= len(item) <= 512
                                             and "\x00" not in item and "/" not in item and "\\" not in item
                                             for item in files)):
            raise HextileClientError("files must list 1 to 10000 image file names in that folder",
                                     status_code=422, kind="other", code="invalid_arguments")
        body: dict[str, Any] = {"folder_path": folder_path}
        if name is not None:
            body["name"] = name
        if rate is not None:
            body["frame_rate"] = dict(rate)
        if files is not None:
            body["files"] = list(files)
        try:
            result = self.request_json("POST", "/api/sequences/register-folder/agent", body,
                                       timeout=LONG_OPERATION_TIMEOUT_S)
        except HextileClientError as exc:
            if exc.kind == "http" and exc.status_code is not None and 400 <= exc.status_code < 500:
                _raise_sequence_folder_refusal(exc)
            raise
        if type(result) is not dict or set(result) != {
                "sequence_id", "source", "name", "frames", "fps", "seconds", "width", "height", "written", "reply"}:
            raise HextileClientError("Invalid sequence folder result", kind="other")
        source, sequence_id, seq_name = result["source"], result["sequence_id"], result["name"]
        width, height, written = result["width"], result["height"], result["written"]
        if (not _small_json(result, 16384)
                or type(sequence_id) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sequence_id) is None
                or type(source) is not dict or source.get("kind") != "sequence"
                or source.get("sequence_id") != sequence_id or not _valid_input_source(source)
                or type(seq_name) is not str or not 0 < len(seq_name) <= 256 or source.get("name") != seq_name
                or type(result["frames"]) is not int or result["frames"] < 0
                or type(result["fps"]) is not list or len(result["fps"]) != 2
                or any(type(part) is not int or not 1 <= part <= 1000000 for part in result["fps"])
                or type(result["seconds"]) not in (int, float) or isinstance(result["seconds"], bool)
                or not math.isfinite(result["seconds"]) or result["seconds"] < 0
                or any(value is not None and (type(value) is not int or value < 1) for value in (width, height))
                or (width is None) != (height is None)
                or written is not None and (type(written) is not str or not 1 <= len(written) <= 4096
                                            or any(ord(char) < 32 for char in written))
                or type(result["reply"]) is not list or not 1 <= len(result["reply"]) <= 64
                or not all(type(line) is str and 0 < len(line) <= 4200 for line in result["reply"])):
            raise HextileClientError("Invalid sequence folder result", kind="other")
        return result

    def get_shader_library_organization(self, args: Mapping[str, Any]) -> dict:
        required, optional = {"project_context_witness", "origin"}, {"cursor", "limit", "revision", "folder_id"}
        _native_read_args(args, required, optional)
        if args["origin"] not in {"project", "user"} or ("folder_id" in args and "revision" not in args):
            raise HextileClientError("Invalid organization scope", status_code=422, kind="other")
        result = self._shader_request("GET", "/api/shaders/agent-operations/library/organization", params=dict(args))
        if (type(result) is not dict or set(result) != {"schema", "project_context_witness", "origin", "status",
                "revision", "folders", "assigned_shader_ids", "next_cursor"}
                or result["schema"] != 1 or result["origin"] != args["origin"]
                or result["project_context_witness"] != args["project_context_witness"]
                or result["status"] not in {"ready", "unavailable"}
                or type(result["folders"]) is not list or len(result["folders"]) > 50
                or type(result["assigned_shader_ids"]) is not list or len(result["assigned_shader_ids"]) > 50
                or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 65536):
            raise HextileClientError("Invalid bounded organization read", kind="other")
        return result

    def organize_shader_library(self, args: Mapping[str, Any]) -> dict:
        required = {"request_id", "project_context_witness", "origin", "library_session_id", "expected_revision", "command"}
        if args.get("origin") not in {"project", "user"} or not isinstance(args.get("command"), Mapping):
            raise HextileClientError("Invalid organization action", status_code=422, kind="other")
        if args["command"].get("kind") not in {"createFolder", "renameFolder", "removeFolder", "moveShader", "moveShaders", "undo"}:
            raise HextileClientError("Unknown organization action", status_code=422, kind="other")
        return self._shader_scoped_write(args, "shader_organize_library", "/api/shaders/agent-operations/library/organize",
                                         required)

    def set_shader_tags(self, args: Mapping[str, Any]) -> dict:
        required = {"request_id", "project_context_witness", "command"}
        command = args.get("command")
        if (not isinstance(command, Mapping) or set(command) != {"kind", "shader", "tagId", "assigned"}
                or command.get("kind") != "setShaderTag" or type(command.get("assigned")) is not bool):
            raise HextileClientError("Invalid Shader tag assignment", status_code=422, kind="other")
        _native_shader_args("state", {"shader": command["shader"], "project_context_witness": args["project_context_witness"]})
        return self._shader_scoped_write(args, "shader_set_tags", "/api/shaders/agent-operations/library/tags", required, {"seen"})

    def set_shader_project_conventions(self, args: Mapping[str, Any]) -> dict:
        required = {"request_id", "project_context_witness", "expected_digest", "profiles", "default_profile_id"}
        if (type(args.get("profiles")) is not list or len(args["profiles"]) > 8
                or any(type(row) is not dict for row in args["profiles"])
                or (args.get("expected_digest") is not None and
                    (type(args["expected_digest"]) is not str or re.fullmatch(r"[0-9a-f]{64}", args["expected_digest"]) is None))):
            raise HextileClientError("Invalid Project convention CAS", status_code=422, kind="other")
        return self._shader_scoped_write(args, "shader_set_project_conventions",
            "/api/shaders/agent-operations/project-conventions", required, {"seen"})

    def rename_shader_asset(self, args: Mapping[str, Any]) -> Any:
        args = _default_working_digest(args)
        if isinstance(args, Mapping) and isinstance(args.get("shader"), Mapping):
            # Renaming a Library title is the confirmed scope itself; fill it so agents never assemble it.
            args = {"library_intent": "saved",
                    "confirmation_scope": {"operation": "rename", "shader": dict(args["shader"])}, **args}
        _native_shader_args("rename", args)
        request_id = args["request_id"]
        try:
            receipt = self._shader_request("POST", "/api/shaders/agent-operations/rename", dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    "Shader rename outcome unknown; read shader_get_operation by request_id. Do not submit again.",
                    kind="shader_operation_outcome_unknown", receipt={"request_id": request_id}) from exc
            raise
        if not _accepted_rename_receipt(receipt, args):
            raise HextileClientError(
                "Shader rename acknowledgement unknown; read shader_get_operation by request_id.",
                kind="shader_operation_outcome_unknown", receipt={"request_id": request_id})
        return receipt

    def change_shader_id(self, args: Mapping[str, Any]) -> dict:
        target_fields = ("shader", "project_context_witness", "request_id")
        _closed_argument_error("Change Shader ID", args, {*target_fields, "new_shader_id", "base"}, set())
        _native_shader_args("status", {key: args[key] for key in target_fields})
        shader = args["shader"]
        new_id, base = args["new_shader_id"], args["base"]
        if (shader["origin"] != "user" or not isinstance(new_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", new_id) or not _reply_base(base)):
            raise HextileClientError("Change Shader ID needs a My Library target, exact new ID and saved base.",
                                     status_code=422, kind="other")
        body = {**args, "confirmation_scope": {
            "operation": "change_id", "shader": dict(shader), "new_shader_id": new_id,
        }}
        unknown = HextileClientError(
            "Shader ID change outcome unknown. Read shader_get_operation with the original Shader and request ID.",
            kind="shader_operation_outcome_unknown", receipt={"request_id": args["request_id"]})
        try:
            result = self._shader_request("POST", "/api/shaders/agent-operations/change-id", body)
        except HextileClientError as exc:
            status = exc.status_code
            if status is not None and 400 <= status < 500 and status not in {408, 429}:
                raise
            raise unknown from exc
        if (not isinstance(result, dict) or result.get("status") != "committed"
                or result.get("previous_shader_id") != shader["shaderId"] or result.get("shader_id") != new_id
                or type(result.get("commit")) is not int or result["commit"] < 1
                or type(result.get("revision")) is not int or result["revision"] != base["working_revision"]
                or result.get("digest") != base["document_hash"] or result.get("base") != base):
            raise unknown
        return result

    def delete_shader_asset(self, args: Mapping[str, Any]) -> Any:
        if isinstance(args, Mapping) and "expected_working_digest" not in args:
            base = args.get("base")
            digest = base.get("document_hash") if isinstance(base, Mapping) else None
            if type(digest) is str:
                args = {**args, "expected_working_digest": digest}
        elif isinstance(args, Mapping):
            base = args.get("base")
            if isinstance(base, Mapping) and type(base.get("document_hash")) is str \
                    and args["expected_working_digest"] != base["document_hash"]:
                message = "expected_working_digest must equal base.document_hash; base is the conflict check."
                raise HextileClientError(message, kind="other", status_code=422, receipt={
                    "code": "invalid_arguments", "message": message,
                    "next_step": "Omit expected_working_digest or set it to base.document_hash."})
        _native_shader_args("delete", args)
        request_id = args["request_id"]
        try:
            receipt = self._shader_request("POST", "/api/shaders/agent-operations/delete", dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError("Shader delete outcome unknown; read shader_get_operation by request_id.",
                    kind="shader_operation_outcome_unknown", receipt={"request_id": request_id}) from exc
            raise
        if not _accepted_delete_receipt(receipt, args):
            raise HextileClientError("Shader delete acknowledgement unknown; read shader_get_operation by request_id.",
                kind="shader_operation_outcome_unknown", receipt={"request_id": request_id})
        return receipt

    def _mounted_shader_action(self, args: Mapping[str, Any], operation: str, path: str) -> dict:
        submitted = args
        if operation == "shader_set_capture" and isinstance(args, Mapping) and "seen" in args:
            _check_shader_seen(args)
            args = {key: args[key] for key in args if key != "seen"}
        common = {"shader", "project_context_witness", "studio_surface_id", "request_id"}
        extras = ({"schema", "action", "seed", "capture_defaults"} if operation == "shader_set_capture" else
                  {"title"} if operation == "shader_save_as" else
                  {"direction", "owner"})
        if not isinstance(args, Mapping) or not common <= set(args) or set(args) - common - extras - {"expected_edit_sequence"}:
            raise HextileClientError("Invalid mounted Shader action", kind="other", status_code=422)
        keys = set(args) - {"expected_edit_sequence"}
        ref = args["shader"]
        try:
            valid_id = str(uuid.UUID(args["request_id"])) == args["request_id"] and uuid.UUID(args["request_id"]).version == 4
        except (ValueError, AttributeError, TypeError):
            valid_id = False
        if (not valid_id or type(ref) is not dict or set(ref) != {"origin", "shaderId"}
                or ref["origin"] not in {"builtin", "user", "project"}
                or type(ref["shaderId"]) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ref["shaderId"])
                or any(type(args[key]) is not str or not 1 <= len(args[key]) <= 256
                       for key in ("project_context_witness", "studio_surface_id"))
                or ("expected_edit_sequence" in args and
                    (type(args["expected_edit_sequence"]) is not int or not 0 <= args["expected_edit_sequence"] <= 2**53 - 1))):
            raise HextileClientError("Invalid mounted Shader owner", kind="other", status_code=422)
        if operation == "shader_set_capture":
            if args.get("action") == "live_seed":
                valid = (keys == common | {"action", "seed"} and type(args["seed"]) is int
                         and 0 <= args["seed"] <= 0xffffffff)
            else:
                if args.get("action") == "defaults" and (
                        not _current_shader_schema(args)
                        or type(args.get("capture_defaults")) is dict and "frame_rate" in args["capture_defaults"]):
                    raise _shader_format_refusal()
                valid = (args.get("action") == "defaults" and keys == common | {"schema", "action", "capture_defaults"}
                         and type(args["capture_defaults"]) is dict
                         and set(args["capture_defaults"]) == {"frame", "time", "time_delta", "fps",
                                                                "pointer", "seed", "ray_origin"}
                         and _shader_fps(args["capture_defaults"]["fps"]))
        elif operation == "shader_save_as":
            valid = (keys in (common, common | {"title"})
                     and ("title" not in args or type(args["title"]) is str
                          and 1 <= len(args["title"]) <= 256))
        else:
            owner = args.get("owner")
            valid = (set(args) == common | {"direction", "owner"} and type(args["direction"]) is int
                     and args["direction"] in {-1, 1} and type(owner) is dict
                     and set(owner) == {"owner_id", "owner_generation", "viewer_generation", "source_epoch"}
                     and type(owner["owner_id"]) is str and 1 <= len(owner["owner_id"]) <= 128
                     and all(type(owner[key]) is int and owner[key] >= 0
                             for key in ("owner_generation", "viewer_generation", "source_epoch")))
        try:
            bounded = len(json.dumps(dict(args), allow_nan=False).encode("utf-8")) <= 4096
        except (TypeError, ValueError, UnicodeError):
            bounded = False
        if not valid or not bounded:
            raise HextileClientError("Invalid mounted Shader action", kind="other", status_code=422)
        try:
            receipt = self._shader_request("POST", path, dict(submitted))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    "Mounted Shader outcome unknown; read shader_get_operation with the original request_id.",
                    kind="shader_operation_outcome_unknown", receipt={"request_id": args["request_id"]}) from exc
            raise
        if (type(receipt) is not dict or receipt.get("request_id") != args["request_id"]
                or receipt.get("operation") != operation
                or receipt.get("state") not in {"pending", "applied", "refused", "unknown", "expired"}):
            raise HextileClientError("Mounted Shader acknowledgement unknown; read shader_get_operation.",
                                     kind="shader_operation_outcome_unknown", receipt={"request_id": args["request_id"]})
        return receipt

    def set_shader_capture(self, args: Mapping[str, Any]) -> dict:
        return self._mounted_shader_action(args, "shader_set_capture", "/api/shaders/agent-operations/capture")

    def _shader_playback(self, args: Mapping[str, Any], operation: str) -> dict:
        step = operation == "shader_step_frame"
        required = {"shader", "project_context_witness", "request_id", "direction" if step else "action"}
        allowed = required | ({"owner"} if step else {"time"})
        if not isinstance(args, Mapping) or not required <= set(args) or set(args) - allowed:
            raise HextileClientError("Invalid Shader playback action", kind="other", status_code=422)
        _native_read_args({key: args[key] for key in ("shader", "project_context_witness")},
                          {"shader", "project_context_witness"})
        request_id = args["request_id"]
        try:
            valid_id = type(request_id) is str and str(uuid.UUID(request_id)) == request_id and uuid.UUID(request_id).version == 4
        except (ValueError, TypeError, AttributeError):
            valid_id = False
        action = "step" if step else args["action"]
        owner = args.get("owner") if step else None
        if (not valid_id or action not in {"play", "pause", "seek", "step"}
                or (step and (type(args["direction"]) is not int or args["direction"] not in {-1, 1}
                    or owner is not None and (type(owner) is not dict
                    or set(owner) != {"owner_id", "owner_generation", "viewer_generation", "source_epoch"}
                    or type(owner["owner_id"]) is not str or not 1 <= len(owner["owner_id"]) <= 128
                    or any(type(owner[key]) is not int or owner[key] < 0
                           for key in ("owner_generation", "viewer_generation", "source_epoch")))))
                or (not step and ((action == "seek") != ("time" in args)
                    or "time" in args and (type(args["time"]) not in {int, float}
                                               or not math.isfinite(args["time"]) or args["time"] < 0)))):
            raise HextileClientError("Invalid Shader playback action", kind="other", status_code=422)
        ref = args["shader"]
        payload = {"origin": ref["origin"], "action": action, "request_id": request_id}
        if step:
            payload["direction"] = args["direction"]
            data = self.get_live_context()
            surface = data.get("current_surface") if isinstance(data, dict) else None
            mounted = surface.get("shader") if isinstance(surface, dict) else None
            owner_keys = ("owner_id", "owner_generation", "viewer_generation", "source_epoch")
            same = (isinstance(surface, dict) and surface.get("kind") == "shader_workshop"
                    and isinstance(mounted, dict)
                    and mounted.get("origin") == ref.get("origin")
                    and mounted.get("shaderId") == ref.get("shaderId")
                    # An omitted owner steps the preview owner mounted now.
                    and (owner is None or all(surface.get(key) == owner[key] for key in owner_keys)))
            if not same:
                message = "The mounted Shader preview owner changed. Read the current surface before stepping."
                raise HextileClientError(message, kind="other", status_code=409, receipt={
                    "code": "owner_changed", "message": message, "next_step": "get_live_context"})
        elif action == "seek":
            payload["time"] = args["time"]
        receipt = self.request_json("POST", f"/api/shaders/{ref['shaderId']}/playback", payload)
        if type(receipt) is not dict or receipt.get("delivery") not in {"delivered", "no_workshop"}:
            raise HextileClientError("Shader playback delivery unknown; inspect the Workshop before retrying.",
                                     kind="shader_operation_outcome_unknown", receipt={"request_id": request_id})
        return {"request_id": request_id, "operation": operation, "delivery": receipt["delivery"],
                "state": "applied" if receipt["delivery"] == "delivered" else "refused"}

    def control_shader_clock(self, args: Mapping[str, Any]) -> dict:
        return self._shader_playback(args, "shader_control_clock")

    def step_shader_frame(self, args: Mapping[str, Any]) -> dict:
        return self._shader_playback(args, "shader_step_frame")

    def _shader_ref_ok(self, value: Any) -> bool:
        return (type(value) is dict and set(value) == {"origin", "shaderId"}
                and value["origin"] in {"builtin", "user", "project"}
                and type(value["shaderId"]) is str
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value["shaderId"]) is not None)

    def _request_shader_open(self, args: Mapping[str, Any]) -> dict:
        """Ask to open a Shader. The mounted pair is optional; the same target is allowed."""
        required = {"request_id", "project_context_witness", "target"}
        optional = {"shader", "studio_surface_id", "force", "expected_edit_sequence"}
        if not isinstance(args, Mapping) or not required <= set(args) or set(args) - required - optional:
            raise HextileClientError("Invalid mounted Shader action", kind="other", status_code=422)
        if ("shader" in args) != ("studio_surface_id" in args):
            raise HextileClientError("Invalid mounted Shader action", kind="other", status_code=422)
        try:
            valid_id = (str(uuid.UUID(args["request_id"])) == args["request_id"]
                        and uuid.UUID(args["request_id"]).version == 4)
        except (ValueError, AttributeError, TypeError):
            valid_id = False
        witness = args.get("project_context_witness")
        surface = args.get("studio_surface_id")
        sequence = args.get("expected_edit_sequence")
        if (not valid_id or type(witness) is not str or not 1 <= len(witness) <= 256
                or not self._shader_ref_ok(args.get("target"))
                or ("shader" in args and not self._shader_ref_ok(args.get("shader")))
                or ("studio_surface_id" in args and (type(surface) is not str or not 1 <= len(surface) <= 256))
                or ("force" in args and type(args["force"]) is not bool)
                or ("expected_edit_sequence" in args
                    and (type(sequence) is not int or not 0 <= sequence <= 2**53 - 1))):
            raise HextileClientError("Invalid mounted Shader owner", kind="other", status_code=422)
        try:
            bounded = len(json.dumps(dict(args), allow_nan=False).encode("utf-8")) <= 4096
        except (TypeError, ValueError, UnicodeError):
            bounded = False
        if not bounded:
            raise HextileClientError("Invalid mounted Shader action", kind="other", status_code=422)
        try:
            receipt = self._shader_request("POST", "/api/shaders/agent-operations/open", dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    "Mounted Shader outcome unknown; read shader_get_operation with the original request_id.",
                    kind="shader_operation_outcome_unknown", receipt={"request_id": args["request_id"]}) from exc
            raise
        if (type(receipt) is not dict or receipt.get("request_id") != args["request_id"]
                or receipt.get("operation") != "shader_open_asset"
                or receipt.get("state") not in {"pending", "applied", "refused", "unknown", "expired",
                                                 "requested", "dismissed", "superseded"}):
            raise HextileClientError("Mounted Shader acknowledgement unknown; read shader_get_operation.",
                                     kind="shader_operation_outcome_unknown",
                                     receipt={"request_id": args["request_id"]})
        if receipt["state"] in {"requested", "pending"}:
            lookup = args.get("shader") or args["target"]
            receipt = {**receipt, "next_step": (
                "Poll shader_get_operation with request_id " + args["request_id"]
                + ", project_context_witness " + json.dumps(witness)
                + ', scope "asset" and shader ' + json.dumps(lookup, separators=(",", ":"))
                + " (the mounted Shader you sent, or the target when none was mounted).")}
        return receipt

    def open_shader_asset(self, args: Mapping[str, Any]) -> dict:
        return self._request_shader_open(args)

    def save_shader_as(self, args: Mapping[str, Any]) -> dict:
        return self._mounted_shader_action(args, "shader_save_as", "/api/shaders/agent-operations/save-as")

    def _create_shader_asset(self, args: Mapping[str, Any], action: str) -> dict:
        if not isinstance(args, Mapping):
            raise HextileClientError("Invalid Shader creation", kind="other", status_code=422)
        source = ({"origin": "builtin", "shaderId": "hx_starter"} if action == "new" else
                  None if action == "paste" else args.get("shader"))
        if action == "paste":
            try:
                valid_id = (type(args.get("request_id")) is str
                            and str(uuid.UUID(args["request_id"])) == args["request_id"]
                            and uuid.UUID(args["request_id"]).version == 4)
            except (ValueError, AttributeError):
                valid_id = False
            if (not valid_id or type(args.get("project_context_witness")) is not str
                    or not args["project_context_witness"]):
                raise HextileClientError("Invalid Shader creation", kind="other", status_code=422)
        else:
            _native_shader_args("status", {"shader": source,
                "project_context_witness": args.get("project_context_witness"), "request_id": args.get("request_id")})
        expected = ({"request_id", "project_context_witness", "action", "template_id"} if action == "new" else
                    {"request_id", "project_context_witness", "action", "source"} if action == "paste" else
                    {"request_id", "project_context_witness", "action", "shader", "expected_document_hash"})
        optional = {"space", "title"} if action == "new" else {"title"} if action == "paste" else {"checkpoint_id"}
        valid = (expected <= set(args) and not set(args) - expected - optional and args.get("action") == action)
        if action == "new":
            valid = valid and args.get("template_id") == "hx_starter" and args.get("space", "direction_360") in {
                "direction_360", "equirect_map", "ray_360", "shadertoy_image"}
        elif action == "paste":
            try:
                source_bytes = args["source"].encode("utf-8", errors="strict") if type(args["source"]) is str else b""
            except UnicodeError:
                source_bytes = b""
            valid = valid and bool(source_bytes) and len(source_bytes) <= 2 * 1024 * 1024
        else:
            valid = valid and type(args.get("expected_document_hash")) is str and bool(
                _WORKSPACE_DIGEST.fullmatch(args["expected_document_hash"]))
            if "checkpoint_id" in args:
                valid = valid and type(args["checkpoint_id"]) is str and bool(
                    re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args["checkpoint_id"]))
        if action in {"new", "paste"} and "title" in args:
            valid = valid and type(args["title"]) is str and bool(args["title"].strip()) and len(args["title"]) <= 256
        if not valid:
            if isinstance(args, Mapping):
                missing = sorted(expected - set(args))
                unknown = sorted(set(args) - expected - optional)
                if missing or unknown:
                    parts = []
                    if missing:
                        parts.append("missing " + ", ".join(missing))
                    if unknown:
                        parts.append("unknown " + ", ".join(unknown))
                    raise HextileClientError("Invalid Shader creation: " + "; ".join(parts),
                                             kind="other", status_code=422)
            raise HextileClientError("Invalid Shader creation", kind="other", status_code=422)
        # New, Paste and Fork are all recorded in scope "creation" under the original request_id.
        unknown = ("Shader creation outcome unknown; call shader_get_operation with this request_id and "
                   'scope "creation" (no shader). Do not create again.')
        try:
            result = self._shader_request("POST", "/api/shaders/agent-operations/create", dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(unknown, kind="shader_operation_outcome_unknown",
                    receipt={"request_id": args["request_id"], "scope": "creation"}) from exc
            raise
        if (not _valid_shader_creation_status(result, args, complete=True)
                or result.get("operation") != ("shader_fork_asset" if action == "fork" else "shader_create_asset")):
            raise HextileClientError(unknown, kind="shader_operation_outcome_unknown",
                receipt={"request_id": args["request_id"], "scope": "creation"})
        if (action == "new" and "title" in args
                and result["receipt"].get("title") != args["title"].strip()):
            return {**result, "warning": ("The APP saved the starter with a different title. "
                                           "Use the title and Shader identity in this saved receipt.")}
        return result

    def create_shader_asset(self, args: Mapping[str, Any]) -> dict:
        return self._create_shader_asset(args, "paste" if isinstance(args, Mapping)
                                         and args.get("action") == "paste" else "new")

    def fork_shader_asset(self, args: Mapping[str, Any]) -> dict:
        return self._create_shader_asset(args, "fork")

    def duplicate_shader_asset(self, args: Mapping[str, Any]) -> dict:
        """Saved-ref Library Duplicate. A lost reply is recovered by the original request, not a second POST."""
        if not isinstance(args, Mapping):
            raise HextileClientError("Invalid Shader duplicate: arguments must be an object", kind="other", status_code=422)
        required = {"request_id", "project_context_witness", "shader", "base"}
        _closed_argument_error("Invalid Shader duplicate", args, required, {"destination_origin", "title", "folder_id"})
        shader, base = args.get("shader"), args.get("base")
        origin = shader.get("origin") if type(shader) is dict else None
        destination = args.get("destination_origin")
        try:
            valid_id = (type(args.get("request_id")) is str
                        and str(uuid.UUID(args["request_id"])) == args["request_id"]
                        and uuid.UUID(args["request_id"]).version == 4)
        except (ValueError, AttributeError, TypeError):
            valid_id = False
        valid = (valid_id and type(args.get("project_context_witness")) is str and bool(args["project_context_witness"])
                 and type(shader) is dict and set(shader) == {"origin", "shaderId"}
                 and type(origin) is str and origin in {"builtin", "user", "project"}
                 and type(shader.get("shaderId")) is str and bool(shader["shaderId"])
                 and type(base) is dict and set(base) == {"kind", "working_revision", "document_hash", "source_hash"}
                 and base.get("kind") == "saved" and type(base.get("working_revision")) is int
                 and base["working_revision"] >= 1
                 and type(base.get("document_hash")) is str and _WORKSPACE_DIGEST.fullmatch(base["document_hash"]) is not None
                 and type(base.get("source_hash")) is str and _WORKSPACE_DIGEST.fullmatch(base["source_hash"]) is not None)
        if "destination_origin" in args:
            valid = valid and type(destination) is str and destination in {"user", "project"}
        title_ok = "title" not in args or (type(args["title"]) is str and bool(args["title"].strip())
                                          and len(args["title"]) <= 256)
        folder_ok = "folder_id" not in args or args["folder_id"] is None or (
            type(args["folder_id"]) is str and bool(args["folder_id"]) and len(args["folder_id"]) <= 128)
        valid = valid and title_ok and folder_ok
        if not valid:
            problems = []
            if not valid_id:
                problems.append("request_id")
            if type(args.get("project_context_witness")) is not str or not args.get("project_context_witness"):
                problems.append("project_context_witness")
            if not (type(shader) is dict and set(shader) == {"origin", "shaderId"}
                    and type(origin) is str and origin in {"builtin", "user", "project"}
                    and type(shader.get("shaderId")) is str and bool(shader.get("shaderId"))):
                problems.append("shader")
            if not (type(base) is dict and set(base) == {"kind", "working_revision", "document_hash", "source_hash"}
                    and base.get("kind") == "saved" and type(base.get("working_revision")) is int
                    and base.get("working_revision", 0) >= 1
                    and type(base.get("document_hash")) is str
                    and _WORKSPACE_DIGEST.fullmatch(base.get("document_hash") or "") is not None
                    and type(base.get("source_hash")) is str
                    and _WORKSPACE_DIGEST.fullmatch(base.get("source_hash") or "") is not None):
                problems.append("base")
            if "destination_origin" in args and (type(destination) is not str or destination not in {"user", "project"}):
                problems.append("destination_origin")
            if not title_ok:
                problems.append("title")
            if not folder_ok:
                problems.append("folder_id")
            named = ", ".join(problems) if problems else "arguments"
            raise HextileClientError(f"Invalid Shader duplicate: invalid {named}", kind="other", status_code=422)
        try:
            result = self._shader_request("POST", "/api/shaders/agent-operations/duplicate", dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    "Shader duplicate outcome unknown; read shader_get_operation by original request ID.",
                    kind="shader_operation_outcome_unknown",
                    receipt={"request_id": args["request_id"], "scope": "creation"}) from exc
            raise
        if not _valid_shader_creation_status(result, args, complete=False):
            raise HextileClientError(
                "Shader duplicate acknowledgement unknown; read shader_get_operation.",
                kind="shader_operation_outcome_unknown",
                receipt={"request_id": args["request_id"], "scope": "creation"})
        return result

    def import_shader_bundle(self, args: Mapping[str, Any]) -> dict:
        required = {"request_id", "project_context_witness", "input_path", "collision_intent"}
        if (not isinstance(args, Mapping) or required - args.keys() or set(args) - required - {"bundle_sha256"}
                or args["collision_intent"] != "fork" or type(args["input_path"]) is not str
                or not _absolute_task_path(args["input_path"]) or Path(args["input_path"]).suffix.lower() != ".hexshader"
                or type(args["project_context_witness"]) is not str or not args["project_context_witness"]
                or "bundle_sha256" in args and (type(args["bundle_sha256"]) is not str
                    or _WORKSPACE_DIGEST.fullmatch(args["bundle_sha256"]) is None)):
            raise HextileClientError("Expected closed Shader Bundle task input", kind="other", status_code=422)
        try:
            valid_id = str(uuid.UUID(args["request_id"])) == args["request_id"] and uuid.UUID(args["request_id"]).version == 4
        except (ValueError, TypeError, AttributeError):
            valid_id = False
        if not valid_id:
            raise HextileClientError("Expected canonical request_id", kind="other", status_code=422)
        unknown = {"request_id": args["request_id"], "next_action": _transfer_status_action(args)}
        try:
            result = self._transfer_request("POST", "import-bundle", args)
        except HextileClientError as exc:
            if _transfer_uncertain(exc):
                raise HextileClientError("Shader import outcome unknown; read it with next_action.",
                    kind="shader_operation_outcome_unknown", receipt=unknown) from exc
            raise
        if (not _valid_shader_creation_status(result, args, complete=False)
                or result["operation"] != "shader_import_bundle"
                or result["state"] == "saved" and "bundle_sha256" in args
                    and result["receipt"]["bundle_sha256"] != args["bundle_sha256"]):
            raise HextileClientError("Shader import acknowledgement unknown; read it with next_action.",
                kind="shader_operation_outcome_unknown", receipt=unknown)
        return _with_follow_up(args, result)

    def get_shader_operation(self, args: Mapping[str, Any]) -> Any:
        if (not isinstance(args, Mapping) or not {"request_id", "project_context_witness"} <= set(args)
                or set(args) - {"request_id", "project_context_witness", "shader", "scope", "cancel"}
                or type(args.get("cancel", False)) is not bool):
            raise HextileClientError("Expected closed Shader operation lookup", status_code=422, kind="other")
        scope = args.get("scope", "asset")
        cancel = args.get("cancel", False)
        if cancel and scope not in {"output", "creation"}:
            raise HextileClientError(
                "Only an export or an import can be cancelled.", status_code=422, kind="other", code="invalid_arguments",
                next_step='Send scope "output" and shader for an export, or scope "creation" for an import.')
        allowed_scopes = ("asset", "creation", "library", "project", "output")
        if scope not in allowed_scopes:
            raise HextileClientError(
                f"Invalid Shader operation scope: field scope must be one of {', '.join(allowed_scopes)}"
                ' (shader_open_asset replies are read with scope "asset").', status_code=422, kind="other")
        if ("shader" in args) != (scope in {"asset", "output"}):
            raise HextileClientError(
                f"Invalid Shader operation scope: scope \"{scope}\" "
                + ("requires the shader field (for shader_open_asset, the mounted Shader you sent, or the target when none was mounted)."
                   if scope in {"asset", "output"} else "must not include the shader field."),
                status_code=422, kind="other")
        if scope in {"asset", "output"}:
            _native_shader_args("status", {key: args[key] for key in
                ("shader", "project_context_witness", "request_id")})
        else:
            try:
                valid = type(args["request_id"]) is str and str(uuid.UUID(args["request_id"])) == args["request_id"] and uuid.UUID(args["request_id"]).version == 4
            except (ValueError, AttributeError):
                valid = False
            if not valid or type(args["project_context_witness"]) is not str or not args["project_context_witness"]:
                raise HextileClientError("Invalid Shader operation scope", status_code=422, kind="other")
        path = f"operations/{args['request_id']}"
        params = {**({"origin": args["shader"]["origin"], "shader_id": args["shader"]["shaderId"]}
                     if "shader" in args else {}), "scope": scope,
                  "project_context_witness": args["project_context_witness"]}
        if cancel:
            result = self._transfer_request("POST", path + "/cancel",
                                            {"project_context_witness": args["project_context_witness"]})
        elif scope in {"output", "creation"}:
            result = self._transfer_request("GET", path, params=params)
        else:
            result = self._shader_request("GET", "/api/shaders/agent-operations/" + path, params=params)
        if scope == "creation" and not _valid_shader_creation_status(result, args, complete=False):
            raise HextileClientError("Invalid Shader creation status", kind="other")
        if scope == "output":
            return _checked_export_status(args, result)
        if (scope != "creation" and type(result) is dict
                and result.get("operation") == "shader_duplicate_asset"):
            if not _valid_shader_duplicate_status(result, args):
                raise HextileClientError("Invalid Shader duplicate status", kind="other")
        return result

    def get_shader_credits(self, args: Mapping[str, Any]) -> dict:
        if not isinstance(args, Mapping) or set(args) - {
                "shader", "project_context_witness", "section", "cursor", "limit",
                "text_ref", "offset_utf8"}:
            raise HextileClientError("Expected closed Shader credits page", status_code=422, kind="other")
        _native_read_args({key: args[key] for key in ("shader", "project_context_witness", "lease_id") if key in args},
                          {"shader", "project_context_witness"})
        if (args.get("section", "sources") not in {"sources", "contributors", "current_roles", "history",
                                                          "retained_credits", "notices", "text"}
                or ("text_ref" in args and (args.get("section") != "text" or type(args["text_ref"]) is not str
                     or re.fullmatch(r"ct1:sha256:[0-9a-f]{64}:(top|notices|retained_credits):[0-9]+:[a-z_]+", args["text_ref"]) is None))
                or (args.get("section") == "text" and "text_ref" not in args)
                or ("offset_utf8" in args and ("text_ref" not in args or type(args["offset_utf8"]) is not int
                     or args["offset_utf8"] < 0))
                or ("cursor" in args and (type(args["cursor"]) is not int or args["cursor"] < 0))
                or ("limit" in args and (type(args["limit"]) is not int or not 1 <= args["limit"] <= 32))):
            raise HextileClientError("Invalid Shader credits page", status_code=422, kind="other")
        params = {"origin": args["shader"]["origin"], "shader_id": args["shader"]["shaderId"],
                  "project_context_witness": args["project_context_witness"]}
        params.update({key: args[key] for key in ("section", "cursor", "limit", "text_ref", "offset_utf8") if key in args})
        result = self._shader_request("GET", "/api/shaders/agent-operations/credits", params=params)
        allowed = {"schema", "target", "provenance_hash", "author", "attribution", "license",
                   "automatic_credit", "section", "cursor", "total", "next_cursor",
                   "protected_distribution_present", "has_opaque_fields", "truncated_fields",
                   "oversized_row", "sources", "contributors", "current_roles", "history",
                   "retained_credits", "notices", "base", "working_digest", "text_fields",
                   "text_ref", "offset_utf8", "text", "total_bytes", "next_offset_utf8",
                   "original_source_hash", "distribution", "original",
                   "attribution_schema", "host_profile"}
        distribution = result.get("distribution") if type(result) is dict else None
        valid_distribution = distribution is None or _valid_credit_distribution(distribution)
        original = result.get("original") if type(result) is dict else None
        valid_original = (type(result) is not dict or "original" not in result or type(original) is str
                          and re.fullmatch(r"originals/[0-9a-f]{64}\.glsl", original) is not None)
        host_profile = result.get("host_profile") if type(result) is dict else None
        valid_host = type(result) is not dict or "host_profile" not in result or _valid_host_profile(host_profile)
        schema_ok = (type(result) is not dict or "attribution_schema" not in result
                     or result.get("attribution_schema") in {1, 2})
        if (type(result) is not dict or set(result) - allowed or result.get("schema") != 1
                or not valid_original or not valid_host or not schema_ok
                or result.get("target") != args["shader"]
                or result.get("section") != args.get("section", "sources")
                or (result["section"] == "text" and (result.get("text_ref") != args.get("text_ref")
                    or result.get("offset_utf8") != args.get("offset_utf8", 0)
                    or type(result.get("text")) is not str or type(result.get("total_bytes")) is not int
                    or (result.get("next_offset_utf8") is not None and type(result.get("next_offset_utf8")) is not int)))
                or (result["section"] != "text" and (type(result.get(result["section"])) is not list
                    or len(result[result["section"]]) > 32))
                or not valid_distribution
                or ("original_source_hash" in result and (type(result["original_source_hash"]) is not str
                    or _WORKSPACE_DIGEST.fullmatch(result["original_source_hash"]) is None))
                or (result.get("section") == "text" and ("distribution" in result or "original_source_hash" in result))
                or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 60 * 1024
                or "source" in result or "mutation" in result or "ticket_id" in result):
            raise HextileClientError("Malformed Shader credits result", kind="other")
        return result

    def propose_shader_credits(self, args: Mapping[str, Any]) -> dict:
        required = {"shader", "project_context_witness", "request_id", "base",
                    "working_digest", "expected_provenance_hash", "changes"}
        if not isinstance(args, Mapping) or not required <= set(args) <= required | {"apply"} \
                or type(args.get("apply", False)) is not bool:
            raise HextileClientError("Expected closed Shader credits proposal", status_code=422, kind="other")
        _native_shader_args("status", {key: args[key] for key in ("shader", "project_context_witness", "request_id")})
        base = args["base"]
        if (type(base) is not dict or set(base) != {"kind", "working_revision", "document_hash", "source_hash"}
                or base["kind"] != "saved" or type(base["working_revision"]) is not int
                or base["working_revision"] < 1 or any(type(base[key]) is not str or
                    _WORKSPACE_DIGEST.fullmatch(base[key]) is None for key in ("document_hash", "source_hash"))
                or any(args[key] is not None and (type(args[key]) is not str or
                    _WORKSPACE_DIGEST.fullmatch(args[key]) is None)
                       for key in ("working_digest", "expected_provenance_hash"))
                or not _credit_changes(args["changes"])
                or len(json.dumps(dict(args), ensure_ascii=False).encode("utf-8")) > 60 * 1024):
            raise HextileClientError("Invalid Shader credits proposal", status_code=422, kind="other")
        request_id = args["request_id"]
        try:
            result = self._shader_request("POST", "/api/shaders/agent-operations/credits/proposals", dict(args))
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError("Credits proposal outcome unknown; read shader_get_operation by request_id.",
                                         kind="shader_operation_outcome_unknown", receipt={"request_id": request_id}) from exc
            raise
        if (type(result) is not dict or set(result) - {"schema", "proposal_id", "request_id", "state",
                "shader", "project_context_witness", "expected_provenance_hash", "mutation_hash",
                "message", "applied", "commit", "revision"}
                or ("applied" in result and type(result["applied"]) is not bool)
                or ("revision" in result and type(result["revision"]) is not int)
                or ("message" in result and (type(result["message"]) is not str
                                             or not 1 <= len(result["message"]) <= 256))
                or result.get("request_id") != request_id
                or result.get("state") not in {"pending", "applied", "saved", "refused", "expired", "unknown", "proposed"}
                or "ticket_id" in result or "mutation" in result or "provenance" in result
                or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 32768):
            raise HextileClientError("Credits proposal acknowledgement unknown; read shader_get_operation.",
                                     kind="shader_operation_outcome_unknown", receipt={"request_id": request_id})
        return result

    def research_shader_sources(self, args: Mapping[str, Any]) -> dict:
        _native_read_args(args, {"shader", "project_context_witness", "source_url"}, {"links"})
        links = args.get("links", [])
        if (type(args["source_url"]) is not str or not 1 <= len(args["source_url"].encode("utf-8")) <= 2048
                or type(links) is not list or len(links) > 4
                or any(type(link) is not str or len(link.encode("utf-8")) > 2048 for link in links)):
            raise HextileClientError("Invalid source research URLs", status_code=422, kind="other")
        result = self._shader_request("POST", "/api/shaders/agent-operations/research-sources", dict(args))
        if (type(result) is not dict or set(result) - {"schema", "pages", "omitted_links", "omitted_bytes", "limits"}
                or result.get("schema") != 1 or type(result.get("pages")) is not list
                or len(result["pages"]) > 5 or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 60 * 1024
                or "source" in result or "ticket_id" in result):
            raise HextileClientError("Malformed source research result", kind="other")
        return result

    def _shader_workspace_request(self, method: str, path: str, body: Optional[Mapping[str, Any]] = None,
                                  *, params: Optional[Mapping[str, Any]] = None) -> Any:
        """Proxy once. An uncertain reply never becomes a receipt or automatic retry."""
        unknown = workspace_unknown_receipt()
        if body is not None and path.endswith(("/register", "/agent/edits")):
            unknown.update(request_id=body["request_id"], next_action="get_shader_update",
                           recovery="Read get_shader_update with the same shader_id and original request_id.")
        message = "Shader workspace outcome unknown. " + unknown["recovery"]
        try:
            return self.request_json(method, path, body, params=params,
                                     timeout=15.0 if path.endswith("/open") else None,
                                     headers={"X-Hextile-Agent": "mcp"})
        except http.client.HTTPException as exc:
            raise HextileClientError(
                message,
                kind="workspace_outcome_unknown",
                receipt=unknown,
            ) from exc
        except HextileClientError as exc:
            if (exc.kind in {"app_down", "workspace_outcome_unknown"} or exc.status_code is None
                    or exc.status_code >= 500 and method == "POST"):
                raise HextileClientError(
                    message,
                    kind="workspace_outcome_unknown", status_code=exc.status_code,
                    receipt=unknown,
                ) from exc
            if exc.kind == "other" and exc.status_code is not None and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    message,
                    kind="workspace_outcome_unknown", status_code=exc.status_code,
                    receipt=unknown,
                ) from exc
            try:
                detail = json.loads(exc.body or "{}").get("detail")
            except (ValueError, AttributeError):
                detail = None
            projected = workspace_refusal(detail)
            if projected and projected["code"] == "unsupported_version":
                raise _shader_format_refusal() from exc
            if exc.status_code == 404 and detail == "Not Found":
                raise HextileClientError("Upgrade 360 Hextile to a version with Shader workspaces, then retry.",
                                         kind="upgrade", status_code=404) from exc
            if projected is not None:
                raise HextileClientError(
                    projected.get("message") or projected["code"],
                    status_code=exc.status_code, kind="http", receipt=projected,
                ) from exc
            if isinstance(detail, dict) and type(detail.get("code")) is str and _REFUSAL_CODE.fullmatch(detail["code"]):
                raise HextileClientError(detail["code"], status_code=exc.status_code, kind="http",
                                         receipt={"code": detail["code"]}) from exc
            raise


    def open_shader_workspace(self, body: Mapping[str, Any]) -> Any:
        """POST /api/shaders/{id}/workspace. Body is only request_id. Nothing human-side refuses it."""
        validate_shader_workspace("open", body)
        shader_id = urllib.parse.quote(body["shader_id"], safe="")
        result = self._shader_workspace_request(
            "POST", f"/api/shaders/{shader_id}/workspace", {"request_id": body["request_id"]})
        return _open_result(result)

    def register_shader_update(self, args: Mapping[str, Any]) -> Any:
        """POST /api/shaders/{id}/register. Saved merge, prepare failure, or a typed refusal."""
        validate_shader_workspace("register", args)
        shader_id = urllib.parse.quote(args["shader_id"], safe="")
        body = {key: args[key] for key in ("schema", "request_id", "digest", "lease")}
        if "seen" in args:
            body["seen"] = args["seen"]
        result = self._shader_workspace_request("POST", f"/api/shaders/{shader_id}/register", body)
        return _saved_result(result)

    def get_shader_update(self, args: Mapping[str, Any]) -> Any:
        """GET the recorded save. Only compile may still change."""
        validate_shader_workspace("get", args)
        shader_id = urllib.parse.quote(args["shader_id"], safe="")
        request_id = urllib.parse.quote(args["request_id"], safe="")
        result = self._shader_workspace_request(
            "GET", f"/api/shaders/{shader_id}/updates/{request_id}", params={"include_edit_counts": 1})
        return _saved_result(result)

    def shader_edit(self, args: Mapping[str, Any]) -> Any:
        """POST /api/shaders/{id}/agent/edits. One batch, the same seen rule as register."""
        validate_shader_workspace("edit", args)
        shader_id = urllib.parse.quote(args["shader_id"], safe="")
        body = {key: args[key] for key in ("schema", "request_id", "edits")}
        for key in ("origin", "lease", "seen", "expected_working_digest"):
            if key in args:
                body[key] = args[key]
        result = _edit_result(self._shader_workspace_request(
            "POST", f"/api/shaders/{shader_id}/agent/edits", body, params={"include_edit_counts": 1}))
        if "edit_counts" in result and sum(result["edit_counts"].values()) != len(body["edits"]):
            _malformed("Shader edit counts do not match the submitted batch")
        return result

    @staticmethod
    def _recovery_result(data: Any, allowed: set[str], required: set[str]) -> dict:
        try:
            size = len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
            raise HextileClientError("Malformed Shader recovery receipt", kind="other") from exc
        if type(data) is not dict or size > 32768 or required - set(data) or set(data) - allowed:
            raise HextileClientError("Malformed or unbounded Shader recovery receipt", kind="other")
        return data

    @staticmethod
    def _project_recovery(data: Any, allowed: set[str], required: set[str]) -> dict:
        """Keep the closed keys. Unknown keys are dropped and are not named."""
        if type(data) is not dict:
            raise HextileClientError("Malformed or unbounded Shader recovery receipt", kind="other")
        return Client._recovery_result({key: data[key] for key in allowed if key in data}, allowed, required)

    def get_live_context(
        self,
        *,
        include_nav: bool = False,
        include_active_tool: bool = False,
        view: str = "full",
    ) -> Any:
        """GET /api/agent/live-context. Optional source-free Shader or focus view; no local merge."""
        if type(view) is not str or view not in {"full", "shader", "focus"}:
            raise HextileClientError("view must be full, shader or focus", kind="other", status_code=422)
        try:
            result = self.get_json(
                "/api/agent/live-context",
                params={
                    "include_nav": 1 if include_nav else 0,
                    "include_active_tool": 1 if include_active_tool else 0,
                    **({"view": "shader", "include_shader_preview": 1} if view == "shader" else {}),
                    **({"view": "focus"} if view == "focus" else {}),
                },
                **({"headers": _SHADER_INPUTS_HEADERS} if view == "shader" else {}),
            )
        except HextileClientError as exc:
            if view == "focus" and exc.kind == "http" and exc.status_code == 422:
                raise HextileClientError(
                    "Update 360 Hextile to use the focus view.", kind="unsupported", status_code=422,
                    next_step="Update 360 Hextile, then orient with get_live_context(view=\"focus\").",
                ) from exc
            raise
        if view == "focus" and isinstance(result, dict) and isinstance(result.get("agent_preferences"), dict):
            result["agent_preferences"] = _project_agent_preferences(result["agent_preferences"])
        if view == "shader" and not _valid_shader_connection(result):
            if isinstance(result, dict) and result.get("view") == "shader" and not _current_shader_schema(result):
                raise _shader_format_refusal(reply=True)
            raise HextileClientError("Compact Shader discovery is unavailable or invalid. Update 360 Hextile; no compact result was verified.",
                                     kind="unsupported", status_code=503)
        if view == "shader" and (result["connected"] is not True or result["shader"] is None) and "next" not in result:
            result["next"] = ("No Shader is open in the Workshop. Ask the user to open it, then read once. Do not poll. "
                              "shader_list_assets and shader_edit by shader_id work without it.")
        return result

    def save_workflow(
        self,
        origin: str,
        workflow_id: str,
        document: Mapping[str, Any],
    ) -> Any:
        """POST /api/workflows/{origin} — create-only on user|project."""
        origin_s = str(origin or "")
        if origin_s == "builtin":
            raise HextileClientError(
                "Built-in workflows are immutable. Save to origin=user or origin=project.",
                status_code=403,
                kind="http",
            )
        if origin_s not in ("user", "project"):
            raise HextileClientError(
                "origin must be 'user' or 'project'",
                status_code=None,
                kind="other",
            )
        if not workflow_id:
            raise HextileClientError(
                "id is required", status_code=None, kind="other"
            )
        if not isinstance(document, Mapping):
            raise HextileClientError(
                "document must be a JSON object", status_code=None, kind="other"
            )
        o = urllib.parse.quote(origin_s, safe="")
        return self.post_json(
            f"/api/workflows/{o}",
            {"id": str(workflow_id), "document": dict(document)},
        )

    def delete_workflow(self, origin: str, workflow_id: str) -> Any:
        """DELETE /api/workflows/{origin}/{id} — user|project only."""
        origin_s = str(origin or "")
        if origin_s == "builtin":
            raise HextileClientError(
                "Built-in workflows are immutable. Delete only origin=user or origin=project.",
                status_code=403,
                kind="http",
            )
        if origin_s not in ("user", "project"):
            raise HextileClientError(
                "origin must be 'user' or 'project'",
                status_code=None,
                kind="other",
            )
        if not workflow_id:
            raise HextileClientError(
                "id is required", status_code=None, kind="other"
            )
        o = urllib.parse.quote(origin_s, safe="")
        wid = urllib.parse.quote(str(workflow_id), safe="")
        return self.delete_json(f"/api/workflows/{o}/{wid}")

    def run_workflow(
        self,
        *,
        workflow_id: Optional[str] = None,
        origin: str = "builtin",
        document: Optional[dict[str, Any]] = None,
        overrides: Optional[dict[str, Any]] = None,
        output: Optional[dict[str, Any]] = None,
        dry_run: bool = False,
    ) -> Any:
        """POST /api/workflows/run (merge + validate [+ queue])."""
        body: dict[str, Any] = {"origin": origin, "dry_run": dry_run}
        if workflow_id is not None:
            body["workflow_id"] = workflow_id
        if document is not None:
            body["document"] = document
        if overrides is not None:
            body["overrides"] = overrides
        if output is not None:
            body["output"] = output
        return self.post_json(
            "/api/workflows/run",
            body,
            headers=None if self.internal_mode else {"X-Hextile-Agent": "mcp"},
        )

    def dry_run_workflow(self, **kwargs: Any) -> Any:
        """POST /api/workflows/run with dry_run=true."""
        kwargs["dry_run"] = True
        return self.run_workflow(**kwargs)

    # ── renders ─────────────────────────────────────────────────────────

    def get_gpu_diagnostics(self) -> Any:
        """GET /api/processors/vram-status; the app owns GPU measurements."""
        return self.get_json("/api/processors/vram-status")

    def get_status(self, run_id: str, *, timeout: Optional[float] = None) -> Any:
        """GET /api/renders/{run_id}."""
        rid = urllib.parse.quote(run_id, safe="")
        return self.get_json(f"/api/renders/{rid}", timeout=timeout)

    def get_render_config(self, render_id: str) -> Any:
        """GET /api/renders/{render_id}/config — parsed canonical JSON."""
        rid = urllib.parse.quote(render_id, safe="")
        return self.get_json(f"/api/renders/{rid}/config")

    def get_logs(self, run_id: str) -> Any:
        """GET /api/renders/{run_id}/logs."""
        rid = urllib.parse.quote(run_id, safe="")
        return self.get_json(f"/api/renders/{rid}/logs")

    def cancel_run(self, run_id: str) -> Any:
        """POST /api/renders/{run_id}/stop → cancelled."""
        rid = urllib.parse.quote(run_id, safe="")
        return self.post_json(f"/api/renders/{rid}/stop")

    def look_at_render(self, render_id: str, body: Mapping[str, Any]) -> Any:
        """POST /api/renders/{render_id}/look → JPEG views as base64 plus the version list."""
        rid = urllib.parse.quote(render_id, safe="")
        return self.request_json("POST", f"/api/renders/{rid}/look", body,
                                 timeout=LONG_OPERATION_TIMEOUT_S, max_bytes=48 * 1024 * 1024,
                                 too_large_code="look_too_large")

    def get_effects_catalog(self) -> Any:
        """GET /api/effects/catalog — every effect's listing and form schema."""
        try:
            return self.get_json("/api/effects/catalog")
        except HextileClientError as exc:
            raise _effects_refusal(exc, action="catalog") from exc

    def get_render_effects(self, render_id: str) -> Any:
        """GET /api/renders/{id}/effects — the saved block, counter and boot value."""
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.get_json(f"/api/renders/{rid}/effects")
        except HextileClientError as exc:
            raise _effects_refusal(exc, action="read") from exc

    def edit_render_effects(self, render_id: str, ops: list[Any]) -> Any:
        """POST /api/renders/{id}/effects — one operation list, landing whole or not at all."""
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.post_json(f"/api/renders/{rid}/effects", {"ops": ops})
        except HextileClientError as exc:
            raise _effects_refusal(exc, action="edit") from exc

    def get_effects_graph(self, render_id: str) -> Any:
        """GET /api/renders/{id}/graph — bounded read, used to count a node's recorded effects."""
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.get_json(
                f"/api/renders/{rid}/graph", max_bytes=_EFFECTS_GRAPH_MAX_BYTES,
                too_large_code="effects_graph_too_large")
        except HextileClientError as exc:
            raise _effects_refusal(exc, action="read") from exc

    def load_render_effects(self, render_id: str, body: Mapping[str, Any]) -> Any:
        """POST /api/renders/{id}/effects/load — put a baked node's effects back in the stack."""
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.post_json(f"/api/renders/{rid}/effects/load", body)
        except HextileClientError as exc:
            raise _effects_refusal(exc, action="load") from exc

    def commit_render_effects(self, render_id: str, body: Mapping[str, Any]) -> Any:
        """POST /api/renders/{id}/effects/commit — bake the effects that are on into a new node."""
        rid = urllib.parse.quote(render_id, safe="")
        try:
            return self.post_json(
                f"/api/renders/{rid}/effects/commit", body, timeout=LONG_OPERATION_TIMEOUT_S)
        except HextileClientError as exc:
            raise _effects_refusal(exc, action="commit") from exc

    def try_edit(self, body: Mapping[str, Any]) -> Any:
        """POST /api/agent-edits → edit state; waits up to body.wait_s on the app side."""
        return self.post_json("/api/agent-edits", body, timeout=LONG_OPERATION_TIMEOUT_S)

    def finish_edit(self, edit_id: str, body: Mapping[str, Any]) -> Any:
        """POST /api/agent-edits/{edit_id}/finish → keep, discard or cancel."""
        eid = urllib.parse.quote(edit_id, safe="")
        return self.post_json(f"/api/agent-edits/{eid}/finish", body, timeout=LONG_OPERATION_TIMEOUT_S)

    def preview_template_masks(self, body: Mapping[str, Any]) -> Any:
        """POST /api/templates/mask-sheet → base64 PNG sheet of tile masks plus per-tile stats."""
        return self.request_json("POST", "/api/templates/mask-sheet", body,
                                 timeout=LONG_OPERATION_TIMEOUT_S, max_bytes=16 * 1024 * 1024,
                                 too_large_code="mask_sheet_too_large")

    def set_render_version(self, render_id: str, node_id: str, expected_current: str) -> Any:
        """PATCH /api/renders/{render_id}/head with the expected-head check."""
        rid = urllib.parse.quote(render_id, safe="")
        return self.request_json("PATCH", f"/api/renders/{rid}/head",
                                 {"node_id": node_id, "expected_head_id": expected_current})

    def retry_run(self, run_id: str, *, vram_recovery: bool = False) -> Any:
        """POST retry; request render-scoped idle-holder recovery only when true."""
        rid = urllib.parse.quote(run_id, safe="")
        return self.post_json(
            f"/api/renders/{rid}/retry",
            {"vram_recovery": True} if vram_recovery else None,
        )

    def list_runs(self, lifecycle_status: str = "active") -> Any:
        """GET /api/renders/?lifecycle_status= (default active)."""
        status = lifecycle_status or "active"
        return self.get_json(
            "/api/renders/",
            params={"lifecycle_status": status},
        )

    def queue_render_pass(self, render_id: str, scope: str, config: Mapping[str, Any],
                          active_pass_index: int = 0) -> Any:
        """POST /api/renders/{id}/queued-passes — store a config snapshot."""
        rid = urllib.parse.quote(render_id, safe="")
        return self.post_json(
            f"/api/renders/{rid}/queued-passes",
            {"scope": scope, "config": config, "active_pass_index": active_pass_index},
        )

    def list_queued_passes(self, render_id: str) -> Any:
        """GET /api/renders/{id}/queued-passes — summaries in queue order."""
        rid = urllib.parse.quote(render_id, safe="")
        return self.get_json(f"/api/renders/{rid}/queued-passes")

    def remove_queued_pass(self, render_id: str, queued_pass_id: str) -> Any:
        """DELETE /api/renders/{id}/queued-passes/{qid} → 204."""
        rid = urllib.parse.quote(render_id, safe="")
        qid = urllib.parse.quote(queued_pass_id, safe="")
        return self.delete_json(f"/api/renders/{rid}/queued-passes/{qid}")

    def search_library_prompts(self, body: Mapping[str, Any]) -> Any:
        """POST a bounded render/sequence prompt search page."""
        return self.post_json("/api/renders/library-prompts/search", body)

    # ── sequences ───────────────────────────────────────────────────────

    def extract_sequence_video(self, video_path: str) -> Any:
        """POST /api/sequences/extract-video {video_path}."""
        return self.post_json(
            "/api/sequences/extract-video",
            {"video_path": video_path},
            timeout=LONG_OPERATION_TIMEOUT_S,
        )

    def create_video_sequence(self, path: str, name: Optional[str] = None,
                              source_format: Optional[str] = None) -> Any:
        """POST /api/sequences/create-video: a play-only Sequence over a video file."""
        if type(path) is not str or not path.strip():
            raise HextileClientError("path is required", kind="other", status_code=422)
        if source_format not in (None, *_VIDEO_SOURCE_FORMATS):
            raise HextileClientError("source_format must be one of: " + ", ".join(_VIDEO_SOURCE_FORMATS),
                                     kind="other", status_code=422)
        return self.post_json("/api/sequences/create-video",
                              {"path": path, "name": name, "source_format": source_format},
                              timeout=LONG_OPERATION_TIMEOUT_S)

    def make_sequence_working_copy(self, sequence_id: str, start_frame: Optional[int] = None,
                                   end_frame: Optional[int] = None, name: Optional[str] = None) -> Any:
        """Start a working copy; with no range, the whole video unless the estimate requires a range."""
        sid = self._sequence_metadata_id(sequence_id)
        if (start_frame is None) != (end_frame is None):
            raise HextileClientError("Pass both start_frame and end_frame, or neither", kind="other", status_code=422)
        if start_frame is None:
            estimate = self.get_json(f"/api/sequences/{sid}/working-copy/estimate")
            limit = estimate.get("max_frames") if isinstance(estimate, dict) else None
            if not isinstance(estimate, dict) or type(estimate.get("frame_count")) is not int:
                raise HextileClientError("Invalid working copy estimate", kind="other")
            if estimate.get("range_required"):
                raise HextileClientError(
                    f"This video has {estimate['frame_count']} frames. Pass start_frame and end_frame "
                    f"(end exclusive) for a range of at most {limit} frames.",
                    kind="other", status_code=422)
            start_frame, end_frame = 0, estimate["frame_count"]
        body: dict[str, Any] = {"start_frame": start_frame, "end_frame": end_frame}
        if name is not None:
            body["name"] = name
        return self.post_json(f"/api/sequences/{sid}/working-copy", body)

    @staticmethod
    def _working_copy_job_id(job_id: str) -> str:
        if type(job_id) is not str or re.fullmatch(r"wc_[0-9a-f]{32}", job_id) is None:
            raise HextileClientError("job_id must be a wc_ working copy job id", kind="other", status_code=422)
        return job_id

    def get_sequence_working_copy(self, job_id: str) -> Any:
        return self.get_json(f"/api/sequences/working-copy/{self._working_copy_job_id(job_id)}")

    def cancel_sequence_working_copy(self, job_id: str) -> Any:
        return self.post_json(f"/api/sequences/working-copy/{self._working_copy_job_id(job_id)}/cancel")

    def create_sequence(
        self,
        folder_path: str,
        config: Mapping[str, Any],
        name: Optional[str] = None,
    ) -> Any:
        """POST /api/sequences/create — folder_path + full config. No local merge."""
        if not isinstance(config, Mapping):
            raise HextileClientError(
                "config must be a JSON object",
                status_code=None,
                kind="other",
            )
        body: dict[str, Any] = {
            "folder_path": folder_path,
            "config": dict(config),
        }
        if name is not None:
            body["name"] = name
        return self.post_json("/api/sequences/create", body)

    def start_sequence(self, sequence_id: str) -> Any:
        """POST /api/sequences/{sequence_id}/start."""
        sid = urllib.parse.quote(sequence_id, safe="")
        return self.post_json(f"/api/sequences/{sid}/start")

    def get_sequence(self, sequence_id: str) -> Any:
        """GET /api/sequences/{sequence_id}."""
        sid = urllib.parse.quote(sequence_id, safe="")
        return self.get_json(f"/api/sequences/{sid}")

    @staticmethod
    def _upscale_request_id(value: str) -> str:
        try:
            valid = type(value) is str and str(uuid.UUID(value)) == value
        except (ValueError, AttributeError):
            valid = False
        if not valid:
            raise HextileClientError("request_id must be a canonical UUID", kind="other", status_code=422)
        return value

    def _require_sequence_upscale(self, *, require_scope: bool = False) -> None:
        try:
            capabilities = self.get_capabilities()
        except HextileClientError as exc:
            if exc.status_code == 404:
                raise HextileClientError("Sequence upscale is unavailable on this APP version", kind="other", status_code=501) from exc
            raise self._upscale_refusal(exc) from exc
        feature = capabilities.get("sequence_upscale") if isinstance(capabilities, dict) else None
        if (not isinstance(feature, dict) or not feature.get("version")
                or require_scope and feature.get("scope_witness_version") != 1):
            raise HextileClientError("Sequence upscale scope discovery is unavailable on this APP version", kind="other", status_code=501)

    @staticmethod
    def _upscale_refusal(exc: HextileClientError) -> HextileClientError:
        code = None
        try:
            detail = json.loads(exc.body or "{}").get("detail")
            if isinstance(detail, dict) and type(detail.get("code")) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,127}", detail["code"]):
                code = detail["code"]
        except (ValueError, AttributeError):
            pass
        return HextileClientError("Sequence upscale refused" + (f": {code}" if code else ""),
                                  status_code=exc.status_code, kind=exc.kind,
                                  receipt={"code": code} if code else None)

    def inspect_sequence_upscale(self, source_id: str) -> Any:
        sid = self._sequence_metadata_id(source_id)
        self._require_sequence_upscale(require_scope=True)
        try:
            data = self.get_json(f"/api/sequences/{sid}/upscale", max_bytes=_DISCOVERY_MAX_BYTES)
        except HextileClientError as exc:
            raise self._upscale_refusal(exc) from exc
        if (not isinstance(data, dict) or type(data.get("eligible")) is not bool
                or type(data.get("scope_witness")) is not str
                or re.fullmatch(r"[0-9a-f]{64}", data["scope_witness"]) is None):
            raise HextileClientError("Invalid sequence upscale inspection", kind="other")
        result = {key: data[key] for key in ("eligible", "name", "frame_count", "width", "height", "source_sequence_id", "model_available", "scope_witness") if key in data}
        rate = data.get("frame_rate")
        if isinstance(rate, dict) and type(rate.get("num")) is int and type(rate.get("den")) is int:
            result["frame_rate"] = {"num": rate["num"], "den": rate["den"]}
        for key, fields in (("scales", ("scale_factor", "width", "height", "eligible")),
                            ("reasons", ("code", "count", "frame_index"))):
            if isinstance(data.get(key), list):
                result[key] = [{field: item[field] for field in fields if field in item}
                               for item in data[key][:100] if isinstance(item, dict)]
        return result

    def upscale_sequence(self, source_id: str, request_id: str, project: Optional[str],
                         scale_factor: int, name: Optional[str] = None, *, scope_witness: Optional[str] = None) -> Any:
        sid = self._sequence_metadata_id(source_id)
        self._upscale_request_id(request_id)
        if (type(scale_factor) is not int or scale_factor not in (2, 4)
                or project is not None and (type(project) is not str or not project or len(project) > 4096)
                or name is not None and (type(name) is not str or not 1 <= len(name) <= 120)
                or scope_witness is not None and (project is not None or type(scope_witness) is not str
                                                   or re.fullmatch(r"[0-9a-f]{64}", scope_witness) is None)):
            raise HextileClientError("Invalid sequence upscale request", kind="other", status_code=422)
        self._require_sequence_upscale(require_scope=scope_witness is not None)
        body = {"request_id": request_id, "scale_factor": scale_factor}
        body["scope_witness" if scope_witness is not None else "project"] = scope_witness if scope_witness is not None else project
        if name is not None:
            body["name"] = name
        try:
            data = self.post_json(f"/api/sequences/{sid}/upscale", body, timeout=LONG_OPERATION_TIMEOUT_S)
        except HextileClientError as exc:
            if exc.status_code is None or not 400 <= exc.status_code < 500:
                raise HextileClientError("Sequence upscale outcome unknown; recover using the same request_id.",
                                         kind="sequence_upscale_outcome_unknown", receipt={"request_id": request_id}) from exc
            raise self._upscale_refusal(exc) from exc
        expected = "seq_" + uuid.UUID(request_id).hex
        if not isinstance(data, dict) or data.get("sequence_id") != expected:
            raise HextileClientError("Sequence upscale outcome unknown; recover using the same request_id.",
                                     kind="sequence_upscale_outcome_unknown", receipt={"request_id": request_id})
        result = {"sequence_id": expected, "request_id": request_id}
        for key in ("scale_factor", "frame_count", "width", "height", "revision", "frames_completed", "frames_failed", "frames_pending", "frames_queued", "total_frames", "latest_frame", "active_frame"):
            if type(data.get(key)) is int and data[key] >= 0:
                result[key] = data[key]
        for key in ("settled", "stopping"):
            if type(data.get(key)) is bool:
                result[key] = data[key]
        for key in ("name", "source_sequence_id", "phase", "state"):
            if type(data.get(key)) is str and len(data[key]) <= 128:
                result[key] = data[key]
        if type(data.get("run_id")) is str and re.fullmatch(r"[0-9a-f]{32}", data["run_id"]):
            result["run_id"] = data["run_id"]
        rate = data.get("frame_rate")
        if isinstance(rate, dict) and type(rate.get("num")) is int and type(rate.get("den")) is int:
            result["frame_rate"] = {"num": rate["num"], "den": rate["den"]}
        return result

    def get_sequence_upscale_request(self, request_id: str) -> Any:
        self._upscale_request_id(request_id)
        try:
            data = self.get_json(f"/api/sequences/upscale-requests/{request_id}", max_bytes=_DISCOVERY_MAX_BYTES)
        except HextileClientError as exc:
            try:
                detail = json.loads(exc.body or "{}").get("detail")
            except (ValueError, AttributeError):
                detail = None
            if exc.status_code == 404 and isinstance(detail, dict) and detail.get("code") == "unknown_request" and detail.get("state") == "unknown":
                return {"request_id": request_id, "state": "unknown"}
            raise self._upscale_refusal(exc) from exc
        if (not isinstance(data, dict) or data.get("request_id") != request_id
                or data.get("state") not in {"unknown", "reserved", "interrupted", "accepted", "removed"}):
            raise HextileClientError("Invalid sequence upscale receipt", kind="other")
        result = {"request_id": request_id, "state": data["state"]}
        expected = "seq_" + uuid.UUID(request_id).hex
        if data["state"] in {"reserved", "interrupted", "accepted"} and data.get("sequence_id") != expected:
            raise HextileClientError("Invalid sequence upscale receipt identity", kind="other")
        if data.get("sequence_id") == expected:
            result["sequence_id"] = expected
        witness = data.get("scope_witness")
        if type(witness) is str and re.fullmatch(r"[0-9a-f]{64}", witness):
            result["scope_witness"] = witness
            if type(data.get("source_id")) is str and 1 <= len(data["source_id"]) <= 128:
                result["source_id"] = data["source_id"]
            name = data.get("requested_name")
            if name is None or type(name) is str and 1 <= len(name) <= 120:
                result["requested_name"] = name
        for key in ("scale_factor", "revision", "frames_completed", "frames_failed", "frames_pending", "frames_queued", "total_frames", "latest_frame", "active_frame"):
            if type(data.get(key)) is int and data[key] >= 0:
                result[key] = data[key]
        for key in ("settled", "stopping"):
            if type(data.get(key)) is bool:
                result[key] = data[key]
        if type(data.get("run_id")) is str and re.fullmatch(r"[0-9a-f]{32}", data["run_id"]):
            result["run_id"] = data["run_id"]
        if data.get("phase") in ("preparing", "waiting", "upscaling", "saving", "stopping", "stopped", "interrupted", "partial", "complete"):
            result["phase"] = data["phase"]
        return result

    def get_sequence_summary(self, sequence_id: str) -> Any:
        """Read bounded sequence metadata, projecting only public operational fields."""
        sid = self._sequence_metadata_id(sequence_id)
        try:
            data = self.get_json(f"/api/sequences/{sid}", params={"include_frames": "false"},
                                 max_bytes=_DISCOVERY_MAX_BYTES, too_large_code="response_too_large")
        except HextileClientError as exc:
            if exc.status_code == 404:
                raise HextileClientError("Sequence not found in the open project", status_code=404, kind=exc.kind) from exc
            raise self._upscale_refusal(exc) from exc
        if not isinstance(data, dict) or data.get("sequence_id") != sequence_id or not isinstance(data.get("status"), str):
            raise HextileClientError("Invalid sequence summary", kind="other")
        return self._sequence_public_fields(data)

    @staticmethod
    def _sequence_public_fields(data: Mapping[str, Any]) -> dict[str, Any]:
        keys = ("sequence_id", "name", "status", "lifecycle_status", "total_frames", "frames_pending",
                "frames_queued", "frames_processing", "frames_completed", "frames_failed", "current_frame_index",
                "frame_rate", "frame_count", "width", "height", "producer", "run_id", "run_revision",
                "published_cursor", "ownership_live", "created_at", "started_at", "completed_at",
                "pipeline", "storage_available", "sequence_type_id", "is_favorite")
        result = {key: data[key] for key in keys if key in data and key != "frame_rate"}
        for key in ("producer", "pipeline"):
            if result.get(key) == "film":  # the APP's internal word for a rendered sequence
                del result[key]
        rate = data.get("frame_rate")
        if isinstance(rate, dict) and type(rate.get("num")) is int and type(rate.get("den")) is int:
            result["frame_rate"] = {"num": rate["num"], "den": rate["den"]}
        if data.get("kind") in ("frames", "video", "animated"):
            result["kind"] = data["kind"]
        if type(data.get("format")) is str and data["format"]:
            result["format"] = data["format"]
        duration = data.get("duration_s")
        if type(duration) in (int, float) and math.isfinite(duration) and duration > 0:
            result["duration_s"] = duration
        storage = data.get("storage")
        layout = storage.get("layout") if isinstance(storage, dict) else data.get("layout")
        if type(layout) is str and layout:
            result["layout"] = layout
        if type(data.get("animated_kind")) is str and data["animated_kind"]:
            result["animated_kind"] = data["animated_kind"]
        animated = data.get("animated")
        if isinstance(animated, dict):
            public_animated: dict[str, Any] = {}
            if type(animated.get("kind")) is str:
                public_animated["kind"] = animated["kind"]
            source = animated.get("source")
            if isinstance(source, dict):
                public_source = {key: source[key] for key in ("render_id", "node_id", "sequence_id")
                                 if type(source.get(key)) is str and len(source[key]) <= 128}
                if public_source:
                    public_animated["source"] = public_source
            if public_animated:
                result["animated"] = public_animated
        made_by = _made_by_fields(data.get("made_by"))
        if made_by:
            result["made_by"] = made_by
        if type(data.get("source_available")) is bool:
            result["source_available"] = data["source_available"]
        tags = data.get("tags")
        if isinstance(tags, list) and len(tags) <= 256 and all(type(tag) is str and len(tag) <= 128 for tag in tags):
            result["tags"] = list(tags)
        if data.get("producer") in ("shader", "fractal"):
            result.update(_native_sequence_fields(data))
        derivation = data.get("derivation")
        if isinstance(derivation, dict) and derivation.get("operation") == "upscale":
            public = {"operation": "upscale"}
            for key in ("version", "scale", "scale_factor"):
                if type(derivation.get(key)) is int:
                    public[key] = derivation[key]
            for key in ("source_sequence_id", "source_name"):
                if type(derivation.get(key)) is str and len(derivation[key]) <= 128:
                    public[key] = derivation[key]
            if derivation.get("model") == "realesrgan-x4plus":
                public["model"] = derivation["model"]
            if derivation.get("execution_mode") == "raw":
                public["execution_mode"] = "raw"
            result["derivation"] = public
        upscale = data.get("upscale")
        if isinstance(upscale, dict):
            public = {}
            if type(upscale.get("run_id")) is str and re.fullmatch(r"[0-9a-f]{32}", upscale["run_id"]):
                public["run_id"] = upscale["run_id"]
            if upscale.get("phase") in ("preparing", "waiting", "upscaling", "saving", "stopping", "stopped", "interrupted", "partial", "complete"):
                public["phase"] = upscale["phase"]
            for key in ("revision", "active_frame", "latest_frame"):
                if type(upscale.get(key)) is int and upscale[key] >= 0:
                    public[key] = upscale[key]
            for key in ("settled", "stopping"):
                if type(upscale.get(key)) is bool:
                    public[key] = upscale[key]
            result["upscale"] = public
        if type(data.get("source_available")) is bool:
            result["source_available"] = data["source_available"]
        storage = data.get("storage")
        if isinstance(storage, dict) and storage.get("layout") in ("video", "frames"):
            result["storage"] = {key: storage[key] for key in ("layout", "ownership") if type(storage.get(key)) is str}
        video = data.get("video_source")
        if isinstance(video, dict):
            public = {key: video[key] for key in ("path", "source_format") if type(video.get(key)) is str}
            public.update({key: video[key] for key in ("duration_s", "width", "height")
                           if type(video.get(key)) in (int, float)})
            public.update({key: video[key] for key in ("has_audio", "online") if type(video.get(key)) is bool})
            result["video_source"] = public
        playable = _playable_video(data)
        if playable is not None:
            result["playable_video"] = playable
        return result

    def _sequence_run_action(self, sequence_id: str, run_id: str, action: str) -> Any:
        if type(run_id) is not str or re.fullmatch(r"[0-9a-f]{32}", run_id) is None:
            raise HextileClientError("run_id must be the accepted 32-hex run identity", kind="other", status_code=422)
        sid = self._sequence_metadata_id(sequence_id)
        try:
            return self.post_json(f"/api/sequences/{sid}/{action}", {"run_id": run_id})
        except HextileClientError as exc:
            raise self._upscale_refusal(exc) from exc

    def resume_sequence(self, sequence_id: str, run_id: str) -> Any:
        return self._sequence_run_action(sequence_id, run_id, "resume")

    def retry_sequence_failed_frames(self, sequence_id: str, run_id: str) -> Any:
        return self._sequence_run_action(sequence_id, run_id, "retry-failed")

    def list_sequence_frames(self, sequence_id: str, page: int = 1, page_size: int = 50) -> Any:
        """Read one bounded page without exposing source locators or private hashes."""
        if type(page) is not int or page < 1 or type(page_size) is not int or not 1 <= page_size <= 100:
            raise HextileClientError("page must be positive and page_size must be 1–100", kind="other", status_code=422)
        sid = self._sequence_metadata_id(sequence_id)
        try:
            data = self.get_json(f"/api/sequences/{sid}/frames", params={"page": page, "page_size": page_size},
                                 max_bytes=_DISCOVERY_MAX_BYTES, too_large_code="response_too_large")
        except HextileClientError as exc:
            raise self._upscale_refusal(exc) from exc
        if not isinstance(data, dict) or not isinstance(data.get("frames"), list) or len(data["frames"]) > page_size:
            raise HextileClientError("Invalid sequence frame page", kind="other")
        frames = []
        for frame in data["frames"]:
            if not isinstance(frame, dict) or type(frame.get("index")) is not int or not isinstance(frame.get("status"), str):
                raise HextileClientError("Invalid sequence frame page", kind="other")
            item = {"index": frame["index"], "status": frame["status"]}
            if frame.get("output_file") and frame["status"] == "completed":
                item["output_handle"] = f"/api/sequences/{sid}/frame-output/{frame['index']}"
            frames.append(item)
        return {key: data[key] for key in ("page", "page_size", "total_frames", "total_pages") if key in data} | {"frames": frames}

    def list_sequences(self, lifecycle_status: str = "active") -> Any:
        """GET /api/sequences/?lifecycle_status= (default active)."""
        status = lifecycle_status or "active"
        try:
            return self.get_json("/api/sequences/", params={"lifecycle_status": status})
        except HextileClientError as exc:
            raise self._upscale_refusal(exc) from exc

    def get_library_item(self, kind: str, item_id: str) -> dict[str, Any]:
        """One render or sequence without its frame list."""
        ident = urllib.parse.quote(item_id, safe="")
        reply = (self.get_json(f"/api/renders/{ident}") if kind == "render"
                 else self.get_json(f"/api/sequences/{ident}", params={"include_frames": "false"}))
        if not isinstance(reply, dict):
            raise HextileClientError("Invalid library item from APP", kind="other")
        return reply

    def rename_library_item(self, kind: str, item_id: str, name: str) -> Any:
        """The Library's own rename; it changes the display name and tells open views."""
        family = "renders" if kind == "render" else "sequences"
        return self.request_json("PATCH", f"/api/{family}/{urllib.parse.quote(item_id, safe='')}/name", {"name": name})

    def get_sequence_picture(self, sequence_id: str, state: Mapping[str, Any]) -> bytes:
        """The cover the user chose, else the middle frame, else the first frame or poster."""
        sid = urllib.parse.quote(sequence_id, safe="")
        total = state.get("total_frames")
        frames = [total // 2] if type(total) is int and total > 1 and state.get("kind") not in ("video", "animated") else []
        paths = [f"/api/sequences/{sid}/cover"] if state.get("cover_rev") else []
        paths += [f"/api/sequences/{sid}/frame-thumbnail/{index}?width=768&height=768" for index in (*frames, 0)]
        headers = {**_REQUEST_HEADERS.get(), "X-Hextile-Agent": "mcp", "Accept": "image/jpeg"}
        opener = self._opener or urllib.request.urlopen
        cap = 8 * 1024 * 1024
        for path in paths:
            try:
                with opener(urllib.request.Request(self._url(path), headers=headers), timeout=self.timeout) as response:
                    data = response.read(cap + 1)
            except urllib.error.HTTPError:
                continue
            except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
                raise HextileClientError(APP_DOWN_MSG, kind="app_down") from exc
            if len(data) <= cap and data.startswith(b"\xff\xd8"):
                return data
        raise HextileClientError("This sequence has no picture yet.", status_code=404, kind="other")

    def rename_sequence(self, sequence_id: str, name: str) -> Any:
        """Metadata-only rename; GET this same sequence after an uncertain reply."""
        if type(name) is not str or not 1 <= len(name.strip()) <= 120:
            raise HextileClientError('name must contain 1–120 characters', kind='other')
        sid = self._sequence_metadata_id(sequence_id)
        return self.request_json('PATCH', f'/api/sequences/{sid}/name', {'name': name.strip()})

    def set_sequence_lifecycle(self, sequence_id: str, status: str) -> Any:
        """Archive, trash or restore using the same checked native UI operation."""
        if status not in ('active', 'archived', 'trashed'):
            raise HextileClientError('status must be active, archived or trashed', kind='other')
        sid = self._sequence_metadata_id(sequence_id)
        return self.request_json('PATCH', f'/api/sequences/{sid}/status', {'status': status})

    def set_sequence_tags(self, sequence_id: str, tag_ids: list[str]) -> Any:
        """Replace the tag selection, including any favorite tag explicitly kept."""
        if (type(tag_ids) is not list or len(tag_ids) > 256
                or any(type(tag) is not str or not tag or len(tag) > 128 for tag in tag_ids)):
            raise HextileClientError('tag_ids must be a bounded list of tag IDs', kind='other')
        sid = self._sequence_metadata_id(sequence_id)
        # The native tags endpoint takes a JSON array rather than an object.
        return self.request_json('PUT', f'/api/sequences/{sid}/tags', tag_ids)  # type: ignore[arg-type]

    def set_sequence_cover(self, sequence_id: str, frame: Any = None, time_s: Any = None,
                           clear: Any = None) -> Any:
        """Set the library card picture from one frame or time, or clear it (exactly one selector)."""
        chosen = [n for n, v in (('frame', frame), ('time_s', time_s), ('clear', clear or None)) if v is not None]
        if len(chosen) != 1 or (clear is not None and clear is not True and clear is not False):
            raise HextileClientError('pass exactly one of frame, time_s or clear=true', kind='other')
        sid = self._sequence_metadata_id(sequence_id)
        if chosen[0] == 'clear':
            return self.request_json('DELETE', f'/api/sequences/{sid}/cover')
        if chosen[0] == 'frame':
            if type(frame) is not int or frame < 0:
                raise HextileClientError('frame must be a non-negative integer', kind='other')
            body: dict[str, Any] = {'frame': frame}
        else:
            if type(time_s) not in (int, float) or isinstance(time_s, bool) or not 0 <= time_s < 1e9:
                raise HextileClientError('time_s must be a non-negative number', kind='other')
            body = {'time_s': time_s}
        return self.request_json('PUT', f'/api/sequences/{sid}/cover', body)

    def get_sequence_tags(self, sequence_id: str) -> Any:
        sid = self._sequence_metadata_id(sequence_id)
        return self.get_json(f'/api/sequences/{sid}/tags')

    @staticmethod
    def _sequence_metadata_id(sequence_id: str) -> str:
        if type(sequence_id) is not str or not sequence_id.strip():
            raise HextileClientError('sequence_id is required', kind='other')
        return urllib.parse.quote(sequence_id, safe='')

    def stop_sequence(self, sequence_id: str, run_id: Optional[str] = None) -> Any:
        """Stop a legacy sequence or the exact accepted native run."""
        if run_id is not None:
            return self._sequence_run_action(sequence_id, run_id, "stop")
        sid = urllib.parse.quote(sequence_id, safe="")
        return self.post_json(f"/api/sequences/{sid}/stop")

    # ── seed ────────────────────────────────────────────────────────────

    def get_seed_memory_advice(
        self, lora_path: str, width: int, height: int, *, cpu_offload: bool = False
    ) -> Any:
        """Read two independent APP samples; neither reserves VRAM."""
        gpu = self.get_gpu_diagnostics()
        advice = self.get_json(
            "/api/360-lora/memory-advice",
            params={
                "lora_path": lora_path,
                "width": width,
                "height": height,
                "cpu_offload": cpu_offload,
            },
        )
        return {"sampling": "separate", "gpu": gpu, "advice": advice}

    def generate_seed(
        self,
        prompt: str,
        *,
        request_id: str,
        lora_path: str,
        base_model: str,
        n: int = 4,
        **extra: Any,
    ) -> Any:
        """Submit one idempotent 360-LoRA job; return its short acknowledgement."""
        try:
            if str(uuid.UUID(request_id)) != request_id:
                raise ValueError("noncanonical UUID")
        except (TypeError, ValueError, AttributeError) as exc:
            raise HextileClientError(
                "request_id must be a canonical UUID", kind="other"
            ) from exc
        body: dict[str, Any] = {
            "request_id": request_id,
            "prompt": prompt,
            "lora_path": lora_path,
            "base_model": base_model,
            "num_variations": n,
        }
        body.update(extra)
        try:
            return self.post_json("/api/360-lora/jobs", body)
        except HextileClientError as exc:
            if exc.kind != "app_down":
                raise
            raise HextileClientError(
                f"Seed acknowledgement unknown for job_id {request_id}. "
                "Call get_seed_job with this ID; replay only the same request body and ID if needed.",
                status_code=exc.status_code,
                body=exc.body,
                kind=exc.kind,
            ) from exc

    def get_seed_job(self, job_id: str) -> Any:
        """GET exact job status, progress, original-index results, and errors."""
        jid = urllib.parse.quote(job_id, safe="")
        return self.get_json(f"/api/360-lora/jobs/{jid}")

    def list_seed_history(
        self,
        offset: int = 0,
        limit: int = 50,
        status: Optional[str] = None,
    ) -> Any:
        """GET /api/360-lora/history — always send offset+limit for {batches, total}."""
        params: dict[str, Any] = {"offset": int(offset), "limit": int(limit)}
        if status:
            params["status"] = status
        return self.get_json("/api/360-lora/history", params=params)

    def get_seed_batch(self, batch_id: str) -> Any:
        """GET /api/360-lora/history/{batch_id}."""
        bid = urllib.parse.quote(batch_id, safe="")
        return self.get_json(f"/api/360-lora/history/{bid}")

    def cancel_seed(self, job_id: str) -> Any:
        """POST job-scoped cancel; never cancel a different seed job."""
        jid = urllib.parse.quote(job_id, safe="")
        return self.post_json(f"/api/360-lora/jobs/{jid}/cancel")

    def list_360_loras(self) -> Any:
        """GET /api/360-lora/loras — catalog for generate_seed path + base_model."""
        return self.get_json("/api/360-lora/loras")

    # ── models ──────────────────────────────────────────────────────────

    def list_installed_models(self, pipeline_id: Optional[str] = None, *,
                              category: Optional[str] = None,
                              include_not_installed: bool = False) -> Any:
        """GET /api/models/{pipeline_id}?installed_only=..&category=.., or catalog/status."""
        pid = str(pipeline_id).strip() if pipeline_id else ""
        if pid:
            quoted = urllib.parse.quote(pid, safe="")
            params = {"installed_only": "false" if include_not_installed else "true"}
            if category:
                params["category"] = category
            return self.get_json(f"/api/models/{quoted}", params=params)
        status = self.get_json("/api/models/catalog/status")
        note = "Pass pipeline_id to list installed weights for that pipeline."
        if isinstance(status, dict):
            out = dict(status)
            out["note"] = note
            return out
        return {"catalog_status": status, "note": note}

    def get_model_readiness(self, overrides: list[Mapping[str, Any]]) -> Any:
        return self.post_json("/api/models/selection-catalog", {"overrides": overrides})

    def get_model_download_queue(self) -> Any:
        return self.get_json("/api/models/queue")

    def _model_mutation(self, path: str, body: Optional[Mapping[str, Any]] = None,
                        *, params: Optional[Mapping[str, Any]] = None,
                        bundle: bool = False) -> Any:
        try:
            result = self.post_json(path, body, params=params)
            if (not isinstance(result, dict)
                    or type(result.get("success")) is not bool
                    or not isinstance(result.get("message"), str)
                    or (bundle and (not isinstance(result.get("model_dispositions"), dict)
                                    or not isinstance(result.get("failed_model_ids"), list)))):
                raise HextileClientError(
                    "Model queue action outcome unknown; read the download queue before any repeat.",
                    kind="model_outcome_unknown",
                )
            return result
        except http.client.HTTPException as exc:
            raise HextileClientError(
                "Model queue action outcome unknown; read the download queue before any repeat.",
                body=str(exc), kind="model_outcome_unknown",
            ) from exc
        except HextileClientError as exc:
            if exc.kind == "app_down" or (
                exc.kind == "other" and exc.status_code is not None
                and 200 <= exc.status_code < 300
            ):
                raise HextileClientError(
                    "Model queue action outcome unknown; read the download queue before any repeat.",
                    body=exc.body, kind="model_outcome_unknown",
                ) from exc
            raise

    def install_model_single(self, pipeline_id: str, model_id: str) -> Any:
        return self._model_mutation("/api/models/queue/add", {
            "pipeline_id": pipeline_id, "model_id": model_id,
        })

    def install_model_bundle(self, pipeline_id: str, model_id: str,
                             expected_selection_fingerprint: str) -> Any:
        pid = urllib.parse.quote(pipeline_id, safe="")
        return self._model_mutation(
            f"/api/models/queue/pipeline/{pid}",
            params={"selected_model_id": model_id,
                    "expected_selection_fingerprint": expected_selection_fingerprint},
            bundle=True,
        )

    def repair_model(self, pipeline_id: str, model_id: str) -> Any:
        pid = urllib.parse.quote(pipeline_id, safe="")
        mid = urllib.parse.quote(model_id, safe="")
        return self._model_mutation(f"/api/models/{pid}/{mid}/repair")

    def cancel_model_download(self, pipeline_id: str, model_id: str,
                              expected_queue_entry_id: str) -> Any:
        pid = urllib.parse.quote(pipeline_id, safe="")
        mid = urllib.parse.quote(model_id, safe="")
        return self._model_mutation(
            f"/api/models/{pid}/{mid}/cancel",
            params={"expected_queue_entry_id": expected_queue_entry_id},
        )

    # ── batch workflows (thin HTTP; no Batch UUID in Render activity) ──

    def preflight_batch(self, body: Mapping[str, Any]) -> Any:
        """POST /api/batch-workflows/preflight — returns promptly (scan is async)."""
        if not isinstance(body, Mapping):
            raise HextileClientError(
                "preflight body must be a JSON object",
                status_code=None,
                kind="other",
            )
        return self.post_json(
            "/api/batch-workflows/preflight",
            dict(body),
            headers={"X-Hextile-Agent": "mcp"},
        )

    def get_batch_preflight(
        self,
        preflight_id: str,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Any:
        """GET /api/batch-workflows/preflights/{id}?cursor=&limit=."""
        if not preflight_id:
            raise HextileClientError(
                "preflight_id is required", status_code=None, kind="other"
            )
        pid = urllib.parse.quote(str(preflight_id), safe="")
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return self.get_json(
            f"/api/batch-workflows/preflights/{pid}",
            params=params or None,
        )

    def start_batch(
        self,
        *,
        preflight_id: str,
        spec_hash: str,
        idempotency_key: str,
    ) -> Any:
        """POST /api/batch-workflows {preflight_id, spec_hash, idempotency_key}."""
        if not preflight_id or not spec_hash or not idempotency_key:
            raise HextileClientError(
                "preflight_id, spec_hash, and idempotency_key are required",
                status_code=None,
                kind="other",
            )
        return self.post_json(
            "/api/batch-workflows",
            {
                "preflight_id": str(preflight_id),
                "spec_hash": str(spec_hash),
                "idempotency_key": str(idempotency_key),
            },
            headers={"X-Hextile-Agent": "mcp"},
        )

    def list_batches(
        self,
        *,
        status: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Any:
        """GET /api/batch-workflows?status=&cursor=&limit=."""
        params: dict[str, Any] = {}
        if status:
            params["status"] = status
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return self.get_json("/api/batch-workflows", params=params or None)

    def get_batch(self, job_id: str) -> Any:
        """GET /api/batch-workflows/{job_id}."""
        if not job_id:
            raise HextileClientError(
                "job_id is required", status_code=None, kind="other"
            )
        jid = urllib.parse.quote(str(job_id), safe="")
        return self.get_json(f"/api/batch-workflows/{jid}")

    def get_batch_items(
        self,
        job_id: str,
        *,
        outcome: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Any:
        """GET /api/batch-workflows/{job_id}/items?outcome=&cursor=&limit=."""
        if not job_id:
            raise HextileClientError(
                "job_id is required", status_code=None, kind="other"
            )
        jid = urllib.parse.quote(str(job_id), safe="")
        params: dict[str, Any] = {}
        if outcome:
            params["outcome"] = outcome
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return self.get_json(
            f"/api/batch-workflows/{jid}/items",
            params=params or None,
        )

    def pause_batch(
        self, job_id: str, *, idempotency_key: str, expected_revision: int
    ) -> Any:
        """POST /api/batch-workflows/{job_id}/pause."""
        return self._batch_control(job_id, "pause", idempotency_key, expected_revision)

    def resume_batch(
        self, job_id: str, *, idempotency_key: str, expected_revision: int
    ) -> Any:
        """POST /api/batch-workflows/{job_id}/resume."""
        return self._batch_control(job_id, "resume", idempotency_key, expected_revision)

    def cancel_batch(
        self, job_id: str, *, idempotency_key: str, expected_revision: int
    ) -> Any:
        """POST /api/batch-workflows/{job_id}/cancel."""
        return self._batch_control(job_id, "cancel", idempotency_key, expected_revision)

    def retry_batch(
        self, job_id: str, *, idempotency_key: str, expected_revision: int
    ) -> Any:
        """POST /api/batch-workflows/{job_id}/retry-failed."""
        return self._batch_control(
            job_id, "retry-failed", idempotency_key, expected_revision
        )

    def import_batch_outputs(
        self,
        job_id: str,
        *,
        idempotency_key: str,
        expected_revision: int,
        scope: Optional[str] = None,
        item_ids: Optional[list[str]] = None,
    ) -> Any:
        """POST /api/batch-workflows/{job_id}/import — published outputs only."""
        if not job_id:
            raise HextileClientError(
                "job_id is required", status_code=None, kind="other"
            )
        if not idempotency_key:
            raise HextileClientError(
                "idempotency_key is required", status_code=None, kind="other"
            )
        body: dict[str, Any] = {
            "idempotency_key": str(idempotency_key),
            "expected_revision": int(expected_revision),
        }
        if item_ids is not None and scope is not None:
            raise HextileClientError(
                "import accepts either scope or item_ids",
                status_code=None,
                kind="other",
            )
        if item_ids is not None:
            if len(item_ids) > 500:
                raise HextileClientError(
                    "at most 500 item ids", status_code=None, kind="other"
                )
            body["item_ids"] = [str(i) for i in item_ids]
        else:
            body["scope"] = str(scope or "all_published")
        jid = urllib.parse.quote(str(job_id), safe="")
        return self.post_json(
            f"/api/batch-workflows/{jid}/import",
            body,
            headers={"X-Hextile-Agent": "mcp"},
        )

    def _batch_control(
        self,
        job_id: str,
        action: str,
        idempotency_key: str,
        expected_revision: int,
    ) -> Any:
        if not job_id:
            raise HextileClientError(
                "job_id is required", status_code=None, kind="other"
            )
        if not idempotency_key:
            raise HextileClientError(
                "idempotency_key is required", status_code=None, kind="other"
            )
        jid = urllib.parse.quote(str(job_id), safe="")
        return self.post_json(
            f"/api/batch-workflows/{jid}/{action}",
            {
                "idempotency_key": str(idempotency_key),
                "expected_revision": int(expected_revision),
            },
            headers={"X-Hextile-Agent": "mcp"},
        )

    # ── handshake (OPEN-3) ──────────────────────────────────────────────

    def probe(self) -> dict[str, Any]:
        """Reachability + workflows/run presence.

        Order:
          1. TCP/HTTP connect — refuse → app_down
          2. POST /api/workflows/run dry_run minimal body
             - 404 → upgrade
             - 422 → ok (handler present)
             - 2xx → ok
        """
        try:
            self.post_json(
                "/api/workflows/run",
                {
                    "dry_run": True,
                    # Intentionally incomplete so a live handler returns 422.
                    "workflow_id": None,
                    "document": None,
                },
            )
            return {"ok": True, "message": "360 Hextile reachable"}
        except HextileClientError as exc:
            if exc.kind == "app_down":
                return {"ok": False, "kind": "app_down", "message": str(exc)}
            if exc.kind == "upgrade" or exc.status_code == 404:
                return {"ok": False, "kind": "upgrade", "message": UPGRADE_MSG}
            if exc.status_code == 422:
                return {
                    "ok": True,
                    "message": "360 Hextile reachable (workflows/run present)",
                }
            # Other HTTP (402 license, 500, …) still means the app is up.
            return {
                "ok": True,
                "message": f"360 Hextile reachable (HTTP {exc.status_code})",
                "detail": str(exc),
            }

    # ── Fractal workshop and native sequences ──────────────────────────

    _FRACTAL_OP_FIELDS = {
        "set_base": ("target", "value"),
        "set_driver_mode": ("target", "mode"),
        "set_expression": ("target", "source", "refs"),
        "set_mapping": ("value",),
        "remove_mapping": ("id",),
        "remove_driver": ("target",),
        "upsert_modulator": ("value",),
        "remove_modulator": ("id",),
        "set_mouse_input": ("value",),
        "upsert_input_gate": ("value",),
        "remove_input_gate": ("id",),
        "upsert_input_binding": ("value",),
        "remove_input_binding": ("id",),
        "clock_action": ("value",),
        "set_timeline": ("value",),
        "set_fps": ("value",),
        "use_current_view_as_start": (),
        "resume_driver": ("target",),
    }
    _FRACTAL_KINDS = {"fractal_edit", "fractal_transport", "fractal_open", "fractal_save", "fractal_capture"}
    _FRACTAL_AGENT = {"X-Hextile-Agent": "mcp"}

    @staticmethod
    def _fractal_code(exc: HextileClientError) -> Optional[str]:
        try:
            payload = json.loads(exc.body or "")
        except (ValueError, TypeError):
            return None
        detail = payload.get("detail") if isinstance(payload, dict) else None
        if isinstance(detail, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", detail):
            return detail
        if isinstance(detail, dict) and isinstance(detail.get("code"), str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", detail["code"]):
            return detail["code"]
        return None

    @staticmethod
    def _fractal_uncertain(exc: HextileClientError) -> bool:
        return exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 or exc.status_code == 410 or 200 <= exc.status_code < 300

    def _fractal_forward(self, exc: HextileClientError) -> HextileClientError:
        code = self._fractal_code(exc)
        return HextileClientError(
            "Fractal action refused", status_code=exc.status_code, kind=exc.kind,
            receipt={"code": code} if code else None,
        )

    @staticmethod
    def _fractal_sha(value: Any) -> Optional[str]:
        if type(value) is str and re.fullmatch(r"sha256:[0-9a-f]{64}", value):
            return value
        return None

    @classmethod
    def _fractal_witness(cls, value: Any) -> dict[str, Any]:
        required = {
            "header_witness", "project_context_witness", "draft_generation",
            "source_generation", "viewer_generation", "renderer_generation", "owner_id",
        }
        if type(value) is not dict or not required <= set(value) <= required | {"scene_id", "scene_revision"}:
            raise HextileClientError("Invalid Fractal witness", kind="other", status_code=422)
        header = value["header_witness"]
        header_required = {"activationToken", "sessionId", "subjectKey"}
        if type(header) is not dict or not header_required <= set(header) <= header_required | {"projectId"}:
            raise HextileClientError("Invalid Fractal witness", kind="other", status_code=422)
        if any(type(header[key]) is not str or not header[key] for key in header_required):
            raise HextileClientError("Invalid Fractal witness", kind="other", status_code=422)
        if type(value["project_context_witness"]) is not str or not 1 <= len(value["project_context_witness"]) <= 256:
            raise HextileClientError("Invalid Fractal witness", kind="other", status_code=422)
        if type(value["owner_id"]) is not str or not 1 <= len(value["owner_id"]) <= 128:
            raise HextileClientError("Invalid Fractal witness", kind="other", status_code=422)
        for key in ("draft_generation", "source_generation", "viewer_generation", "renderer_generation"):
            if type(value[key]) is not int or value[key] < 0:
                raise HextileClientError("Invalid Fractal witness", kind="other", status_code=422)
        if "scene_id" in value and value["scene_id"] is not None and (type(value["scene_id"]) is not str or re.fullmatch(r"scn_[0-9a-f]{8}", value["scene_id"]) is None):
            raise HextileClientError("Invalid Fractal scene id", kind="other", status_code=422)
        if "scene_revision" in value and value["scene_revision"] is not None and cls._fractal_sha(value["scene_revision"]) is None:
            raise HextileClientError("Invalid Fractal scene revision", kind="other", status_code=422)
        return value

    @classmethod
    def _fractal_ops(cls, ops: Any) -> list[dict[str, Any]]:
        if type(ops) is not list or not 1 <= len(ops) <= 32:
            raise HextileClientError("Fractal edit batch must contain 1 to 32 ops", kind="other", status_code=422)
        for op in ops:
            fields = cls._FRACTAL_OP_FIELDS.get(op.get("op")) if type(op) is dict else None
            if fields is None or set(op) != {"op", *fields}:
                raise HextileClientError(
                    "Fractal edit op is not closed", kind="other", status_code=422,
                    receipt={"code": "invalid_animation"},
                )
            if "target" in op and (type(op["target"]) is not str or not op["target"]):
                raise HextileClientError("Invalid Fractal target", kind="other", status_code=422)
            if op["op"] == "set_mouse_input" and (
                type(op["value"]) is not dict or set(op["value"]) != {"schema", "enabled", "abi"}
                or op["value"].get("schema") != 1 or op["value"].get("abi") != "hx-mouse/1"
                or type(op["value"].get("enabled")) is not bool
            ):
                raise HextileClientError("Invalid Fractal mouse declaration", kind="other", status_code=422)
        return ops

    def _fractal_request_id(self, value: Any) -> str:
        if type(value) is not str or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is None:
            raise HextileClientError("Invalid Fractal client_request_id", kind="other", status_code=422)
        return value

    def _post_fractal_action(self, kind: str, args: Mapping[str, Any]) -> dict[str, Any]:
        request_id = self._fractal_request_id(args.get("client_request_id") if isinstance(args, Mapping) else None)
        witness = self._fractal_witness(args.get("witness") if isinstance(args, Mapping) else None)
        body: dict[str, Any] = {"kind": kind, "client_request_id": request_id, "witness": witness}
        if kind == "fractal_edit":
            if set(args) != {"client_request_id", "witness", "expected_draft_generation", "ops"}:
                raise HextileClientError("Fractal edit arguments are not closed", kind="other", status_code=422)
            if args["expected_draft_generation"] != witness["draft_generation"] or type(args["expected_draft_generation"]) is not int:
                raise HextileClientError("Fractal edit generation does not match the witness", kind="other", status_code=422)
            body["expected_draft_generation"] = args["expected_draft_generation"]
            body["ops"] = self._fractal_ops(args["ops"])
        elif kind == "fractal_transport":
            action = args.get("action")
            allowed = {"client_request_id", "witness", "action"}
            if action == "seek":
                allowed.add("time")
            elif action == "step":
                allowed.add("frames")
            elif action not in {"play", "pause", "rewind"}:
                raise HextileClientError("Invalid Fractal transport action", kind="other", status_code=422)
            if set(args) != allowed:
                raise HextileClientError("Fractal transport arguments are not closed", kind="other", status_code=422)
            body["action"] = action
            if action == "seek":
                body["time"] = args["time"]
            if action == "step":
                body["frames"] = args["frames"]
        elif kind == "fractal_open":
            if set(args) != {"client_request_id", "witness", "scene_id"} or re.fullmatch(r"scn_[0-9a-f]{8}", str(args.get("scene_id"))) is None:
                raise HextileClientError("Fractal open arguments are not closed", kind="other", status_code=422)
            body["scene_id"] = args["scene_id"]
        elif kind == "fractal_capture":
            if set(args) != {"client_request_id", "witness"}:
                raise HextileClientError("Fractal capture takes only its original request and witness", kind="other", status_code=422)
            self._require_native_render(fractal_still_capture=True)
        else:
            allowed = {"client_request_id", "witness", "mode", "target_scene_id"}
            if not isinstance(args, Mapping) or not allowed <= set(args) <= allowed | {"name", "scene_revision"}:
                raise HextileClientError("Fractal save arguments are not closed", kind="other", status_code=422)
            if args["mode"] not in {"save", "save_as"} or re.fullmatch(r"scn_[0-9a-f]{8}", str(args.get("target_scene_id"))) is None:
                raise HextileClientError("Invalid Fractal save target", kind="other", status_code=422)
            if args["mode"] == "save" and self._fractal_sha(args.get("scene_revision")) is None:
                raise HextileClientError("Save requires the adopted scene revision", kind="other", status_code=422)
            if args["mode"] == "save_as" and "scene_revision" in args:
                raise HextileClientError("Save As is create-only and takes no scene revision", kind="other", status_code=422)
            body["mode"] = args["mode"]
            body["target_scene_id"] = args["target_scene_id"]
            if "name" in args:
                body["name"] = args["name"]
            if "scene_revision" in args:
                body["scene_revision"] = args["scene_revision"]
        try:
            data = self.post_json("/api/agent/fractal-actions", body, headers=self._FRACTAL_AGENT)
        except HextileClientError as exc:
            if kind == "fractal_save" and self._fractal_uncertain(exc):
                return self._reconcile_fractal_save(args)
            if self._fractal_uncertain(exc):
                raise HextileClientError(
                    "Fractal action outcome unknown. Read get_fractal_request for this client_request_id. Unknown is not expiry or refusal.",
                    status_code=exc.status_code, kind="fractal_outcome_unknown",
                    receipt={"client_request_id": request_id, "status": "unknown"},
                ) from exc
            raise self._fractal_forward(exc) from exc
        except Exception as exc:
            if kind == "fractal_save":
                return self._reconcile_fractal_save(args)
            raise HextileClientError(
                "Fractal action outcome unknown. Read get_fractal_request for this client_request_id.",
                kind="fractal_outcome_unknown", receipt={"client_request_id": request_id, "status": "unknown"},
            ) from exc
        return self._fractal_action_receipt(data, request_id)

    def _reconcile_fractal_save(self, args: Mapping[str, Any]) -> dict[str, Any]:
        request_id = str(args["client_request_id"])
        target = str(args["target_scene_id"])
        try:
            data = self.get_json(
                f"/api/agent/fractal-actions/requests/{urllib.parse.quote(request_id, safe='')}",
                headers=self._FRACTAL_AGENT,
            )
            receipt = self._fractal_action_receipt(data, request_id)
            if receipt.get("status") != "unknown" or receipt.get("result"):
                return receipt
        except HextileClientError:
            pass
        try:
            written = self.get_json(
                f"/api/fractal/scenes/{urllib.parse.quote(target, safe='')}/write-status/{urllib.parse.quote(request_id, safe='')}"
            )
        except HextileClientError as exc:
            raise HextileClientError(
                "Fractal Save outcome unknown. Unknown is not expiry and is not a reason to post again.",
                status_code=exc.status_code, kind="fractal_outcome_unknown",
                receipt={"client_request_id": request_id, "status": "unknown", "scene_id": target},
            ) from exc
        revision = self._fractal_sha(written.get("revision") if isinstance(written, dict) else None)
        if isinstance(written, dict) and written.get("status") == "accepted" and revision:
            return {
                "client_request_id": request_id, "status": "applied", "kind": "fractal_save",
                "result": {"scene_id": target, "client_request_id": request_id, "scene_revision": revision},
            }
        raise HextileClientError(
            "Fractal Save outcome unknown. Unknown is not expiry and is not a reason to post again.",
            kind="fractal_outcome_unknown",
            receipt={"client_request_id": request_id, "status": "unknown", "scene_id": target},
        )

    def _fractal_action_receipt(self, data: Any, request_id: str) -> dict[str, Any]:
        if not isinstance(data, dict) or data.get("status") not in {"pending", "applied", "refused", "unknown"}:
            raise HextileClientError("Fractal action acknowledgement unknown. Read the original request id; do not repost.",
                                     kind="fractal_outcome_unknown", status_code=200,
                                     receipt={"client_request_id": request_id, "status": "unknown"})
        receipt: dict[str, Any] = {"client_request_id": request_id, "status": data["status"]}
        if type(data.get("ok")) is bool:
            receipt["ok"] = data["ok"]
        if type(data.get("ticket_id")) is str:
            receipt["ticket_id"] = data["ticket_id"]
        if data.get("kind") in self._FRACTAL_KINDS:
            receipt["kind"] = data["kind"]
        if type(data.get("reason")) is str:
            receipt["reason"] = data["reason"]
        body = data.get("result")
        if data.get("kind") == "fractal_capture" and data["status"] == "applied" and not isinstance(body, dict):
            raise HextileClientError("Known Fractal mint ID missing; recover the original request", kind="fractal_outcome_unknown",
                                     receipt={"client_request_id": request_id, "status": "unknown"})
        if isinstance(body, dict):
            if data.get("kind") == "fractal_capture":
                receipt["result"] = self._fractal_capture_result(body, minted=data["status"] == "applied")
                return receipt
            projected: dict[str, Any] = {}
            if type(body.get("scene_id")) is str:
                projected["scene_id"] = body["scene_id"]
            if type(body.get("client_request_id")) is str:
                projected["client_request_id"] = body["client_request_id"]
            for key in ("scene_revision", "base_scene_revision"):
                revision = self._fractal_sha(body.get(key))
                if revision:
                    projected[key] = revision
            if projected:
                receipt["result"] = projected
        return receipt

    @classmethod
    def _fractal_capture_result(cls, body: dict[str, Any], *, minted: bool) -> dict[str, Any]:
        fields = {"scene_id", "scene_revision", "time", "sample_id", "width", "height"}
        if minted:
            fields |= {"render_id", "node_id"}
        sample, time = body.get("sample_id"), body.get("time")
        static = body.get("static_frame")
        if static is not None:
            if (set(body) != fields | {"static_frame"} or sample is not None or time is not None
                    or type(static) is not dict
                    or set(static) != {"generation", "context_generation", "capture_retirement", "width", "height"}
                    or any(type(static[key]) is not int or static[key] < 0 for key in
                           ("generation", "context_generation", "capture_retirement"))
                    or any(type(static[key]) is not int or not 1 <= static[key] <= limit
                           for key, limit in (("width", 2048), ("height", 1024)))
                    or any(type(body[key]) is not int or not 1 <= body[key] <= static[key]
                           for key in ("width", "height"))):
                raise HextileClientError("Invalid bounded Fractal static capture receipt", kind="fractal_outcome_unknown",
                                         receipt={"status": "unknown"})
        elif (set(body) != fields or type(time) is not dict or set(time) != {"num", "den"}
                or any(type(time[key]) is not str or re.fullmatch(
                    r"-?[0-9]{1,32}" if key == "num" else r"[1-9][0-9]{0,31}", time[key]) is None
                    for key in ("num", "den"))
                or type(sample) is not dict or set(sample) != {"owner_generation", "source_generation",
                    "evaluation_sequence", "exact_time", "document_hash"}
                or any(type(sample[key]) is not int or sample[key] < 0 for key in
                       ("owner_generation", "source_generation", "evaluation_sequence"))
                or sample["exact_time"] != time or cls._fractal_sha(sample["document_hash"]) is None
                or any(type(body[key]) is not int or not 1 <= body[key] <= limit
                       for key, limit in (("width", 2048), ("height", 1024)))):
            raise HextileClientError("Invalid bounded Fractal capture receipt", kind="fractal_outcome_unknown",
                                     receipt={"status": "unknown"})
        if (body["scene_id"] is not None and re.fullmatch(r"scn_[0-9a-f]{8}", str(body["scene_id"])) is None
                or body["scene_revision"] is not None and cls._fractal_sha(body["scene_revision"]) is None
                or minted and any(type(body[key]) is not str or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", body[key]) is None
                                  for key in ("render_id", "node_id"))):
            raise HextileClientError("Invalid bounded Fractal capture receipt", kind="fractal_outcome_unknown",
                                     receipt={"status": "unknown"})
        return dict(body)

    def get_fractal_context(self) -> dict[str, Any]:
        data = self.get_json("/api/agent/live-context", params={"include_nav": 0, "include_active_tool": 0})
        surface = data.get("current_surface") if isinstance(data, dict) else None
        if not isinstance(surface, dict) or surface.get("kind") != "fractal_workshop":
            raise HextileClientError(
                "Fractal workshop is not mounted.", status_code=503, kind="http",
                receipt={"code": "fractal_unavailable"},
                code="fractal_unavailable",
                next_step="Ask the user to open a Fractal scene, then read once. Do not poll.",
            )
        result = self._fractal_inspect(surface)
        try:
            result["witness"] = self._fractal_witness({key: surface[key] for key in (
                "header_witness", "project_context_witness", "scene_id", "scene_revision",
                "draft_generation", "source_generation", "viewer_generation", "renderer_generation", "owner_id",
            ) if key in surface and surface[key] is not None})
        except HextileClientError:
            pass  # An incomplete observation has no current document/renderer witness.
        return result

    @classmethod
    def _fractal_inspect(cls, surface: Mapping[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if type(surface.get("scene_id")) is str and re.fullmatch(r"scn_[0-9a-f]{8}", surface["scene_id"]):
            out["scene_id"] = surface["scene_id"]
        revision = cls._fractal_sha(surface.get("scene_revision"))
        if revision:
            out["scene_revision"] = revision
        for key in ("draft_generation", "source_generation", "viewer_generation", "renderer_generation"):
            if type(surface.get(key)) is int and surface[key] >= 0:
                out[key] = surface[key]
        for key in ("owner_id", "project_context_witness"):
            if type(surface.get(key)) is str and surface[key] and not cls._fractal_secret(surface[key]):
                out[key] = surface[key]
        targets = [item for item in surface.get("registry_targets", [])
                   if type(item) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", item)][:1024] if isinstance(surface.get("registry_targets"), list) else []
        if targets:
            out["registry_targets"] = targets
        orphans = cls._fractal_pairs(surface.get("retained_orphans"))
        if orphans:
            out["retained_orphans"] = orphans
        if isinstance(surface.get("capabilities"), list):
            tokens = [item for item in surface["capabilities"] if type(item) is str and re.fullmatch(r"[A-Za-z0-9_./+-]{1,64}", item)][:32]
            if tokens:
                out["capabilities"] = tokens
        suspensions = cls._fractal_pairs(surface.get("suspensions"))
        if suspensions:
            out["suspensions"] = suspensions
        if isinstance(surface.get("diagnostics"), list):
            rows = []
            for item in surface["diagnostics"][:32]:
                if not isinstance(item, dict):
                    continue
                row = {}
                if type(item.get("code")) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", item["code"]):
                    row["code"] = item["code"]
                if type(item.get("target")) is str and item["target"]:
                    row["target"] = item["target"]
                if row:
                    rows.append(row)
            if rows:
                out["diagnostics"] = rows
        for key in ("base", "effective"):
            numbers = surface.get(key)
            if isinstance(numbers, dict):
                admitted = set(targets)
                projected = {
                    name: value for name, value in numbers.items()
                    if name in admitted and type(value) in (int, float) and math.isfinite(value)
                }
                if projected:
                    out[key] = projected
        return out

    @staticmethod
    def _fractal_secret(value: str) -> bool:
        return value.startswith("/") or "\\" in value or (len(value) >= 3 and value[1] == ":")

    @classmethod
    def _fractal_pairs(cls, value: Any) -> list[dict[str, str]]:
        if not isinstance(value, list):
            return []
        rows = []
        for item in value[:32]:
            if not isinstance(item, dict):
                continue
            target, reason = item.get("target"), item.get("reason")
            if type(target) is str and target and type(reason) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", reason):
                rows.append({"target": target, "reason": reason})
        return rows

    def apply_fractal_edits(self, args: Mapping[str, Any]) -> dict[str, Any]:
        return self._post_fractal_action("fractal_edit", args)

    def control_fractal_timeline(self, args: Mapping[str, Any]) -> dict[str, Any]:
        return self._post_fractal_action("fractal_transport", args)

    def open_fractal_scene(self, args: Mapping[str, Any]) -> dict[str, Any]:
        return self._post_fractal_action("fractal_open", args)

    def save_fractal_scene(self, args: Mapping[str, Any]) -> dict[str, Any]:
        return self._post_fractal_action("fractal_save", args)

    def capture_fractal_still(self, args: Mapping[str, Any]) -> dict[str, Any]:
        return self._post_fractal_action("fractal_capture", args)

    def get_fractal_request(self, client_request_id: str) -> dict[str, Any]:
        request_id = self._fractal_request_id(client_request_id)
        try:
            data = self.get_json(
                f"/api/agent/fractal-actions/requests/{urllib.parse.quote(request_id, safe='')}",
                headers=self._FRACTAL_AGENT,
            )
        except HextileClientError as exc:
            if exc.status_code == 410:
                raise HextileClientError(
                    "Fractal request outcome unknown. Expiry is not refusal or permission to repeat a capture or Save.",
                    status_code=410, kind="fractal_outcome_unknown",
                    receipt={"client_request_id": request_id, "status": "unknown"},
                ) from exc
            raise
        return self._fractal_action_receipt(data, request_id)

    def _fractal_sequence_body(self, body: Mapping[str, Any]) -> dict[str, Any]:
        required = {
            "scene_id", "scene_revision", "idempotency_key", "name", "frame_rate",
            "start_time", "end_time", "frame_count", "seed", "quality", "width", "height",
            "output", "publication_mode",
        }
        optional = {"destination_intent", "project_path", "folder_export"}
        if (not isinstance(body, Mapping) or not required <= set(body) <= required | optional
                or body.get("publication_mode") != "deferred"
                or body.get("folder_export") is not None
                or ("destination_intent" in body and body["destination_intent"] is not None
                    and not _native_folder_intent(body["destination_intent"]))
                or ("project_path" in body and body["project_path"] is not None
                    and not _absolute_task_path(body["project_path"]))):
            raise HextileClientError("Expected a closed deferred Fractal sequence request", kind="other", status_code=422)
        if self._fractal_sha(body.get("scene_revision")) is None or re.fullmatch(r"scn_[0-9a-f]{8}", str(body.get("scene_id"))) is None:
            raise HextileClientError("Invalid saved Fractal scene identity", kind="other", status_code=422)
        if (type(body.get("idempotency_key")) is not str or not 1 <= len(body["idempotency_key"]) <= 128
                or type(body.get("name")) is not str or not 1 <= len(body["name"]) <= 128
                or body.get("quality") not in {"explore_smoke", "final_8k"}
                or type(body.get("seed")) is not int or not 0 <= body["seed"] < 2**32):
            raise HextileClientError("Invalid Fractal sequence choices", kind="other", status_code=422)
        try:
            rate = body["frame_rate"]
            if type(rate) is not dict or set(rate) != {"num", "den"} or any(type(rate[k]) is not int or not 1 <= rate[k] <= 1000000 for k in rate):
                raise ValueError()
            fps = Fraction(rate["num"], rate["den"])
            if not 1 <= fps <= 120 or fps.denominator != rate["den"]:
                raise ValueError()
            times = []
            for key in ("start_time", "end_time"):
                value = body[key]
                if type(value) is not dict or set(value) != {"num", "den"} or any(type(value[k]) is not str for k in value):
                    raise ValueError()
                if not re.fullmatch(r"(0|[1-9][0-9]{0,31})", value["num"]) or not re.fullmatch(r"[1-9][0-9]{0,31}", value["den"]):
                    raise ValueError()
                exact = Fraction(int(value["num"]), int(value["den"]))
                if exact.numerator != int(value["num"]) or exact.denominator != int(value["den"]):
                    raise ValueError()
                times.append(exact)
            samples = (times[1] - times[0]) * fps
            if not 0 <= times[0] < times[1] <= 86400 or type(body["frame_count"]) is not int or not 1 <= body["frame_count"] <= 10000 or body["frame_count"] != -(-samples.numerator // samples.denominator):
                raise ValueError()
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise HextileClientError("Invalid exact Fractal sequence range or rational FPS", kind="other", status_code=422) from exc
        output = body["output"]
        width, height = body["width"], body["height"]
        if type(width) is not int or type(height) is not int or not isinstance(output, dict):
            raise HextileClientError("Invalid Fractal sequence geometry", kind="other", status_code=422, receipt={"code": "geometry"})
        projection = output.get("projection")
        if projection == "equirectangular":
            if (set(output) != {"projection", "pan", "tilt", "roll"}
                    or any(type(output[key]) not in (int, float) or output[key] != 0
                           for key in ("pan", "tilt", "roll"))
                    or not (64 <= height <= 8192 and 128 <= width <= 16384 and height % 2 == 0 and width == 2 * height)):
                raise HextileClientError(
                    "Fractal equirectangular output requires exact 2:1 and at least 128x64",
                    kind="other", status_code=422, receipt={"code": "geometry"},
                )
        elif projection in {"fulldome", "fulldome_angular"}:
            if (set(output) != {"projection", "diameter", "fov_deg", "pan", "tilt", "roll"}
                    or type(output["diameter"]) is not int
                    or output["diameter"] not in {1024, 2048, 4096, 8192}
                    or width != height or width != output["diameter"]
                    or any(type(output[key]) not in (int, float) or not math.isfinite(output[key])
                           or not lo <= output[key] <= hi for key, lo, hi in
                           (("fov_deg", 10, 360), ("pan", -180, 180), ("tilt", -90, 90), ("roll", -180, 180)))):
                raise HextileClientError(
                    "Fractal Dome output must be square at diameter 1024, 2048, 4096, or 8192",
                    kind="other", status_code=422, receipt={"code": "geometry"},
                )
        else:
            raise HextileClientError("Invalid Fractal sequence projection", kind="other", status_code=422, receipt={"code": "geometry"})
        return dict(body)

    def _fractal_sequence_error(self, exc: HextileClientError, *, uncertain: bool) -> HextileClientError:
        code = self._fractal_code(exc)
        if uncertain and self._fractal_uncertain(exc):
            return HextileClientError(
                "Fractal sequence POST outcome unknown. GET the acknowledged sequence id and compare request_hash. Do not mint another id.",
                status_code=exc.status_code, kind="fractal_sequence_outcome_unknown",
                receipt={"status": "unknown"},
            )
        return HextileClientError(
            "Fractal sequence refused", status_code=exc.status_code, kind=exc.kind,
            receipt={"code": code} if code else None,
        )

    @staticmethod
    def _fractal_sequence_identity(body: Mapping[str, Any]) -> dict[str, str]:
        # Match APP's backwards-compatible request hash defaults, not a guessed locator.
        request = {**body, "folder_export": None}
        if request.get("destination_intent") is None:
            request.pop("destination_intent", None)
        else:
            request["destination_intent"] = {**request["destination_intent"],
                                             "quality_if_jpg": request["destination_intent"].get("quality_if_jpg")}
        output = body["output"]
        if output["projection"] in {"fulldome", "fulldome_angular"}:
            normalized = dict(output)
            for key in ("fov_deg", "pan", "tilt", "roll"):
                if key in normalized:
                    value = float(normalized[key])
                    normalized[key] = 0.0 if key != "fov_deg" and value == 0 else value
            request["output"] = normalized
        else:
            request["output"] = {**output, "pan": 0, "tilt": 0, "roll": 0}
        encoded = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        identity = f"fractal-sequence/1\0{body['scene_id']}\0{body['idempotency_key']}".encode()
        return {"sequence_id": "seq_" + hashlib.sha256(identity).hexdigest()[:32],
                "request_hash": "sha256:" + hashlib.sha256(encoded).hexdigest()}

    def _fractal_sequence_post(self, body: Mapping[str, Any], *, preflight: bool) -> dict[str, Any]:
        checked = self._fractal_sequence_body(body)
        if checked.get("destination_intent") is not None or "project_path" in checked:
            self._require_native_render()
        path = "/api/fractal/sequences/preflight" if preflight else "/api/fractal/sequences"
        try:
            data = self.post_json(path, checked)
        except HextileClientError as exc:
            error = self._fractal_sequence_error(exc, uncertain=not preflight)
            if error.kind == "fractal_sequence_outcome_unknown":
                error.receipt.update(self._fractal_sequence_identity(checked))
            raise error from exc
        except Exception as exc:
            safe = HextileClientError("Fractal sequence transport failed", kind="app_down")
            error = self._fractal_sequence_error(safe, uncertain=not preflight)
            if error.kind == "fractal_sequence_outcome_unknown":
                error.receipt.update(self._fractal_sequence_identity(checked))
            raise error from exc
        if preflight:
            keys = ("frame_count", "source_width", "source_height", "output_width", "output_height")
            if not isinstance(data, dict) or any(type(data.get(key)) is not int or data[key] < 0 for key in keys) or self._fractal_sha(data.get("render_identity")) is None:
                raise HextileClientError("Invalid Fractal sequence preflight receipt", kind="other")
            return {key: data[key] for key in (*keys, "render_identity")}
        known = self._fractal_sequence_identity(checked)
        if (not isinstance(data, dict) or data.get("sequence_id") != known["sequence_id"]
                or data.get("request_hash") != known["request_hash"]
                or data.get("status") not in {"queued", "processing", "completed", "completed_with_errors",
                                               "failed", "cancelled", "incomplete", "paused", "stopped"}):
            raise HextileClientError("Fractal sequence acknowledgement unknown. Read the known sequence id; do not repost.",
                                     kind="fractal_sequence_outcome_unknown",
                                     receipt={"status": "unknown", **known})
        receipt = dict(known)
        receipt["status"] = data["status"]
        for key in ("recipe_hash",):
            if self._fractal_sha(data.get(key)):
                receipt[key] = data[key]
        return receipt

    def preflight_fractal_sequence(self, body: Mapping[str, Any]) -> dict[str, Any]:
        return self._fractal_sequence_post(body, preflight=True)

    def inspect_fractal_sequence_output(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(args, Mapping) or set(args) != {"request", "destination"}:
            raise HextileClientError("Expected a closed Fractal destination inspection", kind="other", status_code=422)
        request = self._fractal_sequence_body(args["request"])
        destination = args["destination"]
        if (not _native_folder_intent(destination)
                or (request.get("destination_intent") is not None
                    and not _same_native_intent(request["destination_intent"], destination))):
            raise HextileClientError("Inspection destination differs from the retained Fractal intent", kind="other", status_code=422)
        self._require_native_render()
        try:
            data = self.post_json("/api/fractal/sequences/inspect", {"request": request, "destination": dict(destination)},
                                  timeout=LONG_OPERATION_TIMEOUT_S)
            return _native_inspection_result(data, "fractal")
        except HextileClientError as exc:
            raise self._fractal_sequence_error(exc, uncertain=False) from exc

    def render_fractal_sequence(self, body: Mapping[str, Any]) -> dict[str, Any]:
        return self._fractal_sequence_post(body, preflight=False)

    def get_fractal_sequence(self, sequence_id: str) -> dict[str, Any]:
        if type(sequence_id) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sequence_id) is None:
            raise HextileClientError("Expected a known Fractal sequence id", kind="other", status_code=422)
        try:
            data = self.get_json(f"/api/fractal/sequences/{sequence_id}")
        except HextileClientError as exc:
            if exc.status_code == 404:
                raise HextileClientError(
                    "Known Fractal sequence id is absent. An uncertain render POST remains unknown. Do not mint another id.",
                    status_code=404, kind="fractal_sequence_outcome_unknown",
                    receipt={"sequence_id": sequence_id, "status": "unknown"},
                ) from exc
            raise self._fractal_sequence_error(exc, uncertain=False) from exc
        if not isinstance(data, dict) or data.get("sequence_id") != sequence_id:
            raise HextileClientError("Invalid Fractal sequence status", kind="other")
        receipt: dict[str, Any] = {"sequence_id": sequence_id}
        if data.get("status") in {"queued", "processing", "completed", "completed_with_errors",
                                  "failed", "cancelled", "incomplete", "paused", "stopped"}:
            receipt["status"] = data["status"]
        for key in ("request_hash", "recipe_hash", "render_identity"):
            if self._fractal_sha(data.get(key)):
                receipt[key] = data[key]
        for key in ("source_width", "source_height", "output_width", "output_height", "frame_count", "width", "height"):
            if type(data.get(key)) is int and data[key] >= 0:
                receipt[key] = data[key]
        for key in ("published_cursor", "frames_pending", "frames_queued", "frames_processing",
                    "frames_completed", "frames_failed", "current_frame_index", "attempt_revision"):
            if type(data.get(key)) is int and data[key] >= 0:
                receipt[key] = data[key]
        if type(data.get("attempt_id")) is str and re.fullmatch(r"attempt_[0-9a-f]{32}", data["attempt_id"]):
            receipt["attempt_id"] = data["attempt_id"]
        for key in ("frame_rate", "start_time", "end_time"):
            value = data.get(key)
            if isinstance(value, dict) and set(value) == {"num", "den"}:
                if key == "frame_rate" and all(type(value[k]) is int and value[k] > 0 for k in value):
                    receipt[key] = dict(value)
                elif key != "frame_rate" and all(type(value[k]) is str and re.fullmatch(r"[0-9]{1,32}", value[k]) for k in value) and int(value["den"]) > 0:
                    receipt[key] = dict(value)
        attempt = self._fractal_attempt(data.get("folder_export"))
        if attempt:
            receipt["folder_export"] = attempt
        if isinstance(data.get("publication_attempts"), list):
            receipt["publication_attempts"] = [row for raw in data["publication_attempts"][:8]
                                               if (row := self._fractal_attempt(raw))]
        output = data.get("output")
        if isinstance(output, dict) and output.get("projection") in {"equirectangular", "fulldome", "fulldome_angular"}:
            projected = {"projection": output["projection"]}
            for key in ("diameter", "fov_deg", "pan", "tilt", "roll"):
                value = output.get(key)
                if type(value) in (int, float) and not isinstance(value, bool) and math.isfinite(value):
                    projected[key] = value
            receipt["output"] = projected
        receipt.update(_native_sequence_fields(data))
        destination = data.get("destination_intent")
        if _native_folder_intent(destination):
            receipt["destination_intent"] = {"format": destination["format"],
                                             "quality_if_jpg": destination.get("quality_if_jpg")}
        return receipt

    @classmethod
    def _fractal_attempt(cls, data: Any) -> dict[str, Any]:
        if not isinstance(data, dict) or type(data.get("attempt_id")) is not str or not re.fullmatch(r"attempt_[0-9a-f]{32}", data["attempt_id"]):
            return {}
        out = {"attempt_id": data["attempt_id"]}
        for key in ("attempt_revision", "frames_completed", "frames_failed", "quality_if_jpg"):
            if type(data.get(key)) is int and data[key] >= 0:
                out[key] = data[key]
        for key in ("status", "reason", "format"):
            if type(data.get(key)) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", data[key]):
                out[key] = data[key]
        if cls._fractal_sha(data.get("transaction_fingerprint")):
            out["transaction_fingerprint"] = data["transaction_fingerprint"]
        if type(data.get("destination_available")) is bool:
            out["destination_available"] = data["destination_available"]
        observation = _native_observation(data.get("observation"))
        if observation is not None:
            out["observation"] = observation
        return out

    def _fractal_export_args(self, args: Mapping[str, Any], *, submit: bool) -> tuple[str, dict[str, Any]]:
        required = {"sequence_id", "destination_folder", "format"}
        if submit:
            required.add("transaction_fingerprint")
        if not isinstance(args, Mapping) or not required <= set(args) <= required | {"quality_if_jpg"}:
            raise HextileClientError("Expected a closed Fractal folder export", kind="other", status_code=422)
        sequence_id = args["sequence_id"]
        if type(sequence_id) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sequence_id) is None:
            raise HextileClientError("Expected a known Fractal sequence id", kind="other", status_code=422)
        encoding = args["format"]
        quality = args.get("quality_if_jpg")
        if encoding not in {"PNG", "JPG"} or (encoding == "JPG") != (type(quality) is int and 1 <= quality <= 100):
            raise HextileClientError("Invalid Fractal folder encoding", kind="other", status_code=422)
        if encoding == "PNG" and "quality_if_jpg" in args:
            raise HextileClientError("PNG export omits quality_if_jpg", kind="other", status_code=422)
        body = {"destination_folder": args["destination_folder"], "format": encoding}
        if quality is not None:
            body["quality_if_jpg"] = quality
        if submit:
            if self._fractal_sha(args.get("transaction_fingerprint")) is None:
                raise HextileClientError("Export requires the preflight transaction_fingerprint", kind="other", status_code=422)
            body["transaction_fingerprint"] = args["transaction_fingerprint"]
        return sequence_id, body

    def _fractal_export_receipt(self, data: Any, sequence_id: str) -> dict[str, Any]:
        if not isinstance(data, dict) or data.get("sequence_id") != sequence_id or self._fractal_sha(data.get("transaction_fingerprint")) is None:
            raise HextileClientError("Fractal export acknowledgement unknown. Read the known sequence and attempt; do not repost.",
                                     kind="fractal_sequence_outcome_unknown",
                                     receipt={"sequence_id": sequence_id, "status": "unknown"})
        receipt = {
            "sequence_id": sequence_id,
            "transaction_fingerprint": data["transaction_fingerprint"],
        }
        if type(data.get("attempt_id")) is str and re.fullmatch(r"attempt_[0-9a-f]{32}", data["attempt_id"]):
            receipt["attempt_id"] = data["attempt_id"]
        if type(data.get("status")) is str:
            receipt["status"] = data["status"]
        if type(data.get("attempt_revision")) is int and data["attempt_revision"] >= 0:
            receipt["attempt_revision"] = data["attempt_revision"]
        if self._fractal_sha(data.get("recipe_hash")):
            receipt["recipe_hash"] = data["recipe_hash"]
        return receipt

    def preflight_fractal_sequence_export(self, args: Mapping[str, Any]) -> dict[str, Any]:
        sequence_id, body = self._fractal_export_args(args, submit=False)
        try:
            data = self.post_json(f"/api/fractal/sequences/{sequence_id}/export/preflight", body)
        except HextileClientError as exc:
            raise self._fractal_sequence_error(exc, uncertain=False) from exc
        return self._fractal_export_receipt(data, sequence_id)

    def export_fractal_sequence(self, args: Mapping[str, Any]) -> dict[str, Any]:
        sequence_id, body = self._fractal_export_args(args, submit=True)
        try:
            data = self.post_json(f"/api/fractal/sequences/{sequence_id}/export", body)
        except HextileClientError as exc:
            if self._fractal_uncertain(exc):
                raise HextileClientError(
                    "Fractal export POST outcome unknown. GET the known sequence and attempt. Do not post again.",
                    status_code=exc.status_code, kind="fractal_sequence_outcome_unknown",
                    receipt={"status": "unknown", "sequence_id": sequence_id},
                ) from exc
            raise self._fractal_sequence_error(exc, uncertain=False) from exc
        except Exception as exc:
            raise HextileClientError("Fractal export outcome unknown. Read the known sequence; do not repost.",
                                     kind="fractal_sequence_outcome_unknown",
                                     receipt={"sequence_id": sequence_id, "status": "unknown"}) from exc
        receipt = self._fractal_export_receipt(data, sequence_id)
        if receipt["transaction_fingerprint"] != body["transaction_fingerprint"]:
            raise HextileClientError("Invalid Fractal export acknowledgement", kind="other")
        return receipt

    def control_fractal_sequence(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(args, Mapping) or "sequence_id" not in args or "action" not in args:
            raise HextileClientError("Expected closed Fractal sequence control", kind="other", status_code=422)
        sequence_id, action = args["sequence_id"], args["action"]
        if (type(sequence_id) is not str or re.fullmatch(r"seq_[0-9a-f]{32}", sequence_id) is None
                or type(action) is not str):
            raise HextileClientError("Expected a known Fractal sequence id", kind="other", status_code=422)
        publication = action in {"cancel_export", "retry_export", "open_folder"}
        if action == "stop" and set(args) == {"sequence_id", "action", "run_id"}:
            if type(args["run_id"]) is not str or re.fullmatch(r"[0-9a-f]{32}", args["run_id"]) is None:
                raise HextileClientError("Stop requires the observed Fractal run_id", kind="other", status_code=422)
            suffix, body = "stop", {"run_id": args["run_id"]}
        elif action == "resume" and set(args) == {"sequence_id", "action"}:
            suffix, body = "resume", None
        elif action == "continue" and set(args) == {"sequence_id", "action", "request", "destination", "inspection_fingerprint"}:
            request = self._fractal_sequence_body(args["request"])
            destination = args["destination"]
            if (not _native_folder_intent(destination)
                    or request.get("destination_intent") is not None
                    and not _same_native_intent(request["destination_intent"], destination)
                    or self._fractal_sha(args["inspection_fingerprint"]) is None):
                raise HextileClientError("Continue requires the exact inspected Fractal intent", kind="other", status_code=422)
            self._require_native_render()
            suffix, body = "continue", {"request": request, "destination": dict(destination),
                                        "inspection_fingerprint": args["inspection_fingerprint"]}
        elif publication:
            if set(args) != {"sequence_id", "action", "attempt_id", "attempt_revision"}:
                raise HextileClientError("Publication control requires the observed attempt id and revision", kind="other", status_code=422)
            if (type(args["attempt_id"]) is not str or re.fullmatch(r"attempt_[0-9a-f]{32}", args["attempt_id"]) is None
                    or type(args["attempt_revision"]) is not int or args["attempt_revision"] < 0):
                raise HextileClientError("Invalid Fractal export attempt", kind="other", status_code=422)
            suffix = {"cancel_export": "export/cancel", "retry_export": "export/retry", "open_folder": "export/open-folder"}[action]
            body = {"attempt_id": args["attempt_id"], "attempt_revision": args["attempt_revision"]}
        else:
            raise HextileClientError("Invalid Fractal sequence control", kind="other", status_code=422)
        try:
            data = self.post_json(f"/api/fractal/sequences/{sequence_id}/{suffix}", body,
                                  timeout=LONG_OPERATION_TIMEOUT_S if action == "continue" else None)
        except HextileClientError as exc:
            if self._fractal_uncertain(exc):
                raise HextileClientError(
                    "Fractal control POST outcome unknown. GET the known sequence before another action.",
                    status_code=exc.status_code, kind="fractal_sequence_outcome_unknown",
                    receipt={"status": "unknown", "sequence_id": sequence_id,
                             **({"inspection_fingerprint": args["inspection_fingerprint"],
                                 "idempotency_key": args["request"]["idempotency_key"]} if action == "continue" else {})},
                ) from exc
            if exc.status_code == 409 and self._fractal_code(exc) == "sequence_run_changed":
                raise HextileClientError("Native Fractal run changed. GET fresh status; never retry Stop without its observed run_id.",
                                         status_code=409, kind="http", receipt={"sequence_id": sequence_id,
                                                                                "code": "sequence_run_changed"}) from exc
            raise self._fractal_sequence_error(exc, uncertain=False) from exc
        if not isinstance(data, dict) or data.get("sequence_id") != sequence_id:
            raise HextileClientError("Fractal control acknowledgement unknown; GET the known sequence",
                                     kind="fractal_sequence_outcome_unknown", status_code=202,
                                     receipt={"sequence_id": sequence_id, "status": "unknown"})
        receipt = {"sequence_id": sequence_id, "action": action}
        if action in {"stop", "resume", "continue"} and data.get("status") not in {
                "queued", "processing", "completed", "completed_with_errors",
                "failed", "cancelled", "incomplete", "paused", "stopped"}:
            raise HextileClientError("Fractal control acknowledgement unknown; GET the known sequence",
                                     kind="fractal_sequence_outcome_unknown", status_code=202,
                                     receipt={"sequence_id": sequence_id, "status": "unknown"})
        if data.get("status") in {"queued", "processing", "completed", "completed_with_errors",
                                  "failed", "cancelled", "incomplete", "paused", "stopped",
                                  "running", "interrupted"}:
            receipt["status"] = data["status"]
        if publication and type(args.get("attempt_id")) is str:
            receipt["attempt_id"] = args["attempt_id"]
            receipt["attempt_revision"] = args["attempt_revision"]
        if action == "stop":
            receipt["run_id"] = args["run_id"]
        if action == "continue":
            run_id = data.get("run_id")
            if run_id is not None and (type(run_id) is not str or re.fullmatch(r"[0-9a-f]{32}", run_id) is None):
                raise HextileClientError("Fractal Continue acknowledgement unknown; GET the known sequence",
                                         kind="fractal_sequence_outcome_unknown", status_code=202,
                                         receipt={"sequence_id": sequence_id, "status": "unknown"})
            receipt["run_id"] = run_id
        return receipt

    # ── Shader output tools ─────────────────────────────────────────────

    def _shader_output_post(self, operation: str, args: Mapping[str, Any], path: str) -> dict:
        _shader_output_args(operation, args)
        route = args.get("render_route") if isinstance(args.get("render_route"), Mapping) else None
        reframe = operation == "preflight" and args["output"].get("projection") == "reframe"
        if (reframe or (operation in {"preflight", "still"} and args.get("profile") == "shader-raster-still/1")
                or operation == "preflight" and (args.get("allow_unpreviewed_revision") is True
                    or args.get("profile") == "shader-linear-rgba-exr/1"
                    and args["output"].get("projection", "equirectangular") != "equirectangular")
                or operation == "preflight" and ({"preserve_360", "raster_policy"} & args.get("output", {}).keys())
                or route is not None):
            self._require_native_render(still_profile=args.get("profile") if operation in {"preflight", "still"} else None,
                preservation=_dome_preservation(args.get("output", {})),
                raster_policy="raster_policy" in args.get("output", {}),
                render_route=route, reframe=reframe, reframe_direct=_reframe_direct(args.get("output", {})))
        try:
            headers = {}
            if operation in {"preflight", "still"}:
                headers.update(_SHADER_DIAGNOSTICS_HEADERS)
            if operation in {"preview", "preflight"}:
                headers.update(_SHADER_SHARING_HEADERS)
            options = {"headers": headers} if headers else {}
            result = self._shader_request("POST", path, dict(args), timeout=LONG_OPERATION_TIMEOUT_S, **options)
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError(
                    "Shader output outcome unknown; inspect the original request_id without reposting.",
                    kind="shader_output_outcome_unknown", receipt=_shader_uncertain_output(operation, args)) from exc
            raise
        return _shader_output_receipt(operation, args, result, mutation=True)

    def request_shader_preview(self, args: Mapping[str, Any]) -> dict:
        _shader_output_args("preview", args)
        self._require_native_render(preview_inspector=True, shader_recovery='saved_sequence' in args,
            preservation=_dome_preservation(args.get("output", {})),
            raster_policy="raster_policy" in args.get("output", {}),
            render_route=args.get("render_route") if isinstance(args.get("render_route"), Mapping) else None,
            reframe=args["output"].get("projection") == "reframe", reframe_direct=_reframe_direct(args.get("output", {})))
        return self._shader_output_post("preview", args, "/api/shaders/agent-operations/output/preview")

    def capture_shader_sequence_input(self, args: Mapping[str, Any]) -> dict:
        _shader_output_args('sequence_input', args)
        self._require_native_render(sequence_inputs=True)
        return self._shader_output_post('sequence_input', args, '/api/shaders/agent-operations/output/sequence-input')

    def preflight_shader_still(self, args: Mapping[str, Any]) -> dict:
        return self._shader_output_post("preflight", args, "/api/shaders/agent-operations/output/still/preflight")

    def export_shader_still(self, args: Mapping[str, Any]) -> dict:
        return self._shader_output_post("still", args, "/api/shaders/agent-operations/output/still")

    def get_shader_preview(self, args: Mapping[str, Any]) -> dict | bytes:
        _shader_output_args("get_preview", args)
        params = {"origin": args["shader"]["origin"], "shader_id": args["shader"]["shaderId"],
                  "project_context_witness": args["project_context_witness"]}
        if args.get("image") is True:
            return self.request_shader_preview_image(args["request_id"], params)
        return _shader_output_receipt("get_preview", args,
            self._shader_request("GET", "/api/shaders/agent-operations/output/preview/" + args["request_id"],
                              params=params))

    def release_shader_preview(self, args: Mapping[str, Any]) -> dict:
        _shader_output_args("release_preview", args)
        return _shader_output_receipt("release_preview", args,
            self._shader_request("DELETE", "/api/shaders/agent-operations/output/preview/" + args["request_id"],
                              {key: args[key] for key in ("shader", "project_context_witness")}), mutation=True)

    def get_shader_output_job(self, args: Mapping[str, Any], *, timeout: Optional[float] = None) -> dict:
        _shader_output_args("get_job", args)
        return _shader_output_receipt("get_job", args, self._shader_request("GET", "/api/shaders/agent-operations/output/jobs/" + args["request_id"],
            headers=_SHADER_DIAGNOSTICS_HEADERS, timeout=timeout,
            params={"profile": args["profile"], "origin": args["shader"]["origin"],
                    "shader_id": args["shader"]["shaderId"],
                    "project_context_witness": args["project_context_witness"]}))

    def stop_shader_output_job(self, args: Mapping[str, Any]) -> dict:
        _shader_output_args("stop_job", args)
        try:
            return _shader_output_receipt("stop_job", args,
                self._shader_request("POST", "/api/shaders/agent-operations/output/jobs/" + args["request_id"] + "/stop",
                    {key: args[key] for key in ("shader", "project_context_witness", "profile")},
                    headers=_SHADER_DIAGNOSTICS_HEADERS), mutation=True)
        except HextileClientError as exc:
            if exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500 \
                    or exc.kind == "other" and 200 <= exc.status_code < 300:
                raise HextileClientError("Shader output stop outcome unknown; read the original job status.",
                    kind="shader_output_outcome_unknown", receipt=_shader_uncertain_output("stop_job", args)) from exc
            raise

    def export_shader_bundle(self, args: Mapping[str, Any]) -> dict:
        return self._shader_export("bundle", args)

    def export_shader_to_project(self, args: Mapping[str, Any]) -> dict:
        return self._shader_export("project", args)

    def _shader_export(self, operation: str, args: Mapping[str, Any]) -> dict:
        """The receipt of a file that is done soon, otherwise the running job. With sizes_only nothing is written."""
        _shader_output_args(operation, args)
        if args.get("sizes_only"):
            return _checked_export_sizes(self._transfer_request("POST", "output/" + operation, args))
        try:
            result = self._transfer_request("POST", "output/" + operation, args)
            if type(result) is dict and "operation" in result:
                return _with_follow_up(args, _checked_export_status(args, result))
            return _shader_output_receipt(operation, args, result)
        except HextileClientError as exc:
            if _transfer_uncertain(exc):
                raise HextileClientError("Shader export outcome unknown; read it with next_action.",
                    kind="shader_output_outcome_unknown", receipt=_shader_uncertain_output(operation, args)) from exc
            raise

    def _transfer_request(self, method: str, path: str, body: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> Any:
        """An export or import, or its job."""
        try:
            return self.request_json(method, "/api/shaders/agent-operations/" + path, body and dict(body),
                                     headers=_SHADER_SHARING_HEADERS,
                                     timeout=LONG_OPERATION_TIMEOUT_S if method == "POST" else None, **kwargs)
        except HextileClientError as exc:
            if exc.kind == "http" and exc.status_code is not None and exc.status_code < 500:
                _raise_transfer_refusal(exc)
            raise

    # ── Audio (T8g.1) ───────────────────────────────────────────────────

    @staticmethod
    def _audio_failure(exc: HextileClientError, request_id: Optional[str] = None, recovery: str = "") -> HextileClientError:
        """A typed native refusal passes through with its bounded details; a lost write reply is Unknown."""
        if exc.kind == "http" and exc.status_code is not None and exc.status_code < 500:
            try:
                _raise_plain_refusal(exc)
            except HextileClientError as typed:
                details = _audio_details(exc)
                if details is not None and typed.receipt is not None and "code" in typed.receipt:
                    typed.receipt["details"] = details
                return typed
        if request_id is None:
            return exc
        # Native admits the request_id before work and replays it, so the same payload may be resent.
        return HextileClientError(recovery, status_code=exc.status_code, kind="audio_outcome_unknown",
                                  receipt={"request_id": request_id}, code="audio_outcome_unknown",
                                  next_step=_AUDIO_UNKNOWN_STEP)

    def _audio_write(self, path: str, body: dict, recovery: str, check: Callable[[Any], dict]) -> dict:
        try:
            result = self.request_json("POST", path, body)
        except HextileClientError as exc:
            raise self._audio_failure(exc, body["request_id"], recovery + " Do not resend under a new id.") from exc
        try:
            return check(result)
        except HextileClientError as exc:
            raise HextileClientError(str(exc), status_code=exc.status_code, kind="audio_outcome_unknown",
                                     receipt={"request_id": body["request_id"]}, code="audio_outcome_unknown",
                                     next_step=_AUDIO_UNKNOWN_STEP) from exc

    def _audio_read(self, method: str, path: str, params: Optional[dict] = None, **kwargs: Any) -> Any:
        try:
            return self.request_json(method, path, params=params, max_bytes=65536, **kwargs)
        except HextileClientError as exc:
            raise self._audio_failure(exc) from exc

    def get_shader_audio(self, args: Mapping[str, Any]) -> dict:
        step = ("Pass shader, project_context_witness and selector tracks, signals or set_suggestion "
                "(set_suggestion needs track_id); follow next_cursor exactly.")
        checked = _audio_closed("Expected shader_get_audio arguments", args, {"shader", "project_context_witness"},
                                {"selector", "cursor", "limit", "track_id", "signal_id"}, step)
        _native_shader_args("state", {"shader": checked["shader"],
                                      "project_context_witness": checked["project_context_witness"]})
        selector, limit, cursor = checked.get("selector", "tracks"), checked.get("limit", 20), checked.get("cursor")
        if selector not in {"tracks", "signals", "set_suggestion"}:
            raise _audio_refused("shader_get_audio: selector must be tracks, signals or set_suggestion", step)
        if type(limit) is not int or not 1 <= limit <= 50:
            raise _audio_refused("shader_get_audio: limit must be an integer from 1 to 50", step)
        if cursor is not None and (type(cursor) is not str or not 1 <= len(cursor) <= 160):
            raise _audio_refused("shader_get_audio: cursor must be next_cursor exactly as returned", step)
        if selector == "set_suggestion" and ("track_id" not in checked or {"cursor", "signal_id"} & set(checked)):
            raise _audio_refused("shader_get_audio: set_suggestion takes track_id and no cursor or signal_id", step)
        if selector == "tracks" and "signal_id" in checked:
            raise _audio_refused("shader_get_audio: signal_id filters selector signals only", step)
        params = {"origin": checked["shader"]["origin"], "shader_id": checked["shader"]["shaderId"],
                  "project_context_witness": checked["project_context_witness"], "selector": selector, "limit": limit,
                  **{key: checked[key] for key in ("cursor", "track_id", "signal_id") if key in checked}}
        result = self._audio_read("GET", "/api/shaders/agent-operations/audio", params,
                                  too_large_code="audio_page_too_large")
        return _audio_page(result, checked, selector, limit)

    def edit_shader_audio(self, args: Mapping[str, Any]) -> dict:
        step = ("Pass request_id, the owner witness shader_get_audio returns and one closed command: attach_track, "
                "set_track, replace_track, remove_track, create_signal, edit_signal, create_set or remove_signal.")
        body = _audio_owner_request("Expected shader_edit_audio arguments", args, {"command"}, step)
        raw = body["command"]
        if isinstance(raw, Mapping) and (
                {"label", "monitor_mute", "spectrum_history"} & raw.keys()
                or type(raw.get("timeline_start")) in {dict, list, int, float}
                or type(raw.get("specs")) is list and any(
                    isinstance(spec, Mapping) and "label" in spec for spec in raw["specs"])):
            raise _shader_format_refusal()
        body["schema"] = 2
        command = _audio_variant("Audio command", raw, "command", _AUDIO_COMMANDS, step)
        if command["command"] == "create_set":
            specs = command["specs"]
            if type(specs) is not list or len(specs) != 4:
                raise _audio_refused("Audio command: create_set takes exactly four specs", step)
            command["specs"] = [_audio_closed("Audio create_set spec", spec, {"receipt_id", "alias", *_AUDIO_SHAPING},
                                              set(), step) for spec in specs]
        body["command"] = command
        shader = {"origin": body["owner"]["origin"], "shaderId": body["owner"]["shader_id"]}

        def check(value: Any) -> dict:
            reply = _audio_reply(value, _AUDIO_EDIT, "edit reply", schema=2)
            receipt, state = reply.get("receipt"), reply.get("state")
            if (reply.get("request_id") != body["request_id"] or reply.get("operation") != "shader_edit_audio"
                    or reply.get("shader") != shader or type(receipt) is not dict
                    or set(receipt) - _AUDIO_EDIT_RECEIPT or receipt.get("command") != command["command"]
                    # Saved/unmounted targets autosave and hand the next base; a mounted draft is applied, unsaved.
                    or not (state == "saved" and reply.get("save") in {"saved", "unchanged"}
                            and _reply_base(reply.get("base"))
                            or state == "applied" and not {"save", "base"} & set(reply))):
                raise HextileClientError("Malformed Audio edit reply", kind="other")
            return reply

        return self._audio_write("/api/shaders/agent-operations/audio/edits", body,
                                 "Audio edit outcome unknown; call shader_get_operation with scope asset, the Shader "
                                 "and the original request_id.", check)

    def prepare_audio_resource(self, args: Mapping[str, Any]) -> dict:
        step = ("Pass request_id, the owner witness from shader_get_audio and source {kind:\"local_file\", path} "
                "or {kind:\"retained\", resource_id}.")
        body = _audio_owner_request("Expected audio_prepare_resource arguments", args, {"source"}, step)
        body["source"] = _audio_variant("Audio source", body["source"], "kind", _AUDIO_SOURCES, step)
        return self._audio_write("/api/audio/resources/prepare", body, _AUDIO_PREPARE_UNKNOWN,
                                 lambda value: _audio_receipt(value, body["request_id"]))

    def prepare_audio_analysis(self, args: Mapping[str, Any]) -> dict:
        step = "Pass request_id, owner, resource_id from a ready resource receipt, profile_id and a new demand_id."
        body = _audio_owner_request("Expected audio_prepare_analysis arguments", args,
                                    {"resource_id", "profile_id", "demand_id"}, step)
        return self._audio_write("/api/audio/analysis/prepare", body, _AUDIO_PREPARE_UNKNOWN,
                                 lambda value: _audio_receipt(value, body["request_id"]))

    def prepare_audio_signal(self, args: Mapping[str, Any]) -> dict:
        step = "Pass request_id, owner, demand_id and the complete signal_spec, then read audio_get_preparation."
        body = _audio_owner_request("Expected audio_prepare_signal arguments", args, {"signal_spec", "demand_id"}, step)
        body["signal_spec"] = _audio_signal_spec(body["signal_spec"])
        return self._audio_write("/api/audio/signals/prepare", body, _AUDIO_PREPARE_UNKNOWN,
                                 lambda value: _audio_receipt(value, body["request_id"]))

    def audio_preparation(self, receipt: Any, *, release: bool = False, timeout: Optional[float] = None) -> dict:
        """Status (GET) or release (DELETE) of one issued receipt by receipt_id or original request_id."""
        if type(receipt) is not str or _AUDIO_REF.fullmatch(receipt) is None:
            raise _audio_refused("receipt must be a receipt_id or the original request_id",
                                 "Pass receipt_id from a preparation reply, or its original request_id.")
        result = self._audio_read("DELETE" if release else "GET", "/api/audio/preparations/" + receipt,
                                  timeout=timeout, too_large_code="audio_receipt_too_large")
        return _audio_receipt(result)

    def read_audio_preview(self, args: Mapping[str, Any]) -> dict:
        step = ("Pass receipt and kind with exactly that variant's fields: waveform start_sample, end_sample, "
                "max_points; spectrum center_sample; data start, end, max_points.")
        request = _audio_variant("Expected audio_read_preview arguments", args, "kind", _AUDIO_PREVIEWS, step)
        if "max_points" in request:
            _audio_budget(request["max_points"], "max_points")
        params = {key: f"{value['num']}/{value['den']}" if key in {"start", "end"} else value
                  for key, value in request.items() if key != "receipt"}
        result = self._audio_read("GET", f"/api/audio/preparations/{request['receipt']}/preview", params,
                                  too_large_code="audio_preview_too_large")
        reply = _audio_reply(result, _AUDIO_PREVIEW_REPLIES[request["kind"]], "preview reply")
        rows = reply.get("powers" if request["kind"] == "spectrum" else "buckets")
        if (set(reply) != _AUDIO_PREVIEW_REPLIES[request["kind"]] or type(rows) is not list
                or len(rows) > (1025 if request["kind"] == "spectrum" else request["max_points"])):
            raise HextileClientError("Malformed Audio preview reply", kind="other")
        return reply

    def read_audio_signal(self, args: Mapping[str, Any]) -> dict:
        step = ("Pass owner, the ready curve_handle from audio_get_preparation and selector "
                "{kind:\"time\", time} or {kind:\"window\", start, end, max_samples}.")
        body = _audio_owner_request("Expected audio_read_signal arguments", args, {"curve_handle", "selector"}, step,
                                    write=False)
        selector = body["selector"] = _audio_variant("Audio selector", body["selector"], "kind", _AUDIO_SELECTORS, step)
        if selector["kind"] == "window":
            _audio_budget(selector["max_samples"], "max_samples")
        try:
            result = self.request_json("POST", "/api/audio/signals/read", body)
        except HextileClientError as exc:
            raise self._audio_failure(exc) from exc
        keys = _AUDIO_SIGNAL_REPLIES[selector["kind"]]
        if selector["kind"] == "time" and type(result) is dict and "values" in result:
            keys = keys | {"values", "peaks"}  # a Spectrum frame also carries every band level (and peaks or null)
        reply = _audio_reply(result, keys, "signal read")
        if set(reply) != keys or (selector["kind"] == "time" and "values" in keys and not _audio_frame_ok(reply)) or (
                reply.get("state") != "ready" if selector["kind"] == "time" else
                type(reply.get("rows")) is not list or type(reply.get("neighbors")) is not list
                or len(reply["rows"]) + len(reply["neighbors"]) > selector["max_samples"]):
            raise HextileClientError("Malformed Audio signal read", kind="other")
        return reply

    # ── internals ───────────────────────────────────────────────────────

    def _url(self, path: str) -> str:
        if self.follow_record:
            resolved = self._refresh_endpoint()
            if resolved.status != "ok" or not resolved.base:
                raise HextileClientError(
                    _ENDPOINT_MESSAGES.get(resolved.status, _ENDPOINT_MESSAGES[ENDPOINT_UNVERIFIED]),
                    kind=resolved.status,
                )
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if not path.startswith("/"):
            path = "/" + path
        return self.base_url + path


_DEFAULT_NEXT_STEP = {
    ("authority", "Current Shader writer is required"):
        "Open it first with shader_open_asset, or render the mounted Shader.",
}


def _shader_input_next_step(value: Any) -> dict[str, Any] | None:
    """The next_step of a Shader input refusal: a sentence, a tool call, a question or an instruction."""
    def text(item: Any) -> str | None:
        if type(item) is not str or not item.strip() or "\n" in item or len(item) > 300:
            return None
        return item
    if value is None:
        return None
    if type(value) is str:
        return text(value)
    if type(value) is not dict:
        return None
    if set(value) == {"tool", "arguments"}:
        tool, arguments = value["tool"], value["arguments"]
        if (type(tool) is str and _REFUSAL_CODE.fullmatch(tool) is not None
                and type(arguments) is dict
                and len(json.dumps(arguments, ensure_ascii=False, allow_nan=False).encode("utf-8")) <= 4096):
            return {"tool": tool, "arguments": arguments}
        return None
    if set(value) == {"ask"}:
        answer = text(value["ask"])
        return {"ask": answer} if answer else None
    if set(value) == {"do"}:
        instruction = text(value["do"])
        return {"do": instruction} if instruction else None
    return None


def _shader_input_now(value: Any) -> dict[str, Any] | None:
    return value if _valid_input_row(value) else None


def _raise_sequence_folder_refusal(exc: HextileClientError) -> None:
    """A sequence folder refusal: code, message and a structured next_step."""
    if exc.kind != "http" or exc.status_code is None or not 400 <= exc.status_code < 500:
        raise exc
    try:
        parsed = json.loads(exc.body or "")
    except (ValueError, TypeError):
        raise exc
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    if not isinstance(detail, dict):
        raise exc
    code, message = detail.get("code"), detail.get("message")
    if (type(code) is not str or _REFUSAL_CODE.fullmatch(code) is None
            or type(message) is not str or not message.strip() or "\n" in message or len(message) > 300):
        raise exc
    receipt: dict[str, Any] = {"code": code, "message": message,
                              "next_step": _shader_input_next_step(detail.get("next_step"))}
    raise HextileClientError(message, status_code=exc.status_code, kind="http", receipt=receipt) from exc


def _raise_shader_input_refusal(exc: HextileClientError) -> None:
    """A Shader input refusal: code, message, structured next_step and the current input."""
    if exc.kind != "http" or exc.status_code is None or not 400 <= exc.status_code < 500:
        raise exc
    try:
        parsed = json.loads(exc.body or "")
    except (ValueError, TypeError):
        raise exc
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    if not isinstance(detail, dict):
        raise exc
    code, message = detail.get("code"), detail.get("message")
    if code == "shader_needs_workshop":
        _raise_plain_refusal(exc)
    if (type(code) is not str or _REFUSAL_CODE.fullmatch(code) is None
            or type(message) is not str or not message.strip() or "\n" in message or len(message) > 300):
        raise exc
    receipt: dict[str, Any] = {"code": code, "message": message, "next_step": _shader_input_next_step(detail.get("next_step"))}
    now = _shader_input_now(detail.get("now"))
    if now is not None:
        receipt["now"] = now
    raise HextileClientError(message, status_code=exc.status_code, kind="http", receipt=receipt) from exc


# What to do about sharing refusals the app sends without words.
_TRANSFER_REFUSALS = {
    "destination_exists": ("A file with that name is already there.", "Choose another file name in output_path."),
    "invalid_output_name": ("That file name cannot be used.",
                            "End the name in .hexshader and leave out < > : \" / \\ | ? *."),
    "invalid_output_path": ("That folder cannot be used.", "Give an absolute path in a folder that exists."),
    "bundle_provenance_changed": ("The Presets or credits are not the saved ones.",
                                  "Leave out expected_presets and expected_provenance_hash, and use a new request_id."),
    "missing_destination_project": ("No Project is open.",
                                    "Pass destination_project, the Project's absolute folder. Ask the person for it."),
    "project_target_unavailable": ("That Project folder cannot be used.",
                                   "Ask the person for the absolute folder of a Project they can write to."),
    "invalid_bundle_path": ("input_path is not an absolute path of a .hexshader file.",
                            "Ask the person for the full path of the file."),
    "bundle_unavailable": ("There is no file at that path.", "Ask the person where the file is."),
}


def _raise_transfer_refusal(exc: HextileClientError) -> None:
    """An export or import refusal: code, message, next_step and the clip choices that can be made."""
    try:
        detail = json.loads(exc.body or "")["detail"]
        code, message = detail["code"], detail.get("message")
        known = _TRANSFER_REFUSALS.get(code, (None, None))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise exc from None
    message = message if type(message) is str and message.strip() else known[0]
    if (type(code) is not str or _REFUSAL_CODE.fullmatch(code) is None or message is None
            or code in ("unsupported_version", "shader_library_needs_update")):
        _raise_plain_refusal(exc, shader_format=True)
    receipt = {"code": code, "message": message[:2000],
               "next_step": _shader_input_next_step(detail.get("next_step")) or known[1]}
    if detail.get("choices") and _valid_clip_choices(detail["choices"]):
        receipt["choices"] = detail["choices"]
    raise HextileClientError(receipt["message"], status_code=exc.status_code, kind="http", receipt=receipt) from exc


def _transfer_uncertain(exc: HextileClientError) -> bool:
    return (exc.kind == "app_down" or exc.status_code is None or exc.status_code >= 500
            or exc.kind == "other" and 200 <= exc.status_code < 300)


def _with_follow_up(args: Mapping[str, Any], status: dict) -> dict:
    return {**status, "next_step": _transfer_status_action(args)} if status["state"] == "running" else status


def _raise_plain_refusal(exc: HextileClientError, *, shader_format: bool = False) -> None:
    """A {code, message, next_step} body is the refusal. Anything else stays the raw HTTP error."""
    if exc.kind != "http":
        raise exc
    try:
        parsed = json.loads(exc.body or "")
    except (ValueError, TypeError):
        raise exc
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    if not isinstance(detail, dict):
        raise exc
    if detail.get("code") == "shader_needs_workshop":
        message = _refusal_text(detail.get("message"), 500)
        step = _refusal_text(detail.get("next_step"), 500) or "Ask the user to open the Shader Workshop, then try again."
        if message:
            receipt = {"code": "shader_needs_workshop", "message": message, "next_step": step}
            raise HextileClientError(message, status_code=exc.status_code, kind="http",
                                     receipt=receipt, next_step=step) from exc
    guidance = _shader_guided_refusal(detail)
    if guidance is not None:
        raise HextileClientError(guidance["message"], status_code=exc.status_code,
                                 kind="http", receipt=guidance) from exc
    code, message, next_step = detail.get("code"), detail.get("message"), detail.get("next_step")
    if shader_format and code == "unsupported_version":
        raise _shader_format_refusal() from exc
    if shader_format and code == "shader_library_needs_update" and next_step is None:
        next_step = "Ask the user to start the update in Settings > Storage."
    if next_step is None and type(code) is str:
        next_step = _DEFAULT_NEXT_STEP.get((code, message))
    if (type(code) is not str or _REFUSAL_CODE.fullmatch(code) is None
            or type(message) is not str or not message.strip() or "\n" in message or len(message) > 300
            or type(next_step) is not str or not next_step.strip() or "\n" in next_step or len(next_step) > 300):
        raise exc
    receipt = {"code": code, "message": message, "next_step": next_step}
    raise HextileClientError(message, status_code=exc.status_code, kind="http", receipt=receipt) from exc


def _made_by_fields(value: Any) -> Optional[dict[str, Any]]:
    """Which tool made a sequence and from what; Convert's settings too (detail reads only), to send again changed."""
    if not isinstance(value, Mapping) or type(value.get("pipeline")) is not str:
        return None
    public: dict[str, Any] = {key: value[key] for key in ("pipeline", "request_id") if type(value.get(key)) is str}
    rows = value.get("sources") if isinstance(value.get("sources"), list) else []
    pointers = [row["pointer"] for row in rows if isinstance(row, Mapping) and isinstance(row.get("pointer"), Mapping)]
    public["sources"] = [{key: pointer[key] for key in ("sequence_id", "render_id", "node_id")
                          if type(pointer.get(key)) is str and len(pointer[key]) <= 128} for pointer in pointers[:16]]
    if value["pipeline"] == "convert" and isinstance(value.get("settings"), Mapping):
        public["settings"] = dict(value["settings"])
    return public


def error_payload(exc: BaseException) -> dict[str, Any]:
    """Stable tool-result shaped error for MCP content."""
    if isinstance(exc, HextileClientError):
        payload: dict[str, Any] = {
            "ok": False,
            "error": str(exc),
            "kind": exc.kind,
            "status_code": exc.status_code,
        }
        if exc.kind == "capability":
            payload["code"] = "batch_unavailable"
        if exc.receipt is not None:
            payload["receipt"] = exc.receipt
            plain = exc.receipt
            fields = {"code", "message", "next_step"}
            if fields <= set(plain) <= fields | {"diagnostic", "route_discovery", "checks",
                                                 "request_id", "project_context_witness", "details", "now",
                                                 "choices"}:
                payload["code"] = plain["code"]
                payload["message"] = plain["message"]
                payload["next_step"] = plain["next_step"]
                payload["error"] = plain["message"]
                if plain["next_step"] is None:
                    del payload["next_step"]
        if exc.code is not None:
            payload["code"] = exc.code
            payload["message"] = str(exc)
        if exc.next_step is not None:
            payload["next_step"] = exc.next_step
        return payload
    return {"ok": False, "error": str(exc), "kind": "other"}
