import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

TZ = timezone(timedelta(hours=7))

CITIES_MAP = {
    "с. Алтайское": ["алтайск", "алтайское", "алтайского района"],
    "с. Подгорное": ["подгорн", "подгорное", "майминск"],
    "г. Белокуриха": ["белокурих"],
    "г. Бийск": ["бийск"],
    "г. Барнаул": ["барнаул"],
    "г. Горно-Алтайск": ["горно-алтайск", "горноалтайск"],
    "с. Майма": ["майма", "майме", "майминск"],
    "с. Манжерок": ["манжерок", "майминск"]
}

KEYWORDS = [
    "отключен", "отключат", "без света", "без воды", "электроэнерг",
    "водоснабж", "теплоснабж", "ограничение подачи", "плановые работы",
    "аварийн", "рэс", "еддс", "водоканал"
]

RSS_SOURCES = [
    "https://amic.ru",
    "https://altapress.ru",
    "https://gorno-altaisk.info"
]

TG_CHANNELS = [
    "barnaul_org",
    "biysk_adm",
    "gornoaltaisk_adm",
    "altay_region_news",
    "novosti_altaya"
]

def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", errors="ignore")

def detect_type(text):
    t = text.lower()
    if any(w in t for w in ["свет", "электро", "рэс", "лэн", "вл-"]):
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
    return txt[:320] + ("..." if len(txt) > 320 else "")

def collect():
    items = []
    for rss in RSS_SOURCES:
        try:
            xml_data = fetch_url(rss)
            root = ET.fromstring(xml_data)
            for item in root.findall(".//item")[:25]:
                title = (item.findtext("title") or "")
                desc = (item.findtext("description") or "")
                link = (item.findtext("link") or "")
                full = clean_text(f"{title}. {desc}")
                items.append((full, link))
        except Exception:
            pass

    for ch in TG_CHANNELS:
        try:
            html = fetch_url("https://t.me" + ch)
            blocks = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', html, re.S)
            for b in blocks[-15:]:
                full = clean_text(b)
                items.append((full, "https://t.me" + ch))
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
