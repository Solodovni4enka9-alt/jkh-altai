import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from PIL import Image
import pytesseract

TZ = timezone(timedelta(hours=7))

CITIES_MAP = {
    "с. Алтайское": ["алтайск", "алтайское", "алтайского района", "белокурихинские мэс"],
    "г. Белокуриха": ["белокурих"],
    "г. Бийск": ["бийск"],
    "г. Барнаул": ["барнаул"],
    "г. Горно-Алтайск": ["горно-алтайск", "горноалтайск"],
    "с. Манжерок": ["манжерок", "майминск"]
}

KEYWORDS = [
    "отключен", "отключат", "без света", "без воды", "электроэнерг",
    "водоснабж", "теплоснабж", "ограничение подачи", "плановые работы",
    "аварийн", "рэс", "еддс", "водоканал", "мэс", "подстанц"
]

DIRECT_PAGES = [
    "".join(["https://", "www.rosseti-sib.ru", "/otkluchenie-energii/"]),
    "".join(["https://", "altke.ru", "/fizicheskim-litsam/planovye-otklyucheniya/"]),
    "".join(["https://", "altke.ru", "/press-sluzhba/news/"]),
    "".join(["https://", "sk-altke.ru", "/"]),
    "".join(["https://", "www.bsk22.ru", "/consumers/graphics_power_outage/"])
]

VK_GROUPS = [
    "club229707176",
    "adm_altay_rayon",
    "barnaul22",
    "biysk_typical",
    "gornoaltaisk_online"
]

RSS_SOURCES = [
    "".join(["https://", "www.amic.ru", "/rss/"]),
    "".join(["https://", "altapress.ru", "/rss"]),
    "".join(["https://", "www.gorno-altaisk.info", "/feed"]),
    "".join(["https://", "katun24.ru", "/rss/"])
]

def fetch_bytes(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9"
    })
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()

def fetch_url(url):
    raw = fetch_bytes(url)
    for enc in ("utf-8", "windows-1251"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")

def read_image_text(img_url):
    try:
        if img_url.startswith("//"):
            img_url = "https:" + img_url
        data = fetch_bytes(img_url)
        img = Image.open(io.BytesIO(data))
        if img.width < 300 or img.height < 200:
            return ""
        txt = pytesseract.image_to_string(img, lang="rus")
        return re.sub(r"\s+", " ", txt).strip()
    except Exception:
        return ""

def detect_type(text):
    t = text.lower()
    if any(w in t for w in ["свет", "электро", "рэс", "лэн", "вл-", "мэс", "россети"]):
        return "⚡ СВЕТ"
    if any(w in t for w in ["вод", "водоканал", "водопровод"]):
        return "💧 ВОДА"
    if any(w in t for w in ["тепл", "отоплен", "котельн"]):
        return "🔥 ТЕПЛО"
    if any(w in t for w in ["газ"]):
        return "🔵 ГАЗ"
    return "⚠️ СЕТИ ЖКХ"

def clean_text(raw):
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:420] + ("..." if len(txt) > 420 else "")

def collect():
    items = []

    for page in DIRECT_PAGES:
        try:
            html = fetch_url(page)
            blocks = re.findall(r'<(?:p|div|tr|li|article)[^>]*>(.*?)</(?:p|div|tr|li|article)>', html, re.S)
            for b in blocks:
                txt = clean_text(b)
                if 35 <= len(txt) <= 450:
                    items.append((txt, page))
        except Exception:
            pass

    for vk in VK_GROUPS:
        try:
            vk_url = "".join(["https://", "m.vk", ".com/", vk])
            html = fetch_url(vk_url)
            post_blocks = re.findall(r'<div class="wall_item[^"]*"[^>]*>(.*?)</div>\s*</div>', html, re.S)
            if not post_blocks:
                post_blocks = re.findall(r'<div class="pi_text"[^>]*>(.*?)</div>', html, re.S)
            for pb in post_blocks[:10]:
                txt = clean_text(pb)
                imgs = re.findall(r'src="([^"]+\.(?:jpg|jpeg|png)[^"]*)"', pb, re.I)
                for im in imgs[:2]:
                    ocr_txt = read_image_text(im)
                    if len(ocr_txt) > 30:
                        txt = clean_text(txt + " [Скан объявления]: " + ocr_txt)
                if len(txt) > 25:
                    items.append((txt, vk_url))
        except Exception:
            pass

    for rss in RSS_SOURCES:
        try:
            xml_data = fetch_url(rss)
            root = ET.fromstring(xml_data)
            for item in root.findall(".//item")[:30]:
                title = (item.findtext("title") or "")
                desc = (item.findtext("description") or "")
                link = (item.findtext("link") or "")
                items.append((clean_text(f"{title}. {desc}"), link))
        except Exception:
            pass

    result = {city: [] for city in CITIES_MAP}
    seen = set()

    for text, link in items:
        low = text.lower()
        if not any(k in low for k in KEYWORDS):
            continue
        for city, triggers in CITIES_MAP.items():
            if any(tr in low for tr in triggers):
                key = f"{city}:{text[:60]}"
                if key not in seen:
                    seen.add(key)
                    result[city].append({
                        "type": detect_type(text),
                        "text": text,
                        "url": link
                    })

    out = {
        "updated": datetime.now(TZ).strftime("%d.%m %H:%M"),
        "cities": result
    }
    with open("jkh.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    collect()
