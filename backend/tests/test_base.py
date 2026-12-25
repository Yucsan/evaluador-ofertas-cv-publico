"""Test trivial de T01: el paquete se instala y se importa."""

import evaluador


def test_paquete_expone_version():
    assert isinstance(evaluador.__version__, str)
    assert evaluador.__version__
