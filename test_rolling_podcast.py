import unittest
from rolling_podcast import narration_text,read_feed,BASE,ORIGIN,filename,select_new,RUN_CAP,DAY_CAP,MAX_EPISODES
from datetime import datetime,timezone,timedelta
from email.utils import format_datetime
import xml.etree.ElementTree as ET

class PodcastTest(unittest.TestCase):
    def test_full_rss_description(self):
        body="El club ha anunciado el fichaje. El jugador firma por tres temporadas."
        self.assertEqual(narration_text({"title":"Fichaje: por qué es tendencia","text":body}),"Fichaje. "+body)
    def test_no_repeated_title(self):
        body="El club ha anunciado el fichaje. El jugador firma por tres temporadas."
        self.assertEqual(narration_text({"title":"El club: por qué es tendencia","text":body}),body)
    def test_hashtag_title(self):
        self.assertEqual(narration_text({"title":"#Copa: por qué es tendencia","text":"El partido ha terminado."}),"Copa. El partido ha terminado.")
    def test_preserves_uncertainty(self):
        body="Coria podría ser tendencia por el partido, aunque no hay confirmación del motivo."
        self.assertEqual(narration_text({"title":"Coria: por qué es tendencia","text":body}),body)
    def test_feed_prunes_old(self):
        now=datetime(2026,11,25,12,tzinfo=timezone.utc)
        root=ET.Element("rss")
        ch=ET.SubElement(root,"channel")
        for id,date in [("a"*24,now),("b"*24,datetime(2026,11,17,12,tzinfo=timezone.utc))]:
            i=ET.SubElement(ch,"item")
            for tag,value in {"guid":f"ttactualidad:tendencia:trv2-{id}:r1","link":ORIGIN+"/tendencias/trv2-"+id,"title":"Noticia","description":"Texto público","pubDate":format_datetime(date,usegmt=True)}.items():
                ET.SubElement(i,tag).text=value
        rows,count=read_feed(ET.tostring(root),now)
        self.assertEqual(count,2)
        self.assertEqual(len(rows),1)
    def test_filename_matches_existing_feed(self):
        self.assertRegex(filename("ttactualidad:tendencia:trv2-"+"a"*24+":r1"),r"^[a-f0-9]{24}\.mp3$")
    def _row(self, i, dt):
        guid=f"ttactualidad:tendencia:trv2-{i:024x}:r1"
        return {"guid":guid,"date":format_datetime(dt,usegmt=True)}

    def test_batch_cap_preserves_priority_and_reports_backlog(self):
        now=datetime(2026,12,12,12,tzinfo=timezone.utc)
        rows=[self._row(i,now-timedelta(minutes=i)) for i in range(40)]
        old={rows[0]["guid"]:rows[0]}
        selected,remaining=select_new(old,{r["guid"]:r for r in rows})
        self.assertEqual(len(selected),RUN_CAP)
        self.assertEqual(selected,rows[1:RUN_CAP+1])
        self.assertEqual(remaining,39-RUN_CAP)

    def test_daily_cap_and_existing_guid(self):
        now=datetime(2026,12,12,12,tzinfo=timezone.utc)
        rows=[self._row(i,now-timedelta(seconds=i)) for i in range(DAY_CAP+2)]
        old={r["guid"]:r for r in rows[:DAY_CAP-1]}
        selected,remaining=select_new(old,{r["guid"]:r for r in rows})
        self.assertEqual(selected,[rows[DAY_CAP-1]])
        self.assertEqual(remaining,0)

    def test_total_cap(self):
        now=datetime(2026,12,12,12,tzinfo=timezone.utc)
        oldrows=[self._row(i,now-timedelta(days=i//DAY_CAP+1)) for i in range(MAX_EPISODES-1)]
        rows=[self._row(1000+i,now-timedelta(seconds=i)) for i in range(3)]
        selected,remaining=select_new({r["guid"]:r for r in oldrows},{r["guid"]:r for r in rows})
        self.assertEqual(selected,[rows[0]])
        self.assertEqual(remaining,2)

if __name__=="__main__":
    unittest.main()
