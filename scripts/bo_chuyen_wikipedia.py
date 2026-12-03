"""Bộ chuyển Wikipedia cho ra_soat_bo_sung.py (đúng 2 hàm, chỉ đọc cục bộ, không mạng).
Khóa cấu hình: bang_trang (TSV tieu_de<TAB>pageid[<TAB>ngay]), thu_muc_ra (chứa <pageid>-<revid>[-n].json).
Tương thích Python 3.9+."""
import glob
import hashlib
import json
import os


def _doc_tep(p):
    try:
        with open(p, encoding="utf-8") as f:
            j = json.load(f)
        if not isinstance(j, dict):
            return None, "khong_phai_doi_tuong"
        w = j.get("wikitext")
        if not isinstance(w, str) or not w.strip():
            return None, "wikitext_rong"
        if hashlib.sha256(w.encode("utf-8")).hexdigest() != j.get("sha256"):
            return None, "sai_sha"
        return j, "ok"
    except (OSError, ValueError):
        return None, "tep_hong"


def tep_cua(thu_muc, pageid):
    return sorted(glob.glob(os.path.join(thu_muc, str(pageid) + "-*.json")))


def tot_nhat(thu_muc, pageid):
    """(json hợp lệ có revid lớn nhất | None, lý do)"""
    ds = tep_cua(thu_muc, pageid)
    if not ds:
        return None, "thieu_tep"
    tot, ly = None, "tep_hong"
    for p in ds:
        j, l = _doc_tep(p)
        if j is None:
            ly = l
        elif tot is None or int(j.get("revid", 0)) > int(tot.get("revid", 0)):
            tot = j
    return tot, ("ok" if tot else ly)


def doc_bang(duong):
    ds = []
    with open(duong, encoding="utf-8") as f:
        for d in f:
            d = d.rstrip("\n")
            if not d or d.startswith("#"):
                continue
            c = d.split("\t")
            if len(c) >= 2 and c[1].strip().isdigit():
                ds.append((c[0], c[1].strip(), c[2].strip() if len(c) > 2 else ""))
    return ds


def liet_ke(cfg):
    out = []
    for _t, pid, ngay in doc_bang(cfg["bang_trang"]):
        if not ngay:
            j, _ = tot_nhat(cfg["thu_muc_ra"], pid)
            ngay = str((j or {}).get("tai_luc", ""))[:10] or "1970-01-01"
        out.append({"id": pid, "ngay": ngay})
    return out


def kiem_mot(cfg, id_):
    j, ly = tot_nhat(cfg["thu_muc_ra"], id_)
    return (j is not None), ly
