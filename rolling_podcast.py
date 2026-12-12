"""Rolling public podcast: the public V1 RSS authorizes every new episode.
The published V1 RSS description is the sole narration source.
No D1 queries, Windows actions, publication in X, or private credentials.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime, format_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from build_podcast import GUID, ORIGIN, MAX_EPISODES, MAX_BYTES

BASE = "https://ttactualidad.github.io/ttactualidad-podcast/"
RSS = ORIGIN+"/rss/tendencias.xml"
MADRID = ZoneInfo("Europe/Madrid")
DAY_CAP = 60
RUN_CAP = 30
CACHE = Path("audio-cache")
SOURCE = Path("rolling")

class Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"): self.hidden+=1
        if tag in ("p","br","li","div","h1","h2","h3"): self.parts.append(" ")
    def handle_endtag(self,tag):
        if tag in ("script","style"): self.hidden=max(0,self.hidden-1)
        if tag in ("p","li","div","h1","h2","h3"): self.parts.append(" ")
    def handle_data(self,data):
        if not self.hidden: self.parts.append(data)

def clean(text):
    p=Cleaner()
    p.feed(text or "")
    p.close()
    return re.sub(r"\s+"," ",re.sub(r"https?://\S+"," ","".join(p.parts))).strip()

def normalized(text):
    return " ".join(re.findall(r"\w+",unicodedata.normalize("NFKC",text).casefold()))

def get(url,limit):
    req=urllib.request.Request(url,headers={"User-Agent":"TTActualidad-Podcast/1.0","Accept":"*/*"})
    with urllib.request.urlopen(req,timeout=25) as res:
        data=res.read(limit+1)
        if len(data)>limit: raise ValueError("Response exceeds cap")
        return data

def date_of(s):
    date=parsedate_to_datetime(s)
    if date.tzinfo is None: raise ValueError("Missing timezone")
    return date.astimezone(timezone.utc)

def filename(guid):
    return hashlib.sha256(guid.encode()).hexdigest()[:24]+".mp3"

def read_feed(data,now,previous=False):
    root=ET.fromstring(data)
    if root.tag!="rss" or root.find("channel") is None: raise ValueError("Not RSS")
    rows={}
    for item in root.findall("./channel/item"):
        guid=item.findtext("guid","")
        if not GUID.fullmatch(guid): raise ValueError("Unexpected GUID")
        if guid in rows: raise ValueError("Duplicate GUID")
        link=ORIGIN+"/tendencias/"+guid.split(":")[2]
        if item.findtext("link","")!=link: raise ValueError("Unexpected link")
        date=date_of(item.findtext("pubDate",""))
        if date>now+timedelta(minutes=10): raise ValueError("Future date")
        if date<now-timedelta(days=7): continue
        title=clean(item.findtext("title",""))
        body=clean(item.findtext("description",""))
        if not title or not body or len(body)>10000: raise ValueError("Invalid episode text")
        row={"guid":guid,"title":title,"text":body,"link":link,"date":format_datetime(date,usegmt=True),"audio":filename(guid)}
        if previous:
            enc=item.find("enclosure")
            if enc is None or enc.get("url")!=BASE+"audio/"+row["audio"] or enc.get("type")!="audio/mpeg":
                raise ValueError("Unexpected existing enclosure")
            row["bytes"]=int(enc.get("length"))
            if not 1024<=row["bytes"]<=10_000_000: raise ValueError("Invalid audio size")
        rows[guid]=row
    if len(rows)>MAX_EPISODES: raise ValueError("Too many episodes")
    return rows,len(root.findall("./channel/item"))

def audio_duration(path):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],text=True).strip())

def recover_audio(row):
    path=CACHE/row["audio"]
    if not path.is_file() or path.stat().st_size!=row["bytes"]:
        data=get(BASE+"audio/"+row["audio"],row["bytes"])
        if len(data)!=row["bytes"]: raise ValueError("Published audio mismatch")
        path.write_bytes(data)
    row["seconds"]=round(audio_duration(path),2)
    return path

def synthesize(row):
    path=CACHE/row["audio"]
    with tempfile.TemporaryDirectory() as tmp:
        wav=Path(tmp)/"voice.wav"
        subprocess.run(["python","-m","piper","-m","es_ES-davefx-medium.onnx","-f",str(wav)],input=row["text"]+"\n",text=True,check=True,timeout=120)
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(wav),"-ac","1","-codec:a","libmp3lame","-b:a","48k",str(path)],check=True,timeout=60)
    row["seconds"]=round(audio_duration(path),2)
    row["bytes"]=path.stat().st_size
    if not 0<row["seconds"]<=1200 or not 1024<=row["bytes"]<=10_000_000: raise ValueError("Invalid new audio")
    return path

def select_new(old,incoming):
    """Newest first, one bounded batch; retain existing daily and storage guards."""
    daily=Counter(date_of(x["date"]).astimezone(MADRID).date() for x in old.values())
    selected=[]
    remaining=0
    for row in sorted(incoming.values(),key=lambda x:date_of(x["date"]),reverse=True):
        day=date_of(row["date"]).astimezone(MADRID).date()
        if row["guid"] in old or daily[day]>=DAY_CAP: continue
        if len(selected)>=RUN_CAP or len(old)+len(selected)>=MAX_EPISODES:
            remaining+=1
            continue
        selected.append(row)
        daily[day]+=1
    return selected,remaining


def plan():
    now=datetime.now(timezone.utc)
    # Read public feed first. Any outage aborts, never overwrites the live podcast.
    old,old_count=read_feed(get(BASE+"feed.xml",2_000_000),now,previous=True)
    incoming,_=read_feed(get(RSS,2_000_000),now)
    if not incoming: raise ValueError("Source feed empty; preserve existing podcast")
    selected,remaining=select_new(old,incoming)
    print("PODCAST_BACKLOG",remaining,"eligible after selected batch")
    if not selected and old_count==len(old):
        print("PODCAST_UNCHANGED")
        Path("changed.txt").write_text("no")
        return
    Path("plan.json").write_text(json.dumps({"old":old,"selected":selected},ensure_ascii=False),encoding="utf-8")
    Path("changed.txt").write_text("yes")
    print("PLAN_READY",len(old),"existing",len(selected),"new")


def narration_text(row):
    """Use the full published description, adding only the spoken title if needed."""
    text=row["text"]
    title=re.sub(r":\s*por qué es tendencia$","",row["title"],flags=re.I).lstrip("#").strip()
    if title and not normalized(text).startswith(normalized(title)):
        text=title.rstrip(". ")+". "+text
    return text


def main():
    if Path("changed.txt").read_text().strip()!="yes": return
    data=json.loads(Path("plan.json").read_text(encoding="utf-8"))
    old,selected=data["old"],data["selected"]
    CACHE.mkdir(exist_ok=True)
    SOURCE.mkdir()
    total=sum(x["bytes"] for x in old.values())
    if total>MAX_BYTES: raise ValueError("Existing site exceeds budget")
    for row in old.values():
        path=recover_audio(row)
        shutil.copyfile(path,SOURCE/row["audio"])
    for row in selected:
        row["text"]=narration_text(row)
        path=synthesize(row)
        if total+row["bytes"]>MAX_BYTES:
            path.unlink(missing_ok=True)
            print("PODCAST_STORAGE_CAP_REACHED")
            break
        total+=row["bytes"]
        old[row["guid"]]=row
        shutil.copyfile(path,SOURCE/row["audio"])
        print("EPISODE_OK",row["guid"],"rss",row["seconds"],row["bytes"])
    # Keep only audio files belonging to the new seven-day manifest in cache.
    active={row["audio"] for row in old.values()}
    for path in CACHE.glob("*.mp3"):
        if path.name not in active: path.unlink()
    (SOURCE/"manifest.json").write_text(json.dumps(list(old.values()),ensure_ascii=False,indent=2),encoding="utf-8")
    Path("changed.txt").write_text("yes")
    print("ROLLING_READY",len(old),"episodes",total,"bytes")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--plan",action="store_true")
    parser.add_argument("--generate",action="store_true")
    args=parser.parse_args()
    if not args.generate: plan()
    if not args.plan: main()
