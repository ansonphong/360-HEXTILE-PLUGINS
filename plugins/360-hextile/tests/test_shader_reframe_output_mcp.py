"""Static Shader Reframe MCP contract: schemas, client bounds, peer gate and bounded projections.

No live APP: the APP side is a fake reply. The render-tool Reframe lives in test_reframe_mcp.py.
"""
from copy import deepcopy
from pathlib import Path
import sys

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
import hextile_client as client  # noqa: E402
import hextile_mcp as server  # noqa: E402

DIGEST = "sha256:" + "a" * 64
REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"
SHADER = dict(origin="user", shaderId="saved")
BASE = dict(kind="saved", working_revision=1, document_hash=DIGEST, source_hash=DIGEST)
INTENT = dict(projection="reframe", camera_id="cam-b", width=1080, height=1920, fit="keep_fov")
POSE = dict(pan=-30.0, tilt=10.0, roll=0.0, fov=8.0, projection="gnomonic", frame=dict(width=1920, height=1080))
BLOCK = dict(profile="shader-reframe/1", camera_id="cam-b", camera_name="Camera B", width=1080, height=1920,
             fit="keep_fov", pose=POSE, output_fov=4.5, source=dict(width=16384, height=8192),
             softness=dict(source_width=16384, source_height=8192))
SUMMARY = dict(camera_id="cam-b", camera_name="Camera B", width=1080, height=1920, fit="keep_fov",
               first_pose=POSE, output_fov_range=[4.5, 4.5], source=BLOCK["source"], softness=BLOCK["softness"])
REFRAME_PEER = dict(contract="native-render/1", sequences={}, stills={"shader-raster-still/1": {},
                    "shader-linear-rgba-exr/1": {}}, shader_preview=dict(profile="shader-export-preview/2"),
                    shader_reframe_output=dict(profile="shader-reframe/1"))


def _tool(name):
    return next(tool for tool in server.SHADER_EXTENSION_TOOLS + server.TOOLS if tool["name"] == name)


def _still_args(output, profile="shader-raster-still/1"):
    return dict(shader=SHADER, project_context_witness="w", request_id=REQUEST_ID, studio_surface_id="surface",
                base=BASE, profile=profile, output=output)


def _raster(**patch):
    return {**INTENT, "encoding": "png", "output_path": "D:/reframe.png", **patch}


def _exr(**patch):
    return {**INTENT, "output_path": "D:/reframe.exr", **patch}


def _sequence(**patch):
    body = dict(shader_ref=dict(origin="user", id="saved"), project_context_witness="w",
                working_revision=1, document_hash=DIGEST, source_hash=DIGEST, idempotency_key="original",
                name="Reframe", frame_rate=dict(num=30, den=1), frame_count=30,
                start_time=dict(num="0", den="1"), end_time=dict(num="1", den="1"),
                width=1080, height=1920, seed=0, output=dict(INTENT),
                folder_export=dict(destination_folder="D:/frames", format="PNG", quality_if_jpg=None))
    body.update(patch)
    return body


def _api(monkeypatch, reply, native=REFRAME_PEER):
    api = client.Client()
    sent = []
    monkeypatch.setattr(api, "get_capabilities", lambda: dict(native_render=native))

    def request(method, path, body=None, **kwargs):
        sent.append((method, path, body))
        return reply(body) if callable(reply) else reply
    monkeypatch.setattr(api, "request_json", request)
    monkeypatch.setattr(api, "post_json", lambda path, body, **kwargs: request("POST", path, body))
    monkeypatch.setattr(api, "get_json", lambda path, **kwargs: request("GET", path, None))
    return api, sent


# ── Request shapes: explicit camera, missing camera, pose and video refusals ───────────────────

@pytest.mark.parametrize("profile,output", [("shader-raster-still/1", _raster()),
                                            ("shader-linear-rgba-exr/1", _exr())])
def test_still_explicit_camera_passes_schema_and_client(profile, output):
    jsonschema.validate(_still_args(output, profile), _tool("shader_preflight_still_export")["inputSchema"])
    valid = client._valid_raster_still_output if profile == "shader-raster-still/1" else client._valid_linear_exr_output
    assert valid(output)
    assert valid({**output, "supersampling": 1.5})
    assert valid({key: value for key, value in output.items() if key != "fit"})


@pytest.mark.parametrize("patch", [
    dict(camera_id=None), dict(pan=10), dict(fov_deg=90), dict(tilt=0), dict(preserve_360="false"),
    dict(width=1081), dict(height=0), dict(width=16386), dict(fit="cover"), dict(camera_id="-bad"),
])
def test_still_missing_camera_pose_and_bad_sizes_refused(patch):
    output = {key: value for key, value in {**_raster(), **patch}.items() if value is not None}
    schema = _tool("shader_preflight_still_export")["inputSchema"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_still_args(output), schema)
    assert not client._valid_raster_still_output(output)
    exr = {key: value for key, value in {**_exr(), **patch}.items() if value is not None}
    assert not client._valid_linear_exr_output(exr)


def test_reframe_two_pixel_width_and_existing_minimums():
    tiny = _sequence(width=2, height=4, output={**INTENT, "width": 2, "height": 4})
    jsonschema.validate(tiny, server._SHADER_SEQUENCE_REQUEST)
    client.validate_shader_sequence_request(tiny)
    # Equirectangular keeps its 4-pixel minimum on both sides of the boundary.
    equirect = _sequence(width=2, height=1, output=dict(projection="equirectangular", pan=0, tilt=0, roll=0))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(equirect, server._SHADER_SEQUENCE_REQUEST)
    with pytest.raises(client.HextileClientError):
        client.validate_shader_sequence_request(equirect)
    conflict = _sequence(width=1080, height=1080)
    with pytest.raises(client.HextileClientError):
        client.validate_shader_sequence_request(conflict)


@pytest.mark.parametrize("patch", [dict(pan=0), dict(diameter=1080), dict(camera_id=None)])
def test_sequence_pose_or_missing_camera_refused(patch):
    output = {key: value for key, value in {**INTENT, **patch}.items() if value is not None}
    body = _sequence(output=output)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(body, server._SHADER_SEQUENCE_REQUEST)
    with pytest.raises(client.HextileClientError):
        client.validate_shader_sequence_request(body)


def test_reframe_with_video_intent_is_admitted_by_schema_and_client():
    video = dict(format="MP4")
    body = _sequence(video=video)
    jsonschema.validate(body, server._SHADER_SEQUENCE_REQUEST)
    client.validate_shader_sequence_request(body)
    # The shared MP4 rules still apply to Reframe: EXR intermediates refuse.
    exr = _sequence(video=video, folder_export=dict(destination_folder="D:/frames", format="EXR", quality_if_jpg=None))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(exr, server._SHADER_SEQUENCE_REQUEST)
    with pytest.raises(client.HextileClientError):
        client.validate_shader_sequence_request(exr)
    # Null video changes nothing, and equirect MP4 stays admitted.
    jsonschema.validate(_sequence(video=None), server._SHADER_SEQUENCE_REQUEST)
    client.validate_shader_sequence_request(_sequence(video=None))
    equirect = _sequence(width=2048, height=1024, output=dict(projection="equirectangular", pan=0, tilt=0, roll=0),
                         video=video)
    jsonschema.validate(equirect, server._SHADER_SEQUENCE_REQUEST)


def test_sequence_accepts_reframe_exr_direct_and_deferred_png_jpg_frame_export():
    for format in ("EXR", "PNG", "JPG"):
        folder = dict(destination_folder="D:/frames", format=format, quality_if_jpg=95 if format == "JPG" else None)
        body = _sequence(folder_export=folder, render_route=dict(profile="shader-render-route/1", route="webgl-raw-float"))
        jsonschema.validate(body, server._SHADER_SEQUENCE_REQUEST)
        client.validate_shader_sequence_request(body)
    deferred = _sequence(folder_export=None, publication_mode="deferred")
    jsonschema.validate(deferred, server._SHADER_SEQUENCE_REQUEST)
    client.validate_shader_sequence_request(deferred)
    sid = "seq_" + "a" * 32
    export = _tool("preflight_shader_sequence_export")["inputSchema"]
    for format, quality in (("PNG", None), ("JPG", 90)):
        args = dict(sequence_id=sid, destination_folder="D:/out", format=format, quality_if_jpg=quality)
        jsonschema.validate(args, export)
        assert client.Client._shader_export_args(args, submit=False)[1]["format"] == format
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dict(sequence_id=sid, destination_folder="D:/out", format="EXR", quality_if_jpg=None), export)


def test_preview_schema_and_selection():
    schema = _tool("shader_request_preview")["inputSchema"]
    args = dict(shader=SHADER, project_context_witness="w", request_id=REQUEST_ID, studio_surface_id="surface",
                base=BASE, mode="still", width=1080, height=1920, output={**INTENT, "supersampling": 1.5})
    jsonschema.validate(args, schema)
    assert client._valid_preview_selection(args)
    assert not client._valid_preview_selection({**args, "width": 1920})
    assert not client._valid_preview_selection({**args, "output": {**INTENT, "pan": 0}})
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**args, "output": {**INTENT, "pan": 0}}, schema)


# ── Peer gate ─────────────────────────────────────────────────────────────────────────────────

def test_client_gate_refuses_when_peer_omits_shader_reframe_output(monkeypatch):
    native = {key: value for key, value in REFRAME_PEER.items() if key != "shader_reframe_output"}
    api, sent = _api(monkeypatch, dict(request_id=REQUEST_ID, state="applied"), native=native)
    calls = [lambda: api.preflight_shader_still(_still_args(_raster())),
             lambda: api.request_shader_preview(dict(shader=SHADER, project_context_witness="w",
                 request_id=REQUEST_ID, studio_surface_id="surface", base=BASE, mode="still",
                 width=1080, height=1920, output=INTENT)),
             lambda: api.preflight_shader_sequence(_sequence()),
             lambda: api.inspect_shader_sequence_output(dict(request=_sequence()))]
    for call in calls:
        with pytest.raises(client.HextileClientError) as error:
            call()
        assert error.value.status_code == 501
    assert sent == []


# ── Preflight: frozen block and softness notice ──────────────────────────────────────────────

def test_still_preflight_projects_frozen_block_with_softness(monkeypatch):
    api, sent = _api(monkeypatch, dict(request_id=REQUEST_ID, state="applied", reframe=BLOCK))
    receipt = api.preflight_shader_still(_still_args(_raster()))
    assert sent[0][2]["output"] == _raster()
    assert receipt["reframe"] == BLOCK and receipt["reframe"]["softness"] == {"source_width": 16384, "source_height": 8192}
    # An uncapped camera carries softness null.
    sharp = {**BLOCK, "softness": None, "source": dict(width=6032, height=3016)}
    api, _ = _api(monkeypatch, dict(request_id=REQUEST_ID, state="applied", reframe=sharp))
    assert api.preflight_shader_still(_still_args(_raster()))["reframe"]["softness"] is None
    # A malformed block never becomes a verified receipt.
    api, _ = _api(monkeypatch, dict(request_id=REQUEST_ID, state="applied", reframe={**BLOCK, "pan": 1}))
    with pytest.raises(client.HextileClientError):
        api.preflight_shader_still(_still_args(_raster()))


def test_sequence_preflight_and_inspect_echo_bounded_summary_with_softness(monkeypatch):
    sid = "seq_" + "b" * 32
    api, _ = _api(monkeypatch, dict(sequence_id=sid, status="ready", request_hash=DIGEST, reframe=SUMMARY))
    receipt = api.preflight_shader_sequence(_sequence())
    assert receipt["reframe"] == SUMMARY and receipt["reframe"]["softness"] is not None
    api, _ = _api(monkeypatch, dict(status="new", reframe=SUMMARY))
    assert api.inspect_shader_sequence_output(dict(request=_sequence()))["reframe"] == SUMMARY


def test_stale_preflight_export_refusal_is_not_outcome_unknown(monkeypatch):
    api = client.Client()
    monkeypatch.setattr(api, "get_capabilities", lambda: dict(native_render=REFRAME_PEER))

    def stale(*_args, **_kwargs):
        raise client.HextileClientError("The still preflight no longer matches this request.", status_code=409,
                                        kind="http", code="output_preflight_changed")
    monkeypatch.setattr(api, "request_json", stale)
    args = {key: value for key, value in _still_args(_raster()).items() if key != "output"}
    args.update(preflight_request_id=REQUEST_ID, request_id="650e8400-e29b-41d4-a716-446655440000")
    with pytest.raises(client.HextileClientError) as error:
        api.export_shader_still(args)
    assert error.value.status_code == 409 and error.value.kind != "shader_output_outcome_unknown"


# ── Preview, status, cancel and recovery ─────────────────────────────────────────────────────

def test_reframe_preview_request_forwards_and_ready_receipt_is_rectangular(monkeypatch):
    preview = dict(shader=SHADER, project_context_witness="w", request_id=REQUEST_ID, studio_surface_id="surface",
                   base=BASE, mode="still", width=1080, height=1920, output=INTENT)
    api, sent = _api(monkeypatch, dict(request_id=REQUEST_ID, state="pending"))
    assert api.request_shader_preview(preview)["state"] == "pending"
    assert sent[0][2]["output"] == INTENT
    ready = dict(request_id=REQUEST_ID, state="ready", status="completed", progress=None, error=None,
                 reframe={**BLOCK, "ss": 1.5}, width=1080, height=1920, stride=3240, size=3240 * 1920,
                 sha256=DIGEST, format="rgb8-srgb-top-origin", profile="shader-export-preview/2", mode="still",
                 supersampling=1.5, physical_width=1620, physical_height=2880, index=0, time="0/1",
                 frame_rate=dict(num=30, den=1), sample=None, output=INTENT,
                 document_hash=DIGEST, source_hash=DIGEST, resource_manifest_hash=None)
    assert client._valid_preview_receipt(dict(ready))
    assert not client._valid_preview_receipt({**ready, "physical_width": 2880 * 2})  # never the 2:1 recipe
    assert not client._valid_preview_receipt({**ready, "reframe": BLOCK})  # the preview block carries ss


def _job_receipt(profile, job):
    return dict(request_id=REQUEST_ID, profile=profile, job=job, publication="completed", state="completed")


def test_frozen_block_in_still_status_survives_camera_deletion_and_stop(monkeypatch):
    raster = _job_receipt("shader-raster-still/1", dict(job_id="b" * 32, state="completed", progress=1,
        idempotency_key=REQUEST_ID, output={**BLOCK, "encoding": "png", "supersampling": 1.5, "file": "reframe.png"}))
    exr = _job_receipt("shader-linear-rgba-exr/1", dict(job_id="c" * 32, state="completed", progress=1,
        profile="shader-linear-rgba-exr/1", output="reframe.exr",
        accepted_settings=dict(output=BLOCK, supersampling=1.5)))
    for receipt in (raster, exr):
        args = dict(request_id=REQUEST_ID, profile=receipt["profile"], shader=SHADER, project_context_witness="w")
        # The block is self-contained: a camera deleted after admission still recovers by request id.
        assert client._shader_output_receipt("get_job", args, deepcopy(receipt)) == receipt
    stopped = deepcopy(raster)
    stopped["job"].update(state="stopped", progress=0.5)
    stopped["job"]["output"].pop("file")
    stopped.update(state="stopped", publication="stopped")
    api, sent = _api(monkeypatch, stopped)
    result = api.stop_shader_output_job(dict(request_id=REQUEST_ID, profile="shader-raster-still/1",
                                             shader=SHADER, project_context_witness="w"))
    assert sent[0][1].endswith(REQUEST_ID + "/stop") and result["job"]["output"]["camera_id"] == "cam-b"
    bad = deepcopy(raster)
    bad["job"]["output"]["pan"] = 0
    with pytest.raises(client.HextileClientError):
        client._shader_output_receipt("get_job", dict(request_id=REQUEST_ID, profile="shader-raster-still/1"), bad)


def test_request_id_reused_with_a_changed_camera_conflicts(monkeypatch):
    api = client.Client()
    monkeypatch.setattr(api, "get_capabilities", lambda: dict(native_render=REFRAME_PEER))
    seen = []

    def native(method, path, body=None, **kwargs):
        prior = seen[0] if seen else None
        seen.append(body["output"])
        if prior is not None and prior != body["output"]:
            raise client.HextileClientError("request_conflict", status_code=409, kind="http", code="request_conflict")
        return dict(request_id=REQUEST_ID, state="applied", reframe=BLOCK)
    monkeypatch.setattr(api, "request_json", native)
    assert api.preflight_shader_still(_still_args(_raster()))["reframe"] == BLOCK
    assert api.preflight_shader_still(_still_args(_raster()))["state"] == "applied"  # same identity replays
    for changed in (_raster(camera_id="cam-a"), _raster(fit="match_width")):
        with pytest.raises(client.HextileClientError) as error:
            api.preflight_shader_still(_still_args(changed))
        assert error.value.status_code == 409


def test_sequence_status_and_saved_settings_keep_reframe(monkeypatch):
    sid = "seq_" + "d" * 32
    status = dict(sequence_id=sid, producer="shader", status="processing", width=1080, height=1920,
                  output=INTENT, accepted_settings=dict(width=1080, height=1920, frame_count=30, output=BLOCK))
    api, _ = _api(monkeypatch, status)
    detail = api.get_shader_sequence(sid)
    assert detail["output"] == INTENT
    assert detail["accepted_settings"]["output"] == BLOCK
    recovery = client.project_shader_sequence_recovery(dict(
        saved_settings={**_sequence(), "saved_sequence": dict(sequence_id=sid, recipe_hash=DIGEST),
                        "supersampling": 1.0},
        differences=[dict(field="output", saved=INTENT, current={**INTENT, "camera_id": "cam-a"})]))
    assert recovery["saved_settings"]["output"] == INTENT
    assert recovery["differences"][0]["saved"] == INTENT


# ── Bounded reads and older clients ──────────────────────────────────────────────────────────

CAMERAS = [dict(id="cam-a", name="Camera A", **{key: value for key, value in POSE.items()}),
           dict(id="cam-b", name="Camera B", **{**POSE, "pan": 90.0})]
STATE = dict(schema=2, shader=SHADER, project_context_witness="w", status="saved", provenance="saved",
             base=BASE, capability={}, writable=True, save_state="saved", saved_values={})
LIVE = dict(schema=2, view="shader", stack="v2", connected=True, shader=dict(origin="user", shader_id="saved", shaderId="saved"),
            lease=None, commit=3, revision=2, mcp_enabled=True, project_context_witness="w",
            studio_surface_id="surface")


def test_format_two_reads_keep_reframe_render_views():
    assert client._native_read_result(deepcopy(STATE), kind="state") == STATE
    assert client._valid_shader_connection(dict(LIVE))
    equirect = dict(sequence_id="seq_" + "e" * 32, status="completed",
                    output=dict(projection="equirectangular", pan=0, tilt=0, roll=0))
    projected = client.Client.__new__(client.Client)
    projected.get_json = lambda *args, **kwargs: dict(equirect)
    assert client.Client.get_shader_sequence(projected, equirect["sequence_id"])["output"] == equirect["output"]
    widened = {**STATE, "reframe_cameras": CAMERAS}
    assert client._native_read_result(deepcopy(widened), kind="state")["reframe_cameras"] == CAMERAS
    for bad in ([], CAMERAS * 9, [{**CAMERAS[0], "extra": 1}], [CAMERAS[0], CAMERAS[0]]):
        with pytest.raises(client.HextileClientError):
            client._native_read_result({**STATE, "reframe_cameras": bad}, kind="state")
    assert client._valid_shader_connection({**LIVE, "reframe_active_camera_id": "cam-b"})
    assert not client._valid_shader_connection({**LIVE, "reframe_active_camera_id": "../x"})
    assert not client._valid_shader_connection({**LIVE, "shader": None, "lease": None, "commit": None,
                                                "revision": None, "reframe_active_camera_id": "cam-b"})


def test_tool_descriptions_name_the_camera_id_flow():
    assert "Use expected_working_digest for Reframe changes" in _tool("shader_edit")["description"]
    for name in ("shader_preflight_still_export", "shader_request_preview", "preflight_shader_sequence"):
        assert "camera_id" in _tool(name)["description"]
    assert "reframe_cameras" in _tool("shader_get_asset_state")["description"]


# ── shader_edit camera batches carry the working digest (STATIC-REFRAME T2.1) ─────────────────

REORDER = [{"op": "move", "address": ["reframe", "cam-b"], "before": "cam-a",
            "born": 2, "placement": 4, "before_born": 1, "before_placement": 3}]


def _edit_args(edits, **extra):
    return dict(schema=2, shader_id="saved", request_id="reorder", edits=deepcopy(edits), **extra)


def test_shader_edit_schema_and_client_forward_the_working_digest(monkeypatch):
    schema = _tool("shader_edit")["inputSchema"]
    jsonschema.validate(_edit_args(REORDER, expected_working_digest=DIGEST), schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_edit_args(REORDER, expected_working_digest="stale"), schema)
    assert "expected_working_digest" in _tool("shader_edit")["description"]
    api, sent = client.Client(), []

    class Posted(Exception):
        pass

    def post(method, path, body=None, **kwargs):
        sent.append((method, path, body))
        raise Posted
    monkeypatch.setattr(api, "_shader_workspace_request", post)
    with pytest.raises(Posted):
        api.shader_edit(_edit_args(REORDER, expected_working_digest=DIGEST))
    assert sent == [("POST", "/api/shaders/saved/agent/edits",
                     {"schema": 2, "request_id": "reorder", "edits": REORDER, "expected_working_digest": DIGEST})]
    # A non-camera batch still needs no digest.
    with pytest.raises(Posted):
        api.shader_edit(_edit_args([{"op": "set", "address": ["scene.json", "channels", "param/gain", "value"], "value": 0.5}]))
    assert "expected_working_digest" not in sent[-1][2]


@pytest.mark.parametrize("edits", [REORDER, [{"op": "set", "address": ["scene.json", "channels", "param/gain", "value"], "value": 0.5},
                                             {"op": "set", "address": ["scene.json", "channels", "reframe/cam-a/fov", "value"], "value": 60}]])
def test_shader_edit_client_refuses_camera_rows_without_a_digest(monkeypatch, edits):
    api = client.Client()
    monkeypatch.setattr(api, "_shader_workspace_request", lambda *args, **kwargs: pytest.fail("must not post"))
    with pytest.raises(client.HextileClientError) as refused:
        api.shader_edit(_edit_args(edits))
    assert "expected_working_digest" in str(refused.value)
    with pytest.raises(client.HextileClientError):
        api.shader_edit(_edit_args(edits, expected_working_digest="sha256:short"))


# ── Reframe method: Direct (preserve_360 false) vs Preserve 360° (REFRAME-RENDERER T2.2) ──────

DIRECT = {**INTENT, "preserve_360": False}
DIRECT_BLOCK = {key: value for key, value in BLOCK.items() if key not in {"source", "softness"}}
DIRECT_BLOCK["profile"] = "shader-reframe-direct/1"
DIRECT_SUMMARY = {**SUMMARY, "source": None, "softness": None, "preserve_360": False}
DIRECT_PEER = {**REFRAME_PEER, "shader_reframe_render": dict(
    field="preserve_360", canonical=dict(direct=False, preserve="omitted"), default_for_new_ui="direct",
    absent="legacy_preserve_360", direct_profile="shader-reframe-direct/1", preserve_profile="shader-reframe/1",
    history="preserve_only")}


def _preview(output):
    return dict(shader=SHADER, project_context_witness="w", request_id=REQUEST_ID, studio_surface_id="surface",
                base=BASE, mode="still", width=1080, height=1920, output=output)


def _method_reply(block, summary):
    def reply(body):
        if "frame_rate" in body.get("request", body):  # sequence preflight or inspect
            return dict(sequence_id="seq_" + "f" * 32, status="ready", request_hash=DIGEST, reframe=summary)
        if "mode" in body:  # preview
            return dict(request_id=REQUEST_ID, state="pending")
        return dict(request_id=REQUEST_ID, state="applied", reframe=block)
    return reply


def _method_calls(api, output):
    return [lambda: api.preflight_shader_still(_still_args(_raster(**output))),
            lambda: api.preflight_shader_still(_still_args(_exr(**output), "shader-linear-rgba-exr/1")),
            lambda: api.request_shader_preview(_preview({**INTENT, **output})),
            lambda: api.preflight_shader_sequence(_sequence(output={**INTENT, **output})),
            lambda: api.inspect_shader_sequence_output(dict(request=_sequence(output={**INTENT, **output})))]


def test_direct_schema_accepts_boolean_method_on_every_reframe_shape():
    jsonschema.validate(_still_args(_raster(preserve_360=False)), _tool("shader_preflight_still_export")["inputSchema"])
    jsonschema.validate(_preview(DIRECT), _tool("shader_request_preview")["inputSchema"])
    jsonschema.validate(_sequence(output=DIRECT), _tool("preflight_shader_sequence")["inputSchema"])
    assert "false = Direct" in server._REFRAME_FIELDS["preserve_360"]["description"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_preview({**INTENT, "preserve_360_profile": "shader-dome-from-360/1"}),
                            _tool("shader_request_preview")["inputSchema"])


def test_direct_requests_are_sent_unchanged_with_reframe_render_discovery(monkeypatch):
    api, sent = _api(monkeypatch, _method_reply(DIRECT_BLOCK, DIRECT_SUMMARY), native=DIRECT_PEER)
    api.preflight_shader_still(_still_args(_raster(preserve_360=False)))
    api.request_shader_preview(_preview(DIRECT))
    receipt = api.preflight_shader_sequence(_sequence(output=DIRECT))
    assert [body["output"] for _, _, body in sent] == [_raster(preserve_360=False), DIRECT, DIRECT]
    assert receipt["reframe"] == DIRECT_SUMMARY
    assert api.preflight_shader_still(_still_args(_raster(preserve_360=False)))["reframe"] == DIRECT_BLOCK
    # Without the field the requests are byte-identical to today's.
    api, sent = _api(monkeypatch, dict(request_id=REQUEST_ID, state="pending"), native=DIRECT_PEER)
    api.request_shader_preview(_preview(INTENT))
    assert sent[0][2]["output"] == INTENT and "preserve_360" not in sent[0][2]["output"]


def test_direct_refused_client_side_without_reframe_render_and_never_asks_for_dome(monkeypatch):
    # A peer that also advertises Dome preservation does not unlock Direct.
    dome = {**REFRAME_PEER, "shader_dome_preservation": dict(field="preserve_360",
                                                             profiles=["shader-dome-from-360/1"])}
    for native in (REFRAME_PEER, dome):
        api, sent = _api(monkeypatch, dict(request_id=REQUEST_ID, state="applied"), native=native)
        for call in _method_calls(api, {"preserve_360": False}):
            with pytest.raises(client.HextileClientError) as error:
                call()
            assert error.value.status_code == 501
            assert str(error.value) == "Native render contract unavailable on this APP peer"
        assert sent == []
    # Direct with only the Reframe render key (no Dome preservation) is admitted client-side.
    api, sent = _api(monkeypatch, dict(request_id=REQUEST_ID, state="pending"), native=DIRECT_PEER)
    api.request_shader_preview(_preview(DIRECT))
    assert sent[0][2]["output"] == DIRECT


def test_explicit_true_is_sent_unchanged_and_needs_no_new_discovery(monkeypatch):
    api, sent = _api(monkeypatch, _method_reply(BLOCK, SUMMARY), native=REFRAME_PEER)
    for call in _method_calls(api, {"preserve_360": True})[:4]:
        call()
    assert all(body["output"]["preserve_360"] is True for _, _, body in sent)
    # Dome preservation still requires its own discovery.
    api, _ = _api(monkeypatch, dict(request_id=REQUEST_ID, state="pending"), native=DIRECT_PEER)
    with pytest.raises(client.HextileClientError):
        api._require_native_render(preservation=True)


def test_direct_block_summary_and_status_validate_and_profiles_stay_closed():
    assert client._valid_reframe_block(DIRECT_BLOCK) and client._valid_reframe_block(BLOCK)
    assert client._valid_reframe_block({**DIRECT_BLOCK, "ss": 2}, ss=True)
    assert not client._valid_reframe_block({**DIRECT_BLOCK, "source": BLOCK["source"], "softness": None})
    assert not client._valid_reframe_block({**BLOCK, "profile": "shader-reframe-direct/1"})
    assert not client._valid_reframe_block({key: v for key, v in BLOCK.items() if key not in {"source", "softness"}})
    assert client._valid_reframe_summary(DIRECT_SUMMARY) and client._valid_reframe_summary(SUMMARY)
    assert not client._valid_reframe_summary({**SUMMARY, "preserve_360": False})
    assert not client._valid_reframe_summary({**DIRECT_SUMMARY, "source": None, "softness": BLOCK["softness"]})
    assert not client._valid_reframe_summary({**SUMMARY, "preserve_360": True})
    raster = _job_receipt("shader-raster-still/1", dict(job_id="b" * 32, state="completed", progress=1,
        idempotency_key=REQUEST_ID, output={**DIRECT_BLOCK, "encoding": "png", "file": "reframe.png"}))
    exr = _job_receipt("shader-linear-rgba-exr/1", dict(job_id="c" * 32, state="completed", progress=1,
        profile="shader-linear-rgba-exr/1", output="reframe.exr", accepted_settings=dict(output=DIRECT_BLOCK)))
    for receipt in (raster, exr):
        args = dict(request_id=REQUEST_ID, profile=receipt["profile"], shader=SHADER, project_context_witness="w")
        assert client._shader_output_receipt("get_job", args, deepcopy(receipt)) == receipt
    sid = "seq_" + "d" * 32
    detail = client.Client.__new__(client.Client)
    detail.get_json = lambda *args, **kwargs: dict(sequence_id=sid, producer="shader", status="processing",
        width=1080, height=1920, output=DIRECT, accepted_settings=dict(width=1080, height=1920, output=DIRECT_BLOCK))
    status = client.Client.get_shader_sequence(detail, sid)
    assert status["output"] == DIRECT and status["accepted_settings"]["output"] == DIRECT_BLOCK


def test_setting_difference_compares_the_effective_method():
    def diff(saved, current):
        return client.project_shader_sequence_recovery(dict(
            differences=[dict(field="output", saved=saved, current=current)]))["differences"]
    method = diff(DIRECT, INTENT)
    assert len(method) == 1 and method[0]["saved"] == DIRECT and method[0]["current"] == INTENT
    assert diff(INTENT, {**INTENT, "preserve_360": True}) == []
    assert diff({**INTENT, "preserve_360": True}, DIRECT)[0]["saved"] == INTENT


def test_capture_defaults_forward_exact_fps_on_existing_owner_route(monkeypatch):
    request = {"schema": 2, "shader": SHADER, "project_context_witness": "w",
               "studio_surface_id": "surface", "request_id": REQUEST_ID, "action": "defaults",
               "capture_defaults": {"fps": [24000, 1001], "frame": 0, "time": 0.125, "time_delta": 0.04,
                                    "pointer": [0, 0, 0, 0], "seed": 10, "ray_origin": [0, 0, 0]}}
    schema = _tool("shader_set_capture")["inputSchema"]
    jsonschema.validate(request, schema)
    calls = []
    api = client.Client()

    def transport(method, path, body=None, **kwargs):
        calls.append((method, path, body))
        return {"request_id": request["request_id"], "operation": "shader_set_capture", "state": "applied"}

    monkeypatch.setattr(api, "request_json", transport)
    assert api.set_shader_capture(request)["state"] == "applied"
    assert calls == [("POST", "/api/shaders/agent-operations/capture", request)]
    old = {**request, "capture_defaults": {key: value for key, value in request["capture_defaults"].items()
                                          if key != "fps"}}
    old["capture_defaults"]["frame_rate"] = {"num": 24000, "den": 1001}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(old, schema)
    with pytest.raises(client.HextileClientError) as refused:
        api.set_shader_capture(old)
    assert refused.value.code == "unsupported_version"
    assert len(calls) == 1
