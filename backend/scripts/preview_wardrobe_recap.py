"""Read the isolated classroom fixture without starting or modifying the demo."""
import argparse
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.modules.wardrobe.recap import snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sheet", action="store_true", help="Only render storyboard frames")
    parser.add_argument("--width", type=int, choices=[360, 720, 1080], default=720)
    args = parser.parse_args()
    state = ROOT / "data/yida-classroom/state"
    db_file = state / "public.sqlite3"
    engine = create_engine(f"sqlite:///file:{db_file.as_posix()}?mode=ro&uri=true")
    with Session(engine) as db:
        user_id = db.scalar(text("SELECT id FROM users WHERE email='lin.yu.course@example.test'"))
        if not user_id:
            raise RuntimeError("请先初始化课堂演示账号")
        story = snapshot(db, user_id, state / "uploads")
    engine.dispose()
    from app.modules.wardrobe.film.render import render
    directory = ROOT / "data/demo-output"
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / ("recap-sheet.jpg" if args.sheet else f"wardrobe-recap-{args.width}.mp4")
    render(story, dest, args.width, sheet=args.sheet)
    print(dest)


if __name__ == "__main__":
    main()
