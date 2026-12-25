"""Import local-only data, or learn from stable board frames without clicking."""
import argparse
from pathlib import Path
from shutil import copyfileobj
import time

import autoplay as game
from autoplay_ui import CONTROLS


def import_local(source, fixtures=False):
    source = source.resolve(strict=True)
    if not (source / "libs").is_dir():
        raise SystemExit("Specify the old autoplay_data folder containing libs/")
    paths = {Path("libs", theme, "symbols-v1.bin") for theme in ("cream", "gold", "cookie")}
    paths.update(Path(name + ".png") for _, name, _, _ in CONTROLS)
    if fixtures:
        paths.update(Path(name + ".png") for name in (
            "gold-moving-sheep", "gold-midgame", "ice-reference", "ice-bucket",
            "check_1040", "cookie-reference"))
    count = 0
    for relative in sorted(paths):
        src, dst = source / relative, game.DATA / relative
        if not src.is_file() or not src.resolve().is_relative_to(source):
            continue
        if dst.exists() or not dst.resolve().is_relative_to(game.DATA.resolve()):
            continue
        if relative.suffix == ".bin" and not game.SymbolLibrary(src.parent).refs:
            print("Ignoring invalid library", relative)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as inp, dst.open("xb") as out:
            copyfileobj(inp, out)
        count += 1
    print("Imported", count, "local files. Existing files were kept.")


def calibrate():
    player = game.AutoPlayer(live=False)
    previous = None
    for _ in range(6):
        _, img = game.capture()
        if game.popup_state(img) or not game.looks_like_board(img):
            raise SystemExit("A stationary, unobstructed board is required.")
        try:
            view, _, _, library = player.analyze(img)
        except ValueError as error:
            print("Waiting:", error)
            previous = None
        else:
            if player.theme in ("ice", "bubble"):
                raise SystemExit("This theme requires existing cream templates.")
            key = (player.theme, game._signature(view), len(library.refs))
            if previous == key and library.refs:
                disk = game.SymbolLibrary(library.path.parent)
                if disk.warning:
                    raise SystemExit("Check and back up the existing library: " + disk.warning)
                disk.accept(library.refs)
                if disk.dirty or not disk.path.is_file():
                    raise SystemExit("Could not save templates.")
                print("Saved", player.theme, len(disk.refs), "templates. Verify with dry.")
                return
            previous = key
        time.sleep(.45)
    raise SystemExit("No stable observation. Try a board with an empty tray or import local templates.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source", type=Path)
    mode.add_argument("--calibrate", action="store_true")
    parser.add_argument("--fixtures", action="store_true", help="include local regression frames")
    args = parser.parse_args()
    if args.source:
        import_local(args.source, args.fixtures)
    elif args.fixtures:
        parser.error("--fixtures requires --source")
    else:
        calibrate()
