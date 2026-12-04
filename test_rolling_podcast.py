import unittest
from rolling_podcast import narration_text,read_feed,BASE,ORIGIN,filename
from datetime import datetime,timezone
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
if __name__=="__main__":
    unittest.main()
