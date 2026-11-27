"""按资料协议核对签认、暂停、接续与时钟复核。"""
import unittest

from bench import read_policy, read_rows
from ledger import analyze


def scene(events):
    rows = []
    for i, event in enumerate(events, 1):
        row = {"seq": i, "at": i, **event}
        rows.append(row)
    return analyze(rows, read_policy())


def starter_bench_a(**overrides):
    row = {
        "at": 1,
        "device": "benchA",
        "kind": "stage",
        "run": "r1",
        "mode": "starter",
        "part": "intro",
        "boot": 1,
    }
    row.update(overrides)
    return row


class TestSampleScene(unittest.TestCase):
    def setUp(self):
        self.report = analyze(read_rows(), read_policy())
        self.signs = {s["sign_ref"]: s for s in self.report["signs"]}

    def test_confirmed_signs(self):
        self.assertEqual(self.signs[11]["status"], "confirmed")
        self.assertEqual(self.signs[21]["status"], "confirmed")
        self.assertEqual(self.signs[11]["evidence"]["clock_ref"], 4)
        self.assertEqual(self.signs[21]["evidence"]["clock_ref"], 18)

    def test_authority_follows_assignment(self):
        authorities = {a["run"]: a["coach"] for a in self.report["authorities"]}
        self.assertEqual(authorities, {"train-1": "a", "train-2": "b"})

    def test_rejected_actions_are_listed(self):
        actions = {a["ref"]: a for a in self.report["unattributed_actions"]}
        self.assertEqual(actions[7]["status"], "pending")
        self.assertEqual(actions[8]["status"], "manual")
        self.assertEqual(actions[14]["status"], "excluded")
        self.assertIn("已迁至 benchB", "；".join(actions[14]["reasons"]))

    def test_move_preserves_and_blocks(self):
        move = self.report["moves"][0]
        self.assertEqual(move["status"], "blocked")
        self.assertEqual(move["missing_capabilities"], ["dial"])
        self.assertEqual(move["can_start_from"], "lamp")
        self.assertFalse(move["full_result_possible"])
        self.assertEqual([p["sign_ref"] for p in move["preserved"]], [11])

    def test_review_keeps_signed_result(self):
        review = self.report["clock_reviews"][0]
        self.assertEqual(review["original_clock_ref"], 4)
        self.assertEqual([p["sign_ref"] for p in review["preserved"]], [11])
        self.assertIn(10, [v["ref"] for v in review["needs_verification"]])


class TestSignAuthority(unittest.TestCase):
    def test_wrong_coach_cannot_confirm(self):
        report = scene(
            [
                {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
                starter_bench_a(),
                {"device": "benchA", "kind": "attach", "run": "r1", "boot": 1, "accessory": "A1"},
                {"device": "benchA", "kind": "clock", "boot": 1, "offset": 0, "err": 0},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": "pedal", "tick": 2, "source": "learner"},
                {"device": "coach", "kind": "sign", "run": "r1", "part": "intro",
                 "coach": "b", "refs": [5]},
            ]
        )
        sign = report["signs"][0]
        self.assertEqual(sign["status"], "rejected")
        self.assertIn("无资格", "".join(sign["reasons"]))

    def test_shift_change_without_assignment(self):
        report = scene(
            [
                {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
                starter_bench_a(part="intro"),
                {"device": "benchA", "kind": "attach", "run": "r1", "boot": 1, "accessory": "A1"},
                {"device": "benchA", "kind": "clock", "boot": 1, "offset": 0, "err": 0},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": "pedal", "tick": 2, "source": "learner"},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": "lamp", "tick": 3, "source": "learner"},
                {"device": "coach", "kind": "sign", "run": "r1", "part": "intro",
                 "coach": "b", "refs": [5, 6]},
            ]
        )
        # 以为台面已经换到新学员，但本轮交办仍是 a。
        self.assertEqual(report["signs"][0]["status"], "rejected")


class TestStageAndAccessory(unittest.TestCase):
    def test_stage_on_other_part_cannot_confirm(self):
        report = scene(
            [
                {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
                {
                    "device": "benchA",
                    "kind": "stage",
                    "run": "r1",
                    "mode": "starter",
                    "part": "intro",
                    "boot": 1,
                },
                {"device": "benchA", "kind": "attach", "run": "r1", "boot": 1, "accessory": "A1"},
                {"device": "benchA", "kind": "clock", "boot": 1, "offset": 0, "err": 0},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": "dial", "tick": 2, "source": "learner"},
                {"device": "coach", "kind": "sign", "run": "r1", "part": "detail",
                 "coach": "a", "refs": [5]},
            ]
        )
        self.assertEqual(report["signs"][0]["status"], "rejected")
        self.assertIn("实际生效的是 intro", "".join(report["signs"][0]["reasons"]))

    def test_action_on_other_accessory_is_rejected(self):
        report = scene(
            [
                {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
                starter_bench_a(),
                {"device": "benchA", "kind": "attach", "run": "r1", "boot": 1, "accessory": "A1"},
                {"device": "benchA", "kind": "clock", "boot": 1, "offset": 0, "err": 0},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": "pedal", "tick": 2, "source": "learner"},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A2", "name": "lamp", "tick": 3, "source": "learner"},
                {"device": "coach", "kind": "sign", "run": "r1", "part": "intro",
                 "coach": "a", "refs": [5, 6]},
            ]
        )
        sign = report["signs"][0]
        self.assertEqual(sign["status"], "incomplete")
        self.assertEqual(sign["pieces"][1]["kind"], "rejected")
        self.assertEqual(sign["pieces"][1]["code"], "accessory_mismatch")


class TestStepOrderingAndWindow(unittest.TestCase):
    def _sign(self, actions, clock_err=0):
        events = [
            {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
            starter_bench_a(),
            {"device": "benchA", "kind": "attach", "run": "r1", "boot": 1, "accessory": "A1"},
            {"device": "benchA", "kind": "clock", "boot": 1, "offset": 0, "err": clock_err},
        ]
        for name, tick in actions:
            events.append(
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": name, "tick": tick, "source": "learner"}
            )
        events.append(
            {"device": "coach", "kind": "sign", "run": "r1", "part": "intro",
             "coach": "a", "refs": [5, 6]}
        )
        return scene(events)["signs"][0]

    def test_repeated_button_is_not_completion(self):
        sign = self._sign([("lamp", 2), ("lamp", 3)])
        self.assertEqual(sign["status"], "rejected")

    def test_reversed_order_is_rejected(self):
        sign = self._sign([("lamp", 2), ("pedal", 3)])
        self.assertEqual(sign["status"], "rejected")

    def test_gap_beyond_limit_is_rejected(self):
        sign = self._sign([("pedal", 2), ("lamp", 30)])
        self.assertEqual(sign["status"], "rejected")
        self.assertIn("超过步骤上限", "".join(sign["reasons"]))

    def test_gap_within_limit_is_confirmed(self):
        sign = self._sign([("pedal", 2), ("lamp", 20)])
        self.assertEqual(sign["status"], "confirmed")

    def test_overlapping_clock_intervals_are_pending(self):
        sign = self._sign([("pedal", 10), ("lamp", 12)], clock_err=10)
        self.assertEqual(sign["status"], "incomplete")
        self.assertTrue(any("无法由时钟证据区分" in r for r in sign["reasons"]))


class TestPauseWindow(unittest.TestCase):
    def test_action_after_local_pause_is_excluded(self):
        rows = [
            {"seq": 1, "at": 0, "device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
            {"seq": 2, "at": 1, "device": "benchA", "kind": "stage", "run": "r1",
             "mode": "starter", "part": "intro", "boot": 1},
            {"seq": 3, "at": 2, "device": "benchA", "kind": "attach", "run": "r1",
             "boot": 1, "accessory": "A1"},
            {"seq": 4, "at": 3, "device": "benchA", "kind": "clock", "boot": 1,
             "offset": 0, "err": 0},
            {"seq": 5, "at": 4, "device": "benchA", "kind": "pause", "run": "r1",
             "boot": 1, "at_local": 3},
            {"seq": 6, "at": 8, "device": "benchA", "kind": "action", "run": "r1",
             "boot": 1, "accessory": "A1", "name": "pedal", "tick": 5, "source": "learner"},
        ]
        report = analyze(rows, read_policy())
        self.assertEqual(report["unattributed_actions"][0]["status"], "excluded")
        self.assertIn("暂停", "".join(report["unattributed_actions"][0]["reasons"]))

    def test_late_report_is_judged_by_local_time(self):
        # 收到得晚（at=40），但当地 tick 证明发生在暂停前，仍可计入。
        rows = [
            {"seq": 1, "at": 0, "device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
            {"seq": 2, "at": 1, "device": "benchA", "kind": "stage", "run": "r1",
             "mode": "starter", "part": "intro", "boot": 1},
            {"seq": 3, "at": 2, "device": "benchA", "kind": "attach", "run": "r1",
             "boot": 1, "accessory": "A1"},
            {"seq": 4, "at": 3, "device": "benchA", "kind": "clock", "boot": 1,
             "offset": 10, "err": 0},
            {"seq": 5, "at": 40, "device": "benchA", "kind": "action", "run": "r1",
             "boot": 1, "accessory": "A1", "name": "pedal", "tick": 2, "source": "learner"},
            {"seq": 6, "at": 41, "device": "benchA", "kind": "pause", "run": "r1",
             "boot": 1, "at_local": 20},
        ]
        report = analyze(rows, read_policy())
        # 可归属但未被签认引用的动作不列为异常，也不因迟报被排除。
        self.assertEqual(report["unattributed_actions"], [])


class TestMissingEvidence(unittest.TestCase):
    def test_missing_clock_marks_unattributed_actions_pending(self):
        report = scene(
            [
                {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
                {"device": "benchB", "kind": "stage", "run": "r1", "mode": "starter",
                 "part": "intro", "boot": 1},
                {"device": "benchB", "kind": "attach", "run": "r1", "boot": 1, "accessory": "B1"},
                {"device": "benchB", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "B1", "name": "pedal", "tick": 2, "source": "learner"},
                {"device": "benchB", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "B1", "name": "lamp", "tick": 3, "source": "learner"},
                {"device": "coach", "kind": "sign", "run": "r1", "part": "intro",
                 "coach": "a", "refs": [4, 5]},
            ]
        )
        sign = report["signs"][0]
        self.assertEqual(sign["status"], "incomplete")
        self.assertTrue(all(p["kind"] == "pending" for p in sign["pieces"]))
        self.assertEqual(sign["pieces"][0]["code"], "no_clock")

    def test_device_prompt_is_not_a_human_sign(self):
        report = scene(
            [
                {"device": "coach", "kind": "coach_assign", "run": "r1", "coach": "a"},
                starter_bench_a(),
                {"device": "benchA", "kind": "attach", "run": "r1", "boot": 1, "accessory": "A1"},
                {"device": "benchA", "kind": "clock", "boot": 1, "offset": 0, "err": 0},
                {"device": "benchA", "kind": "action", "run": "r1", "boot": 1,
                 "accessory": "A1", "name": "pedal", "tick": 2, "source": "learner"},
                {"device": "benchA", "kind": "prompt", "run": "r1", "name": "done"},
                {"device": "coach", "kind": "sign", "run": "r1", "part": "intro",
                 "coach": "a", "refs": [5, 6]},
            ]
        )
        self.assertEqual([p["ref"] for p in report["device_prompts"]], [6])
        self.assertEqual(report["signs"][0]["pieces"][1]["code"], "not_action")
        self.assertEqual(report["signs"][0]["status"], "incomplete")


class TestIncremental(unittest.TestCase):
    def test_can_replay_up_to_a_cursor(self):
        rows = read_rows()
        partial = analyze(rows, read_policy(), until=11)
        self.assertEqual([s["sign_ref"] for s in partial["signs"]], [11])
        self.assertEqual(partial["signs"][0]["status"], "confirmed")
        self.assertEqual(partial["moves"], [])

    def test_move_reports_stage_not_yet_seen(self):
        rows = read_rows()
        partial = analyze(rows, read_policy(), until=12)
        self.assertEqual(partial["moves"][0]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
