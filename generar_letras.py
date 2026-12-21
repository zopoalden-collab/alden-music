import json
import os
import re
import time
import requests
from mutagen import File as MutagenFile

REPOS = ["alden-music", "alden-music2"]
EXTENSIONES = (".mp3", ".m4a", ".wav", ".ogg", ".flac", ".opus", ".aac", ".webm")
ARCHIVO_SALIDA = "alden-music/lyrics.json"
ARCHIVO_FALTANTES = "alden-music/faltantes.json"

HEADERS = {
    "User-Agent": "AldenMusic/1.0 (https://github.com/zopoalden-collab/alden-music)"
}
RUIDO_RE = re.compile(
    r"\s*[\(\[][^\)\]]*(?<![a-z])(?:mp3|m4a|official|oficial|video|audio|lyrics?|letra|hd|4k|hq|visualiz\w*|remaster\w*|en vivo|live)(?![a-z])[^\)\]]*[\)\]]",
    re.IGNORECASE,
)


def limpiar(texto):
    texto = texto.replace("_", " ")
    texto = RUIDO_RE.sub("", texto)
    return re.sub(r"\s+", " ", texto).strip()


def obtener_metadatos(ruta):
    nombre_sin_ext = os.path.splitext(os.path.basename(ruta))[0]
    artista = ""
    titulo = ""
    duracion = None

    try:
        audio = MutagenFile(ruta, easy=True)
        if audio is not None:
            if audio.info and getattr(audio.info, "length", None):
                duracion = int(round(audio.info.length))
            t = audio.get("title")
            a = audio.get("artist")
            if t:
                titulo = str(t[0]).strip()
            if a:
                artista = str(a[0]).strip()
    except Exception:
        pass

    if not titulo:
        if " - " in nombre_sin_ext:
            partes = nombre_sin_ext.split(" - ", 1)
            artista = artista or partes[0].strip()
            titulo = partes[1].strip()
        else:
            titulo = nombre_sin_ext.strip()

    return limpiar(artista), limpiar(titulo), duracion


def peticion_lrclib(endpoint, params):
    time.sleep(0.75)
    r = requests.get(
        f"https://lrclib.net{endpoint}",
        params=params,
        headers=HEADERS,
        timeout=15,
    )
    if r.status_code == 429:
        retry = r.headers.get("Retry-After", "10")
        espera = int(retry) if retry.isdigit() else 10
        time.sleep(espera)
        r = requests.get(
            f"https://lrclib.net{endpoint}",
            params=params,
            headers=HEADERS,
            timeout=15,
        )
    return r


def buscar_letra(artista, titulo, duracion):
    if artista and titulo:
        params = {"artist_name": artista, "track_name": titulo}
        if duracion:
            params["duration"] = duracion
        r = peticion_lrclib("/api/get", params)
        if r.status_code == 200:
            return r.json()

    titulo_base = re.sub(
        r"\s+(?:ft\.?|feat\.?|featuring)(?=\s|$).*$", "", titulo, flags=re.IGNORECASE
    ).strip()
    artista_base = re.sub(
        r"\s+(?:ft\.?|feat\.?|featuring|x)(?=\s|$).*$", "", artista, flags=re.IGNORECASE
    ).strip()

    for q in dict.fromkeys([
        f"{artista} {titulo}".strip(),
        f"{artista_base} {titulo_base}".strip(),
    ]):
        if not q:
            continue
        r = peticion_lrclib("/api/search", {"q": q})
        if r.status_code == 200:
            items = r.json()
            if items:
                return items[0]
    return None


def main():
    letras = {}
    if os.path.exists(ARCHIVO_SALIDA):
        with open(ARCHIVO_SALIDA, "r", encoding="utf-8") as f:
            letras = json.load(f)

    faltantes = []

    for repo in REPOS:
        if not os.path.isdir(repo):
            print(f"AVISO: No se encontró el repo '{repo}'")
            continue

        encontrados = 0
        for raiz, dirs, archivos in os.walk(repo):
            dirs[:] = sorted(d for d in dirs if d not in (".git", ".github"))
            for archivo in sorted(archivos):
                if not archivo.lower().endswith(EXTENSIONES):
                    continue

                encontrados += 1
                ruta = os.path.join(raiz, archivo)
                rel = os.path.relpath(ruta, repo).replace("\\", "/")
                clave = f"{repo}/{rel}"

                if clave in letras:
                    continue

                artista, titulo, duracion = obtener_metadatos(ruta)

                try:
                    data = buscar_letra(artista, titulo, duracion)
                except Exception as e:
                    print(f"Error con {clave}: {e}")
                    data = None

                if (
                    data
                    and not data.get("instrumental")
                    and (data.get("syncedLyrics") or data.get("plainLyrics"))
                ):
                    letras[clave] = {
                        "artist": artista,
                        "title": titulo,
                        "synced": data.get("syncedLyrics"),
                        "plain": data.get("plainLyrics"),
                    }
                    print(f"OK: {clave}")
                else:
                    faltantes.append({
                        "key": clave,
                        "artist": artista,
                        "title": titulo,
                        "duration": duracion,
                    })
                    print(f"SIN LETRA: {clave} ({artista} - {titulo})")

        print(f"Repo '{repo}': {encontrados} canciones detectadas")

    with open(ARCHIVO_SALIDA, "w", encoding="utf-8") as f:
        json.dump(letras, f, ensure_ascii=False, indent=2)

    with open(ARCHIVO_FALTANTES, "w", encoding="utf-8") as f:
        json.dump(faltantes, f, ensure_ascii=False, indent=2)

    print(f"TOTAL -> Con letra: {len(letras)} | Faltantes: {len(faltantes)}")


if __name__ == "__main__":
    main()

