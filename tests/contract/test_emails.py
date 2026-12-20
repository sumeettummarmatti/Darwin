"""Sent emails: listed for those who may read the history log, without the words inside."""


def test_emails_are_listed_without_their_words(client, login_as):
    login_as("USR-103")
    sent = client.get("/api/emails").json()["emails"]
    assert sent and all(m["to"] and m["about"] and "body" not in m for m in sent)


def test_an_employee_cannot_list_emails(client, login_as):
    login_as("USR-3310")
    assert client.get("/api/emails").status_code == 403
