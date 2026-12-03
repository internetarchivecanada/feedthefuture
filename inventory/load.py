"""Load the saved capture-index pages (pages/ for feedthefuture.gov, pages_s3/ for the uploads host) into one SQLite file, inventory.db, table cap.

    python3 load.py

Columns: urlkey, ts, original, mime, status, digest, length (the stored record's size, compressed; not the file's size).
Safe to re-run: it rebuilds the table from the pages on disk.
"""
import glob, gzip, os, sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "inventory.db")


def rows():
    for path in sorted(glob.glob(os.path.join(HERE, "pages", "p*.txt.gz")) + glob.glob(os.path.join(HERE, "pages_s3", "p*.txt.gz"))):
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line:
                    continue
                left = line.split(" ", 2)              # urlkey, timestamp, rest
                if len(left) < 3:
                    continue
                right = left[2].rsplit(" ", 4)         # original, mime, status, digest, length
                if len(right) < 5:
                    continue
                try:
                    ln = int(right[4])
                except ValueError:
                    ln = None
                yield (left[0], left[1], right[0], right[1].lower(), right[2], right[3], ln)


def main():
    if os.path.exists(DB):
        os.remove(DB)
    db = sqlite3.connect(DB)
    db.execute("create table cap(urlkey text, ts text, original text, mime text, status text, digest text, length integer)")
    n = 0
    batch = []
    for r in rows():
        batch.append(r)
        if len(batch) >= 200000:
            db.executemany("insert into cap values(?,?,?,?,?,?,?)", batch)
            n += len(batch)
            batch = []
    db.executemany("insert into cap values(?,?,?,?,?,?,?)", batch)
    n += len(batch)
    db.execute("create index cap_key on cap(urlkey, ts)")
    db.execute("create index cap_ts on cap(ts)")
    db.commit()
    print("rows:", n)
    print("index pages on disk: site", len(glob.glob(os.path.join(HERE, "pages", "p*.txt.gz"))), " uploads host", len(glob.glob(os.path.join(HERE, "pages_s3", "p*.txt.gz"))))


if __name__ == "__main__":
    main()
