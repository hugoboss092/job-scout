import re
from email import policy
from email.message import Message
from email.parser import BytesParser
from email.utils import parseaddr
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse

from kwork_scout.models import ProjectCandidate


def _clean_text(parts: list[str]) -> str:
    return " ".join("".join(parts).split())


class _DigestTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[list[str], list[tuple[str, str]]]] = []
        self._row_stack: list[dict[str, list]] = []
        self._link_href: str | None = None
        self._link_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "tr":
            self._row_stack.append({"cells": [], "cell_parts": [], "links": []})
        elif tag == "td" and self._row_stack:
            self._row_stack[-1]["cell_parts"] = []
        elif tag == "a" and self._row_stack:
            self._link_href = attributes.get("href")
            self._link_parts = []

    def handle_data(self, data: str) -> None:
        for row in self._row_stack:
            if row["cell_parts"] is not None:
                row["cell_parts"].append(data)
        if self._link_href is not None:
            self._link_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._link_href is not None:
            link = (self._link_href, _clean_text(self._link_parts))
            for row in self._row_stack:
                row["links"].append(link)
            self._link_href = None
            self._link_parts = []
        elif tag == "td" and self._row_stack:
            row = self._row_stack[-1]
            row["cells"].append(_clean_text(row["cell_parts"]))
            row["cell_parts"] = None
        elif tag == "tr" and self._row_stack:
            row = self._row_stack.pop()
            self.rows.append((row["cells"], row["links"]))


class KworkEmailParser:
    _URL_PATTERN = re.compile(r"https://(?:www\.)?kwork\.ru/[^\s<>\"]+")
    _BUDGET_PATTERN = re.compile(
        r"(?:Желаемый\s+бюджет|Бюджет)\s*:\s*(.+?(?:₽|руб(?:\.|лей)?))",
        re.IGNORECASE,
    )
    _DEADLINE_PATTERN = re.compile(r"(?:Срок)\s*:\s*([^\r\n]+)", re.IGNORECASE)
    _PROJECT_LINK_PATTERN = re.compile(r"/new_offer\?project=(\d+)")

    def parse(self, raw_message: bytes) -> ProjectCandidate | None:
        projects = self.parse_all(raw_message)
        return projects[0] if projects else None

    def parse_all(self, raw_message: bytes) -> list[ProjectCandidate]:
        message = BytesParser(policy=policy.default).parsebytes(raw_message)
        sender = parseaddr(message.get("From", ""))[1].lower()
        if not sender.endswith("@kwork.ru"):
            return []

        html = self._html_text(message)
        if html:
            projects = self._parse_digest(html, message)
            if projects:
                return projects

        project = self._parse_plain_message(message)
        return [project] if project else []

    def _parse_digest(self, html: str, message: Message) -> list[ProjectCandidate]:
        parser = _DigestTableParser()
        parser.feed(html)
        projects: list[ProjectCandidate] = []

        for cells, links in parser.rows:
            project_link = next(
                (
                    (href, title, match.group(1))
                    for href, title in links
                    if (match := self._PROJECT_LINK_PATTERN.search(href))
                ),
                None,
            )
            if project_link is None or len(cells) < 3:
                continue

            _, title, project_id = project_link
            category = cells[0]
            if category.startswith(title):
                category = category[len(title) :].strip()
            category = re.sub(r">\s*>\s*", "> ", category)
            budget = re.sub(r"\s+[Р₽]$", " ₽", cells[2].strip())

            projects.append(
                ProjectCandidate(
                    source_id=project_id,
                    title=title,
                    description=title,
                    budget=budget or None,
                    category=category or None,
                    customer_info=cells[1] or None,
                    published_at=str(message.get("Date", "")).strip() or None,
                    url=f"https://kwork.ru/projects/{project_id}/view",
                )
            )
        return projects

    def _parse_plain_message(self, message: Message) -> ProjectCandidate | None:
        body = self._plain_text(message).strip()
        url_match = self._URL_PATTERN.search(body)
        if url_match is None:
            return None

        subject = str(message.get("Subject", "")).strip()
        title = re.sub(r"^Новый\s+проект\s*:\s*", "", subject, flags=re.IGNORECASE)
        message_id = str(message.get("Message-ID", "")).strip("<> ")
        budget_match = self._BUDGET_PATTERN.search(body)
        deadline_match = self._DEADLINE_PATTERN.search(body)
        url = url_match.group(0).rstrip(".,)")
        query = parse_qs(urlparse(url).query)
        source_id = query.get("project", [message_id or url])[0]

        return ProjectCandidate(
            source_id=source_id,
            title=title or "Проект Kwork",
            description=body,
            budget=budget_match.group(1).strip() if budget_match else None,
            deadline=deadline_match.group(1).strip() if deadline_match else None,
            published_at=str(message.get("Date", "")).strip() or None,
            url=url,
        )

    @staticmethod
    def _plain_text(message: Message) -> str:
        if message.is_multipart():
            parts = [
                part.get_content()
                for part in message.walk()
                if part.get_content_type() == "text/plain"
                and part.get_content_disposition() != "attachment"
            ]
            return "\n".join(str(part) for part in parts)
        return str(message.get_content())

    @staticmethod
    def _html_text(message: Message) -> str:
        if message.is_multipart():
            parts = [
                part.get_content()
                for part in message.walk()
                if part.get_content_type() == "text/html"
                and part.get_content_disposition() != "attachment"
            ]
            return "\n".join(str(part) for part in parts)
        if message.get_content_type() == "text/html":
            return str(message.get_content())
        return ""
