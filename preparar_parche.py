#!/usr/bin/env python3
"""Prepara un parche de MFFΩ para publicarlo con un toque en Merge.

  python3 preparar_parche.py mff_server.zip            sube los cambios y abre el pull request
  python3 preparar_parche.py mff_server.zip --probar   solo muestra lo que subiría

Se ejecuta dentro de un clon de este repositorio, con permiso de escritura (git y gh).
Compara el mff_server.zip nuevo con el último publicado y sube solo lo que cambia:
  rama archivos-X.XX.XX   los archivos nuevos o cambiados (se borra sola al publicar)
  rama parche-X.XX.XX     parche.json, en un pull request titulado "MFFΩ X.XX.XX"
Al fusionarlo, publicar.yml arma el parche, comprueba que sea idéntico al preparado, lo firma y lo publica.
La fusión es decisión del dueño: quien prepara el parche no la hace.
"""
import hashlib, json, os, re, subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

REPO = "ACP9999/MFFOmegaPS"
WEB = f"https://github.com/{REPO}/releases/"
LIMITE = 95_000_000  # GitHub rechaza archivos de más de 100 MB en una rama


def correr(*args, entrada=None, **k):
    r = subprocess.run(args, input=entrada, capture_output=True, **k)
    if r.returncode:
        sys.exit("Falló: " + " ".join(map(str, args[:4])) + "\n" + r.stderr.decode("utf-8", "replace")[-600:])
    return r.stdout.decode().strip()


def sumas(z):
    return {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()}


def resumen(s):
    """Igual que resumen_contenido en publicar.yml."""
    return hashlib.sha256("".join(f"{s[n]}  {n}\n" for n in sorted(s)).encode()).hexdigest()


def version_de(z):
    return re.search(r"""^VERSION\s*=\s*["'](\d+(?:\.\d+)+)["']""", z.read("omega_version.py").decode(), re.M)[1]


def main():
    nuevo, probar = Path(sys.argv[1]).resolve(), "--probar" in sys.argv[2:]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        campos = dict(l.split("=", 1) for l in urllib.request.urlopen(WEB + "latest/download/update.properties").read().decode().split())
        with urllib.request.urlopen(WEB + campos["server.path"]) as r, open(tmp / "viejo.zip", "wb") as f:
            while b := r.read(1 << 20):
                f.write(b)
        base = hashlib.sha256((tmp / "viejo.zip").read_bytes()).hexdigest()
        if base != campos["server.sha256"]:
            sys.exit("La descarga del parche publicado llegó dañada. Repite.")
        with zipfile.ZipFile(tmp / "viejo.zip") as a, zipfile.ZipFile(nuevo) as b:
            va, vb, sa, sb = version_de(a), version_de(b), sumas(a), sumas(b)
            if [int(x) for x in vb.split(".")] <= [int(x) for x in va.split(".")]:
                sys.exit(f"La versión {vb} no es mayor que la publicada ({va}).")
            cambian, quitar = sorted(n for n in sb if sa.get(n) != sb[n]), sorted(sa.keys() - sb.keys())
            total = sum(b.getinfo(n).file_size for n in cambian)
            print(f"MFFΩ {va} -> {vb}: {len(cambian)} archivos cambian ({total / 1e6:.1f} MB), {len(quitar)} se quitan")
            grandes = [n for n in cambian if b.getinfo(n).file_size > LIMITE]
            if grandes:
                sys.exit("Demasiado grande para una rama; publica con una release subir-: " + ", ".join(grandes))
            if probar:
                return
            arbol = tmp / "arbol"
            for n in cambian:
                p = (arbol / n).resolve()
                if arbol.resolve() not in p.parents:
                    sys.exit("Ruta no válida: " + n)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b.read(n))
        repo = correr("git", "rev-parse", "--show-toplevel")
        rama, archivos = f"parche-{vb}", f"archivos-{vb}"
        if correr("git", "-C", repo, "ls-remote", "origin", "refs/heads/" + rama, "refs/heads/" + archivos):
            sys.exit(f"Ya hay ramas de la {vb} en GitHub: ciérralas o bórralas antes de prepararla otra vez.")

        def commit(indice, mensaje, *padres):
            env = {**os.environ, "GIT_INDEX_FILE": str(tmp / indice)}
            return correr("git", "-C", repo, "commit-tree", correr("git", "-C", repo, "write-tree", env=env), *[x for p in padres for x in ("-p", p)], "-m", mensaje)

        # Rama suelta con los archivos: no comparte historia con main, así el repositorio no crece con cada parche.
        correr("git", "-C", repo, "--work-tree", arbol, "-c", "core.autocrlf=false", "add", "-A", "-f", ".", env={**os.environ, "GIT_INDEX_FILE": str(tmp / "i1")})
        c_archivos = commit("i1", f"Archivos de MFFΩ {vb}")
        datos = {"version": vb, "base": base, "archivos": c_archivos, "contenido": resumen(sb), "quitar": quitar}
        correr("git", "-C", repo, "fetch", "-q", "origin", "main")
        principal = correr("git", "-C", repo, "rev-parse", "origin/main")
        env = {**os.environ, "GIT_INDEX_FILE": str(tmp / "i2")}
        correr("git", "-C", repo, "read-tree", principal, env=env)
        blob = correr("git", "-C", repo, "hash-object", "-w", "--stdin", entrada=(json.dumps(datos, indent=1, ensure_ascii=False) + "\n").encode())
        correr("git", "-C", repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},parche.json", env=env)
        c_parche = commit("i2", f"MFFΩ {vb}", principal)
        correr("git", "-C", repo, "push", "origin", f"{c_archivos}:refs/heads/{archivos}")
        correr("git", "-C", repo, "push", "origin", f"{c_parche}:refs/heads/{rama}")
        pr = json.loads(correr("gh", "api", f"repos/{REPO}/pulls", "--input", "-", entrada=json.dumps(
            {"title": f"MFFΩ {vb}", "head": rama, "base": "main", "body": f"MFFΩ {vb}"}).encode()))
        print("Pull request:", pr["html_url"])


if __name__ == "__main__":
    main()
