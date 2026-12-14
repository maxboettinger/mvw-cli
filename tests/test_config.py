import pytest

from mvw.config import DEFAULTS, ConfigError, load, set_value


def test_load_missing_returns_defaults(tmp_path):
    cfg = load(tmp_path / "none.toml")
    assert cfg["resolution"] == DEFAULTS["resolution"]
    assert cfg["page_size"] == 500


def test_set_then_load_roundtrip_with_coercion(tmp_path):
    p = tmp_path / "config.toml"
    set_value("resolution", "high", p)
    set_value("page_size", "25", p)
    cfg = load(p)
    assert cfg["resolution"] == "high"
    assert cfg["page_size"] == 25  # coerced to int


def test_load_invalid_toml_raises_config_error(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("not = = valid")
    with pytest.raises(ConfigError, match=r"config\.toml"):
        load(p)


def test_set_value_unknown_key_raises(tmp_path):
    with pytest.raises(ConfigError, match="unknown config key"):
        set_value("pagesize", "50", tmp_path / "config.toml")


def test_set_value_bad_int_raises(tmp_path):
    with pytest.raises(ConfigError, match="page_size"):
        set_value("page_size", "abc", tmp_path / "config.toml")


def test_set_value_bad_float_raises(tmp_path):
    with pytest.raises(ConfigError, match="request_timeout"):
        set_value("request_timeout", "soon", tmp_path / "config.toml")


def test_set_value_on_corrupt_file_raises(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("not = = valid")
    with pytest.raises(ConfigError, match=r"config\.toml"):
        set_value("resolution", "high", p)


def test_default_user_agent_tracks_package_version():
    import mvw

    assert DEFAULTS["user_agent"] == f"mvw/{mvw.__version__}"


@pytest.mark.parametrize("key", ["download_dir", "template", "resolution", "user_agent"])
@pytest.mark.parametrize("text", ["true", "False"])
def test_set_keeps_true_as_text_for_string_keys(tmp_path, key, text):
    p = tmp_path / "config.toml"
    set_value(key, text, p)
    assert p.read_text() == f'{key} = "{text}"\n'


def test_set_preserves_unknown_boolean(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("extra = true\n")
    set_value("page_size", "25", p)
    assert "extra = true" in p.read_text()
    assert load(p)["page_size"] == 25


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ('page_size = "abc"', "page_size"),
        ("page_size = true", "page_size"),
        ("page_size = 0", "page_size"),
        ('request_timeout = "x"', "request_timeout"),
        ("request_timeout = 0", "request_timeout"),
        ("template = true", "template"),
        ("resolution = 5", "resolution"),
    ],
)
def test_load_rejects_wrong_types(tmp_path, line, key):
    p = tmp_path / "config.toml"
    p.write_text(line + "\n")
    with pytest.raises(ConfigError, match=key):
        load(p)


def test_load_accepts_int_timeout(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("request_timeout = 30\n")
    assert load(p)["request_timeout"] == 30


def test_load_ignores_unknown_keys(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('extra = "x"\n')
    assert load(p)["extra"] == "x"


@pytest.mark.parametrize("key", ["page_size", "request_timeout"])
def test_set_rejects_zero(tmp_path, key):
    with pytest.raises(ConfigError, match=key):
        set_value(key, "0", tmp_path / "config.toml")


@pytest.mark.parametrize("text", ["nan", "inf", "-inf"])
def test_set_rejects_non_finite_timeout(tmp_path, text):
    with pytest.raises(ConfigError, match="request_timeout"):
        set_value("request_timeout", text, tmp_path / "config.toml")


@pytest.mark.parametrize("text", ["nan", "inf", "-inf"])
def test_load_rejects_non_finite_timeout(tmp_path, text):
    p = tmp_path / "config.toml"
    p.write_text(f"request_timeout = {text}\n")
    with pytest.raises(ConfigError, match="request_timeout"):
        load(p)


def test_load_rejects_huge_int_timeout(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("request_timeout = 1" + "0" * 400 + "\n")
    with pytest.raises(ConfigError, match="request_timeout"):
        load(p)
