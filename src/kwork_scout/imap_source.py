import imaplib
from dataclasses import dataclass


@dataclass(frozen=True)
class InboundEmail:
    uid: str
    raw: bytes


class ImapEmailSource:
    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        folder: str = "INBOX",
        port: int = 993,
    ) -> None:
        self.host = host
        self.username = username
        self.password = password
        self.folder = folder
        self.port = port

    def fetch_unseen(self) -> list[InboundEmail]:
        with self._connect() as client:
            client.select(self.folder)
            status, data = client.uid("search", None, "UNSEEN", "FROM", '"kwork.ru"')
            if status != "OK" or not data:
                return []

            messages: list[InboundEmail] = []
            for uid_bytes in data[0].split():
                status, fetched = client.uid("fetch", uid_bytes, "(RFC822)")
                if status != "OK":
                    continue
                raw = next(
                    (item[1] for item in fetched if isinstance(item, tuple)), None
                )
                if raw is not None:
                    messages.append(InboundEmail(uid_bytes.decode("ascii"), raw))
            return messages

    def mark_seen(self, uid: str) -> None:
        with self._connect() as client:
            client.select(self.folder)
            status, _ = client.uid("store", uid, "+FLAGS", r"(\Seen)")
            if status != "OK":
                raise RuntimeError(f"Не удалось пометить email UID {uid} прочитанным")

    def _connect(self) -> imaplib.IMAP4_SSL:
        client = imaplib.IMAP4_SSL(self.host, self.port)
        client.login(self.username, self.password)
        return client
