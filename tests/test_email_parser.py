from email.message import EmailMessage

from kwork_scout.email_parser import KworkEmailParser


def make_email() -> bytes:
    message = EmailMessage()
    message["From"] = "Kwork <notify@kwork.ru>"
    message["To"] = "scout@example.com"
    message["Subject"] = "Новый проект: Разработать Telegram-бота"
    message["Message-ID"] = "<project-123@kwork.ru>"
    message.set_content(
        """Разработать Telegram-бота

Нужно сделать бота для записи клиентов и подключить Google Sheets.
Желаемый бюджет: до 5 000 ₽
Срок: 3 дня

https://kwork.ru/projects/123/view
"""
    )
    return message.as_bytes()


def make_digest_email() -> bytes:
    message = EmailMessage()
    message["From"] = "Kwork <notify@kwork.ru>"
    message["To"] = "scout@example.com"
    message["Subject"] = "Новые проекты на бирже Kwork"
    message["Date"] = "Fri, 14 Aug 2026 10:00:00 +0500"
    message.set_content("Вам доступны новые проекты на Kwork.")
    message.add_alternative(
        """
        <html><body><table>
          <tr>
            <td>
              <a href="https://kwork.ru/new_offer?project=900001">Telegram-бот для поддержки</a>
              Разработка и IT &gt; Скрипты и боты
            </td>
            <td>demo_customer · 4 проекта на бирже</td>
            <td>25 000 Р</td>
          </tr>
          <tr>
            <td>
              <a href="https://kwork.ru/new_offer?project=900002">Парсер каталога</a>
              Разработка и IT &gt; Парсинг данных
            </td>
            <td>sample_client · 2 проекта на бирже</td>
            <td>12 000 Р</td>
          </tr>
        </table></body></html>
        """,
        subtype="html",
    )
    return message.as_bytes()


def test_parses_project_fields_from_kwork_email() -> None:
    project = KworkEmailParser().parse(make_email())

    assert project is not None
    assert project.source_id == "project-123@kwork.ru"
    assert project.title == "Разработать Telegram-бота"
    assert "Google Sheets" in project.description
    assert project.budget == "до 5 000 ₽"
    assert project.deadline == "3 дня"
    assert project.url == "https://kwork.ru/projects/123/view"


def test_ignores_non_kwork_email() -> None:
    message = EmailMessage()
    message["From"] = "Newsletter <news@example.com>"
    message["Subject"] = "Новый проект"
    message.set_content("https://example.com/projects/123")

    assert KworkEmailParser().parse(message.as_bytes()) is None


def test_parses_all_projects_from_synthetic_kwork_html_digest() -> None:
    projects = KworkEmailParser().parse_all(make_digest_email())

    assert len(projects) == 2
    first = projects[0]
    assert first.source_id == "900001"
    assert first.title == "Telegram-бот для поддержки"
    assert first.description == first.title
    assert first.category == "Разработка и IT > Скрипты и боты"
    assert "demo_customer" in first.customer_info
    assert "4 проекта на бирже" in first.customer_info
    assert first.budget == "25 000 ₽"
    assert first.url == "https://kwork.ru/projects/900001/view"
