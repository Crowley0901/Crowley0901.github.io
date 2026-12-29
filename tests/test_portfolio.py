"""Smoke checks against the actual static portfolio and its bundled evidence."""
from pathlib import Path
from html.parser import HTMLParser
import http.server
import threading
import unittest
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]

class Markup(HTMLParser):
    def __init__(self):
        super().__init__();self.ids=[];self.links=[];self.images=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if "id" in a:self.ids.append(a["id"])
        if tag in ("a","link") and "href" in a:self.links.append(a["href"])
        if tag=="img":self.images.append(a)

class Portfolio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from functools import partial
        cls.server=http.server.ThreadingHTTPServer(("127.0.0.1",0),partial(http.server.SimpleHTTPRequestHandler,directory=ROOT))
        cls.url=f"http://127.0.0.1:{cls.server.server_port}/"
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.addClassCleanup(cls.server.server_close);cls.addClassCleanup(cls.server.shutdown)
        cls.pw=sync_playwright().start();cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch();cls.addClassCleanup(cls.browser.close)

    def test_local_links_and_evidence(self):
        m=Markup();m.feed((ROOT/"index.html").read_text())
        self.assertEqual(len(set(m.ids)),len(m.ids))
        for href in m.links:
            url=urlsplit(href)
            if not url.scheme and not url.netloc:
                if url.path:self.assertTrue((ROOT/url.path).is_file(),href)
                if url.fragment:self.assertIn(url.fragment,m.ids,href)
        self.assertEqual(len(m.images),3)
        for a in m.images:
            self.assertTrue(a.get("alt","").strip())
            self.assertTrue((ROOT/a["src"]).is_file(),a["src"])

    def test_layout_and_images_on_four_viewports(self):
        for width in (320,390,768,1440):
            with self.subTest(width=width):
                p=self.browser.new_page(viewport={"width":width,"height":900})
                try:
                    errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                    p.goto(self.url)
                    self.assertEqual(p.locator("h1").count(),1)
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                    for img in p.locator("img").all():
                        img.scroll_into_view_if_needed()
                        expect(img).to_be_visible()
                        expect(img).to_have_js_property("complete",True)
                        self.assertGreater(img.evaluate("el=>el.naturalWidth"),0)
                    for card in p.locator(".project").all():
                        self.assertTrue(card.evaluate("el=>el.scrollWidth<=el.clientWidth+1"))
                    self.assertFalse(errors)
                    if width in (390,1440):
                        target=ROOT/"screenshots";target.mkdir(exist_ok=True)
                        p.screenshot(path=str(target/f"portfolio-{width}.png"),full_page=True)
                finally:p.close()

    def test_keyboard_navigation_and_sections(self):
        p=self.browser.new_page(viewport={"width":390,"height":844},reduced_motion="reduce")
        try:
            p.goto(self.url)
            p.keyboard.press("Tab");expect(p.get_by_role("link",name="Skip to main content")).to_be_focused()
            p.keyboard.press("Enter");expect(p.locator("main")).to_be_focused()
            nav=p.get_by_role("navigation",name="Main navigation")
            for label,fragment in (("Projects","development"),("Integration","integration"),("Live demos","work"),("Experience","experience"),("Contact","contact")):
                nav.get_by_role("link",name=label,exact=True).click()
                expect(p).to_have_url(self.url+"#"+fragment)
            self.assertEqual(p.locator("a[target=_blank]:not([rel~=noopener])").count(),0)
        finally:p.close()
