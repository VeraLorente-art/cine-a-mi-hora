#!/usr/bin/env python3
"""Descarga las sesiones de hoy de los cines de Valencia provincia desde Sensacine
y genera data.json (solo biblioteca estándar de Python).

Uso:  python3 scrape.py            -> escribe data.json y, si existe template.html, index.html
Es para uso personal: pide pocas páginas, con pausa entre peticiones y con caché de duraciones.
"""
import base64, html, json, os, re, sys, time, unicodedata, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (compatible; cine-a-mi-hora-personal)"
BASE = "https://www.sensacine.com"
PAUSE = 1.5  # segundos entre peticiones

# Coordenadas aproximadas (para calcular distancias). Revisa las que quieras afinar.
CINES = [
    {"id": "E0040", "n": "ABC Park", "lat": 39.4670, "lng": -0.3755},
    {"id": "E0034", "n": "ABC El Saler", "lat": 39.4506, "lng": -0.3452},
    {"id": "E0187", "n": "Cines Lys", "lat": 39.4653, "lng": -0.3735},
    {"id": "E0119", "n": "Cines Babel", "lat": 39.4745, "lng": -0.3560},
    {"id": "E0773", "n": "Yelmo Cines Campanar", "lat": 39.4806, "lng": -0.4010},
    {"id": "E0474", "n": "Ocine Premium Aqua", "lat": 39.4575, "lng": -0.3456},
    {"id": "E0454", "n": "Kinépolis Valencia (Paterna)", "lat": 39.5087, "lng": -0.4430},
    {"id": "E0405", "n": "Cinesa Bonaire (Aldaia)", "lat": 39.4462, "lng": -0.4617},
    {"id": "E0287", "n": "Cines MN4", "lat": 39.4159, "lng": -0.3798},
    {"id": "E0104", "n": "Autocine Star", "lat": 39.4165, "lng": -0.3277},
]


HISPANOS = {"España", "México", "Argentina", "Chile", "Perú", "Colombia", "Uruguay", "Venezuela",
            "Bolivia", "Ecuador", "Cuba", "Paraguay", "Costa Rica", "Panamá", "Guatemala", "Rep. Dominicana"}


def corregir_version(film, ver):
    """Sensacine marca como 'doblada' casi todo lo que no es VOSE, también el cine español.
    Si la película no tiene título original distinto y es de un país hispanohablante, es versión original en español."""
    if ver == "Doblada" and not film.get("orig") and any(p in HISPANOS for p in film.get("pais", [])):
        return "Español"
    return ver


def norm(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def leer_avisos(path):
    """avisos.txt: 'EMAIL: a@b.com, c@d.com', 'CINES: nombre1, nombre2' (opcional) y una película por línea.
    Una película puede tener dos títulos separados por |  (por ejemplo: the debut | el debut)."""
    emails, cines, pelis = [], [], []
    if not os.path.exists(path):
        return emails, cines, pelis
    for raw in open(path, encoding="utf8"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        k = line.split(":", 1)
        if k[0].strip().upper() == "EMAIL" and len(k) == 2:
            emails += [e.strip() for e in k[1].replace(";", ",").split(",") if "@" in e]
        elif k[0].strip().upper() == "CINES" and len(k) == 2:
            cines += [norm(c) for c in k[1].split(",") if c.strip()]
        else:
            alts = [norm(a) for a in line.split("|") if norm(a)]
            if alts:
                pelis.append((line, alts))
    return emails, cines, pelis


def avisar(data):
    """Compara avisos.txt con la cartelera y prepara el email. Evita repetir avisos ya enviados."""
    emails, cines_f, pelis = leer_avisos(os.path.join(HERE, "avisos.txt"))
    if not emails or not pelis:
        return
    estado_path = os.path.join(HERE, "avisados.json")
    avisados = json.load(open(estado_path)) if os.path.exists(estado_path) else {}
    nombres = {c["id"]: c["n"] for c in data["cines"]}
    permitidos = {i for i, n in nombres.items() if not cines_f or any(f in norm(n) or norm(n) in f for f in cines_f)}
    bloques, nuevos = [], {k: list(v) for k, v in avisados.items()}
    for linea, alts in pelis:
        for fid, p in data["peliculas"].items():
            hay = norm(p["t"] + " " + (p.get("orig") or ""))
            if not any(a in hay for a in alts) or fid in avisados.get(linea, []):
                continue
            ses = [x for x in data["sesiones"] if x["peli"] == fid and x["cine"] in permitidos]
            if not ses:
                continue
            nuevos.setdefault(linea, []).append(fid)
            txt = ["%s" % p["t"] + (" (%s)" % p["orig"] if p.get("orig") else "")]
            for cid in sorted({x["cine"] for x in ses}, key=lambda c: nombres[c]):
                horas = sorted((x for x in ses if x["cine"] == cid), key=lambda x: x["t"])
                txt.append("  %s" % nombres[cid])
                for x in horas:
                    txt.append("    %s %s - %s" % (x["t"][11:16], x["v"], x["url"]))
            bloques.append("\n".join(txt))
    if not bloques:
        return
    cuerpo = "Ya hay sesiones de películas de tu lista de avisos (horarios de hoy):\n\n" + "\n\n".join(bloques) + "\n"
    open(os.path.join(HERE, "aviso_cuerpo.txt"), "w", encoding="utf8").write(cuerpo)
    json.dump(nuevos, open(os.path.join(HERE, "avisados.nuevo.json"), "w"), ensure_ascii=False)
    asunto = "Ya en cartelera: " + ", ".join(b.split("\n")[0].split(" (")[0] for b in bloques)
    print("\nAviso preparado para", ", ".join(emails), "->", asunto)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf8") as f:
            f.write("enviar=true\ndestino=%s\nasunto=%s\n" % (",".join(emails), asunto))


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def decode_link(cls):
    """Sensacine esconde enlaces en la clase CSS: 'ACr' + base64 con 'ACr' como separador."""
    first = (cls or "").split()[0] if cls else ""
    if not first.startswith("ACr"):
        return None
    b = first.replace("ACr", "")
    b += "=" * (-len(b) % 4)
    try:
        s = base64.b64decode(b).decode("utf-8", "replace")
    except Exception:
        return None
    return s if s.startswith(("http", "/")) else None


def version_label(txt):
    t = txt.lower()
    if "v.o.s.e" in t or "vose" in t:
        return "VOSE"
    if "doblad" in t:
        return "Doblada"
    if "española" in t or "espanola" in t:
        return "Español"
    if "v.o" in t or "original" in t:
        return "VOSE"  # en España "V.O." suele ser original subtitulada
    return re.sub(r"^en\s+", "", txt.strip(), flags=re.I) or "?"


def parse_cinema(page, cine):
    cards = [m.start() for m in re.finditer(r'<div class="card entity-card[^"]*"', page)]
    cards.append(len(page))
    films, sessions = {}, []
    for a, b in zip(cards, cards[1:]):
        c = page[a:b]
        m = re.search(r'<a class="meta-title-link" href="/peliculas/pelicula-(\d+)/">([^<]+)</a>', c)
        if not m:
            continue
        fid, title = m.group(1), html.unescape(m.group(2)).strip()
        d = re.search(r'<span class="date">([^<]+)</span>', c)
        g = re.findall(r'dark-grey-link">([^<]+)</span>', c.split("meta-body-direction")[0])
        nat = re.findall(r'nationality">([^<]+)</span>', c)
        ot = re.search(r'Título original\s*</span>\s*<span class="dark-grey">([^<]+)</span>', c)
        pre = "label-premiere" in c or "Preestreno" in c
        films[fid] = {"t": title, "g": [html.unescape(x) for x in g][:3],
                      "pais": [html.unescape(x).strip() for x in nat],
                      "orig": html.unescape(ot.group(1)).strip() if ot else None,
                      "premiere": d.group(1).strip() if (d and pre) else None}
        dm = re.search(r'meta-body-direction[^>]*>(.*?)</div>', c, re.S)
        if dm:
            dirs = [html.unescape(x).strip() for x in re.findall(r'dark-grey-link">([^<]+)</span>', dm.group(1))]
            if dirs:
                films[fid]["dir"] = ", ".join(dirs)
        for it in re.split(r'class="rating-item"', c)[1:]:
            tt = re.search(r'rating-title"[^>]*>\s*([^<]+?)\s*</span>', it)
            nn = re.search(r'rating-mdl n(\d+)', it)
            if tt and nn and int(nn.group(1)) > 0:
                nom = tt.group(1).lower()
                key = "prensa" if nom.startswith("medios") else "esp" if nom.startswith("espectadores") else None
                if key:
                    films[fid][key] = int(nn.group(1)) / 10
        im = re.search(r'<img[^>]*class="thumbnail-img[^"]*"[^>]*>', c)
        if im:
            u = re.search(r'data-src="([^"]+)"', im.group(0)) or re.search(r'\ssrc="([^"]+)"', im.group(0))
            if u and not u.group(1).startswith("data:"):
                films[fid]["img"] = ("https:" + u.group(1)) if u.group(1).startswith("//") else u.group(1)
        for vb in re.split(r'<div class="showtimes-version">', c)[1:]:
            lab = re.search(r'<div class="text">(.*?)</div>', vb, re.S)
            vtxt = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", lab.group(1)))).strip() if lab else ""
            ver = version_label(vtxt.split(" - ")[-1])
            for sm in re.finditer(r'<span class="([^"]*showtimes-hour-item[^"]*)"([^>]*)>', vb):
                attrs = sm.group(2)
                tm = re.search(r'data-showtime-time="([^"]+)"', attrs)
                if not tm:
                    continue
                ex = re.search(r'data-experiences="([^"]*)"', attrs)
                exps = html.unescape(ex.group(1)) if ex else ""
                tags = []
                if "4dx" in exps.lower(): tags.append("4DX")
                if "imax" in exps.lower(): tags.append("IMAX")
                if "3d" in exps.lower(): tags.append("3D")
                if "screenx" in exps.lower(): tags.append("ScreenX")
                sessions.append({"cine": cine["id"], "peli": fid, "t": tm.group(1),
                                 "v": ver, "x": tags,
                                 "url": decode_link(sm.group(1)) or (BASE + "/cines/cine/%s/" % cine["id"])})
    return films, sessions


def duracion(page):
    m = re.search(r"(\d+)\s*h\s*(\d+)\s*min", html.unescape(page))
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r"(\d+)\s*min", html.unescape(page.split("meta-body-info")[1][:600])) if "meta-body-info" in page else None
    return int(m.group(1)) if m else None


def ficha(fid):
    page = get("%s/peliculas/pelicula-%s/" % (BASE, fid))
    limpio = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", page)
    txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", limpio)))
    m = re.search(r"Año de producción (\d{4})", txt)
    notas = {}
    for it in re.split(r'class="rating-item"', page)[1:]:
        tt = re.search(r'rating-title"[^>]*>\s*([^<]+?)\s*<', it)
        nn = re.search(r'stareval-note">\s*([\d,.]+)', it)
        if tt and nn:
            try:
                notas[tt.group(1).lower()] = float(nn.group(1).replace(",", "."))
            except ValueError:
                pass
    return {"min": duracion(page), "anio": int(m.group(1)) if m else None,
            "usu": notas.get("usuarios"), "prensa": notas.get("medios")}


def main():
    cache_path = os.path.join(HERE, "duraciones.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    films, sessions, ok = {}, [], []
    hoy = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
    for c in CINES:
        try:
            f, s = parse_cinema(get("%s/cines/cine/%s/" % (BASE, c["id"])), c)
            films.update({k: {**films.get(k, {}), **v} for k, v in f.items()})
            s = [x for x in s if x["t"][:10] >= hoy]  # descarta sesiones ya caducadas
            sessions += s
            ok.append(c)
            print("%-34s %2d películas, %3d sesiones" % (c["n"], len(f), len(s)))
        except Exception as e:
            print("%-34s ERROR: %s" % (c["n"], e), file=sys.stderr)
        time.sleep(PAUSE)
    for fid in films:
        if not (isinstance(cache.get(fid), dict) and "usu" in cache[fid]):
            try:
                cache[fid] = ficha(fid)
            except Exception as e:
                cache[fid] = None
                print("duración %s: %s" % (fid, e), file=sys.stderr)
            time.sleep(PAUSE)
        v = cache.get(fid) or {}
        films[fid]["min"] = v.get("min")
        films[fid]["anio"] = v.get("anio")
        films[fid]["esp"] = v.get("usu")
        if v.get("prensa"):
            films[fid]["prensa"] = v.get("prensa")
    for x in sessions:
        x["v"] = corregir_version(films[x["peli"]], x["v"])
    json.dump(cache, open(cache_path, "w"))
    previa = os.path.join(HERE, "data.json")
    antes = set(json.load(open(previa))["peliculas"]) if os.path.exists(previa) else set()
    data = {"generado": datetime.now(timezone.utc).astimezone().isoformat(timespec="minutes"),
            "cines": ok, "peliculas": films, "sesiones": sessions}
    json.dump(data, open(previa, "w"), ensure_ascii=False)
    nuevas = [films[k]["t"] for k in films if k not in antes and antes]
    if nuevas:
        print("\nNovedades desde la última descarga:", ", ".join(nuevas))
    avisar(data)
    tpl = os.path.join(HERE, "template.html")
    if os.path.exists(tpl):
        out = open(tpl, encoding="utf8").read().replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
        open(os.path.join(HERE, "index.html"), "w", encoding="utf8").write(out)
        print("\nGenerado index.html")


if __name__ == "__main__":
    main()
