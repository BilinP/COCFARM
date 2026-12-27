"""The library's style sheets cut to what each button can use (farmbot/fluent.py)."""

import pytest

pytest.importorskip("qfluentwidgets")


def test_a_button_is_given_only_the_rules_it_can_use():
    from farmbot.fluent import rules_for

    sheet = """/* Push { } */
        PushButton, ToolButton { color: red; border: 1px solid blue; }
        ToolButton:hover { color: green; }
        PushButton[hasIcon=true]:hover { padding: 1px 2px; }
        Card > ToolButton { color: pink; } ToolButton QLabel { color: grey; }
        #name { margin: 0; } #splitPushButton:pressed { margin: 1px; }
        PushButton { color: white; }"""
    assert rules_for(sheet, frozenset({"QPushButton", "PushButton"})).splitlines() == [
        "PushButton{border:1px solid blue}", "PushButton[hasIcon=true]:hover{padding:1px 2px}",
        "ToolButton QLabel{color:grey}", "#name{margin:0}", "PushButton{color:white}"]


def test_every_button_keeps_the_rules_that_name_it():
    import re

    from qfluentwidgets.common.style_sheet import FluentStyleSheet, Theme, getStyleSheet

    from farmbot import fluent

    for theme in (Theme.LIGHT, Theme.DARK):
        sheet = getStyleSheet(FluentStyleSheet.BUTTON, theme)
        said = {s.strip() for part in re.findall(r"([^{}]+)\{", re.sub(r"/\*.*?\*/", "", sheet, flags=re.DOTALL))
                for s in part.split(",")}
        for kind in fluent._kinds_of_button():
            kept = {s for part in re.findall(r"([^{}]+)\{", fluent.rules_for(sheet, frozenset({kind})))
                    for s in part.strip().split(",")}
            assert {s for s in said if fluent._meant_for(s) == kind} <= kept


@pytest.fixture(scope="module")
def app():
    from farmbot.gui import create_app

    return create_app()


@pytest.fixture
def themed(app):
    """A styled button, in the dark theme before and after."""
    from qfluentwidgets import PushButton, Theme, setTheme

    button = PushButton("Go")
    yield button
    button.deleteLater()
    setTheme(Theme.DARK)


def test_a_style_of_its_own_goes_on_a_button_at_once_and_follows_the_theme(themed):
    from qfluentwidgets import Theme, setCustomStyleSheet, setTheme

    setCustomStyleSheet(themed, "PushButton{color:red}", "PushButton{color:lime}")
    assert "lime" in themed.styleSheet() and "red" not in themed.styleSheet()
    setTheme(Theme.LIGHT)
    assert "red" in themed.styleSheet() and "lime" not in themed.styleSheet()
    setCustomStyleSheet(themed, "", "")
    assert "red" not in themed.styleSheet() and "PushButton" in themed.styleSheet()


def test_a_button_out_of_view_gets_the_new_theme_as_its_drawn(app, themed):
    from qfluentwidgets import Theme, setTheme

    dark = themed.styleSheet()
    setTheme(Theme.LIGHT, lazy=True)
    assert themed.styleSheet() == dark and themed.property("dirty-qss")
    themed.show()
    themed.repaint()
    app.processEvents()
    light = themed.styleSheet()
    assert light != dark and not themed.property("dirty-qss")
    themed.hide()
    for theme, sheet in ((Theme.DARK, dark), (Theme.LIGHT, light)):  # (more than once)
        setTheme(theme, lazy=True)
        themed.show()
        themed.repaint()
        app.processEvents()
        assert themed.styleSheet() == sheet
        themed.hide()


def test_a_theme_changed_twice_out_of_view_ends_in_the_last(app, themed):
    from qfluentwidgets import Theme, setTheme

    dark = themed.styleSheet()
    setTheme(Theme.LIGHT, lazy=True)
    setTheme(Theme.DARK, lazy=True)
    themed.show()
    themed.repaint()
    app.processEvents()
    assert themed.styleSheet() == dark
