"""Create a private, non-overwriting SQLite and uploads backup."""
import os
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Back up SQLite and uploaded files into a new private directory."

    def add_arguments(self, parser):
        parser.add_argument("--destination", required=True, help="Existing directory where a new backup directory will be created.")

    def handle(self, *args, **options):
        destination = Path(options["destination"]).expanduser().resolve()
        data_dir = Path(settings.DATA_DIR).resolve()
        if not destination.is_dir():
            raise CommandError("The destination must be an existing directory.")
        if destination == data_dir or data_dir in destination.parents:
            raise CommandError("Choose a destination outside the application data directory.")
        if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("This command only supports SQLite databases.")
        database = Path(settings.DATABASES["default"]["NAME"]).resolve()
        if not database.is_file():
            raise CommandError("The configured SQLite database does not exist.")
        backup_dir = Path(tempfile.mkdtemp(prefix="chatsphere-backup-", dir=destination))
        os.chmod(backup_dir, 0o700)
        archive = backup_dir / "chatsphere.tar.gz"
        try:
            with tempfile.TemporaryDirectory(prefix="snapshot-", dir=backup_dir) as temp:
                snapshot = Path(temp) / "db.sqlite3"
                source_uri = "file:" + quote(database.as_posix(), safe="/:") + "?mode=ro"
                with closing(sqlite3.connect(source_uri, uri=True)) as source, closing(sqlite3.connect(str(snapshot))) as target:
                    source.backup(target)
                with tarfile.open(archive, "x:gz") as bundle:
                    bundle.add(snapshot, arcname="db.sqlite3")
                    for name in ("media", "private_uploads"):
                        path = data_dir / name
                        if path.is_symlink():
                            raise CommandError(f"Refusing to archive a symlinked {name} directory.")
                        if path.is_dir():
                            bundle.add(path, arcname=name)
                os.chmod(archive, 0o600)
        except (OSError, sqlite3.Error, tarfile.TarError) as error:
            raise CommandError(f"Backup failed: {error}. Check the backup directory before retrying.") from error
        self.stdout.write(self.style.SUCCESS(f"Backup created: {archive}"))
        self.stdout.write("The archive contains private data. Encrypt and copy it off this server; test restores separately.")
