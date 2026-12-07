import os, re, json, datetime, requests, feedparser, asyncio, edge_tts

GEMINI_KEY = os.environ["GEMINI_API_KEY"]
STEM       = "nl-NL-ColetteNeural"   # of "nl-NL-MaartenNeural"
FEED_URL   = "https://Br4nd0nP.github.io/nieuws-podcast/feed.xml"

BRONNEN = [
    ("NOS", "https://feeds.nos.nl/nosnieuwsalgemeen"),
    ("NU.nl", "https://www.nu.nl/rss/Algemeen"),
]

def haal_koppen_op(max_per_bron=12):
    artikelen = []
    for naam, url in BRONNEN:
        feed = feedparser.parse(url)
        for item in feed.entries[:max_per_bron]:
            titel = re.sub(r"<[^>]+>", "", item.title)
            samenvatting = re.sub(r"<[^>]+>", "", item.get("summary", ""))
            artikelen.append({"bron": naam, "titel": titel, "tekst": samenvatting})
    return artikelen

def maak_briefing(artikelen):
    """Werkt het nieuws om tot een gesproken briefing van ca. 10 minuten."""
    tekst = "\n\n".join(f"[{a['bron']}] {a['titel']}\n{a['tekst']}" for a in artikelen)
    prompt = (
        "Je bent de redacteur van een Nederlandse ochtendnieuwsbriefing. "
        "Maak van onderstaande ruwe nieuwsberichten een vlot geschreven, gesproken briefing "
        "in het Nederlands van ongeveer 1300 woorden (ruim 10 minuten spreektekst). "
        "Begin met 'Goedemorgen, dit is het nieuws van vandaag.' "
        "Kies de belangrijkste berichten (binnen- en buitenland), behandel elk met een "
        "toelichting van 3-5 zinnen met de kernfeiten en de context, vermeld de bron per bericht, "
        "en sluit af met 'Tot slot' plus een kort overzicht van de koppen. "
        "Schrijf puur spreektaal: volledige zinnen, geen opsommingstekens, geen opmaak.\n\n"
        + tekst
    )
    r = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.5-flash:generateContent",
        headers={"x-goog-api-key": GEMINI_KEY},
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=180,
    )
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]

def maak_audio(tekst, pad):
    # Edge TTS: gratis, geen API-key nodig. Lange tekst kan in één keer.
    asyncio.run(edge_tts.Communicate(tekst, STEM).save(pad))

def rss_feed(pad, audio_url, lengte_bytes):
    os.makedirs(os.path.dirname(pad), exist_ok=True)
    vandaag = datetime.date.today().isoformat()
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Nieuwsbriefing Brandon</title>
<link>{FEED_URL}</link>
<description>Dagelijkse nieuwsbriefing, automatisch gegenereerd</description>
<item>
  <title>Nieuwsbriefing {vandaag}</title>
  <pubDate>{datetime.datetime.now(datetime.timezone.utc).strftime('%a, %d %b %Y 06:00:00 GMT')}</pubDate>
  <enclosure url="{audio_url}" type="audio/mpeg" length="{lengte_bytes}"/>
  <guid>{audio_url}</guid>
</item>
</channel></rss>"""
    with open(pad, "w", encoding="utf-8") as f:
        f.write(xml)

if __name__ == "__main__":
    artikelen = haal_koppen_op()
    briefing  = maak_briefing(artikelen)
    maak_audio(briefing, "aflevering.mp3")
    lengte = os.path.getsize("aflevering.mp3")
    rss_feed("docs/feed.xml", FEED_URL.rsplit("/", 1)[0] + "/aflevering.mp3", lengte)
    # kopieer mp3 naar docs/ zodat GitHub Pages hem serveert
    os.replace("aflevering.mp3", "docs/aflevering.mp3")
    print("Klaar: docs/aflevering.mp3 en docs/feed.xml zijn bijgewerkt.")
