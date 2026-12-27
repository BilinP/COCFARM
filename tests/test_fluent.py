"""The library's style sheets cut to what each button can use (farmbot/fluent.py)."""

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
