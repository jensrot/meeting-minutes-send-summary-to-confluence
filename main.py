#!/usr/bin/env python3
"""
Meetily Automation - Export meeting summaries to Confluence.

Usage:
    python main.py list                     # List all meetings
    python main.py scrape                   # Interactive: select meeting to scrape
    python main.py scrape -a                # Scrape all summaries to JSON
    python main.py scrape --meeting-id ID   # Scrape specific meeting by ID
    python main.py export                   # Interactive: select meeting to export
    python main.py export -a                # Export all meetings to Confluence
    python main.py export --meeting-id ID   # Export specific meeting by ID
    python main.py test                     # Test Confluence connection
    python main.py init                     # Create .env template
"""
import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

import questionary
from questionary import Style

from config import Config, setup_logging, create_env_template
from db_scraper import DatabaseScraper, MeetingSummary, get_default_db_path
from confluence_exporter import ConfluenceExporter

# Custom style for the selection menu
MENU_STYLE = Style([
    ('qmark', 'fg:cyan bold'),
    ('question', 'bold'),
    ('answer', 'fg:cyan bold'),
    ('pointer', 'fg:cyan bold'),
    ('highlighted', 'fg:cyan bold'),
    ('selected', 'fg:green'),
])


def select_meeting_interactive(scraper: DatabaseScraper, filter_with_summary: bool = True) -> str | None:
    """Display arrow-key navigable list of meetings.

    Args:
        scraper: DatabaseScraper instance
        filter_with_summary: If True, only show meetings that have summaries

    Returns:
        Selected meeting ID, or None if cancelled
    """
    meetings = scraper.get_meetings()
    if not meetings:
        print("No meetings found")
        return None

    # Filter to only meetings with summaries if requested
    if filter_with_summary:
        meetings = [m for m in meetings if scraper.get_summary(m["id"]) is not None]
        if not meetings:
            print("No meetings with summaries found")
            return None

    # Build choices for questionary
    choices = []
    for meeting in meetings:
        has_summary = scraper.get_summary(meeting["id"]) is not None
        status = "✓" if has_summary else "○"
        label = f"{status} {meeting['title']}"
        choices.append(questionary.Choice(title=label, value=meeting["id"]))

    # Show interactive selection
    selected_id = questionary.select(
        "Select a meeting:",
        choices=choices,
        style=MENU_STYLE,
        instruction="(↑↓ to move, Enter to select, Ctrl+C to cancel)",
    ).ask()

    if selected_id is None:
        print("Cancelled")
        return None

    # Find and display selected meeting title
    selected = next((m for m in meetings if m["id"] == selected_id), None)
    if selected:
        print(f"Selected: {selected['title']}")

    return selected_id

def cmd_list(**_) -> int: 
    """List all meetings in command line"""
    scraper = DatabaseScraper()
    if not scraper.check_database():
        print(f"Database not found: {scraper.db_path}")
        return 1

    meetings = scraper.get_meetings()
    if not meetings:
        print("No meetings found")
        return 1

    print(f"Found {len(meetings)} meetings:\n")
    for meeting in meetings:
        has_summary = scraper.get_summary(meeting["id"]) is not None
        status = "[SUMMARY]" if has_summary else "[NO-SUMMARY]"
        print(f"  {status} {meeting['id']} {meeting['title']}")
    return 0

# TODO: update existing scraped summary
def cmd_scrape(config: Config, meeting_id: str = None, all_meetings: bool = False, **_) -> int:
    """Scrape summaries to JSON"""
    scraper = DatabaseScraper()

    if not scraper.check_database():
        print(f"Database not found: {scraper.db_path}")
        return 1

    # Scrape specific summary by ID
    if meeting_id:
        summary = scraper.get_meeting_summary(meeting_id)
        summaries = [summary] if summary else []
    elif all_meetings:
        # Scrape all summaries
        summaries = scraper.get_all_summaries()
    else:
        # Interactive selection
        meeting_id = select_meeting_interactive(scraper, filter_with_summary=True)
        if not meeting_id:
            return 1
        summary = scraper.get_meeting_summary(meeting_id)
        summaries = [summary] if summary else []

    if not summaries:
        print("No summaries found")
        return 1
    
    config.output_dir.mkdir(parents=True, exist_ok=True)
    output_file = config.output_dir / f"summaries_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump({
            "scraped_at": datetime.now().isoformat(),
            "count": len(summaries),
            "summaries": [s.to_dict() for s in summaries],
        }, f, indent=2)

    print(f"Saved {len(summaries)} summaries to {output_file}")
    return 0

def cmd_export(config: Config, meeting_id: str = None, all_meetings: bool = False, **_) -> int:
    """Export summaries to Confluence."""
    if not config.confluence.is_valid():
        print("ERROR: Confluence not configured. Set CONFLUENCE_URL, CONFLUENCE_USERNAME, CONFLUENCE_API_TOKEN, CONFLUENCE_SPACE_KEY")
        return 1

    scraper = DatabaseScraper()

    if not scraper.check_database():
        print(f"Database not found: {scraper.db_path}")
        return 1

    # Export specific summary by ID
    if meeting_id:
        summary = scraper.get_meeting_summary(meeting_id)
        summaries = [summary] if summary else []
    elif all_meetings:
        # Export all summaries
        summaries = scraper.get_all_summaries()
    else:
        # Interactive selection
        meeting_id = select_meeting_interactive(scraper, filter_with_summary=True)
        if not meeting_id:
            return 1
        summary = scraper.get_meeting_summary(meeting_id)
        summaries = [summary] if summary else []

    if not summaries:
        print("No summaries to export")
        return 1

    # Export
    exporter = ConfluenceExporter(config.confluence)
    results = exporter.export_summaries(summaries, config.confluence.update_existing)

    # Print results
    for r in results:
        if r["status"] == "error":
            print(f"  [ERROR] {r['title']}: {r.get('error')}")
        else:
            print(f"  [{r['status'].upper()}] {r['title']}")
            if "url" in r:
                print(f"          {r['url']}")
                exporter.open_summary_in_browser(r["url"])

    created = sum(1 for r in results if r["status"] == "created")
    updated = sum(1 for r in results if r["status"] == "updated")
    errors = sum(1 for r in results if r["status"] == "error")
    print(f"\nDone: {created} created, {updated} updated, {errors} errors")

    return 0 if errors == 0 else 1

def cmd_test(config: Config, **_) -> int:
    """Test Confluence connection."""
    if not config.confluence.is_valid():
        print("ERROR: Confluence not configured")
        return 1

    print(f"URL: {config.confluence.url}")
    print(f"User: {config.confluence.username}")
    print(f"Space: {config.confluence.space_key}\n")

    exporter = ConfluenceExporter(config.confluence)
    if exporter.test_connection():
        print("SUCCESS: Connected to Confluence")
        return 0
    print("FAILED: Could not connect to Confluence")
    return 1

# TODO: needed?
def cmd_init(output: str = None, **_) -> int:
    """Create a .env.example file"""
    path = create_env_template(Path(output) if output else None)
    print(f"Created template: {path}")
    return 0

# Delete specific summary
def cmd_delete(**_) -> int:
    return 0

# Customizing the cli
def main() -> int:
    parser = argparse.ArgumentParser(
        description="Meetily Automation - Export meeting summaries to Confluence",
        epilog=f"Database: {get_default_db_path()}",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    parser.add_argument("-c", "--config", type=Path, help="Path to .env file")

    sub = parser.add_subparsers(dest="command")

    sub.add_parser("list", help="List meetings")

    scrape_p = sub.add_parser("scrape", help="Scrape summaries to JSON")
    scrape_p.add_argument("--meeting-id", help="Scrape specific meeting by ID")
    scrape_p.add_argument("-a", "--all", action="store_true", dest="all_meetings", help="Scrape all summaries (no interactive selection)")

    export_p = sub.add_parser("export", help="Export to Confluence")
    export_p.add_argument("--meeting-id", help="Export specific meeting by ID")
    export_p.add_argument("-a", "--all", action="store_true", dest="all_meetings", help="Export all summaries (no interactive selection)")

    sub.add_parser("test", help="Test Confluence connection")

    init_p = sub.add_parser("init", help="Create .env template")
    init_p.add_argument("-o", "--output", help="Output path")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    config = Config.load(args.config)
    setup_logging("DEBUG" if args.verbose else config.log_level)

    commands = {
        "list": cmd_list,
        "scrape": cmd_scrape,
        "export": cmd_export,
        "test": cmd_test,
        "init": cmd_init,
    }

    return commands[args.command](
        config=config,
        meeting_id=getattr(args, "meeting_id", None),
        all_meetings=getattr(args, "all_meetings", False),
        output=getattr(args, "output", None),
    )

if __name__ == "__main__":
    sys.exit(main())
