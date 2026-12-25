"use strict";
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const { once } = require("node:events"), readline = require("node:readline");
const { chromium } = require("playwright");
const root = path.resolve(__dirname, "../plugins/virtuoso-floorplan"), python = process.env.PYTHON || "python";
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "floorplan-ui-")), work = path.join(tmp, "demo");
const env = { ...process.env, PYTHONUTF8: "1", FLOORPLAN_CHAT_ID: "browser-regression", FLOORPLAN_AGENT_NAME: "AI" };
const cmd = (name, ...args) => execFileSync(python, ["-B", path.join(root, "scripts", name), ...args], { env, encoding: "utf8" });
const worker = (...args) => JSON.parse(cmd("bridge.py", "--work", work, ...args));

async function main() {
  let server, browser;
  try {
    cmd("floorplan.py", "demo", "--work", work);
    worker("bind");
    server = spawn(python, ["-B", path.join(root, "scripts/bridge.py"), "--work", work, "serve", "--port", "0"], { env, stdio: ["ignore", "pipe", "inherit"] });
    const lines = readline.createInterface({ input: server.stdout });
    const [line] = await once(lines, "line");
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
    lines.close();

    browser = await chromium.launch({ channel: "chrome", headless: true });
    const page = await browser.newPage({ viewport: { width: 1520, height: 940 } });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));

    // 1. Open input_pair with multi-finger selection & schematic sync
    await page.goto(url + "#instance=receiver/A/QA");
    assert.equal(await page.locator('#svg [data-selected="true"]').count(), 4);
    await page.locator("#schFit").click();
    await page.locator("#fit").click();
    await page.locator('#schSvg [data-symbol="QB"]').click();
    assert.equal(await page.locator('#svg [data-owner="QB"][data-selected="true"]').count(), 4);

    // 2. Toggle routing overlay, verify Guard Ring + M1/M2/M3 + interactive layer filter + wire->schematic highlight
    await page.locator("#toggleRouting").click();
    assert.equal(await page.locator("#toggleRouting").getAttribute("aria-pressed"), "true");
    assert.ok(await page.locator("#svg [data-guard-ring]").count() >= 1);
    const m3Count = await page.locator('#svg [data-wire-layer="M3"]').count();
    assert.ok(m3Count >= 4);

    // Capture upgraded v1.0.0 demo screenshot with routing overlay & schematic linkage
    if (process.env.FLOORPLAN_DEMO_SCREENSHOT) {
      await page.screenshot({ path: process.env.FLOORPLAN_DEMO_SCREENSHOT });
    }

    // Toggle M3 off via interactive legend pill, then back on
    await page.locator('#routingLegend [data-layer-filter="M3"]').click();
    assert.equal(await page.locator('#svg [data-wire-layer="M3"]').count(), 0);
    await page.locator('#routingLegend [data-layer-filter="M3"]').click();
    assert.equal(await page.locator('#svg [data-wire-layer="M3"]').count(), m3Count);

    // Click a metal wire to trace net P bidirectionally
    await page.locator('#svg [data-wire-layer="M3"][data-route-net="P"]').first().click({ force: true });
    assert.equal(await page.locator("#inspectName").textContent(), "P");

    // 3. Reused guidance box -> Auto Floorplan
    await page.locator("#guidance").fill("Keep both sides balanced and move the shorted resistor ≥ 2 µm outward.");
    await page.locator("#auto").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued/ }).waitFor();
    const job1 = worker("wait", "--seconds", "0"), s1 = job1.snapshot;
    assert.equal(s1.action, "floorplan");
    assert.equal(s1.userGuidance, "Keep both sides balanced and move the shorted resistor ≥ 2 µm outward.");
    assert.equal(s1.master, "demo/input_pair");
    assert.deepEqual(s1.dummyDevices.map(d => d.owner).sort(), ["EDGE", "RD"]);
    const rd = s1.blocks.find(b => b.path.endsWith("/RD"));
    const ans1 = path.join(tmp, "answer1.json");
    fs.writeFileSync(ans1, JSON.stringify({ moves: [{ path: rd.path, x: 45, y: 10 }], reason: "Shorted resistor moved outward" }));
    assert.equal(worker("reply", job1.id, job1.claim, "--file", ans1).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /AI adjusted 1 instances/ }).waitFor();
    assert.equal(await page.locator("#guidance").inputValue(), "");

    // 4. Reused guidance box -> Auto Routing (live inline routing update)
    await page.locator("#guidance").fill("Strengthen symmetric M3 differential routing");
    await page.locator("#autoRoute").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued.*Auto Routing/ }).waitFor();
    const job2 = worker("wait", "--seconds", "0");
    assert.equal(job2.snapshot.action, "routing");
    assert.equal(job2.snapshot.userGuidance, "Strengthen symmetric M3 differential routing");
    const ans2 = path.join(tmp, "answer2.json");
    fs.writeFileSync(ans2, JSON.stringify({
      moves: [],
      routing: {
        guardRings: [],
        wires: [["M4", "OUT", 1.0, 2.0, 6.0, 2.0, 0.4, "updated_route"]],
        vias: [],
        ports: [{ name: "OUT", net: "OUT", x: 6.0, y: 2.0 }],
        summary: { guardRings: 0, bodyViaGuardRing: 0, wires: 1, vias: 0, shorts: 0 }
      },
      reason: "M4 output trunk updated"
    }));
    assert.equal(worker("reply", job2.id, job2.claim, "--file", ans2).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /updated input_pair routing/ }).waitFor();
    assert.equal(await page.locator('#svg [data-wire-layer="M4"]').count(), 1);

    // 5. Reused guidance box -> Reverse Import
    await page.locator("#guidance").fill("Import the input_pair layout read-only from the old library");
    await page.locator("#reverseImport").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued.*Reverse Import/ }).waitFor();
    const job3 = worker("wait", "--seconds", "0");
    assert.equal(job3.snapshot.action, "reverse_import");
    assert.equal(job3.snapshot.actionOptions.includeRouting, true);
    const ans3 = path.join(tmp, "answer3.json");
    fs.writeFileSync(ans3, JSON.stringify({ reloadRouting: true, reason: "Hot-reloaded routing from disk" }));
    assert.equal(worker("reply", job3.id, job3.claim, "--file", ans3).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /completed reverse import/ }).waitFor();

    // 6. Reused guidance box -> Generate Virtuoso OA Layout (with Independent Review checkbox on/off)
    await page.locator("#guidance").fill("Generate input_pair_ai and run the 5-step signoff");
    assert.equal(await page.locator("#independentReview").isChecked(), true);
    await page.locator("#generateOa").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued.*Independent Review/ }).waitFor();
    const job4 = worker("wait", "--seconds", "0");
    assert.equal(job4.snapshot.action, "generate_oa");
    assert.equal(job4.snapshot.actionOptions.independentReview, true);
    const ans4 = path.join(tmp, "answer4.json");
    fs.writeFileSync(ans4, JSON.stringify({ oaResult: { verdict: "APPROVE" }, reason: "Layout signoff and both reviews passed" }));
    assert.equal(worker("reply", job4.id, job4.claim, "--file", ans4).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /finished Virtuoso layout \(Independent Review\)/ }).waitFor();

    // Uncheck independentReview and confirm actionOptions reflects false
    await page.locator("#independentReview").uncheck();
    await page.locator("#generateOa").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued.*Generate Virtuoso Layout/ }).waitFor();
    const job5 = worker("wait", "--seconds", "0");
    assert.equal(job5.snapshot.action, "generate_oa");
    assert.equal(job5.snapshot.actionOptions.independentReview, false);
    fs.writeFileSync(ans4, JSON.stringify({ oaResult: { verdict: "DONE" }, reason: "Replica generated directly" }));
    assert.equal(worker("reply", job5.id, job5.claim, "--file", ans4).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /Replica generated directly/ }).waitFor();

    // 7. Verify shared master persistence across receiver/B
    await page.goto(url + "?peer#instance=receiver/B/RD");
    assert.match(await page.locator("#facts").innerText(), /Dummy resistor/);
    const pose = await page.evaluate(() => {
      const key = Object.keys(localStorage).find(k => k.startsWith("virtuoso-floorplan:layout:"));
      return JSON.parse(localStorage[key])["demo/input_pair"].RD;
    });
    assert.deepEqual(pose, [45, 10, 0]);

    // 8. Verify v1.3.1 planHash invalidates stale localStorage drafts even when edition string is unchanged
    const stFile = path.join(tmp, "st_v131.json");
    execFileSync("node", [path.join(root, "scripts/engine.js"), work, "dump-baseline", stFile], { env });
    const stObj = JSON.parse(fs.readFileSync(stFile, "utf8"));
    stObj.masters["demo/input_pair"].RD = [62, 14, 0];
    fs.writeFileSync(stFile, JSON.stringify(stObj));
    const exp1 = JSON.parse(execFileSync("node", [path.join(root, "scripts/engine.js"), work, "export", stFile, path.join(work, "dist/physical-plan.js"), "-", "fixed-ed"], { env, encoding: "utf8" }));
    assert.ok(exp1.planHash && exp1.planHash.length === 12);
    await page.goto(url + "?reexport1#instance=receiver/A/RD");
    // Simulate a manual localStorage draft under fixed-ed + exp1.planHash
    const key1 = await page.evaluate(() => {
      const k = Object.keys(localStorage).find(x => x.includes(":fixed-ed:"));
      const val = JSON.parse(localStorage[k] || "null");
      return { k, val };
    });
    // Now re-export a DIFFERENT RD pose under the EXACT SAME edition string "fixed-ed"
    stObj.masters["demo/input_pair"].RD = [75, 18, 0];
    fs.writeFileSync(stFile, JSON.stringify(stObj));
    const exp2 = JSON.parse(execFileSync("node", [path.join(root, "scripts/engine.js"), work, "export", stFile, path.join(work, "dist/physical-plan.js"), "-", "fixed-ed"], { env, encoding: "utf8" }));
    assert.notEqual(exp2.planHash, exp1.planHash);
    // Write a stale draft under the old planHash key and reload; browser MUST show new RD=(75,18), NOT stale draft!
    await page.evaluate(({ rev, h1 }) => {
      const staleKey = `virtuoso-floorplan:layout:${rev}:fixed-ed:${h1}`;
      localStorage.setItem(staleKey, JSON.stringify({ "demo/input_pair": { RD: [11, 11, 0] } }));
    }, { rev: stObj.revision, h1: exp1.planHash });
    await page.goto(url + "?reexport2#instance=receiver/A");
    await page.locator("#auto").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued/ }).waitFor();
    const job6 = worker("wait", "--seconds", "0");
    assert.equal(job6.snapshot.planHash, exp2.planHash);
    const rdAfter = job6.snapshot.blocks.find(b => b.path.endsWith("/RD"));
    assert.equal(rdAfter.x, 75);
    assert.equal(rdAfter.y, 18);
    const ans6 = path.join(tmp, "answer6.json");
    fs.writeFileSync(ans6, JSON.stringify({ moves: [], reason: "Verified new planHash" }));
    assert.equal(worker("reply", job6.id, job6.claim, "--file", ans6).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /Verified new planHash/ }).waitFor();

    // 9. Verify the Agent General Rules modal saves to agent-rules.en.md,
    //    and Reset Default does NOT overwrite the file until Save is clicked.
    const rulesPath = path.join(work, "agent-rules.en.md");
    await page.locator("#openRules").click();
    await page.locator("#rulesModal").waitFor({ state: "visible" });
    const defaultRules = await page.locator("#rulesEditor").inputValue();
    assert.match(defaultRules, /Layout collaboration rules/);
    assert.match(defaultRules, /Never write or sync Virtuoso OA layout early/);
    assert.match(defaultRules, /G\/D\/S\/B/);
    assert.match(defaultRules, /Reverse import is read-only/);
    const customRules = defaultRules + "\n8. Custom rule: keep M4 strictly horizontal, spacing ≥ 2 µm.";
    await page.locator("#rulesEditor").fill(customRules);
    await page.locator("#rulesReset").click();
    assert.equal(await page.locator("#rulesEditor").inputValue(), defaultRules);
    assert.equal(fs.existsSync(rulesPath), false);
    await page.locator("#rulesEditor").fill(customRules);
    await page.locator("#rulesSave").click();
    await page.locator("#rulesStatus").filter({ hasText: /agent-rules\.en\.md/ }).waitFor();
    await page.locator("#rulesClose").click();
    await page.locator("#rulesModal").waitFor({ state: "hidden" });
    assert.equal(fs.readFileSync(rulesPath, "utf8"), customRules);

    // 10. Verify the English-only UI, and that submitted actions carry the saved rules and intent.
    assert.equal(await page.locator("#toggleLang").count(), 0);
    assert.equal(await page.locator("html").getAttribute("lang"), "en");
    assert.equal(await page.locator("#brandText").innerText(), "Floorplan");
    assert.equal(await page.locator("#openRules").innerText(), "Agent Rules");
    assert.equal(await page.locator("#reverseImportText").innerText(), "Reverse Import");
    assert.equal(await page.locator("#generateOaText").innerText(), "Generate Virtuoso Layout");
    assert.equal(await page.locator("#schTitle").innerText(), "Schematic");
    assert.doesNotMatch(await page.content(), /[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]/, "UI must not contain Chinese text");
    await page.locator("#auto").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued.*Auto Floorplan/ }).waitFor();
    const job7 = worker("wait", "--seconds", "0");
    assert.equal(job7.snapshot.agentRules, customRules);
    assert.match(job7.snapshot.intent, /Read userGuidance and agentRules first/);
    assert.doesNotMatch(JSON.stringify(job7.snapshot), /[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]/, "Snapshot must not contain Chinese text");
    const ans7 = path.join(tmp, "answer7.json");
    fs.writeFileSync(ans7, JSON.stringify({ moves: [], reason: "Verified saved rules" }));
    assert.equal(worker("reply", job7.id, job7.claim, "--file", ans7).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /Verified saved rules/ }).waitFor();

    // 11. Verify v1.4.0 Virtuoso shortcuts (Ctrl+E up a level, u undo) & overlapping-block click cycling!
    // First navigate into receiver/A and rotate RD with 'r', then undo with 'u', then return to receiver with Ctrl+E
    await page.locator('#svg g[data-block="receiver/A/RD"]').click();
    const rdBeforeUndo = await page.evaluate(() => {
      const k = Object.keys(localStorage).find(x => x.startsWith("virtuoso-floorplan:layout:"));
      return k ? JSON.parse(localStorage[k])?.["demo/input_pair"]?.RD : null;
    });
    await page.keyboard.press("r");
    const rdAfterRot = await page.evaluate(() => {
      const k = Object.keys(localStorage).find(x => x.startsWith("virtuoso-floorplan:layout:"));
      return k ? JSON.parse(localStorage[k])?.["demo/input_pair"]?.RD : null;
    });
    assert.notEqual(rdAfterRot[2], (rdBeforeUndo || [0, 0, 0])[2], "'r' must rotate selected block");
    // Typing 'u' inside guidance textarea must NOT trigger undo
    await page.locator("#guidance").focus();
    await page.keyboard.type("u");
    assert.equal(await page.locator("#guidance").inputValue(), "u");
    await page.locator("#guidance").fill("");
    await page.locator("#svg").focus();
    // Pressing 'u' on canvas MUST undo the rotation
    await page.keyboard.press("u");
    const rdAfterUndo = await page.evaluate(() => {
      const k = Object.keys(localStorage).find(x => x.startsWith("virtuoso-floorplan:layout:"));
      return k ? JSON.parse(localStorage[k])?.["demo/input_pair"]?.RD : null;
    });
    assert.equal(rdAfterUndo[2], (rdBeforeUndo || [0, 0, 0])[2], "'u' must undo last edit");
    // Ctrl+E inside receiver/A MUST pop back up to parent 'receiver'
    assert.equal(await page.locator("#cellName").innerText(), "input_pair");
    await page.keyboard.press("Control+e");
    await page.locator('#svg g[data-block="receiver/A"]').waitFor();
    assert.equal(await page.locator("#cellName").innerText(), "receiver");

    // Overlapping-block click cycling: drag QA@1.2 right onto QA@1.1 (holding Alt for free placement)
    // and verify repeated clicks at the overlap center cycle deterministically through both blocks!
    await page.goto(url + "?overlap#instance=receiver/A");
    const b1Path = "receiver/A/QA@1.1", b2Path = "receiver/A/QA@1.2";
    await page.locator(`#svg g[data-block="${b1Path}"]`).waitFor();
    const box1 = await page.locator(`#svg g[data-block="${b1Path}"]`).boundingBox();
    const box2 = await page.locator(`#svg g[data-block="${b2Path}"]`).boundingBox();
    await page.keyboard.down("Alt");
    await page.mouse.move(box2.x + box2.width / 2, box2.y + box2.height / 2);
    await page.mouse.down();
    await page.mouse.move(box1.x + box1.width / 2, box1.y + box1.height / 2, { steps: 6 });
    await page.mouse.up();
    await page.keyboard.up("Alt");
    await page.locator("#overlapWarning").waitFor({ state: "visible" });
    const clickX = box1.x + box1.width / 2;
    const clickY = box1.y + box1.height / 2;
    const sel0 = await page.locator('#svg g[data-selected="true"]').getAttribute("data-block");
    await page.mouse.click(clickX, clickY);
    const sel1 = await page.locator('#svg g[data-selected="true"]').getAttribute("data-block");
    await page.mouse.click(clickX, clickY);
    const sel2 = await page.locator('#svg g[data-selected="true"]').getAttribute("data-block");
    await page.mouse.click(clickX, clickY);
    const sel3 = await page.locator('#svg g[data-selected="true"]').getAttribute("data-block");
    assert.notEqual(sel0, sel1, `Click on overlapping blocks must switch away from ${sel0}`);
    assert.notEqual(sel1, sel2, `Repeated click on overlapping blocks must switch selection (got ${sel1} twice)`);
    assert.ok([b1Path, b2Path].includes(sel1));
    assert.ok([b1Path, b2Path].includes(sel2));
    assert.equal(sel3, sel1, "Third click must cycle back deterministically");
    // Undo the overlap drag with 'u' so workspace returns clean!
    await page.keyboard.press("u");
    await page.locator("#overlapWarning").waitFor({ state: "hidden" });

    // 11b. Verify Deterministic Hard Lock ('L' key + lock icon + manual drag block + AI move hard rejection)
    await page.locator('#svg g[data-block="receiver/A/RD"]').click();
    const rdRectSel = '#svg g[data-block="receiver/A/RD"] > rect';
    const rdBoxBeforeLock = await page.locator(rdRectSel).first().boundingBox();
    await page.keyboard.press("l");
    assert.equal(await page.locator('#svg g[data-block="receiver/A/RD"]').getAttribute("data-locked"), "true");
    assert.equal(await page.locator('#svg g[data-block="receiver/A/RD"] [data-lock-icon="true"]').count(), 1);
    assert.equal(await page.locator("#toggleLock").getAttribute("aria-pressed"), "true");
    assert.equal(await page.locator("#rotate").isDisabled(), true);
    // Attempting to drag locked RD must NOT move it
    await page.mouse.move(rdBoxBeforeLock.x + rdBoxBeforeLock.width / 2, rdBoxBeforeLock.y + rdBoxBeforeLock.height / 2);
    await page.mouse.down();
    await page.mouse.move(rdBoxBeforeLock.x + rdBoxBeforeLock.width / 2 + 40, rdBoxBeforeLock.y + rdBoxBeforeLock.height / 2 + 30, { steps: 5 });
    await page.mouse.up();
    const rdBoxAfterDrag = await page.locator(rdRectSel).first().boundingBox();
    assert.ok(Math.abs(rdBoxAfterDrag.x - rdBoxBeforeLock.x) < 1 && Math.abs(rdBoxAfterDrag.y - rdBoxBeforeLock.y) < 1, "Locked block must not move on drag");
    // Submit Auto Floorplan -> verify snapshot.locked includes RD and AI attempt to move RD is HARD BLOCKED
    await page.locator("#auto").click();
    await page.locator("#requestStatus").filter({ hasText: /Queued/ }).waitFor();
    const jobLock = worker("wait", "--seconds", "0");
    assert.ok(Array.isArray(jobLock.snapshot.locked) && jobLock.snapshot.locked.includes("receiver/A/RD"));
    assert.equal(jobLock.snapshot.blocks.find(b => b.path === "receiver/A/RD").locked, true);
    const ansLock = path.join(tmp, "answer_lock.json");
    fs.writeFileSync(ansLock, JSON.stringify({
      moves: [{ path: "receiver/A/RD", x: 99, y: 99 }],
      reason: "Attempt moving locked RD"
    }));
    assert.equal(worker("reply", jobLock.id, jobLock.claim, "--file", ansLock).status, "ready");
    await page.locator("#requestStatus").filter({ hasText: /Blocked/ }).waitFor();
    const rdBoxAfterAi = await page.locator(rdRectSel).first().boundingBox();
    assert.ok(Math.abs(rdBoxAfterAi.x - rdBoxBeforeLock.x) < 1, "Workbench must hard-reject AI move of locked block");

    // 11c. Verify Virtuoso Interactive Ruler ('K' key, edge & wire snapping, open-space click, Shift+K clear, Esc exit)
    await page.locator("#toggleRouting").click();
    await page.locator('#svg [data-routing-layer="metals"] rect').first().waitFor();
    await page.keyboard.press("k");
    assert.equal(await page.locator("#toggleRuler").getAttribute("aria-pressed"), "true");
    assert.ok(await page.locator("#svg").evaluate(el => el.classList.contains("ruler-mode")));
    // Measure #1: edge-to-edge between QA@1.1 right edge and RD left edge (magnetic edge snap!)
    const qaBox = await page.locator('#svg g[data-block="receiver/A/QA@1.1"]').boundingBox();
    const rdBox = await page.locator('#svg g[data-block="receiver/A/RD"]').boundingBox();
    await page.mouse.move(qaBox.x + qaBox.width - 2, qaBox.y + qaBox.height / 2);
    assert.equal(await page.locator('#svg [data-ruler-snap="true"]').count(), 1, "Ruler hover near block edge must snap");
    await page.mouse.click(qaBox.x + qaBox.width - 2, qaBox.y + qaBox.height / 2);
    await page.mouse.move(rdBox.x + 2, qaBox.y + qaBox.height / 2);
    await page.mouse.click(rdBox.x + 2, qaBox.y + qaBox.height / 2);
    assert.equal(await page.locator('#svg [data-ruler-item="saved"]').count(), 1);
    // Measure #2: wire-to-wire spacing between two M3 wires (magnetic wire-edge snap!)
    const m3P = await page.locator('#svg rect[data-wire-layer="M3"][data-route-net="P"]').first().boundingBox();
    const m3N = await page.locator('#svg rect[data-wire-layer="M3"][data-route-net="N"]').first().boundingBox();
    await page.mouse.move(m3P.x + m3P.width * 0.4, m3P.y + m3P.height - 1);
    await page.mouse.click(m3P.x + m3P.width * 0.4, m3P.y + m3P.height - 1);
    await page.mouse.move(m3P.x + m3P.width * 0.4, m3N.y + 1);
    await page.mouse.click(m3P.x + m3P.width * 0.4, m3N.y + 1);
    assert.equal(await page.locator('#svg [data-ruler-item="saved"]').count(), 2);
    // Measure #3: free open-space diagonal measurement holding Shift (since orthogonal H/V is default!)
    const svgBox = await page.locator("#svg").boundingBox();
    await page.mouse.click(svgBox.x + 35, svgBox.y + 35);
    await page.keyboard.down("Shift");
    await page.mouse.move(svgBox.x + 145, svgBox.y + 105);
    await page.mouse.click(svgBox.x + 145, svgBox.y + 105);
    await page.keyboard.up("Shift");
    assert.equal(await page.locator('#svg [data-ruler-item="saved"]').count(), 3);
    // Verify Measure #1 (default without Shift) was strictly orthogonal (no ΔX/ΔY diagonal suffix) and Measure #3 (with Shift) shows ΔX/ΔY!
    const rLabels = await page.locator('#svg [data-ruler-item="saved"] text').allTextContents();
    assert.ok(!rLabels[0].includes("ΔX"), `Default ruler must be strictly orthogonal, got: ${rLabels[0]}`);
    assert.ok(rLabels[2].includes("ΔX") && rLabels[2].includes("ΔY"), `Shift ruler must allow diagonal, got: ${rLabels[2]}`);
    assert.equal(await page.locator("#clearRulers").isHidden(), false);
    if (process.env.SAVE_LOCK_RULER_PNG) {
      await page.screenshot({ path: process.env.SAVE_LOCK_RULER_PNG });
    }
    // Shift+K clears all rulers, Escape exits ruler mode, and 'l' unlocks RD cleanly
    await page.keyboard.press("Shift+K");
    assert.equal(await page.locator('#svg [data-ruler-item="saved"]').count(), 0);
    assert.equal(await page.locator("#clearRulers").isHidden(), true);
    await page.keyboard.press("Escape");
    assert.equal(await page.locator("#toggleRuler").getAttribute("aria-pressed"), "false");
    await page.locator('#svg g[data-block="receiver/A/RD"]').click();
    await page.keyboard.press("l");
    assert.equal(await page.locator('#svg g[data-block="receiver/A/RD"]').getAttribute("data-locked"), null);

    // 11d. Verify Ctrl + left-drag marquee box selection, Ctrl+Shift additive marquee, Ctrl+click toggle, and Esc cancel
    await page.locator("#toggleRouting").click(); // hide routing so blocks are clear
    const allBlocksBox = await page.locator('#svg g[data-block]').evaluateAll(els =>
      els.map(e => {
        const r = e.getBoundingClientRect();
        return { path: e.getAttribute("data-block"), x: r.x, y: r.y, w: r.width, h: r.height };
      })
    );
    const bQa1 = allBlocksBox.find(b => b.path === "receiver/A/QA@1.1");
    const bQa2 = allBlocksBox.find(b => b.path === "receiver/A/QA@1.2");
    const bRd = allBlocksBox.find(b => b.path === "receiver/A/RD");
    assert.ok(bQa1 && bQa2 && bRd, "Expected QA@1.1, QA@1.2, RD blocks in receiver/A");
    // Drag a Ctrl+marquee covering QA@1.1 and QA@1.2
    const mx0 = Math.min(bQa1.x, bQa2.x) - 10;
    const my0 = Math.min(bQa1.y, bQa2.y) - 10;
    const mx1 = Math.max(bQa1.x + bQa1.w, bQa2.x + bQa2.w) + 6;
    const my1 = Math.max(bQa1.y + bQa1.h, bQa2.y + bQa2.h) + 6;
    await page.keyboard.down("Control");
    await page.mouse.move(mx0, my0);
    await page.mouse.down();
    await page.mouse.move(mx1, my1, { steps: 6 });
    assert.equal(await page.locator('#svg [data-marquee-box="true"]').count(), 1, "Marquee box must render while Ctrl+dragging");
    await page.mouse.up();
    await page.keyboard.up("Control");
    assert.equal(await page.locator('#svg [data-marquee-box="true"]').count(), 0, "Marquee box must clear on pointerup");
    const selAfterBox = await page.locator('#svg g[data-block][data-selected="true"]').evaluateAll(els => els.map(e => e.getAttribute("data-block")));
    assert.ok(selAfterBox.includes("receiver/A/QA@1.1") && selAfterBox.includes("receiver/A/QA@1.2"), `Expected QA@1.1 & QA@1.2 selected, got: ${selAfterBox}`);
    // Ctrl+Shift+drag over RD appends RD without dropping QA@1.1 / QA@1.2
    await page.keyboard.down("Control");
    await page.keyboard.down("Shift");
    await page.mouse.move(bRd.x - 6, bRd.y - 6);
    await page.mouse.down();
    await page.mouse.move(bRd.x + bRd.w + 6, bRd.y + bRd.h + 6, { steps: 4 });
    await page.mouse.up();
    await page.keyboard.up("Shift");
    await page.keyboard.up("Control");
    const selAfterAdd = await page.locator('#svg g[data-block][data-selected="true"]').evaluateAll(els => els.map(e => e.getAttribute("data-block")));
    assert.ok(selAfterAdd.includes("receiver/A/QA@1.1") && selAfterAdd.includes("receiver/A/RD"), `Ctrl+Shift+drag must append RD, got: ${selAfterAdd}`);
    // Ctrl+click (without drag) on RD toggles RD back off while keeping QA@1.1
    await page.keyboard.down("Control");
    await page.mouse.click(bRd.x + bRd.w / 2, bRd.y + bRd.h / 2);
    await page.keyboard.up("Control");
    const selAfterToggle = await page.locator('#svg g[data-block][data-selected="true"]').evaluateAll(els => els.map(e => e.getAttribute("data-block")));
    assert.ok(selAfterToggle.includes("receiver/A/QA@1.1") && !selAfterToggle.includes("receiver/A/RD"), `Ctrl+click must toggle RD off, got: ${selAfterToggle}`);
    // Escape cancels marquee drag cleanly without changing current selection
    await page.keyboard.down("Control");
    await page.mouse.move(svgBox.x + 15, svgBox.y + 15);
    await page.mouse.down();
    await page.mouse.move(svgBox.x + 80, svgBox.y + 80, { steps: 4 });
    assert.equal(await page.locator('#svg [data-marquee-box="true"]').count(), 1);
    await page.keyboard.press("Escape");
    await page.mouse.up();
    await page.keyboard.up("Control");
    assert.equal(await page.locator('#svg [data-marquee-box="true"]').count(), 0);
    const selAfterEsc = await page.locator('#svg g[data-block][data-selected="true"]').evaluateAll(els => els.map(e => e.getAttribute("data-block")));
    assert.deepEqual(selAfterEsc.sort(), selAfterToggle.sort(), "Esc must cancel marquee without changing selection");

    // 12. Verify Schematic double-click on an arrayed subcell (U<2:0>) opens member picker modal & enters chosen bit!
    const arrWork = path.join(tmp, "arr_work");
    const arrHier = path.join(tmp, "arr_hier.tsv");
    const arrGfx = path.join(tmp, "arr_gfx.tsv");
    const arrProf = path.join(tmp, "arr_prof.json");
    fs.writeFileSync(arrHier, [
      "CELL\tdemo\tarr_top\tnil",
      "PIN\tDIN<2:0>\tinput",
      "INST\tU<2:0>\tdemo\tunit_sub",
      "NET\tIN\tDIN<2:0>",
      "NET\tVDD\tVDD",
      "CELL\tdemo\tunit_sub\tnil",
      "PIN\tIN\tinput",
      "PIN\tVDD\tinputOutput",
      "INST\tR0\tdemo_pdk\tres_poly",
      "NET\tA\tIN",
      "NET\tB\tVDD",
      "PAR\tw\t2u",
      "PAR\tl\t4u"
    ].join("\n") + "\n");
    fs.writeFileSync(arrGfx, [
      'CELL\t("demo" "arr_top" ((0 0) (10 7)))',
      'SYM\t(1 ((0 0) (3 2)) 0)',
      'S\t("rect" "instance" "drawing" ((0 0) (3 2)))',
      'S\t("rect" "device" "drawing" ((0 0) (3 2)))',
      'INST\t("U<2:0>" "demo" "unit_sub" 1 ((2 3) "R0" 1) ((2 3) (5 5)))',
      'PINS\t("U<2:0>" (("IN" "DIN<2:0>") ("VDD" "VDD")))',
      'CELL\t("demo" "unit_sub" ((0 0) (10 7)))',
      'SYM\t(1 ((0 0) (2 1)) 0)',
      'S\t("rect" "instance" "drawing" ((0 0) (2 1)))',
      'S\t("rect" "device" "drawing" ((0 0) (2 1)))',
      'INST\t("R0" "demo_pdk" "res_poly" 1 ((3 3) "R0" 1) ((3 3) (5 4)))',
      'PINS\t("R0" (("A" "IN") ("B" "VDD")))'
    ].join("\n") + "\n");
    fs.writeFileSync(arrProf, JSON.stringify({
      primitive_libraries: ["demo_pdk"],
      devices: { "demo_pdk/res_poly": { kind: "res", w: "w", l: "l", parameters: {} } }
    }));
    execFileSync(python, ["-B", path.join(root, "scripts/floorplan.py"), "import", "--work", arrWork, "--hierarchy", arrHier, "--graphics", arrGfx, "--lib", "demo", "--top", "arr_top", "--profile", arrProf], { env });
    const arrSrv = spawn(python, ["-B", path.join(root, "scripts/bridge.py"), "--work", arrWork, "serve", "--port", "0"], { env, stdio: ["ignore", "pipe", "inherit"] });
    try {
      const arrUrl = await new Promise((resolve, reject) => {
        arrSrv.stdout.on("data", chunk => {
          const m = chunk.toString().match(/http:\/\/127\.0\.0\.1:\d+\//);
          if (m) resolve(m[0]);
        });
        arrSrv.on("exit", code => reject(new Error("arrSrv exited " + code)));
      });
      const arrPage = await browser.newPage({ viewport: { width: 1440, height: 900 } });
      await arrPage.goto(arrUrl);
      const sym = arrPage.locator('#schSvg rect[data-symbol="U<2:0>"]');
      await sym.waitFor();
      // Single click selects all 3 arrayed members and stays in arr_top
      await sym.click();
      assert.equal(await arrPage.locator("#cellName").innerText(), "arr_top");
      assert.equal(await arrPage.locator('#svg g[data-selected="true"]').count(), 3);
      // Wait past the 420ms double-click window before performing a clean double-click
      await arrPage.waitForTimeout(480);
      // Double click opens #arrayModal listing U<2>, U<1>, U<0> with parent nets
      await sym.dblclick();
      await arrPage.locator("#arrayModal").waitFor({ state: "visible" });
      if (process.env.SAVE_ARRAY_MODAL_PNG) {
        await arrPage.screenshot({ path: process.env.SAVE_ARRAY_MODAL_PNG });
      }
      assert.equal(await arrPage.locator("#arrayMemberList button.array-item").count(), 3);
      const item1Text = await arrPage.locator('#arrayMemberList button[data-array-member="arr_top/U<1>"]').innerText();
      assert.match(item1Text, /IN=DIN<1>/);
      // Click U<1> -> closes modal and enters demo/unit_sub at path arr_top/U<1>
      await arrPage.locator('#arrayMemberList button[data-array-member="arr_top/U<1>"]').click();
      await arrPage.locator("#arrayModal").waitFor({ state: "hidden" });
      assert.equal(await arrPage.locator("#cellName").innerText(), "unit_sub");
      assert.match(await arrPage.locator("#crumb").innerText(), /U<1>/);
      // Ctrl+E pops right back to arr_top!
      await arrPage.keyboard.press("Control+e");
      await arrPage.locator('#svg g[data-block="arr_top/U<1>"]').waitFor();
      assert.equal(await arrPage.locator("#cellName").innerText(), "arr_top");
      await arrPage.close();
    } finally {
      if (arrSrv.exitCode === null) {
        const stopped = once(arrSrv, "exit");
        arrSrv.kill();
        await stopped;
      }
    }

    // 13. Simulate Linux Firefox SVG bug (svg.clientWidth === 0 && svg.clientHeight === 0) and verify blocks & routing still render
    const ffPage = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const ffErrors = [];
    ffPage.on("pageerror", err => ffErrors.push(err.message));
    await ffPage.addInitScript(() => {
      Object.defineProperty(SVGSVGElement.prototype, "clientWidth", { get: () => 0 });
      Object.defineProperty(SVGSVGElement.prototype, "clientHeight", { get: () => 0 });
    });
    await ffPage.goto(url + "?lang=en#instance=receiver/A");
    await ffPage.locator('#svg g[data-block="receiver/A/RD"]').waitFor();
    await ffPage.locator("#toggleRouting").click();
    await ffPage.locator('#svg [data-routing-layer="metals"] rect').first().waitFor();
    const ffMetalCount = await ffPage.locator('#svg [data-routing-layer="metals"] rect').count();
    assert.ok(ffMetalCount >= 4, `Expected >=4 rendered metal rects even when svg.clientWidth===0, got ${ffMetalCount}`);
    const ffBlockBox = await ffPage.locator('#svg g[data-block="receiver/A/RD"]').boundingBox();
    assert.ok(ffBlockBox && ffBlockBox.x > 0 && ffBlockBox.y > 0, "Block must render inside visible canvas when svg.clientWidth===0");
    assert.deepEqual(ffErrors, []);
    await ffPage.close();

    // 13. Phone layout: one column, hierarchy as a panel, no sideways scrolling, safe touch editing
    const phoneContext = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const phone = await phoneContext.newPage();
    phone.on("pageerror", e => errors.push(e.message));
    for (const width of [360, 390, 770]) {
      await phone.setViewportSize({ width, height: 844 });
      await phone.goto(url + "?phone" + width + "#instance=receiver/A");
      const wide = await phone.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert.ok(wide <= 0, `Page scrolls sideways by ${wide}px at ${width}px`);
      assert.equal(await phone.locator("aside").isVisible(), false);
    }
    await phone.setViewportSize({ width: 390, height: 844 });
    if (process.env.PHONE_SCREENSHOT) await phone.screenshot({ path: process.env.PHONE_SCREENSHOT, fullPage: true });
    await phone.locator("#toggleTree").tap();
    assert.equal(await phone.locator("aside").isVisible(), true);
    if (process.env.PHONE_SCREENSHOT) await phone.screenshot({ path: process.env.PHONE_SCREENSHOT.replace(".png", "-tree.png") });
    await phone.locator("#tree .node").first().tap();
    assert.equal(await phone.locator("aside").isVisible(), false);
    assert.equal(await phone.locator("#cellName").innerText(), "receiver");
    await phone.goto(url + "?touch#instance=receiver/A");
    await phone.locator("#svg").scrollIntoViewIfNeeded();
    const cdp = await phoneContext.newCDPSession(phone);
    const touch = (type, pts) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: pts.map(([x, y], id) => ({ x, y, id })) });
    const rdSel = '#svg g[data-block="receiver/A/RD"]';
    const rdScale = async () => (await phone.locator(rdSel + " > rect").first().boundingBox());
    const rdPose = () => phone.evaluate(() => {
      const k = Object.keys(localStorage).find(x => x.startsWith("virtuoso-floorplan:layout:"));
      return k ? JSON.stringify(JSON.parse(localStorage[k])["demo/input_pair"]?.RD) : null;
    });
    const swipe = async () => {
      const b = await rdScale(), x = b.x + b.width / 2, y = b.y + b.height / 2;
      await touch("touchStart", [[x, y]]);
      for (let i = 1; i <= 5; i++) await touch("touchMove", [[x - 6 * i, y - 5 * i]]);
      await touch("touchEnd", []);
    };
    const pose0 = await rdPose();
    await swipe();
    assert.equal(await rdPose(), pose0, "Dragging an unselected block by touch must pan, not move it");
    assert.equal(await phone.locator(rdSel).getAttribute("data-selected"), "true");
    await swipe();
    const pose1 = await rdPose();
    assert.notEqual(pose1, pose0, "Dragging a selected block by touch must move it");
    const before = await rdScale(), sb = await phone.locator("#svg").boundingBox();
    assert.ok(before.x > sb.x && before.x + before.width < sb.x + sb.width, "Block must be in view");
    const px = before.x + before.width / 2 - 20, py = before.y + before.height / 2 + 30;
    await touch("touchStart", [[px - 30, py]]);
    await touch("touchStart", [[px - 30, py], [px + 30, py]]);
    for (let i = 1; i <= 6; i++) await touch("touchMove", [[px - 30 - 5 * i, py], [px + 30 + 5 * i, py]]);
    await touch("touchEnd", []);
    const zoomed = (await rdScale()).width / before.width;
    assert.ok(zoomed > 1.7 && zoomed < 2.3, `Pinch from 60px to 120px should zoom about 2x, got ${zoomed}`);
    assert.equal(await rdPose(), pose1, "Pinching must not move blocks");
    await phoneContext.close();

    assert.equal(worker("release").bound, false);
    assert.deepEqual(errors, []);
    console.log("Passed v1.4.1 full browser regression: English-only UI, Agent Rules modal & snapshot attachment, hard lock (L), orthogonal/diagonal ruler (K), Ctrl+drag marquee box select, Firefox svg.clientWidth=0 resilience, routing overlay, all 4 actions, planHash isolation, and release.");
  } finally {
    if (browser) await browser.close();
    if (server && server.exitCode === null) {
      const stopped = once(server, "exit");
      server.kill();
      await stopped;
    }
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}
main().catch(e => { console.error(e); process.exitCode = 1; });
