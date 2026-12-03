#!/usr/bin/env python3
"""wikipedia_cap_nhat.py - nguồn WIKIPEDIA: ba lệnh cap-nhat | lui | ra-soat.

  cap-nhat  so revid mới nhất của các trang ĐÃ CÓ (bang_trang) với bản cục bộ; trang đổi thì tải bản mới
            (và các trang trong hàng bổ sung do ra-soat ghi nếu bản cục bộ thiếu/hỏng).
  lui       tải lùi theo yêu cầu: --tieu-de T [--tu YYYY-MM-DD] [--den YYYY-MM-DD] [--so N]
  ra-soat   rà soát bổ sung bằng ra_soat_bo_sung.py (T03) + bo_chuyen_wikipedia.py; chỉ đọc cục bộ.

Cấu hình: thư mục --cau-hinh-dir chứa tệp JSON theo định dạng nguồn của T02
(kho, thu_tu, bat, cap_nhat.that/thu, lui, ra_soat) cộng khối "wikipedia":
  goc (https://vi.wikipedia.org), mien [host được phép], api_duong (mặc định /w/api.php), user_agent (có liên hệ),
  nhip_giay (>=5), bang_trang, thu_muc_ra, so (sổ jsonl chỉ ghi thêm), hang_bo_sung, so_ra_soat,
  ty_le_mau, ngay_gan, dung_flag [đường].
Mỗi tệp cấu hình = một nguồn; lỗi/chặn ở nguồn này không làm dừng nguồn khác.
Mặc định dry-run: không ghi gì. --ghi mới ghi MỚI vào thu_muc_ra (không đè) và nối sổ.
Tuân robots.txt, nhịp >= 5 giây giữa mọi yêu cầu, chỉ miền trong "mien", không theo chuyển hướng,
gặp 403/429/503/trang không-JSON/maxlag thì DỪNG nguồn (không thử lách chặn chống robot).
rc: 0 xong; 1 lỗi bất ngờ; 2 sai tham số; 3 cờ dừng chung; 4 cấu hình hỏng/thiếu; 5 nguồn bị chặn (robots/chống robot/mạng).
Tương thích Python 3.9+; chỉ stdlib."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

HERE = os.path.dirname(os.path.abspath(__file__))
NHIP_MIN = 5.0


class LoiCauHinh(Exception):
    pass


class Chan(Exception):
    pass


def co_dung_chung():
    h = os.path.expanduser("~")
    for g in (h + "/WISDOM/DIKW_CORE/status", h + "/RAW/status"):
        for n in ("dung-chung.flag", "dung-raw.flag"):
            if os.path.lexists(g + "/" + n):
                return g + "/" + n
    return None


def _duong(x, ten):
    if not isinstance(x, str) or not x:
        raise LoiCauHinh(ten + ": phai la duong")
    p = os.path.expanduser(x)
    if not os.path.isabs(p):
        raise LoiCauHinh(ten + ": phai la duong tuyet doi")
    return p


def kiem_cau_hinh(j, stem):
    if not isinstance(j, dict):
        raise LoiCauHinh("goc phai la doi tuong")
    kho = j.get("kho")
    if not isinstance(kho, str) or not kho or kho != stem:
        raise LoiCauHinh("kho thieu/khong khop ten tep")
    if not isinstance(j.get("bat", True), bool):
        raise LoiCauHinh("bat phai la true/false")
    cn = j.get("cap_nhat")
    if not isinstance(cn, dict) or "that" not in cn:
        raise LoiCauHinh("cap_nhat.that bat buoc")
    w = j.get("wikipedia")
    if not isinstance(w, dict):
        raise LoiCauHinh("thieu khoi wikipedia")
    goc = w.get("goc")
    if not isinstance(goc, str):
        raise LoiCauHinh("goc phai la URL")
    pu = urllib.parse.urlparse(goc)
    if pu.scheme not in ("https", "http") or not pu.netloc or pu.path not in ("", "/"):
        raise LoiCauHinh("goc phai la scheme://host")
    mien = w.get("mien")
    if not (isinstance(mien, list) and mien and all(isinstance(m, str) and m for m in mien)):
        raise LoiCauHinh("mien phai la danh sach host")
    if pu.netloc not in mien:
        raise LoiCauHinh("host cua goc khong nam trong mien")
    ua = w.get("user_agent")
    if not isinstance(ua, str) or "@" not in ua and "http" not in ua:
        raise LoiCauHinh("user_agent phai co lien he")
    nh = w.get("nhip_giay", NHIP_MIN)
    if isinstance(nh, bool) or not isinstance(nh, (int, float)) or nh < NHIP_MIN:
        raise LoiCauHinh("nhip_giay phai >= 5")
    c = {"kho": kho, "bat": j.get("bat", True), "thu_tu": j.get("thu_tu", 1000), "goc": goc.rstrip("/"),
         "mien": mien, "ua": ua, "nhip": float(nh), "api": w.get("api_duong", "/w/api.php")}
    if not str(c["api"]).startswith("/"):
        raise LoiCauHinh("api_duong phai bat dau bang /")
    for k in ("bang_trang", "thu_muc_ra", "so"):
        c[k] = _duong(w.get(k), k)
    for k in ("hang_bo_sung", "so_ra_soat"):
        c[k] = _duong(w[k], k) if w.get(k) else None
    c["yeu_cau_lui"] = _duong(w["yeu_cau_lui"], "yeu_cau_lui") if w.get("yeu_cau_lui") else None
    c["ty_le_mau"] =w.get("ty_le_mau", 0.02)
    c["ngay_gan"] = w.get("ngay_gan", 30)
    df = w.get("dung_flag", [])
    if not isinstance(df, list) or not all(isinstance(s, str) for s in df):
        raise LoiCauHinh("dung_flag phai la danh sach chuoi")
    c["dung_flag"] = [os.path.expanduser(s) for s in df]
    return c


def nap_cau_hinh(thu_muc, kho=None):
    """→ (danh sách cấu hình hợp lệ & bật, {tệp: lỗi}). Thiếu thư mục → LoiCauHinh."""
    if not os.path.isdir(thu_muc):
        raise LoiCauHinh("khong co thu muc cau hinh")
    ok, hong = [], {}
    for ten in sorted(os.listdir(thu_muc)):
        if not ten.endswith(".json") or ten.startswith((".", "_")):
            continue
        stem = ten[:-5]
        if kho and stem != kho:
            continue
        try:
            with open(os.path.join(thu_muc, ten), encoding="utf-8") as f:
                j = json.load(f)
            if not isinstance(j, dict) or "wikipedia" not in j:
                continue  # nguồn khác, không phải việc của công cụ này
            c = kiem_cau_hinh(j, stem)
        except (LoiCauHinh, OSError, ValueError) as e:
            hong[stem] = (type(e).__name__ + ": " + str(e))[:200]
            continue
        if c["bat"]:
            ok.append(c)
    if not ok and not hong:
        raise LoiCauHinh("khong co cau hinh wikipedia nao")
    return sorted(ok, key=lambda c: (c["thu_tu"], c["kho"])), hong


class _KhongChuyenHuong(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class May:
    """Tầng mạng: miền cho phép, robots, nhịp, không chuyển hướng, dừng khi bị chặn."""

    def __init__(self, c, ngu=None, dong_ho=None, mo=None):
        self.c = c
        self.ngu = ngu or (lambda s: time.sleep(s))  # tra module time lúc chạy (ca thử đổi được đồng hồ)
        self.dong_ho = dong_ho or (lambda: time.monotonic())
        self.cuoi = None
        self.so_yc = 0
        self.rb = None
        self.mo = mo or urllib.request.build_opener(_KhongChuyenHuong).open

    def _cho(self):
        if self.cuoi is not None:
            thieu = self.c["nhip"] - (self.dong_ho() - self.cuoi)
            if thieu > 0:
                self.ngu(thieu)
        self.cuoi = self.dong_ho()

    def _lay(self, url):
        host = urllib.parse.urlparse(url).netloc
        if host not in self.c["mien"]:
            raise Chan("mien_khong_duoc_phep:" + host)
        self._cho()
        self.so_yc += 1
        rq = urllib.request.Request(url, headers={"User-Agent": self.c["ua"], "Accept": "application/json, text/plain"})
        try:
            with self.mo(rq, timeout=30) as r:
                return r.status, r.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429, 503):
                raise Chan("chan_http_%d" % e.code)
            return e.code, b""
        except (urllib.error.URLError, OSError) as e:
            raise Chan("mang:" + type(e).__name__)

    def _robots(self):
        if self.rb is not None:
            return
        st, body = self._lay(self.c["goc"] + "/robots.txt")
        rp = urllib.robotparser.RobotFileParser()
        if st == 200:
            rp.parse(body.decode("utf-8", "replace").splitlines())
        elif st == 404:
            rp.parse([])
        else:
            raise Chan("robots_http_%d" % st)
        self.rb = rp

    def get(self, tham_so):
        self._robots()
        q = dict(tham_so)
        q.update({"format": "json", "formatversion": "2", "maxlag": "5"})
        url = self.c["goc"] + self.c["api"] + "?" + urllib.parse.urlencode(sorted(q.items()))
        if not self.rb.can_fetch(self.c["ua"], url):
            raise Chan("robots_cam")
        st, body = self._lay(url)
        if st != 200:
            raise Chan("http_%d" % st)
        try:
            j = json.loads(body.decode("utf-8"))
        except ValueError:
            raise Chan("khong_phai_json_nghi_chong_robot")
        if not isinstance(j, dict):
            raise Chan("phan_hoi_la")
        if "error" in j:
            raise Chan("api:" + str(j["error"].get("code", "?") if isinstance(j["error"], dict) else "?"))
        return j


def _bo_chuyen():
    return _nap("bo_chuyen_wikipedia", os.path.join(HERE, "bo_chuyen_wikipedia.py"))


def _nap(ten, duong):
    spec = importlib.util.spec_from_file_location(ten, duong)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def gio():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def ghi_moi(thu_muc, pageid, revid, doc):
    """Ghi tệp mới (tạm rồi đổi tên nguyên tử), không đè: trùng tên thì thêm -n."""
    os.makedirs(thu_muc, exist_ok=True)
    n = 1
    while True:
        ten = "%s-%s.json" % (pageid, revid) if n == 1 else "%s-%s-%d.json" % (pageid, revid, n)
        dich = os.path.join(thu_muc, ten)
        if not os.path.lexists(dich):
            break
        n += 1
    tam = dich + ".tmp%d" % os.getpid()
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, sort_keys=True)
    os.link(tam, dich)  # link không đè nếu tồn tại
    os.unlink(tam)
    return dich


def ghi_so(duong, dong):
    os.makedirs(os.path.dirname(duong) or ".", exist_ok=True)
    with open(duong, "a", encoding="utf-8") as f:
        f.write(json.dumps(dong, ensure_ascii=False, sort_keys=True) + "\n")


def tai_noi_dung(may, c, trang, revid):
    j = may.get({"action": "query", "prop": "revisions", "rvprop": "ids|timestamp|content", "rvslots": "main",
                 "revids": str(revid)})
    try:
        p = j["query"]["pages"][0]
        r = p["revisions"][0]
        w = r["slots"]["main"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(w, str) or not w.strip():
        return None
    return {"tieu_de": p.get("title", trang[0]), "pageid": int(trang[1]), "revid": int(r["revid"]),
            "timestamp": r.get("timestamp"), "wikitext": w, "sha256": hashlib.sha256(w.encode("utf-8")).hexdigest(),
            "tai_luc": gio(), "nguon": c["goc"] + "/?oldid=" + str(r["revid"])}


def _doc_hang(c):
    return {d.split("\t")[0] for d in open(c["hang_bo_sung"], encoding="utf-8").read().splitlines()
            if d and not d.startswith("#")} if c["hang_bo_sung"] and os.path.isfile(c["hang_bo_sung"]) else set()


def cap_nhat(c, ghi, so, may):
    bc = _bo_chuyen()
    bang = bc.doc_bang(c["bang_trang"])
    hang = _doc_hang(c)
    kq = {"trang": len(bang), "doi": 0, "tai": 0, "mat": 0, "bo_sung": 0, "loi_noi_dung": 0, "bi_chan": None}
    cho_tai = []  # (trang, revid)
    try:
        for i in range(0, len(bang), 50):
            lo = bang[i:i + 50]
            j = may.get({"action": "query", "prop": "revisions", "rvprop": "ids|timestamp", "pageids": "|".join(t[1] for t in lo)})
            for p in j.get("query", {}).get("pages", []):
                t = next((x for x in lo if x[1] == str(p.get("pageid", p.get("title")))), None)
                if t is None or p.get("missing") or "revisions" not in p:
                    kq["mat"] += 1
                    if ghi and t:
                        ghi_so(c["so"], {"gio": gio(), "pageid": t[1], "viec": "mat"})
                    continue
                moi = int(p["revisions"][0]["revid"])
                cu, ly = bc.tot_nhat(c["thu_muc_ra"], t[1])
                co_cu = int(cu["revid"]) if cu else 0
                if moi > co_cu:
                    kq["doi"] += 1
                    cho_tai.append((t, moi))
                elif cu is None and t[1] in hang:
                    kq["bo_sung"] += 1
                    cho_tai.append((t, moi))
        for t, moi in cho_tai[:so]:
            d = tai_noi_dung(may, c, t, moi)
            if d is None:
                kq["loi_noi_dung"] += 1
                continue
            kq["tai"] += 1
            if ghi:
                dich = ghi_moi(c["thu_muc_ra"], t[1], d["revid"], d)
                ghi_so(c["so"], {"gio": gio(), "pageid": t[1], "revid": d["revid"], "viec": "cap-nhat", "tep": os.path.basename(dich), "sha256": d["sha256"]})
    except Chan as e:
        kq["bi_chan"] = str(e)
    kq["con_cho"] = max(0, len(cho_tai) - so)
    return kq


def lui(c, ghi, so, may, tieu_de, tu, den):
    kq = {"tieu_de": tieu_de, "tim_thay": 0, "tai": 0, "da_co": 0, "bi_chan": None}
    bc = _bo_chuyen()
    try:
        q = {"action": "query", "prop": "revisions", "rvprop": "ids|timestamp", "titles": tieu_de, "rvlimit": str(so), "rvdir": "older"}
        if den:
            q["rvstart"] = den + "T23:59:59Z"
        if tu:
            q["rvend"] = tu + "T00:00:00Z"
        j = may.get(q)
        ps = j.get("query", {}).get("pages", [])
        if not ps or ps[0].get("missing") or "revisions" not in ps[0]:
            kq["ghi_chu"] = "khong_co_ban_sua"
            return kq
        p = ps[0]
        pid = str(p["pageid"])
        co = set()
        for f in bc.tep_cua(c["thu_muc_ra"], pid):
            jj, _ = bc._doc_tep(f)
            if jj:
                co.add(int(jj["revid"]))
        kq["tim_thay"] = len(p["revisions"])
        for r in p["revisions"][:so]:
            rid = int(r["revid"])
            if rid in co:
                kq["da_co"] += 1
                continue
            d = tai_noi_dung(may, c, (p.get("title", tieu_de), pid), rid)
            if d is None:
                continue
            kq["tai"] += 1
            if ghi:
                dich = ghi_moi(c["thu_muc_ra"], pid, rid, d)
                ghi_so(c["so"], {"gio": gio(), "pageid": pid, "revid": rid, "viec": "lui", "tep": os.path.basename(dich), "sha256": d["sha256"]})
    except Chan as e:
        kq["bi_chan"] = str(e)
    return kq


def ra_soat(c, ghi, seed):
    rs = _nap("ra_soat_bo_sung", os.path.join(HERE, "ra_soat_bo_sung.py"))
    cfg = {"nguon": c["kho"], "bo_chuyen": os.path.join(HERE, "bo_chuyen_wikipedia.py"), "ty_le_mau": c["ty_le_mau"],
           "ngay_gan": c["ngay_gan"], "hang_bo_sung": c["hang_bo_sung"], "so_ra_soat": c["so_ra_soat"],
           "bang_trang": c["bang_trang"], "thu_muc_ra": c["thu_muc_ra"]}
    ket, _ = rs.chay(cfg, seed, ghi)
    return ket


def chay_nguon(c, a, lenh):
    for g in c["dung_flag"]:
        if os.path.lexists(g):
            return {"kho": c["kho"], "bo_qua": "co_dung_nguon", "co": g}, 0
    if lenh == "ra-soat":
        return {"kho": c["kho"], "ra_soat": ra_soat(c, a.ghi, a.seed)}, 0
    may = May(c)
    if lenh == "cap-nhat":
        r = cap_nhat(c, a.ghi, a.so, may)
    else:
        if a.tieu_de:
            yc = [(a.tieu_de, a.tu, a.den)]
        else:
            yc = []
            if c.get("yeu_cau_lui") and os.path.isfile(c["yeu_cau_lui"]):
                for d in open(c["yeu_cau_lui"], encoding="utf-8").read().splitlines():
                    if d and not d.startswith("#"):
                        f = (d.split("\t") + ["", ""])[:3]
                        yc.append((f[0], f[1] or None, f[2] or None))
        rs = [lui(c, a.ghi, a.so, may, t, tu, den) for t, tu, den in yc]
        r = {"yeu_cau": len(rs), "ket_qua": rs, "bi_chan": next((x["bi_chan"] for x in rs if x["bi_chan"]), None)}
    r.update({"kho": c["kho"], "ghi": bool(a.ghi), "so_yeu_cau": may.so_yc})
    return r, (5 if r.get("bi_chan") else 0)


def phan_tich(argv):
    ap = argparse.ArgumentParser(description="WIKIPEDIA: cap-nhat | lui | ra-soat (dry-run mac dinh)")
    sp = ap.add_subparsers(dest="lenh", required=True)
    for ten in ("cap-nhat", "lui", "ra-soat"):
        p = sp.add_parser(ten)
        p.add_argument("--cau-hinh-dir", required=True)
        p.add_argument("--kho")
        p.add_argument("--ghi", action="store_true")
        p.add_argument("--so", "--limit", dest="so", type=int, default=20 if ten != "lui" else 5)
        if ten == "lui":
            p.add_argument("--tieu-de", help="thiếu thì đọc yeu_cau_lui (TSV tieu_de[<TAB>tu[<TAB>den]]) trong khối wikipedia")
            p.add_argument("--tu")
            p.add_argument("--den")
        else:
            p.set_defaults(tieu_de=None, tu=None, den=None)
        if ten == "ra-soat":
            p.add_argument("--seed", type=int)
        else:
            p.set_defaults(seed=None)
    a = ap.parse_args(argv)
    if not 1 <= a.so <= 500:
        ap.error("--so phai trong 1..500")
    for k in ("tu", "den"):
        v = getattr(a, k)
        if v:
            try:
                datetime.date.fromisoformat(v)
            except ValueError:
                ap.error("--%s phai la YYYY-MM-DD" % k)
    return a


def main(argv=None):
    a = phan_tich(argv)
    co = co_dung_chung()
    if co:
        print(json.dumps({"rc": 3, "loi": "co dung", "co": co}, ensure_ascii=False))
        return 3
    try:
        cs, hong = nap_cau_hinh(os.path.expanduser(a.cau_hinh_dir), a.kho)
    except LoiCauHinh as e:
        print(json.dumps({"rc": 4, "loi": str(e)}, ensure_ascii=False))
        return 4
    rc, ds = 0, []
    for c in cs:  # mỗi nguồn cô lập
        try:
            r, r_rc = chay_nguon(c, a, a.lenh)
        except (LoiCauHinh, ValueError, OSError) as e:
            r, r_rc = {"kho": c["kho"], "loi": type(e).__name__ + ": " + str(e)[:150]}, 1
        except Exception as e:  # noqa: BLE001 - nguồn này lỗi, nguồn khác vẫn chạy
            r, r_rc = {"kho": c["kho"], "loi": "ngoai_le:" + type(e).__name__}, 1
        ds.append(r)
        rc = max(rc, r_rc)
    if hong:
        rc = max(rc, 4)
    print(json.dumps({"rc": rc, "lenh": a.lenh, "gio": gio(), "nguon": ds, "cau_hinh_hong": hong}, ensure_ascii=False)[:1990])
    return rc


if __name__ == "__main__":
    sys.exit(main())
