"""Tests for the link that opens one email in the store's Gmail."""

from budgetagent.inbox.gmail_link import gmail_link


def test_link_searches_the_message_id_without_brackets_in_the_given_account() -> None:
    link = gmail_link("loja@exemplo.com.br", "<pedido-123@exemplo.com.br>")

    assert link == (
        "https://mail.google.com/mail/?authuser=loja%40exemplo.com.br"
        "#search/rfc822msgid%3Apedido-123%40exemplo.com.br"
    )


def test_characters_of_the_message_id_cannot_break_out_of_the_search() -> None:
    link = gmail_link("loja@exemplo.com.br", "<a b&c#d/e@exemplo>")

    assert link.endswith("#search/rfc822msgid%3Aa%20b%26c%23d%2Fe%40exemplo")
