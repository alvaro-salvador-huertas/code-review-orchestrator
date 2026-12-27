"""Contrato de la pregunta guiada, independiente del editor y del formato histórico."""

from dataclasses import dataclass
import unicodedata


_NAMES = {
    "\xa0": "Espacio no separable", "\u202f": "Espacio estrecho no separable",
    "\u200b": "Espacio de ancho cero", "\ufeff": "Marca BOM",
    "\t": "Tabulador", "\n": "Salto de línea", "\r": "Retorno de carro",
    "\u2028": "Separador de línea", "\u2029": "Salto de línea o de párrafo",
}
_BIDI = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


def describe(char):
    if char in _BIDI:
        return "Control bidireccional"
    category = unicodedata.category(char)
    default = {"Cf": "Carácter de formato", "Cc": "Carácter de control",
               "Zs": "Espacio especial"}.get(category, "Carácter no imprimible")
    return _NAMES.get(char, default)


@dataclass(frozen=True)
class Diagnosis:
    length: int
    count: int
    positions: tuple[int, ...]
    proposal: str | None

    @property
    def valid(self):
        return 1 <= self.length <= 500 and not self.count

    def explanation(self, text, *, problem=None):
        parts = []
        if not self.length:
            parts.append("Escribe una pregunta de hasta 500 caracteres.")
        if self.length > 500:
            extra = self.length - 500
            parts.append(f"Retira {extra} " + ("carácter." if extra == 1 else "caracteres."))
        if self.count:
            if problem is None:
                position = self.positions[0]
                if self.count > 1:
                    parts.append(f"Hay {self.count} caracteres incompatibles.")
            else:
                number, position = problem
                parts.append(f"{number} de {self.count} ·")
            char = text[position - 1]
            parts.append(f"{describe(char)} · U+{ord(char):04X} en la posición {position}.")
            if self.proposal is None:
                parts.append("Revisa el texto y edítalo a mano.")
        return " ".join(parts)


def diagnose(text):
    """Posiciones humanas en el original. Solo los espacios ASCII externos no cuentan."""
    length = len(text.strip(" "))
    if text.isprintable():
        return Diagnosis(length, 0, (), None)
    count = 0
    positions = []
    safe = True
    for pos, char in enumerate(text, 1):
        if not char.isprintable():
            count += 1
            if len(positions) < 500:
                positions.append(pos)
            # No borrar uniones, marcas de dirección ni componentes de secuencias.
            if char not in _NAMES and unicodedata.category(char) != "Zs":
                safe = False
    proposal = "".join(c if c.isprintable() else " " for c in text) if safe else None
    return Diagnosis(length, count, tuple(positions), proposal)
