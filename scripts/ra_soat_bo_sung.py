#!/usr/bin/env python3
"""ra_soat_bo_sung.py - rà soát bổ sung (vòng 2): lấy mẫu ngẫu nhiên có hạt giống, đối chiếu
đối tượng đã có với nguồn, ghi danh sách thiếu/hỏng vào hàng tải bổ sung.

Dùng:  python3 -I ra_soat_bo_sung.py --cau-hinh cfg.json [--seed N] [--sqlite DB] [--goc DIR] [--ghi]
Mặc định dry-run (không ghi hàng, không ghi sổ). --ghi mới ghi (chỉ thêm cuối).
Đường DB (sqlite) và thư mục gốc (goc) là THAM SỐ: lấy từ cấu hình hoặc cờ --sqlite/--goc
(cờ đè cấu hình). Giá trị còn chỗ thay dạng <...> bị từ chối (mã thoát 2).

Cấu hình nguồn (JSON):
  nguon            tên nguồn
  bo_chuyen        đường tuyệt đối tới tệp .py bộ chuyển (đúng 2 hàm):
                     liet_ke(cfg) -> [{"id": str, "ngay": "YYYY-MM-DD"}, ...]
                     kiem_mot(cfg, id) -> (ok: bool, ly_do: str)
  sqlite, goc      đường CSDL và thư mục gốc kho (bộ chuyển đọc; tham số)
  ty_le_mau        mặc định 0.02  (2% toàn kho)
  ngay_gan         mặc định 30    (100% đối tượng trong N ngày gần nhất)
  hang_bo_sung     đường tệp TSV hàng tải bổ sung của nguồn
  so_ra_soat       đường tệp JSONL sổ ghi hạt giống (chỉ ghi thêm)
  (các khóa khác: bộ chuyển tự đọc)
Ước lượng tỷ lệ thiếu: chỉ trên phần mẫu ngẫu nhiên 2% (phần 30 ngày lấy 100%
nên thiên lệch, tách riêng), khoảng tin cậy Wilson 95%.
Tương thích Python 3.9+.
"""
import argparse
import datetime
import importlib.util
import json
import math
import os
import random
import re
import sys

Z95 = 1.959964
KHOA_DUONG = ("bo_chuyen", "sqlite", "goc", "thu_muc_tep", "hang_bo_sung", "so_ra_soat")
_CHO_THAY = re.compile(r"<[^<>]*>")


def wilson(k, n, z=Z95):
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def kiem_tham_so(cfg):
    """Từ chối cấu hình còn chỗ thay <...> ở các khóa đường."""
    for k in KHOA_DUONG:
        v = cfg.get(k)
        if isinstance(v, str) and _CHO_THAY.search(v):
            raise ValueError("cau_hinh con cho thay <...> o khoa " + k)


def nap_bo_chuyen(duong):
    if not isinstance(duong, str) or not os.path.isabs(duong) or not os.path.isfile(duong):
        raise ValueError("bo_chuyen phai la duong tuyet doi toi tep co that")
    spec = importlib.util.spec_from_file_location("bo_chuyen_nguon", duong)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for ten in ("liet_ke", "kiem_mot"):
        if not callable(getattr(mod, ten, None)):
            raise ValueError("bo_chuyen thieu ham " + ten)
    return mod


def chon_mau(ds, ty_le, ngay_gan, seed, hom_nay):
    moc = (hom_nay - datetime.timedelta(days=ngay_gan)).isoformat()
    gan = [o for o in ds if str(o.get("ngay", ""))[:10] >= moc]
    cu = [o for o in ds if str(o.get("ngay", ""))[:10] < moc]
    rng = random.Random(seed)
    cu_sx = sorted(cu, key=lambda o: str(o["id"]))  # xác định theo seed
    n_mau = min(len(cu_sx), int(math.ceil(ty_le * len(ds)))) if cu_sx else 0
    mau = rng.sample(cu_sx, n_mau) if n_mau else []
    return gan, mau, len(cu_sx)


def doc_hang(duong):
    co = set()
    if duong and os.path.isfile(duong):
        with open(duong, encoding="utf-8") as f:
            for dong in f:
                dong = dong.rstrip("\n")
                if dong and not dong.startswith("#"):
                    co.add(dong.split("\t")[0])
    return co


def ghi_them(duong, dong_moi, dau=None):
    """Chỉ thêm cuối; tạo mới nếu chưa có (kèm dòng đầu)."""
    os.makedirs(os.path.dirname(duong) or ".", exist_ok=True)
    moi = not os.path.isfile(duong)
    with open(duong, "a", encoding="utf-8") as f:
        if moi and dau:
            f.write(dau + "\n")
        for d in dong_moi:
            f.write(d + "\n")


def chay(cfg, seed=None, ghi=False, hom_nay=None):
    hom_nay = hom_nay or datetime.date.today()
    kiem_tham_so(cfg)
    ty_le = float(cfg.get("ty_le_mau", 0.02))
    ngay_gan = int(cfg.get("ngay_gan", 30))
    if not 0 < ty_le <= 1:
        raise ValueError("ty_le_mau phai trong (0,1]")
    bc = nap_bo_chuyen(cfg.get("bo_chuyen"))
    ds = bc.liet_ke(cfg)
    if seed is None:
        seed = random.SystemRandom().randrange(1, 2 ** 31)
    gan, mau, n_cu = chon_mau(ds, ty_le, ngay_gan, seed, hom_nay)
    loi = []  # (id, ly do, nhom)
    for nhom, lst in (("gan", gan), ("mau", mau)):
        for o in lst:
            try:
                ok, ly = bc.kiem_mot(cfg, o["id"])
            except Exception as e:  # lỗi bộ chuyển = hỏng đối tượng, không bỏ qua
                ok, ly = False, "ngoai_le:" + type(e).__name__
            if not ok:
                loi.append((str(o["id"]), str(ly).replace("\t", " ").replace("\n", " "), nhom))
    k_mau = sum(1 for x in loi if x[2] == "mau")
    gio = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    da_co = doc_hang(cfg.get("hang_bo_sung"))
    moi = [x for x in loi if x[0] not in da_co]
    ket = {
        "nguon": cfg.get("nguon"), "gio": gio, "seed": seed, "tong": len(ds),
        "gan_ngay": len(gan), "mau_ngau_nhien": len(mau), "thieu_hong_gan": len(loi) - k_mau,
        "thieu_hong_mau": k_mau,
        "ty_le_thieu_uoc_luong": round(k_mau / len(mau), 4) if mau else None,
        "kt95_wilson": wilson(k_mau, len(mau)),
        "them_vao_hang": len(moi), "ghi": bool(ghi),
        "danh_sach_thieu_dau": ["%s:%s" % (i, ly) for i, ly, _ in sorted(loi)[:10]],
    }
    if ghi:
        if cfg.get("hang_bo_sung"):
            ghi_them(cfg["hang_bo_sung"], ["\t".join([i, ly, nh, str(seed), gio]) for i, ly, nh in moi],
                     "# id\tly_do\tnhom\tseed\tgio")
        if cfg.get("so_ra_soat"):
            ghi_them(cfg["so_ra_soat"], [json.dumps(ket, ensure_ascii=False, sort_keys=True)])
    return ket, loi


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ra soat bo sung (dry-run mac dinh)")
    ap.add_argument("--cau-hinh", required=True)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--sqlite", help="duong CSDL sqlite (de cau hinh)")
    ap.add_argument("--goc", help="thu muc goc kho (de cau hinh)")
    ap.add_argument("--ghi", action="store_true", help="ghi hang bo sung va so seed")
    a = ap.parse_args(argv)
    try:
        with open(a.cau_hinh, encoding="utf-8") as f:
            cfg = json.load(f)
        if a.sqlite:
            cfg["sqlite"] = a.sqlite
        if a.goc:
            cfg["goc"] = a.goc
        ket, _ = chay(cfg, a.seed, a.ghi)
    except Exception as e:
        print(json.dumps({"loi": type(e).__name__ + ": " + str(e)[:300]}, ensure_ascii=False))
        return 2
    s = json.dumps(ket, ensure_ascii=False)
    if len(s) > 1990:
        ket["danh_sach_thieu_dau"] = ket["danh_sach_thieu_dau"][:3]
        s = json.dumps(ket, ensure_ascii=False)[:1990]
    print(s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
