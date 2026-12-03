"""Gardien des files programmees des canaux Telegram (lecture seule, ne publie et ne supprime rien).

Toutes les 3 h (.github/workflows/gardien.yml) : pour chaque canal de GARDIEN_CANAUX, lit les posts
programmes et alerte sur Discord (webhook GARDIEN_WEBHOOK, mention GARDIEN_MENTION) si :
  - la file est vide, ou le dernier post programme tombe dans moins de GARDIEN_SEUIL_H heures (48 par defaut) ;
  - un trou de plus de GARDIEN_TROU_H heures (20 par defaut) separe deux posts dans les 3 prochains jours ;
  - la file approche de la limite Telegram (100 programmes).
Une alerte identique n'est pas repetee dans le meme demi-jour (marqueur en cache, voir le workflow).

Variables : TG_API_ID, TG_API_HASH, TG_SESSION_GARDIEN, GARDIEN_CANAUX (JSON [{"nom": "Mei", "id": -100...}]),
GARDIEN_WEBHOOK (ou GARDIEN_DISCORD_TOKEN + GARDIEN_SALON), GARDIEN_MENTION (id Discord), GARDIEN_SEUIL_H, GARDIEN_TROU_H.
    python gardien_canaux.py --rapport   # poste l'etat meme si tout va bien
"""
import asyncio, json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from telethon import TelegramClient
from telethon.sessions import StringSession

PARIS = ZoneInfo("Europe/Paris")
SEUIL = float(os.environ.get("GARDIEN_SEUIL_H") or 48)
TROU = float(os.environ.get("GARDIEN_TROU_H") or 20)
f = lambda d: d.astimezone(PARIS).strftime("%d/%m %H:%M")


async def etat(client, c):
    now = datetime.now(timezone.utc)
    prog = sorted([m.date for m in await client.get_messages(c["id"], limit=100, scheduled=True)])
    pub = (await client.get_messages(c["id"], limit=1))
    dernier_pub = pub[0].date if pub else None
    soucis = []
    if not prog:
        soucis.append("**file VIDE** : plus aucun post programmé")
    else:
        h = (prog[-1] - now).total_seconds() / 3600
        if h < SEUIL:
            soucis.append(f"plus que **{h:.0f} h** de posts (dernier programmé le {f(prog[-1])})")
        pts = [now] + [d for d in prog if d < now + timedelta(days=3)]
        for a, b in zip(pts, pts[1:]):
            if (b - a).total_seconds() / 3600 > TROU:
                soucis.append(f"trou de {(b - a).total_seconds() / 3600:.0f} h entre {f(a)} et {f(b)}")
        if len(prog) >= 95:
            soucis.append(f"{len(prog)} posts programmés : limite Telegram (100) presque atteinte")
    ligne = (f"**{c['nom']}** : {len(prog)} programmés"
             + (f", jusqu'au {f(prog[-1])}" if prog else "")
             + (f" · dernier publié {f(dernier_pub)}" if dernier_pub else ""))
    return ligne, soucis


def discord(texte, mention):
    data = {"content": texte[:1990], "allowed_mentions": {"parse": [], "users": [mention] if mention else []}}
    if os.environ.get("GARDIEN_WEBHOOK", "").startswith("https://"):
        url, hdr = os.environ["GARDIEN_WEBHOOK"], {}
    else:  # bot Discord : jeton + salon
        url = f"https://discord.com/api/v10/channels/{os.environ['GARDIEN_SALON']}/messages"
        hdr = {"authorization": "Bot " + os.environ["GARDIEN_DISCORD_TOKEN"]}
    req = urllib.request.Request(url, data=json.dumps(data).encode(),
                                 headers={"content-type": "application/json", "user-agent": "DiscordBot (gardien-canaux, 1.0)", **hdr})
    urllib.request.urlopen(req, timeout=30).read()


async def main():
    canaux = json.loads(os.environ["GARDIEN_CANAUX"])
    client = TelegramClient(StringSession(os.environ["TG_SESSION_GARDIEN"]),
                            int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await client.connect()
    if not await client.is_user_authorized():
        raise SystemExit("session TG_SESSION_GARDIEN non autorisée")
    lignes, alertes = [], []
    for c in canaux:
        try:
            ligne, soucis = await etat(client, c)
        except Exception as e:
            ligne, soucis = f"**{c['nom']}** : lecture impossible", [type(e).__name__]
        lignes.append(ligne)
        alertes += [f"• {c['nom']} — {s}" for s in soucis]
    await client.disconnect()
    print("\n".join(lignes)); print("\n".join(alertes) or "RAS")
    mention = os.environ.get("GARDIEN_MENTION", "")
    if alertes:
        cle = "|".join(a.split(" entre ")[0].split(" (")[0] for a in alertes)
        open(".gardien-alerte", "w").write(cle)
        discord("🚨 **Canal Telegram à recharger**" + (f" <@{mention}>" if mention else "") + "\n"
                + "\n".join(alertes) + "\n\n" + "\n".join(lignes), mention)
    elif "--rapport" in sys.argv:
        discord("✅ **Gardien des canaux** : files OK\n" + "\n".join(lignes), "")

asyncio.run(main())
