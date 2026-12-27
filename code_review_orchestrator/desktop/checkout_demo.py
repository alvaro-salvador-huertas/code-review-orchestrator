"""Caso de lectura. Solo se entregan textos a Git y al validador de CRO."""

from pathlib import Path
import tempfile

from ..diff_review import guided, review_diff as diff


TITLE = "El descuento que rompe el envío gratuito"
QUESTION = ("¿Se calcula bien el envío después de aplicar un descuento? "
            "Comprueba si las pruebas detectarían una regresión.")
BASE = {
    "src/checkout.py": """from src.shipping import shipping_fee


def total(subtotal):
    return subtotal + shipping_fee(subtotal)
""",
    "src/shipping.py": """FREE_FROM = 5000
STANDARD_FEE = 499


def shipping_fee(subtotal):
    return 0 if subtotal >= FREE_FROM else STANDARD_FEE
""",
    "tests/test_checkout.py": """from src.checkout import total


def test_free_shipping():
    assert total(5500) == 5500


def test_standard_shipping():
    assert total(4000) == 4499
""",
}
CANDIDATE = {
    "src/checkout.py": """from src.shipping import shipping_fee


def total(subtotal, discount=0):
    discounted = subtotal - discount
    shipping = shipping_fee(subtotal)
    return discounted + shipping
""",
    "src/shipping.py": '''FREE_FROM = 5000
STANDARD_FEE = 499


def shipping_fee(after_discount):
    """Importes en céntimos. Envío gratis desde 50 € tras descontar."""
    return 0 if after_discount >= FREE_FROM else STANDARD_FEE
''',
    "tests/test_checkout.py": BASE["tests/test_checkout.py"] + """

def test_discount_with_free_shipping():
    assert total(5500, 500) == 5000


def test_discount_with_standard_shipping():
    assert total(4000, 500) == 3999
""",
}


def preview():
    from evals.compare_review_runs.fixtures import git_fixture

    with tempfile.TemporaryDirectory(prefix="cro-checkout-") as directory:
        repo = Path(directory) / "repo.git"
        commits = git_fixture(repo, [(BASE, None), (CANDIDATE, 1)])
        scope = diff.explain_local_files(repo, commits[1], commits[2], merge_base=False)
        _, checked = guided.validated(repo, scope, list(CANDIDATE), QUESTION)
        return scope, checked


def response(materials):
    path = "src/checkout.py"
    evidence = "shipping = shipping_fee(subtotal)"
    line = [s.strip() for s in CANDIDATE[path].splitlines()].index(evidence) + 1
    return diff.validate_response(diff.json_bytes({
        "resumen": "El envío debe ser gratis a partir de 50 € después del descuento, según "
                   "shipping.py. La caja descuenta bien el pedido, pero decide el envío "
                   "con el subtotal original en lugar de usar discounted.",
        "hallazgos": [{
            "archivo": path, "lado": "candidato", "linea": line, "evidencia": evidence,
            "impacto": "Un pedido de 55,00 € con 10,00 € de descuento baja a 45,00 €. "
                       "La tienda cobraría 45,00 € en vez de 49,99 € y perdería los 4,99 € del envío.",
            "comprobacion": "Los descuentos de test_checkout.py dejan el pedido en el mismo lado "
                            "del umbral. Añade un caso que lo cruce, assert total(5500, 1000) == 4999. "
                            "Comprueba también que al quedar justo en 50 € el envío siga siendo gratis.",
        }],
    }), materials)
