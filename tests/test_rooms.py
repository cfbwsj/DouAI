from collections import Counter
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import main

from game import GameState
from rules import DECK
from vision import recognize


class Rooms(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory()
        cls.previous=main.DB
        main.DB=cls.temp.name+"/rooms.db"
        cls.client=TestClient(main.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None,None,None)
        main.DB=cls.previous
        cls.temp.cleanup()

    def call(self, i, path="", body=None):
        return self.client.request("POST" if body is not None else "GET","/api/rooms"+path,
                                   headers={"X-Client":str(i)*32},json=body)

    def test_3humans(self):
        with patch.object(main.agent,"predict",side_effect=AssertionError("no AI")) as mock:
            r=self.call(1,body=dict(humans=3)).json()
            path="/"+r["code"]
            self.assertEqual(self.call(2,path).status_code,403)
            self.assertNotIn("hand",r)
            with self.client.websocket_connect("/api/rooms"+path+"/live") as ws:
                ws.send_text("1"*32)
                self.assertEqual(ws.receive_json()["joined"],1)
                self.call(2,path+"/join",{}).raise_for_status()
                self.assertEqual(ws.receive_json()["joined"],2)
                self.call(3,path+"/join",{}).raise_for_status()
                self.assertEqual(ws.receive_json()["stage"],"bid")
            self.assertEqual(self.call(4,path+"/join",{}).status_code,409)
            for _ in range(3):
                r=self.call(1,path).json()
                self.assertNotIn("bottom",r)
                self.assertNotIn("hands",r)
                cmd=dict(op="bid",bid=0,version=r["version"])
                self.call(1+r["turn"],path+"/act",cmd).raise_for_status()
            self.assertEqual(self.call(1,path).json()["bids"],[])
            views=[self.call(i,path).json() for i in (1,2,3)]
            r=views[0]
            cmd=dict(op="bid",bid=3,version=r["version"])
            self.assertEqual(self.call(1+(r["turn"]+1)%3,path+"/act",cmd).status_code,422)
            r=self.call(1+r["turn"],path+"/act",cmd).json()
            self.assertEqual(self.call(1,path+"/act",cmd).status_code,409)
            self.assertEqual(Counter("".join(v["hand"] for v in views)+r["bottom"]),DECK)
            self.assertEqual(len(r["hand"]),20)
            for n in range(170):
                if r["stage"]=="finished":break
                i=r["turn"]+1
                v=self.call(i,path).json()
                self.assertNotIn("users",v)
                self.assertNotIn("hands",v)
                move=dict(version=v["version"],op="pass") if v["target"] else dict(
                        version=v["version"],op="play",cards=v["hand"][0])
                r=self.call(i,path+"/act",move).json()
            self.assertEqual(r["stage"],"finished")
            self.assertEqual(sum(r["points"]),0)
            self.assertEqual(len(r["results"]),1)
            self.call(1,path+"/act",dict(op="again",version=r["version"])).raise_for_status()
            mock.assert_not_called()

    def test_full_bot_matches(self):
        from rooms import deal,robot_turn,seat_game,bid,play
        for humans in (1,2):
            r=dict(humans=humans,points=[0]*3,results=[])
            deal(r)
            bid(r,3)
            for i in range(170):
                if r["stage"]=="finished":break
                if r["turn"]>=humans:
                    robot_turn(r,main.agent)
                else:
                    game=seat_game(r,r["turn"])
                    self.assertIsInstance(game,GameState)
                    self.assertFalse(hasattr(game,"hands"))
                    play(r,game.actions()[0])
            self.assertEqual(r["stage"],"finished")
            self.assertEqual(sum(r["points"]),0)

    def test_vision(self):
        try:
            font=ImageFont.truetype("arialbd.ttf",48)
        except OSError:
            font=ImageFont.truetype("DejaVuSans-Bold.ttf",48)
        im=Image.new("RGB",(1160,88),"white")
        draw=ImageDraw.Draw(im)
        for i,c in enumerate("3344556789TJQKA2"):
            draw.text((36+72*i,40),"10" if c=="T" else c,font=font,anchor="mm",
                      fill="red" if i%2 else "black")
        out=BytesIO()
        im.save(out,format="JPEG")
        result=self.client.post("/api/vision/scan",content=out.getvalue()).json()
        self.assertEqual(result["cards"],"3344556789TJQKA2")
        self.assertEqual(self.client.post("/api/vision/scan",content=b"bad").status_code,422)
        out=BytesIO()
        Image.new("RGB",(320,100),"green").save(out,format="PNG")
        self.assertTrue(recognize(out.getvalue())["empty"])
