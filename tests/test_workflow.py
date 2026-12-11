import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

PLUGIN=Path(__file__).resolve().parents[1]/"plugins/virtuoso-floorplan"
sys.path.insert(0,str(PLUGIN/"scripts"))
import bridge
import build_model
import extract
import floorplan


class Workflow(unittest.TestCase):
    def setUp(self):
        self.root=Path(tempfile.gettempdir())/("floorplan-test-"+uuid4().hex)
        self.root.mkdir()
        self.work=self.root/"work"
        self.demo=PLUGIN/"examples/demo"
        self.profile=floorplan.profile_at(self.demo/"profile.json")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_shared_layout_and_queue(self):
        floorplan.publish(self.work,self.demo/"hierarchy.tsv",self.demo/"graphics.tsv","demo","receiver",self.profile)
        seed=["node",str(PLUGIN/"scripts/seed.js"),str(self.work)]
        def inspect(layer):
            return json.loads(subprocess.check_output([*seed,"inspect",layer],encoding="utf8"))
        a=inspect("receiver/A");b=inspect("receiver/B")
        self.assertEqual(a["blocks"],b["blocks"])
        self.assertEqual(len([q for q in a["blocks"] if q["owner"]=="QA"]),4)
        self.assertLess(a["matches"][0]["centroidDistance"],1e-6)
        self.assertFalse(a["overlaps"])
        top=inspect("receiver");hard=next(x for x in top["blocks"] if x["id"]=="EN")
        self.assertEqual((hard["kind"],hard["w"],hard["h"]),("standard",3,1.5))
        edit=self.root/"edit.json"
        edit.write_text(json.dumps([{"master":"demo/receiver","moves":[{"id":"EN","x":90,"y":15}]}]))
        subprocess.run([*seed,"apply",str(edit)],check=True)
        self.assertEqual(next(x for x in inspect("receiver")["blocks"] if x["id"]=="EN")["x"],90)
        prev=bridge.HERE
        try:
            bridge.HERE=self.work;bridge.active_design.cache_clear()
            top,revision=bridge.active_design()
            store=bridge.Store(self.root/"test.db")
            from unittest.mock import patch
            with patch.dict(os.environ,{"CODEX_THREAD_ID":"test-only"}):
                store.bind_worker();ident=str(uuid4())
                snapshot=dict(layer=top,design=revision,userGuidance="保留差分对",blocks=[dict(path=top+"/A",x=0,y=0,w=2,h=2,orientation=0)])
                store.submit(ident,snapshot);job=store.claim_next()
                self.assertEqual(job["snapshot"]["userGuidance"],snapshot["userGuidance"])
                self.assertEqual(store.reply(ident,job["claim"],{"moves":[],"reason":"已复核"})["status"],"ready")
                store.release()
                with self.assertRaises(ValueError):store.claim_next()
            store.close()
        finally:
            bridge.HERE=prev;bridge.active_design.cache_clear()

    def test_capture_root_and_terminal_mapping(self):
        hierarchy=self.demo/"hierarchy.tsv"
        with self.assertRaises(ValueError):build_model.build(hierarchy,"demo","other",self.profile)
        model=build_model.build(hierarchy,"demo","receiver",self.profile)
        qa=model["cells"]["demo/input_pair"]["items"][0]
        self.assertEqual(qa["deviceNets"]["G"],qa["nets"]["gate"])
        self.assertEqual(qa["mos"]["fingerWidth"],2)
        self.assertTrue(model["cells"]["logic_demo/enable_buf"]["layoutOnly"])
        code=extract.make_query("demo","A\"B",self.profile,"/work/h","/work/g")
        self.assertIn(extract.literal('A"B'),code)
        self.assertNotIn("TOPCELL",code)
        self.assertIn("widthFinger",code)

if __name__=="__main__":unittest.main()
