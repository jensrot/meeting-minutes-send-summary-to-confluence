# Meetily Automation

Export meeting summaries from Meetily to Confluence.

## How It Works

Reads directly from the [Meetily](https://github.com/Zackriya-Solutions/meetily) SQLite database - no server required.

**Database Location:**
- Windows: `%APPDATA%\com.meetily.ai\meeting_minutes.sqlite`
- macOS: `~/Library/Application Support/com.meetily.ai/meeting_minutes.sqlite`
- Linux: `~/.local/share/com.meetily.ai/meeting_minutes.sqlite`

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

1. Create config from template:
   ```bash
   python main.py init
   mv .env.example .env
   ```

2. Edit `.env`:
   ```
   CONFLUENCE_URL=https://your-domain.atlassian.net
   CONFLUENCE_USERNAME=your-email@example.com
   CONFLUENCE_API_TOKEN=your-api-token
   CONFLUENCE_SPACE_KEY=MEET
   ```

**Get Confluence credentials:**
- API Token: https://id.atlassian.com/manage-profile/security/api-tokens (Create API token)
- Space Key: From URL `https://domain.atlassian.net/wiki/spaces/MEET/...`

## Usage

```bash
# List all meetings in the database
python main.py list

# Export specific meeting to Confluence
python main.py export --meeting-id abc123

# Save to a JSON file (without Confluence)
python main.py scrape
```

## Python API

```python
from db_scraper import DatabaseScraper
from confluence_exporter import ConfluenceExporter
from config import ConfluenceConfig

# Read summaries
scraper = DatabaseScraper()
summaries = scraper.get_all_summaries()

# Export to Confluence
config = ConfluenceConfig(
    url="https://your-domain.atlassian.net",
    username="your-email@example.com",
    api_token="your-api-token",
    space_key="MEET",
)
exporter = ConfluenceExporter(config)
results = exporter.export_summaries(summaries)
```

## Files

```
automation/
├── main.py               # CLI
├── db_scraper.py         # SQLite database reader
├── confluence_exporter.py # Confluence API service
├── config.py             # Configuration
└── requirements.txt
```

## Remarks
* This is a prototype, so it is not fully finished and still has flaws
* Currently working on creating a user friendly CLI