"""Safe exact arithmetic and single-variable linear equation solving."""
from __future__ import annotations

import ast
import json
import re
from fractions import Fraction

from ..registry import arac


def _normalize(expression: str) -> str:
    value = expression.strip()
    for source, target in (("×", "*"), ("·", "*"), ("÷", "/"), ("−", "-"), ("–", "-")):
        value = value.replace(source, target)
    value = re.sub(r"(?<=\d),(?=\d)", ".", value)
    value = re.sub(r"(?<=\d)\s*\(", "*(", value)
    value = re.sub(r"(?<=\d)\s*x\b", "*x", value, flags=re.I)
    value = re.sub(r"(?<=\))\s*(?=[\dx(])", "*", value, flags=re.I)
    return value


def _number(node: ast.AST) -> Fraction:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _number(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
        left, right = _number(node.left), _number(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if right.denominator != 1 or abs(right.numerator) > 12:
            raise ValueError("üs tam sayı olmalı ve mutlak değeri en fazla 12 olmalı")
        return left ** right.numerator
    raise ValueError("yalnızca sayılar ve +, -, *, /, ** işlemleri desteklenir")


def _linear(node: ast.AST) -> tuple[Fraction, Fraction]:
    if isinstance(node, ast.Name) and node.id == "x":
        return Fraction(1), Fraction(0)
    if isinstance(node, (ast.Constant, ast.UnaryOp)):
        return Fraction(0), _number(node)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        left, right = _linear(node.left), _linear(node.right)
        sign = 1 if isinstance(node.op, ast.Add) else -1
        return left[0] + sign * right[0], left[1] + sign * right[1]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left, right = _linear(node.left), _linear(node.right)
        if left[0] and right[0]:
            raise ValueError("doğrusal olmayan denklem desteklenmiyor")
        if left[0]:
            return left[0] * right[1], left[1] * right[1]
        if right[0]:
            return right[0] * left[1], right[1] * left[1]
        return Fraction(0), left[1] * right[1]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left, right = _linear(node.left), _linear(node.right)
        if right[0]:
            raise ValueError("paydada değişken kullanılamaz")
        if not right[1]:
            raise ZeroDivisionError("sıfıra bölme")
        return left[0] / right[1], left[1] / right[1]
    raise ValueError("yalnızca tek değişkenli doğrusal denklemler desteklenir")


def _format_fraction(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


@arac(
    "Aritmetik ifadeleri tam kesir hassasiyetiyle hesaplar veya x içeren doğrusal denklemleri çözer. "
    "İfadeyi ASCII matematik biçiminde ver; sonuç ve ondalık karşılığı döner.",
    grup="matematik",
    anahtar=("matematik", "hesapla", "işlem", "islem", "denklem", "olasılık", "olaslik", "probability", "calculate"),
    parametreler={"ifade": "Örn. 347 * 286, 7/12 + 5/18 veya 5(2x - 3) = 35"},
)
def matematik_hesapla(ifade: str) -> str:
    if not isinstance(ifade, str) or not ifade.strip():
        raise ValueError("ifade boş olamaz")
    if len(ifade) > 240:
        raise ValueError("ifade 240 karakterden uzun olamaz")
    normalized = _normalize(ifade)
    if normalized.count("=") > 1:
        raise ValueError("yalnızca tek eşitlik işareti desteklenir")
    if "=" in normalized:
        left_text, right_text = normalized.split("=", 1)
        if not left_text.strip() or not right_text.strip():
            raise ValueError("eşitliğin iki tarafı da gerekli")
        left = _linear(ast.parse(left_text.strip(), mode="eval").body)
        right = _linear(ast.parse(right_text.strip(), mode="eval").body)
        coefficient = left[0] - right[0]
        constant = right[1] - left[1]
        if not coefficient:
            raise ValueError("denklemin tek bir x çözümü yok")
        result = constant / coefficient
        return json.dumps({
            "ifade": ifade,
            "x": _format_fraction(result),
            "ondalik": format(float(result), ".12g"),
        }, ensure_ascii=False)
    tree = ast.parse(normalized, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 100:
        raise ValueError("ifade çok karmaşık")
    result = _number(tree.body)
    return json.dumps({
        "ifade": ifade,
        "sonuc": _format_fraction(result),
        "ondalik": format(float(result), ".12g"),
    }, ensure_ascii=False)


@arac(
    "İadesiz iki çekilişte iki renkten farklı renklerin gelme olasılığını tam hesaplar.",
    grup="matematik",
    anahtar=("olasılık", "olaslik", "probability", "farklı renk", "different colors"),
    parametreler={
        "kirmizi": "Kutudaki kırmızı top sayısı",
        "mavi": "Kutudaki mavi top sayısı",
    },
)
def farkli_renk_olasiligi(kirmizi: int, mavi: int) -> str:
    if kirmizi < 0 or mavi < 0:
        raise ValueError("top sayıları negatif olamaz")
    toplam = kirmizi + mavi
    if toplam < 2:
        raise ValueError("iadesiz iki çekiliş için en az iki top gerekli")
    probability = Fraction(2 * kirmizi * mavi, toplam * (toplam - 1))
    return json.dumps({
        "kirmizi": kirmizi,
        "mavi": mavi,
        "cekim": 2,
        "olasilik": _format_fraction(probability),
        "ondalik": format(float(probability), ".12g"),
    }, ensure_ascii=False)
