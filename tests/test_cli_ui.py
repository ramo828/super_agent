from io import StringIO

from super_agent import cli_ui


def test_thinking_panel_shows_only_a_bounded_safe_status():
    output = StringIO()
    private_thought = "private chain of thought including password=super-secret"
    opaque_secret = "aB3dE5fG7hJ9kL2mN4pQ6rS8tU1vW3xY5zA7bC9d"
    assert cli_ui.thinking_panel(
        {"thinking": private_thought + " " + opaque_secret},
        "qwen3:8b",
        "token=abc123secret",
        stream=output,
    )
    rendered = output.getvalue()
    assert "Private reasoning is not displayed" in rendered
    assert private_thought not in rendered
    assert "super-secret" not in rendered
    assert "abc123secret" not in rendered
    assert opaque_secret not in rendered


def test_ask_choice_non_tty_uses_default_without_reading_input():
    output = []

    def forbidden_input(_prompt):
        raise AssertionError("non-TTY must not request input")

    selected = cli_ui.ask_choice(
        "Action",
        ["Allow once", "Deny"],
        default=2,
        input_fn=forbidden_input,
        output=output.append,
        interactive=False,
    )
    assert selected == 2
    assert any("[2] Deny" in line for line in output)
    assert any("varsayılan seçildi" in line for line in output)


def test_ask_choice_supports_numbered_selection_and_details(capsys):
    output = []
    answers = iter(("?", "1"))

    def reader(_prompt):
        return next(answers)

    selected = cli_ui.ask_choice(
        "Approval",
        ["Allow once", "Deny"],
        default=2,
        details="Target: local workspace",
        input_fn=reader,
        output=output.append,
        interactive=True,
    )
    assert selected == 1
    assert "local workspace" in capsys.readouterr().out
    assert any("[?] Ayrıntı" in line for line in output)


def test_help_output_is_grouped_and_contains_usage_examples():
    text = cli_ui.help_text()
    expected = (
        "Oturum",
        "Proje ve model",
        "Skill ve hafıza",
        "Araştırma ve algoritma",
        "Bakım ve eğitim",
        "/skills        ",
        "Örnek: /arastirma derin <konu>",
        "Çıkış: /q | exit | quit",
    )
    for item in expected:
        assert item in text


def test_unknown_slash_command_suggests_nearest_command():
    assert "/skills" in cli_ui.command_suggestion("/skils")
