"""Reusable Python helpers for programmatic bottom-up floorplanning and symmetry verification."""
import json
import subprocess
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ENGINE_JS = SCRIPTS_DIR / "engine.js"

# Pose codes (matches SharedFloorplan.oriented):
# 0=R0, 1=R90(CW), 2=R180, 3=R270(CCW), 4=MY(horiz flip), 5=MY+R90, 6=MX(vert flip), 7=MX+R90
R0, R90, R180, R270, MY, MYR90, MX, MXR90 = range(8)
POSE_NAMES = ["R0", "R90", "R180", "R270", "MY", "MYR90", "MX", "MXR90"]


def load_js_object(path: Path) -> dict:
    raw = Path(path).read_text(encoding="utf-8").strip()
    start = raw.index("{")
    end = raw.rindex("}") + 1
    return json.loads(raw[start:end])


def save_js_object(path: Path, var_name: str, payload: dict):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(f"globalThis.{var_name} = {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))};\n", encoding="utf-8")
    tmp.replace(path)


def load_design(work_dir: Path) -> dict:
    return load_js_object(Path(work_dir) / "dist" / "design.js")


def dump_baseline(work_dir: Path, out_state: Path) -> dict:
    subprocess.run(["node", str(ENGINE_JS), str(work_dir), "dump-baseline", str(out_state)], check=True, capture_output=True)
    return json.loads(Path(out_state).read_text(encoding="utf-8"))


def report_module(work_dir: Path, master: str, state_path: Path | None = None) -> dict:
    st = str(state_path) if state_path else "-"
    proc = subprocess.run(
        ["node", str(ENGINE_JS), str(work_dir), "report", st, master],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(proc.stdout)


def report_all(work_dir: Path, state_path: Path | None = None) -> dict:
    st = str(state_path) if state_path else "-"
    proc = subprocess.run(
        ["node", str(ENGINE_JS), str(work_dir), "report", st, "--all"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(proc.stdout)


def export_physical_plan(
    work_dir: Path,
    state_path: Path,
    out_js: Path | None = None,
    notes_path: Path | None = None,
    edition: str = "physical-v1",
) -> dict:
    target = Path(out_js) if out_js else Path(work_dir) / "dist" / "physical-plan.js"
    notes_arg = str(notes_path) if notes_path else "-"
    proc = subprocess.run(
        ["node", str(ENGINE_JS), str(work_dir), "export", str(state_path), str(target), notes_arg, edition],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(proc.stdout)


def transform_point(x: float, y: float, o: int) -> tuple[float, float]:
    if o >= 4:
        x = -x
    r = o % 4
    if r == 1:
        return (-y, x)
    if r == 2:
        return (-x, -y)
    if r == 3:
        return (y, -x)
    return (x, y)


def oriented_box(ox: float, oy: float, w: float, h: float, o: int) -> tuple[float, float, float, float]:
    if o == 0:
        return (ox, oy, w, h)
    x, y = transform_point(ox, oy, o)
    dx, dy = transform_point(w, h, o)
    return (x + min(0.0, dx), y + min(0.0, dy), abs(dx), abs(dy))


def pose_for_topleft(target_x: float, target_y: float, local_box: tuple[float, float, float, float], o: int = 0) -> list:
    """Return SharedFloorplan pose [tx, ty, o] placing oriented local_box top-left at (target_x, target_y)."""
    bx, by, _, _ = oriented_box(*local_box, o)
    return [round(target_x - bx, 6), round(target_y - by, 6), int(o)]


def get_child_local_boxes(work_dir: Path, master: str, state_path: Path | None = None) -> dict[str, tuple[float, float, float, float]]:
    """Query exact local boxes (ox, oy, w, h) for every direct child of `master` given current bottom-up state."""
    rep = report_module(work_dir, master, state_path)
    design = load_design(work_dir)
    boxes = {}
    for b in rep["blocks"]:
        if b["isSub"]:
            sub_rep = report_module(work_dir, b["master"], state_path)
            bb = sub_rep["bbox"]
            boxes[b["id"]] = (bb["ox"], bb["oy"], bb["w"], bb["h"])
        elif b["hard"]:
            lw, lh = design["cells"][b["master"]]["layout"][:2]
            boxes[b["id"]] = (0.0, 0.0, float(lw), float(lh))
        else:
            if b["orientation"] % 2 == 1:
                boxes[b["id"]] = (0.0, 0.0, float(b["h"]), float(b["w"]))
            else:
                boxes[b["id"]] = (0.0, 0.0, float(b["w"]), float(b["h"]))
    return boxes


def unit_ids(rep: dict, owner: str) -> list[str]:
    """Return sorted physical block IDs belonging to schematic instance `owner`."""
    ids = [b["id"] for b in rep["blocks"] if b["owner"] == owner]

    def sort_key(s: str):
        if "@" not in s:
            return (0, 0)
        rest = s.split("@", 1)[1]
        if "." in rest:
            c, f = rest.split(".", 1)
            return (int(c), int(f))
        return (int(rest), 0)

    return sorted(ids, key=sort_key)


def place_abba_rows(
    a_ids: list[str],
    b_ids: list[str],
    unit_w: float,
    unit_h: float,
    x0: float,
    y0: float,
    rows: int,
    orient: int = 0,
    x_gap: float = 0.0,
    y_gap: float = 0.0,
    pattern_fn=None,
) -> dict[str, list]:
    """Place equal-count matched pair A, B in symmetric common-centroid rows (default ABBA / BAAB)."""
    if len(a_ids) != len(b_ids) or not a_ids:
        raise ValueError("ABBA placement requires equal non-empty unit lists")
    total = len(a_ids) * 2
    if total % rows != 0:
        raise ValueError(f"Total units {total} not divisible by rows={rows}")
    cols = total // rows
    if cols % 2 != 0:
        raise ValueError(f"Columns {cols} must be even for symmetric ABBA placement")
    ow = unit_h if orient % 2 == 1 else unit_w
    oh = unit_w if orient % 2 == 1 else unit_h
    lbox = (0.0, 0.0, unit_w, unit_h)
    poses = {}
    ai = bi = 0
    for r in range(rows):
        for c in range(cols):
            if pattern_fn is not None:
                is_a = bool(pattern_fn(r, c, rows, cols))
            elif cols % 4 == 0:
                k = c % 4
                outer = (k == 0 or k == 3)
                is_a = (r % 2 == 0) == outer
            else:
                half = cols // 2
                idx = c if c < half else (cols - 1 - c)
                is_a = ((idx + r) % 2 == 0)
            uid = a_ids[ai] if is_a else b_ids[bi]
            if is_a:
                ai += 1
            else:
                bi += 1
            px = x0 + c * (ow + x_gap)
            py = y0 + r * (oh + y_gap)
            poses[uid] = pose_for_topleft(px, py, lbox, orient)
    return poses


def check_pair_centroid(rep: dict, owner_a: str, owner_b: str) -> tuple[float, float]:
    ca = rep["centroids"][owner_a]
    cb = rep["centroids"][owner_b]
    return (round(ca["cx"] - cb["cx"], 4), round(ca["cy"] - cb["cy"], 4))
