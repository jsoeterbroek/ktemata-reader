from ktemata_reader.content import parse_html, resolve_link


def test_resolves_relative_root_and_encoded_internal_links():
    assert resolve_link("A/guide/start", "../Next%20Page?x=1#part") == "A/Next%20Page".replace("%20", " ")
    assert resolve_link("A/guide/start", "/A/Plus+Name") == "A/Plus+Name"
    assert resolve_link("A/guide/start", "./One/./Two") == "A/guide/One/Two"


def test_rejects_external_and_same_document_links():
    for href in ("https://example.org", "//example.org/a", "mailto:a@b", "#section", "?x=1", ""):
        assert resolve_link("A/start", href) is None


def test_extracts_text_and_deduplicates_internal_links():
    text, links = parse_html(
        """
        <html><head><title>Ignored</title><style>bad</style></head><body>
        <h1>Climate</h1><p>One <strong>important</strong> paragraph.</p>
        <script>also ignored</script>
        <ul><li><a href="../Next%20Page"> Next page </a></li>
        <li><a href="../Next%20Page#again">Duplicate</a></li>
        <li><a href="https://example.org">External</a></li></ul>
        </body></html>
        """,
        "A/guide/start",
    )
    assert text == "Climate\nOne important paragraph.\nNext page\nDuplicate\nExternal"
    assert [(link.label, link.target) for link in links] == [("Next page", "A/Next Page")]


def test_malformed_html_does_not_leave_an_unterminated_link_active():
    text, links = parse_html('<p>Before</p><a href="Other">Other page', "A/start")
    assert "Before" in text
    # HTMLParser exposes the incomplete anchor at close only when a matching end tag exists.
    assert links == ()
