"""The public SEO pages and their German copies are named in five places.

lib/routeLocale.js (LOCALISED_PATHS), App.jsx, nginx.conf, sitemap.xml and the prerender
list. A copy missing from any one of them is a page that 404s on a hard refresh, is
served as the empty shell, or is never submitted to search, and none of those fails a
build. This holds them together, and holds the dosha pages' food lists to the library.
"""
import re
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_CLIENT = _ROOT / "client"


def _localised():
    js = (_CLIENT / "src" / "lib" / "routeLocale.js").read_text()
    paths = re.findall(r"'(/[a-z-]+)'", re.search(r"LOCALISED_PATHS = \[(.*?)\]", js).group(1))
    langs = re.findall(r"'([a-z]{2})'", re.search(r"ROUTE_LANGS = \[(.*?)\]", js).group(1))
    assert paths and langs
    return [p for p in paths] + [f"/{l}{p}" for l in langs for p in paths]


def test_every_localised_page_is_routed_served_prerendered_and_in_the_sitemap():
    app = (_CLIENT / "src" / "App.jsx").read_text()
    nginx = (_CLIENT / "nginx.conf").read_text()
    sitemap = (_CLIENT / "public" / "sitemap.xml").read_text()
    prerender = (_CLIENT / "scripts" / "prerender.mjs").read_text()
    main = (_CLIENT / "src" / "main.jsx").read_text()
    regexes = [re.compile(m) for m in re.findall(r"location ~ (\^/\S+) \{", nginx)]
    exact = set(re.findall(r"location = (/\S*) \{", nginx))
    for path in _localised():
        assert f'<Route path="{path}"' in app, f"{path} not routed in App.jsx"
        assert path in exact or any(r.match(path) for r in regexes), f"{path} not served by nginx"
        assert f"<loc>https://ayuraai.in{path}</loc>" in sitemap, f"{path} not in sitemap.xml"
        assert f"path: '{path}'" in prerender, f"{path} not prerendered"
        assert f"'{path}':" in main, f"{path} not hydrated (main.jsx SNAPSHOT_ROUTES)"


def test_dosha_page_foods_match_the_library():
    r = subprocess.run([sys.executable, "scripts/build_dosha_page_foods.py", "--check"],
                       cwd=_ROOT / "server", capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_no_dosha_page_food_both_settles_and_aggravates_the_same_dosha():
    js = (_CLIENT / "src" / "pages" / "doshaPages" / "foods.generated.js").read_text()
    for dosha in ("vata", "pitta", "kapha"):
        block = js.split(f"  {dosha}: {{", 1)[1].split("\n  },", 1)[0]
        favour, reduce = block.split("reduce: [", 1)
        ids = lambda s: set(re.findall(r'id: "([^"]+)"', s))
        assert ids(favour) and ids(reduce)
        assert not ids(favour) & ids(reduce), dosha
