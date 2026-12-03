"""Ca kiem plugin kho WIKIPEDIA (P3-wk, RAW-CV-0421): plugin = ca kho, khong co .claude-plugin/.

NGUON: CHEP tu tests/plugin/test_plugin.py cua hethongphapluat (khung HTPL sha16 e8014c8dc96bf429; khung goc vbpl-vn
586fbcf28b5f9fb3), khong dung khung chung. Kho WIKIPEDIA ghim sha16 khung nguon rieng: e8014c8d (thu Hethong 87ea27ac muc 4).
Doi so voi khung HTPL: (1) ma dinh danh kho nay: nguon RAW-NG-0007, kho RAW-KHO-0007, ten kho WIKIPEDIA
(MA_NGUON_KY_VONG/MA_KHO_KY_VONG/TEN_KHO_KY_VONG); (2) NGOAI_LE_SKILL gom 7 skill Gia Lai/tinh/INF (R0 21:07 03/12, RAW-QD-0302); moi skill khac duoi skills/ phai co ma RAW-SK
va nut khop (khong co ngoai le nao khac); (3) ten kho trong chu thich. Phan con lai giu nguyen.

Chay:  python3 -I tests/plugin/test_plugin.py [--kho DUONG] [--nut-dir DUONG] [--bo-qua-sha16]
                                             [--may-cap-nhat TEP] [--schema TEP] [--claude LENH]
                                             [--ontology-dir DUONG] [--trung-tam-dir DUONG] [--chi-ca 2]
Moi ca hong -> rc 1 (assert that). Ca bo qua duoc ghi ro "BO-QUA", khong gia lap pass.
Chi dung thu vien chuan; jsonschema chi dung neu co. Chay duoc Python 3.9 va 3.14.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

RAW = Path(os.path.expanduser("~/RAW"))
CAM_O_GOC = ("agents", "hooks", ".mcp.json", ".claude-plugin")
TRANG_KHUNG_CHUNG = {"ra_soat_bo_sung.py"}
RE_TOOLS = re.compile(r"(?:/Users/[^/\s\"']+|~|\$HOME)?/RAW/context/tools/([A-Za-z0-9_.\-]+)|~/RAW/context/tools/([A-Za-z0-9_.\-]+)")
# Skill chung nhieu kho, chua co nut RAW-SK (ngoai le ghi ro ten; skill la khac -> ca 4 hong)
NGOAI_LE_SKILL = ("collect-gialai-commune-leadership", "collect-gialai-provincial-system", "collect-provincial-office-holders", "discover-provincial-organization-tree", "normalize-raw-markdown", "receive-inf-request", "verify-wikipedia-query")
NGOAI_LE_SKILL_LY_DO = "chưa theo dõi git, ngoài nguồn Wikipedia (Gia Lai/tỉnh/INF), không cấp mã theo RAW-QD-0302"
MA_NGUON_KY_VONG = "RAW-NG-0007"
MA_KHO_KY_VONG = "RAW-KHO-0007"
TEN_KHO_KY_VONG = "WIKIPEDIA"
HAM_MAY = ("LoiCauHinh", "_kiem_cau_hinh", "_lenh_nhieu", "_ds_lenh")


class Hong(AssertionError):
    pass


class BoQua(Exception):
    pass


def _fm(p):
    parts = p.read_text(encoding="utf-8").split("---")
    d = {}
    if len(parts) < 3:
        return d
    for l in parts[1].splitlines():
        m = re.match(r"^([a-z_0-9]+): (.*)$", l)
        if m:
            try:
                d[m.group(1)] = json.loads(m.group(2))
            except ValueError:
                d[m.group(1)] = m.group(2)
    return d


def _skills(kho):
    return sorted((kho / "skills").glob("*/SKILL.md"))


def ca1_goc_kho(a):
    co = [n for n in CAM_O_GOC if (a.kho / n).exists() or (a.kho / n).is_symlink()]
    if co:
        raise Hong("goc kho co %s (plugin = ca kho, khong dong goi plugin)" % co)
    return "goc kho sach: khong co %s" % list(CAM_O_GOC)


def _nap_ham_may(tep):
    src = Path(tep).read_text(encoding="utf-8")
    keep = [n for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in HAM_MAY]
    thieu = set(HAM_MAY) - {n.name for n in keep}
    if thieu:
        raise Hong("may cap nhat thieu ham %s" % sorted(thieu))
    ns = {"sys": sys, "os": os, "re": re, "json": json, "Path": Path}
    exec(compile(ast.Module(keep, []), "cap_nhat_hang_ngay(ast)", "exec"), ns)
    return ns


def _kiem_khoa_thu_cong(c, schema):
    loi = []
    if not isinstance(c, dict):
        return ["goc khong phai doi tuong"]
    for k in schema.get("required", []):
        if k not in c:
            loi.append("thieu khoa bat buoc %s" % k)
    for k, sp in schema.get("properties", {}).items():
        if k in c and sp.get("type") == "string":
            if not isinstance(c[k], str):
                loi.append("%s phai la chuoi" % k)
            elif sp.get("pattern") and not re.search(sp["pattern"], c[k]):
                loi.append("%s khong khop %s" % (k, sp["pattern"]))
    cn = c.get("cap_nhat")
    if isinstance(cn, dict):
        t = cn.get("that")
        if not isinstance(t, list) or len(t) < 1:
            loi.append("cap_nhat.that phai la mang >= 1 phan tu")
    elif "cap_nhat" in c:
        loi.append("cap_nhat phai la doi tuong")
    return loi


RE_MA_NG = re.compile(r"^RAW-NG-[0-9]{4}$")
RE_MA_KHO = re.compile(r"^RAW-KHO-[0-9]{4}$")


def _tep_cau_hinh(a):
    """Tep trong kho (sau 4b) neu co; chua co thi tep trung tam <trung-tam-dir>/<ten kho>.json. Khong bo qua."""
    trong = a.kho / "context" / "nguon-cau-hinh.json"
    if trong.is_file():
        return trong
    tt = a.trung_tam_dir / (a.kho.name + ".json")
    if tt.is_file():
        return tt
    raise Hong("khong co %s va khong co %s" % (trong, tt))


def _nut_ontology(a, thu_muc, ma, kieu):
    """Doc frontmatter nut ontology (khong chay may). Tra ve dict; loi -> Hong."""
    p = a.ontology_dir / "mien-du-lieu" / thu_muc / (ma + ".md")
    if not p.is_file():
        raise Hong("khong co nut %s %s (%s)" % (kieu, ma, p))
    d = _fm(p)
    if d.get("type") != kieu:
        raise Hong("nut %s type %r != %s" % (ma, d.get("type"), kieu))
    if d.get("trang_thai") != "hieu-luc":
        raise Hong("nut %s trang_thai %r != hieu-luc" % (ma, d.get("trang_thai")))
    return d


def _doi_chieu_ontology(a, c):
    if not isinstance(c, dict):
        raise Hong("tep cau hinh goc khong phai doi tuong")
    ma_ng, ma_kho = c.get("ma_nguon"), c.get("ma_kho")
    for k, v in (("ma_nguon", ma_ng), ("ma_kho", ma_kho)):
        if v is None:
            raise Hong("chua co %s trong tep dang kiem %s" % (k, a.tep_dang_kiem))
    if a.kho.name == TEN_KHO_KY_VONG:
        if ma_ng != MA_NGUON_KY_VONG:
            raise Hong("ma_nguon %r != %s cua kho %s" % (ma_ng, MA_NGUON_KY_VONG, TEN_KHO_KY_VONG))
        if ma_kho != MA_KHO_KY_VONG:
            raise Hong("ma_kho %r != %s cua kho %s" % (ma_kho, MA_KHO_KY_VONG, TEN_KHO_KY_VONG))
    if not isinstance(ma_ng, str) or not RE_MA_NG.match(ma_ng):
        raise Hong("ma_nguon %r khong hop le" % (ma_ng,))
    if not isinstance(ma_kho, str) or not RE_MA_KHO.match(ma_kho):
        raise Hong("ma_kho %r khong hop le" % (ma_kho,))
    ng = _nut_ontology(a, "nguon", ma_ng, "Nguon")
    if ng.get("kho") != ma_kho:
        raise Hong("Nguon %s co kho %r != ma_kho %r cua tep cau hinh" % (ma_ng, ng.get("kho"), ma_kho))
    kh = _nut_ontology(a, "kho", ma_kho, "Kho")
    duong = kh.get("duong")
    if not isinstance(duong, str) or not duong:
        raise Hong("Kho %s thieu duong" % ma_kho)
    d1 = Path(os.path.expanduser(duong)).resolve()
    d2 = a.kho.resolve()
    if d1 != d2:
        raise Hong("Kho %s duong %s != kho dang kiem %s" % (ma_kho, d1, d2))
    return "ontology khop: %s(hieu-luc) -> %s(hieu-luc) duong %s" % (ma_ng, ma_kho, d1)


def ca2_nguon_cau_hinh(a):
    tep = _tep_cau_hinh(a)
    a.tep_dang_kiem = tep
    c = json.loads(tep.read_text(encoding="utf-8"))
    ns = _nap_ham_may(a.may_cap_nhat)
    try:
        ns["_kiem_cau_hinh"](c, c.get("kho") if isinstance(c, dict) else "")
    except Exception as e:
        raise Hong("_kiem_cau_hinh cua may: %s" % e)
    if isinstance(c, dict) and c.get("kho") != a.kho.name and not a.cho_phep_lech_ten:
        raise Hong("kho %r khong khop ten thu muc %r" % (c.get("kho"), a.kho.name))
    ont = _doi_chieu_ontology(a, c)
    if Path(a.schema).is_file():
        schema = json.loads(Path(a.schema).read_text(encoding="utf-8"))
    else:  # khong co tep schema o may: dung ban toi thieu chep tu NguonCauHinh.schema.json, ghi ro
        schema = {"required": ["kho", "cap_nhat"], "properties": {
            "kho": {"type": "string"}, "ma_nguon": {"type": "string", "pattern": "^RAW-NG-[0-9]{4}$"},
            "ma_kho": {"type": "string", "pattern": "^RAW-KHO-[0-9]{4}$"}}}
    try:
        import jsonschema  # noqa
        try:
            jsonschema.validate(c, schema)
        except jsonschema.ValidationError as e:
            raise Hong("NguonCauHinh.schema: %s" % e.message)
        cach = "jsonschema"
    except ImportError:
        loi = _kiem_khoa_thu_cong(c, schema)
        if loi:
            raise Hong("NguonCauHinh.schema (thu cong): %s" % "; ".join(loi))
        cach = "thu cong (khong co jsonschema)"
    return "dang kiem %s; _kiem_cau_hinh dat; %s; schema dat bang %s" % (tep, ont, cach)


def _lenh_trong(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, list):
        for e in x:
            for s in _lenh_trong(e):
                yield s
    elif isinstance(x, dict):
        for e in x.values():
            for s in _lenh_trong(e):
                yield s


def ca3_khong_tro_tools(a):
    nguon = []
    tep = a.kho / "context" / "nguon-cau-hinh.json"
    if tep.is_file():
        c = json.loads(tep.read_text(encoding="utf-8"))
        nguon.append((str(tep.relative_to(a.kho)), "\n".join(_lenh_trong(c))))
    for p in _skills(a.kho):
        nguon.append((str(p.relative_to(a.kho)), p.read_text(encoding="utf-8")))
    if not nguon:
        raise BoQua("khong co cau hinh/skill de quet")
    loi = []
    for ten, txt in nguon:
        for m in RE_TOOLS.finditer(txt):
            f = m.group(1) or m.group(2)
            if f not in TRANG_KHUNG_CHUNG:
                loi.append("%s tro ~/RAW/context/tools/%s" % (ten, f))
    if loi:
        raise Hong("; ".join(loi))
    return "quet %d nguon, khong tro tools (tru %s)" % (len(nguon), sorted(TRANG_KHUNG_CHUNG))


def _nut_trong_kho(a):
    """Cac nut RAW-SK o --nut-dir co `duong` tro vao skills/<ten>/SKILL.md cua kho -> {ten: nut}."""
    if not a.nut_dir.is_dir():
        raise Hong("khong co thu muc nut %s" % a.nut_dir)
    goc = {str(a.kho).rstrip("/"), str(a.kho.resolve()).rstrip("/")}
    nut = {}
    for p in sorted(a.nut_dir.glob("RAW-SK-*.md")):
        d = _fm(p)
        duong = d.get("duong")
        if not d.get("ma") or not isinstance(duong, str):
            continue
        for g in goc:
            if duong.startswith(g + "/skills/") and duong.endswith("/SKILL.md"):
                ten = duong[len(g) + len("/skills/"):-len("/SKILL.md")]
                nut[ten] = d
                break
    return nut


def ca4_ma_sha16(a):
    nut = _nut_trong_kho(a)
    if not nut:
        raise Hong("khong co nut RAW-SK nao co duong tro vao %s/skills/ (o %s)" % (a.kho, a.nut_dir))
    loi, ok, ngoai = [], [], []
    # (a) moi nut tro vao kho: skill phai ton tai, neu ma dung, sha16 khop
    for ten, n in sorted(nut.items()):
        p = a.kho / "skills" / ten / "SKILL.md"
        if not p.is_file():
            loi.append("%s: nut %s tro vao tep khong ton tai" % (ten, n["ma"]))
            continue
        s = p.read_text(encoding="utf-8")
        m = re.search(r"^ma: *\"?(RAW-SK-\d{4})\"?\s*$", s, re.M)
        if not m:
            loi.append("%s thieu dong 'ma: RAW-SK-NNNN' (nut %s)" % (ten, n["ma"]))
            continue
        if m.group(1) != n["ma"]:
            loi.append("%s: ma trong skill %s != ma nut %s" % (ten, m.group(1), n["ma"]))
            continue
        if a.bo_qua_sha16:
            ok.append(n["ma"])
            continue
        h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        if h != n.get("sha16"):
            loi.append("%s: sha16 tep %s != nut %s %s" % (ten, h, n["ma"], n.get("sha16")))
        else:
            ok.append(n["ma"])
    # (b) skill trong kho khong co nut: phai nam trong NGOAI_LE_SKILL (khong bo qua ngam)
    for p in _skills(a.kho):
        ten = p.parent.name
        if ten in nut:
            continue
        if ten in NGOAI_LE_SKILL:
            ngoai.append(ten)
        else:
            loi.append("%s: skill trong kho khong co nut RAW-SK va khong nam trong NGOAI_LE_SKILL" % ten)
    if loi:
        raise Hong("; ".join(loi))
    tail = "; ngoai le co ghi (%s): %s" % (NGOAI_LE_SKILL_LY_DO, ngoai) if ngoai else ""
    if a.bo_qua_sha16:
        return "SO BO: chi kiem dong ma (%s); KHONG kiem sha16 (--bo-qua-sha16) -> chua du de dat T185%s" % (ok, tail)
    return "ma + sha16 khop nut: %s%s" % (ok, tail)


def ca5_claude_validate(a):
    lenh = a.claude or shutil.which("claude")
    if not lenh:
        raise BoQua("khong co lenh claude trong PATH")
    r = subprocess.run([lenh, "plugin", "validate", str(a.kho)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=120)
    if r.returncode != 0:
        raise Hong("claude plugin validate rc=%d: %s" % (r.returncode, r.stdout[-300:].strip()))
    return "claude plugin validate rc 0"


CA = [("1-goc-kho", ca1_goc_kho), ("2-nguon-cau-hinh", ca2_nguon_cau_hinh), ("3-khong-tro-tools", ca3_khong_tro_tools),
      ("4-ma-sha16", ca4_ma_sha16), ("5-claude-validate", ca5_claude_validate)]


def chay(a):
    kq, rc = [], 0
    chon = set(a.chi_ca.split(",")) if a.chi_ca else None
    for ten, f in CA:
        if chon is not None and ten.split("-")[0] not in chon:
            continue
        try:
            t = f(a)
            kq.append({"ca": ten, "kq": "dat", "ghi": t})
        except BoQua as e:
            kq.append({"ca": ten, "kq": "bo-qua", "ghi": str(e)})
        except Hong as e:
            kq.append({"ca": ten, "kq": "hong", "ghi": str(e)})
            rc = 1
        except Exception as e:  # loi bat ngo cung la hong, khong nuot
            kq.append({"ca": ten, "kq": "hong", "ghi": "%s: %s" % (type(e).__name__, e)})
            rc = 1
    return rc, kq


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kho", default=str(Path(__file__).resolve().parents[2]), help="goc kho (mac dinh: cha 3 cap cua tep test)")
    ap.add_argument("--nut-dir", default=str(RAW / "context/ontology/van-hanh/skill"))
    ap.add_argument("--bo-qua-sha16", action="store_true", help="CHI kiem so bo; khong du de dat T185")
    ap.add_argument("--may-cap-nhat", default=str(RAW / "context/tools/cap_nhat_hang_ngay.py"))
    ap.add_argument("--schema", default=None, help="NguonCauHinh.schema.json (mac dinh: canh test hoac ontology)")
    ap.add_argument("--claude", default=None)
    ap.add_argument("--ontology-dir", default=str(RAW / "context/ontology"), help="goc ontology (mac dinh ~/RAW/context/ontology)")
    ap.add_argument("--trung-tam-dir", default=str(RAW / "context/nguon-cau-hinh"), help="thu muc tep cau hinh trung tam")
    ap.add_argument("--chi-ca", default=None, help="chi chay cac ca co so dau ten nay, vd 2 hoac 2,3 (mac dinh: tat ca)")
    ap.add_argument("--cho-phep-lech-ten", action="store_true", help="chi dung cho kho tam khi thu")
    a = ap.parse_args(argv)
    a.kho = Path(a.kho)
    a.nut_dir = Path(a.nut_dir)
    a.ontology_dir = Path(os.path.expanduser(a.ontology_dir))
    a.trung_tam_dir = Path(os.path.expanduser(a.trung_tam_dir))
    if a.schema is None:
        for c in (Path(__file__).resolve().parent / "NguonCauHinh.schema.json",
                  RAW / "context/ontology/NguonCauHinh.schema.json", a.kho / "context/NguonCauHinh.schema.json"):
            if c.is_file():
                a.schema = str(c)
                break
        else:
            a.schema = str(RAW / "context/ontology/NguonCauHinh.schema.json")
    rc, kq = chay(a)
    for x in kq:
        print("[%s] %s: %s" % (x["kq"].upper(), x["ca"], x["ghi"]))
    print(json.dumps({"rc": rc, "bo_qua_sha16": a.bo_qua_sha16, "ca": [[x["ca"], x["kq"]] for x in kq]}, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
