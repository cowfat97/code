"""Video business state; persistence and conflict handling belong to plugin_base."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
import stat
import subprocess
from urllib.parse import urlsplit

from plugin_base import API_VERSION, BaseError, JsonStore, Workspace

STATE = "video-state.json"
KINDS = {"brief", "script", "character", "scene", "reference", "storyboard", "prompt"}
H3_FIELDS = ["subject_definitions", "summary", "retention_analysis", "detailed_description",
             "overall_soundscape", "non_diegetic_music"]


def require(condition, code="invalid_input", message="Invalid video input"):
    if not condition:
        raise BaseError(code, message)


def identity(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value))
    return value


def number(value, integer=False):
    require(type(value) in (int, float) and math.isfinite(value) and value > 0)
    require(not integer or type(value) is int)
    return value


def fields(data, required, optional=()):
    require(type(data) is dict and set(required) <= set(data) <= set(required) | set(optional))


def ref(value):
    fields(value, ("id", "version"))
    identity(value["id"])
    number(value["version"], integer=True)
    return value


def media_path(root, relative):
    # Base owns JSON I/O. This check is only for existing document/media bytes.
    require(isinstance(relative, str) and relative and "\0" not in relative, "invalid_path")
    path = Path(relative)
    require(not path.is_absolute() and ".." not in path.parts and path.parts, "invalid_path")
    current = root
    try:
        for part in path.parts:
            require(not part.startswith(".plugin-base-"), "invalid_path")
            current = current / part
            require(not current.is_symlink(), "invalid_path")
        info = current.stat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "invalid_path")
        return current
    except OSError as exc:
        raise BaseError("not_found", "Document or media file is unavailable") from exc


def fingerprint(path):
    try:
        with path.open("rb") as stream:
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        return {"sha256": h.hexdigest(), "bytes": path.stat().st_size}
    except OSError as exc:
        raise BaseError("io_error", "Cannot inspect document or media") from exc


def configuration(data, root):
    try:
        fields(data, ("schema", "project_id", "title", "route", "target_seconds", "output_root", "sample_shot"),
               ("service", "require_audio"))
        require(type(data["schema"]) is int and data["schema"] == 1)
        identity(data["project_id"])
        require(isinstance(data["title"], str) and data["title"].strip())
        require(data["route"] == "2d-h3-ref2va")
        number(data["target_seconds"])
        identity(data["sample_shot"])
        require(type(data.get("require_audio", False)) is bool)
        require(isinstance(data["output_root"], str) and data["output_root"])
        output = Path(data["output_root"])
        output = output if output.is_absolute() else root / output
        require(output.is_dir())
        service = data.get("service")
        if service is not None:
            fields(service, ("tool", "target", "execution", "model"), ("allowed_nodes",))
            url = urlsplit(service["target"])
            require(service["tool"] == "comfyui" and url.scheme in ("http", "https") and url.hostname)
            require(not url.username and not url.password and not url.query and not url.fragment)
            require(service["execution"] in ("local", "paid"))
            require(isinstance(service["model"], str) and service["model"].strip())
            nodes = service.get("allowed_nodes", [])
            require(type(nodes) is list and all(isinstance(n, str) and n for n in nodes))
        return output.resolve()
    except (BaseError, TypeError, ValueError, OSError) as exc:
        raise BaseError("invalid_config", "Expected video config schema 1; no secrets or unknown fields") from exc


def check_prompt(text, seconds, labels):
    """Validate Ref2VA structure, not narrative quality or model compliance."""
    found = list(re.finditer(r"(?m)^(" + "|".join(H3_FIELDS) + r"):\s*", text))
    require([m.group(1) for m in found] == H3_FIELDS, "invalid_prompt", "Expected six Ref2VA sections in order")
    for i, match in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        require(text[match.end():end].strip(), "invalid_prompt", "Empty Ref2VA section")
    used = set(re.findall(r"<(?:Picture|Video|Audio) [1-9][0-9]*>", text))
    require(used == set(labels), "invalid_prompt", "Reference labels must match actual inputs")
    defined = set(re.findall(r"(?m)^(<Subject [1-9][0-9]*>)\s+", text[:found[1].start()]))
    require(set(re.findall(r"<Subject [1-9][0-9]*>", text)) <= defined,
            "invalid_prompt", "Undefined subject label")
    body = text[found[3].end():found[4].start()]
    cuts = list(re.finditer(r"\[Shot ([1-9][0-9]*)\]", body))
    require(cuts and [int(c.group(1)) for c in cuts] == list(range(1, len(cuts) + 1)), "invalid_prompt")
    previous = 0
    for i, cut in enumerate(cuts):
        tail = body[cut.end():]
        timestamp = re.match(r"\s+At ([0-9]{2}):([0-5][0-9])\.([0-9]{3}),", tail)
        if i == 0:
            require(not re.match(r"\s+At \d", tail), "invalid_prompt", "Opening shot has no cut timestamp")
        else:
            require(timestamp is not None, "invalid_prompt", "Later shots need cut timestamps")
            moment = int(timestamp[1]) * 60 + int(timestamp[2]) + int(timestamp[3]) / 1000
            require(previous < moment < seconds, "invalid_prompt", "Cut time exceeds effective duration")
            previous = moment


class VideoProject:
    """One project transaction per command; external actions are never performed here."""

    def __init__(self, root):
        require(API_VERSION == 1, "base_version", "Expected plugin_base API 1")
        self.workspace = Workspace(root)
        self.root = Path(root).resolve()
        self.store = JsonStore(self.workspace)

    def initialize(self, config_path):
        config = self.workspace.read_json(config_path)
        configuration(config, self.root)
        data = {"schema": 1, "config_path": config_path, "config": config,
                "records": {}, "shots": {}, "tasks": {}}
        self.store.save(STATE, data, expected_revision=None)
        return data

    def configure(self):
        snapshot = self.store.load(STATE)
        data = snapshot.data
        require(type(data) is dict and data.get("schema") == 1, "unknown_format")
        require(not data["tasks"], "invalid_transition", "Cannot redirect existing tasks; restore their original config")
        config = self.workspace.read_json(data["config_path"])
        configuration(config, self.root)
        # A config update is explicit and only safe before external task history exists.
        require(config["project_id"] == data["config"]["project_id"]
                and config["output_root"] == data["config"]["output_root"], "invalid_config",
                "Project identity and asset root cannot change after initialization")
        data["config"] = config
        self.store.save(STATE, data, expected_revision=snapshot.revision)
        return data

    def load(self):
        self.snapshot = self.store.load(STATE)
        self.data = self.snapshot.data
        require(type(self.data) is dict and self.data.get("schema") == 1, "unknown_format")
        config = self.workspace.read_json(self.data["config_path"])
        self.output = configuration(config, self.root)
        require(config == self.data["config"], "config_changed",
                "Config changed; restore it or configure before any tasks exist")
        self.config = config
        self.refresh()
        return self.data

    def save(self):
        self.refresh()
        self.snapshot = self.store.save(STATE, self.data, expected_revision=self.snapshot.revision)

    def item(self, reference):
        ref(reference)
        versions = self.data["records"].get(reference["id"], [])
        require(reference["version"] <= len(versions), "missing_reference", "Unknown record version")
        return versions[reference["version"] - 1]

    def fresh(self, reference, approved=True, visiting=None):
        item = self.item(reference)
        if item["version"] != len(self.data["records"][reference["id"]]):
            return False
        if approved and not item["approved"]:
            return False
        visiting = set() if visiting is None else visiting
        if reference["id"] in visiting:
            return False
        visiting = visiting | {reference["id"]}
        try:
            path = media_path(self.output if item["space"] == "output" else self.root, item["path"])
            if fingerprint(path)["sha256"] != item["sha256"]:
                return False
            return all(self.fresh(dep, True, visiting) for dep in item["depends_on"])
        except BaseError:
            return False

    def shot_fresh(self, shot):
        return (shot["version"] == len(self.data["shots"][shot["id"]])
                and all(self.fresh(r) for r in shot["inputs"]))

    def task_fresh(self, task):
        shot = self.data["shots"][task["shot_id"]][task["shot_version"] - 1]
        if not shot["approved"] or not self.shot_fresh(shot):
            return False
        try:
            if fingerprint(media_path(self.root, task["request"]))["sha256"] != task["request_sha256"]:
                return False
            artifact = task.get("artifact")
            if artifact and fingerprint(media_path(self.output, artifact["path"]))["sha256"] != artifact["sha256"]:
                return False
        except BaseError:
            return False
        return True

    def refresh(self):
        # Recompute through pinned dependencies, including manual edits on disk.
        for name, versions in self.data["records"].items():
            for item in versions:
                item["needs_review"] = not self.fresh({"id": name, "version": item["version"]}, False)
        for versions in self.data["shots"].values():
            for shot in versions:
                shot["needs_review"] = not self.shot_fresh(shot)
                tasks = [t for t in self.data["tasks"].values()
                         if t["shot_id"] == shot["id"] and t["shot_version"] == shot["version"]]
                shot["production_status"] = tasks[-1]["status"] if tasks else "pending"
        for task in self.data["tasks"].values():
            task["needs_review"] = not self.task_fresh(task)

    def record(self, spec):
        fields(spec, ("id", "kind", "path", "space", "depends_on"))
        name = identity(spec["id"])
        require(spec["kind"] in KINDS and spec["space"] in ("project", "output"))
        require(type(spec["depends_on"]) is list)
        for dep in spec["depends_on"]:
            self.item(dep)
            require(dep["id"] != name, "invalid_reference", "A record cannot depend on itself")
        path = media_path(self.output if spec["space"] == "output" else self.root, spec["path"])
        spec = {**spec, "path": path.relative_to(self.output if spec["space"] == "output" else self.root).as_posix()}
        versions = self.data["records"].setdefault(name, [])
        require(not versions or versions[0]["kind"] == spec["kind"], "invalid_input", "Record kind cannot change")
        # Reusing a historical filename would make the old version irrecoverable.
        require(not any((self.output if item["space"] == "output" else self.root) / item["path"] == path
                        for group in self.data["records"].values() for item in group),
                "version_path_reused", "Use a new file for each record version")
        item = {**spec, **fingerprint(path), "version": len(versions) + 1,
                "approved": False, "reviewer": None, "needs_review": False}
        versions.append(item)
        self.save()
        return item

    def approve(self, name, version, reviewer):
        reference = {"id": name, "version": version}
        item = self.item(reference)
        require(self.fresh(reference, False), "needs_review", "Record or its dependencies changed")
        require(isinstance(reviewer, str) and reviewer.strip())
        item.update(approved=True, reviewer=reviewer)
        self.save()
        return item

    def shot(self, spec):
        fields(spec, ("id", "duration_seconds", "frames", "fps", "width", "height", "seed", "steps", "inputs", "references"))
        name = identity(spec["id"])
        for key in ("duration_seconds", "fps"):
            number(spec[key])
        for key in ("frames", "width", "height", "steps"):
            number(spec[key], True)
        require(type(spec["seed"]) is int and spec["seed"] >= 0)
        require(spec["duration_seconds"] <= spec["frames"] / spec["fps"])
        require(type(spec["inputs"]) is list and spec["inputs"])
        require(len({r["id"] for r in spec["inputs"]}) == len(spec["inputs"]))
        kinds = [self.item(r)["kind"] for r in spec["inputs"]]
        require({"script", "character", "scene", "storyboard", "prompt", "reference"} <= set(kinds),
                "missing_reference", "Shot needs script, cards, storyboard, prompt and actual reference")
        require(kinds.count("prompt") == 1 and kinds.count("script") == 1 and kinds.count("storyboard") == 1)
        require(type(spec["references"]) is list and spec["references"])
        labels = []
        for entry in spec["references"]:
            fields(entry, ("label", "asset", "service_input"))
            require(re.fullmatch(r"<(Picture|Video|Audio) [1-9][0-9]*>", entry["label"]) is not None)
            require(entry["asset"] in spec["inputs"] and self.item(entry["asset"])["kind"] == "reference")
            require(isinstance(entry["service_input"], str) and entry["service_input"].strip())
            labels.append(entry["label"])
        require(len(set(labels)) == len(labels))
        prompt = self.item(spec["inputs"][kinds.index("prompt")])
        try:
            text = media_path(self.output if prompt["space"] == "output" else self.root, prompt["path"]).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise BaseError("invalid_prompt", "Prompt must be UTF-8 text") from exc
        check_prompt(text, spec["frames"] / spec["fps"], labels)
        versions = self.data["shots"].setdefault(name, [])
        item = {**spec, "version": len(versions) + 1, "approved": False, "reviewer": None, "needs_review": False}
        versions.append(item)
        self.save()
        return item

    def approve_shot(self, name, version, reviewer):
        require(name in self.data["shots"] and 0 < version <= len(self.data["shots"][name]), "missing_reference")
        shot = self.data["shots"][name][version - 1]
        require(self.shot_fresh(shot), "needs_review", "Shot inputs changed or remain unapproved")
        require(isinstance(reviewer, str) and reviewer.strip())
        shot.update(approved=True, reviewer=reviewer)
        self.save()
        return shot

    def current_shot(self, name):
        require(name in self.data["shots"], "missing_reference", "Unknown shot")
        return self.data["shots"][name][-1]

    def reserve(self, name, request, evidence, attempt, authorization, simulated, retry_of=None):
        shot = self.current_shot(name)
        require(shot["approved"] and self.shot_fresh(shot), "needs_review", "Approve current shot inputs first")
        identity(attempt)
        request_info = fingerprint(media_path(self.root, request))
        existing = [t for t in self.data["tasks"].values() if t["shot_id"] == name]
        for task in existing:
            if task["attempt"] == attempt:
                require(task["shot_version"] == shot["version"] and task["request_sha256"] == request_info["sha256"]
                        and task["simulated"] == simulated, "attempt_conflict", "Attempt already identifies different inputs")
                return {"task": task, "action": "recover_only"}
        # Old shot versions can still have an externally running request: block them too.
        require(not any(t["status"] in ("submitting", "running") for t in existing),
                "duplicate_task", "Resolve the existing external task before submitting again")
        current = [t for t in existing if t["shot_version"] == shot["version"]]
        require(not any(t["status"] in ("pending_review", "accepted") for t in current),
                "duplicate_task", "Review the existing result, or create a new shot version")
        if current:
            require(retry_of == current[-1]["id"] and current[-1]["status"] in ("failed", "cancelled"),
                    "retry_required", "Explicit retry-of must identify the last failed/cancelled attempt")
        else:
            require(retry_of is None, "retry_required")
        total = sum(s[-1]["duration_seconds"] for s in self.data["shots"].values())
        require(abs(total - self.config["target_seconds"]) < 0.001, "duration_mismatch", "Retained shot durations must match project duration")
        if name != self.config["sample_shot"]:
            require(any(t["shot_id"] == self.config["sample_shot"] and t["status"] == "accepted"
                        and not t["needs_review"] and t["simulated"] == simulated
                        for t in self.data["tasks"].values()), "sample_required", "Accept a current representative sample first")
        service = self.config.get("service")
        require(service is not None, "service_unavailable", "Configure a real ComfyUI service first")
        proof = self.workspace.read_json(evidence)
        fields(proof, ("source", "target", "ready", "workflow_sha256", "checked_inputs", "checked_nodes", "checked_model", "execution"))
        require(proof["ready"] is True, "service_unavailable", "Live service preflight did not pass")
        require(proof["source"] == "comfyui" and proof["target"] == service["target"]
                and proof["workflow_sha256"] == request_info["sha256"] and proof["execution"] == service["execution"]
                and all(proof[k] is True for k in ("checked_inputs", "checked_nodes", "checked_model")),
                "invalid_receipt", "Preflight does not match this request and service")
        require(isinstance(authorization, str) and authorization.strip(), "authorization_required")
        graph = self.workspace.read_json(request)
        require(type(graph) is dict and graph, "invalid_workflow", "Expected a configured API workflow")
        for node in graph.values():
            fields(node, ("class_type", "inputs"), ("_meta",))
            require(type(node["inputs"]) is dict and isinstance(node["class_type"], str), "invalid_workflow")
            require(node["class_type"] in service.get("allowed_nodes", []), "invalid_workflow", "Workflow contains an unaudited node type")
        def no_secrets(value):
            if type(value) is dict:
                for key, child in value.items():
                    require(not re.search(r"api.?key|password|secret|authorization|access.?token|auth.?token", key, re.I),
                            "secret_in_request", "Keep credentials out of workflow snapshots")
                    no_secrets(child)
            elif type(value) is list:
                for child in value:
                    no_secrets(child)
        no_secrets(graph)
        task_id = f"TASK-{len(self.data['tasks']) + 1:04d}"
        task = {"id": task_id, "shot_id": name, "shot_version": shot["version"], "attempt": attempt,
                "request": request, "request_sha256": request_info["sha256"], "service": service,
                "parameters": {k: shot[k] for k in ("frames", "fps", "width", "height", "seed", "steps")},
                "authorization": authorization, "simulated": simulated, "status": "submitting",
                "prompt_id": None, "cancel_requested": False, "needs_review": False, "artifact": None,
                "observations": [], "reviewer": None}
        self.data["tasks"][task_id] = task
        self.save()
        return {"task": task, "action": "submit_once"}

    def task(self, task_id):
        require(task_id in self.data["tasks"], "not_found", "Unknown task")
        return self.data["tasks"][task_id]

    def submitted(self, task_id, prompt_id):
        task = self.task(task_id)
        require(isinstance(prompt_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", prompt_id))
        if task["prompt_id"] == prompt_id:
            return task
        require(task["status"] == "submitting" and task["prompt_id"] is None, "invalid_transition")
        require(not any(t["service"]["target"] == task["service"]["target"] and t["prompt_id"] == prompt_id
                        for t in self.data["tasks"].values()), "duplicate_task", "Prompt ID already belongs to another task")
        task.update(prompt_id=prompt_id, status="running")
        self.save()
        return task

    def observe(self, task_id, receipt):
        task = self.task(task_id)
        fields(receipt, ("source", "target", "prompt_id", "state"))
        require(task["prompt_id"] is not None and receipt["prompt_id"] == task["prompt_id"]
                and receipt["target"] == task["service"]["target"] and receipt["source"] == "comfyui",
                "invalid_receipt", "Receipt does not identify this task")
        state = receipt["state"]
        require(state in ("pending", "running", "completed", "failed", "cancelled", "not_found", "unavailable"), "invalid_receipt")
        mapped = {"pending": "running", "running": "running", "completed": "pending_review",
                  "failed": "failed", "cancelled": "cancelled"}
        if state in mapped:
            new = mapped[state]
            # Repeated completion polls must not revoke a human acceptance decision.
            if task["status"] in ("accepted", "pending_review", "failed", "cancelled"):
                require(new == task["status"] or (task["status"] == "accepted" and new == "pending_review"), "invalid_transition")
            else:
                require(task["status"] == "running", "invalid_transition")
                task["status"] = new
        task["observations"].append(state)
        self.save()
        return task

    def reconcile(self, task_id, evidence):
        task = self.task(task_id)
        fields(evidence, ("target", "confirmed_not_submitted", "reviewer"))
        require(task["status"] == "submitting" and task["prompt_id"] is None, "invalid_transition")
        require(evidence["target"] == task["service"]["target"] and evidence["confirmed_not_submitted"] is True
                and isinstance(evidence["reviewer"], str) and evidence["reviewer"].strip(), "invalid_receipt")
        task.update(status="cancelled", reviewer=evidence["reviewer"])
        task["observations"].append("human_confirmed_not_submitted")
        self.save()
        return task

    def cancel(self, task_id):
        task = self.task(task_id)
        require(task["status"] in ("submitting", "running"), "invalid_transition")
        task["cancel_requested"] = True
        self.save()
        return task

    def attach(self, task_id, filename):
        task = self.task(task_id)
        require(task["status"] == "pending_review", "invalid_transition")
        require(self.task_fresh(task), "needs_review")
        path = media_path(self.output, filename)
        filename = path.relative_to(self.output).as_posix()
        info = fingerprint(path)
        require(info["bytes"] > 0, "invalid_media", "Empty output is not a clip")
        for other in self.data["tasks"].values():
            if other["artifact"] and other["artifact"]["path"] == filename:
                require(other["id"] == task_id and other["artifact"]["path"] == filename
                        and other["artifact"]["sha256"] == info["sha256"],
                        "artifact_path_reused", "Keep output files unique across attempts")
        require(task["artifact"] is None or (task["artifact"]["path"] == filename and task["artifact"]["sha256"] == info["sha256"]),
                "artifact_path_reused", "Do not replace a registered artifact")
        technical = {"simulated": True}
        if not task["simulated"]:
            try:
                result = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(path)],
                                        capture_output=True, timeout=30, check=False)
            except FileNotFoundError as exc:
                raise BaseError("dependency_missing", "ffprobe is required to verify real clips") from exc
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise BaseError("media_probe_failed", "Cannot inspect real clip") from exc
            try:
                require(result.returncode == 0, "invalid_media", "ffprobe rejected this clip")
                metadata = json.loads(result.stdout)
                video = next(s for s in metadata["streams"] if s["codec_type"] == "video")
                numerator, denominator = video["avg_frame_rate"].split("/")
                fps = float(numerator) / float(denominator)
                counted_frames = int(video["nb_read_frames"])
                # Audio can outlast the picture; container duration cannot prove picture length.
                duration = float(video.get("duration", counted_frames / fps))
                expected = task["parameters"]
                require(video["width"] == expected["width"] and video["height"] == expected["height"]
                        and abs(fps - expected["fps"]) < 0.1
                        and counted_frames == expected["frames"]
                        and abs(duration - expected["frames"] / expected["fps"]) <= max(0.1, 2 / expected["fps"]),
                        "invalid_media", "Clip dimensions, rate or duration do not match request")
                audio = any(s["codec_type"] == "audio" for s in metadata["streams"])
                require(not self.config.get("require_audio", False) or audio, "invalid_media", "Required audio is missing")
                technical = {"width": video["width"], "height": video["height"], "fps": fps,
                             "frames": counted_frames, "duration_seconds": duration, "has_audio": audio, "simulated": False}
            except (ValueError, KeyError, StopIteration, ZeroDivisionError, TypeError) as exc:
                raise BaseError("invalid_media", "Clip metadata is invalid") from exc
        task["artifact"] = {"path": filename, **info, "technical": technical}
        self.save()
        return task

    def accept(self, task_id, reviewer):
        task = self.task(task_id)
        require(task["status"] in ("pending_review", "accepted") and task["artifact"], "invalid_transition")
        require(self.task_fresh(task), "needs_review", "Clip or its inputs changed")
        require(isinstance(reviewer, str) and reviewer.strip())
        task.update(status="accepted", reviewer=reviewer)
        self.save()
        return task

    def reject(self, task_id, reviewer):
        task = self.task(task_id)
        require(task["status"] == "pending_review" and isinstance(reviewer, str) and reviewer.strip(), "invalid_transition")
        task.update(status="failed", reviewer=reviewer)
        task["observations"].append("human_rejected")
        self.save()
        return task

    def index(self, include_simulated):
        clips = []
        for name, versions in self.data["shots"].items():
            matches = [t for t in self.data["tasks"].values() if t["shot_id"] == name
                       and t["shot_version"] == versions[-1]["version"] and t["status"] == "accepted"
                       and not t["needs_review"] and (include_simulated or not t["simulated"])]
            require(matches, "incomplete", "Every current shot needs an accepted, unchanged clip")
            task = matches[-1]
            clips.append({"shot_id": name, "shot_version": task["shot_version"], "task_id": task["id"],
                          "simulated": task["simulated"], "artifact": task["artifact"],
                          "retained_seconds": versions[-1]["duration_seconds"]})
        require(clips and abs(sum(c["retained_seconds"] for c in clips) - self.config["target_seconds"]) < 0.001,
                "incomplete", "Clip plan does not match project duration")
        return {"project_id": self.config["project_id"], "deliverable": "shot-clips-only", "complete": True,
                "simulated": any(c["simulated"] for c in clips), "output_root": str(self.output), "clips": clips}
