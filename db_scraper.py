# Reads the meeting summaries directly from the Meetily .sqlite database

import logging
import os
import platform
import re
import json

import sqlite3

from pathlib import Path
from typing import Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# helper function to get the default path to the .sqlite file db on each OS, 
# could put it in seperate file
def get_default_db_path() -> Path:
    """Get the default Meetily database path."""
    system = platform.system()
    if system == "Windows":
        return Path(os.environ.get("APPDATA", "")) / "com.meetily.ai" / "meeting_minutes.sqlite"
    elif system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "com.meetily.ai" / "meeting_minutes.sqlite"
    else:
        return Path.home() / ".local" / "share" / "com.meetily.ai" / "meeting_minutes.sqlite"

@dataclass    
class MeetingSummary:
    title: str
    created_at: str
    meeting_id: str
    raw_markdown: Optional[str] = None # When the meeting gets converted to a summary without any change
    summary_json: Optional[list] = None # When the meeting gets edited in the app using blocknote (change title, colors...)

    # Helper function to generate to json
    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "created_at": self.created_at,
            "meeting_id": self.meeting_id,
            "raw_markdown": self.raw_markdown,
            "summary_json": self.summary_json
        }
    
    def detect_format(self) -> str:
        """Detect summary format: 'blocknote' (edited with the app) or 'markdown' (original, nothing changed)."""
        if self.summary_json and isinstance(self.summary_json, list):
            return "blocknote"
        if self.raw_markdown and isinstance(self.raw_markdown, str):
            return "markdown"
        return "unknown"
    
    def to_confluence_html(self) -> str:
        format_type = self.detect_format()
        logger.info(f"Detected format: {format_type}")

        print(f"summary_json: {self.summary_json}, raw_markdown: {self.raw_markdown}")

        # Create a html part with standard html
        html_parts = [f"<h1>{self.title}</h1>"]
        html_parts.append(f"<p><em>Meeting Date: {self.created_at}</em></p>")

        if format_type == "blocknote":
            html_parts.append(self._blocknote_to_html(self.summary_json))
        elif format_type == "markdown":
            html_parts.append(self._markdown_to_html(self.raw_markdown))

        return "\n".join(html_parts)

    # TODO: styling
    # BlockNote color mappings (When editing something it turns to blocknote mode)
    BLOCKNOTE_COLORS = {
        "default": None, "red": "#e03e3e", "orange": "#d9730d", "yellow": "#dfab01",
        "green": "#0f7b6c", "blue": "#0b6e99", "purple": "#6940a5", "pink": "#ad1a72",
        "brown": "#64473a", "gray": "#9b9a97",
    }
    BLOCKNOTE_BG_COLORS = {
        "default": None, "red": "#fbe4e4", "orange": "#faebdd", "yellow": "#fbf3db",
        "green": "#ddedea", "blue": "#ddebf1", "purple": "#eae4f2", "pink": "#f4dfeb",
        "brown": "#e9e5e3", "gray": "#ebeced",
    }

    def _get_style_attr(self, props: dict) -> str:
        """Generate CSS style attribute from BlockNote props."""
        styles = []
        text_color = props.get("textColor", "default")
        bg_color = props.get("backgroundColor", "default")

        if text_color != "default" and text_color in self.BLOCKNOTE_COLORS:
            if color := self.BLOCKNOTE_COLORS[text_color]:
                styles.append(f"color: {color}")
        if bg_color != "default" and bg_color in self.BLOCKNOTE_BG_COLORS:
            if color := self.BLOCKNOTE_BG_COLORS[bg_color]:
                styles.append(f"background-color: {color}")

        return f' style="{"; ".join(styles)}"' if styles else ""
    
    """
    # Standard we got a:
    # headings (h1)
    # paragraphs
    # bulletListItem
    # numberedListItem
    # tables (_table_to_html)
    """
    def _blocknote_to_html(self, blocks: list) -> str:
        # Convert blocknote to html
        if not blocks:
            return ""
        
        html_parts = []
        in_list = False

        for block in blocks:
            if not isinstance(block, dict):
                continue

            block_type = block.get("type", "paragraph")
            props = block.get("props", {})
            content = self._extract_blocknote_content(block)
            children = block.get("children", [])
            style_attr = self._get_style_attr(props)

            if block_type not in ("bulletListItem", "numberedListItem") and in_list:
                html_parts.append("</ul>")
                in_list = False

            if block_type == "heading":
                level = props.get("level", 1)
                html_parts.append(f"<h{level}{style_attr}>{content}</h{level}>")
            elif block_type in ("bulletListItem", "numberedListItem"):
                if not in_list:
                    html_parts.append("<ul>")
                    in_list = True
                html_parts.append(f"<li{style_attr}>{content}</li>")
            elif block_type == "paragraph" and content:
                html_parts.append(f"<p{style_attr}>{content}</p>")
            elif block_type == "table":
                html_parts.append(self._blocknote_table_to_html(block))
            elif content:
                html_parts.append(f"<p{style_attr}>{content}</p>")

            if children:
                html_parts.append(self._blocknote_to_html(children))

        if in_list:
            html_parts.append("</ul>")

        return "\n".join(html_parts)
    
    def _extract_blocknote_content(self, block: dict) -> str:
        # Extract text content from a BlockNote block
        """Extract text content from a BlockNote block."""
        content_parts = []
        content = block.get("content", [])

        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict):
                    text = item.get("text", "")
                    styles = item.get("styles", {})
                    if styles.get("bold"):
                        text = f"<strong>{text}</strong>"
                    if styles.get("italic"):
                        text = f"<em>{text}</em>"
                    if styles.get("underline"):
                        text = f"<u>{text}</u>"
                    if styles.get("strike"):
                        text = f"<s>{text}</s>"
                    if styles.get("code"):
                        text = f"<code>{text}</code>"
                    content_parts.append(text)
                elif isinstance(item, str):
                    content_parts.append(item)

        return "".join(content_parts)

    def _blocknote_table_to_html(self, block: dict) -> str:
        # Convert a BlockNote table to html
        """Convert a BlockNote table to HTML."""
        content = block.get("content", {})
        rows = content.get("rows", [])
        if not rows:
            return ""

        header_rows = content.get("headerRows", 1)
        html_parts = ["<table border='1' cellpadding='5' cellspacing='0'>"]

        for row_idx, row in enumerate(rows):
            html_parts.append("<tr>")
            for cell in row.get("cells", []):
                tag = "th" if row_idx < header_rows else "td"
                cell_content = self._extract_cell_content(cell)
                cell_style = self._get_style_attr(cell.get("props", {})) if isinstance(cell, dict) else ""
                html_parts.append(f"<{tag}{cell_style}>{cell_content}</{tag}>")
            html_parts.append("</tr>")

        html_parts.append("</table>")
        return "\n".join(html_parts)
    
    def _extract_cell_content(self, cell) -> str:
        """Extract text from a BlockNote table cell."""
        if isinstance(cell, dict):
            parts = []
            for item in cell.get("content", []):
                if isinstance(item, dict):
                    text = item.get("text", "")
                    styles = item.get("styles", {})
                    if styles.get("bold"):
                        text = f"<strong>{text}</strong>"
                    if styles.get("italic"):
                        text = f"<em>{text}</em>"
                    parts.append(text)
                elif isinstance(item, str):
                    parts.append(item)
            return "".join(parts)
        elif isinstance(cell, list):
            return " ".join(item.get("text", "") if isinstance(item, dict) else str(item) for item in cell)
        return str(cell) if cell else ""
    

    def _markdown_to_html(self, markdown: str) -> str:
        """Convert markdown to HTML."""
        if not markdown:
            return ""

        html = markdown

        # Headers h4, h3, h2, h1
        html = re.sub(r'^#### (.+)$', r'<h4>\1</h4>', html, flags=re.MULTILINE)
        html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
        html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
        html = re.sub(r'^# (.+)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)

        # Bold and italic strong em
        html = re.sub(r'\*\*\*(.+?)\*\*\*', r'<strong><em>\1</em></strong>', html)
        html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
        html = re.sub(r'__(.+?)__', r'<strong>\1</strong>', html)
        html = re.sub(r'\*(.+?)\*', r'<em>\1</em>', html)
        html = re.sub(r'_(.+?)_', r'<em>\1</em>', html)
        html = re.sub(r'~~(.+?)~~', r'<s>\1</s>', html)

        # Code code
        html = re.sub(r'```(\w*)\n(.*?)```', r'<pre><code>\2</code></pre>', html, flags=re.DOTALL)
        html = re.sub(r'`(.+?)`', r'<code>\1</code>', html)

        # Horizontal rules hr
        html = re.sub(r'^---+$', r'<hr/>', html, flags=re.MULTILINE)
        html = re.sub(r'^\*\*\*+$', r'<hr/>', html, flags=re.MULTILINE)

        # Process lists and tables
        lines = html.split('\n')
        result_lines = []
        in_ul, in_ol, in_table = False, False, False
        table_lines = []

        for line in lines:
            stripped = line.strip()
            is_table_row = stripped.startswith('|') and stripped.endswith('|')
            is_separator_row = is_table_row and re.match(r'^\|[\s\-:|]+\|$', stripped)

            if is_table_row:
                if in_ul:
                    result_lines.append('</ul>')
                    in_ul = False
                if in_ol:
                    result_lines.append('</ol>')
                    in_ol = False
                if not in_table:
                    in_table = True
                    table_lines = []
                if not is_separator_row:
                    table_lines.append(stripped)
            else:
                if in_table:
                    result_lines.append(self._markdown_table_to_html(table_lines))
                    in_table = False
                    table_lines = []

                ul_match = re.match(r'^[-*+] (.+)$', stripped)
                ol_match = re.match(r'^\d+\. (.+)$', stripped)

                if ul_match:
                    if not in_ul:
                        if in_ol:
                            result_lines.append('</ol>')
                            in_ol = False
                        result_lines.append('<ul>')
                        in_ul = True
                    result_lines.append(f'<li>{ul_match.group(1)}</li>')
                elif ol_match:
                    if not in_ol:
                        if in_ul:
                            result_lines.append('</ul>')
                            in_ul = False
                        result_lines.append('<ol>')
                        in_ol = True
                    result_lines.append(f'<li>{ol_match.group(1)}</li>')
                else:
                    if in_ul:
                        result_lines.append('</ul>')
                        in_ul = False
                    if in_ol:
                        result_lines.append('</ol>')
                        in_ol = False

                    if stripped and not stripped.startswith('<'):
                        result_lines.append(f'<p>{stripped}</p>')
                    elif stripped:
                        result_lines.append(line)

        if in_table:
            result_lines.append(self._markdown_table_to_html(table_lines))
        if in_ul:
            result_lines.append('</ul>')
        if in_ol:
            result_lines.append('</ol>')

        html = '\n'.join(result_lines)
        html = re.sub(r'<p>\s*</p>', '', html)
        return html
    
    def _markdown_table_to_html(self, table_lines: list[str]) -> str:
        """Convert markdown table lines to HTML table."""
        if not table_lines:
            return ""

        html_parts = ["<table border='1' cellpadding='5' cellspacing='0'>"]
        for row_idx, line in enumerate(table_lines):
            cells = [c.strip() for c in line.split('|') if c.strip()]
            html_parts.append("<tr>")
            tag = "th" if row_idx == 0 else "td"
            for cell in cells:
                html_parts.append(f"<{tag}>{cell}</{tag}>")
            html_parts.append("</tr>")
        html_parts.append("</table>")
        return "\n".join(html_parts)
    
class DatabaseScraper:
    # Scrapes meeting summaries from sqlite database

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or get_default_db_path()

    # Helper function to check if database exists
    def check_database(self) -> bool:
        if not self.db_path.exists():
            logger.error(f"Database not found at {self.db_path}")
            return False
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                conn.execute("SELECT 1")
            return True
        except sqlite3.Error as e:
            logger.error(f"Cannot access database: {e}")
            return False
        
    def get_meetings(self) -> list[dict]:
        """Get a list of ALL meetings"""
        if not self.check_database():
            return []
        
        with sqlite3.connect(str(self.db_path)) as connection:
            connection.row_factory = sqlite3.Row

            # cursor: database object
            cursor = connection.execute("SELECT id, title, created_at FROM meetings ORDER BY created_at DESC")
            return [dict(row) for row in cursor.fetchall()]

    def get_summary(self, meeting_id: str) -> Optional[dict]:
        """Get a summary for a SPECIFIC meeting"""
        with sqlite3.connect(str(self.db_path)) as connection:
            connection.row_factory = sqlite3.Row

            # cursor: database object
            cursor = connection.execute("SELECT result FROM summary_processes WHERE meeting_id = ?", (meeting_id,))
            row = cursor.fetchone()
            if row and row["result"]:
                try:
                    # Parses json string into a dictionary
                    return json.loads(row["result"])
                except json.JSONDecodeError:
                    return None
                
        return None
    
    def get_meeting_summary(self, meeting_id: str) -> Optional[MeetingSummary]:
        """"Get a single SPECIFIC meeting summary"""
        if not self.check_database():
            return None
        
        # Get meeting info
        with sqlite3.connect(str(self.db_path)) as connection:
            connection.row_factory = sqlite3.Row
            cursor = connection.execute("SELECT id, title, created_at FROM meetings WHERE id = ?", (meeting_id,))
            meeting = cursor.fetchone()

        if not meeting:
            logger.warning(f"Meeting not found: {meeting_id}")
            return None
        
        summary_data = self.get_summary(meeting_id)
        if not summary_data:
            logger.warning(f"Summary not found for meeting: {meeting_id}")
            return None
        
        # Else return a MeetingSummary object
        return MeetingSummary(
            title=meeting["title"],
            created_at=meeting["created_at"],
            meeting_id=meeting["id"],
            raw_markdown=summary_data.get("markdown"),
            summary_json=summary_data.get("summary_json"),
        )
    
    def get_all_summaries(self) -> list[MeetingSummary]:
        """Get all summaries for all meetings"""
        if not self.check_database():
            return []
        
        summaries = []
        for meeting in self.get_meetings():
            summary = self.get_meeting_summary(meeting["id"])
            if summary: # summary exists
                summaries.append(summary)
                print(summary)
                logger.info(f"Scraped: {summary.title}")

        logger.info(f"Scraped {len(summaries)} summaries")
        return summaries