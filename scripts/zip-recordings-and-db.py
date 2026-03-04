import argparse
import os
import platform
import shutil
import sqlite3
import subprocess
import tempfile
import webbrowser
import zipfile

from tqdm import tqdm
from pathlib import Path

# Changes the database paths from one username to another. Since the paths are stored in the database.
# Opening it in the app on my gaming pc doesn't work since the paths are invalid on the new PC. This fixes that.
# Zip recordings folder and .sqlite file all in once. Open the folder afterwards. Open WeTransfer website.

"""This script creates a backup of Meetily recordings and database, updating paths if needed.
    # Set/replace username in paths (auto-detects current username)
    python zip-recordings-and-db.py --edit-name <user>

    # Skip conversion (just backup)
    python zip-recordings-and-db.py --no-convert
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
    
def get_default_db_path() -> Path:
    """Get the default Meetily database path.
    
    Returns:
        Path to the meeting_minutes.sqlite database file.
    """
    system = platform.system()
    if system == "Windows":
        return Path(os.environ.get("APPDATA", "")) / "com.meetily.ai" / "meeting_minutes.sqlite"
    elif system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "com.meetily.ai" / "meeting_minutes.sqlite"
    else:
        return Path.home() / ".local" / "share" / "com.meetily.ai" / "meeting_minutes.sqlite"
    
def open_directory(path: Path) -> None:
    """
    Open the specified directory in the system file explorer.

    Args:
        path: Path to the directory to open.
    """
    system = platform.system()

    if system == "Windows":
        subprocess.run(["explorer", str(path)])
    elif system == "Darwin":
        subprocess.run(["open", str(path)])
    elif system == "Linux":
        subprocess.run(["xdg-open", str(path)])


def open_wetransfer() -> None:
    """Open WeTransfer website in the default browser."""
    webbrowser.open("https://wetransfer.com/")


def detect_username_from_db(db_path: Path) -> str | None:
    """
    Detect the current username from folder_path entries in the database.

    Args:
        db_path: Path to the database.

    Returns:
        The detected username, or None if no paths found.
    """
    import re

    if not db_path.exists():
        return None

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Get a sample folder_path from the meetings table
    cursor.execute("SELECT folder_path FROM meetings WHERE folder_path IS NOT NULL LIMIT 1")
    row = cursor.fetchone()
    conn.close()

    if not row or not row[0]:
        return None

    path = row[0]

    # Try to extract username from Windows-style path: C:\Users\USERNAME\...
    win_match = re.search(r'[/\\]Users[/\\]([^/\\]+)[/\\]', path)
    if win_match:
        return win_match.group(1)

    # Try macOS/Linux style: /Users/USERNAME/... or /home/USERNAME/...
    unix_match = re.search(r'/(?:Users|home)/([^/]+)/', path)
    if unix_match:
        return unix_match.group(1)

    return None


def update_db_paths(db_path: Path, old_username: str, new_username: str) -> Path:
    """
    Copy the database and update folder_path references from old username to new username.

    Args:
        db_path: Path to the original database.
        old_username: The username to replace (e.g., "JRT").
        new_username: The new username (e.g., "jensr").

    Returns:
        Path to the modified database copy.
    """
    # Create a temp copy of the database
    temp_dir = tempfile.mkdtemp()
    temp_db_path = Path(temp_dir) / "meeting_minutes.sqlite"
    shutil.copy2(db_path, temp_db_path)

    print(f"Updating paths: replacing '{old_username}' with '{new_username}'")

    # Update the paths in the database
    conn = sqlite3.connect(temp_db_path)
    cursor = conn.cursor()

    # Update folder_path in meetings table
    # Handle both Windows path styles (with backslash and forward slash)
    cursor.execute("""
        UPDATE meetings
        SET folder_path = REPLACE(folder_path, ?, ?)
        WHERE folder_path LIKE ?
    """, (f"\\Users\\{old_username}\\", f"\\Users\\{new_username}\\", f"%\\Users\\{old_username}\\%"))

    rows_updated = cursor.rowcount
    print(f"  Updated {rows_updated} meeting paths (backslash style)")

    # Also handle forward slash style paths
    cursor.execute("""
        UPDATE meetings
        SET folder_path = REPLACE(folder_path, ?, ?)
        WHERE folder_path LIKE ?
    """, (f"/Users/{old_username}/", f"/Users/{new_username}/", f"%/Users/{old_username}/%"))

    rows_updated_fwd = cursor.rowcount
    print(f"  Updated {rows_updated_fwd} meeting paths (forward slash style)")

    conn.commit()
    conn.close()

    return temp_db_path

def create_backup_zip(output_path: Path = None, old_username: str = None, new_username: str = None) -> Path:
    """
    Create a zip file containing the recordings folder and database.

    Args:
        output_path: Optional path for the zip file. Defaults to Desktop.
        old_username: Username to replace in database paths (e.g., "JRT").
        new_username: New username for database paths (e.g., "jensr").

    Returns:
        Path to the created zip file.
    """
    from datetime import datetime

    recordings_dir = get_recordings_base_dir()
    db_path = get_default_db_path()
    temp_db_path = None

    # Default output to Desktop/meetily_backups folder
    if output_path is None:
        system = platform.system()
        if system == "Windows":
            desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
        else:
            desktop = Path.home() / "Desktop"

        backup_folder = desktop / "meetily_backups"
        backup_folder.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = backup_folder / f"meetily-backup-{timestamp}.zip"

    print(f"Creating backup zip at: {output_path}")

    # If username replacement is needed, create modified database copy
    if old_username and new_username and db_path.exists():
        temp_db_path = update_db_paths(db_path, old_username, new_username)
        db_to_zip = temp_db_path
    else:
        db_to_zip = db_path

    # Collect all files first for progress bar
    files_to_zip = []
    if recordings_dir.exists():
        for file_path in recordings_dir.rglob('*'):
            if file_path.is_file():
                arcname = Path("meetily-recordings") / file_path.relative_to(recordings_dir)
                files_to_zip.append((file_path, arcname))

    if db_to_zip.exists():
        files_to_zip.append((db_to_zip, Path("meeting_minutes.sqlite")))

    if not files_to_zip:
        print("Warning: No files found to backup")
        return output_path

    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for file_path, arcname in tqdm(files_to_zip, desc="Zipping files", unit="file"):
            zipf.write(file_path, arcname)

    # Clean up temp database if created
    if temp_db_path and temp_db_path.exists():
        temp_dir = temp_db_path.parent
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"Backup created: {output_path}")
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Backup Meetily recordings and database with optional username path conversion."
    )
    parser.add_argument(
        "--edit-name",
        dest="new_username",
        help="New username to replace in database paths (auto-detects current username)"
    )
    parser.add_argument(
        "--no-convert",
        action="store_true",
        help="Skip username conversion, just create backup"
    )

    args = parser.parse_args()

    print("Creating Meetily backup...")

    old_username = None
    new_username = None

    if args.new_username and not args.no_convert:
        # Detect current username from database
        db_path = get_default_db_path()
        old_username = detect_username_from_db(db_path)

        if old_username:
            new_username = args.new_username
            print(f"  Path conversion: {old_username} -> {new_username}")
        else:
            print("  Warning: Could not detect current username from database paths")
            print("  Skipping path conversion")
    elif not args.no_convert and not args.new_username:
        print("  No --edit-name provided, skipping path conversion")

    print()

    # Create the zip file with path updates
    zip_path = create_backup_zip(
        old_username=old_username,
        new_username=new_username
    )

    print()
    print("Opening zip location in explorer...")
    open_directory(zip_path.parent)

    print("Opening WeTransfer...")
    open_wetransfer()

    print()
    print("Done! Upload the zip file to WeTransfer.")