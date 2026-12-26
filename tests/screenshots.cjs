"use strict";
// Retake the README pictures from the bundled demo: node tests/screenshots.cjs [output folder]
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const { once } = require("node:events"), readline = require("node:readline");
const { chromium } = require("playwright");
const root = path.resolve(__dirname, "../plugins/virtuoso-floorplan"), python = process.env.PYTHON || "python";
const out = path.resolve(process.argv[2] || path.join(__dirname, "../docs/en"));
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "floorplan-shots-")), work = path.join(tmp, "demo");
const env = { ...process.env, PYTHONUTF8: "1", FLOORPLAN_CHAT_ID: "screenshots", FLOORPLAN_AGENT_NAME: "Claude" };
const cmd = (name, ...args) => execFileSync(python, ["-B", path.join(root, "scripts", name), ...args], { env, encoding: "utf8" });

async function main() {
  let server, browser;
  try {
    fs.mkdirSync(out, { recursive: true });
    cmd("floorplan.py", "demo", "--work", work);
    cmd("bridge.py", "--work", work, "bind");
    server = spawn(python, ["-B", path.join(root, "scripts/bridge.py"), "--work", work, "serve", "--port", "0"], { env, stdio: ["ignore", "pipe", "ignore"] });
    const [line] = await once(readline.createInterface({ input: server.stdout }), "line");
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
    browser = await chromium.launch({ channel: "chrome", headless: true });
    const page = await browser.newPage({ viewport: { width: 1520, height: 910 }, deviceScaleFactor: 2 });
    const shot = name => page.screenshot({ path: path.join(out, name) });
    const say = async text => { await page.locator("#guidance").fill(text); await page.locator("#guidance").blur(); };
    const fit = async () => { await page.locator("#schFit").click(); await page.locator("#fit").click(); };
    const facts = async () => (await page.locator("main").innerText()).match(/Floorplan Box[\s\S]*?Blocks\s+\d+/)?.[0].replace(/\s+/g, " ");

    // Top level of the demo
    await page.goto(url + "#instance=receiver");
    await fit();
    await say("Mirror the two input pairs and keep the enable buffer close to them.");
    console.log("top", await facts());
    await shot("01_hierarchy.png");

    // Placement of one shared module, with the schematic following the selection
    await page.goto(url + "?pair#instance=receiver/A/QA");
    await fit();
    await say("Interdigitate QA and QB as A B B A / B A A B, with dummies at the edge.");
    console.log("pair", await facts());
    await shot("02_auto_floorplan.png");

    // Manual move: the dummy resistor starts on top of a QB finger; drag it to the empty corner
    await page.goto(url + "?move#instance=receiver/A/RD");
    await fit();
    console.log("before", await facts());
    await shot("03a_manual_before.png");
    const box = await page.locator('#svg g[data-block="receiver/A/RD"] > rect').first().boundingBox();
    const x = box.x + box.width / 2, y = box.y + box.height / 2, um = box.width / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x - 3 * um, y + um, { steps: 6 });
    await page.mouse.move(x - 6.55 * um, y + 1.2 * um, { steps: 6 });
    await page.mouse.up();
    await page.mouse.move(5, 5);
    await fit();
    console.log("after", await facts());
    await shot("03b_manual_after.png");

    // Routing overlay
    await page.goto(url + "?route#instance=receiver/A/QB");
    await fit();
    await page.locator("#toggleRouting").click();
    await page.locator("#minus").click();
    await say("Route P and N symmetrically on M3 and tie the guard ring to VSS.");
    console.log("route", await page.locator("#routingLegend").innerText());
    await shot("04_auto_routing.png");

    // Net highlight
    await page.locator('#svg [data-wire-layer="M3"][data-route-net="P"]').first().click({ force: true });
    await say("Check net P against the schematic.");
    await page.mouse.move(5, 5);
    await shot("05_routing_highlight.png");

    // Action buttons
    const boxes = await Promise.all(["#auto", "#autoRoute", "#generateOa", "#independentReview", "#reverseImport"].map(s => page.locator(s).boundingBox()));
    const x0 = Math.min(...boxes.map(b => b.x)) - 10, y0 = Math.min(...boxes.map(b => b.y)) - 10;
    const x1 = Math.max(...boxes.map(b => b.x + b.width)) + 10, y1 = Math.max(...boxes.map(b => b.y + b.height)) + 8;
    await page.screenshot({ path: path.join(out, "06a_independent_review_toggle.png"), clip: { x: x0, y: y0, width: x1 - x0, height: y1 - y0 } });

    // Phone layout
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    const phone = await ctx.newPage();
    await phone.goto(url + "?phone#instance=receiver/A/QB");
    await phone.locator("#toggleRouting").tap();
    await phone.locator("#fit").tap();
    await phone.mouse.move(1, 1);
    await phone.locator("#svg").scrollIntoViewIfNeeded();
    await phone.screenshot({ path: path.join(out, "07_phone.png") });
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}
main().catch(e => { console.error(e); process.exit(1); });
