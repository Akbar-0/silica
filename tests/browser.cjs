"use strict";
const assert=require("node:assert/strict");
const {spawn,execFileSync}=require("node:child_process");
const fs=require("node:fs"), os=require("node:os"), path=require("node:path");
const {once}=require("node:events"), readline=require("node:readline");
const {chromium}=require("playwright");
const root=path.resolve(__dirname,"../plugins/virtuoso-floorplan"),python=process.env.PYTHON || "python";
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),"floorplan-ui-")), work=path.join(tmp,"demo");
const env={...process.env,PYTHONUTF8:"1",CODEX_THREAD_ID:"browser-regression"};
const cmd=(name,...args)=>execFileSync(python,["-B",path.join(root,"scripts",name),...args],{env,encoding:"utf8"});
const worker=(...args)=>JSON.parse(cmd("bridge.py","--work",work,...args));
async function main(){
  let server,browser;
  try {
    cmd("floorplan.py","demo","--work",work);worker("bind");
    server=spawn(python,["-B",path.join(root,"scripts/bridge.py"),"--work",work,"serve","--port","0"],{env,stdio:["ignore","pipe","inherit"]});
    const lines=readline.createInterface({input:server.stdout});
    const [line]=await once(lines,"line");const url=line.match(/http:\/\/127\.0\.0\.1:\d+\//)[0];lines.close();
    browser=await chromium.launch({channel:"chrome",headless:true});
    const page=await browser.newPage({viewport:{width:1460,height:920}});
    const errors=[];page.on("pageerror",e=>errors.push(e.message));
    await page.goto(url+"#instance=receiver/A/QA");
    assert.equal(await page.locator('#svg [data-selected="true"]').count(),4);
    await page.locator("#schFit").click();await page.locator("#fit").click();
    await page.locator('#schSvg [data-symbol="QB"]').click();
    assert.equal(await page.locator('#svg [data-owner="QB"][data-selected="true"]').count(),4);
    if(process.env.FLOORPLAN_DEMO_SCREENSHOT)await page.screenshot({path:process.env.FLOORPLAN_DEMO_SCREENSHOT});
    const point=await page.locator("#schSvg").evaluate(svg=>{
      const p=new DOMPoint(4.8,-2).matrixTransform(svg.getScreenCTM());
      return [p.x,p.y];
    });
    await page.mouse.click(...point);
    assert.equal(await page.locator("#inspectName").textContent(),"TAIL");
    await page.locator("#guidance").fill("保持两侧重心，将短接电阻移至外围。");
    await page.locator("#auto").click();
    await page.getByText(/已排队/).waitFor();
    const job=worker("wait","--seconds","0"),s=job.snapshot;
    assert.equal(s.userGuidance,"保持两侧重心，将短接电阻移至外围。");
    assert.equal(s.master,"demo/input_pair");
    assert.deepEqual(s.dummyDevices.map(d=>d.owner).sort(),["EDGE","RD"]);
    const rd=s.blocks.find(b=>b.path.endsWith("/RD"));
    const answer=path.join(tmp,"answer.json");
    fs.writeFileSync(answer,JSON.stringify({moves:[{path:rd.path,x:45,y:10}],reason:"短接电阻已移至外围"}));
    assert.equal(worker("reply",job.id,job.claim,"--file",answer).status,"ready");
    await page.getByText(/GPT 已调整 1 个实例/).waitFor();
    assert.equal(await page.locator("#guidance").inputValue(),"");
    await page.goto(url+"?peer#instance=receiver/B/RD");
    assert.match(await page.locator("#facts").innerText(),/Dummy 电阻/);
    const pose=await page.evaluate(()=>{
      const key=Object.keys(localStorage).find(k=>k.startsWith("virtuoso-floorplan:layout:"));
      return JSON.parse(localStorage[key])["demo/input_pair"].RD;
    });
    assert.deepEqual(pose,[45,10,0]);
    assert.equal(worker("release").bound,false);assert.deepEqual(errors,[]);
    console.log("Passed live browser selection, dummy roles, per-round request, reply, shared placement and release.");
  } finally {
    if(browser)await browser.close();
    if(server && server.exitCode===null){const stopped=once(server,"exit");server.kill();await stopped;}
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
