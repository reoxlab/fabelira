"""Pruebas del CLI headless: guion, reparto y encargo sin tocar Colab ni Drive."""

import importlib.util
import os

RUTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas", "fabelira-cli.py")
spec = importlib.util.spec_from_file_location("fabelira_cli", RUTA)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def test_leer_guion_dialogo():
    """Dos personajes separados por línea en blanco dan dos partes."""
    partes, personajes = cli.leer_guion("Newton: ¿Por qué cae?\n\nEinstein (alegre): Porque sí.\n")
    assert personajes == ["Newton", "Einstein"]
    assert len(partes) == 2
    assert partes[1][0]["tono"] == "alegre"


def test_asignar_voces_tutorial_y_pedida():
    """Sin pedido alterna marco/sara; con pedido respeta la voz fija."""
    voces = cli.cargar_voces()
    reparto = cli.asignar_voces(["Newton", "Einstein"], {"Einstein": "damian"}, voces)
    assert reparto == {"Newton": "marco", "Einstein": "damian"}


def test_francisco_pendiente_no_se_usa():
    """La voz de Francisco sin registrar se rechaza con el motivo exacto."""
    voces = cli.cargar_voces()
    if "francisco" in voces:
        return
    try:
        cli.asignar_voces(["Francisco"], {"Francisco": "francisco"}, voces)
    except ValueError as e:
        assert "referencia limpia" in str(e)
    else:
        raise AssertionError("debió rechazar la voz pendiente")


def test_encargo_completo():
    """El encargo trae voces, referencias, partes, subtítulos y todo junto."""
    voces = cli.cargar_voces()
    texto = "Newton: Una frase.\n\nEinstein: Otra frase.\n"
    reparto = cli.asignar_voces(["Newton", "Einstein"], {}, voces)
    encargo = cli.armar_encargo("prueba-cli", texto, reparto, voces)
    assert encargo["nombre"] == "prueba-cli"
    assert encargo["subtitulos"] == "normales"
    assert encargo["completo"].endswith("Todo junto")
    assert len(encargo["partes"]) == 2
    assert all(os.path.exists(r) for r in encargo["refs"].values())
