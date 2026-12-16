"""
Ambil harga logam global (Yahoo Finance) + kurs USD/IDR, ubah ke rupiah,
simpan ke data.json. Dijalankan otomatis oleh GitHub Actions.
Hanya pakai library bawaan Python (tidak perlu pip install).
"""
import html as htmllib
import json
import os
import re
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data.json")

LB_PER_KG = 2.2046226218
OZ_PER_GRAM = 1 / 31.1034768
SHORT_TON_KG = 907.18474

# factor: kalikan harga USD (satuan bursa) dengan ini -> USD per satuan lokal
ITEMS = [
    {"id": "tembaga", "nama": "Tembaga", "symbol": "HG=F", "bursa": "COMEX",
     "unit_usd": "USD/lb", "satuan": "kg", "factor": LB_PER_KG},
    # Besi scrap: HMS 80/20 Ferrous Scrap, CFR Turki (patokan dunia besi tua), USD/metrik ton
    {"id": "besi", "nama": "Besi Scrap (HMS)", "symbol": "FSF=F", "bursa": "COMEX",
     "unit_usd": "USD/ton", "satuan": "kg", "factor": 1 / 1000},
    {"id": "emas", "nama": "Emas", "symbol": "GC=F", "bursa": "COMEX",
     "unit_usd": "USD/oz", "satuan": "gram", "factor": OZ_PER_GRAM},
    {"id": "perak", "nama": "Perak", "symbol": "SI=F", "bursa": "COMEX",
     "unit_usd": "USD/oz", "satuan": "gram", "factor": OZ_PER_GRAM},
]
KURS_SYMBOL = "IDR=X"
WIB = timezone(timedelta(hours=7))

# Harga resmi LME (Settlement Cash, USD/ton) dari halaman publik Westmetall.
# Tidak perlu API key. LME terbit sekali sehari (hari kerja London).
LME_URL = "https://www.westmetall.com/en/markdaten.php"
LME_ITEMS = [
    # Timah tidak ada di MetalCharts gratis, jadi pakai harga resmi LME harian
    {"id": "timah", "nama": "Timah", "label": "Tin"},
]
JAM_UPDATE_WIB = {8, 12, 16}  # MetalCharts & LME diambil jam 08, 12, 16 WIB
LME_HOURS_WIB = JAM_UPDATE_WIB

# MetalCharts: harga live, 1 request = semua logam. Key dari GitHub Secret METALCHARTS_KEY.
MC_BASE = "https://api.metalcharts.org"
MC_ITEMS = [
    # min/max = batas wajar USD per kg, untuk menolak angka aneh (salah satuan dll)
    {"id": "aluminium", "nama": "Aluminium", "sym": "ALI", "min": 0.8, "max": 8},
    {"id": "timbal", "nama": "Timbal (aki)", "sym": "PB", "min": 0.8, "max": 6},
    {"id": "seng", "nama": "Seng", "sym": "ZN", "min": 1, "max": 8},
    {"id": "nikel", "nama": "Nikel", "sym": "NI", "min": 5, "max": 60},
]
KG_PER_UNIT = {
    "kg": 1, "g": 0.001, "gram": 0.001, "lb": 0.45359237, "lbs": 0.45359237, "pound": 0.45359237,
    "mt": 1000, "t": 1000, "ton": 1000, "tonne": 1000, "metric ton": 1000,
    "toz": 0.0311034768, "oz": 0.0311034768, "troy ounce": 0.0311034768,
}


MC_QUOTA = {}  # diisi dari header respons MetalCharts terakhir


def _catat_kuota(headers):
    h = {k.lower(): v for k, v in headers.items()}
    def num(*names):
        for n in names:
            if n in h:
                try:
                    return int(float(h[n]))
                except ValueError:
                    pass
        return None
    sisa = num("x-ratelimit-month-remaining")
    if sisa is not None:
        MC_QUOTA.update({
            "sisa": sisa,
            "batas": num("x-ratelimit-month-limit", "x-ratelimit-limit-month") or 200,
            "dicek": datetime.now(WIB).isoformat(timespec="minutes"),
        })


def mc_get(path):
    key = os.environ.get("METALCHARTS_KEY", "").strip()
    if not key:
        raise RuntimeError("METALCHARTS_KEY belum diisi di GitHub Secrets")
    req = urllib.request.Request(MC_BASE + path, headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json",
        "User-Agent": "harga-rongsok/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            _catat_kuota(r.headers)
            return json.load(r)
    except urllib.error.HTTPError as e:
        _catat_kuota(e.headers or {})
        body = e.read()[:300].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code} dari MetalCharts: {body}") from None


def usd_per_kg(quote, it):
    unit = str(quote.get("unit") or "").strip().lower()
    unit = unit.replace("usd/", "").replace("per ", "").strip()
    if unit not in KG_PER_UNIT:
        raise ValueError(f"{it['sym']}: satuan '{quote.get('unit')}' tidak dikenal")
    if str(quote.get("currency") or "USD").upper() != "USD":
        raise ValueError(f"{it['sym']}: mata uang {quote.get('currency')} bukan USD")
    v = float(quote["price"]) / KG_PER_UNIT[unit]
    if not (it["min"] <= v <= it["max"]):
        raise ValueError(f"{it['sym']}: {v:.3f} USD/kg di luar batas wajar, tidak dipakai")
    return v, unit


def find_bars(obj):
    """Cari list bar harian (punya waktu + close) di respons history, bentuk apa pun."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        keys = set(obj[0])
        if keys & {"close", "c", "price", "value"} and keys & {"date", "time", "t", "timestamp", "datetime"}:
            return obj
    if isinstance(obj, dict):
        for v in obj.values():
            r = find_bars(v)
            if r:
                return r
    return None


def bar_date_close(b):
    t = next(b[k] for k in ("date", "time", "t", "timestamp", "datetime") if k in b)
    c = next(b[k] for k in ("close", "c", "price", "value") if k in b)
    if isinstance(t, (int, float)):
        t = t / 1000 if t > 1e11 else t
        d = datetime.fromtimestamp(t, tz=WIB).strftime("%Y-%m-%d")
    else:
        d = str(t)[:10]
    return d, float(c)
BULAN = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def html_to_text(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)</t[dh]>", " | ", html)
    html = re.sub(r"(?i)</tr>", "\n", html)
    text = re.sub(r"<[^>]+>", " ", html)
    text = htmllib.unescape(text).replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", text)


def parse_lme(html):
    """Return (tanggal 'YYYY-MM-DD', {label: usd_per_ton}) dari halaman Westmetall."""
    text = html_to_text(html)
    m = re.search(r"Official LME-Prices in US Dollar\s*\|?\s*(\d{1,2})\.\s*([A-Za-z]+)\s+(\d{4})", text)
    if not m:
        raise ValueError("tanggal LME tidak ketemu (format halaman berubah?)")
    d = datetime(int(m.group(3)), BULAN[m.group(2).lower()], int(m.group(1))).strftime("%Y-%m-%d")
    rest = text[m.end():]
    prices = {}
    for it in LME_ITEMS:
        # ambil kemunculan pertama = tabel harga (tabel stok tidak punya desimal)
        pm = re.search(rf"(?<![A-Za-z]){it['label']}\s*\|\s*([\d,]+\.\d+)", rest)
        if pm:
            prices[it["label"]] = float(pm.group(1).replace(",", ""))
    if not prices:
        raise ValueError("harga LME tidak ketemu (format halaman berubah?)")
    return d, prices


def fetch_lme():
    req = urllib.request.Request(LME_URL, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", errors="replace")
    return parse_lme(html)


def fetch_chart(symbol, rng="1y"):
    """Ambil data harian dari Yahoo. Return (list[(tanggal, close)], meta)."""
    q = urllib.parse.quote(symbol)
    last_err = None
    for host in ("query1", "query2"):
        for attempt in range(3):
            url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{q}?range={rng}&interval=1d"
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                "Accept": "application/json",
            })
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    j = json.load(r)
                res = j["chart"]["result"][0]
                meta = res["meta"]
                off = meta.get("gmtoffset", 0)
                closes = res["indicators"]["quote"][0]["close"]
                by_date = {}
                for t, c in zip(res.get("timestamp", []), closes):
                    if c is None:
                        continue
                    d = datetime.fromtimestamp(t + off, tz=timezone.utc).strftime("%Y-%m-%d")
                    by_date[d] = float(c)
                # harga terkini (lebih baru dari bar harian kadang)
                rmp = meta.get("regularMarketPrice")
                rmt = meta.get("regularMarketTime")
                if rmp and rmt:
                    d = datetime.fromtimestamp(rmt + off, tz=timezone.utc).strftime("%Y-%m-%d")
                    by_date[d] = float(rmp)
                series = sorted(by_date.items())
                if not series:
                    raise ValueError("data kosong")
                return series, meta
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(2 + attempt * 3)
    raise RuntimeError(f"Gagal ambil {symbol}: {last_err}")


def kurs_on(kurs_series, date):
    """Kurs di tanggal itu, atau tanggal terakhir sebelumnya."""
    val = None
    for d, v in kurs_series:
        if d <= date:
            val = v
        else:
            break
    return val if val is not None else kurs_series[0][1]


def load_old():
    try:
        with open(OUT, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def main():
    old = load_old()
    old_items = {i["id"]: i for i in (old or {}).get("items", [])}
    errors = []

    try:
        kurs_series, kurs_meta = fetch_chart(KURS_SYMBOL)
        kurs_series = [(d, round(v, 2)) for d, v in kurs_series]
    except Exception as e:  # noqa: BLE001
        if not old:
            raise
        errors.append(str(e))
        kurs_series = [tuple(x) for x in old["kurs"]["series"]]
        kurs_meta = {}

    items_out = []
    for it in ITEMS:
        try:
            series, meta = fetch_chart(it["symbol"])
            rows = []
            for d, usd in series:
                k = kurs_on(kurs_series, d)
                idr = usd * it["factor"] * k
                rows.append([d, round(usd, 4), round(idr, 2 if idr < 1000 else 0)])
            last_trade = meta.get("regularMarketTime")
            items_out.append({
                **{k: it[k] for k in ("id", "nama", "symbol", "bursa", "unit_usd", "satuan")},
                "last_trade": datetime.fromtimestamp(last_trade, tz=WIB).isoformat() if last_trade else None,
                "series": rows,
            })
        except Exception as e:  # noqa: BLE001
            errors.append(str(e))
            if it["id"] in old_items:  # pakai data lama kalau gagal
                items_out.append(old_items[it["id"]])

    now = datetime.now(WIB)
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

    # ---- MetalCharts (live), jam 08/12/16 WIB atau saat dijalankan manual ----
    old_mc = {i["id"]: i for i in (old or {}).get("items", []) if i.get("sumber") == "MetalCharts"}
    # Senin-Jumat saja (bursa tutup akhir pekan), hemat kuota: ±66 request/bulan
    want_mc = (now.hour in JAM_UPDATE_WIB and now.weekday() < 5) or manual
    quotes = {}
    if want_mc:
        try:
            res = mc_get("/v1/prices")
            quotes = res.get("data") or {}
            print("MetalCharts:", {k: (v.get("price"), v.get("unit"), v.get("exchange"))
                                   for k, v in quotes.items() if k in {i["sym"] for i in MC_ITEMS}})
            # Daftar semua simbol yang tersedia (buat cek ada harga besi scrap atau tidak)
            print("MetalCharts semua simbol:")
            for k, v in sorted(quotes.items()):
                if isinstance(v, dict):
                    print(f"  {k}: {v.get('name', '')} | {v.get('price')} {v.get('currency', '')}/{v.get('unit', '')} | {v.get('exchange', '')}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"MetalCharts: {e}")
    today = now.strftime("%Y-%m-%d")
    k_today = kurs_series[-1][1]
    for it in MC_ITEMS:
        prev = old_mc.get(it["id"])
        rows = list((prev or {}).get("series", []))
        meta = {k: (prev or {}).get(k) for k in ("bursa", "symbol", "last_trade")}
        q = quotes.get(it["sym"])
        if q:
            try:
                v, unit = usd_per_kg(q, it)
                rows = [r for r in rows if r[0] != today]
                rows.append([today, round(v * 1000, 2), round(v * k_today)])
                meta = {"bursa": q.get("exchange") or "MetalCharts", "symbol": it["sym"],
                        "last_trade": now.isoformat(timespec="minutes")}
                # Isi riwayat 30 hari sekali saja (biar grafik & % langsung ada)
                if len(rows) < 5:
                    try:
                        h = mc_get(f"/v1/history/{it['sym']}?range=1M&interval=1d")
                        for b in find_bars(h) or []:
                            d, c = bar_date_close(b)
                            vk = c / KG_PER_UNIT[unit]
                            if d < today and it["min"] <= vk <= it["max"] and not any(r[0] == d for r in rows):
                                rows.append([d, round(vk * 1000, 2), round(vk * kurs_on(kurs_series, d))])
                    except Exception as e:  # noqa: BLE001
                        errors.append(f"MetalCharts riwayat {it['sym']}: {e}")
                rows.sort(key=lambda r: r[0])
                rows = rows[-800:]
            except Exception as e:  # noqa: BLE001
                errors.append(f"MetalCharts: {e}")
        if rows:
            items_out.append({
                "id": it["id"], "nama": it["nama"], "sumber": "MetalCharts",
                "bursa": meta["bursa"] or "MetalCharts", "symbol": meta["symbol"] or it["sym"],
                "unit_usd": "USD/ton", "satuan": "kg", "jadwal": "update 08·12·16 WIB",
                "last_trade": meta["last_trade"], "series": rows,
            })

    # ---- LME (Westmetall) untuk timah ----
    has_lme = any(i.get("bursa") == "LME" for i in (old or {}).get("items", []))
    want_lme = now.hour in LME_HOURS_WIB or not has_lme or manual
    lme_date, lme_prices = None, {}
    if want_lme:
        try:
            lme_date, lme_prices = fetch_lme()
        except Exception as e:  # noqa: BLE001
            errors.append(f"LME: {e}")
    for it in LME_ITEMS:
        prev = old_items.get(it["id"])
        rows = [r for r in (prev or {}).get("series", [])] if prev and prev.get("bursa") == "LME" else []
        usd = lme_prices.get(it["label"])
        if usd is not None:
            k = kurs_on(kurs_series, lme_date)
            rows = [r for r in rows if r[0] != lme_date]
            rows.append([lme_date, round(usd, 2), round(usd / 1000 * k)])
            rows.sort(key=lambda r: r[0])
            rows = rows[-800:]
        if rows:
            items_out.append({
                "id": it["id"], "nama": it["nama"], "symbol": "Cash Settlement", "bursa": "LME",
                "unit_usd": "USD/ton", "satuan": "kg", "harian": True,
                "last_trade": None, "series": rows,
            })

    urutan = ["tembaga", "aluminium", "besi", "timah", "timbal", "seng", "nikel", "emas", "perak"]
    items_out.sort(key=lambda i: urutan.index(i["id"]) if i["id"] in urutan else 99)

    data = {
        "updated": datetime.now(WIB).isoformat(timespec="minutes"),
        "lme_source": "Westmetall (harga resmi LME)",
        # sisa kuota: pakai angka terbaru, kalau tidak ada request baru pakai yang lama
        "kuota_metalcharts": dict(MC_QUOTA) or (old or {}).get("kuota_metalcharts"),
        "kurs": {"symbol": KURS_SYMBOL, "series": [list(x) for x in kurs_series]},
        "items": items_out,
        "errors": errors,
    }

    # Tulis hanya kalau angkanya berubah (biar tidak commit tiap jam saat bursa tutup)
    def strip(x):
        return {k: v for k, v in (x or {}).items() if k != "updated"}

    if old and strip(old) == strip(data):
        print("Tidak ada perubahan harga.")
        return
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"data.json diperbarui ({len(items_out)} item). Error: {errors or '-'}")


if __name__ == "__main__":
    main()
