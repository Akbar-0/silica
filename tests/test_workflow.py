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
            with patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "ag-conv-1", "CLAUDE_CODE_SESSION_ID": "", "CLAUDE_SESSION_ID": "", "CODEX_THREAD_ID": "", "FLOORPLAN_CHAT_ID": "", "FLOORPLAN_AGENT_NAME": ""}, clear=False):
                bound = store.bind_worker()
                self.assertTrue(bound["bound"])
                self.assertEqual(bound["agentName"], "Antigravity")
                # 1. Floorplan action
                ident = str(uuid4())
                snap = dict(layer=top_name, design=revision, action="floorplan", actionOptions={}, userGuidance="Keep the differential pair",
                            blocks=[dict(path=top_name + "/A", x=0, y=0, w=2, h=2, orientation=0)])
                store.submit(ident, snap)
                job = store.claim_next()
                self.assertEqual(job["snapshot"]["userGuidance"], snap["userGuidance"])
                self.assertEqual(store.reply(ident, job["claim"], {"moves": [], "reason": "Reviewed"})["status"], "ready")
                # 2. Routing action with inline routing
                ident2 = str(uuid4())
                snap2 = dict(snap, action="routing", actionOptions={"showRouting": True})
                store.submit(ident2, snap2)
                job2 = store.claim_next()
                self.assertEqual(store.reply(ident2, job2["claim"], {"routing": {"guardRings": [], "wires": [], "vias": [], "ports": []}, "reason": "Routed"})["status"], "ready")
                # 3. Reverse import action
                ident3 = str(uuid4())
                snap3 = dict(snap, action="reverse_import", actionOptions={"includeRouting": True})
                store.submit(ident3, snap3)
                job3 = store.claim_next()
                self.assertEqual(store.reply(ident3, job3["claim"], {"reloadRouting": True, "reason": "Reverse import done"})["status"], "ready")
                # 4. Generate OA action with independentReview option
                ident4 = str(uuid4())
                snap4 = dict(snap, action="generate_oa", actionOptions={"independentReview": True})
                store.submit(ident4, snap4)
                job4 = store.claim_next()
                self.assertTrue(job4["snapshot"]["actionOptions"]["independentReview"])
                self.assertEqual(store.reply(ident4, job4["claim"], {"oaResult": {"verdict": "APPROVE"}, "reason": "Dual review signed off"})["status"], "ready")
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

    def test_v1_2_builtin_mailbox_ciw_link(self):
        import threading
        import time
        import fp_link

        # 1. Verify SKILL generation & link-init CLI
        il_out = self.root / "fp_link.il"
        info = fp_link.deploy_ciw_skill("/home/demo_user/.fp_link", out=il_out)
        self.assertEqual(info["ciw_load_command"], 'load("/home/demo_user/.fp_link/fp_link.il")')
        skill_text = il_out.read_text(encoding="utf-8")
        self.assertIn("ipcBeginProcess", skill_text)
        self.assertIn("errsetstring", skill_text)
        self.assertIn("ipcGetPid", skill_text)
        self.assertIn("fpLinkStop", skill_text)

        # 2. Spin up a simulated local CIW mailbox session (PID 42424)
        mb_root = self.root / "mb_root"
        sess = mb_root / "fp_ciw_42424"
        (sess / "inbox").mkdir(parents=True)
        (sess / "outbox").mkdir(parents=True)
        (sess / "session.json").write_text(
            json.dumps({"protocol": "fp-mailbox-v1", "pid": 42424, "host": "simhost", "cwd": "/work", "dir": str(sess)}),
            encoding="utf-8",
        )
        stop_ev = threading.Event()
        seen_payloads = []

        def fake_ciw_loop():
            while not stop_ev.is_set():
                for req in sorted((sess / "inbox").glob("*.req")):
                    req_id = req.stem
                    code = req.read_text(encoding="utf-8").strip()
                    req.unlink()
                    seen_payloads.append(code)
                    if code == "ipcGetPid()":
                        ok, val, err = 1, "42424", ""
                    elif code == "1+2":
                        ok, val, err = 1, "3", ""
                    elif "BOOM" in code:
                        ok, val, err = 0, "", '("Error: simulated BOOM")'
                    else:
                        ok, val, err = 1, '("REPLICA_OK" "demo" "receiver_fp" ("schematic"))', ""
                    resp = (
                        f"FP_LINK_V1\nOK {ok}\nPID 42424\n"
                        f"VAL_BEGIN {req_id}\n{val}\nVAL_END {req_id}\n"
                        f"ERR_BEGIN {req_id}\n{err}\nERR_END {req_id}\n"
                    )
                    tmp = sess / "outbox" / f"{req_id}.tmp"
                    tmp.write_text(resp, encoding="utf-8")
                    tmp.replace(sess / "outbox" / f"{req_id}.res")
                time.sleep(0.05)

        t = threading.Thread(target=fake_ciw_loop, daemon=True)
        t.start()
        try:
            with fp_link.MailboxClient(mb_root, pid=42424, mount=mb_root, poll_interval=0.05) as client:
                sessions = client.list_sessions()
                self.assertEqual(len(sessions), 1)
                self.assertEqual(sessions[0]["pid"], 42424)
                self.assertEqual(client.handshake_virtuoso_pid(timeout=5.0), 42424)

                res_ok = client.execute_skill("1+2", timeout=5.0)
                self.assertTrue(res_ok.ok)
                self.assertEqual(res_ok.output, "3")
                self.assertEqual(res_ok.pid, 42424)

                res_err = client.execute_skill('error("BOOM")', timeout=5.0)
                self.assertFalse(res_err.ok)
                self.assertTrue(any("BOOM" in e for e in res_err.errors))

            # 3. Verify floorplan.py CLI link-status & eval-skill with PID check
            st_proc = subprocess.run(
                [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "link-status", "--mailbox", str(mb_root), "--mailbox-mount", str(mb_root), "--pid", "42424"],
                capture_output=True, text=True, check=True,
            )
            st_json = json.loads(st_proc.stdout)
            self.assertTrue(st_json["live"]["ok"])
            self.assertEqual(st_json["live"]["pid"], 42424)

            ev_proc = subprocess.run(
                [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "eval-skill", "--mailbox", str(mb_root), "--mailbox-mount", str(mb_root), "--pid", "42424", "--code", "1+2"],
                capture_output=True, text=True, check=True,
            )
            ev_json = json.loads(ev_proc.stdout)
            self.assertTrue(ev_json["ok"])
            self.assertEqual(ev_json["output"], "3")
        finally:
            stop_ev.set()
            t.join(timeout=2.0)

    def test_v1_3_pcell_calibration_plate_shorts_opens_and_rebuild(self):
        import pcell_calibrate

        # 1. Build a small capacitor-bank schematic & publish workspace with estimated 11x11 cap size
        h = self.root / "cal_h.tsv"
        g = self.root / "cal_g.tsv"
        h.write_text(
            "CELL\tdemo\tcap_top\tnil\n"
            "PIN\tINP\nPIN\tOUTP\n"
            "INST\tC0\tpdk\tmimcap_demo\n"
            "PAR\tw\t\"10u\"\nPAR\tl\t\"10u\"\nPAR\tm\t\"2\"\n"
            "NET\tPLUS\tOUTP\nNET\tMINUS\tINP\n",
            encoding="utf-8",
        )
        g.write_text(
            'CELL\t("demo" "cap_top" ((0 0) (10 10)))\n'
            'SYM\t(1 ((0 0) (2 2)) 0)\n'
            'S\t("rect" "device" "drawing" ((0 0) (2 2)))\n'
            'INST\t("C0" "pdk" "mimcap_demo" 1 ((2 2) "R0" 1) ((2 2) (4 4)))\n'
            'PINS\t("C0" (("PLUS" "OUTP") ("MINUS" "INP")))\n',
            encoding="utf-8",
        )
        prof = {
            "devices": {
                "pdk/mimcap_demo": {"kind": "cap", "split_units": True, "size_um": [11.0, 11.0]},
            },
            "signoff": {"drc_rules": "demo/drc.rules", "lvs_rules": "demo/lvs.rules"},
        }
        floorplan.publish(self.work, h, g, "demo", "cap_top", prof)

        # 2. Verify collect_unique_pcells & SKILL generator (zero-artifact unwindProtect)
        design_before = fp_lib.load_design(self.work)
        variants = pcell_calibrate.collect_unique_pcells(design_before, prof)
        self.assertEqual(len(variants), 1)
        self.assertEqual(variants[0]["sig"], "pdk/mimcap_demo|w=10u,l=10u")
        sk = pcell_calibrate.make_calibration_skill("demo", variants, "/tmp/cal.tsv")
        self.assertIn("unwindProtect", sk)
        self.assertIn("ddDeleteObj", sk)

        # 3. Apply calibrated real PCell TSV (real 14.8 x 14.8 um bBox, M6=PLUS plate & M5=MINUS plate)
        cal_tsv = self.root / "cal.tsv"
        cal_tsv.write_text(
            "PCELL\tpdk/mimcap_demo|w=10u,l=10u\tcap\t-2.4000\t-2.4000\t12.4000\t12.4000\n"
            "TERM\tpdk/mimcap_demo|w=10u,l=10u\tPLUS\tMETAL6\t0.0000\t0.0000\t10.0000\t10.0000\n"
            "TERM\tpdk/mimcap_demo|w=10u,l=10u\tMINUS\tMETAL5\t-0.4000\t-0.4000\t10.4000\t10.4000\n",
            encoding="utf-8",
        )
        subprocess.run(
            [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "calibrate-pcells",
             "--work", str(self.work), "--from-tsv", str(cal_tsv), "--apply"],
            check=True, capture_output=True, text=True,
        )
        design_after = fp_lib.load_design(self.work)
        sch_after = fp_lib.load_js_object(self.work / "dist/schematic-data.js")
        # 1:1 calibrated size & schematic revision synchronized!
        self.assertEqual(design_after["cells"]["demo/cap_top"]["items"][0]["unitArray"]["unitSize"], [14.8, 14.8])
        self.assertEqual(design_after["revision"], sch_after["revision"])

        # 4. Place C0@1 at (0,0) and C0@2 at (16,0); test device-plate short catching vs same-net bridge!
        fp_lib.save_js_object(self.work / "dist/physical-plan.js", "PHYSICAL_PLAN", {
            "revision": design_after["revision"],
            "edition": "cal-test",
            "masters": {"demo/cap_top": {"C0@1": [0.0, 0.0, 0], "C0@2": [16.0, 0.0, 0]}},
            "notes": {},
        })

        # 4a. Foreign-net M5 (OUTP) crossing over C0@1's M5 MINUS plate (INP) MUST fail with device_plate_short!
        fp_lib.save_js_object(self.work / "dist/routing-plan.js", "ROUTING_PLAN", {
            "revision": design_after["revision"],
            "edition": "bad-plate",
            "masters": {
                "demo/cap_top": {
                    "guardRings": [],
                    "wires": [["M5", "OUTP", 2.0, 7.4, 24.0, 7.4, 1.0, "bad_m5_over_minus"]],
                    "vias": [],
                    "ports": [{"name": "OUTP", "net": "OUTP", "layer": "M5", "x": 2.0, "y": 7.4}],
                }
            },
        })
        proc_bad = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(self.work)], capture_output=True, text=True)
        self.assertNotEqual(proc_bad.returncode, 0)
        bad_audit = json.loads(proc_bad.stdout)
        self.assertGreater(bad_audit["counts"]["devicePlateShort"], 0)

        # 4b. Clean routing: same-net M5 (INP) bridging MINUS plates + same-net M6 (OUTP) bridging PLUS plates -> 0 violations!
        fp_lib.save_js_object(self.work / "dist/routing-plan.js", "ROUTING_PLAN", {
            "revision": design_after["revision"],
            "edition": "clean-plate",
            "masters": {
                "demo/cap_top": {
                    "guardRings": [],
                    "wires": [
                        ["M5", "INP", 7.4, 7.4, 23.4, 7.4, 2.0, "cap_minus_m5"],
                        ["M6", "OUTP", 7.4, 7.4, 23.4, 7.4, 2.0, "cap_plus_m6"],
                    ],
                    "vias": [],
                    "ports": [
                        {"name": "INP", "net": "INP", "layer": "M5", "x": 7.4, "y": 7.4},
                        {"name": "OUTP", "net": "OUTP", "layer": "M6", "x": 23.4, "y": 7.4},
                    ],
                }
            },
        })
        proc_ok = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(self.work)], capture_output=True, text=True, check=True)
        ok_audit = json.loads(proc_ok.stdout)
        self.assertTrue(ok_audit["ok"])
        self.assertEqual(ok_audit["devicePlates"], 4)
        self.assertEqual(ok_audit["totalViolations"], 0)

        # 5. Export oa-blueprint and verify strict 1:1 calibrationAudit & exact oaTerminals!
        bp_out = self.root / "bp_cal.json"
        bp = oa_workflow.export_oa_blueprint(self.work, "demo/cap_top", bp_out, agent_tag="test")
        self.assertEqual(bp["schema"], "oa-blueprint-v1.4")
        self.assertTrue(bp["calibrationAudit"]["isStrictOneToOne"])
        self.assertEqual(bp["calibrationAudit"]["maxSizeMismatchUm"], 0.0)
        self.assertIn("PLUS", bp["blocks"][0]["oaTerminals"])
        self.assertEqual(bp["blocks"][0]["oaTerminals"]["PLUS"][0]["layer"], "METAL6")

    def test_v1_3_1_plan_hash_rotated_render_and_calibre_signoff(self):
        import calibre_signoff

        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)
        state_file = self.root / "state_v131.json"
        st = fp_lib.dump_baseline(self.work, state_file)

        # 1. planHash changes whenever exported masters change, even under identical edition string
        exp1 = fp_lib.export_physical_plan(self.work, state_file, edition="same-edition")
        self.assertIn("planHash", exp1)
        self.assertEqual(len(exp1["planHash"]), 12)
        phys1 = fp_lib.load_js_object(self.work / "dist/physical-plan.js")
        self.assertEqual(phys1["planHash"], exp1["planHash"])

        # Re-exporting identical state yields identical planHash
        exp1_dup = fp_lib.export_physical_plan(self.work, state_file, edition="same-edition")
        self.assertEqual(exp1_dup["planHash"], exp1["planHash"])

        # Mutate a block & rotate submodule receiver/A (demo/input_pair) by 90 deg (o=1) in parent demo/receiver
        rep_pair_before = fp_lib.report_module(self.work, "demo/input_pair", state_file)
        w0, h0 = rep_pair_before["bbox"]["w"], rep_pair_before["bbox"]["h"]
        # Ensure asymmetric submodule bbox so a 90-deg swap is unambiguous
        self.assertNotAlmostEqual(w0, h0, places=2)

        st["masters"]["demo/input_pair"]["RD"][0] += 5.0
        st["masters"]["demo/receiver"]["A"][2] = 1
        # Keep B clear of rotated A so zero-overlap gate passes
        st["masters"]["demo/receiver"]["B"][0] += 30.0
        state_file.write_text(json.dumps(st, indent=2), encoding="utf-8")

        exp2 = fp_lib.export_physical_plan(self.work, state_file, edition="same-edition")
        self.assertNotEqual(exp2["planHash"], exp1["planHash"])

        # 2. Rotated submodule report & render MUST preserve unrotated local w/h (not swapped!)
        rep_pair_rot = fp_lib.report_module(self.work, "demo/input_pair", state_file)
        expected_w = max(b["x"] + b["w"] for b in rep_pair_rot["blocks"] if b["w"] > 0) - min(b["x"] for b in rep_pair_rot["blocks"] if b["w"] > 0)
        expected_h = max(b["y"] + b["h"] for b in rep_pair_rot["blocks"] if b["h"] > 0) - min(b["y"] for b in rep_pair_rot["blocks"] if b["h"] > 0)
        self.assertAlmostEqual(rep_pair_rot["bbox"]["w"], expected_w, places=2)
        self.assertAlmostEqual(rep_pair_rot["bbox"]["h"], expected_h, places=2)
        self.assertGreater(rep_pair_rot["bbox"]["w"], rep_pair_rot["bbox"]["h"])

        png_rot = self.root / "pair_rotated_parent.png"
        rend_rep = render_layout.render_module(self.work, "demo/input_pair", png_rot, state_path=state_file, show_routing=True)
        self.assertAlmostEqual(rend_rep["bbox"]["w"], expected_w, places=2)
        self.assertAlmostEqual(rend_rep["bbox"]["h"], expected_h, places=2)
        self.assertTrue(png_rot.exists() and png_rot.stat().st_size > 10_000)

        # 3. Generic Calibre signoff script generator & thread-cap guard
        signoff_dir = self.root / "signoff_run"
        with self.assertRaises(ValueError):
            calibre_signoff.generate_signoff_bundle(
                out_dir=signoff_dir,
                cell="receiver_ai",
                gds_path="/proj/receiver_ai.gds",
                cdl_path="/proj/receiver_ai.cdl",
                work_dir=self.work,
                stages=["drc", "lvs"],
                threads=9,  # exceeds demo profile max_threads=5
            )

        prep_proc = subprocess.run(
            [
                sys.executable, str(PLUGIN / "scripts/floorplan.py"), "signoff-prep",
                "--work", str(self.work),
                "--cell", "receiver_ai",
                "--gds", "/proj/receiver_ai.gds",
                "--cdl", "/proj/receiver_ai.cdl",
                "--out-dir", str(signoff_dir),
                "--stages", "drc,antenna,lvs,pex",
                "--threads", "2",
                "--scheduler", "bsub",
                "--remote-dir", "/proj/signoff_run",
            ],
            capture_output=True, text=True, check=True,
        )
        mf = json.loads(prep_proc.stdout)
        self.assertEqual(mf["stages"], ["drc", "antenna", "lvs", "pex"])
        self.assertEqual(mf["threads"], 2)
        self.assertEqual(mf["maxThreads"], 5)
        self.assertIn("bsub -n 2", mf["submitCommand"])
        # Verify strict LF endings in generated SVRF and shell scripts
        for fname in ("run_drc.svrf", "run_antenna.svrf", "run_lvs.svrf", "run_pex.svrf", "run_signoff.sh"):
            raw_bytes = (signoff_dir / fname).read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes)

        # 4. Generic Calibre report parser: failing run (--strict exits non-zero) then clean run (overallPass=True)
        (signoff_dir / "receiver_ai.drc.summary").write_text(
            "TOTAL DRC RuleChecks Executed:  120\n"
            "TOTAL DRC Results Generated:    3 (7)\n"
            "RULECHECK M1.S.1 ............... TOTAL Result Count = 2 (5)\n"
            "RULECHECK VIA1.S.1 ............. TOTAL Result Count = 1 (2)\n",
            encoding="utf-8",
        )
        (signoff_dir / "receiver_ai.ant.summary").write_text(
            "TOTAL DRC RuleChecks Executed:  24\n"
            "TOTAL DRC Results Generated:    0 (0)\n",
            encoding="utf-8",
        )
        (signoff_dir / "receiver_ai.lvs.report").write_text(
            "OVERALL COMPARISON RESULTS\n"
            "  #   #    INCORRECT\n"
            "CELL SUMMARY\n"
            "  Ports:         10    12\n"
            "  Nets:          40    42\n"
            "  Instances:     80    80\n"
            "  Property Errors: 2\n",
            encoding="utf-8",
        )
        (signoff_dir / "receiver_ai.erc.summary").write_text(
            "TOTAL ERC RuleChecks Executed:  10\n"
            "TOTAL ERC Results Generated:    1 (1)\n"
            "RULECHECK floating.nwell ....... TOTAL Result Count = 1 (1)\n",
            encoding="utf-8",
        )
        (signoff_dir / "receiver_ai.pex.report").write_text(
            "PEX Extraction Completed\nTotal Resistors: 1200\nTotal Capacitors: 3400\n",
            encoding="utf-8",
        )

        bad_proc = subprocess.run(
            [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "signoff-parse", "--dir", str(signoff_dir), "--strict"],
            capture_output=True, text=True,
        )
        self.assertNotEqual(bad_proc.returncode, 0)
        bad_rep = json.loads(bad_proc.stdout)
        self.assertFalse(bad_rep["overallPass"])
        self.assertEqual(bad_rep["stages"]["drc"]["totalHier"], 3)
        self.assertEqual(bad_rep["stages"]["drc"]["totalFlat"], 7)
        self.assertEqual(bad_rep["stages"]["drc"]["rules"][0]["rule"], "M1.S.1")
        self.assertTrue(bad_rep["stages"]["antenna"]["passed"])
        self.assertEqual(bad_rep["stages"]["lvs"]["status"], "INCORRECT")
        self.assertEqual(bad_rep["stages"]["lvs"]["propertyErrors"], 2)
        self.assertEqual(bad_rep["stages"]["erc"]["totalFlat"], 1)
        self.assertEqual(bad_rep["stages"]["pex"]["resistors"], 1200)

        # Now replace failing reports with clean results and verify overallPass=True with --strict exit 0
        (signoff_dir / "receiver_ai.drc.summary").write_text(
            "TOTAL DRC RuleChecks Executed:  120\n"
            "TOTAL DRC Results Generated:    0 (0)\n",
            encoding="utf-8",
        )
        (signoff_dir / "receiver_ai.lvs.report").write_text(
            "OVERALL COMPARISON RESULTS\n"
            "  #   #    CORRECT\n"
            "CELL SUMMARY\n"
            "  Ports:         12    12\n"
            "  Nets:          42    42\n"
            "  Instances:     80    80\n",
            encoding="utf-8",
        )
        (signoff_dir / "receiver_ai.erc.summary").write_text(
            "TOTAL ERC RuleChecks Executed:  10\n"
            "TOTAL ERC Results Generated:    0 (0)\n",
            encoding="utf-8",
        )
        ok_proc = subprocess.run(
            [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "signoff-parse", "--dir", str(signoff_dir), "--strict"],
            capture_output=True, text=True, check=True,
        )
        ok_rep = json.loads(ok_proc.stdout)
        self.assertTrue(ok_rep["overallPass"])
        self.assertEqual(ok_rep["stages"]["lvs"]["status"], "CORRECT")
        self.assertTrue(ok_rep["stages"]["lvs"]["ports"]["matched"])

    def test_v1_3_2_reverse_import_pathseg_guardring_and_abutment(self):
        """Verify v1.3.2 OA pathSeg + VIA net dump/parse, auto 4-bar GuardRing extraction,
        1:1 Y-flipped reverse placement with orientation offset, and legal MOS abutment tolerance."""
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import reverse_import

        # 1. SKILL exporter emits pathSeg and VIA net names
        skill_code = reverse_import.make_layout_dump_skill("demo", "input_pair", "/tmp/out.dump")
        self.assertIn('ot == "pathSeg"', skill_code)
        self.assertIn("PATHSEG", skill_code)
        self.assertIn("v~>net~>name", skill_code)

        # 2. Parse dump with PATHSEG, VIA net, 4-bar M1_NACTIVE guard ring, and head-to-head + shared-S/D MOS
        tmp = Path(tempfile.mkdtemp(prefix="floorplan-test-v132-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        work = tmp / "work"
        subprocess.run(
            [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "demo", "--work", str(work)],
            check=True, capture_output=True, text=True,
        )
        # Inspect demo/input_pair blocks to craft a realistic OA dump matching its MOS unit sizes
        rep_proc = subprocess.run(
            ["node", str(PLUGIN / "scripts/engine.js"), str(work), "report", "-", "demo/input_pair"],
            check=True, capture_output=True, text=True,
        )
        rep = json.loads(rep_proc.stdout)
        blks = rep["blocks"]
        self.assertGreaterEqual(len(blks), 2)
        bw, bh = blks[0]["w"], blks[0]["h"]

        # Place blocks as abutting rows (shared S/D horizontal + 0.05 um vertical well-endcap touch)
        # surrounded by a 4-bar M1_NACTIVE guard ring plus PATHSEG metal wires and named VIAs
        dump_lines = [
            f"CELL demo/input_pair -4.0 -4.0 {bw * 4 + 4.0:.3f} {bh * 2 + 4.0:.3f}",
        ]
        # Half of blocks on top row (R180), half on bottom row (R0) with 0.05 um vertical NWELL margin overlap
        half = max(1, len(blks) // 2)
        for idx, b in enumerate(blks):
            col = idx % half
            row = idx // half
            # Overlap slightly along X (shared S/D abutment: pitch = bw - 0.15)
            x0 = col * max(0.5, bw - 0.15)
            y0 = (bh - 0.05) if row == 0 else 0.0
            orient = "R180" if row == 0 else "R0"
            dump_lines.append(
                f"INST {b['id']} pmos_demo {orient} {x0:.3f} {y0:.3f} {x0:.3f} {y0:.3f} {x0 + bw:.3f} {y0 + bh:.3f}"
            )
        # 4-bar M1_NACTIVE guard ring around the devices
        gx0, gy0, gx1, gy1 = -3.0, -3.0, bw * 4 + 3.0, bh * 2 + 3.0
        dump_lines.extend([
            f"INST GR_BOT M1_NACTIVE R0 0 0 {gx0:.3f} {gy0:.3f} {gx1:.3f} {gy0 + 1.0:.3f}",
            f"INST GR_TOP M1_NACTIVE R0 0 0 {gx0:.3f} {gy1 - 1.0:.3f} {gx1:.3f} {gy1:.3f}",
            f"INST GR_L M1_NACTIVE R0 0 0 {gx0:.3f} {gy0 + 0.5:.3f} {gx0 + 1.0:.3f} {gy1 - 0.5:.3f}",
            f"INST GR_R M1_NACTIVE R0 0 0 {gx1 - 1.0:.3f} {gy0 + 0.5:.3f} {gx1:.3f} {gy1 - 0.5:.3f}",
            f"PATHSEG METAL2 drawing 0.28 0.0 1.0 {bw:.3f} 1.0 INP",
            f"PATHSEG METAL3 drawing 0.32 1.0 0.0 1.0 {bh:.3f} OUTP",
            f"VIA M3_M2 1.0 1.0 0.8 0.8 1.2 1.2 OUTP",
            f'LBL METAL2 pin "VDD" 0.0 {gy1 - 0.5:.3f}',
        ])
        dump_path = tmp / "input_pair.dump"
        dump_path.write_text("\n".join(dump_lines) + "\n", encoding="utf-8")

        moves_path = tmp / "reply.json"
        res = reverse_import.import_dump_to_workspace(
            work, dump_path, "demo/input_pair",
            moves_out=moves_path, apply_placement=True,
        )
        self.assertEqual(res["wires"], 2)
        self.assertEqual(res["vias"], 1)
        self.assertEqual(res["matchedBlocks"], len(blks))
        self.assertTrue(res["placementApplied"])

        # Verify routing-plan.js contains standard outer/inner guardRing + named VIA + PATHSEG wires
        import fp_lib
        rt = fp_lib.load_js_object(work / "dist" / "routing-plan.js")["masters"]["demo/input_pair"]
        self.assertEqual(len(rt["guardRings"]), 1)
        gr = rt["guardRings"][0]
        self.assertEqual(gr["type"], "GUARD_NW")
        self.assertEqual(gr["net"], "VDD")
        self.assertEqual(len(gr["outer"]), 4)
        self.assertEqual(len(gr["inner"]), 4)
        self.assertEqual(rt["vias"][0][1], "OUTP")
        self.assertTrue(any(w[7] == "imported_pathseg" and w[1] == "INP" for w in rt["wires"]))

        # Verify engine reports 0 overlaps with legal shared-S/D + 0.05 um well-endcap abutment
        rep_after = json.loads(subprocess.run(
            ["node", str(PLUGIN / "scripts/engine.js"), str(work), "report", "-", "demo/input_pair"],
            check=True, capture_output=True, text=True,
        ).stdout)
        self.assertEqual(rep_after["overlaps"], 0)

    def test_virtuoso_write_guard(self):
        guard = PLUGIN / "hooks/guard_virtuoso.py"
        tmp = Path(tempfile.mkdtemp(prefix="floorplan-guard-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "run.sh").write_text("#!/bin/sh\npython3 floorplan.py eval-skill --pid 1 --code 't'\n", encoding="utf-8")
        (tmp / "safe.sh").write_text("echo hello\n", encoding="utf-8")

        def ask(command=None, mode="auto", tool="Bash", **tool_input):
            event = {"tool_name": tool, "permission_mode": mode, "cwd": str(tmp), "tool_input": tool_input or {"command": command}}
            p = subprocess.run([sys.executable, str(guard)], input=json.dumps(event).encode(), capture_output=True, check=True)
            return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout.strip() else None

        fp = 'python3 "/opt/silica/scripts/floorplan.py"'
        for cmd in (
            fp + " eval-skill --pid 1 --mailbox /m --code 'list(1 2)'",
            fp + " \\\n  eval-skill --pid 1 --code x",
            "cd /x && F=floorplan.py; python3 $F eval-skill --pid 1 --file write.il",
            fp + " prepare-replica --lib l --top t --pid 1 --mailbox /m",
            fp + " capture --lib l --top t --pid 1 --create-replica --work w",
            fp + " capture --lib l --top t --pid 1 --create-rep --work w",
            fp + " calibrate-pcells --work w --pid 1 --apply",
            fp + " prepare-replica --lib l --top t --pid 1; echo --out",
            "python3 fp_link.py exec --pid 1 --code x",
            "python3 -c 'import fp_link'",
            "ssh eda 'python3 floorplan.py eval-skill --pid 1 --code x'",
            "bash run.sh",
            "cat run.sh | sh",
            "grep eval-skill x > /h/.fp_link/fp_ciw_1/a.req",
            "ls $(python3 floorplan.py eval-skill --pid 1)",
            "echo x > /home/me/.fp_link/fp_ciw_12/req",
            "grep x y; " + fp + " eval-skill --pid 1 --code x",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(ask(cmd), "ask")
                self.assertEqual(ask(cmd, mode="bypassPermissions"), "deny")
        for cmd in (
            'grep -n "procedure\\|load(" /h/.fp_link/fp_link.il | head -30', "cat a.py | grep eval-skill 2>/dev/null; ls",
            "ls -la", "bash safe.sh", "grep -rn eval-skill docs", "git status",
            fp + " demo --work workspaces/demo", fp + " audit-routing --work w",
            fp + " capture --lib l --top t --pid 1 --work w --remote-dir /x --ssh h",
            fp + " prepare-replica --lib l --top t --out replica.il",
            fp + " calibrate-pcells --work w --from-tsv cal.tsv --apply",
            fp + " link-status --mailbox /m --pid 1", fp + " eval-skill --help",
            f'python3 "{PLUGIN}/scripts/bridge.py" --work w wait --until-request',
            f'python3 "{PLUGIN}/scripts/fp_link.py" status',
        ):
            with self.subTest(cmd=cmd):
                self.assertIsNone(ask(cmd))
        self.assertEqual(ask(tool="Write", file_path="/h/.fp_link/fp_ciw_12/a.req", content="x"), "ask")
        self.assertIsNone(ask(tool="Write", file_path="/h/notes.md", content="eval-skill"))
        broken = subprocess.run([sys.executable, str(guard)], input=b"not json", capture_output=True, check=True)
        self.assertEqual(json.loads(broken.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_guard_ring_audit(self):
        import fp_lib
        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)
        rt_path = self.work / "dist/routing-plan.js"
        clean = fp_lib.load_js_object(rt_path)

        def audit(edit):
            rt = json.loads(json.dumps(clean))
            edit(rt["masters"]["demo/input_pair"]["guardRings"][0], rt["masters"]["demo/receiver"]["guardRings"][0])
            fp_lib.save_js_object(rt_path, "ROUTING_PLAN", rt)
            p = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(self.work)], capture_output=True, text=True)
            return json.loads(p.stdout)

        base = audit(lambda pair, top: None)
        self.assertTrue(base["ok"])
        self.assertEqual(base["flattenedGuardRings"], 3)
        self.assertEqual((base["advisoryCounts"]["guardRingOverlap"], base["advisoryCounts"]["guardRingDevice"]), (0, 0))

        # The rings the demo used to ship with: A and B overlap, and B covers the EN buffer.
        def old_rings(pair, top):
            pair.update(outer=[-1.85, -0.55, 8.2, 6.25], inner=[-1.45, -0.15, 7.8, 5.85])
            top.update(outer=[-2.2, -0.8, 8.6, 12.15], inner=[-1.9, -0.5, 8.3, 11.85])
        old = audit(old_rings)
        self.assertFalse(old["ok"])
        self.assertEqual(old["counts"]["guardRingShort"], 0)
        self.assertIn(("B/GR_PSUB_PAIR", "EN"), [(v["ring"], v["block"]) for v in old["violations"] if v["type"] == "guard_ring_block"])
        self.assertIn(("A/GR_PSUB_PAIR", "B/GR_PSUB_PAIR"), [(v["ringA"], v["ringB"]) for v in old["advisories"] if v["type"] == "guard_ring_overlap"])

        # Same geometry on different supplies is a short.
        def other_net(pair, top):
            old_rings(pair, top)
            top["net"] = "VDD"
        self.assertGreater(audit(other_net)["counts"]["guardRingShort"], 0)

    def test_process_checks_and_multiplier(self):
        import fp_lib, build_model, oa_workflow, pcell_calibrate
        floorplan.publish(self.work, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile, routing_seed=self.demo_routing)
        rules = self.root / "rules.json"
        rt_path = self.work / "dist/routing-plan.js"

        def audit(extra, wires=(), vias=()):
            rules.write_text(json.dumps({"metal_rules": extra}), encoding="utf-8")
            rt = {"masters": {"demo/input_pair": {"wires": list(wires), "vias": list(vias), "guardRings": [], "ports": []}}}
            fp_lib.save_js_object(rt_path, "ROUTING_PLAN", rt)
            p = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(self.work), "--rules", str(rules), "--master", "demo/input_pair"], capture_output=True, text=True)
            return json.loads(p.stdout)

        far = [["M1", "X", 50, 50, 50, 50, 0.2]]
        self.assertEqual(audit({}, far)["notChecked"], ["grid", "minArea", "minJog", "gateContacts"])
        full = {"grid": 0.005, "minArea": {"M1": 0.05}, "minJog": {"M1": 0.1}, "gateContacts": True}
        self.assertEqual(audit(full, far)["notChecked"], [])
        self.assertEqual(audit(full, far)["counts"]["minArea"], 1)
        self.assertEqual(audit(full, [["M1", "X", 50, 50, 50.1, 50, 0.2]])["counts"]["minArea"], 0)
        # Two overlapping boxes count once: 0.2 x 0.24 is still too small, although the boxes add up to more.
        self.assertEqual(audit(full, [["M1", "X", 50, 50, 50, 50, 0.2], ["M1", "X", 50.04, 50, 50.04, 50, 0.2]])["counts"]["minArea"], 1)
        self.assertEqual(audit(full, [["M1", "X", 50, 50, 51, 50, 0.2]])["counts"]["offGrid"], 0)
        self.assertEqual(audit(full, [["M1", "X", 50.002, 50, 51, 50, 0.2]])["counts"]["offGrid"], 1)
        self.assertEqual(audit(full, [["M1", "X", 50, 50, 51, 50, 0.2]])["advisoryCounts"]["smallJog"], 0)
        jog = audit(full, [["M1", "X", 50, 50, 51, 50, 0.2], ["M1", "X", 50.05, 50.05, 50.95, 50.05, 0.2]])
        self.assertEqual(jog["advisoryCounts"]["smallJog"], 2)
        bare = audit(full, far)
        self.assertGreaterEqual(bare["advisoryCounts"]["gateContactMissing"], 2)
        qa = next(b for b in oa_workflow.export_oa_blueprint(self.work, "demo/input_pair", self.root / "bp.json")["blocks"] if b["owner"] == "QA")
        x = (qa["webBbox"][0] + qa["webBbox"][2]) / 2
        hit = audit(full, far, [["M1_PO", "P", x, qa["webBbox"][1], 0.1]])
        self.assertEqual(hit["gateContacts"], 1)
        self.assertNotIn("QA", [a["device"] for a in hit["advisories"] if a["type"] == "gate_contact_missing"])

        self.assertEqual(qa["pcellParams"]["fingers"], "1")
        item = {"master": "pdk/nch", "params": {"w": "1u", "l": "120n", "fingers": "1", "simM": "6", "m": "6"}, "nets": {"D": "d", "G": "g", "S": "s", "B": "b"}}
        build_model.leaf(item, {"kind": "nmos"})
        self.assertEqual((item["mos"]["copies"], item["mos"]["multParam"]), (6, "simM"))
        item["kind"] = "nmos"
        variant = pcell_calibrate.collect_unique_pcells({"cells": {"c": {"items": [item]}}})[0]
        self.assertEqual((variant["params"]["simM"], variant["params"]["m"]), ("1", "1"))

    def test_pvs_prepare_and_parse(self):
        import pvs_signoff
        old = self.root / "old"; old.mkdir()
        (old / "drc").write_text('layout_path "/w/drc_old/Amp.gds";\nreport "/w/drc_old/Amp.sum";\nkeep "Amp2";\nother "/w/drc_older/x";\n', encoding="utf-8")
        (old / "lvs").write_text('schematic_path "/w/lvs_old/Amp.cdl" cdl;\n', encoding="utf-8")
        (old / "si.env").write_text('simLibName = "Lab"\nsimCellName = "Amp"\nsimViewName = "schematic"\nincFILE = ""\n', encoding="utf-8")
        args = dict(lib="junk", cell="Inv_claude", old_cell="Amp", out_dir=self.root / "run", run_dir="/w/pvs/inv", cds_dir="/w", setup="/w/cshrc",
                    drc_rules="/pdk/drc.pvl", lvs_rules="/pdk/lvs.pvl", drc_control=old / "drc", lvs_control=old / "lvs", si_env=old / "si.env",
                    layer_map="/pdk/map", tech_lib="tech", old_dirs=["/w/drc_old", "/w/lvs_old"], power=["P"], ground=["G"])
        info = pvs_signoff.prepare(**args)
        drc = (self.root / "run/pvsdrcctl").read_text()
        self.assertIn('"/w/pvs/inv/Inv_claude.gds"', drc)
        self.assertIn('"Amp2"', drc)
        self.assertEqual(info["pathsStillOutsideRunDir"], ["/w/drc_older/x"])
        lvs = (self.root / "run/pvslvsctl").read_text()
        self.assertIn("lvs_power_name P;", lvs)
        self.assertIn("lvs_ground_name G;", lvs)
        self.assertIn('simLibName = "junk"', (self.root / "run/si.env").read_text())
        self.assertEqual((self.root / "run/control").read_text(), "")
        script = (self.root / "run/run_pvs.csh").read_text()
        self.assertIn("$PVS_HOME/bin/pvs -drc", script)
        with self.assertRaises(ValueError):
            pvs_signoff.prepare(**args)
        with self.assertRaises(ValueError):
            pvs_signoff.prepare(**{**args, "out_dir": self.root / "r2", "cell": "a;rm"})

        d, l = self.root / "d.sum", self.root / "l.cls"
        d.write_text("RULECHECK M1.S.1 ........ Total Result      0 (     0)\nRULECHECK DRM.R.1 ....... Total Result      1 (     1)\n", encoding="utf-8")
        l.write_text("# Run Result : MATCH\n", encoding="utf-8")
        self.assertFalse(pvs_signoff.parse(d, l)["overallPass"])
        self.assertTrue(pvs_signoff.parse(d, l, ["DRM.R.1"])["overallPass"])
        l.write_text("# Run Result : MISMATCH\n", encoding="utf-8")
        self.assertFalse(pvs_signoff.parse(d, l, ["DRM.R.1"])["overallPass"])
        d.write_text("something else", encoding="utf-8")
        bad = pvs_signoff.parse(d, None)
        self.assertTrue(bad["unrecognized"])
        self.assertFalse(bad["overallPass"])

    def test_agent_host_detection_prefers_claude_code(self):
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import bridge
        cases = [
            ({"CLAUDE_CODE_SESSION_ID": "cc", "CODEX_THREAD_ID": "cx", "ANTIGRAVITY_CONVERSATION_ID": "ag"}, ("cc", "Claude")),
            ({"CODEX_THREAD_ID": "cx", "ANTIGRAVITY_CONVERSATION_ID": "ag"}, ("cx", "Codex")),
            ({"ANTIGRAVITY_CONVERSATION_ID": "ag"}, ("ag", "Antigravity")),
            ({"CLAUDE_CODE_SESSION_ID": "cc", "FLOORPLAN_CHAT_ID": "me", "FLOORPLAN_AGENT_NAME": "Mine"}, ("me", "Mine")),
            ({}, (None, "AI")),
        ]
        for env, expected in cases:
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                self.assertEqual((bridge.current_chat_id(), bridge.detect_agent_name()), expected)

    def test_v1_4_0_firefox_compat_rules_api_and_guardrail(self):
        """Verify v1.4.0 Linux Firefox ESR compatibility, bridge MIME & loopback host checks,
        Agent General Rules persistence API, and SKILL no-premature-OA guardrail."""
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import re
        import bridge

        # 1. Explicit MIME map avoids Linux /etc/mime.types text/plain blocking JS under nosniff
        self.assertIn("javascript", bridge.Handler.extensions_map[".js"])
        self.assertIn("text/css", bridge.Handler.extensions_map[".css"])
        self.assertEqual(bridge.Handler.extensions_map[".svg"], "image/svg+xml")

        # 2. valid_host allows IPv4/IPv6 loopback on any local port (for SSH port forwarding) & blocks remote hosts
        class _FakeHandler:
            def __init__(self, host):
                self.headers = {"Host": host}
        for ok_host in ("127.0.0.1:52806", "localhost:8080", "[::1]:52806", "localhost"):
            self.assertTrue(bridge.Handler.valid_host(_FakeHandler(ok_host)), ok_host)
        for bad_host in ("evil.example.com:80", "198.51.100.5:52806", "127.0.0.1.evil.com:80", ""):
            self.assertFalse(bridge.Handler.valid_host(_FakeHandler(bad_host)), bad_host)

        # 3. Zero Firefox ESR JS hazards in all web/*.js files (ignoring comment lines)
        hazards = [
            ("svg.clientWidth/Height", r"svg\.client(?:Width|Height)"),
            ("AbortSignal.timeout", r"AbortSignal\.timeout"),
            ("Object.hasOwn", r"Object\.hasOwn"),
            ("Array.at", r"\.at\("),
            ("replaceChildren", r"replaceChildren"),
            ("structuredClone", r"structuredClone"),
        ]
        for js_file in (PLUGIN / "web").glob("*.js"):
            for ln, line in enumerate(js_file.read_text(encoding="utf-8").splitlines(), 1):
                code_part = line.split("//", 1)[0]
                for label, rx in hazards:
                    self.assertIsNone(
                        re.search(rx, code_part),
                        f"Firefox ESR hazard {label} found in {js_file.name}:{ln}: {line}",
                    )

        # 4. SKILL.md contains the hard rule against premature OA layout syncing, allows read-only reverse import, and requires reading snapshot.agentRules
        skill_txt = (PLUGIN / "skills/virtuoso-floorplan/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("snapshot.agentRules", skill_txt)
        self.assertIn("never sync to the Virtuoso OA `layout` early", skill_txt)
        self.assertIn("Reverse Import", skill_txt)
        self.assertIn("G/D/S/B", skill_txt)

        # 5. Live HTTP test of GET/POST /api/rules persisting to agent-rules.en.md (non-ASCII text must survive the round trip)
        tmp = Path(tempfile.mkdtemp(prefix="floorplan-test-v140-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        work = tmp / "work"
        subprocess.run(
            [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "demo", "--work", str(work)],
            check=True, capture_output=True, text=True,
        )
        srv = subprocess.Popen(
            [sys.executable, str(PLUGIN / "scripts/bridge.py"), "--work", str(work), "serve", "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            line = srv.stdout.readline().strip()
            self.assertIn("http://127.0.0.1:", line)
            base_url = line.split()[-1].rstrip("/")
            import urllib.request
            with urllib.request.urlopen(base_url + "/api/rules", timeout=5) as r:
                body = json.loads(r.read().decode("utf-8"))
                self.assertFalse(body["exists"])
                self.assertEqual(body["rules"], "")

            custom_en = "# Custom English Rules\n1. Never touch Virtuoso OA before Generate Virtuoso Layout.\n2. Keep clocks ≥ 2 µm away.\n"
            req_en = urllib.request.Request(
                base_url + "/api/rules",
                data=json.dumps({"rules": custom_en}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Floorplan": "1"},
                method="POST",
            )
            with urllib.request.urlopen(req_en, timeout=5) as r:
                saved_en = json.loads(r.read().decode("utf-8"))
                self.assertTrue(saved_en["ok"])
                self.assertEqual(saved_en["filename"], "agent-rules.en.md")
            self.assertEqual((work / "agent-rules.en.md").read_text(encoding="utf-8"), custom_en)
            with urllib.request.urlopen(base_url + "/api/rules", timeout=5) as r:
                en_body2 = json.loads(r.read().decode("utf-8"))
                self.assertTrue(en_body2["exists"])
                self.assertEqual(en_body2["rules"], custom_en)
        finally:
            srv.terminate()
            srv.wait(timeout=5)
            if srv.stdout:
                srv.stdout.close()
            if srv.stderr:
                srv.stderr.close()

        # 6. check_routing.js must NOT pass when routing-plan.js is missing/empty (emptyRouting === true -> ok === false)
        work_noroute = tmp / "work_noroute"
        floorplan.publish(work_noroute, self.demo / "hierarchy.tsv", self.demo / "graphics.tsv", "demo", "receiver", self.profile)
        empty_chk = subprocess.run(
            ["node", str(PLUGIN / "scripts/check_routing.js"), str(work_noroute)],
            capture_output=True, text=True,
        )
        self.assertNotEqual(empty_chk.returncode, 0)
        empty_res = json.loads(empty_chk.stdout)
        self.assertFalse(empty_res["ok"])
        self.assertTrue(empty_res["emptyRouting"])
        self.assertEqual(empty_res["routedMasters"], 0)

        # 7. oa_workflow.py must report isStrictOneToOne=False when only a subset of leaf PDK blocks is calibrated
        import oa_workflow
        rep0 = fp_lib.report_module(work_noroute, "demo/input_pair")
        target_blk = next(b for b in rep0["blocks"] if b.get("kind") != "sub")
        design_path = work_noroute / "dist" / "design.js"
        design_obj = fp_lib.load_js_object(design_path)
        items = design_obj["cells"]["demo/input_pair"]["items"]
        first_leaf = next(it for it in items if it["name"] == target_blk["owner"])
        first_leaf["pcellCal"] = "demo_nmos_1"
        cal_json = work_noroute / "dist" / "pcell-calibration.json"
        cal_json.write_text(json.dumps({
            "schema": "pcell-calibration-v1",
            "variants": {
                "demo_nmos_1": {
                    "realSize": [target_blk["w"], target_blk["h"]],
                    "originOffset": [0.0, 0.0],
                    "terminals": {},
                }
            }
        }), encoding="utf-8")
        floorplan.script_data(design_path, "FLOORPLAN_DATA", design_obj)
        bp_partial = oa_workflow.export_oa_blueprint(work_noroute, "demo/input_pair", tmp / "bp_partial.json", agent_tag="test")
        audit = bp_partial["calibrationAudit"]
        self.assertGreaterEqual(audit["calibratedLeafBlocks"], 1)
        self.assertGreater(audit["leafPdkBlocks"], audit["calibratedLeafBlocks"])
        self.assertGreater(audit["uncalibratedLeafCount"], 0)
        self.assertEqual(audit["maxSizeMismatchUm"], 0.0)
        self.assertFalse(audit["isStrictOneToOne"])

        # 8. extract.py view-stop diagnostics + build_model.py STOP/WARN parsing & bus bit-order validation
        import extract
        import build_model
        q_skill = extract.make_query("demo", "top", {"schematic_views": ["schematic_custom", "schematic"]}, "/tmp/h.tsv", "/tmp/g.tsv")
        self.assertIn("missing_library", q_skill)
        self.assertIn("missing_schematic_view", q_skill)
        self.assertIn('"schematic_custom"', q_skill)

        # Stepped bus & valid repeat/descending bus expand with 0 warnings; mismatched/concat/multi-dim flag busWarnings
        self.assertEqual(build_model.vector("D<0:6:2>"), ["D<0>", "D<2>", "D<4>", "D<6>"])
        self.assertEqual(build_model.vector("D<6:0:2>"), ["D<6>", "D<4>", "D<2>", "D<0>"])

        diag_hier = tmp / "diag_hierarchy.tsv"
        diag_hier.write_text(
            "\n".join([
                "CELL\tdemo\tarr_top\tnil",
                "PIN\tDIN<3:0>\tinput",
                "INST\tU<3:0>\tdemo\tunit_cell",
                "NET\tIN\tDIN<3:0>",
                "NET\tEVEN\tEV<0:6:2>",
                "NET\tCLK\t<*4>CK",
                "NET\tBAD_W\tWIDE<7:0>",
                "NET\tBAD_CAT\tA<1:0>,B<1:0>",
                "NET\tBAD_REP\t<*2>EN",
                "INST\tGHOST\tmissing_lib\tmissing_block",
                "STOP\tmissing_schematic_view\tmissing_lib\tmissing_block\tsymbol\tsymbol,layout",
                "WARN\topen_failed\text_lib\tlocked_cell\tschematic",
                "CELL\tdemo\tunit_cell\tnil",
                "PIN\tIN\tinput",
                "INST\tR0\tdemo_pdk\tres_poly",
                "NET\tA\tIN",
                "PAR\tw\t2u",
                "PAR\tl\t4u",
            ]) + "\n",
            encoding="utf-8",
        )
        diag_profile = {
            "primitive_libraries": ["demo_pdk"],
            "devices": {
                "demo_pdk/res_poly": {"kind": "res", "w": "w", "l": "l", "parameters": {}},
            },
        }
        m_diag = build_model.build(diag_hier, "demo", "arr_top", diag_profile)
        u_items = [it for it in m_diag["cells"]["demo/arr_top"]["items"] if it["name"].startswith("U<")]
        self.assertEqual([it["name"] for it in u_items], ["U<3>", "U<2>", "U<1>", "U<0>"])
        self.assertEqual([it["nets"]["IN"] for it in u_items], ["DIN<3>", "DIN<2>", "DIN<1>", "DIN<0>"])
        self.assertEqual([it["nets"]["EVEN"] for it in u_items], ["EV<0>", "EV<2>", "EV<4>", "EV<6>"])
        self.assertEqual([it["nets"]["CLK"] for it in u_items], ["CK", "CK", "CK", "CK"])
        warn_ports = {w["port"]: w["reason"] for w in m_diag["diagnostics"]["busWarnings"]}
        self.assertIn("BAD_W", warn_ports)
        self.assertIn("bus_width_mismatch", warn_ports["BAD_W"])
        self.assertIn("BAD_CAT", warn_ports)
        self.assertEqual(warn_ports["BAD_CAT"], "complex_bus_expr")
        self.assertIn("BAD_REP", warn_ports)
        self.assertIn("repeat_count_mismatch", warn_ports["BAD_REP"])
        self.assertEqual(len(m_diag["diagnostics"]["unresolvedStops"]), 1)
        self.assertEqual(m_diag["diagnostics"]["unresolvedStops"][0]["reason"], "missing_schematic_view")
        self.assertEqual(m_diag["diagnostics"]["unresolvedStops"][0]["availViews"], ["symbol", "layout"])
        self.assertEqual(len(m_diag["diagnostics"]["captureWarnings"]), 1)

        # 9. Verify check_routing.js hard via_enclosure DRC + style advisories (via_orientation, l_corner_stub, underfilled_via_overlap, transition_alignment)
        #    and oa_workflow.py Auto Via policy, autoViaSites, and SKILL generator!
        via_work = tmp / "work_via_audit"
        subprocess.run(
            [sys.executable, str(PLUGIN / "scripts/floorplan.py"), "demo", "--work", str(via_work)],
            check=True, capture_output=True, text=True,
        )
        via_rev = fp_lib.load_design(via_work)["revision"]
        via_rt_path = via_work / "dist" / "routing-plan.js"

        def _run_via_case(routing_obj):
            fp_lib.save_js_object(via_rt_path, "ROUTING_PLAN", {
                "revision": via_rev, "edition": "test", "masters": {"demo/receiver": routing_obj},
            })
            p = subprocess.run(["node", str(PLUGIN / "scripts/check_routing.js"), str(via_work)], capture_output=True, text=True)
            return p.returncode, json.loads(p.stdout)

        # (a) Clean horizontal inline dual via -> ok=True, 0 violations, 0 advisories
        rc, r_in = _run_via_case({
            "wires": [["M2", "SIG", 1, 5, 5, 5, 1, "sig"], ["M3", "SIG", 5, 5, 9, 5, 1, "sig"]],
            "vias": [["VIA23", "SIG", 4.75, 5, 0.22], ["VIA23", "SIG", 5.25, 5, 0.22]],
            "ports": [{"name": "in", "net": "SIG", "x": 1, "y": 5, "layer": "M2"}, {"name": "out", "net": "SIG", "x": 9, "y": 5, "layer": "M3"}],
            "guardRings": [],
        })
        self.assertEqual(rc, 0)
        self.assertTrue(r_in["ok"])
        self.assertEqual(r_in["totalAdvisories"], 0)

        # (b) Crosswise dual via on horizontal wire -> hard ok=True, advisory via_orientation=1
        rc, r_cw = _run_via_case({
            "wires": [["M2", "SIG", 1, 5, 5, 5, 1, "sig"], ["M3", "SIG", 5, 5, 9, 5, 1, "sig"]],
            "vias": [["VIA23", "SIG", 5, 4.75, 0.22], ["VIA23", "SIG", 5, 5.25, 0.22]],
            "ports": [{"name": "in", "net": "SIG", "x": 1, "y": 5, "layer": "M2"}, {"name": "out", "net": "SIG", "x": 9, "y": 5, "layer": "M3"}],
            "guardRings": [],
        })
        self.assertEqual(rc, 0)
        self.assertEqual(r_cw["advisoryCounts"]["viaOrientation"], 1)

        # (c) Via protruding outside 0.4 um wire -> hard DRC failure (viaEnclosure > 0, ok=False)
        rc, r_enc = _run_via_case({
            "wires": [["M2", "SIG", 1, 5, 5.25, 5, 0.4, "sig"], ["M3", "SIG", 4.75, 5, 9, 5, 0.4, "sig"]],
            "vias": [["VIA23", "SIG", 5, 4.75, 0.22], ["VIA23", "SIG", 5, 5.25, 0.22]],
            "ports": [{"name": "in", "net": "SIG", "x": 1, "y": 5, "layer": "M2"}, {"name": "out", "net": "SIG", "x": 9, "y": 5, "layer": "M3"}],
            "guardRings": [],
        })
        self.assertNotEqual(rc, 0)
        self.assertFalse(r_enc["ok"])
        self.assertGreaterEqual(r_enc["counts"]["viaEnclosure"], 2)

        # (d) Flush L vs T-head stub (0.6 um protrusion)
        rc, r_fl = _run_via_case({
            "wires": [["M2", "SIG", 1, 5, 5, 5, 1, "sig"], ["M3", "SIG", 5, 5, 5, 9, 1, "sig"]],
            "vias": [["VIA23", "SIG", 5, 4.75, 0.22], ["VIA23", "SIG", 5, 5.25, 0.22]],
            "ports": [{"name": "in", "net": "SIG", "x": 1, "y": 5, "layer": "M2"}, {"name": "out", "net": "SIG", "x": 5, "y": 9, "layer": "M3"}],
            "guardRings": [],
        })
        self.assertEqual(rc, 0)
        self.assertEqual(r_fl["totalAdvisories"], 0)

        rc, r_st = _run_via_case({
            "wires": [["M2", "SIG", 1, 5, 5, 5, 1, "sig"], ["M3", "SIG", 5, 4.4, 5, 9, 1, "sig"]],
            "vias": [["VIA23", "SIG", 5, 4.75, 0.22], ["VIA23", "SIG", 5, 5.25, 0.22]],
            "ports": [{"name": "in", "net": "SIG", "x": 1, "y": 5, "layer": "M2"}, {"name": "out", "net": "SIG", "x": 5, "y": 9, "layer": "M3"}],
            "guardRings": [],
        })
        self.assertEqual(rc, 0)
        self.assertEqual(r_st["advisoryCounts"]["lCornerStub"], 1)

        # (e) 3x3 um wide M5/M6 overlap with single via -> underfilledViaOverlap=1 AND oa_blueprint marks preferAutoVia=True
        rc, r_wd = _run_via_case({
            "wires": [["M5", "SIG", 1, 5, 9, 5, 3, "sig"], ["M6", "SIG", 5, 1, 5, 9, 3, "sig"]],
            "vias": [["VIA56", "SIG", 5, 5, 0.36]],
            "ports": [
                {"name": "p1", "net": "SIG", "x": 1, "y": 5, "layer": "M5"},
                {"name": "p2", "net": "SIG", "x": 9, "y": 5, "layer": "M5"},
                {"name": "p3", "net": "SIG", "x": 5, "y": 1, "layer": "M6"},
                {"name": "p4", "net": "SIG", "x": 5, "y": 9, "layer": "M6"},
            ],
            "guardRings": [],
        })
        self.assertEqual(rc, 0)
        self.assertEqual(r_wd["advisoryCounts"]["underfilledViaOverlap"], 1)

        bp_av = oa_workflow.export_oa_blueprint(via_work, "demo/receiver", tmp / "bp_autovia.json", agent_tag="test")
        self.assertEqual(bp_av["schema"], "oa-blueprint-v1.4")
        self.assertTrue(bp_av["autoViaPolicy"]["options"]["useEntireOverlap"])
        self.assertTrue(bp_av["autoViaPolicy"]["forbidBlindAllCrossings"])
        self.assertEqual(len(bp_av["autoViaSites"]), 1)
        self.assertTrue(bp_av["autoViaSites"][0]["preferAutoVia"])
        self.assertGreaterEqual(bp_av["autoViaSites"][0]["expectedCols"], 3)
        av_skill = oa_workflow.generate_auto_via_skill_procedure()
        self.assertIn("viaGenerateViasAtPoint", av_skill)
        self.assertIn("useEntireOverlap = t", av_skill)
        self.assertIn("preventDRCWithNeighbors = t", av_skill)

    def test_finished_layout_view(self):
        import finished_view
        demo = PLUGIN / "examples/demo" if "PLUGIN" in globals() else Path(finished_view.__file__).parents[1] / "examples/demo"
        profile = json.loads((demo / "profile.json").read_text(encoding="utf-8"))
        cli = Path(finished_view.__file__).with_name("floorplan.py")
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            out = tmp / "export"
            res = finished_view.write_export("demo", "receiver", ["input_pair"], out, "/remote/view", profile)
            self.assertEqual(res["load"], 'load("/remote/view/run_all.il")')
            for il in out.glob("*.il"):
                self.assertIsNone(finished_view._WRITES.search(il.read_text(encoding="utf-8")), il.name)
            cmd = [sys.executable, "-B", str(cli), "view-import", "--dir", str(out), "--work", str(tmp / "w"),
                   "--profile", str(demo / "profile.json")]
            early = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(early.returncode, 0)
            self.assertIn("Load run_all.il in the CIW first", early.stderr)
            self.assertFalse((tmp / "w").exists())
            (out / "hierarchy.tsv").write_bytes((demo / "hierarchy.tsv").read_bytes())
            (out / "schematic.tsv").write_bytes((demo / "graphics.tsv").read_bytes())
            (out / "layout_receiver.dump").write_text(
                "CELL demo/receiver 0 0 40 12\nINST A input_pair R0 1 1 1 1 13 9\nINST B input_pair MY 30 1 18 1 30 9\n"
                "INST EN enable_buf R0 33 2 33 2 36 3.5\nRECT M2 drawing 0 10 40 10.5 VDD\n", encoding="utf-8")
            # QA and QB overlap on purpose; EDGE and RD have no layout instance
            (out / "layout_input_pair.dump").write_text(
                "CELL demo/input_pair 0 0 14 8\nINST QA n_unit R0 1 1 1 1 2.36 3.8\nINST QB n_unit R0 2 1 2 1 3.36 3.8\n"
                "RECT M1 drawing 0 0 14 0.5 VSS\n", encoding="utf-8")
            done = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            cells = json.loads(done.stdout[done.stdout.index('{\n  "work"'):])["cells"]
            self.assertEqual((cells["receiver"]["blocksPlaced"], cells["receiver"]["blocksNotFoundInLayout"]), (3, 0))
            self.assertEqual((cells["input_pair"]["blocksPlaced"], cells["input_pair"]["blocksNotFoundInLayout"]), (8, 3))
            self.assertEqual(cells["input_pair"]["wires"], 1)


if __name__ == "__main__":
    unittest.main()
