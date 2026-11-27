"""按资料协议核对合成演练的互动、签认与带教接续。

这里只处理合成教具的按钮、灯、脚踏与台面记录，用来验证教学互动
流程，不评定真实健康状况，也不给出任何处置方案。
"""

from __future__ import annotations

STATUS_CONFIRMED = "confirmed"
STATUS_INCOMPLETE = "incomplete"
STATUS_REJECTED = "rejected"

# 设备自己的提示、就绪或自动收尾都不等于带教人的正式签认。
DEVICE_PROMPT_KINDS = {"prompt", "cue", "notice", "auto", "ready", "hint", "alarm"}
PAUSE_KINDS = {"pause", "resume"}


def _last(items, pred=None):
    found = None
    for item in items:
        if pred is None or pred(item):
            found = item
    return found


class _Index:
    """按 seq 排好的观测，便于按“当时已收到”的范围取状态。"""

    def __init__(self, rows, policy):
        self.rows = sorted(rows, key=lambda r: r["seq"])
        self.policy = policy
        self.segments = policy.get("segments", {})
        self.devices = policy.get("devices", {})
        self.by_seq = {r["seq"]: r for r in self.rows}
        self.assigns = [r for r in self.rows if r["kind"] == "coach_assign"]
        self.stages = [r for r in self.rows if r["kind"] == "stage"]
        self.attaches = [r for r in self.rows if r["kind"] == "attach"]
        self.clocks = [r for r in self.rows if r["kind"] == "clock"]
        self.pauses = [r for r in self.rows if r["kind"] in PAUSE_KINDS]
        self.actions = [r for r in self.rows if r["kind"] == "action"]
        self.signs = [r for r in self.rows if r["kind"] == "sign"]
        self.moves = [r for r in self.rows if r["kind"] == "move"]
        self.reviews = [r for r in self.rows if r["kind"] == "clock_review"]

    def upto(self, seq, items):
        return [r for r in items if r["seq"] <= seq]


def _assignment(index, run, seq):
    return _last(index.upto(seq, index.assigns), lambda r: r.get("run") == run)


def _active_device(index, run, seq):
    """本轮当前使用的台面：最后一次 move 的目标，否则取最后一次 stage 的台面。"""
    move = _last(index.upto(seq, index.moves), lambda r: r.get("run") == run)
    if move is not None:
        return move.get("to"), move
    stage = _last(index.upto(seq, index.stages), lambda r: r.get("run") == run)
    return (stage.get("device") if stage else None), None


def _stage_for(index, run, device, seq):
    return _last(
        index.upto(seq, index.stages),
        lambda r: r.get("run") == run and r.get("device") == device,
    )


def _unit_of(stage):
    return (stage.get("device"), stage.get("run"), stage.get("boot"))


def _attach_for(index, unit, seq):
    device, run, boot = unit
    return _last(
        index.upto(seq, index.attaches),
        lambda r: r.get("device") == device
        and r.get("run") == run
        and r.get("boot") == boot,
    )


def _clock_for(index, unit, seq):
    device, _run, boot = unit
    return _last(
        index.upto(seq, index.clocks),
        lambda r: r.get("device") == device and r.get("boot") == boot,
    )


def _pause_intervals(index, unit, seq):
    """当地暂停区间；右端 None 表示尚未恢复。按当地生效秒排序。"""
    device, run, boot = unit
    events = [
        r
        for r in index.upto(seq, index.pauses)
        if r.get("device") == device
        and r.get("run") in (None, run)
        and r.get("boot") in (None, boot)
    ]
    events.sort(key=lambda r: (r.get("at_local", r.get("at")), r["seq"]))
    intervals = []
    open_start = None
    for row in events:
        local = row.get("at_local", row.get("at"))
        if row["kind"] == "pause":
            if open_start is None:
                open_start = local
        elif open_start is not None:
            intervals.append((open_start, local))
            open_start = None
    if open_start is not None:
        intervals.append((open_start, None))
    return intervals


def _pause_refs(index, unit, seq):
    device, run, boot = unit
    return [
        r["seq"]
        for r in index.upto(seq, index.pauses)
        if r.get("device") == device
        and r.get("run") in (None, run)
        and r.get("boot") in (None, boot)
    ]


def _site_interval(action, clock):
    if clock is None or "tick" not in action:
        return None
    return (
        action["tick"] + clock.get("offset", 0) - clock.get("err", 0),
        action["tick"] + clock.get("offset", 0) + clock.get("err", 0),
    )


def _window_verdict(lo, hi, stage_at, pauses):
    """动作区间是否完整落在可练习的当地区间内。"""
    if stage_at is not None and hi < stage_at:
        return "rejected", "早于台面确认生效的时间"
    for start, end in pauses:
        if hi <= start:
            continue
        if end is not None and lo >= end:
            continue
        if lo >= start and (end is None or hi <= end):
            return "rejected", "动作落在当地暂停区间内"
        return "pending", "动作区间跨过暂停/恢复边界，不能确定发生在可练习区间"
    return "ok", None


def _piece(row, unit, stage, attach, clock, pauses, expected_steps):
    """核对单条 action 能否作为本段第某步的教学证据。"""
    device, run, boot = unit
    piece = {
        "ref": row["seq"],
        "name": row.get("name"),
        "source": row.get("source"),
        "device": row.get("device"),
        "boot": row.get("boot"),
        "accessory": row.get("accessory"),
        "received_at": row.get("at"),
        "site_s": None,
        "clock_ref": clock["seq"] if clock else None,
        "kind": None,
        "code": None,
        "message": None,
    }

    if row.get("run") != run:
        piece.update(kind="rejected", code="other_run", message="动作属于其他轮次")
        return piece
    if row.get("source") != "learner":
        piece.update(
            kind="manual",
            code="manual_source",
            message="非学员来源（手动/调试）的亮灯或按钮不进入教学结果",
        )
        return piece
    if row.get("device") != device or row.get("boot") != boot:
        piece.update(
            kind="rejected",
            code="unit_mismatch",
            message="动作不属于当前台面与本次开机的同一组教具",
        )
        return piece
    if attach is None:
        piece.update(
            kind="pending", code="no_attach", message="尚未确认当前佩戴的模拟辅具"
        )
        return piece
    if row.get("accessory") != attach.get("accessory"):
        piece.update(
            kind="rejected",
            code="accessory_mismatch",
            message="动作不属于当前佩戴的模拟辅具（%s）"
            % attach.get("accessory"),
        )
        return piece
    if row["seq"] < attach["seq"]:
        piece.update(
            kind="rejected", code="before_attach", message="动作发生在辅具佩戴确认之前"
        )
        return piece
    if row.get("name") not in expected_steps:
        piece.update(
            kind="rejected",
            code="step_not_in_segment",
            message="动作 %s 不属于本段步骤" % row.get("name"),
        )
        return piece

    interval = _site_interval(row, clock)
    if interval is None:
        piece.update(
            kind="pending", code="no_clock", message="缺少该组教具的时钟证据，待查"
        )
        return piece
    piece["site_s"] = [interval[0], interval[1]]
    lo, hi = interval
    if stage.get("at") is not None and hi < stage.get("at"):
        piece.update(
            kind="rejected",
            code="before_stage",
            message="动作早于台面确认本段生效的时间",
        )
        return piece

    verdict, reason = _window_verdict(lo, hi, stage.get("at"), pauses)
    if verdict != "ok":
        piece.update(kind=verdict, code="window", message=reason)
        return piece

    piece.update(kind="ok")
    return piece


def _timing_verdict(ok_pieces, max_gap):
    """按教具时钟核对先后与间隔；返回 ok / pending / rejected。"""
    verdict = "ok"
    notes = []
    for first, second in zip(ok_pieces, ok_pieces[1:]):
        if first["site_s"][1] >= second["site_s"][0]:
            verdict = "pending"
            notes.append(
                "seq %s 与 seq %s 的先后无法由时钟证据区分，待查"
                % (first["ref"], second["ref"])
            )
            continue
        gap = second["site_s"][0] - first["site_s"][1]
        if max_gap is not None and gap > max_gap:
            return "rejected", [
                "seq %s 到 seq %s 的可证明间隔至少 %s 秒，超过步骤上限 %s 秒"
                % (first["ref"], second["ref"], gap, max_gap)
            ]
    return verdict, notes


def _evaluate_sign(sign, index, clock_override=None):
    run = sign.get("run")
    part = sign.get("part")
    coach = sign.get("coach")
    out = {
        "sign_ref": sign["seq"],
        "run": run,
        "part": part,
        "coach": coach,
        "status": STATUS_REJECTED,
        "reasons": [],
        "steps": [],
        "pieces": [],
        "expected_steps": [],
        "device": None,
        "boot": None,
        "mode": None,
        "accessory": None,
        "evidence": {},
    }

    assignment = _assignment(index, run, sign["seq"])
    authority_ok = True
    if assignment is None:
        authority_ok = False
        out["reasons"].append("本轮没有带教交办记录，签认无依据")
    else:
        out["evidence"]["assign_ref"] = assignment["seq"]
        out["evidence"]["assigned_coach"] = assignment.get("coach")
        if assignment.get("coach") != coach:
            authority_ok = False
            out["reasons"].append(
                "本轮交办给带教 %s，seq %s 的正式确认由 %s 签认，无资格"
                % (assignment.get("coach"), sign["seq"], coach)
            )

    device, move = _active_device(index, run, sign["seq"])
    if move is not None:
        out["evidence"]["move_ref"] = move["seq"]
    out["device"] = device

    stage = _stage_for(index, run, device, sign["seq"]) if device else None
    if stage is None:
        out["reasons"].append("台面没有本轮该部分的实际生效记录")
        return out

    out.update(
        boot=stage.get("boot"),
        mode=stage.get("mode"),
        evidence_ref=None,
    )
    out["evidence"]["stage_ref"] = stage["seq"]
    out["evidence"]["stage_part"] = stage.get("part")
    out["evidence"]["stage_mode"] = stage.get("mode")

    modes = index.devices.get(device, {}).get("modes", [])
    if modes and stage.get("mode") not in modes:
        out["reasons"].append(
            "台面模式 %s 不在 %s 的设备能力内" % (stage.get("mode"), device)
        )
        return out
    if stage.get("part") != part:
        out["reasons"].append(
            "台面实际生效的是 %s（模式 %s），不是本签认的 %s"
            % (stage.get("part"), stage.get("mode"), part)
        )
        return out

    segment = index.segments.get(part)
    if segment is None:
        out["reasons"].append("资料中没有该练习段的步骤约定")
        return out
    expected = list(segment.get("steps", []))
    max_gap = segment.get("max_gap_s")
    out["expected_steps"] = expected
    out["accessory"] = None

    unit = _unit_of(stage)
    attach = _attach_for(index, unit, sign["seq"])
    if attach is not None:
        out["accessory"] = attach.get("accessory")
        out["evidence"]["attach_ref"] = attach["seq"]
    else:
        out["evidence"]["attach_ref"] = None
        out["reasons"].append("当前台面没有已确认的辅具佩戴")

    clock = None
    if clock_override is not None and clock_override.get("device") == device and clock_override.get("boot") == stage.get("boot"):
        clock = clock_override
        out["evidence"]["clock_ref"] = clock_override["seq"]
        out["evidence"]["clock_revised"] = True
    else:
        clock = _clock_for(index, unit, sign["seq"])
        out["evidence"]["clock_ref"] = clock["seq"] if clock else None
    if clock is None:
        out["reasons"].append("该组教具没有时钟证据，动作时间待查")

    pauses = _pause_intervals(index, unit, sign["seq"])
    out["evidence"]["pause_refs"] = _pause_refs(index, unit, sign["seq"])

    pieces = []
    for ref in sign.get("refs", []):
        row = index.by_seq.get(ref)
        if row is None:
            pieces.append(
                {
                    "ref": ref,
                    "name": None,
                    "kind": "pending",
                    "code": "missing_ref",
                    "message": "引用的观测不存在",
                    "site_s": None,
                }
            )
            continue
        if row.get("kind") != "action":
            pieces.append(
                {
                    "ref": ref,
                    "name": row.get("name"),
                    "kind": "rejected",
                    "code": "not_action",
                    "message": "签认引用不是动作观测",
                    "site_s": None,
                }
            )
            continue
        pieces.append(_piece(row, unit, stage, attach, clock, pauses, expected))
    out["pieces"] = pieces

    ok_pieces = sorted(
        (p for p in pieces if p["kind"] == "ok"),
        key=lambda p: ((p["site_s"][0] + p["site_s"][1]), p["ref"]),
    )
    names = [p["name"] for p in ok_pieces]

    for i, step in enumerate(expected):
        matched = ok_pieces[i] if i < len(ok_pieces) and ok_pieces[i]["name"] == step else None
        if matched is not None:
            out["steps"].append(
                {
                    "name": step,
                    "status": "confirmed",
                    "ref": matched["ref"],
                    "site_s": matched["site_s"],
                }
            )
            continue
        candidate = next(
            (p for p in pieces if p["name"] == step and p["kind"] != "ok"), None
        )
        if candidate is not None:
            out["steps"].append(
                {
                    "name": step,
                    "status": candidate["kind"],
                    "ref": candidate["ref"],
                    "reason": candidate["message"],
                }
            )
        else:
            out["steps"].append({"name": step, "status": "missing"})

    timing, notes = _timing_verdict(ok_pieces, max_gap)
    out["reasons"].extend(notes)

    if not authority_ok:
        status = STATUS_REJECTED
    elif names == expected and timing == "ok":
        status = STATUS_CONFIRMED
    elif names == expected and timing == "pending":
        status = STATUS_INCOMPLETE
    elif names == expected and timing == "rejected":
        status = STATUS_REJECTED
    elif names == expected[: len(names)]:
        status = STATUS_INCOMPLETE
        if len(names) < len(expected) and not any(
            p["kind"] == "pending" for p in pieces
        ):
            out["reasons"].append("引用没有覆盖本段的全部步骤，尚未完成")
    else:
        status = STATUS_REJECTED
        out["reasons"].append("动作序列与本段步骤不符（多余、重复或次序错误）")

    out["status"] = status
    return out


def _evaluate_move(move, index, sign_reports):
    run = move.get("run")
    target = move.get("to")
    part = move.get("part")
    out = {
        "ref": move["seq"],
        "run": run,
        "to": target,
        "part": part,
        "coach": move.get("coach"),
        "status": "blocked",
        "notes": [],
        "missing_capabilities": [],
        "can_start_from": None,
        "full_result_possible": None,
        "preserved": [],
    }

    stage = _last(
        [
            r
            for r in index.stages
            if r["seq"] > move["seq"]
            and r.get("device") == target
            and r.get("run") == run
        ]
    )
    if stage is None:
        out["status"] = "pending"
        out["notes"].append("目标台面尚未确认本轮该部分的实际生效记录")
    else:
        out["actual_stage"] = {
            "ref": stage["seq"],
            "part": stage.get("part"),
            "mode": stage.get("mode"),
            "boot": stage.get("boot"),
        }
        if stage.get("part") != part:
            out["notes"].append(
                "目标台面实际停在 %s/%s（seq %s），不是本次接续的 %s；不能把旧轮的亮灯当成新一段"
                % (stage.get("part"), stage.get("mode"), stage["seq"], part)
            )

    caps = set(index.devices.get(target, {}).get("capabilities", []))
    steps = list(index.segments.get(part, {}).get("steps", []))
    missing = [step for step in steps if step not in caps]
    out["missing_capabilities"] = missing
    if missing:
        first_supported = next((i for i, s in enumerate(steps) if s in caps), None)
        out["can_start_from"] = (
            steps[first_supported] if first_supported is not None else None
        )
        out["full_result_possible"] = False
        out["notes"].append(
            "目标台面 %s 不提供 %s，无法从 %s 的首步开始完整演练；"
            "只能从教学允许的边界 %s 起做局部练习，不能构成 %s 的正式确认"
            % (
                target,
                "、".join(missing),
                part,
                out["can_start_from"],
                part,
            )
        )
    elif stage is not None and stage.get("part") == part:
        out["status"] = "ready"
        out["full_result_possible"] = True

    preserved = [
        s
        for s in sign_reports
        if s["run"] == run
        and s["status"] == STATUS_CONFIRMED
        and s["sign_ref"] < move["seq"]
    ]
    out["preserved"] = [
        {
            "part": s["part"],
            "sign_ref": s["sign_ref"],
            "device": s["device"],
            "steps": [st["name"] for st in s["steps"]],
        }
        for s in preserved
    ]
    if preserved:
        out["notes"].append(
            "已确认结果保留在历史中（seq %s），搬迁后不重来"
            % "、".join(str(s["sign_ref"]) for s in preserved)
        )

    assignment = _assignment(index, run, move["seq"])
    if assignment is not None and move.get("coach") != assignment.get("coach"):
        out["notes"].append(
            "move 记录带到带教 %s，但本轮交办仍是 %s；若由 %s 正式确认，需要新的 coach_assign"
            % (move.get("coach"), assignment.get("coach"), move.get("coach"))
        )

    return out


def _evaluate_review(review, index):
    device = review.get("device")
    boot = review.get("boot")
    refs = set(review.get("refs", []))
    out = {
        "review_ref": review["seq"],
        "device": device,
        "boot": boot,
        "revised_clock": {"offset": review.get("offset"), "err": review.get("err")},
        "original_clock_ref": None,
        "affected_signs": [],
        "preserved": [],
        "needs_verification": [],
        "note": "复核只修订 clock 证据，不改写已签认结果；需要补验的部分单独列出",
    }

    original_clock = _clock_for(index, (device, None, boot), review["seq"])
    if original_clock is not None:
        out["original_clock_ref"] = original_clock["seq"]

    for sign in index.signs:
        if sign["seq"] >= review["seq"]:
            continue
        before = _evaluate_sign(sign, index)
        if sign["seq"] not in refs and before["evidence"].get("clock_ref") not in refs:
            continue
        after = _evaluate_sign(sign, index, clock_override=review)
        out["affected_signs"].append(
            {
                "sign_ref": sign["seq"],
                "before": before["status"],
                "after_review": after["status"],
            }
        )
        if before["status"] == STATUS_CONFIRMED:
            out["preserved"].append(
                {
                    "sign_ref": sign["seq"],
                    "status": STATUS_CONFIRMED,
                    "clock_ref": before["evidence"].get("clock_ref"),
                }
            )
        for piece in after["pieces"]:
            if piece["kind"] in ("pending", "rejected") and piece.get("site_s"):
                out["needs_verification"].append(
                    {
                        "lesson": sign["seq"],
                        "ref": piece["ref"],
                        "name": piece.get("name"),
                        "site_s": piece["site_s"],
                        "reason": piece.get("message"),
                    }
                )
    return out


def _classify_action(row, index):
    """未被签认引用的动作，说明它为何不能进入本轮练习反馈。"""
    run = row.get("run")
    reasons = []
    if row.get("source") != "learner":
        return "manual", [
            "非学员来源（手动/调试）的亮灯或按钮，只作调试，不进入教学结果"
        ]

    device, move = _active_device(index, run, row["seq"])
    if device is None:
        return "pending", ["本轮尚未确认实际使用的台面"]
    if move is not None and row.get("device") != device:
        reasons.append(
            "来自已迁出的台面 %s（seq %s 已迁至 %s）"
            % (row.get("device"), move["seq"], device)
        )
        local_stage = _stage_for(index, run, row.get("device"), row["seq"])
        if local_stage is not None:
            steps = index.segments.get(local_stage.get("part"), {}).get("steps", [])
            if row.get("name") not in steps:
                reasons.append(
                    "动作 %s 也不属于该台面当时生效的 %s 段"
                    % (row.get("name"), local_stage.get("part"))
                )
        return "excluded", reasons
    if row.get("device") != device:
        reasons.append("来源台面不是本轮当前台面")
        return "excluded", reasons

    stage = _stage_for(index, run, device, row["seq"])
    if stage is None:
        return "pending", ["台面没有本轮该部分的实际生效记录"]
    unit = _unit_of(stage)
    attach = _attach_for(index, unit, row["seq"])
    clock = _clock_for(index, unit, row["seq"])
    pauses = _pause_intervals(index, unit, row["seq"])
    steps = index.segments.get(stage.get("part"), {}).get("steps", [])

    if row.get("boot") != stage.get("boot"):
        reasons.append("动作的开机批次与当前台面不一致")
    if attach is None:
        reasons.append("尚未确认当前佩戴的模拟辅具")
    elif row.get("accessory") != attach.get("accessory"):
        reasons.append("动作不属于当前佩戴的模拟辅具（%s）" % attach.get("accessory"))
    if row.get("name") not in steps:
        reasons.append("动作不属于当前 %s 段的步骤" % stage.get("part"))

    interval = _site_interval(row, clock)
    if interval is None:
        reasons.append("缺少时钟证据，时间待查")
        return "pending", reasons

    verdict, why = _window_verdict(
        interval[0], interval[1], stage.get("at"), pauses
    )
    if verdict != "ok":
        reasons.append(
            "%s（动作区间 [%s, %s]，收到于 %s 秒）"
            % (why, interval[0], interval[1], row.get("at"))
        )
    if reasons:
        status = "pending" if verdict == "pending" else "excluded"
        return status, reasons
    return "unreferenced", ["动作本身可归属，但没有被任何签认引用，未进入练习反馈"]


def _unattributed(index, sign_reports):
    referenced = set()
    entries = {}
    for sign in sign_reports:
        for piece in sign["pieces"]:
            referenced.add(piece["ref"])
            if piece["kind"] == "ok":
                continue
            entry = entries.setdefault(
                piece["ref"],
                {
                    "ref": piece["ref"],
                    "run": sign["run"],
                    "name": piece.get("name"),
                    "source": piece.get("source"),
                    "device": piece.get("device"),
                    "accessory": piece.get("accessory"),
                    "site_s": piece.get("site_s"),
                    "status": piece["kind"],
                    "reasons": [],
                },
            )
            if piece.get("message"):
                entry["reasons"].append(piece["message"])

    for row in index.actions:
        if row["seq"] in referenced:
            continue
        status, reasons = _classify_action(row, index)
        if status == "unreferenced":
            continue
        clock = None
        device = row.get("device")
        stage = _stage_for(index, row.get("run"), device, row["seq"])
        if stage is not None:
            clock = _clock_for(index, _unit_of(stage), row["seq"])
        interval = _site_interval(row, clock)
        entries[row["seq"]] = {
            "ref": row["seq"],
            "run": row.get("run"),
            "name": row.get("name"),
            "source": row.get("source"),
            "device": device,
            "accessory": row.get("accessory"),
            "site_s": [interval[0], interval[1]] if interval else None,
            "status": status,
            "reasons": reasons,
        }
    return [entries[k] for k in sorted(entries)]


def _runs(index, sign_reports):
    runs = {}
    for row in index.rows:
        if row["kind"] not in ("coach_assign", "stage", "move", "attach"):
            continue
        run = row.get("run")
        if run is None:
            continue
        info = runs.setdefault(
            run,
            {
                "coach": None,
                "assign_ref": None,
                "device": None,
                "stages": [],
                "moves": [],
                "accessories": [],
                "confirmed_parts": [],
            },
        )
        if row["kind"] == "coach_assign":
            info["coach"] = row.get("coach")
            info["assign_ref"] = row["seq"]
        elif row["kind"] == "stage" and row["seq"] not in [
            s["ref"] for s in info["stages"]
        ]:
            info["stages"].append(
                {
                    "ref": row["seq"],
                    "device": row.get("device"),
                    "part": row.get("part"),
                    "mode": row.get("mode"),
                    "boot": row.get("boot"),
                }
            )
            info["device"] = row.get("device")
        elif row["kind"] == "move":
            info["moves"].append({"ref": row["seq"], "to": row.get("to"), "part": row.get("part")})
            info["device"] = row.get("to")
        elif row["kind"] == "attach":
            info["accessories"].append(
                {
                    "ref": row["seq"],
                    "device": row.get("device"),
                    "boot": row.get("boot"),
                    "accessory": row.get("accessory"),
                }
            )
    for sign in sign_reports:
        if sign["status"] == STATUS_CONFIRMED:
            info = runs.setdefault(sign["run"], {})
            info.setdefault("confirmed_parts", []).append(
                {"part": sign["part"], "sign_ref": sign["sign_ref"], "device": sign["device"]}
            )
    return runs


def analyze(rows, policy, until=None):
    """核对到 until（含）为止的观测，返回可直接序列化的报告。"""
    rows = sorted(
        (r for r in rows if until is None or r["seq"] <= until),
        key=lambda r: r["seq"],
    )
    index = _Index(rows, policy)
    sign_reports = [_evaluate_sign(sign, index) for sign in index.signs]
    moves = [_evaluate_move(move, index, sign_reports) for move in index.moves]
    reviews = [_evaluate_review(review, index) for review in index.reviews]
    unattributed = _unattributed(index, sign_reports)
    prompts = [
        {
            "ref": r["seq"],
            "kind": r["kind"],
            "run": r.get("run"),
            "device": r.get("device"),
        }
        for r in index.rows
        if r["kind"] in DEVICE_PROMPT_KINDS
    ]

    authorities = []
    for run, info in _runs(index, sign_reports).items():
        if info.get("coach"):
            authorities.append(
                {
                    "run": run,
                    "coach": info["coach"],
                    "assign_ref": info.get("assign_ref"),
                    "note": "本轮正式确认只属于交办给的那名带教",
                }
            )

    return {
        "until": until,
        "observation_count": len(rows),
        "runs": _runs(index, sign_reports),
        "signs": sign_reports,
        "moves": moves,
        "clock_reviews": reviews,
        "unattributed_actions": unattributed,
        "device_prompts": prompts,
        "device_prompt_note": "设备提示、就绪或自动收尾不代替带教人的正式结束与确认",
        "authorities": authorities,
    }


# ---------------------------------------------------------------------------
# 供带教查看的文字摘要
# ---------------------------------------------------------------------------

_STATUS_TEXT = {
    STATUS_CONFIRMED: "已确认",
    STATUS_INCOMPLETE: "未完成/待查",
    STATUS_REJECTED: "签认不成立",
    "ok": "可归属",
    "pending": "待查",
    "excluded": "已排除",
    "manual": "手动/调试",
}


def _fmt_site(piece):
    if not piece.get("site_s"):
        return "场地秒未知"
    return "场地秒 [%s, %s]" % tuple(piece["site_s"])


def render_text(report):
    lines = []
    lines.append("合成演练核对（%s 条观测）" % report["observation_count"])
    for run, info in report.get("runs", {}).items():
        parts = []
        if info.get("coach"):
            parts.append("带教 %s（seq %s）" % (info["coach"], info.get("assign_ref")))
        if info.get("device"):
            parts.append("当前台面 %s" % info["device"])
        lines.append("")
        lines.append("%s  %s" % (run, "，".join(parts)))
        for stage in info.get("stages", []):
            lines.append(
                "  台面生效 %s/%s 模式 %s boot %s（seq %s）"
                % (
                    stage["device"],
                    stage["part"],
                    stage["mode"],
                    stage["boot"],
                    stage["ref"],
                )
            )
        for acc in info.get("accessories", []):
            lines.append(
                "  辅具 %s 于 %s boot %s（seq %s）"
                % (acc["accessory"], acc["device"], acc["boot"], acc["ref"])
            )
        for sign in report["signs"]:
            if sign["run"] != run:
                continue
            lines.append(
                "  签认 seq %s：%s / %s，带教 %s -> %s"
                % (
                    sign["sign_ref"],
                    sign["part"],
                    sign["device"],
                    sign["coach"],
                    _STATUS_TEXT.get(sign["status"], sign["status"]),
                )
            )
            if sign.get("accessory"):
                lines.append("    当前辅具 %s，时钟 seq %s" % (
                    sign["accessory"], sign["evidence"].get("clock_ref")
                ))
            for step in sign["steps"]:
                if step["status"] == "confirmed":
                    lines.append(
                        "    %s <- seq %s  %s"
                        % (step["name"], step["ref"], _fmt_site(step))
                    )
                else:
                    detail = step.get("reason") or "缺少证据"
                    lines.append("    %s -> %s（%s）" % (
                        step["name"], _STATUS_TEXT.get(step["status"], step["status"]), detail
                    ))
            for piece in sign["pieces"]:
                if piece["kind"] in ("ok",):
                    continue
                lines.append(
                    "    引用 seq %s %s：%s（%s）"
                    % (
                        piece["ref"],
                        piece.get("name"),
                        _STATUS_TEXT.get(piece["kind"], piece["kind"]),
                        piece.get("message"),
                    )
                )
            for reason in sign["reasons"]:
                lines.append("    说明：%s" % reason)

    for move in report.get("moves", []):
        lines.append("")
        lines.append(
            "接续 seq %s：%s 迁到 %s，续办 %s（%s）"
            % (
                move["ref"],
                move["run"],
                move["to"],
                move["part"],
                {"ready": "可续办", "blocked": "受阻", "pending": "待查"}.get(
                    move["status"], move["status"]
                ),
            )
        )
        for note in move["notes"]:
            lines.append("  %s" % note)
        if move.get("preserved"):
            refs = "、".join(str(p["sign_ref"]) for p in move["preserved"])
            lines.append("  保留已确认结果：seq %s" % refs)

    for review in report.get("clock_reviews", []):
        lines.append("")
        lines.append(
            "时钟复核 seq %s：%s boot %s 改为 offset %s err %s（原 clock seq %s）"
            % (
                review["review_ref"],
                review["device"],
                review["boot"],
                review["revised_clock"]["offset"],
                review["revised_clock"]["err"],
                review["original_clock_ref"],
            )
        )
        for item in review["preserved"]:
            lines.append(
                "  保留原签认 seq %s（%s，时钟 seq %s）"
                % (
                    item["sign_ref"],
                    _STATUS_TEXT.get(item["status"], item["status"]),
                    item["clock_ref"],
                )
            )
        for item in review["affected_signs"]:
            lines.append(
                "  若改用复核时钟重新核对签认 seq %s：原先 %s，现在会得到 %s（不改变已签认结果）"
                % (
                    item["sign_ref"],
                    _STATUS_TEXT.get(item["before"], item["before"]),
                    _STATUS_TEXT.get(item["after_review"], item["after_review"]),
                )
            )
        for item in review["needs_verification"]:
            lines.append(
                "  需补验：seq %s %s %s（%s）"
                % (item["ref"], item["name"], item["site_s"], item["reason"])
            )

    if report.get("unattributed_actions"):
        lines.append("")
        lines.append("未进入本轮练习反馈的动作：")
        for item in report["unattributed_actions"]:
            lines.append(
                "  seq %s %s/%s %s：%s"
                % (
                    item["ref"],
                    item["run"],
                    item["name"],
                    _STATUS_TEXT.get(item["status"], item["status"]),
                    "；".join(item["reasons"]),
                )
            )

    if report.get("device_prompts"):
        lines.append("")
        lines.append("设备提示（不构成人的结束）：")
        for item in report["device_prompts"]:
            lines.append("  seq %s %s %s" % (item["ref"], item["kind"], item["run"]))
    return "\n".join(lines)
