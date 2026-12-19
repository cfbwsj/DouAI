"""Build the offline Windows x64 package using the .NET Framework compiler."""
import argparse
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".winbuild"
PYTHON = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
OUT = BUILD / "payload"
PACKAGES = BUILD / "packages"
SRC = ROOT / "windows"
NAME = "DouAI-3.0.0-Windows-x64.exe"


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def prepare():
    BUILD.mkdir(exist_ok=True)
    archive = BUILD / "python-embed.zip"
    if not archive.exists():
        run("curl.exe","-fsSL","--retry","2",PYTHON,"-o",archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected CPython archive")
    if not PACKAGES.exists():
        run("uv", "pip", "install", "--python", "3.12", "--target", PACKAGES, "--no-cache",
            "--link-mode", "copy", "--only-binary", ":all:", "--no-deps",
            "--default-index", "https://pypi.org/simple", "-r", SRC / "runtime.txt")
        run("uv", "pip", "install", "--python", "3.12", "--target", PACKAGES, "--no-cache",
            "--link-mode", "copy", "--only-binary", ":all:", "--no-deps",
            "--default-index", "https://download.pytorch.org/whl/cpu", "torch==2.6.0+cpu")
    expected = set((SRC / "runtime.txt").read_text().splitlines()) | {"torch==2.6.0+cpu"}
    actual = {d.name.lower().replace("_","-")+"=="+d.version
              for d in metadata.distributions(path=[str(PACKAGES)])}
    if expected != actual:
        raise ValueError(expected ^ actual)
    if (OUT / "packages").exists():
        raise FileExistsError("Start with a clean .winbuild/payload directory")
    with ZipFile(archive) as z:
        z.extractall(OUT)
    (OUT / "python312._pth").write_text("python312.zip\n.\napp\npackages\n",encoding="ascii")
    # App-local MSVC runtime. No system installer is used.
    vc = Path(os.environ["ProgramFiles"]) / "Microsoft Visual Studio"
    crt = sorted(vc.glob("2022/*/VC/Redist/MSVC/*/x64/Microsoft.VC143.CRT"))[-1]
    for lib in crt.glob("*.dll"):
        if not (OUT / lib.name).exists():
            shutil.copy2(lib, OUT)
    ignore = shutil.ignore_patterns("*.lib", "*.pdb", "*.exp", "*.whl", "*.pyc", "*.pyi",
        "tests", "test", "__pycache__", "RECORD", "direct_url.json", ".lock",
        "include", "bin", "share", "opencv_videoio_ffmpeg*.dll")
    shutil.copytree(PACKAGES, OUT / "packages", ignore=ignore)


def stage():
    app = OUT / "app"
    app.mkdir(exist_ok=True)
    for name in ("agent.py","game.py","glyph.py","main.py","rooms.py","rules.py",
                 "secure.py","vision.py","LICENSE"):
        shutil.copy2(ROOT / name, app)
    for name in ("vendor","web","models"):
        for src in (ROOT / name).iterdir():
            if src.is_file() and src.suffix in (".py",".js",".html",".css",".pt",".ckpt"):
                (app / name).mkdir(exist_ok=True)
                shutil.copy2(src, app / name)
    shutil.copy2(SRC / "desktop.py", app)
    run(OUT / "python.exe", "-B", "-X", "utf8", "-c",
        "import main,secure,websockets; main.agent.load_models(); s=main.agent.get_model_status(); print(s); assert s['ready']")


def package():
    bundle = BUILD / "runtime.zip"
    with ZipFile(bundle,"w",ZIP_DEFLATED,compresslevel=5) as z:
        for path in sorted(OUT.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() in (".key",".log",".sqlite3",".db",".pyc") or path.name == ".env":
                raise ValueError(path)
            z.write(path,path.relative_to(OUT))
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    run(compiler, "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001",
        "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
        "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll",
        "/resource:"+str(bundle)+",DouAI.runtime", "/out:"+str(BUILD / NAME),
        SRC / "Launcher.cs")
    with (BUILD / NAME).open("rb") as f:
        digest = hashlib.file_digest(f,"sha256").hexdigest()
    (BUILD / "SHA256SUMS.txt").write_text(digest+"  "+NAME+"\n",encoding="ascii")
    print(NAME, (BUILD / NAME).stat().st_size, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage-only",action="store_true")
    parser.add_argument("--reuse-runtime",action="store_true")
    args = parser.parse_args()
    if not args.reuse_runtime:
        prepare()
    stage()
    if not args.stage_only:
        package()
