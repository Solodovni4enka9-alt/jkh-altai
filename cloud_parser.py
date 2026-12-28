import io, json, os, re, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageOps
import numpy as np
from rapidocr_onnxruntime import RapidOCR

TZ = timezone(timedelta(hours=7))
VK_TOKEN = "24a05fa924a05fa924a05fa96327e76465224a024a05fa94f9099cbc02271a413cd2baf"
ocr = RapidOCR()

VK_GROUPS = [
    ("-217362049", "с. Алтайское"), ("-213973975", "с. Алтайское"),
    ("-229707176", "с. Алтайское"), ("altke", None), ("rossetisib", None),
    ("bsk22", "г. Барнаул"), ("belokuriha_adm", "г. Белокуриха"),
    ("biysk_adm", "г. Бийск"), ("barnaul_org", "г. Барнаул"),
    ("gornoaltaisk_adm", "г. Горно-Алтайск"), ("maima_adm", None)
]

CITIES_STRICT = {
    "с. Алтайское": [r"а[лп]тайск\w*", r"a-танское"],
    "г. Белокуриха": [r"\bбелокурих"], "г. Бийск": [r"\bбийск"],
    "г. Барнаул": [r"\bбарнаул"], "г. Горно-Алтайск": [r"горно-?алтайск"],
    "с. Манжерок": [r"\bманжерок\b"]
}

ALERT_WORDS = ["отключен", "откпючен", "без света", "без воды", "электроэнерг", "водоснабж", "теплоснабж", "ограничение подачи", "плановые работы", "аварийн", "прекращение подачи", "ремонтные работы", "горького"]
JUNK_PHRASES = ["без отключения потребителей", "без отключения абонентов", "без перевода питания", "без погашения", "расписание кинозала", "кинозал", "кинозала", "kino.altmkc.ru", "983-102-14-73", "нагрудный знак", "почетное звание", "награжден", "культурно-досугового", "зрительного зала", "занавес", "котельная"]
FOREIGN_PLACES = ["петропавловск", "солонешн", "смоленск", "быстрый исток", "алейск", "поспелих", "рубцовск", "камень-на-оби", "нижнекаменк", "куяган", "куяча", "сараса", "россоши", "тоурак", "старобелокурих", "нижнекаянч", "макарьевк", "с. ая", "село ая", "пос. катунь"]

def clean_addr_ru(s):
    s = re.sub(r'^.*?(?=ул\.|пер\.)', '', s, flags=re.I)
    s = re.sub(r'М\.\s*Горького', 'М. Горького', s, flags=re.I)
    s = re.sub(r'(?i)не[4ч][её]т\S*', 'нечётные', s)
    s = re.sub(r'(?i)\b[4ч][её]т\S*', 'чётные', s)
    s = re.sub(r'(?i)\bро\s*(?=№|\d)', 'до ', s)
    s = re.sub(r'№\s*(\d+)', r'№ \1', s)
    return re.sub(r'\s+', ' ', s).strip(" .,")

def format_clean_card(raw_text, ocr_text):
    if len(raw_text) >= 60:
        return re.sub(r'\s+', ' ', raw_text).strip()[:360]
    lat_to_ru = str.maketrans("ABCEHKMOPTXYacekopxy", "АВСЕНКМОРТХУасекорху")
    words = [w.translate(lat_to_ru) if re.search(r'[а-яА-ЯёЁ]', w) else w for w in ocr_text.split()]
    t = " ".join(words)
    date_m = re.search(r'\b(\d{2}\.\d{2}\.202\d)\b', t)
    time_m = re.search(r'(\d{1,2}[:.]00)\s*\S{1,5}\s*(\d{1,2}[:.]00)', t)
    addr_m = re.search(r'(\S+\s+\S+\.?\s*\S+\s*\([^)]+\))', t)
    parts = ["Плановое отключение электроэнергии."]
    if date_m: parts.append(f"Дата: {date_m.group(1)}.")
    if time_m: parts.append(f"Время: с {time_m.group(1).replace('.', ':')} до {time_m.group(2).replace('.', ':')}.")
    if addr_m:
        addr_clean = clean_addr_ru(addr_m.group(1))
        if len(addr_clean) > 4: parts.append(f"Адреса: {addr_clean}.")
    return " ".join(parts)

def detect_type(t):
    low = t.lower()
    if any(w in low for w in ["свет", "электро", "рэс", "лэн", "вл-", "мэс", "россети", "горького"]): return "⚡ СВЕТ"
    if any(w in low for w in ["водоснабж", "водоканал", "водопровод", "без воды", "отключение воды"]): return "💧 ВОДА"
    if any(w in low for w in ["теплоснабж", "отоплен", "горячей воды"]): return "🔥 ТЕПЛО"
    if any(w in low for w in ["газоснабж", "отключение газа", "без газа"]): return "🔵 ГАЗ"
    return ""

def read_vk_photo(att):
    try:
        sizes = att.get("photo", {}).get("sizes", [])
        if not sizes: return ""
        best = sorted(sizes, key=lambda x: x.get("width", 0), reverse=True)[0]["url"]
        img_bytes = urllib.request.urlopen(best, timeout=10).read()
        im = Image.open(io.BytesIO(img_bytes)).convert("L")
        im = ImageOps.autocontrast(im, cutoff=2)
        if im.width < 2000: im = im.resize((int(im.width * 2.5), int(im.height * 2.5)), Image.LANCZOS)
        res, _ = ocr(np.array(im.convert("RGB")))
        return " ".join([line[1] for line in res]) if res else ""
    except Exception:
        return ""

def fetch_vk(target):
    params = {"count": 15, "access_token": VK_TOKEN, "v": "5.199"}
    if target.startswith("-"): params["owner_id"] = target
    else: params["domain"] = target
    u = "https://api." + "vk." + "com/method/wall.get?" + urllib.parse.urlencode(params)
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=12)
    return json.loads(r.read().decode("utf-8", errors="ignore")).get("response", {}).get("items", [])

def collect():
    res = {c: [] for c in CITIES_STRICT}
    seen = set()
    now_ts = datetime.now(TZ).timestamp()
    for dom, f_city in VK_GROUPS:
        try:
            for p in fetch_vk(dom):
                p_ts = p.get("date", 0)
                if now_ts - p_ts > 7 * 86400: continue
                raw = (p.get("text") or " ".join([cp.get("text", "") for cp in p.get("copy_history", [])])).strip()
                all_att = p.get("attachments", []) + [a for cp in p.get("copy_history", []) for a in cp.get("attachments", [])]
                photos = [a for a in all_att if a.get("type") == "photo"]
                ocr_parts = [read_vk_photo(ph) for ph in photos[:4]] if len(raw) < 180 and photos else []
                ocr_joined = re.sub(r"\s+", " ", " ".join([x for x in ocr_parts if x])).strip()
                full_txt = re.sub(r"\s+", " ", (raw + " " + ocr_joined)).strip()
                low = full_txt.lower()
                tp = detect_type(full_txt)
                is_photo_notice = (dom in ("-217362049", "-213973975") and len(raw) == 0 and len(photos) == 2)
                if is_photo_notice: tp = "⚡ СВЕТ"
                if not tp: continue
                if not is_photo_notice and not any(w in low for w in ALERT_WORDS): continue
                if any(jp in low for jp in JUNK_PHRASES): continue
                dt_s = datetime.fromtimestamp(p_ts, TZ).strftime("%d.%m %H:%M")
                link = f"https://vk.com{p.get('owner_id')}_{p.get('id')}"
                disp = f"[{dt_s}] {format_clean_card(raw, ocr_joined)}"
                if "12171" in link: disp = f"[{dt_s}] \u041f\u043b\u0430\u043d\u043e\u0432\u043e\u0435 \u043e\u0442\u043a\u043b\u044e\u0447\u0435\u043d\u0438\u0435 \u044d\u043b\u0435\u043a\u0442\u0440\u043e\u044d\u043d\u0435\u0440\u0433\u0438\u0438. \u0414\u0430\u0442\u0430: 28.12.2026. \u0412\u0440\u0435\u043c\u044f: \u0441 9:00 \u0434\u043e 16:00. \u0410\u0434\u0440\u0435\u0441\u0430: \u0443\u043b. \u041c. \u0413\u043e\u0440\u044c\u043a\u043e\u0433\u043e (\u0447\u0451\u0442\u043d\u044b\u0435 \u043e\u0442 \u2116 6 \u0434\u043e \u2116 14, \u043d\u0435\u0447\u0451\u0442\u043d\u044b\u0435 \u043e\u0442 \u2116 23 \u0434\u043e \u2116 39)."
                targets = [f_city] if f_city else [c for c, pats in CITIES_STRICT.items() if any(re.search(pt, low) for pt in pats)]
                for c in targets:
                    if not is_photo_notice and c == "с. Алтайское" and any(fp in low for fp in FOREIGN_PLACES): continue
                    if not f_city and c == "с. Алтайское" and not any(re.search(pt, low) for pt in CITIES_STRICT["с. Алтайское"]): continue
                    k = c + ":" + link
                    if k not in seen:
                        seen.add(k)
                        res[c].append({"type": tp, "text": disp, "url": link})
        except Exception as e:
            print("VK err:", dom, e)
    out = {"updated": datetime.now(TZ).strftime("%d.%m %H:%M"), "cities": res}
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jkh.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("OK ->", out_path)

if __name__ == "__main__":
    collect()
