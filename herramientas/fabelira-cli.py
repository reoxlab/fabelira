#!/usr/bin/env python3
"""CLI headless de Fabelira (fork reoxlab).

Comandos:
  voces                          Lista las voces con estilo y sexo.
  escuchar <voz> [--idioma es]   Reproduce la muestra de una voz (o deja su ruta).
  generar --proyecto <slug> --guion <archivo> [--voz Personaje=voz ...]
                                 Genera los audios reusando el motor y la sesión
                                 ya autorizada en la aplicación.

La generación no reimplementa nada: arma el mismo encargo JSON que arma la
ventana (src/trabajo/mod.rs) y se lo pasa a motor/servicio.py, que habla con
Colab y Drive con la sesión guardada en la cartera de contraseñas del usuario
que corre el CLI. Por eso debe correrse como el mismo usuario que configuró
la aplicación; si no, el motor responde SIN_SESION o LLAVERO.

Voces locales (p. ej. la de Francisco, con su permiso expreso): se registran
en ~/.local/share/fabelira/voces-locales.json con la misma forma de
recursos/voces.json más "ref" (ruta a su grabación de referencia .wav/.ogg).
Mientras no exista ese registro, la voz "francisco" aparece como pendiente y
no se puede usar: la clonación se hace con una referencia limpia grabada por
él, nunca a escondidas.
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATOS = os.environ.get("FABELIRA_DATOS") or os.path.join(
    os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "fabelira"
)
# Voces por defecto estilo tutorial (enseñar): hombre y mujer alternando.
POR_DEFECTO = ["marco", "sara", "damian", "renata", "gael", "emma"]
TONOS = ("alegre", "triste", "enojado", "miedo")


def cargar_voces():
    """Lee el catálogo de voces del repo y suma las locales registradas.

    Devuelve un dict id -> ficha. Las locales traen además "ref" con la ruta
    a su grabación de referencia; las del catálogo la tienen en recursos/voces/.
    """
    with open(os.path.join(RAIZ, "recursos", "voces.json"), encoding="utf-8") as f:
        voces = {v["id"]: v for v in json.load(f)}
    ruta_local = os.path.join(DATOS, "voces-locales.json")
    if os.path.exists(ruta_local):
        with open(ruta_local, encoding="utf-8") as f:
            for v in json.load(f):
                voces[v["id"]] = v
    return voces


def ritmo(estilo):
    """Letras por segundo y pausa larga según el estilo, igual que la ventana.

    Parámetro: estilo de la voz. Devuelve la tupla (ritmo, pausa).
    """
    return {"Terror": (13.0, 0.7), "Drama": (13.5, 0.6), "Tráiler": (13.5, 0.6), "Redes": (16.0, 0.42)}.get(
        estilo, (15.0, 0.42)
    )


def cmd_voces(args):
    """Imprime las voces disponibles con estilo, sexo y detalle.

    Devuelve 0. La voz de Francisco se anuncia como pendiente mientras no
    esté registrada en voces-locales.json.
    """
    voces = cargar_voces()
    for v in voces.values():
        sexo = "mujer" if v.get("mujer") else "hombre"
        print(f"{v['id']:<10} {v['nombre']:<10} {v['estilo']:<10} {sexo:<7} {v.get('detalle', '')}")
    if "francisco" not in voces:
        print("francisco  Francisco  Enseñar    hombre  (pendiente: se registra tras grabar su referencia limpia)")
    return 0


def ruta_muestra(voz_id, idioma):
    """Ruta de la muestra .ogg de una voz en un idioma, o None si no existe."""
    ruta = os.path.join(RAIZ, "recursos", "muestras", f"{voz_id}-{idioma}.ogg")
    return ruta if os.path.exists(ruta) else None


def cmd_escuchar(args):
    """Reproduce la muestra de una voz con ffplay/mpv/paplay si hay audio.

    Con --solo-ruta, o si no hay reproductor o falla, imprime la ruta del
    archivo para abrirlo a mano. Devuelve 0 si la muestra existe, 2 si no.
    """
    voces = cargar_voces()
    if args.voz not in voces:
        print(f"No conozco la voz «{args.voz}». Mira la lista con: voces", file=sys.stderr)
        return 2
    ruta = ruta_muestra(args.voz, args.idioma)
    if not ruta:
        print(f"La voz {args.voz} no tiene muestra en «{args.idioma}» (las locales no traen muestra).", file=sys.stderr)
        return 2
    if args.solo_ruta:
        print(ruta)
        return 0
    for orden in (["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"], ["mpv", "--no-video"], ["paplay"]):
        if shutil.which(orden[0]):
            print(f"Escuchando {voces[args.voz]['nombre']} ({args.idioma}): {ruta}")
            if subprocess.run([*orden, ruta]).returncode == 0:
                return 0
            break
    print(ruta)
    return 0


def llano(texto):
    """Minúsculas sin acentos, para comparar nombres de personaje y de voz."""
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def leer_guion(texto):
    """Parte el guion en partes y frases con personaje, como la ventana.

    Formato: líneas «Personaje: lo que dice» o «Personaje (tono): ...»;
    una línea en blanco separa partes (un audio por parte). Las líneas sin
    personaje van al Narrador. Devuelve (partes, personajes) donde partes es
    lista de listas de dicts {quien, tono, texto} y personajes la lista de
    nombres en orden de aparición.
    """
    partes, bloque, personajes = [], [], []
    patron = re.compile(r"^\s*([^:()]{1,40}?)(?:\s*\((\w+)\))?\s*:\s*(.+)$")
    for linea in texto.replace("\r\n", "\n").split("\n"):
        if not linea.strip():
            if bloque:
                partes.append(bloque)
                bloque = []
            continue
        m = patron.match(linea)
        if m and len(m.group(1).split()) <= 3:
            quien, tono, dice = m.group(1).strip(), m.group(2), m.group(3).strip()
            tono = tono.lower() if tono and tono.lower() in TONOS else None
        else:
            quien, tono, dice = "Narrador", None, linea.strip()
        if quien not in personajes:
            personajes.append(quien)
        bloque.append({"quien": quien, "tono": tono, "texto": dice})
    if bloque:
        partes.append(bloque)
    return partes, personajes


def asignar_voces(personajes, pedidas, voces):
    """Decide la voz de cada personaje.

    pedidas: dict personaje -> id de voz desde --voz. Sin pedido se asigna
    estilo tutorial alternando (marco, sara, ...). Devuelve dict
    personaje -> id. Lanza ValueError con el motivo si una voz no existe o
    es la pendiente de Francisco sin registrar.
    """
    reparto, usadas = {}, []
    for quien in personajes:
        pedida = pedidas.get(quien) or pedidas.get(llano(quien))
        if pedida:
            if pedida == "francisco" and "francisco" not in voces:
                raise ValueError(
                    "La voz de Francisco aún no está registrada: falta grabar su referencia limpia "
                    "y crear voces-locales.json. No se clona sin ese paso."
                )
            if pedida not in voces:
                raise ValueError(f"No conozco la voz «{pedida}» para {quien}. Mira la lista con: voces")
            reparto[quien] = pedida
        else:
            reparto[quien] = next((v for v in POR_DEFECTO if v not in usadas), POR_DEFECTO[0])
        usadas.append(reparto[quien])
    return reparto


def ficha_voz(voz, con_emocion, refs):
    """Arma la ficha que el motor necesita de una voz y registra sus archivos.

    Igual que trabajo::ficha en la ventana: referencia principal y, si hay
    emoción, una grabación por tono. Las voces locales usan su "ref" propia
    y no traen tonos salvo que los registren. Devuelve el dict de la ficha.
    """
    if voz.get("ref"):
        nombre = os.path.basename(voz["ref"])
        refs[f"voz-{nombre}"] = voz["ref"]
        referencia = f"voz-{nombre}"
        tonos = {}
    else:
        referencia = f"voz-{voz['id']}.wav"
        refs[referencia] = os.path.join(RAIZ, "recursos", "voces", f"{voz['id']}.wav")
        tonos = {}
        if con_emocion:
            for tono, dice in voz.get("tonos", {}).items():
                archivo = f"voz-{voz['id']}-{tono}.ogg"
                refs[archivo] = os.path.join(RAIZ, "recursos", "voces", f"{voz['id']}-{tono}.ogg")
                tonos[tono] = {"ref": archivo, "texto": dice}
    r, p = ritmo(voz.get("estilo", ""))
    return {"ref": referencia, "texto": voz.get("texto", ""), "ritmo": r, "pausa": p, "tonos": tonos}


def titulo(texto):
    """Primeras palabras de una parte para el nombre del archivo, sin símbolos."""
    limpio = re.sub(r"[^\w áéíóúñü-]", "", texto, flags=re.IGNORECASE).strip()
    return " ".join(limpio.split()[:6]) or "Parte"


def armar_encargo(proyecto, texto, reparto, voces):
    """Arma el encargo JSON completo que consume motor/trabajos.py.

    Incluye nombre (slug del proyecto = carpeta en Drive), guion, voces con
    sus referencias, partes con frases, subtítulos normales y audio completo
    si hay más de una parte. Devuelve el dict listo para guardar.
    """
    partes, _ = leer_guion(texto)
    if not partes:
        raise ValueError("El guion no tiene nada que leer.")
    con_emocion = any(f["tono"] for parte in partes for f in parte)
    refs, fichas = {}, {}
    for voz_id in dict.fromkeys(reparto.values()):
        fichas[voz_id] = ficha_voz(voces[voz_id], con_emocion, refs)
    ancho = max(2, len(str(len(partes))))
    lista = [
        {
            "archivo": f"{i + 1:0{ancho}d} - {titulo(parte[0]['texto'])}",
            "frases": [
                {"texto": f["texto"], "quien": f["quien"], "voz": reparto[f["quien"]], "tono": f["tono"], "idioma": "es"}
                for f in parte
            ],
        }
        for i, parte in enumerate(partes)
    ]
    encargo = {
        "nombre": proyecto,
        "texto": texto,
        "estilo": "Enseñar",
        "emocion": con_emocion,
        "voces": fichas,
        "refs": refs,
        "partes": lista,
        "subtitulos": "normales",
    }
    if len(partes) > 1:
        encargo["completo"] = f"{0:0{ancho}d} - Todo junto"
    return encargo


def buscar_python():
    """Encuentra el Python con las dependencias del motor.

    Orden: $FABELIRA_PYTHON, .venv del repo, la herramienta de Colab de uv y
    el Python incluido en el AppImage si la aplicación está abierta. Devuelve
    la ruta o None.
    """
    candidatos = [
        os.environ.get("FABELIRA_PYTHON"),
        os.path.join(RAIZ, ".venv", "bin", "python"),
        os.path.expanduser("~/.local/share/uv/tools/google-colab-cli/bin/python"),
        *sorted(glob.glob("/tmp/.mount_Fabeli*/usr/python/bin/python3")),
    ]
    return next((c for c in candidatos if c and os.path.exists(c)), None)


def cmd_generar(args):
    """Genera los audios de un guion reusando motor/servicio.py y la sesión.

    Imprime el reparto, el avance y al final el enlace de Drive con los
    archivos confirmados por el motor. Devuelve 0 si el motor dice «listo»,
    2 si el guion o las voces no cuadran y 3 si el motor falla (con su
    código: SIN_SESION/LLAVERO significa correr como el usuario que
    configuró la aplicación o volver a iniciar sesión en ella).
    """
    voces = cargar_voces()
    with open(args.guion, encoding="utf-8") as f:
        texto = f.read()
    _, personajes = leer_guion(texto)
    pedidas = {}
    for par in args.voz or []:
        if "=" not in par:
            print(f"--voz espera Personaje=voz, no «{par}»", file=sys.stderr)
            return 2
        quien, voz_id = par.split("=", 1)
        pedidas[quien.strip()] = voz_id.strip()
        pedidas[llano(quien)] = voz_id.strip()
    try:
        reparto = asignar_voces(personajes, pedidas, voces)
        encargo = armar_encargo(args.proyecto, texto, reparto, voces)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    print("Reparto: " + ", ".join(f"{q} = {voces[v]['nombre']} ({v})" for q, v in reparto.items()))
    if args.solo_encargo:
        print(json.dumps(encargo, ensure_ascii=False, indent=1))
        return 0
    python = buscar_python()
    if not python:
        print(
            "No encontré el Python del motor. Abre la aplicación una vez o apunta "
            "FABELIRA_PYTHON al Python con las dependencias de motor/requisitos.txt.",
            file=sys.stderr,
        )
        return 3
    os.makedirs(DATOS, exist_ok=True)
    ruta = os.path.join(DATOS, "trabajo-cli.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(encargo, f, ensure_ascii=False)
    entorno = {**os.environ, "FABELIRA_ESPERA": "5"}
    proceso = subprocess.Popen(
        [python, "-X", "utf8", "-B", "-s", os.path.join(RAIZ, "motor", "servicio.py"), "servir", ruta],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=entorno,
    )
    listo = None
    try:
        for linea in proceso.stdout:
            try:
                suceso = json.loads(linea)
            except ValueError:
                print(linea.rstrip())
                continue
            ev = suceso.get("ev")
            if ev == "fase":
                print(f"… {suceso.get('fase', '')}")
            elif ev == "listo":
                listo = suceso
                print(f"Listo: {suceso.get('carpeta', '')} — {suceso.get('enlace', '')}")
                for a in suceso.get("archivos", []):
                    print(f"  {a.get('nombre', '')}")
            elif ev == "error":
                print(f"Error del motor: {suceso.get('cod', '')} {suceso.get('detalle', '')}", file=sys.stderr)
                return 3
    finally:
        if proceso.stdin:
            proceso.stdin.close()  # el puente apaga la máquina al cerrarse la entrada
        proceso.wait(timeout=180)
    return 0 if listo else 3


def main(argv=None):
    """Punto de entrada: define los subcomandos y despacha. Devuelve el código de salida."""
    parser = argparse.ArgumentParser(prog="fabelira-cli", description="Fabelira sin ventana: voces, muestras y generación.")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("voces", help="Lista las voces con estilo y sexo.")
    p_escuchar = sub.add_parser("escuchar", help="Reproduce la muestra de una voz.")
    p_escuchar.add_argument("voz")
    p_escuchar.add_argument("--idioma", default="es")
    p_escuchar.add_argument("--solo-ruta", action="store_true", help="Solo imprime la ruta de la muestra.")
    p_generar = sub.add_parser("generar", help="Genera los audios de un guion en Drive.")
    p_generar.add_argument("--proyecto", required=True, help="Slug del proyecto: carpeta en Drive/Fabelira.")
    p_generar.add_argument("--guion", required=True, help="Archivo de texto con el guion.")
    p_generar.add_argument("--voz", action="append", metavar="Personaje=voz", help="Voz fija por personaje; repetible.")
    p_generar.add_argument("--solo-encargo", action="store_true", help="Imprime el encargo JSON sin generar.")
    args = parser.parse_args(argv)
    return {"voces": cmd_voces, "escuchar": cmd_escuchar, "generar": cmd_generar}[args.comando](args)


if __name__ == "__main__":
    sys.exit(main())
