import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/virtuoso-floorplan"
sys.path.insert(0, str(PLUGIN / "scripts"))
import bridge
import build_model
import extract
import floorplan
import fp_lib
import oa_workflow
import render_layout
import reverse_import


class Workflow(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / ("floorplan-test-" + uuid4().hex)
        self.root.mkdir()
        self.work = self.root / "work"
        self.demo = PLUGIN / "examples/demo"
        self.profile = floorplan.profile_at(self.demo / "profile.json")
        self.demo_routing = json.loads((self.demo / "routing-plan.json").read_text(encoding="utf-8-sig"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_shared_layout_and_multi_agent_queue(self):
        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)
        seed = ["node", str(PLUGIN / "scripts/seed.js"), str(self.work)]

        def inspect(layer):
            return json.loads(subprocess.check_output([*seed, "inspect", layer], encoding="utf8"))

        a = inspect("receiver/A")
        b = inspect("receiver/B")
        self.assertEqual(a["blocks"], b["blocks"])
        self.assertEqual(len([q for q in a["blocks"] if q["owner"] == "QA"]), 4)
        self.assertLess(a["matches"][0]["centroidDistance"], 1e-6)
        self.assertFalse(a["overlaps"])
        top = inspect("receiver")
        hard = next(x for x in top["blocks"] if x["id"] == "EN")
        self.assertEqual((hard["kind"], hard["w"], hard["h"]), ("standard", 3, 1.5))

        edit = self.root / "edit.json"
        edit.write_text(json.dumps([{"master": "demo/receiver", "moves": [{"id": "EN", "x": 90, "y": 15}]}]), encoding="utf-8")
        subprocess.run([*seed, "apply", str(edit)], check=True)
        self.assertEqual(next(x for x in inspect("receiver")["blocks"] if x["id"] == "EN")["x"], 90)

        prev = bridge.HERE
        try:
            bridge.HERE = self.work
            bridge.active_design.cache_clear()
            top_name, revision = bridge.active_design()
            store = bridge.Store(self.root / "test.db")
            with patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "ag-conv-1"}, clear=False):
                bound = store.bind_worker()
                self.assertTrue(bound["bound"])
                self.assertEqual(bound["agentName"], "Antigravity")
                # 1. Floorplan action
                ident = str(uuid4())
                snap = dict(layer=top_name, design=revision, action="floorplan", actionOptions={}, userGuidance="保留差分对",
                            blocks=[dict(path=top_name + "/A", x=0, y=0, w=2, h=2, orientation=0)])
                store.submit(ident, snap)
                job = store.claim_next()
                self.assertEqual(job["snapshot"]["userGuidance"], snap["userGuidance"])
                self.assertEqual(store.reply(ident, job["claim"], {"moves": [], "reason": "已复核"})["status"], "ready")
                # 2. Routing action with inline routing
                ident2 = str(uuid4())
                snap2 = dict(snap, action="routing", actionOptions={"showRouting": True})
                store.submit(ident2, snap2)
                job2 = store.claim_next()
                self.assertEqual(store.reply(ident2, job2["claim"], {"routing": {"guardRings": [], "wires": [], "vias": [], "ports": []}, "reason": "已布线"})["status"], "ready")
                # 3. Reverse import action
                ident3 = str(uuid4())
                snap3 = dict(snap, action="reverse_import", actionOptions={"includeRouting": True})
                store.submit(ident3, snap3)
                job3 = store.claim_next()
                self.assertEqual(store.reply(ident3, job3["claim"], {"reloadRouting": True, "reason": "已反向导入"})["status"], "ready")
                # 4. Generate OA action with independentReview option
                ident4 = str(uuid4())
                snap4 = dict(snap, action="generate_oa", actionOptions={"independentReview": True})
                store.submit(ident4, snap4)
                job4 = store.claim_next()
                self.assertTrue(job4["snapshot"]["actionOptions"]["independentReview"])
                self.assertEqual(store.reply(ident4, job4["claim"], {"oaResult": {"verdict": "APPROVE"}, "reason": "已双审签核"})["status"], "ready")
                store.release()
                with self.assertRaises(ValueError):
                    store.claim_next()
            store.close()
        finally:
            bridge.HERE = prev
            bridge.active_design.cache_clear()

    def test_capture_root_terminal_mapping_and_unit_array(self):
        hierarchy = self.demo / "hierarchy.tsv"
        with self.assertRaises(ValueError):
            build_model.build(hierarchy, "demo", "other", self.profile)
        model = build_model.build(hierarchy, "demo", "receiver", self.profile)
        qa = model["cells"]["demo/input_pair"]["items"][0]
        self.assertEqual(qa["deviceNets"]["G"], qa["nets"]["gate"])
        self.assertEqual(qa["mos"]["fingerWidth"], 2)
        self.assertTrue(model["cells"]["logic_demo/enable_buf"]["layoutOnly"])
        code = extract.make_query("demo", 'A"B', self.profile, "/work/h", "/work/g")
        self.assertIn(extract.literal('A"B'), code)
        self.assertNotIn("TOPCELL", code)
        self.assertIn("widthFinger", code)

        # Verify split_units on multi-unit passive device
        item = {"name": "C0", "master": "devices_demo/c_unit", "params": {"m": "4"}, "nets": {"PLUS": "A", "MINUS": "B"}}
        rule = {"kind": "cap", "size_um": [5, 5], "split_units": True}
        out = build_model.leaf(item, rule)
        self.assertEqual(out["unitArray"]["count"], 4)
        self.assertEqual(out["unitArray"]["unitSize"], [5, 5])

    def test_headless_engine_fp_lib_and_routing_audit(self):
        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)
        state_file = self.root / "state.json"
        baseline = fp_lib.dump_baseline(self.work, state_file)
        self.assertIn("demo/input_pair", baseline["masters"])

        rep_all = fp_lib.report_all(self.work, state_file)
        self.assertEqual(rep_all["demo/receiver"]["overlaps"], 0)
        rep_pair = fp_lib.report_module(self.work, "demo/input_pair", state_file)
        self.assertEqual(fp_lib.check_pair_centroid(rep_pair, "QA", "QB"), (0.0, 0.0))

        # Test ABBA helper & zero-overlap export
        poses = fp_lib.place_abba_rows(fp_lib.unit_ids(rep_pair, "QA"), fp_lib.unit_ids(rep_pair, "QB"), 1.36, 2.8, 10.0, 10.0, rows=2)
        self.assertEqual(len(poses), 8)
        exp_res = fp_lib.export_physical_plan(self.work, state_file, edition="test-v1")
        self.assertEqual(exp_res["overlaps"], 0)

        # Demo routing passes recursive cross-hierarchy DRC pre-check cleanly
        proc = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(self.work)], capture_output=True, text=True, check=True)
        audit = json.loads(proc.stdout)
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["totalViolations"], 0)
        self.assertGreater(audit["flattenedMetals"], 40)

        # Inject a deliberate M3 short and verify check_routing catches it
        rt_path = self.work / "dist/routing-plan.js"
        rt = fp_lib.load_js_object(rt_path)
        rt["masters"]["demo/input_pair"]["wires"].append(["M3", "N", 2.0, 0.80, 4.0, 0.80, 0.28, "deliberate_short"])
        fp_lib.save_js_object(rt_path, "ROUTING_PLAN", rt)
        proc_bad = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(self.work)], capture_output=True, text=True)
        self.assertNotEqual(proc_bad.returncode, 0)
        bad_audit = json.loads(proc_bad.stdout)
        self.assertGreater(bad_audit["counts"]["short"], 0)

    def test_reverse_import_oa_blueprint_and_render(self):
        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)

        # 1. Read-only SKILL export & L-shaped polygon scanline decomposition
        skill = reverse_import.make_layout_dump_skill("demo", "input_pair", "/tmp/ip.dump")
        self.assertIn('"r"', skill)
        self.assertIn("dbClose(cv)", skill)
        l_poly = [(0, 0), (4, 0), (4, 1), (1, 1), (1, 3), (0, 3)]
        rects = reverse_import.poly_to_rects(l_poly)
        self.assertEqual(len(rects), 2)
        total_area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in rects)
        self.assertAlmostEqual(total_area, 6.0, places=4)

        dump = self.root / "sample.dump"
        dump.write_text(
            "CELL demo/input_pair 0 0 10 6\n"
            "LBL METAL2 pin \"P\" 1 5\n"
            "RECT METAL2 drawing 0.5 4.8 8.0 5.2 P\n"
            "PATH METAL3 drawing 0.3 1 1 8 2 OUT 1,1 8,1 8,2\n"
            "POLY METAL1 drawing 0 0 4 3 TAIL 0,0 4,0 4,1 1,1 1,3 0,3\n"
            "VIA VIA23 1 5 0.85 4.85 1.15 5.15\n",
            encoding="utf-8",
        )
        imp = reverse_import.import_dump_to_workspace(self.work, dump, "demo/input_pair")
        self.assertEqual(imp["wires"], 5)
        self.assertEqual(imp["vias"], 1)
        self.assertEqual(imp["ports"], 1)

        # 2. OA blueprint with copy-on-write naming & independent review toggle
        self.assertEqual(oa_workflow.safe_copy_name("input_pair", "gemini", 1), "input_pair_gemini")
        self.assertEqual(oa_workflow.safe_copy_name("input_pair", "gemini", 2), "input_pair_gemini_v2")
        bp_file = self.root / "bp.json"
        bp = oa_workflow.export_oa_blueprint(self.work, "demo/input_pair", bp_file, agent_tag="ai", independent_review=True)
        self.assertEqual(bp["copyOnWriteTarget"]["cell"], "input_pair_ai")
        self.assertTrue(bp["independentReview"]["enabled"])
        self.assertEqual(len(bp["independentReview"]["rounds"]), 2)
        self.assertEqual(len(bp["signoffChecklist"]), 6)

        # 3. Headless PNG render with routing overlay
        png = self.root / "pair.png"
        render_layout.render_module(self.work, "demo/input_pair", png, show_routing=True)
        self.assertTrue(png.exists() and png.stat().st_size > 10_000)

    def test_v1_1_replica_signoff_snapshot_and_abutment(self):
        # 1. Copy-on-write replica SKILL generation
        skill = extract.make_replica_skill("demo", "receiver", "receiver_codex")
        self.assertIn('"r"', skill)
        self.assertIn("dbCopyCellView", skill)
        self.assertIn("dbPurge", skill)
        with self.assertRaises(ValueError):
            extract.make_replica_skill("demo", "receiver", "receiver")

        # 2. Upfront signoff & metal rules persistence
        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)
        sc = json.loads((self.work / "dist/signoff-config.json").read_text(encoding="utf-8"))
        self.assertEqual(sc["signoff"]["drc_rules"], "demo/calibre_drc.rules")
        self.assertEqual(sc["signoff"]["lvs_rules"], "demo/calibre_lvs.rules")

        # 3. Live browser snapshot truth + MOS & resistor native segSp abutment calibration
        snap_file = self.root / "live_snap.json"
        snap_payload = {
            "id": str(uuid4()),
            "claim": "test",
            "snapshot": {
                "master": "demo/input_pair",
                "overlapPairs": [],
                "blocks": [
                    # 2 abutted MOS fingers moved to live x=10.00 and x=11.36 (not workspace default!)
                    {"path": "receiver/A/QA@1.1", "owner": "QA", "master": "devices_demo/n_unit", "kind": "nmos", "orientation": 0, "x": 10.00, "y": 5.00, "w": 1.36, "h": 2.80, "nets": {}},
                    {"path": "receiver/A/QB@1.1", "owner": "QB", "master": "devices_demo/n_unit", "kind": "nmos", "orientation": 0, "x": 11.36, "y": 5.00, "w": 1.36, "h": 2.80, "nets": {}},
                    # 1 active resistor (estimated 1.60 um) + 1 flanking dummy (estimated 1.60 um) with 0.25 um web gap
                    {"path": "receiver/A/RD", "owner": "RD", "master": "devices_demo/r_unit", "kind": "res", "orientation": 0, "x": 0.0, "y": 2.00, "w": 10.0, "h": 1.60, "nets": {}},
                    {"path": "receiver/A/RD_DUM", "owner": "RD_DUM", "master": "devices_demo/r_unit", "kind": "res", "orientation": 0, "x": 0.0, "y": 0.15, "w": 10.0, "h": 1.60, "nets": {}},
                ],
            },
        }
        snap_file.write_text(json.dumps(snap_payload), encoding="utf-8")
        bp_file = self.root / "bp_live.json"
        bp = oa_workflow.export_oa_blueprint(self.work, "demo/input_pair", bp_file, agent_tag="codex", snapshot_path=snap_file)
        self.assertEqual(bp["coordinateSource"], "live_browser_snapshot")
        self.assertEqual(bp["missingSignoffRules"], [])
        self.assertEqual(bp["signoffConfig"]["drc_rules"], "demo/calibre_drc.rules")
        # MOS row detected as 1 abutted group of 2 fingers at live shifted x
        self.assertEqual(len(bp["abutment"]["mosGroups"]), 1)
        self.assertEqual(bp["abutment"]["mosGroups"][0]["count"], 2)
        # Resistor + dummy stack detected & aligned at exact native w + segSp = 1.00 + 0.25 = 1.25 um center-to-center!
        self.assertEqual(len(bp["abutment"]["resistorGroups"]), 1)
        rm = bp["abutment"]["resistorGroups"][0]["members"]
        self.assertAlmostEqual(abs(rm[1]["oaAlignedCenter"][1] - rm[0]["oaAlignedCenter"][1]), 1.25, places=3)


if __name__ == "__main__":
    unittest.main()
