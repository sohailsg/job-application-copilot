#!/usr/bin/env python3
"""Turn the documentation-grade To-Be diagrams into executable Camunda 8 models (TDD 4.8).

Reads bpmn_tobe/*.bpmn, writes build/bpmn/*.bpmn. Standard library only.

Per file listed in config/bpmn_conditions.json:
  - definitions: zeebe and modeler namespaces, execution platform attributes
  - AI Platform process: unique id, isExecutable="true" (the Job Seeker process stays documentation)
  - service, send and business rule tasks: zeebe:taskDefinition from config/bpmn_job_map.json
  - notify send tasks: task header "channel"
  - message catch events: zeebe:subscription with the correlation key
  - timers: duration read from a process variable
  - data-store associations: removed (incomplete in the diagrams, not used by the engine)
  - splitting exclusive gateways: FEEL conditions and a default flow

Exits with status 1 and a list of problems if anything in the AI Platform process is left
without what the engine needs.

Usage: python scripts/prepare_bpmn.py --src bpmn_tobe --map config/bpmn_job_map.json \
           --conditions config/bpmn_conditions.json --out build/bpmn
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    "bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL",
    "bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI",
    "dc": "http://www.omg.org/spec/DD/20100524/DC",
    "di": "http://www.omg.org/spec/DD/20100524/DI",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "zeebe": "http://camunda.org/schema/zeebe/1.0",
    "modeler": "http://camunda.org/schema/modeler/1.0",
}
for _prefix, _uri in NS.items():
    ET.register_namespace(_prefix, _uri)

JOB_TASKS = ("serviceTask", "sendTask", "businessRuleTask")


def q(prefix: str, tag: str) -> str:
    return f"{{{NS[prefix]}}}{tag}"


def extension_elements(el: ET.Element) -> ET.Element:
    """Return el's bpmn:extensionElements, creating it in the position the BPMN schema requires."""
    found = el.find(q("bpmn", "extensionElements"))
    if found is not None:
        return found
    index = 0
    while index < len(el) and el[index].tag == q("bpmn", "documentation"):
        index += 1
    created = ET.Element(q("bpmn", "extensionElements"))
    el.insert(index, created)
    return created


def set_extension(el: ET.Element, tag: str, attrs: dict[str, str]) -> ET.Element:
    ext = extension_elements(el)
    for old in ext.findall(q("zeebe", tag)):
        ext.remove(old)
    return ET.SubElement(ext, q("zeebe", tag), attrs)


def transform(src: Path, out: Path, job_map: dict, cfg: dict, file_cfg: dict) -> list[str]:
    problems: list[str] = []
    tree = ET.parse(src)
    root = tree.getroot()
    source_id = cfg["source_process_id"]
    new_id = file_cfg["process_id"]

    process = next((p for p in root.findall(q("bpmn", "process")) if p.get("id") == source_id), None)
    if process is None:
        return [f"{src.name}: no process with id {source_id}"]

    root.set(q("modeler", "executionPlatform"), "Camunda Cloud")
    root.set(q("modeler", "executionPlatformVersion"), cfg["execution_platform_version"])

    process.set("id", new_id)
    process.set("name", file_cfg.get("process_name", new_id))
    process.set("isExecutable", "true")
    for participant in root.iter(q("bpmn", "participant")):
        if participant.get("processRef") == source_id:
            participant.set("processRef", new_id)

    # Data-store arrows are documentation. The diagrams draw them without the second end the BPMN
    # schema requires (a dataInputAssociation has no targetRef), and the engine rejects that.
    removed: set[str] = set()
    for parent in list(process.iter()):
        for child in list(parent):
            if child.tag in (q("bpmn", "dataInputAssociation"), q("bpmn", "dataOutputAssociation")):
                removed.add(child.get("id"))
                parent.remove(child)
    for plane in root.iter(q("bpmndi", "BPMNPlane")):
        for edge in list(plane):
            if edge.get("bpmnElement") in removed:
                plane.remove(edge)

    # Job workers
    channels = cfg.get("notify_channels", {})
    for tag in JOB_TASKS:
        for task in process.iter(q("bpmn", tag)):
            task_id = task.get("id")
            job_type = job_map.get(task_id)
            if not job_type:
                problems.append(f"{src.name}: {tag} {task_id} has no entry in the job map")
                continue
            set_extension(task, "taskDefinition", {"type": job_type, "retries": cfg.get("task_retries", "3")})
            if job_type == cfg.get("notify_job_type"):
                headers = set_extension(task, "taskHeaders", {})
                ET.SubElement(headers, q("zeebe", "header"),
                              {"key": "channel", "value": channels.get(task_id, channels.get("default", "inbox"))})

    # Message catch events need a correlation key; message start events do not.
    messages = {m.get("id"): m for m in root.findall(q("bpmn", "message"))}
    keys = file_cfg.get("correlation_keys", {})
    key_by_message: dict[str, str] = {}
    for tag in ("intermediateCatchEvent", "boundaryEvent", "receiveTask"):
        for event in process.iter(q("bpmn", tag)):
            if tag == "receiveTask":
                ref = event.get("messageRef")
            else:
                definition = event.find(q("bpmn", "messageEventDefinition"))
                ref = definition.get("messageRef") if definition is not None else None
            if not ref:
                continue
            event_id = event.get("id")
            key = keys.get(event_id)
            if not key:
                problems.append(f"{src.name}: message catch {event_id} has no correlation key")
                continue
            if key_by_message.setdefault(ref, key) != key:
                problems.append(f"{src.name}: message {ref} is used with two different correlation keys")
                continue
            if ref not in messages:
                problems.append(f"{src.name}: {event_id} refers to unknown message {ref}")
                continue
            set_extension(messages[ref], "subscription", {"correlationKey": key})

    # The engine validates every message that a catch event refers to, also in the Job Seeker process,
    # which never runs. Give those messages a placeholder subscription so the file deploys.
    placeholder = cfg.get("documentation_correlation_key", "=user_id")
    for other in root.findall(q("bpmn", "process")):
        if other is process:
            continue
        for event in other.iter(q("bpmn", "intermediateCatchEvent")):
            definition = event.find(q("bpmn", "messageEventDefinition"))
            ref = definition.get("messageRef") if definition is not None else None
            if ref in messages and ref not in key_by_message:
                set_extension(messages[ref], "subscription", {"correlationKey": placeholder})

    # Timers read their duration from a process variable
    timers = file_cfg.get("timers", {})
    for event in process.iter(q("bpmn", "intermediateCatchEvent")):
        definition = event.find(q("bpmn", "timerEventDefinition"))
        if definition is None:
            continue
        duration = definition.find(q("bpmn", "timeDuration"))
        expression = timers.get(event.get("id"))
        if duration is not None and expression:
            duration.text = expression

    # Splitting exclusive gateways: conditions plus a default flow
    flows = {f.get("id"): f for f in process.findall(q("bpmn", "sequenceFlow"))}
    gateways = file_cfg.get("gateways", {})
    for gateway in process.iter(q("bpmn", "exclusiveGateway")):
        gateway_id = gateway.get("id")
        outgoing = [fid for fid, f in flows.items() if f.get("sourceRef") == gateway_id]
        if len(outgoing) < 2:
            continue
        gw_cfg = gateways.get(gateway_id)
        if not gw_cfg:
            problems.append(f"{src.name}: gateway {gateway_id} splits into {len(outgoing)} flows but has no conditions")
            continue
        conditions, default = gw_cfg.get("conditions", {}), gw_cfg.get("default")
        expected = set(conditions) | ({default} if default else set())
        if expected != set(outgoing):
            problems.append(f"{src.name}: gateway {gateway_id} config covers {sorted(expected)}, "
                            f"diagram has {sorted(outgoing)}")
            continue
        if default:
            gateway.set("default", default)
        for flow_id, expression in conditions.items():
            flow = flows[flow_id]
            for old in flow.findall(q("bpmn", "conditionExpression")):
                flow.remove(old)
            cond = ET.SubElement(flow, q("bpmn", "conditionExpression"),
                                 {q("xsi", "type"): "bpmn:tFormalExpression"})
            cond.text = expression

    if not problems:
        out.parent.mkdir(parents=True, exist_ok=True)
        tree.write(out, encoding="UTF-8", xml_declaration=True)
    return problems


def verify(out: Path, process_id: str) -> list[str]:
    """Re-read a written file and check what the engine will check first."""
    problems: list[str] = []
    root = ET.parse(out).getroot()
    executable = [p for p in root.findall(q("bpmn", "process")) if p.get("isExecutable") == "true"]
    if [p.get("id") for p in executable] != [process_id]:
        problems.append(f"{out.name}: expected exactly one executable process {process_id}")
        return problems
    for tag in JOB_TASKS:
        for task in executable[0].iter(q("bpmn", tag)):
            if task.find(f"{q('bpmn', 'extensionElements')}/{q('zeebe', 'taskDefinition')}") is None:
                problems.append(f"{out.name}: {task.get('id')} has no zeebe:taskDefinition")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", default="bpmn_tobe", type=Path)
    parser.add_argument("--map", default="config/bpmn_job_map.json", type=Path)
    parser.add_argument("--conditions", default="config/bpmn_conditions.json", type=Path)
    parser.add_argument("--out", default="build/bpmn", type=Path)
    args = parser.parse_args()

    job_map = json.loads(args.map.read_text(encoding="utf-8"))
    cfg = json.loads(args.conditions.read_text(encoding="utf-8"))

    problems: list[str] = []
    ids = [f["process_id"] for f in cfg["files"].values()]
    if len(ids) != len(set(ids)):
        problems.append("process ids in the conditions file are not unique")

    written: list[tuple[Path, str]] = []
    for name, file_cfg in cfg["files"].items():
        src = args.src / name
        if not src.is_file():
            problems.append(f"{name}: not found in {args.src}")
            continue
        out = args.out / name
        file_problems = transform(src, out, job_map, cfg, file_cfg)
        problems += file_problems
        if not file_problems:
            written.append((out, file_cfg["process_id"]))

    for out, process_id in written:
        problems += verify(out, process_id)

    if problems:
        print("prepare_bpmn: FAILED", file=sys.stderr)
        for line in problems:
            print(f"  - {line}", file=sys.stderr)
        return 1
    for out, process_id in written:
        print(f"ok {out.as_posix()}  ({process_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
