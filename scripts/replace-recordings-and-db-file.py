import argparse
import os
import platform
import shutil

from pathlib import Path

"""This script restores Meetily recordings and database from a backup/source folder.

Usage:
    # Auto-find and use meetily-backup folder in Downloads (renames meetily-backup-<date> if needed)
    python replace-recordings-and-db-file.py

    # Restore from a specific folder
    python replace-recordings-and-db-file.py /path/to/source

    # Preview what would happen without making changes
    python replace-recordings-and-db-file.py --dry-run
"""


def get_recordings_base_dir() -> Path:
    """
    Get the base meetily-recordings directory based on the current platform.

    Returns:
        Path to the meetily-recordings directory.
    """
    system = platform.system()

    if system == "Windows":
        userprofile = os.environ.get("USERPROFILE", "")
        return Path(userprofile) / "Music" / "meetily-recordings"
    elif system == "Darwin":
        return Path.home() / "Movies" / "meetily-recordings"
    elif system == "Linux":
        return Path.home() / "Documents" / "meetily-recordings"
    else:
        raise RuntimeError(f"Unsupported platform: {system}")


def get_db_dir() -> Path:
    """Get the Meetily database directory.

    Returns:
        Path to the com.meetily.ai directory containing the database.
    """
    system = platform.system()
    if system == "Windows":
        return Path(os.environ.get("APPDATA", "")) / "com.meetily.ai"
    elif system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "com.meetily.ai"
    else:
        return Path.home() / ".local" / "share" / "com.meetily.ai"


def get_downloads_dir() -> Path:
    """Get the Downloads directory for the current platform."""
    system = platform.system()
    if system == "Windows":
        return Path(os.environ.get("USERPROFILE", "")) / "Downloads"
    else:
        return Path.home() / "Downloads"


def find_and_rename_backup_folder(dry_run: bool = False) -> Path | None:
    """
    Find a meetily-backup-<date> folder in Downloads and rename it to meetily-backup.

    Args:
        dry_run: If True, only print what would happen.

    Returns:
        Path to the meetily-backup folder, or None if not found.
    """
    downloads = get_downloads_dir()

    # First check if meetily-backup already exists
    target = downloads / "meetily-backup"
    if target.exists():
        print(f"  Found existing: {target}")
        return target

    # Look for meetily-backup-<date> folders
    backup_folders = sorted(
        downloads.glob("meetily-backup-*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True  # Most recent first
    )

    if not backup_folders:
        print(f"  No meetily-backup folder found in {downloads}")
        return None

    # Use the most recent one
    source = backup_folders[0]
    print(f"  Found: {source.name}")

    if dry_run:
        print(f"  [DRY RUN] Would rename to: {target}")
        return source  # Return source for dry run

    # Remove existing meetily-backup if it exists (shouldn't happen, but just in case)
    if target.exists():
        shutil.rmtree(target)

    # Rename the folder
    source.rename(target)
    print(f"  Renamed to: {target}")
    return target


def restore_recordings(source_dir: Path, dry_run: bool = False) -> bool:
    """
    Copy meetily-recordings folder to the platform-specific location.

    Args:
        source_dir: Path to the source directory containing 'meetily-recordings'.
        dry_run: If True, only print what would happen.

    Returns:
        True if successful, False otherwise.
    """
    source_recordings = source_dir / "meetily-recordings"
    dest_recordings = get_recordings_base_dir()

    if not source_recordings.exists():
        print(f"  Warning: Source recordings folder not found: {source_recordings}")
        return False

    print(f"  Source: {source_recordings}")
    print(f"  Destination: {dest_recordings}")

    if dry_run:
        print("  [DRY RUN] Would copy recordings folder")
        return True

    # Create parent directory if needed
    dest_recordings.parent.mkdir(parents=True, exist_ok=True)

    # Remove existing recordings folder if it exists
    if dest_recordings.exists():
        print(f"  Removing existing recordings folder...")
        shutil.rmtree(dest_recordings)

    # Copy the recordings folder
    print(f"  Copying recordings folder...")
    shutil.copytree(source_recordings, dest_recordings)
    print(f"  Recordings restored successfully")
    return True


def restore_database(source_dir: Path, dry_run: bool = False) -> bool:
    """
    Replace database files with the source database.
    Removes existing .sqlite, .sqlite-shm, and .sqlite-wal files.

    Args:
        source_dir: Path to the source directory containing 'meeting_minutes.sqlite'.
        dry_run: If True, only print what would happen.

    Returns:
        True if successful, False otherwise.
    """
    source_db = source_dir / "meeting_minutes.sqlite"
    db_dir = get_db_dir()
    dest_db = db_dir / "meeting_minutes.sqlite"

    if not source_db.exists():
        print(f"  Warning: Source database not found: {source_db}")
        return False

    print(f"  Source: {source_db}")
    print(f"  Destination: {dest_db}")

    # Files to remove
    db_files_to_remove = [
        db_dir / "meeting_minutes.sqlite",
        db_dir / "meeting_minutes.sqlite-shm",
        db_dir / "meeting_minutes.sqlite-wal",
    ]

    if dry_run:
        for f in db_files_to_remove:
            if f.exists():
                print(f"  [DRY RUN] Would remove: {f}")
        print(f"  [DRY RUN] Would copy database to: {dest_db}")
        return True

    # Create directory if needed
    db_dir.mkdir(parents=True, exist_ok=True)

    # Remove existing database files
    for f in db_files_to_remove:
        if f.exists():
            print(f"  Removing: {f.name}")
            f.unlink()

    # Copy the new database
    print(f"  Copying database...")
    shutil.copy2(source_db, dest_db)
    print(f"  Database restored successfully")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Restore Meetily recordings and database from a backup folder."
    )
    parser.add_argument(
        "source",
        type=Path,
        nargs="?",
        default=None,
        help="Source folder (optional - auto-finds meetily-backup in Downloads if not provided)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without actually making them"
    )

    args = parser.parse_args()

    if args.source:
        source_dir = args.source.resolve()
        if not source_dir.exists():
            print(f"Error: Source directory does not exist: {source_dir}")
            exit(1)
    else:
        # Auto-find and rename backup folder in Downloads
        print("Looking for backup folder in Downloads...")
        source_dir = find_and_rename_backup_folder(args.dry_run)
        if not source_dir:
            print("Error: No backup folder found. Please provide a source path.")
            exit(1)
        print()

    print(f"Restoring Meetily data from: {source_dir}")
    if args.dry_run:
        print("[DRY RUN MODE - No changes will be made]")
    print()

    print("Restoring recordings...")
    recordings_ok = restore_recordings(source_dir, args.dry_run)
    print()

    print("Restoring database...")
    database_ok = restore_database(source_dir, args.dry_run)
    print()

    if recordings_ok and database_ok:
        print("Restore completed successfully!")
    elif recordings_ok or database_ok:
        print("Restore partially completed (see warnings above)")
    else:
        print("Restore failed (see warnings above)")
