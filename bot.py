"""
Bot Telegram de bons plans (erreurs de prix + codes promo), 100 % gratuit.

Il lit les flux RSS de bons plans, garde seulement les offres récentes,
les envoie dans un canal Telegram avec le lien source et l'heure de publication,
et retient ce qui a déjà été envoyé pour ne jamais poster deux fois la même chose.

Variables d'environnement :
  TELEGRAM_TOKEN   token donné par @BotFather (obligatoire sauf en DRY_RUN)
  TELEGRAM_CHAT    identifiant du canal, ex. @mes_bons_plans (obligatoire sauf en DRY_RUN)
  FEEDS            flux RSS séparés par des virgules (facultatif)
  MAX_AGE_HOURS    âge maximum d'un bon plan pour être envoyé (défaut 6)
  MAX_PER_RUN      nombre maximum de messages par passage (défaut 5)
  DRY_RUN          mettre 1 pour afficher les messages sans les envoyer
"""

import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import requests

DEFAULT_FEEDS = [
    "https://www.dealabs.com/rss/hot",  # bons plans validés par la communauté (votes)
]

FEEDS = [f.strip() for f in os.getenv("FEEDS", ",".join(DEFAULT_FEEDS)).split(",") if f.strip()]
MAX_AGE_HOURS = float(os.getenv("MAX_AGE_HOURS", "6"))
MAX_PER_RUN = int(os.getenv("MAX_PER_RUN", "5"))
DRY_RUN = os.getenv("DRY_RUN") == "1"
def clean_token(raw: str) -> str:
    """Retrouve le token même collé avec du texte autour ou des caractères invisibles
    (WhatsApp, notes, etc. en ajoutent parfois au copier-coller)."""
    text = "".join(c for c in raw if unicodedata.category(c) != "Cf")  # caractères invisibles
    for colon in ("：", "∶", "꞉", "﹕"):  # deux-points « look-alike »
        text = text.replace(colon, ":")
    pattern = r"\d{5,}:[A-Za-z0-9_-]{30,}"
    match = re.search(pattern, text) or re.search(pattern, re.sub(r"\s+", "", text))
    return match.group(0) if match else ""


TOKEN = clean_token(os.getenv("TELEGRAM_TOKEN", ""))
CHAT = os.getenv("TELEGRAM_CHAT", "").strip()

SEEN_FILE = Path(__file__).with_name("seen.json")
SEEN_LIMIT = 2000
PARIS = ZoneInfo("Europe/Paris")
USER_AGENT = "Mozilla/5.0 (compatible; BonsPlansBot/1.0)"

PRICE_ERROR_WORDS = ("erreur de prix", "erreur prix", "edp", "price error", "glitch")
PROMO_CODE_WORDS = ("code promo", "code ", "coupon", "bon de réduction")
EXPIRED_WORDS = ("expiré", "expire", "terminé", "plus disponible", "rupture")


def load_seen() -> list[str]:
    if SEEN_FILE.exists():
        try:
            return json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []


def save_seen(seen: list[str]) -> None:
    SEEN_FILE.write_text(json.dumps(seen[-SEEN_LIMIT:], ensure_ascii=False, indent=0), encoding="utf-8")


def entry_id(entry) -> str:
    return entry.get("id") or entry.get("link") or entry.get("title", "")


def entry_time(entry) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=timezone.utc)


def entry_text(entry) -> str:
    tags = " ".join(t.get("term", "") for t in entry.get("tags", []))
    return f"{entry.get('title', '')} {tags}".lower()


def classify(entry) -> str:
    text = f" {entry_text(entry)} "
    if any(w in text for w in PRICE_ERROR_WORDS):
        return "🚨 ERREUR DE PRIX"
    if any(w in text for w in PROMO_CODE_WORDS):
        return "🏷️ CODE PROMO"
    return "🔥 BON PLAN"


def looks_expired(entry) -> bool:
    return any(w in entry.get("title", "").lower() for w in EXPIRED_WORDS)


INTROS = {
    "🚨 ERREUR DE PRIX": "Une erreur de prix vient d'être repérée, fonce vérifier avant qu'elle soit corrigée.",
    "🏷️ CODE PROMO": "Un nouveau code promo vient d'être partagé.",
    "🔥 BON PLAN": "Un bon plan très bien noté par la communauté vient de sortir.",
}


def build_message(entry, published: datetime | None, source: str) -> str:
    # On ne recopie pas le texte de la source : seulement notre étiquette, notre phrase et le lien.
    link = entry.get("link", "")
    label = classify(entry)
    when = published.astimezone(PARIS).strftime("%d/%m à %Hh%M") if published else "heure inconnue"
    lines = [
        f"<b>{label}</b>",
        INTROS[label],
        "",
        f'👉 <a href="{html.escape(link)}">Voir le bon plan sur {html.escape(source)}</a>',
        f"🕒 Repéré le {when}",
        "",
        "<i>Les prix et codes peuvent changer vite : vérifie avant d'acheter.</i>",
    ]
    return "\n".join(lines)


def send(message: str) -> bool:
    if DRY_RUN:
        print("----- MESSAGE -----")
        print(message)
        return True
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT, "text": message, "parse_mode": "HTML", "disable_web_page_preview": False},
            timeout=20,
        )
    except requests.RequestException as e:
        print(f"Telegram injoignable : {e.__class__.__name__}", file=sys.stderr)
        return False
    if r.status_code == 429:  # Telegram demande d'attendre
        wait = r.json().get("parameters", {}).get("retry_after", 5)
        time.sleep(wait + 1)
        return send(message)
    if not r.ok:
        print(f"Erreur Telegram {r.status_code} : {r.text}", file=sys.stderr)
    return r.ok


def source_name(feed_url: str, parsed) -> str:
    # Nom court du site (ex. « Dealabs »), sans reprendre le titre du flux.
    link = parsed.feed.get("link", "") if parsed and parsed.get("feed") else ""
    host = (link or feed_url).split("/")[2] if "://" in (link or feed_url) else feed_url
    name = host.removeprefix("www.").split(".")[0]
    return name.capitalize() or "la source"


def main() -> int:
    if not DRY_RUN and not TOKEN:
        raw = os.getenv("TELEGRAM_TOKEN", "")
        # Diagnostic sans jamais afficher le token (les logs d'un dépôt public sont visibles par tous).
        print(
            "TELEGRAM_TOKEN manquant ou mal collé : il doit ressembler à 123456789:ABCdef... "
            f"(reçu : {len(raw)} caractères, {sum(c.isdigit() for c in raw)} chiffres, "
            f"{raw.count(':')} deux-points, {sum(not c.isascii() for c in raw)} caractères spéciaux).",
            file=sys.stderr,
        )
        return 1
    if not DRY_RUN and not CHAT:
        print("TELEGRAM_CHAT manquant : mets le nom du canal, ex. @mon_canal.", file=sys.stderr)
        return 1

    seen = load_seen()
    seen_set = set(seen)
    now = datetime.now(timezone.utc)
    candidates = []

    for url in FEEDS:
        parsed = feedparser.parse(url, agent=USER_AGENT)
        if parsed.get("bozo") and not parsed.entries:
            print(f"Flux illisible : {url} ({parsed.get('bozo_exception')})", file=sys.stderr)
            continue
        src = source_name(url, parsed)
        for entry in parsed.entries:
            eid = entry_id(entry)
            if not eid or eid in seen_set:
                continue
            published = entry_time(entry)
            if published and (now - published).total_seconds() > MAX_AGE_HOURS * 3600:
                seen.append(eid)  # trop vieux : on l'ignore pour toujours
                seen_set.add(eid)
                continue
            if looks_expired(entry):
                seen.append(eid)
                seen_set.add(eid)
                continue
            candidates.append((published or now, eid, entry, src))

    candidates.sort(key=lambda c: c[0])  # du plus ancien au plus récent
    sent = 0
    failed = 0
    for published, eid, entry, src in candidates[-MAX_PER_RUN:]:
        if send(build_message(entry, published, src)):
            sent += 1
            seen.append(eid)
            seen_set.add(eid)
            time.sleep(1)
        else:
            failed += 1
    # ceux qui dépassaient la limite du passage sont marqués vus pour éviter un rattrapage en rafale
    for _, eid, _, _ in candidates[:-MAX_PER_RUN]:
        seen.append(eid)

    save_seen(seen)
    print(f"{sent} bon(s) plan(s) envoyé(s), {len(candidates)} nouveau(x) trouvé(s).")
    if failed:
        print(f"{failed} envoi(s) refusé(s) par Telegram : vérifie le token et que le bot est admin du canal.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
