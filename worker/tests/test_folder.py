import os
import time

from app.domain.models import ItemSource

from secretary_worker.folder import NOT_IMPORTED, FolderSource

PDF = b"%PDF-1.4\n% scan\n%%EOF\n"


def age(path, seconds=60):
    t = time.time() - seconds
    os.utime(path, (t, t))


def test_moves_files_into_the_archive(db, files, audit, tmp_path):
    inbox = tmp_path / "nextcloud" / "Inbox"
    (inbox / "phone").mkdir(parents=True)
    (inbox / "phone" / "scan.pdf").write_bytes(PDF)
    (inbox / "fresh.pdf").write_bytes(PDF + b"fresh")  # still being written
    (inbox / ".scan.pdf.part").write_bytes(b"partial")
    for p in [inbox / "phone" / "scan.pdf", inbox / ".scan.pdf.part"]:
        age(p)

    src = FolderSource(db, files, inbox, audit)
    assert src.poll() == 1
    assert not (inbox / "phone" / "scan.pdf").exists()
    assert (inbox / "fresh.pdf").exists() and (inbox / ".scan.pdf.part").exists()
    with db.uow() as u:
        item = u.items.find_external(ItemSource.FOLDER.value, "phone/scan.pdf")
        doc = u.documents.list(item_id=item.id)[0]
    assert files.read(doc.storage_path) == PDF


def test_duplicates_and_unsupported_are_set_aside(db, files, audit, tmp_path):
    inbox = tmp_path / "Inbox"
    inbox.mkdir()
    for name, data in [("a.pdf", PDF), ("b.pdf", PDF), ("c.zip", b"PK\x03\x04\x00\x00")]:
        (inbox / name).write_bytes(data)
        age(inbox / name)
    src = FolderSource(db, files, inbox, audit)
    assert src.poll() == 1
    aside = sorted(p.name for p in (inbox / NOT_IMPORTED).iterdir())
    assert len(aside) == 4  # the duplicate and the zip, each with a note
    notes = " ".join((inbox / NOT_IMPORTED / n).read_text() for n in aside if n.endswith(".txt"))
    assert "already in the archive" in notes and "only PDF" in notes
    assert src.poll() == 0  # the reject folder is not read again
