"""
Tests de local_math (tools/local_tools.py), le calcul de l'outil « calculate » du chat.

Régression observée en usage réel, sous Python 3.14 : à « Combien font
1847 × 293 + 4620 / 8 ? », l'outil répondait « Erreur calcul : module 'ast' has
no attribute 'Num' » à chaque appel. ast.Num, déprécié depuis Python 3.8, a été
retiré en 3.14 : plus aucun calcul n'aboutissait, et le modèle calculait de tête.
"""

import math

import pytest

from tools.local_tools import local_math


@pytest.mark.parametrize("expression, expected", [
    ("1847 * 293 + 4620 / 8", 541748.5),
    ("2 + 3", 5),
    ("7 - 10", -3),
    ("2 ** 10", 1024),
    ("17 % 5", 2),
    ("17 // 5", 3),
    ("-4 + +6", 2),
    ("(1 + 2) * (3 + 4)", 21),
    ("0.1 * 3", 0.1 * 3),
    ("1e3 / 4", 250.0),
])
def test_arithmetic(expression, expected):
    assert local_math(expression) == expected


@pytest.mark.parametrize("expression, expected", [
    ("math.sqrt(16)", 4.0),
    ("math.sqrt(9) + 1", 4.0),
    ("math.pow(2, 8)", 256.0),
    ("math.floor(-2.5)", -3),
    ("math.sin(0)", 0.0),
    ("math.sqrt(2 * 8)", 4.0),
])
def test_math_functions(expression, expected):
    assert local_math(expression) == pytest.approx(expected)


def test_int_stays_int():
    """Un calcul entier garde un résultat entier : « 5 », pas « 5.0 »."""
    result = local_math("1847 * 293")
    assert result == 541171 and isinstance(result, int)


@pytest.mark.parametrize("expression", [
    "'a' * 3",                       # chaîne : un ast.Constant, comme un nombre
    "True + 1",                      # booléen
    "None",
    "__import__('os').getcwd()",     # appel hors du module math
    "os.getcwd()",
    "math.sqrt('16')",
    "[1, 2, 3]",
    "x + 1",
    "1 if 2 else 3",
    "2 +",                           # erreur de syntaxe
])
def test_refused(expression):
    """Tout ce qui n'est pas un calcul est refusé, sans exception."""
    result = local_math(expression)
    assert isinstance(result, str) and result.startswith("Erreur")


def test_result_is_a_number():
    assert not isinstance(local_math("3.5 * 2"), str)
    assert math.isclose(local_math("4620 / 8"), 577.5)
