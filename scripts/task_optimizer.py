"""Keep one hash-linked optimizer history in a task's state directory."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


ROOT = "root"


def digest(parent, recipe):
    data = b"hacker-optimizer\0" + parent.encode("ascii") + b"\0" + recipe
    return hashlib.sha256(data).hexdigest()


def initialize(db, directory):
    # Only the first successful write imports the old numbered snapshots.
    db.execute("""CREATE TABLE revisions (
        id TEXT PRIMARY KEY NOT NULL, parent TEXT UNIQUE NOT NULL,
        recipe BLOB NOT NULL, legacy_number INTEGER UNIQUE
    )""")
    parent = ROOT
    numbered = sorted((int(p.stem), p) for p in directory.glob("*.md")
                      if p.stem.isascii() and p.stem.isdecimal())
    for expected, (number, path) in enumerate(numbered, start=1):
        if number != expected:
            raise ValueError(f"legacy history has a gap or duplicate at revision {expected}")
        recipe = path.read_bytes()
        recipe.decode("utf-8")
        revision = digest(parent, recipe)
        db.execute("INSERT INTO revisions VALUES (?, ?, ?, ?)", (revision, parent, recipe, number))
        parent = revision


def lookup(db, ref):
    if ref is None:
        row = db.execute("""SELECT r.id, r.parent, r.recipe FROM revisions AS r
                            WHERE NOT EXISTS (SELECT 1 FROM revisions AS child WHERE child.parent = r.id)""").fetchone()
    elif ref.isascii() and ref.isdecimal() and len(ref) < 20:
        row = db.execute("SELECT id, parent, recipe FROM revisions WHERE legacy_number = ?", (ref,)).fetchone()
    else:
        row = db.execute("SELECT id, parent, recipe FROM revisions WHERE id = ?", (ref,)).fetchone()
    if row is None:
        if ref is None:
            return None, None, None
        raise ValueError(f"unknown optimizer revision {ref}")
    revision, parent, recipe = row
    if digest(parent, recipe) != revision:
        raise ValueError(f"hash mismatch for optimizer revision {revision}")
    return revision, parent, recipe


def run(args):
    directory = args.task_state / "optimizer"
    database = directory / "history.sqlite3"
    writing = args.command == "save"
    if writing:
        recipe = args.recipe.read_bytes()
        if not recipe.decode("utf-8").strip():
            raise ValueError("the optimizer recipe is empty")
        directory.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database)
    elif not database.exists():
        return show_legacy(directory, args.revision)
    else:
        connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)

    with closing(connection) as db, db:
        db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
        initialized = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='revisions'").fetchone()
        if not initialized:
            # A rolled-back first save can leave an empty database alongside legacy files.
            if not writing:
                return show_legacy(directory, args.revision)
            initialize(db, directory)
        if not writing:
            return show(db, args.revision)
        head, previous, current = lookup(db, None)
        parent = ROOT if args.parent in (ROOT, "0") else lookup(db, args.parent)[0]
        if current == recipe and parent in (head, previous):
            return {"revision": head, "parent": None if previous == ROOT else previous}
        if parent != (head or ROOT):
            raise ValueError(f"stale parent {args.parent}; current revision is {head or ROOT}")
        revision = digest(parent, recipe)
        db.execute("INSERT INTO revisions VALUES (?, ?, ?, NULL)", (revision, parent, recipe))
        return {"revision": revision, "parent": head}


def show_legacy(directory, ref):
    with closing(sqlite3.connect(":memory:")) as memory:
        initialize(memory, directory)
        return show(memory, ref)


def show(db, ref):
    revision, parent, recipe = lookup(db, ref)
    return {"revision": revision, "parent": None if parent == ROOT else parent,
            "recipe": recipe.decode("utf-8") if recipe is not None else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_state", type=Path, help="durable directory for one target task")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("show", help="read the latest or a pinned revision")
    read.add_argument("--revision", help="full SHA-256 hash or historical numeric pin")
    append = commands.add_parser("save", help="append a complete UTF-8 Markdown recipe")
    append.add_argument("recipe", type=Path)
    append.add_argument("--parent", required=True, help="current revision hash, or root for first use")
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
