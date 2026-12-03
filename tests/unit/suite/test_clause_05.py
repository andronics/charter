"""Clause 5: no print or logging configuration outside setup, and no OpenTelemetry SDK."""

import pytest

from tests.unit.suite.builder import CONFIG, DEPENDENCY, FILES, PACKAGE
from tests.unit.suite.harness import passes, violates

# A module nothing imports: it is read, never run.
OTHER = f"src/{PACKAGE}/other.py"
BODY = "    source = os.environ if environ is None else environ\n"
LOGGER = "import logging\n\nlog = logging.getLogger(__name__)\n"
METADATA = f"site/{PACKAGE}-1.0.0.dist-info/METADATA"
# Declared, so that clause 8 has nothing to say about the imports.
OTEL = {METADATA: FILES[METADATA] + "Requires-Dist: opentelemetry-api\n"}


def in_setup(body: str) -> dict[str, str | None]:
    return {CONFIG: FILES[CONFIG].replace(BODY, body + BODY)}


@pytest.mark.parametrize(
    "source",
    [
        "print('hello')\n",
        "def greet() -> None:\n    print('hello')\n",
        "show = print\n",
        "list(map(print, ()))\n",
        "def greet(out: object = print) -> None:\n    pass\n",
        "import builtins\n\nbuiltins.print('hello')\n",
        "from builtins import print as show\n\nshow('hello')\n",
        "class C:\n    def print(self) -> None:\n        print('inside')\n",
        "from string import *\n\nprint('hello')\n",
    ],
    ids=[
        "call",
        "in-function",
        "reference",
        "passed",
        "default",
        "builtins",
        "aliased",
        "method-of-the-name",
        "after-star",
    ],
)
def test_a_use_of_print_is_found(source: str) -> None:
    violates(5, {OTHER: source}, "`print`")


@pytest.mark.parametrize(
    ("source", "name"),
    [
        ("import logging\n\nlogging.basicConfig()\n", "logging.basicConfig"),
        ("from logging import basicConfig as setup\n\nsetup()\n", "logging.basicConfig"),
        ("import logging\n\nsetup = logging.basicConfig\n", "logging.basicConfig"),
        ("import logging.config\n\nlogging.config.dictConfig({})\n", "logging.config.dictConfig"),
        ("from logging import config\n\nconfig.fileConfig('f')\n", "logging.config.fileConfig"),
        ("from logging.config import dictConfig\n\ndictConfig({})\n", "logging.config.dictConfig"),
        ("import logging\n\nlogging.disable()\n", "logging.disable"),
        (LOGGER + "log.addHandler(logging.NullHandler())\n", "addHandler"),
        (LOGGER + "log.removeHandler(logging.NullHandler())\n", "removeHandler"),
        (LOGGER + "log.setLevel('INFO')\n", "setLevel"),
        (LOGGER + "logging.StreamHandler().setFormatter(None)\n", "setFormatter"),
        ("import logging\n\nlogging.getLogger('x').setLevel(10)\n", "setLevel"),
        (LOGGER + "log.propagate = False\n", ".propagate"),
        (LOGGER + "log.handlers = []\n", ".handlers"),
        (LOGGER + "log.handlers += [logging.NullHandler()]\n", ".handlers"),
        (LOGGER + "log.handlers, other = [], 1\n", ".handlers"),
        (LOGGER + "log.handlers[:] = []\n", ".handlers"),
        (LOGGER + "del log.handlers[0]\n", ".handlers"),
        (LOGGER + "log.handlers.clear()\n", "handlers.clear"),
    ],
    ids=[
        "basicConfig",
        "basicConfig-alias",
        "basicConfig-reference",
        "dictConfig",
        "fileConfig",
        "dictConfig-from",
        "disable",
        "addHandler",
        "removeHandler",
        "setLevel",
        "setFormatter",
        "setLevel-on-call",
        "propagate",
        "handlers",
        "handlers-augmented",
        "handlers-unpacked",
        "handlers-slice",
        "handlers-del",
        "handlers-clear",
    ],
)
def test_logging_configuration_outside_setup_is_found(source: str, name: str) -> None:
    violates(5, {OTHER: source}, name)


def test_a_default_of_a_setup_function_is_not_exempt() -> None:
    source = FILES[CONFIG].replace("(environ:", "(out: object = print, environ:")
    violates(5, {CONFIG: source}, "`print`")


def test_a_helper_a_setup_function_calls_is_not_exempt() -> None:
    source = FILES[CONFIG].replace(BODY, "    _say()\n" + BODY)
    violates(5, {CONFIG: source + "\n\ndef _say() -> None:\n    print('hello')\n"}, "`print`")


@pytest.mark.parametrize(
    "body",
    [
        "    print('configured')\n",
        "    import logging\n\n    logging.basicConfig()\n",
        "    import logging.config\n\n    logging.config.dictConfig({})\n",
        (
            "    import logging\n\n    log = logging.getLogger('demo')\n"
            "    log.handlers.clear()\n    log.addHandler(logging.NullHandler())\n"
            "    log.setLevel('INFO')\n    log.propagate = False\n    log.handlers = []\n"
        ),
        "    def quiet() -> None:\n        print()\n\n",
    ],
    ids=["print", "basicConfig", "dictConfig", "logger", "closure"],
)
def test_the_body_of_a_setup_function_is_exempt(body: str) -> None:
    passes(in_setup(body))


@pytest.mark.parametrize(
    "source",
    [
        '"""Never calls print() or logging.basicConfig()."""\n',
        "class Console:\n    def print(self) -> None:\n        pass\n\n\nConsole().print()\n",
        "def say(console: object) -> None:\n    console.print()  # type: ignore[attr-defined]\n",
        "def print() -> None:\n    pass\n\n\nprint()\n",
        LOGGER + "log.info('x')\nlevel = log.level\nhandlers = list(log.handlers)\n",
        LOGGER + "log.addFilter(logging.Filter())\n",
        "def setLevel(level: int) -> None:\n    pass\n\n\nsetLevel(1)\n",
        "seen: set[int] = set()\nseen.clear()\n",
        "from typing import Any\n\n\ndef stop(logging: Any) -> None:\n    logging.disable()\n",
    ],
    ids=[
        "docstring",
        "own-method",
        "console-print",
        "own-print",
        "reading",
        "filter",
        "bare-function",
        "other-clear",
        "parameter",
    ],
)
def test_what_only_looks_like_configuration_passes(source: str) -> None:
    passes({OTHER: source})


@pytest.mark.parametrize(
    ("source", "name"),
    [
        ("import opentelemetry.sdk\n", "opentelemetry.sdk"),
        ("import opentelemetry.sdk.trace as trace\n", "opentelemetry.sdk"),
        ("from opentelemetry.sdk.trace import TracerProvider\n", "opentelemetry.sdk"),
        ("from opentelemetry import sdk\n", "opentelemetry.sdk"),
        ("from opentelemetry import trace, exporter\n", "opentelemetry.exporter"),
        ("import opentelemetry.exporter.otlp\n", "opentelemetry.exporter"),
        ("def start() -> None:\n    from opentelemetry import sdk\n", "opentelemetry.sdk"),
        (
            "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    import opentelemetry.sdk\n",
            "opentelemetry.sdk",
        ),
        (
            "import importlib\n\nimportlib.import_module('opentelemetry.sdk.trace')\n",
            "opentelemetry.sdk",
        ),
        ("__import__('opentelemetry.exporter')\n", "opentelemetry.exporter"),
    ],
    ids=[
        "import",
        "alias",
        "from-submodule",
        "from-package",
        "second-name",
        "exporter",
        "deferred",
        "type-checking",
        "import-module",
        "dunder-import",
    ],
)
def test_an_opentelemetry_sdk_or_exporter_import_is_found(source: str, name: str) -> None:
    violates(5, {**OTEL, OTHER: source}, name)


def test_an_sdk_import_in_a_setup_function_is_not_exempt() -> None:
    violates(5, {**OTEL, **in_setup("    from opentelemetry import sdk\n")}, "opentelemetry.sdk")


@pytest.mark.parametrize(
    "source",
    [
        "from opentelemetry import metrics, trace\n",
        "import opentelemetry.trace\n",
        "from opentelemetry.metrics import get_meter\n",
        "import opentelemetry.sdk_like\n",
    ],
    ids=["api", "api-submodule", "api-from", "similar-name"],
)
def test_the_opentelemetry_api_passes(source: str) -> None:
    passes({**OTEL, OTHER: source})


def test_known_false_positive_set_level_on_an_object_that_is_no_logger_is_found() -> None:
    source = "def louder(mixer: object) -> None:\n    mixer.setLevel(11)  # type: ignore\n"
    violates(5, {OTHER: source}, "setLevel")


def test_known_false_positive_an_own_handlers_attribute_is_found() -> None:
    source = "class Bus:\n    def __init__(self) -> None:\n        self.handlers: list[int] = []\n"
    violates(5, {OTHER: source}, ".handlers")


@pytest.mark.parametrize(
    "source",
    [
        LOGGER + "log.handlers.append(logging.NullHandler())\n",
        LOGGER + "log.disabled = True\nlogging.root.level = 10\n",
        LOGGER + "attach = log.addHandler\nattach(logging.NullHandler())\n",
        LOGGER + "getattr(log, 'setLevel')(10)\n",
        "import sys\n\nsys.stdout.write('hello')\n",
        "import logging\n\nlogging.captureWarnings(True)\n",
        f"from {DEPENDENCY} import print\n\nprint('hello')\n",
    ],
    ids=[
        "handlers-append",
        "attributes",
        "bound-method",
        "getattr",
        "stdout",
        "captureWarnings",
        "another-librarys-print",
    ],
)
def test_known_gap_other_configuration_and_output_passes(source: str) -> None:
    passes({OTHER: source})
