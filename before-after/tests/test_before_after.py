"""Reference cases of the before/after: small sites with a known change, and what must be said of each.

    CHROME=<browser> PYTHON=<python with requirements.txt> python3 -m unittest discover -s before-after/tests
"""
import base64
import io
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent.parent
STYLE = ("<!DOCTYPE html><meta charset=utf-8><style>body{font:16px sans-serif;background:#fff}p{color:#5f5f5f}"
         "@media(prefers-color-scheme:dark){body{background:#222}}</style>")
LINES = "".join(f"<p>Ligne numéro {i} du texte</p>\n" for i in range(1, 81))
LONG = ("<style>i{display:block;height:700px;content-visibility:auto;color:#111}</style><a href='/long.html'>Long</a>"
        + "".join(f"<i>Carte {i}</i>\n" for i in range(1, 41)) + "<p style='position:fixed;bottom:0;margin:0'>Barre</p>")
PHONE = "<meta name=viewport content='width=device-width'>"
SVG = "<svg xmlns='http://www.w3.org/2000/svg' width='60' height='60'><rect width='60' height='60' fill='{}'/></svg>"
SITE = {
    "index.html": f"{STYLE}<h1>Titre</h1>\n{LINES}",
    "link.html": f"{STYLE}<a href='/c/'>Vers C</a>",
    "c/index.html": f"{STYLE}<p>Page C</p>",
    # The page opens on an anchor of itself: the same screen under another address.
    "anchor.html": f"{STYLE}<header style='position:sticky;top:0'>Tête</header><a href='/anchor.html#end'>Bas de page</a>{LINES}<p id=end>Bas</p>",
    "moves.html": f"{STYLE}<h1>Titre <b></b></h1><script>document.querySelector('b').textContent=Math.random()</script>",
    "long.html": STYLE + LONG,
    # Content that scrolls inside the page, not with it: a panel as high as the window, and a list of a fixed height.
    "panel.html": f"{STYLE}<style>body{{margin:0}}main{{height:100vh;overflow:auto}}</style><main>{LINES}<p id=end>Bas</p></main>",
    "list.html": f"{STYLE}<style>ul{{height:200px;overflow:auto}}</style><h1>Liste</h1><ul>{LINES}<li id=end>Bas</ul>",
    "dialog.html": f"{STYLE}{PHONE}<h1>Titre</h1><dialog open style='position:fixed;inset:0;height:80%;overflow:auto'>{LINES}<p id=end>Bas</p></dialog>",
    "tall.html": f"{STYLE}<section style='height:20000px'><p>Haut</p><p style='position:absolute;top:19000px'>Bas</p></section>",
    "one.html": f"{STYLE}<a href='/two.html'>Une autre page</a><b style='display:block;height:50px;background:#080'></b>",
    "two.html": f"{STYLE}<a href='/two.html'>Une autre page</a><b style='display:block;height:50px;background:#080'></b>",
    "many.html": STYLE + "".join(f"<a href='/m/{i}.html'>Page {i}</a> " for i in range(1, 11)),
    **{f"m/{i}.html": f"{STYLE}<link rel=stylesheet href=/m/shared.css><p>Page numéro {i}</p>" for i in range(1, 11)},
    "m/shared.css": "p{padding:1px}",
    "empty-attribute.html": f"{STYLE}<h1>Titre</h1><svg width=60 height=60><path d='M0 0L50 50' stroke=red stroke-dasharray='' /><path d='' /><polyline points='' transform='' /></svg><input placeholder='' value=''><img src='' alt=''>",
    "option.html": f"{STYLE}<h1>Titre</h1><select style='width:200px'><option>Nouveautés<option selected>Prix croissant</select>",
    "labels.html": f"{STYLE}<h1>Titre</h1><select style='width:200px'><option label='Prix croissant'>a</select><select multiple><optgroup label=Tri><option>Nom<option>Date</select>",
    "far-bar.html": f"{STYLE}<h1>Titre</h1><div style='height:200px;width:300px;overflow:auto'>{LINES}<div style='width:0;height:12px;background:red'></div></div>",
    "folded.html": f"{STYLE}<h1>Titre</h1><div style='height:0;overflow:hidden'>{LINES}</div><p>Suite</p>",
    # A block its script closes once laid out: Chrome keeps the places its content had, and reads none when it was never open.
    "closes.html": f"{STYLE}<h1>Titre</h1><details open><summary>Critères</summary><p>Contenu replié<ul><li>Point</ul></details><p>Suite</p>"
                   "<script>document.body.offsetHeight;document.querySelector('details').open=false</script>",
    "shown.html": f"{STYLE}<style>details::details-content{{content-visibility:visible}}</style><h1>Titre</h1><details><summary>Critères</summary><p>Contenu montré</p></details>",
    "contents.html": f"{STYLE}<style>details::details-content{{display:contents}}</style><h1>Titre</h1><details><summary>Critères</summary><p>Contenu montré</p></details>",
    "no-alt.html": f"{STYLE}<h1>Titre</h1><p>Avant <img src='' alt=''> après</p>",
    "fills.html": f"{STYLE}<h1>Titre</h1><div style='width:200px'><div style='width:0;height:12px;background:red'></div></div>",
    "full.html": f"{STYLE}<h1>Titre</h1><div style='width:200px'><div style='width:50%;height:12px;background:red'></div></div>",
    # A list its parent would cut if it grew, a card right under it, a menu that a new window size closes, a transition.
    "tight.html": (f"{STYLE}{PHONE}<style>*{{{{transition:all .3s}}}}.c{{{{height:300px;overflow:hidden}}}}.l{{{{height:100%;overflow:auto}}}}.l header{{{{position:sticky;top:0}}}}</style>"
                   f"<h1>Titre</h1><button onclick='m.hidden=false'>Menu</button><div id=m hidden>Choix</div><div class=c><div class=l><header>Tête</header>{LINES}<b id=end>Bas</b></div></div>"
                   "<div id=card style='height:90px;background:#080'>Carte</div><script>addEventListener('resize',()=>m.hidden=true)</script>").replace("{{", "{").replace("}}", "}"),
    "holder.html": f"{STYLE}<h1>Titre</h1><iframe src=/panel.html style='width:300px;height:200px'></iframe><x-l></x-l><script>customElements.define('x-l',class extends HTMLElement{{constructor(){{super();this.attachShadow({{mode:'open'}}).innerHTML=`<div style='height:200px;overflow:auto'><p style='height:900px'>Ombre</p><b id=low>Bas</b></div>`}}}})</script>",
    # Positions that snap, a list that starts from its end, a bar over the content, a frame that never loads.
    "snap.html": f"{STYLE}<h1>Titre</h1><div style='height:300px;overflow:auto;scroll-snap-type:y mandatory'>" + "".join(
        f"<p id=s{i} style='height:300px;margin:0;scroll-snap-align:start'>Vue {i}</p>" for i in range(6)) + "</div>",
    "chat.html": f"{STYLE}<h1>Titre</h1><div style='height:200px;overflow:auto;display:flex;flex-direction:column-reverse'>{LINES}<p id=end>Premier</p></div>",
    "bar.html": f"{STYLE}<h1>Titre</h1><main style='height:300px;overflow:auto'><b style='position:fixed;top:60px;height:80px;width:100%;background:#fff'>Barre</b>"
                + "".join(f"<p id=l{i}>Rang {i}</p>" for i in range(40)) + "</main>",
    "lazy.html": f"{STYLE}<h1>Titre</h1><div style='height:9000px'>Haut</div><iframe loading=lazy src=/c/></iframe>",
    # A list in a panel too small for it, and a menu that closes as soon as anything scrolls: no picture can show their end.
    "small.html": f"{STYLE}<h1>Titre</h1><div style='height:150px;overflow:auto'><p style='height:300px'>Haut</p><ul style='height:400px;overflow:auto'>{LINES}<li id=end>Bas</ul></div>",
    "menu.html": f"{STYLE}<h1>Titre</h1><div style='height:100px;overflow:auto'>{LINES}</div><ul id=m style='height:100px;overflow:auto'>{LINES}<li id=end>Bas</ul>"
                 "<script>addEventListener('scroll',()=>{m.hidden=true},true)</script><style>[hidden]{display:none}</style>",
    "bullets.html": f"{STYLE}<style>html{{background:#fff}}body{{background:none}}.s ::marker{{content:'＋ ';color:green}}</style><h1>Titre</h1><ul class=s><li>Un\n<li>Deux</ul><ol><li>Un\n<li>Deux\n<li>Trois</ol>",
    "broken.html": f"{STYLE}<h1>Titre</h1><script>throw new Error('at ' + location.href)</script>",
    "dead.html": f"{STYLE}<h1>Titre</h1><a href=/nowhere.html>Rien</a> <a href=/only.html>Image</a>",
    "only.html": "<!DOCTYPE html><img src=/o.svg>",
    "o.svg": SVG.format("teal"),
    "drawer.html": f"{STYLE}{PHONE}<h1>Titre</h1>{LINES}<aside style='position:fixed;top:0;left:100%;width:300px;height:100%'>Réglages</aside>",
    "wide.html": f"{STYLE}<div style='overflow-x:auto;width:300px'><div style='width:2000px;height:50px;position:relative'><b id=far style='position:absolute;left:1800px'>Loin à droite</b></div></div>",
    "to-panel.html": f"{STYLE}<a href='/panel.html'>Vers le panneau</a>",
    "late.html": f"{STYLE}<header style='position:sticky;top:0'>Tête</header>{LINES}<p id=end>Bas</p><script>setTimeout(()=>scrollTo(0,9e9),400);addEventListener('resize',()=>scrollBy(0,300));matchMedia('(min-width:300px)').onchange=()=>{{document.body.style.background='red'}}</script>",
    "strict.html": "<!DOCTYPE html><meta charset=utf-8><h1>Titre</h1><p>Une page à la règle de sécurité stricte</p>",
    "hour.html": "<!DOCTYPE html><meta charset=utf-8><h1>Titre</h1><p>Il est <b>HOUR</b></p>",
    "colour.html": f"{STYLE}<a href='#red'>Rouge</a><b id=g style='display:block;height:50px'></b><script>onhashchange=onload=()=>{{if(location.hash)g.style.background='#abc'}}</script>",
    "clock.html": f"{STYLE}<h1>Titre</h1><p id=t></p><script>t.textContent = new Date().toISOString() + ready</script>",
    # What a change of look can be without a word of text: each case changes one of these beside the title.
    "mix.html": f"""{STYLE}{PHONE}<style>@font-face{{font-family:F;src:url(/f.woff2)}}.g{{display:grid;grid-template-columns:repeat(3,1fr)}}.m{{display:flex}}.b::before{{content:'*';color:red}}
input::placeholder{{color:gray}}.bg{{height:40px;background-image:url(/bg.svg)}}.f{{font-family:F}}</style><h1>Titre</h1><p class=f>Police</p><img src=/i.svg width=60 height=60><div class=bg></div>
<svg width=90 height=20><defs><linearGradient id=G><stop stop-color=red /><stop offset=1 stop-color=blue /></linearGradient></defs><rect width=40 height=20 fill="url(#G)" /><path d="M50 2L80 18" stroke=black /></svg>
<canvas id=c width=40 height=40></canvas><p class=b>Puce</p><input placeholder=Nom><input type=checkbox><select><option>Un<option>Deux</select><div class=g><p>A<p>B<p>C</div><div class=m><a>Un</a><a>Deux</a><a>Trois</a></div>
<p class=t>Aligné</p><p class=n>Recouvert</p><p class=o>Voisin</p><div class=h style="height:100px;background:#dde">Bloc</div><div class=k style="height:60px;overflow:hidden"><p>Ligne<br>coupée<br>ici<br>fin</p></div>
<div style="opacity:0">Caché</div><x-c></x-c><p>Fin</p><script>var x=c.getContext('2d');x.fillStyle='red';x.fillRect(0,0,40,40);
customElements.define('x-c',class extends HTMLElement{{constructor(){{super();const r=this.attachShadow({{mode:'closed'}});r.innerHTML='<canvas width=50 height=50></canvas>';
const y=r.firstChild.getContext('2d');y.fillStyle='green';y.fillRect(0,0,50,50)}}}})</script>""",
    "i.svg": SVG.format("teal"), "bg.svg": SVG.format("gold"), "f.woff2": "police 1", "to-mix.html": f"{STYLE}<a href='/mix.html'>Vers le mélange</a>",
    # A bar stuck to the bottom of the window, over a long page.
    "stuck.html": f"{STYLE}{PHONE}{LINES}<nav style='position:sticky;bottom:0;background:#000;color:#fff;height:60px'>Barre</nav>",
    "to-long.html": f"{STYLE}<a href='/long.html'>Vers la page longue</a>",
}
TITLE = "<h1>Titre"
DOWN = ("exec python3 -u -c \"import http.server as h, os; code = 503 if os.path.exists('site/two.html') else 200; os.chdir('site')\n"
        "class H(h.SimpleHTTPRequestHandler):\n def do_GET(self):\n  self.send_response(code); self.end_headers(); self.wfile.write(b'<p>Une page servie')\n"
        "s = h.ThreadingHTTPServer(('127.0.0.1', 0), H); print('http://127.0.0.1:%d' % s.server_port); s.serve_forever()\"")
SERVER = ("exec python3 -u -c \"import http.server as h, os; os.chdir('site'); s = h.ThreadingHTTPServer(('127.0.0.1', 0), "
          "h.SimpleHTTPRequestHandler); print('http://127.0.0.1:%d' % s.server_port); s.serve_forever()\"")
# A page that refuses what is added to it, and an hour that the server writes, another one at each reading.
STRICT = SERVER.replace("h.SimpleHTTPRequestHandler)", "H)").replace("os.chdir('site');", "os.chdir('site')\nclass H(h.SimpleHTTPRequestHandler):\n def end_headers(self): self.send_header("
                                                                                      "'Content-Security-Policy', chr(34) + 'x' + chr(34)); super().end_headers()\n").replace("\n s = ", "\ns = ").replace(
    "chr(34) + 'x' + chr(34)", "'default-src *; style-src http:; script-src http:'")
HOUR = ("exec python3 -u -c \"import http.server as h, time\nclass H(h.BaseHTTPRequestHandler):\n def do_GET(self):\n  self.send_response(200); self.send_header('content-type', 'text/html'); self.end_headers()\n"
        "  self.wfile.write(open('site/hour.html').read().replace('HOUR', str(time.time_ns())).encode())\ns = h.ThreadingHTTPServer(('127.0.0.1', 0), H); "
        "print('http://127.0.0.1:%d' % s.server_port); s.serve_forever()\"")
# name: (page, {file: (old, new)}, expected exit code, expected text, more settings)
CASES = {
    "a block closed after or before it was laid out": ("closes.html", {"closes.html": ("<details open>", "<details>")}, 1, r" 0 vue\(s\) changée[^$]*aucun écran comparé ne change", ""),
    "a closed block whose style shows what it holds": ("shown.html", {"shown.html": ("Contenu", "Texte")}, 0, "ordinateur : 1 changement", ""),
    "a closed block whose display shows what it holds": ("contents.html", {"contents.html": ("Contenu", "Texte")}, 0, "ordinateur : 1 changement", ""),
    "a block that opens": ("closes.html", {"closes.html": (".open=false", ".open=true")}, 0, "ordinateur : 1 changement", ""),
    "the title of a closed block": ("closes.html", {"closes.html": ("Critères", "Règles")}, 0, "ordinateur : 1 changement", ""),
    "same": ("", {}, 0, r" 0 vue\(s\) changée", ""),
    "background": ("", {"index.html": ("background:#fff", "background:#ebebeb")}, 0, "ordinateur : 1 changement", ""),
    "grey text": ("", {"index.html": ("#5f5f5f", "#767676")}, 0, "ordinateur : 1 changement", ""),
    "dark theme only": ("", {"index.html": ("#222", "#333")}, 0, r" 1 vue\(s\)[^$]*thème sombre : 1 changement", ""),
    "shifted content": ("", {"index.html": ("<h1>Titre</h1>", "<h1>Titre</h1><p>Ajout</p>")}, 0, "ordinateur : 1 changement", ""),
    "new script error": ("", {"index.html": (TITLE, "<script>throw new Error('boum')</script>" + TITLE)}, 1, "erreur de script.*boum", ""),
    "missing address": ("nothing.html", {}, 1, "NON COMPARÉ : adresse", ""),
    "preparation fails": ("", {}, 1, "NON COMPARÉ : préparation", "prepare: 'echo panne; exit 3',"),
    "server fails": ("", {}, 1, "NON COMPARÉ : serveur arrêté", "serve: 'exit 4',"),
    "server command": ("", {"index.html": (TITLE, "<h1>Autre")}, 0, "ordinateur : 1 changement",
                       f"serve: {json.dumps(SERVER)},"),
    "forgotten screen": ("", {"new/index.html": ("", "<p>Page cachée</p>")}, 1, "À VÉRIFIER", ""),
    "screen found by a link": ("link.html", {"c/index.html": ("Page C", "Page C changée")}, 0, "trouvé seul « c/ » · ordinateur : 1 changement", ""),
    "anchor counted once": ("anchor.html", {"anchor.html": ("numéro 40 ", "numéro quarante ")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;", ""),
    "moves and changes": ("moves.html", {"moves.html": (TITLE, "<h1>Titre neuf")}, 0, r"ordinateur : 1 changement\(s\)(, 1 déplacement\(s\))? ; 1 texte\(s\) qui change", ""),
    "end of a long page": ("long.html", {"long.html": ("Carte 39", "Carte modifiée")}, 0, "ordinateur : 1 changement", ""),
    "long page found by a link": ("to-long.html", {"long.html": ("#111", "#444")}, 0, "trouvé seul « long.html » · ordinateur : 1 changement", ""),
    "conflict": ("", {"index.html": (TITLE, "<h1>Conflit")}, 1, "conflit", ""),
    "late branch": ("", {"index.html": ("numéro 80 ", "numéro quatre-vingts ")}, 0, "ordinateur : 1 changement", ""),
    "new page": ("n/", {"n/index.html": ("", "<!DOCTYPE html><p>Page neuve</p>")}, 0, r" 3 vue\(s\)[^$]*v · ordinateur : écran neuf\n", ""),
    "new page found by a link": ("link.html", {"link.html": ("</a>", "</a> <a href='/n/'>N</a>"), "n/index.html": ("", "<!DOCTYPE html><p>Page neuve</p>")},
                                 0, "trouvé seul « n/ » · téléphone : écran neuf", ""),
    "new window": ("", {"index.html": (TITLE, "<button onclick=\"this.textContent='Ouvert'\">Ouvrir</button>" + TITLE)}, 1,
                   "ordinateur : après seul ; pas d'avant : .*Timeout",
                   "views: [{ name: 'v', url: '', steps: (page) => page.click('button', { timeout: 1500 }) }],"),
    "address gone": ("c/", {"c/index.html": None}, 1, "NON COMPARÉ : adresse c/ : 404", ""),
    "phone only, beside another change": ("link.html", {"link.html": ("Vers C", "Vers la C"), "c/index.html": ("<style>", "<meta name=viewport content='width=device-width'><style>")},
                                          0, "trouvé seul « c/ » · téléphone : 1 déplacement", ""),
    "beyond the height compared": ("long.html", {"long.html": ("<style>", "<style>i:nth-of-type(2),i:nth-of-type(39){background:#eee}")}, 1,
                                   "images sur 9000 px", "maxHeight: 9000,"),
    "preparation left out of releases": ("", {"index.html": (TITLE, "<h1>Autre")}, 0, "ordinateur : 1 changement", "prepare: 'sh dev/build.sh',"),
    "two screens of one name": ("", {}, 1, "NON COMPARÉ : deux écrans portent le nom « v »", "views: [{ name: 'v', url: '' }, { name: 'v', url: 'c/' }],"),
    "end of a panel that scrolls": ("panel.html", {"panel.html": ("<p id=end>", "<p id=end style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue[^$]*v · téléphone : 1 hors de vue", ""),
    "text added at the end of a panel": ("panel.html", {"panel.html": ("Bas", "Bas neuf")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;[^$]*1 hors de vue", ""),
    "end of a list its parent cuts": ("tight.html", {"tight.html": ("<b id=end>", "<b id=end style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "card under a list": ("tight.html", {"tight.html": ("#080", "#800")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;[^$]*v · ordinateur : 1 changement", ""),
    "menu opened above a list": ("", {"tight.html": ("Choix", "Autre choix")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;[^$]*v · ordinateur : 1 changement",
                                 "views: [{ name: 'v', url: 'tight.html', steps: (page) => page.click('button') }],"),
    "end of a frame": ("holder.html", {"panel.html": ("<p id=end>", "<p id=end style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "end of a component": ("holder.html", {"holder.html": ("<b id=low>", "<b id=low style=background:red>")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "end of a wide table": ("wide.html", {"wide.html": ("<b id=far style='", "<b id=far style='background:red;")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "panel of a page found by a link": ("to-panel.html", {"panel.html": ("<p id=end>", "<p id=end style='background:red'>")}, 0, "« panel.html » · ordinateur : 1 hors de vue", ""),
    "positions that snap": ("snap.html", {"snap.html": ("id=s4 style='", "id=s4 style='background:red;")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "list that starts from its end": ("chat.html", {"chat.html": ("<p id=end>", "<p id=end style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "row under a bar": ("bar.html", {"bar.html": ("<p id=l9>", "<p id=l9 style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "frame that never loads": ("lazy.html", {"lazy.html": (TITLE, "<h1>Autre")}, 0, r"ordinateur : 1 changement\(s\)\n", ""),
    "end of a list out of reach": ("small.html", {"small.html": ("<li id=end>", "<li id=end style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue", ""),
    "menu that closes when the page scrolls": ("menu.html", {"menu.html": ("<li id=end>", "<li id=end style='background:red'>")}, 1, "v · ordinateur : identique ; 1 changement.s. hors de vue, non montré", ""),
    "part under another name": ("list.html", {"list.html": ("<ul>", "<ul class=x9f>"), "index.html": (TITLE, "<h1>Autre")}, 1, r"À VÉRIFIER[^$]*v · ordinateur : identique\n", ""),
    "part that starts to scroll": ("list.html", {"list.html": ("<h1>Liste</h1>", "<h1>Liste</h1><ol style='height:90px;overflow:auto'><li style='height:400px'>Neuf</ol>")}, 0,
                                   "v · ordinateur : 1 changement", ""),
    "part that no longer scrolls": ("list.html", {"list.html": ("overflow:auto", "overflow:hidden")}, 0, "v · ordinateur : 1 changement", ""),
    "page that scrolls late": ("late.html", {"late.html": ("numéro 40 ", "numéro quarante ")}, 0, r"v · ordinateur : 1 changement\(s\)\n", "wait: 390,"),
    "other drawing at another anchor": ("colour.html", {"colour.html": ("#abc", "#cba")}, 0, "trouvé seul « colour.html#red » · ordinateur : 1 changement", ""),
    "error text with an emoji": ("", {"index.html": (TITLE, "<script>throw new Error('" + "a" * 159 + "😀 fin')</script>" + TITLE)}, 1, "erreur de script", ""),
    "second server refused": ("", {"index.html": (TITLE, "<h1>Autre")}, 0, "ordinateur : 1 changement[^$]*le second démarrage a échoué", f"serve: {json.dumps('mkdir lock && ' + SERVER)},"),
    "end of a list that scrolls": ("list.html", {"list.html": ("<li id=end>", "<li id=end style='background:red'>")}, 0, "v · ordinateur : 1 hors de vue[^$]*téléphone : 1 hors de vue", ""),
    "end of a window that scrolls": ("", {"dialog.html": ("<p id=end>", "<p id=end style='background:red'>")}, 0, "ordinateur : 1 hors de vue[^$]*téléphone : 1 hors de vue",
                                     "views: [{ name: 'v', url: 'dialog.html', element: 'dialog' }],"),
    "very high element": ("", {"tall.html": ("Bas", "Fin")}, 0, "ordinateur : 1 changement", "views: [{ name: 'v', url: 'tall.html', element: 'section' }],"),
    "same text, other colour": ("one.html", {"two.html": ("#080", "#800")}, 0, "trouvé seul « two.html » · ordinateur : 1 changement", ""),
    "base in error": ("one.html", {"two.html": None}, 1, "ordinateur : après seul ; pas d'avant : adresse one.html : 503", f"serve: {json.dumps(DOWN)},"),
    "more screens than shown": ("many.html", {"m/shared.css": ("1px", "9px")}, 1, r"non montrés : m/\d+.html, m/\d+.html\n[^$]*« m/\d.html » · téléphone : 1 (changement|déplacement)", ""),
    "links left aside": ("many.html", {"many.html": ("Page 1<", "Page une<")}, 1, r"Liens non suivis : 5 sur 8\n[^$]*3 lus sur 8 liens", r"ignore: /m\/(9|10)/, limit: 3,"),
    "time and page prepared": ("clock.html", {"clock.html": (TITLE, "<h1>Autre")}, 0, r"ordinateur : 1 changement\(s\)\n",
                               "time: '2026-01-02T03:04:05Z', beforePage: (page) => page.addInitScript(() => { window.ready = ' ok'; }),"),
    "page that refuses added styles": ("strict.html", {"strict.html": ("Titre", "Autre titre")}, 0, r"v · ordinateur : 1 changement\(s\)\n", f"serve: {json.dumps(STRICT)},"),
    "hour of the server": ("", {"hour.html": ("Titre", "Autre titre")}, 0, r"ordinateur : 1 changement\(s\) ; 1 texte\(s\) qui change", f"serve: {json.dumps(HOUR)},"),
    "hour in another colour": ("", {"hour.html": ("<b>", "<b style='color:red'>")}, 0, r"ordinateur : 1 changement\(s\) ;", f"serve: {json.dumps(HOUR)},"),
    "text under a stuck bar": ("stuck.html", {"stuck.html": ("numéro 15 ", "numéro quinze ")}, 0, "téléphone : 1 changement", ""),
    "screen gone": ("link.html", {"link.html": ("Vers C", "Vers la C"), "c/index.html": None}, 1, "trouvé seul « c/ » · ordinateur : NON COMPARÉ : adresse c/ : 404", ""),
    "out of time": ("", {"index.html": (TITLE, "<h1>Autre")}, 1, "NON COMPARÉ : temps dépassé", "wait: 9000,"),
    "list bullets": ("bullets.html", {"bullets.html": ("content:'＋ ';color:green", "content:'✓ ';color:purple")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;", ""),
    "list renumbered": ("bullets.html", {"bullets.html": ("<ol>", "<ol start=5>")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;", ""),
    "line added to a numbered list": ("bullets.html", {"bullets.html": ("<ol>", "<ol><li>Zéro\n")}, 0, r"ordinateur : 1 changement\(s\)\n", ""),
    "background of the whole page": ("bullets.html", {"bullets.html": ("html{background:#fff}", "html{background:#e8f0ff}")}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;", ""),
    "place where a scroll stops": ("bullets.html", {"bullets.html": [("html{background:#fff}", "html{background:#fff;scroll-padding-top:90px;scroll-behavior:smooth}"), (TITLE, "<h1>Autre")]}, 0, r"ordinateur : 1 changement\(s\)\n", ""),
    "same error on another port": ("broken.html", {"broken.html": (TITLE, "<h1>Autre")}, 0, r"ordinateur : 1 changement\(s\)\n", ""),
    "pages that nothing compares": ("dead.html", {"o.svg": ("teal", "red"), "dead.html": (TITLE, "<h1>Autre")}, 1, r"Écrans trouvés seuls : NON COMPARÉ : 1 \(only.html\)\n[^$]*Liens sans page : nowhere.html", ""),
    "script error on a screen found by a link": ("link.html", {"c/index.html": ("</style>", "</style><script>throw new Error('boum')</script>")}, 1, "trouvé seul « c/ » · ordinateur : identique ; erreur de script.*boum|trouvé seul « c/ » · ordinateur : erreur de script.*boum", ""),
    "closed panel out of the screen": ("drawer.html", {"drawer.html": [("Réglages", "Options"), (TITLE, "<h1>Autre")]}, 0, r"ordinateur : 1 changement\(s\) ; 1 changement\(s\) dans ce qui ne se voit pas : « Options »", ""),
    "new block of two boxes": ("", {"index.html": ("<p>Ligne numéro 1 ", "<div><div style='height:40px;background:#080'></div></div><p>Ligne numéro 1 ")}, 0, r"ordinateur : 1 changement\(s\)\n", ""),
    "hostile text": ("", {"index.html": (TITLE, "<h1>&lt;/script>&lt;img src=x onerror=alert(1)>")}, 0, "ordinateur : 1 changement", ""),
}
# Beside a changed title, what else changes on the page of all looks, and the frames it takes: (file, before, after).
LOOKS = {
    "picture under the same name": ("i.svg", "teal", "red"), "background under the same name": ("bg.svg", "gold", "red"), "gradient": ("mix.html", "stop-color=blue", "stop-color=lime"),
    "line of a drawing": ("mix.html", "M50 2L80 18", "M50 18L80 2"), "canvas": ("mix.html", "x.fillStyle='red'", "x.fillStyle='blue'"), "canvas nobody can read": ("mix.html", "'green'", "'purple'"),
    "pseudo-element": ("mix.html", "'*';color:red", "'*';color:blue"), "placeholder": ("mix.html", "placeholder=Nom", "placeholder=Prénom"),
    "colour of the placeholder": ("mix.html", "color:gray", "color:#558"), "ticked box": ("mix.html", "type=checkbox", "type=checkbox checked"), "choice of a list": ("mix.html", "<option>Deux", "<option selected>Deux"),
    "columns": ("mix.html", "repeat(3,1fr)", "1fr"), "order of a menu": ("mix.html", ".m{display:flex}", ".m{display:flex;flex-direction:row-reverse}"), "text on the right": ("mix.html", "<p class=t>", "<p class=t style=text-align:right>"),
    "cover": ("mix.html", "<p class=o>", "<p class=o style=margin-top:-40px>"), "margin": ("mix.html", "<p class=n>", "<p class=n style=margin-top:50px>"), "height": ("mix.html", "height:100px", "height:600px"),
    "stretched picture": ("mix.html", "width=60 height=60>", "width=60 height=120>"), "cut content": ("mix.html", "height:60px;overflow", "height:30px;overflow"),
}
for look, (file, old, new) in LOOKS.items():
    title = {} if file == "mix.html" else {"mix.html": ("Titre", "Titres")}
    edit = (old, new) if title else [(old, new), ("Titre", "Titres")]
    CASES[f"look: {look}"] = ("mix.html", {file: edit, **title}, 0, r" 3 vue\(s\) changée\(s\) sur 3 ;", "")
CASES["columns on a screen found by a link"] = ("to-mix.html", {"mix.html": ("repeat(3,1fr)", "1fr")}, 0, r"trouvé seul « mix.html » · ordinateur : \d changement|trouvé seul « mix.html » · ordinateur : \d déplacement", "")
CASES["font under the same name"] = ("mix.html", {"f.woff2": ("1", "2")}, 0, "ordinateur : 1 déplacement.*police changée : f.woff2", "")
CASES["an empty attribute in a drawing"] = ("empty-attribute.html", {"empty-attribute.html": (TITLE, "<h1>Autre")}, 0, "ordinateur : 1 changement", "")
CASES["another option of a list"] = ("option.html", {"option.html": ("Prix croissant", "Prix montant")}, 0, r" 3 vue\(s\) changée", "")
CASES["label of an option"] = ("labels.html", {"labels.html": ("Prix croissant", "Prix montant")}, 0, r" 3 vue\(s\) changée", "")
CASES["text hidden by the label of an option"] = ("labels.html", {"labels.html": (">a<", ">b<")}, 1, r"À VÉRIFIER[^$]*v · ordinateur : identique\n", "")
CASES["option not chosen of an open list"] = ("labels.html", {"labels.html": ("Date", "Jour")}, 0, r" 3 vue\(s\) changée", "")
CASES["name of a group of options"] = ("labels.html", {"labels.html": ("label=Tri", "label=Ordre")}, 0, r" 3 vue\(s\) changée", "")
CASES["an option written on several lines"] = ("option.html", {"option.html": ("Prix croissant", "\n Prix\n croissant\n")}, 1, r"À VÉRIFIER[^$]*v · ordinateur : identique\n", "")
CASES["a bar that fills further in a list"] = ("far-bar.html", {"far-bar.html": ("width:0", "width:50%")}, 0, r"(?s)\A(?!.*non montré).* 3 vue\(s\) changée", "")
CASES["a block that unfolds"] = ("folded.html", {"folded.html": ("height:0", "height:auto")}, 0, r" 3 vue\(s\) changée", "")
CASES["from nothing to something"] = ("no-alt.html", {"no-alt.html": ("alt=''", "alt='Photo'")}, 0, r" 3 vue\(s\) changée", "")
CASES["a bar that fills"] = ("fills.html", {"fills.html": ("width:0", "width:50%")}, 0, r" 3 vue\(s\) changée", "")
CASES["a bar that empties"] = ("full.html", {"full.html": ("width:50%", "width:0")}, 0, r" 3 vue\(s\) changée", "")
CASES["text nobody sees"] = ("mix.html", {"mix.html": ("Caché", "Masqué")}, 1, "À VÉRIFIER[^$]*identique ; .*ne se voit pas : « Masqué »", "")
# Settings a person may keep in git, which must not change what is read from it.
PERSON = {**os.environ, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "color.ui", "GIT_CONFIG_VALUE_0": "always",
          "GIT_CONFIG_KEY_1": "diff.external", "GIT_CONFIG_VALUE_1": "true"}
ON_NEW_MAIN = ("conflict", "late branch")  # compared to a base that moved after the branch started


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class LockHeader(unittest.TestCase):
    def test_renovate_can_read_and_raise_it(self):
        """Renovate reads the command of the header: options with an equal sign only, and no fixed date, which would hide
        every later version; the shared preset leaves these files to that reader alone (GH-139)."""
        command = (HERE / "requirements.txt").read_text(encoding="utf-8").splitlines()[1]
        self.assertIn(" --python-version=", command)
        self.assertIn(" --output-file=before-after/requirements.txt", command)
        self.assertNotIn("--exclude-newer", command)


class Reference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = pathlib.Path(folder.name)
        cls.repo = cls.root / "repo"
        site = cls.repo / "site"
        for name, text in SITE.items():
            (site / name).parent.mkdir(parents=True, exist_ok=True)
            (site / name).write_text(text)
        (cls.repo / "VERSION").write_text("1\n")
        (cls.repo / ".gitattributes").write_text("/dev export-ignore\n")
        (cls.repo / "dev").mkdir()
        (cls.repo / "dev" / "build.sh").write_text("exit 0\n")
        git(cls.root, "init", "-q", "-b", "main", "repo")
        git(cls.repo, "add", ".")
        git(cls.repo, "commit", "-qm", "base")
        git(cls.repo, "tag", "base")
        for i, (name, (_, edits, *_rest)) in enumerate(CASES.items()):
            git(cls.repo, "checkout", "-q", "-b", f"case{i}", "base")
            for file, edit in edits.items():
                path = site / file
                if edit is None:
                    path.unlink()
                    continue
                path.parent.mkdir(exist_ok=True)
                text = path.read_text() if path.exists() else ""
                for old, new in edit if isinstance(edit, list) else [edit]:
                    assert old in text, (name, old)
                    text = text.replace(old, new, 1)
                path.write_text(text)
            git(cls.repo, "add", ".")
            git(cls.repo, "commit", "-qm", name, "--allow-empty")
        git(cls.repo, "checkout", "-q", "-B", "main", "base")
        (site / "index.html").write_text(SITE["index.html"].replace(TITLE, "<h1>Autre titre"))
        git(cls.repo, "commit", "-qam", "main moves")
        with ThreadPoolExecutor(4) as pool:
            cls.results = dict(zip(CASES, pool.map(cls.compare, range(len(CASES)), CASES)))

    @classmethod
    def compare(cls, i, name):
        url, _, _, _, more = CASES[name]
        settings = cls.root / f"case{i}.mjs"
        settings.write_text(f"export default {{ title: 'Essai', root: 'site', wait: 100, paths: ['site'], views: [{{ name: 'v', url: '{url}' }}], {more} }};")
        done = subprocess.run(["node", HERE / "compare.mjs", cls.repo, "main" if name in ON_NEW_MAIN else "base", f"case{i}", settings,
                               cls.root / f"out{i}"], capture_output=True, text=True, timeout=300,
                              env={**PERSON, "BEFORE_AFTER_MINUTES": "0.1"} if name == "out of time" else PERSON)
        return done.returncode, done.stdout + done.stderr, cls.root / f"out{i}", settings

    def test_reference_cases(self):
        for name, (_, _, code, expected, _) in CASES.items():
            with self.subTest(name):
                got, text, *_ = self.results[name]
                self.assertRegex(text, expected)
                self.assertEqual(got, code, text)

    def views(self, name):
        return json.loads(re.search(r'id="d">(.*?)</script>', (self.results[name][2] / "page.html").read_text(), re.S)[1])

    def test_each_look_has_its_own_frame(self):
        for name in LOOKS:
            for view in self.views(f"look: {name}"):
                with self.subTest(name, profile=view["p"]):
                    title = [f for f in view["fb"] if f[1] < 70]
                    others = [f for side in ("fa", "fb") for f in view[side] if f[1] >= 70]
                    self.assertTrue(title and others, view["fb"])

    def test_one_added_line_is_one_small_frame(self):
        for view in self.views("shifted content"):
            self.assertEqual(len(view["fb"]), 1)
            left, top, right, bottom = view["fb"][0][:4]
            self.assertLess((right - left) * (bottom - top), 0.1 * view["w"] * view["hb"])

    def test_a_block_that_unfolds_is_framed_whole(self):
        for view in self.views("a block that unfolds"):
            self.assertGreater(max(bottom - top for _, top, _, bottom, *_ in view["fb"]), 100, view["fb"])

    def test_the_stuck_bar_goes_to_its_place(self):
        """The text it covered in the middle of the page is framed where it stands, and shows: the frame is on the line."""
        view = next(v for v in self.views("text under a stuck bar") if v["p"] == "phone")
        self.assertLess(view["fb"][0][3], view["hb"] - 60)
        picture = Image.open(io.BytesIO(base64.b64decode(view["B"][0][0].split(",")[1]))).convert("L")
        left, top, right, bottom = (2 * v for v in view["fb"][0][:4])
        self.assertGreater(sum(picture.crop((left, top, right, bottom)).get_flattened_data()) / ((right - left) * (bottom - top)), 180)

    def test_the_whole_page_is_in_the_page(self):
        out = self.results["end of a long page"][2]
        view = next(v for v in self.views("end of a long page") if v["p"] == "desktop")
        height = json.loads((out / "captures.json").read_text())["captures"][0]["before"]["height"]
        self.assertGreater(height, 20000)
        self.assertEqual(sum(h for _, h in view["A"]), height)
        self.assertTrue(all(base64.b64decode(u.split(",")[1])[8:12] == b"WEBP" for u, _ in view["A"]))

    def test_a_failure_leaves_a_page(self):
        for name in ("conflict", "preparation fails", "server fails"):
            with self.subTest(name):
                self.assertIn("NON COMPARÉ", (self.results[name][2] / "page.html").read_text())

    def test_the_page_works_in_a_browser(self):
        """Opened on a computer and on a phone, every page written answers: no script error, no overflow, buttons for a finger."""
        names = ("forgotten screen", "new script error", "missing address", "conflict", "same", "shifted content", "end of a list that scrolls", "new page", "hostile text")
        script = """import { chromium } from './node_modules/playwright-core/index.mjs';
        const browser = await chromium.launch({ executablePath: process.env.CHROME }), said = [];
        for (const file of process.argv.slice(1)) for (const phone of [false, true]) {
          const page = await browser.newPage(phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : { viewport: { width: 1400, height: 900 } });
          const errors = [];
          page.on('pageerror', (e) => errors.push(e.message));
          await page.goto('file://' + file);
          for (const b of await page.locator('header button:visible').all()) { await b.click(); await b.click(); }
          const n = await page.locator('#ec option').count();
          for (let i = 0; i < n; i++) { await page.selectOption('#ec', { index: i }); await page.click('#su'); }
          said.push(await page.evaluate((e) => ({ errors: e, wide: document.documentElement.scrollWidth - innerWidth, screens: document.querySelectorAll('#ec option').length,
            pictures: document.querySelectorAll('main img').length, small: [...document.querySelectorAll('button,select,summary')].filter((b) => b.checkVisibility() && b.getBoundingClientRect().height < 44).length,
            text: document.body.innerText.length }), errors));
          await page.close();
        }
        console.log(JSON.stringify(said)); await browser.close();"""
        done = subprocess.run(["node", "--input-type=module", "-e", script, *(self.results[n][2] / "page.html" for n in names)], capture_output=True, text=True, cwd=HERE, check=True)
        for i, said in enumerate(json.loads(done.stdout)):
            name = names[i // 2]
            with self.subTest(name, phone=bool(i % 2)):
                self.assertEqual((said["errors"], max(0, said["wide"]), said["small"]), ([], 0, 0))
                self.assertGreater(said["text"], 20)
                shows = name in ("shifted content", "end of a list that scrolls", "new page", "hostile text")
                self.assertEqual((said["screens"] > 0, said["pictures"] > 0), (shows, shows))

    def test_a_scroll_stop_frames_nothing(self):
        for view in self.views("place where a scroll stops"):
            self.assertLess(view["fb"][0][3], 80)

    def test_what_is_out_of_view_comes_first(self):
        first, whole = [v for v in self.views("end of a list that scrolls") if v["p"] == "phone"]
        self.assertIn("amené à l'écran", first["t"])
        self.assertTrue(first["fb"])
        self.assertIn("voir « amené à l'écran »", whole["n"])

    def test_the_bullet_is_in_the_frame(self):
        view = next(v for v in self.views("list bullets") if v["p"] == "desktop")
        self.assertLess(view["fb"][0][0], 45)

    def test_nothing_compared_is_not_nothing_changed(self):
        page = (self.results["missing address"][2] / "page.html").read_text()
        self.assertNotIn("Aucune vue changée", page)
        self.assertIn("Rien à montrer", page)

    def test_no_server_left_behind(self):
        left = subprocess.run(["pgrep", "-f", "h.ThreadingHTTPServer"], capture_output=True, text=True).stdout.split()
        self.assertEqual(left, [])

    def test_the_answer_of_touched_in_the_workflow(self):
        """The step of the workflow: a settings file that prints, or fails, never breaks the output nor reads as a no."""
        workflow = (HERE.parent / ".github" / "workflows" / "before-after.yml").read_text()
        step = workflow.split("id: touched")[1].split("run: |\n")[1].split("      - name:")[0]
        for says, want in (("echo yes", "any=yes"), ("echo no", "any=no"), ("echo hello; echo yes", "any=yes"), ("echo hello; echo no", "any=no"),
                           ("exit 1", "any=yes"), ("echo no more", "any=yes")):
            with self.subTest(says), tempfile.TemporaryDirectory() as folder:
                node = pathlib.Path(folder, "node")
                node.write_text(f"#!/bin/sh\n{says}\n")
                node.chmod(0o755)
                env = {"PATH": f"{folder}:{os.environ['PATH']}", "SETTINGS": "x", "GITHUB_OUTPUT": f"{folder}/out", "GITHUB_STEP_SUMMARY": f"{folder}/sum"}
                subprocess.run(["bash", "-e", "-c", step], check=True, env=env)
                self.assertEqual(pathlib.Path(folder, "out").read_text(), want + "\n")

    def test_text_of_the_screens_stays_text(self):
        page = (self.results["hostile text"][2] / "page.html").read_text()
        self.assertEqual(page.count("<script"), 2)
        self.assertNotIn("<img", page)

    def test_touched(self):
        for name, expected in (("same", "no"), ("background", "yes")):
            i = list(CASES).index(name)
            done = subprocess.run(["node", HERE / "compare.mjs", "--touched", self.repo, "base", f"case{i}", self.results[name][3]],
                                  capture_output=True, text=True, check=True)
            self.assertEqual(done.stdout.strip(), expected)


if __name__ == "__main__":
    unittest.main()
