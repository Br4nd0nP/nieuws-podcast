
import os
import re
import json
import html
import datetime
import asyncio
import requests
import feedparser
import edge_tts

from pathlib import Path
from email.utils import format_datetime
from xml.sax.saxutils import escape


# --------------------------------------------------
# INSTELLINGEN
# --------------------------------------------------

GEMINI_KEY = os.environ["GEMINI_API_KEY"]

STEM = "nl-NL-ColetteNeural"  # of "nl-NL-MaartenNeural"

FEED_URL = "https://Br4nd0nP.github.io/nieuws-podcast/feed.xml"

MAX_AFLEVERINGEN = 3

DOCS_DIR = Path("docs")
AUDIO_DIR = DOCS_DIR / "audio"
ARCHIEF_BESTAND = DOCS_DIR / "episodes.json"
FEED_BESTAND = DOCS_DIR / "feed.xml"

BRONNEN = [
    ("NOS", "https://feeds.nos.nl/nosnieuwsalgemeen"),
    ("NU.nl", "https://www.nu.nl/rss/Algemeen"),
]


# --------------------------------------------------
# NIEUWS OPHALEN
# --------------------------------------------------

def haal_koppen_op(max_per_bron=12):
    artikelen = []

    for naam, url in BRONNEN:
        feed = feedparser.parse(url)

        for item in feed.entries[:max_per_bron]:
            titel = html.unescape(
                re.sub(r"<[^>]+>", "", item.title)
            )

            samenvatting = html.unescape(
                re.sub(r"<[^>]+>", "", item.get("summary", ""))
            )

            artikelen.append({
                "bron": naam,
                "titel": titel,
                "tekst": samenvatting
            })

    return artikelen


# --------------------------------------------------
# BRIEFING GENEREREN MET GEMINI
# --------------------------------------------------

def maak_briefing(artikelen):

    tekst = "\n\n".join(
        f"[{a['bron']}] {a['titel']}\n{a['tekst']}"
        for a in artikelen
    )

    prompt = (
        "Je bent de redacteur van een Nederlandse ochtendnieuwsbriefing. "
        "Maak van onderstaande ruwe nieuwsberichten een vlot geschreven, "
        "gesproken briefing in het Nederlands van ongeveer 1300 woorden "
        "(ruim 10 minuten spreektekst). "
        "Begin met 'Goedemorgen, dit is het nieuws van vandaag.' "
        "Kies de belangrijkste berichten (binnen- en buitenland), behandel "
        "elk met een toelichting van 3-5 zinnen met de kernfeiten en de context, "
        "vermeld de bron per bericht, en sluit af met 'Tot slot' plus een kort "
        "overzicht van de koppen. "
        "Schrijf puur spreektaal: volledige zinnen, geen opsommingstekens, "
        "geen opmaak.\n\n"
        + tekst
    )

    r = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.5-flash:generateContent",
        headers={"x-goog-api-key": GEMINI_KEY},
        json={
            "contents": [
                {"parts": [{"text": prompt}]}
            ]
        },
        timeout=180
    )

    r.raise_for_status()

    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


# --------------------------------------------------
# AUDIO GENEREREN
# --------------------------------------------------

def maak_audio(tekst, pad):
    asyncio.run(
        edge_tts.Communicate(tekst, STEM).save(str(pad))
    )


# --------------------------------------------------
# JSON-ARCHIEF LADEN EN OPSLAAN
# --------------------------------------------------

def laad_archief():

    if not ARCHIEF_BESTAND.exists():
        return []

    with open(ARCHIEF_BESTAND, "r", encoding="utf-8") as f:
        return json.load(f)


def sla_archief_op(afleveringen):

    tijdelijk = ARCHIEF_BESTAND.with_suffix(".tmp")

    with open(tijdelijk, "w", encoding="utf-8") as f:
        json.dump(afleveringen, f, ensure_ascii=False, indent=2)

    os.replace(tijdelijk, ARCHIEF_BESTAND)


# --------------------------------------------------
# RSS-FEED MAKEN
# --------------------------------------------------

def maak_rss(afleveringen):

    vandaag = datetime.datetime.now(datetime.timezone.utc)

    items = []

    for a in afleveringen:

        items.append(f"""
        <item>
            <title>{escape(a['title'])}</title>
            <pubDate>{escape(a['pub_date'])}</pubDate>
            <guid isPermaLink="false">{escape(a['guid'])}</guid>
            <enclosure
                url="{escape(a['audio_url'])}"
                type="audio/mpeg"
                length="{a['length']}"/>
        </item>
        """)

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
    <title>Nieuwsbriefing Brandon</title>
    <link>{escape(FEED_URL)}</link>
    <description>Dagelijkse Nederlandse nieuwsbriefing</description>
    <language>nl-NL</language>
    <lastBuildDate>{format_datetime(vandaag)}</lastBuildDate>
    {''.join(items)}
</channel>
</rss>
"""

    tijdelijk = FEED_BESTAND.with_suffix(".tmp")

    with open(tijdelijk, "w", encoding="utf-8") as f:
        f.write(xml)

    os.replace(tijdelijk, FEED_BESTAND)


# --------------------------------------------------
# OUDE AUDIOBESTANDEN OPRUIMEN
# --------------------------------------------------

def verwijder_oude_audio(afleveringen):

    behouden = {
        a["audio"]
        for a in afleveringen
    }

    # De audio-map is uitsluitend bedoeld voor podcastafleveringen.
    for bestand in AUDIO_DIR.glob("*.mp3"):

        if bestand.name not in behouden:
            bestand.unlink()
            print(f"Oude aflevering verwijderd: {bestand.name}")


# --------------------------------------------------
# HOOFDPROGRAMMA
# --------------------------------------------------

if __name__ == "__main__":

    DOCS_DIR.mkdir(exist_ok=True)
    AUDIO_DIR.mkdir(exist_ok=True)

    vandaag = datetime.date.today()
    datum = vandaag.isoformat()

    print("Nieuws ophalen...")

    artikelen = haal_koppen_op()

    if not artikelen:
        raise RuntimeError("Geen nieuwsartikelen gevonden. Publicatie afgebroken.")

    print("Briefing genereren...")

    briefing = maak_briefing(artikelen)

    # Unieke bestandsnaam per dag
    bestandsnaam = f"{datum}.mp3"

    definitief_pad = AUDIO_DIR / bestandsnaam
    tijdelijk_pad = AUDIO_DIR / f"{datum}.tmp.mp3"

    print("Audio genereren...")

    maak_audio(briefing, tijdelijk_pad)

    lengte = tijdelijk_pad.stat().st_size

    # Pas na succesvolle audiogeneratie publiceren
    os.replace(tijdelijk_pad, definitief_pad)

    audio_url = (
        FEED_URL.rsplit("/", 1)[0]
        + f"/audio/{bestandsnaam}"
    )

    pub_date = format_datetime(
        datetime.datetime.now(datetime.timezone.utc)
    )

    nieuwe_aflevering = {
        "date": datum,
        "title": f"Nieuwsbriefing {datum}",
        "guid": f"nieuwsbriefing-{datum}",
        "audio": bestandsnaam,
        "audio_url": audio_url,
        "length": lengte,
        "pub_date": pub_date
    }

    print("Bestaande afleveringen laden...")

    afleveringen = laad_archief()

    # Een eventuele herhaling op dezelfde dag vervangt die dag
    afleveringen = [
        a for a in afleveringen
        if a["date"] != datum
    ]

    afleveringen.append(nieuwe_aflevering)

    # Nieuwste eerst, maximaal drie afleveringen
    afleveringen.sort(
        key=lambda a: a["date"],
        reverse=True
    )

    afleveringen = afleveringen[:MAX_AFLEVERINGEN]

    print("Archief bijwerken...")

    sla_archief_op(afleveringen)

    print("RSS-feed bijwerken...")

    maak_rss(afleveringen)

    # Pas opruimen nadat archief en RSS succesvol zijn bijgewerkt
    verwijder_oude_audio(afleveringen)

    print("-----------------------------------")
    print("Podcast succesvol bijgewerkt!")
    print(f"Aantal afleveringen in RSS: {len(afleveringen)}")
    print(f"Nieuwe aflevering: {bestandsnaam}")
    print(f"RSS-feed: {FEED_URL}")
    print("-----------------------------------")
