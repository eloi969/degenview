"""Mise à jour locale du fork DegenView MT5 sous Windows."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".degenview-update"
LAUNCHER = ROOT / "Lancer-DegenView-MT5.ps1"
UPSTREAM = "https://github.com/degenview/degenview.git"
EXE = "degenview-calendar-settings-cot.exe"
VERSION = r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-rc\.([1-9]\d*))?"
BIN_PATH = re.compile(r"DegenView-MT5-([a-z0-9.-]+)-bin(?=\\)")
PROFILE_PATH = re.compile(r"DegenView-MT5-production-([a-z0-9.-]+)")


def version_key(version):
    match = re.fullmatch(VERSION, version)
    if not match:
        raise ValueError(f"Version non reconnue : {version}")
    major, minor, patch, rc = match.groups()
    return int(major), int(minor), int(patch), rc is None, int(rc or 0)


def suffix(version):
    return "rc" + version.split("-rc.")[1] if version.startswith("0.6.0-rc.") else "v" + version


def checkout(key):
    return ROOT / f"DegenView-MT5-{key}"


def binaries(key):
    return ROOT / f"DegenView-MT5-{key}-bin"


def profile(key):
    return ROOT / f"DegenView-MT5-production-{key}"


def launcher_key(text):
    bins = BIN_PATH.findall(text)
    profiles = PROFILE_PATH.findall(text)
    if len(bins) != 1 or bins != profiles:
        raise ValueError("Le lanceur doit désigner un seul binaire et le profil de la même version.")
    return bins[0]


def manifest_version(repo):
    text = (repo / "Cargo.toml").read_text(encoding="utf-8")
    package = re.search(r"(?ms)^\[package\]\s*(.*?)(?=^\[|\Z)", text)
    if package:
        version = re.search(r'^version\s*=\s*"([^"]+)"', package[1], re.M)
        if version:
            version_key(version[1])
            return version[1]
    raise ValueError(f"Version introuvable dans {repo / 'Cargo.toml'}")


def git_exe():
    local_git = Path.home() / "AppData/Local/hermes/git/cmd/git.exe"
    executable = shutil.which("git.exe") or (local_git if local_git.is_file() else None)
    if not executable:
        raise ValueError("Git est introuvable. Installez Git pour Windows ou ouvrez le script depuis un terminal disposant de Git.")
    return executable


def git(repo, *args, capture=True, check=True):
    return subprocess.run(
        [git_exe(), *args], cwd=repo, check=check, text=True, encoding="utf-8",
        errors="replace", stdout=subprocess.PIPE if capture else None,
    )


def head(repo):
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def clean(repo):
    if (repo / ".git/MERGE_HEAD").exists() or git(repo, "status", "--porcelain").stdout.strip():
        raise ValueError(f"Le dépôt {repo.name} contient des changements locaux. Enregistrez-les dans Git avant de poursuivre.")


def releases():
    output = git(ROOT, "ls-remote", "--tags", "--refs", UPSTREAM, "refs/tags/v*").stdout
    available = {}
    for row in output.splitlines():
        oid, ref = row.split("\t")
        version = ref.removeprefix("refs/tags/v")
        if re.fullmatch(VERSION, version):
            available[version] = oid
    if not available:
        raise ValueError("Aucun tag stable ou rc officiel n’a été trouvé.")
    return available


def sha(path):
    with path.open("rb") as file:
        result = hashlib.sha256()
        for block in iter(lambda: file.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def save_json(path, value):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(pending, path)


def marker(folder):
    return folder / "update-ready.json"


def toolchain():
    rust = ROOT / ".rustup-local/toolchains/stable-x86_64-pc-windows-msvc/bin"
    env = os.environ.copy()
    if (rust / "cargo.exe").is_file():
        env["PATH"] = str(rust) + os.pathsep + env["PATH"]
    if (ROOT / ".cargo-local").is_dir():
        env["CARGO_HOME"] = str(ROOT / ".cargo-local")
    if not shutil.which("cargo.exe", path=env["PATH"]):
        raise ValueError("Cargo est introuvable. Le compilateur Rust MSVC est nécessaire.")
    vsroot = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    vswhere = vsroot / "Microsoft Visual Studio/Installer/vswhere.exe"
    vcvars = vsroot / "Microsoft Visual Studio/2019/BuildTools/VC/Auxiliary/Build/vcvars64.bat"
    if vswhere.is_file():
        found = subprocess.check_output(
            [vswhere, "-latest", "-products", "*", "-requires",
             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
            text=True,
        ).strip()
        if found:
            vcvars = Path(found) / "VC/Auxiliary/Build/vcvars64.bat"
    if not vcvars.is_file():
        raise ValueError("Les outils de compilation Visual Studio C++ x64 sont introuvables.")
    cache = ROOT / "DegenView-MT5-rc48/target"
    env["CARGO_TARGET_DIR"] = str(cache if cache.is_dir() else WORK / "target")
    env.update(CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0", DEGENVIEW_VCVARS=str(vcvars))
    return env


def build(repo, env):
    # Cargo respecte le fichier Cargo.lock de la version officielle.
    command = WORK / "build.cmd"
    command.write_text(
        '@echo off\ncall "%DEGENVIEW_VCVARS%" >nul\nif errorlevel 1 exit /b %errorlevel%\n'
        'if "%~1"=="test" (\n'
        '    cargo test --locked --workspace --lib --quiet\n'
        ') else (\n'
        '    cargo build --locked --bin degenview --bin degenview-pine-check\n'
        ')\nexit /b %errorlevel%\n',
        encoding="ascii",
    )
    print("Compilation et tests Rust. Cette étape peut prendre plusieurs minutes.", flush=True)
    subprocess.run(["cmd.exe", "/d", "/c", str(command), "test"], cwd=repo, env=env, check=True)
    subprocess.run(["cmd.exe", "/d", "/c", str(command), "build"], cwd=repo, env=env, check=True)


def check_pine(executable, data, scratch):
    scripts = data / "Scripts"
    scratch.mkdir(parents=True, exist_ok=True)
    probe = scratch / "auto-nq.pine"
    probe.write_text(
        '//@version=6\nindicator("Auto NQ")\nimport TradingView/LibraryCOT/2 as cot\n'
        'plot(str.tonumber(cot.convertRootToCOTCode("Auto")))\n',
        encoding="utf-8",
    )
    # Les cours sont fictifs. L'indicateur lit les données CFTC réelles du profil.
    now = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    bars = scratch / "bougies-journalieres.json"
    candles = []
    for days in range(900, 0, -1):
        day = now - timedelta(days=days)
        if day.weekday() < 5:
            instant = int(day.timestamp() * 1000)
            candles.append(dict(time_ms=instant, close_time_ms=instant + 86399999,
                                open=100, high=101, low=99, close=100, tick_volume=100))
    save_json(bars, candles[-600:])
    for name, script, symbol, expected in (
        ("NAS100 Auto", probe, "MT5:NAS100", r"Some\(209742\.0\)"),
        ("ICT COT NAS100", scripts / "ICT Commitment of Traders.pine", "MT5:NAS100", None),
        ("ICT COT ZW=F", scripts / "ICT Commitment of Traders (Watchlist, CFTC).pine", "YAHOO:ZW=F", None),
    ):
        env = dict(os.environ, DEGENVIEW_DATA_DIR=str(data), DEGENVIEW_PINE_CHECK_SYMBOL=symbol)
        output = subprocess.check_output([executable, script, bars], env=env, text=True, encoding="utf-8")
        lines = output.splitlines()
        plots = next((line for line in lines if line.startswith("last_plots=")), "")
        tables = next((line for line in lines if line.startswith("tables=")), "tables=[]")
        valid = re.search(expected or r"Some\(-?\d+(?:\.\d+)?\)", plots)
        if "error=None" not in lines or not valid or (not expected and tables == "tables=[]"):
            error = next((line for line in lines if line.startswith("error=")), "Aucun diagnostic.")
            raise ValueError(f"{name} : la vérification Pine a échoué. {error} {plots}")
        print(f"{name} : OK", flush=True)


def source_ready(repo, version, base_commit, upstream_commit):
    clean(repo)
    if manifest_version(repo) != version:
        raise ValueError(f"Cargo.toml ne porte pas la version {version}.")
    for parent in (base_commit, upstream_commit):
        git(repo, "merge-base", "--is-ancestor", parent, "HEAD")
    text = (repo / "Cargo.toml").read_text(encoding="utf-8")
    if not re.search(r'(?m)^default\s*=\s*\[[^\]\n]*"mt5-local"', text):
        raise ValueError("La configuration locale mt5-local manque après la fusion.")


def prepare(requested=None):
    key = launcher_key(LAUNCHER.read_text(encoding="utf-8-sig"))
    current = checkout(key)
    clean(current)
    current_version = manifest_version(current)
    available = releases()
    version = requested.removeprefix("v") if requested else max(available, key=version_key)
    if version not in available:
        raise ValueError(f"Le tag officiel v{version} est introuvable.")
    if version_key(version) <= version_key(current_version):
        print(f"DegenView MT5 {current_version} est déjà à jour pour cette sélection.")
        return
    candidate_key = suffix(version)
    repo = checkout(candidate_key)
    plan_path = WORK / f"{candidate_key}.json"
    base = head(current)
    tag = f"refs/tags/v{version}"
    plan = {"key": candidate_key, "version": version, "from": key, "base": base, "tag": available[version]}
    print(f"Préparation de {version} à partir de {current_version} dans {repo.name}.", flush=True)
    if repo.exists():
        if not plan_path.is_file() or json.loads(plan_path.read_text(encoding="utf-8")) != plan:
            raise ValueError(f"{repo.name} existe déjà et ne correspond pas à cette préparation.")
    else:
        git(ROOT, "clone", "--no-hardlinks", "--no-tags", "--quiet", str(current), str(repo), capture=False)
        git(repo, "remote", "set-url", "origin", UPSTREAM)
        git(repo, "switch", "-c", f"mt5/update-{candidate_key}", capture=False)
        save_json(plan_path, plan)
    git(repo, "fetch", "--no-tags", UPSTREAM, f"{tag}:{tag}", capture=False)
    if git(repo, "rev-parse", tag).stdout.strip() != plan["tag"]:
        raise ValueError("Le tag téléchargé diffère du tag annoncé par le dépôt officiel.")
    upstream = git(repo, "rev-parse", f"{tag}^{{commit}}").stdout.strip()
    if (repo / ".git/MERGE_HEAD").is_file():
        raise ValueError(f"Fusion en attente dans {repo.name}. Suivez la section « Conflit Git » du guide.")
    if head(repo) == base:
        clean(repo)
        result = git(repo, "-c", "user.name=Local MT5 Build", "-c", "user.email=mt5-build@localhost",
                     "-c", "commit.gpgsign=false", "merge", "--no-ff", "--no-edit", upstream,
                     check=False, capture=False)
        if result.returncode:
            raise ValueError(f"Fusion interrompue dans {repo.name}. Consultez la sortie Git et le guide.")
    source_ready(repo, version, base, upstream)
    env = toolchain()
    build(repo, env)
    debug = Path(env["CARGO_TARGET_DIR"]) / "debug"
    check_pine(debug / "degenview-pine-check.exe", profile(key), WORK / "verification")
    dest = binaries(candidate_key)
    dest.mkdir(exist_ok=True)
    pending = dest / "degenview-pending.exe"
    shutil.copy2(debug / "degenview.exe", pending)
    shutil.copy2(debug / "degenview-pine-check.exe", dest / "degenview-pine-check.exe")
    shutil.copy2(binaries(key) / "DegenView.ico", dest / "DegenView.ico")
    os.replace(pending, dest / EXE)
    save_json(marker(dest), dict(plan, commit=head(repo), hash=sha(dest / EXE),
                                diagnostic=sha(dest / "degenview-pine-check.exe")))
    print(f"{version} est prête. Fermez DegenView, laissez MT5 ouvert, puis choisissez « Installer ».")


def running():
    result = subprocess.run(
        ["tasklist.exe", "/FO", "CSV", "/NH", "/FI", f"IMAGENAME eq {EXE}"],
        capture_output=True, check=True,
    )
    return EXE.encode("ascii") in result.stdout.lower()


def require_closed():
    if running():
        raise ValueError("Fermez DegenView normalement et laissez MetaTrader 5 ouvert, puis réessayez.")


def check_db(conn):
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite a signalé un problème d’intégrité dans le profil.")


def copy_profile(source, backup, target):
    ignored = shutil.ignore_patterns("degenview.sqlite", "degenview.sqlite-wal", "degenview.sqlite-shm",
                                     "alert_runtime.lock")
    shutil.copytree(source, backup, ignore=ignored)
    database = source / "degenview.sqlite"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as original:
        with closing(sqlite3.connect(backup / database.name)) as snapshot:
            original.backup(snapshot)
            check_db(snapshot)
    shutil.copytree(backup, target, ignore=shutil.ignore_patterns("startup.log", "crash.log"))
    for path in backup.rglob("*"):
        if path.is_file() and path.name not in {"startup.log", "crash.log"}:
            if sha(path) != sha(target / path.relative_to(backup)):
                raise ValueError(f"Copie de profil différente : {path.relative_to(backup)}")


def replace_launcher(content):
    pending = LAUNCHER.with_suffix(".update-pending")
    pending.write_bytes(content)
    os.replace(pending, LAUNCHER)


def start_launcher():
    return subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-File", str(LAUNCHER)],
        cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
    )


def check_startup(process, log, version, previous_stamp=None):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if process.poll() not in (None, 0):
            raise ValueError("Le lanceur DegenView a renvoyé une erreur.")
        if log.is_file() and log.stat().st_mtime_ns != previous_stamp:
            contents = log.read_text(encoding="utf-8", errors="replace")
            if f"DegenView {version} " in contents and "first frame presented" in contents and running():
                return
        time.sleep(1)
    raise ValueError(f"Le démarrage de DegenView {version} n’a pas pu être confirmé.")


def install(check_only=False):
    original_bytes = LAUNCHER.read_bytes()
    original = original_bytes.decode("utf-8-sig")
    active = launcher_key(original)
    clean(checkout(active))
    base = head(checkout(active))
    options = []
    for file in ROOT.glob("DegenView-MT5-*-bin/update-ready.json"):
        ready = json.loads(file.read_text(encoding="utf-8"))
        if ready["from"] == active and ready["base"] == base:
            options.append(ready)
    if not options:
        raise ValueError("Aucune version préparée ne correspond à la version et au code actifs.")
    ready = max(options, key=lambda option: version_key(option["version"]))
    version = ready["version"]
    key = suffix(version)
    folder = binaries(key)
    clean(checkout(key))
    if head(checkout(key)) != ready["commit"] or sha(folder / EXE) != ready["hash"]:
        raise ValueError("Le code ou le binaire préparé a changé. Relancez la préparation.")
    executable = folder / "degenview-pine-check.exe"
    if sha(executable) != ready["diagnostic"]:
        raise ValueError("L’exécutable de vérification a changé. Relancez la préparation.")
    if check_only:
        print(f"{version} est prête à être installée depuis {active}.")
        return
    require_closed()
    target = profile(key)
    migrated = target / ".mt5-update-profile.json"
    if target.exists():
        if not migrated.is_file():
            raise ValueError(f"{target.name} existe déjà et son origine est inconnue. Consultez le guide.")
        record = json.loads(migrated.read_text(encoding="utf-8"))
        if (record["from"], record["to"]) != (active, key):
            raise ValueError(f"{target.name} vient d’une autre migration. Le dossier est conservé.")
        if input("Réutiliser le profil déjà créé ? Les deux profils resteront distincts [o/N] : ").strip().lower() != "o":
            return
        backup = ROOT / record["backup"]
        check_pine(executable, target, WORK / "verification")
    else:
        # Valide aussi les scripts modifiés depuis la préparation.
        check_pine(executable, profile(active), WORK / "verification")
        require_closed()
        backup = ROOT / f"DegenView-MT5-profile-backup-before-{key}-{datetime.now():%Y%m%d-%H%M%S}"
        copy_profile(profile(active), backup, target)
        save_json(migrated, {"from": active, "to": key, "backup": backup.name})
    require_closed()
    saved = ROOT / f"Lancer-DegenView-MT5-{active}.ps1"
    if not saved.exists():
        saved.write_bytes(original_bytes)
    if launcher_key(saved.read_text(encoding="utf-8-sig")) != active:
        raise ValueError(f"Le lanceur de retour {saved.name} ne correspond pas à {active}.")
    updated = PROFILE_PATH.sub(lambda _: target.name, BIN_PATH.sub(lambda _: folder.name, original))
    if launcher_key(updated) != key:
        raise ValueError("Le lanceur préparé n’a pas pu être vérifié.")
    log = target / "startup.log"
    stamp = log.stat().st_mtime_ns if log.is_file() else None
    require_closed()
    replace_launcher(updated.encode("utf-8"))
    try:
        check_startup(start_launcher(), log, version, stamp)
    except (Exception, KeyboardInterrupt):
        replace_launcher(original_bytes)
        if not running():
            start_launcher()
        print(f"L’ancien lanceur a été rétabli. La copie de profil est conservée dans {target.name}.")
        raise
    print(f"DegenView {version} est ouvert. Sauvegarde : {backup.name}")
    check_calendar()


def previous():
    require_closed()
    current_bytes = LAUNCHER.read_bytes()
    active = launcher_key(current_bytes.decode("utf-8-sig"))
    plan = marker(binaries(active))
    if not plan.is_file():
        raise ValueError("Pour cette version, utilisez le raccourci de retour déjà présent dans le dossier.")
    key = json.loads(plan.read_text(encoding="utf-8"))["from"]
    saved = ROOT / f"Lancer-DegenView-MT5-{key}.ps1"
    version = manifest_version(checkout(key))
    content = saved.read_bytes()
    if launcher_key(content.decode("utf-8-sig")) != key:
        raise ValueError("Le lanceur de retour ne correspond pas au profil attendu.")
    log = profile(key) / "startup.log"
    stamp = log.stat().st_mtime_ns if log.is_file() else None
    replace_launcher(content)
    try:
        check_startup(start_launcher(), log, version, stamp)
    except (Exception, KeyboardInterrupt):
        replace_launcher(current_bytes)
        if not running():
            start_launcher()
        raise
    print(f"DegenView {version} est ouvert. Le profil de la version quittée reste disponible.")


def check_calendar():
    try:
        path = Path(os.environ["APPDATA"]) / "MetaQuotes/Terminal/Common/Files/DegenView-Fusion-Calendar.tsv"
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        name, timestamp = lines[0].split("\t")
        age = time.time() - int(timestamp)
        if name != "DegenViewCalendar1" or lines[-1] != "END" or not -5 <= age <= 180:
            raise ValueError("Export périmé ou incomplet.")
        print(f"Calendrier natif MT5 : export récent, {len(lines) - 2} événement(s).")
    except (OSError, KeyError, ValueError, IndexError):
        print("Calendrier natif MT5 : export récent non détecté. Vérifiez le module dans MetaTrader.")


def verify():
    key = launcher_key(LAUNCHER.read_text(encoding="utf-8-sig"))
    version = manifest_version(checkout(key))
    uri = (profile(key) / "degenview.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as database:
        check_db(database)
    print(f"DegenView MT5 {version} | intégrité du profil OK | DegenView ouvert : {'oui' if running() else 'non'}")
    check_calendar()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=("preparer", "installer", "retour", "verifier", "prete"))
    parser.add_argument("version", nargs="?", help="Version à préparer, par exemple 0.6.0-rc.50")
    args = parser.parse_args()
    actions = {"preparer": lambda: prepare(args.version), "installer": install, "retour": previous,
               "verifier": verify, "prete": lambda: install(check_only=True)}
    if args.action:
        actions[args.action]()
        return
    options = {"1": "preparer", "2": "installer", "3": "retour", "4": "verifier"}
    while True:
        print("\nDegenView MT5\n1. Préparer la dernière version officielle\n2. Installer la version préparée"
              "\n3. Revenir à la version précédente\n4. Vérifier la version active\n0. Quitter")
        selected = input("Votre choix : ").strip()
        if selected == "0":
            return
        if selected in options:
            try:
                actions[options[selected]]()
            except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as error:
                print(f"Arrêt : {error}", file=sys.stderr)


if __name__ == "__main__":
    try:
        WORK.mkdir(exist_ok=True)
        with (WORK / "update.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            main()
    except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as error:
        print(f"Arrêt : {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nMise à jour interrompue.", file=sys.stderr)
        sys.exit(1)
