#!/usr/bin/env python3
"""Validate Inkshade tokens and hand-mapped theme assets."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOKENS_PATH = ROOT / "tokens" / "tokens.json"


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail(f"{path.relative_to(ROOT)}: {error}")


def relative_luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted(
        (relative_luminance(foreground), relative_luminance(background)),
        reverse=True,
    )
    return (lighter + 0.05) / (darker + 0.05)


def require_color(name: str, actual: str | None, expected: str) -> None:
    if actual != expected:
        fail(f"{name}: expected {expected}, got {actual}")


def require_contrast(name: str, foreground: str, background: str, minimum: float = 4.5) -> float:
    ratio = contrast(foreground, background)
    if ratio < minimum:
        fail(f"{name}: contrast {ratio:.2f}:1 is below {minimum}:1 ({foreground} on {background})")
    return ratio


def composite(overlay: str, background: str) -> str:
    """Blend theme colors over an opaque surface before testing contrast."""
    if overlay.startswith("rgba("):
        r, g, b, a = overlay[5:-1].split(",")
        overlay = "#" + bytes([int(r), int(g), int(b), round(float(a) * 255)]).hex()
    if re.fullmatch(r"#[\da-fA-F]{6}", overlay):
        return overlay
    if not re.fullmatch(r"#[\da-fA-F]{8}", overlay):
        fail(f"invalid overlay color: {overlay}")
    alpha = int(overlay[7:9], 16) / 255
    channels = []
    for i in (1, 3, 5):
        front = int(overlay[i:i + 2], 16)
        back = int(background[i:i + 2], 16)
        channels.append(round(front * alpha + back * (1 - alpha)))
    return "#" + bytes(channels).hex()


def validate_scrollbar(name: str, muted: str, states: tuple[str, ...],
                       surfaces: tuple[str, ...], minimum: float = 3.0) -> None:
    require_color(f"{name}.scrollbar.base", states[0][:7], muted)
    # Zed exposes only the first two states. Check each on both text and panel surfaces.
    for surface in surfaces:
        previous = 0.0
        for state, color in zip(("normal", "hover", "active"), states):
            thumb = composite(color, surface)
            ratio = require_contrast(f"{name}.scrollbar.{state}", thumb, surface, minimum)
            if ratio <= previous:
                fail(f"{name}.scrollbar.{state}: contrast must increase on {surface}")
            previous = ratio


def validate_token_shape(tokens: dict[str, object]) -> None:
    colors = tokens["colors"]
    if set(colors["light"]) != set(colors["dark"]):
        fail("tokens: colors.light and colors.dark keys differ")

    editor_modes = tokens["editor"]
    syntax_modes = tokens["syntax"]
    expected_modes = {
        "light",
        "dark",
        "dark-dimmed",
        "light-high-contrast",
        "dark-high-contrast",
    }
    if set(editor_modes) != expected_modes or set(syntax_modes) != expected_modes:
        fail("tokens: editor and syntax must define the same five modes")
    if len({tuple(sorted(mode)) for mode in editor_modes.values()}) != 1:
        fail("tokens: editor mode keys differ")
    if len({tuple(sorted(mode)) for mode in syntax_modes.values()}) != 1:
        fail("tokens: syntax mode keys differ")


def validate_contrast(tokens: dict[str, object]) -> None:
    for mode, colors in tokens["colors"].items():
        editor = tokens["editor"][mode]
        require_color(f"editor.{mode}.foreground-muted", editor["foreground-muted"], colors["muted"])
        require_color(f"editor.{mode}.foreground-subtle", editor["foreground-subtle"], colors["muted-soft"])
        if colors["warning"].lower() in (colors["primary"].lower(), colors["text-accent"].lower()):
            fail(f"colors.{mode}: warning must be distinct from primary and text-accent")
        for surface in ("canvas", "surface-soft", "surface-card", "surface-cream-strong", "surface-code"):
            for role in ("body", "muted", "muted-soft", "warning", "text-accent", "text-accent-hover"):
                require_contrast(f"colors.{mode}.{role} on {surface}", colors[role], colors[surface])
        for role in ("text-accent", "text-accent-hover"):
            require_contrast(f"button.{mode}.{role}", colors["on-primary"], colors[role])

    for mode, editor in tokens["editor"].items():
        require_contrast(f"{mode}.line-number", editor["line-number"], editor["canvas-default"])
        require_contrast(f"{mode}.find", editor["find-foreground"], editor["find-match"])
        require_contrast(f"{mode}.selection", editor["foreground-default"], editor["selection"])
        # VS Code only replaces syntax colors on selection in high contrast mode.
        surfaces = ["canvas-default", "line-highlight"]
        if not mode.endswith("high-contrast"):
            surfaces.append("selection")
        for surface in surfaces:
            for role, color in tokens["syntax"][mode].items():
                require_contrast(f"syntax.{mode}.{role} on {surface}", color, editor[surface])


def validate_vscode_controls(mode: str, ui: dict[str, str], muted: str) -> None:
    name = f"vscode.{mode}"
    validate_scrollbar(
        name, muted,
        (ui["scrollbarSlider.background"], ui["scrollbarSlider.hoverBackground"],
         ui["scrollbarSlider.activeBackground"]),
        (ui["editor.background"], ui["sideBar.background"]),
        4.5 if mode.endswith("high-contrast") else 3.0,
    )
    for key in ("list.highlightForeground", "list.focusHighlightForeground"):
        for surface in ("sideBar.background", "list.hoverBackground", "list.focusBackground",
                        "list.activeSelectionBackground", "list.inactiveSelectionBackground",
                        "list.inactiveFocusBackground", "quickInput.background", "quickInputList.focusBackground"):
            require_contrast(f"{name}.{key} on {surface}", ui[key], ui[surface])
    require_contrast(f"{name}.list.inactiveFocusBackground", ui["list.inactiveFocusBackground"],
                     ui["sideBar.background"], 1.1)
    for key in ("statusBar.focusBorder", "statusBarItem.focusBorder"):
        for surface in ("statusBar.background", "statusBar.noFolderBackground", "statusBar.debuggingBackground",
                        "statusBarItem.remoteBackground", "statusBarItem.prominentBackground"):
            require_contrast(f"{name}.{key} on {surface}", composite(ui[key], ui[surface]), ui[surface], 3.0)
    require_contrast(f"{name}.debugging", ui["statusBar.debuggingForeground"], ui["statusBar.debuggingBackground"])


def validate_vscode(tokens: dict[str, object], ansi_blue: dict[str, str]) -> None:
    suffixes = {
        "light": "", "dark": "-dark", "dark-dimmed": "-dark-dimmed",
        "light-high-contrast": "-high-contrast", "dark-high-contrast": "-dark-high-contrast",
    }
    scopes = {
        "keyword": "keyword", "string": "string", "comment": "comment",
        "function": "entity.name.function", "type": "entity.name.type", "variable": "variable",
        "number": "constant.numeric", "operator": "keyword.operator", "punctuation": "punctuation",
        "tag": "entity.name.tag", "attribute": "entity.other.attribute-name",
    }
    directory = ROOT / "themes" / "vscode" / "themes"
    for mode, suffix in suffixes.items():
        theme = load_json(directory / f"inkshade{suffix}-color-theme.json")
        editor = tokens["editor"][mode]
        variant = mode.split("-")[0]
        colors = tokens["colors"][variant]
        ui = theme["colors"]
        if "include" in theme:
            ui = {**load_json(directory / theme["include"])["colors"], **ui}
        validate_vscode_controls(mode, ui, colors["muted"])
        fields = {
            "descriptionForeground": editor["foreground-muted"],
            "editor.background": editor["canvas-default"],
            "editor.foreground": editor["foreground-default"],
            "editor.lineHighlightBackground": editor["line-highlight"],
            "editorLineNumber.foreground": editor["line-number"],
            "editor.selectionBackground": editor["selection"],
            "editor.findMatchBackground": editor["find-match"],
            "editor.findMatchHighlightBackground": editor["find-highlight"],
            "editor.findMatchForeground": editor["find-foreground"],
            "editorWarning.foreground": colors["warning"],
            "notificationsWarningIcon.foreground": colors["warning"],
            "debugConsole.warningForeground": colors["warning"],
            "terminal.ansiYellow": colors["warning"],
            "terminal.ansiBlue": ansi_blue[variant],
            "terminal.ansiCyan": colors["accent-teal"],
            "terminal.ansiBrightBlue": colors["ansi-bright-blue"],
            "terminal.ansiBrightCyan": colors["ansi-bright-cyan"],
            "button.background": colors["text-accent"],
            "button.hoverBackground": colors["text-accent-hover"],
            "button.foreground": colors["on-primary"],
        }
        if mode == "light":
            fields["tab.inactiveForeground"] = colors["muted"]
            fields["terminal.ansiBrightBlack"] = colors["muted"]
        if mode.endswith("high-contrast"):
            fields["editor.selectionForeground"] = editor["foreground-default"]
            fields["tab.unfocusedInactiveForeground"] = ui["tab.inactiveForeground"]
        else:
            fields["tab.unfocusedInactiveForeground"] = colors["muted-soft"]
        for key, value in fields.items():
            require_color(f"vscode.{mode}.{key}", ui.get(key), value)
        for key in ("tab.inactiveForeground", "tab.unfocusedInactiveForeground"):
            require_contrast(f"vscode.{mode}.{key}", ui[key], ui["tab.inactiveBackground"])
        for surface in ("editor.background", "editor.lineHighlightBackground"):
            require_contrast(f"vscode.{mode}.warning on {surface}", ui["editorWarning.foreground"], ui[surface])
        for key in ("terminal.ansiBlue", "terminal.ansiCyan", "terminal.ansiYellow"):
            require_contrast(f"vscode.{mode}.{key}", ui[key], ui["terminal.background"])

        textmate = {
            scope: rule["settings"].get("foreground")
            for rule in theme["tokenColors"] for scope in rule["scope"]
        }
        if mode == "dark-dimmed":
            # These more specific scopes otherwise keep the parent theme's darker colors.
            for scope, role in (("variable.other.constant", "number"), ("meta.diff.range", "keyword")):
                require_color(f"vscode.{mode}.{scope}", textmate.get(scope), tokens["syntax"][mode][role])
        semantic = theme["semanticTokenColors"]
        for role, color in tokens["syntax"][mode].items():
            require_color(f"vscode.{mode}.{role}", textmate.get(scopes[role]), color)
            if role in semantic:
                value = semantic[role]
                if isinstance(value, dict):
                    value = value["foreground"]
                require_color(f"vscode.{mode}.semantic.{role}", value, color)


def validate_zed(tokens: dict[str, object], ansi_blue: dict[str, str]) -> None:
    themes = load_json(ROOT / "themes" / "zed" / "inkshade.json")["themes"]
    styles = {t["appearance"]: t["style"] for t in themes}
    if len(themes) != 2 or set(styles) != {"light", "dark"}:
        fail("zed: expected one light and one dark theme")
    if styles["light"].keys() != styles["dark"].keys():
        fail("zed: light and dark style keys differ")
    for mode, style in styles.items():
        colors = tokens["colors"][mode]
        syntax = tokens["syntax"][mode]
        editor = tokens["editor"][mode]
        for role, color in syntax.items():
            actual = style["syntax"].get(role, {}).get("color")
            require_color(f"zed.{mode}.{role}", actual, color + "ff")
        fields = {
            "text.accent": colors["text-accent"],
            "text.muted": colors["muted"],
            "text.placeholder": colors["muted-soft"],
            "text.disabled": colors["muted-soft"],
            "warning": colors["warning"],
            "warning.border": colors["warning"],
            "terminal.ansi.yellow": colors["warning"],
            "terminal.ansi.blue": ansi_blue[mode],
            "terminal.ansi.cyan": colors["accent-teal"],
            "terminal.ansi.bright_blue": colors["ansi-bright-blue"],
            "terminal.ansi.bright_cyan": colors["ansi-bright-cyan"],
            "editor.background": editor["canvas-default"],
            "editor.active_line.background": editor["line-highlight"],
            "editor.line_number": editor["line-number"],
        }
        for key, color in fields.items():
            require_color(f"zed.{mode}.{key}", style.get(key), color + "ff")
        validate_scrollbar(
            f"zed.{mode}", colors["muted"],
            (style["scrollbar.thumb.background"], style["scrollbar.thumb.hover_background"]),
            (style["editor.background"], style["surface.background"]),
        )
        require_color(f"zed.{mode}.scrollbar.track", style.get("scrollbar.track.background"), "#00000000")
        elevated = style["elevated_surface.background"]
        for key in ("element.hover", "ghost_element.hover"):
            require_contrast(f"zed.{mode}.{key}", composite(style[key], elevated), elevated, 1.1)
        if style["terminal.ansi.dim_blue"].lower() == style["terminal.ansi.dim_cyan"].lower():
            fail(f"zed.{mode}: dim blue and cyan must differ")
        for key in ("terminal.ansi.blue", "terminal.ansi.cyan", "terminal.ansi.yellow"):
            require_contrast(f"zed.{mode}.{key}", style[key], style["terminal.background"])
        require_color(f"zed.{mode}.warning.background", style.get("warning.background"), colors["warning"] + "1a")
        for surface in ("canvas-default", "line-highlight"):
            background = composite(style["warning.background"], editor[surface])
            require_contrast(f"zed.{mode}.warning on {surface}", style["warning"], background)
        overlays = {
            "search": (style["search.match_background"], editor["find-highlight"]),
            "selection": (style["players"][0]["selection"], editor["selection"] + "e6"),
        }
        for key, (actual, expected) in overlays.items():
            require_color(f"zed.{mode}.{key}", actual, expected)
            for surface in ("canvas-default", "line-highlight"):
                background = composite(actual, editor[surface])
                for role, color in syntax.items():
                    require_contrast(f"zed.{mode}.{key}.{role} on {surface}", color, background)


def require_css_rule(css: str, selector: str, declaration: str) -> None:
    """Check a selector in a standalone or comma-separated theme rule."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selector in (item.strip() for item in selectors.split(",")):
            if declaration in (item.strip() for item in body.split(";")):
                return
    fail(f"missing CSS rule for {selector}: {declaration}")


def validate_writing_themes(tokens: dict[str, object]) -> None:
    obsidian = (ROOT / "themes" / "obsidian" / "theme.css").read_text(encoding="utf-8")
    base = (ROOT / "themes" / "typora" / ".inkshade-base.css").read_text(encoding="utf-8")
    for part in ("track", "corner"):
        require_css_rule(base, f"::-webkit-scrollbar-{part}", "background: transparent")
    thumb = "::-webkit-scrollbar-thumb"
    hover = "--inkshade-scrollbar-hover-thumb-bg"
    thumb_vars = ("--scrollbar-thumb-bg", hover, "--scrollbar-active-thumb-bg")
    horizontal = f"#typora-sidebar div.sidebar-content-content{thumb}:horizontal"
    for state, variable in zip(("", ":hover", ":active"), thumb_vars):
        for selector in (thumb, horizontal):
            require_css_rule(base, selector + state, f"background-color: var({variable})")
    require_css_rule(obsidian, f"body.styled-scrollbars {thumb}:hover:not(:active)",
                     f"background-color: var({hover})")
    require_css_rule(obsidian, ".nav-file-title.is-active",
                     "background-image: linear-gradient(to right, var(--text-accent) 3px, transparent 3px)")
    for mode, colors in tokens["colors"].items():
        syntax = tokens["syntax"][mode]
        editor = tokens["editor"][mode]
        filename = "inkshade-light.css" if mode == "light" else "inkshade-dark.css"
        typora = (ROOT / "themes" / "typora" / filename).read_text(encoding="utf-8")
        if '@import url(".inkshade-base.css");' not in typora:
            fail(f"typora.{mode}: missing shared styles")
        selector = "body" if mode == "light" else "body.theme-dark"
        block = obsidian.partition(selector + " {")[2].partition("}")[0]
        for app, css in (("typora", typora), ("obsidian", block)):
            values = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", css))
            surfaces = (("--canvas", "--surface-soft") if app == "typora"
                        else ("--background-primary", "--sidebar-background"))
            validate_scrollbar(f"{app}.{mode}", colors["muted"], tuple(values[key] for key in thumb_vars),
                               tuple(values[key] for key in surfaces))
            require_color(f"{app}.{mode}.text-accent", values.get("--text-accent"), colors["text-accent"])
            for role in ("comment", "number", "function", "keyword", "string", "tag", "type"):
                require_color(f"{app}.{mode}.{role}", values.get(f"--code-{role}"), syntax[role])
            if app == "typora":
                fields = {
                    "--muted": colors["muted"],
                    "--muted-soft": colors["muted-soft"],
                    "--warning": colors["warning"],
                    "--code-selection": editor["selection"],
                    "--search-select-bg-color": editor["find-match"],
                    "--search-select-text-color": editor["find-foreground"],
                    "--select-text-bg-color": colors["text-selection"],
                    "--highlight-color": colors["highlight"],
                    "--search-hit-bg-color": colors["search-hit"],
                }
            else:
                if values.get("--scrollbar-bg", "transparent" if mode == "dark" else None) != "transparent":
                    fail(f"obsidian.{mode}: expected a transparent scrollbar track")
                sidebar = values["--sidebar-background"]
                active = composite(values["--nav-item-background-active"], sidebar)
                hovered = composite(values["--nav-item-background-hover"], sidebar)
                require_contrast(f"obsidian.{mode}.nav states", active, hovered, 1.1)
                require_contrast(f"obsidian.{mode}.nav marker", values["--text-accent"], active, 3.0)
                require_contrast(f"obsidian.{mode}.nav text", values["--nav-item-color-active"], active)
                fields = {
                    "--inkshade-muted": colors["muted"],
                    "--inkshade-muted-soft": colors["muted-soft"],
                    "--inkshade-warning": colors["warning"],
                    "--text-muted": colors["muted"],
                    "--text-faint": colors["muted-soft"],
                    "--inkshade-code-bracket-bg": editor["find-match"],
                    "--inkshade-code-bracket-color": editor["find-foreground"],
                    "--text-selection": colors["text-selection"],
                    "--text-highlight-bg": colors["highlight"],
                    "--highlight-background": colors["search-hit"],
                }
            for key, value in fields.items():
                require_color(f"{app}.{mode}.{key}", values.get(key), value)


def validate_codex(tokens: dict[str, object]) -> None:
    for mode in ("light", "dark"):
        path = ROOT / "themes" / "codex" / f"inkshade-{mode}.theme"
        content = path.read_text(encoding="utf-8")
        prefix = "codex-theme-v1:"
        if not content.startswith(prefix) or len(content.splitlines()) != 1:
            fail(f"{path.relative_to(ROOT)}: expected a single {prefix} string")
        payload = json.loads(content[len(prefix) :])
        expected = tokens["colors"][mode]
        if payload["variant"] != mode:
            fail(f"{path.relative_to(ROOT)}: variant mismatch")
        # Higher legacy values can opt both modes into Codex's high contrast UI on migration.
        expected_contrast = 45 if mode == "light" else 60
        if payload["theme"].get("contrast") != expected_contrast:
            fail(f"codex.{mode}: expected contrast {expected_contrast}")
        if payload["theme"]["accent"] != expected["primary"]:
            fail(f"{path.relative_to(ROOT)}: accent token drift")
        if payload["theme"]["surface"] != expected["canvas"]:
            fail(f"{path.relative_to(ROOT)}: surface token drift")
        if payload["theme"]["ink"] != expected["ink"]:
            fail(f"{path.relative_to(ROOT)}: ink token drift")
        if payload["theme"].get("opaqueWindows") is not True:
            fail(f"{path.relative_to(ROOT)}: expected opaque windows")
        semantic = payload["theme"]["semanticColors"]
        for key, role in (("diffAdded", "success"), ("diffRemoved", "error"), ("skill", "accent-teal")):
            require_color(f"codex.{mode}.{key}", semantic.get(key), expected[role])


def validate_ghostty(tokens: dict[str, object]) -> dict[str, str]:
    config = (ROOT / "themes" / "ghostty" / "config.ghostty").read_text(encoding="utf-8")
    if re.search(r"^\s*scrollback-limit(?:-bytes|-lines)?\s*=", config, re.MULTILINE):
        fail("ghostty: leave scrollback capacity at the client default")
    bindings = {}
    for keys, action in re.findall(r"^\s*keybind\s*=\s*([^\s=]+)\s*=\s*(\S+)", config, re.MULTILINE):
        if keys in bindings:
            fail(f"ghostty: duplicate shortcut {keys}")
        bindings[keys] = action
    if bindings.get("super+k") != "goto_split:up" or bindings.get("super+alt+k") != "clear_screen":
        fail("ghostty: check the shortcuts for moving up and clearing scrollback")

    # The editors share Ghostty's standard blue, which has no dedicated token.
    ansi_blue = {}
    for mode in ("light", "dark"):
        path = ROOT / "themes" / "ghostty" / f"inkshade-{mode}"
        content = path.read_text(encoding="utf-8")
        pairs = re.findall(r"^palette\s*=\s*(\d+)=([0-9a-fA-F]{6})$", content, re.MULTILINE)
        palette = {int(index): "#" + color for index, color in pairs}
        if len(pairs) != 16 or set(palette) != set(range(16)):
            fail(f"{path.relative_to(ROOT)}: expected one color per ANSI index 0-15")
        fields = dict(re.findall(r"^([a-z-]+)\s*=\s*(\S+)$", content, re.MULTILINE))
        colors = tokens["colors"][mode]
        for key, role in (("background", "canvas"), ("foreground", "body"),
                          ("cursor-color", "text-accent"), ("cursor-text", "on-primary")):
            require_color(f"ghostty.{mode}.{key}", fields.get(key), colors[role][1:])
        require_contrast(f"ghostty.{mode}.cursor", "#" + fields["cursor-text"], "#" + fields["cursor-color"])
        for key in ("selection-foreground", "selection-background"):
            if not re.fullmatch(r"[0-9a-fA-F]{6}", fields.get(key, "")):
                fail(f"{path.relative_to(ROOT)}: missing or invalid {key}")
        require_contrast(f"ghostty.{mode}.selection", "#" + fields["selection-foreground"],
                         "#" + fields["selection-background"])
        # The black and white slots double as backgrounds. Ghostty adjusts them at render time.
        if fields.get("minimum-contrast") != "3":
            fail(f"{path.relative_to(ROOT)}: expected minimum-contrast = 3")
        for index, color in palette.items():
            if index not in (0, 7, 15):
                require_contrast(f"ghostty.{mode}.ansi.{index}", color, colors["canvas"])
        require_color(f"ghostty.{mode}.yellow", palette[3], colors["warning"])
        require_color(f"ghostty.{mode}.cyan", palette[6], colors["accent-teal"])
        if mode == "light":
            require_color(f"ghostty.{mode}.bright-black", palette[8], colors["muted"])
        require_color(f"ghostty.{mode}.bright-blue", palette[12], colors["ansi-bright-blue"])
        require_color(f"ghostty.{mode}.bright-cyan", palette[14], colors["ansi-bright-cyan"])
        if palette[4].lower() == palette[6].lower() or palette[12].lower() == palette[14].lower():
            fail(f"ghostty.{mode}: blue and cyan must differ")
        ansi_blue[mode] = palette[4]
    return ansi_blue


def validate_typora_names() -> None:
    for path in (ROOT / "themes" / "typora").glob("*.css"):
        if "_" in path.name:
            fail(f"{path.relative_to(ROOT)}: Typora filenames must use hyphens")


def main() -> None:
    tokens = load_json(TOKENS_PATH)
    validate_token_shape(tokens)
    validate_contrast(tokens)
    ansi_blue = validate_ghostty(tokens)
    validate_vscode(tokens, ansi_blue)
    validate_zed(tokens, ansi_blue)
    validate_writing_themes(tokens)
    validate_codex(tokens)
    validate_typora_names()

    subprocess.run(
        [str(ROOT / "themes" / "vscode" / "scripts" / "validate-theme.sh")],
        cwd=ROOT,
        check=True,
    )
    print("Inkshade cross-platform validation passed")


if __name__ == "__main__":
    main()
