"""Validación local de estructura; no consulta la existencia de una persona o RUC."""


def cedula_ec_valida(numero: str) -> bool:
    numero = str(numero or '').strip()
    if len(numero) != 10 or not numero.isascii() or not numero.isdigit():
        return False
    provincia = int(numero[:2])
    if provincia not in range(1, 25) and provincia != 30:
        return False
    if int(numero[2]) > 5:
        return False
    productos = [int(digito) * factor for digito, factor in zip(numero[:9], (2, 1, 2, 1, 2, 1, 2, 1, 2))]
    suma = sum(valor - 9 if valor > 9 else valor for valor in productos)
    return (10 - suma % 10) % 10 == int(numero[9])


def ruc_ec_formato_valido(numero: str) -> bool:
    """Valida el RUC natural; sociedades solo formato por cambio de numeración SRI."""
    numero = str(numero or '').strip()
    if len(numero) != 13 or not numero.isascii() or not numero.isdigit():
        return False
    if numero[2] in '012345':
        return cedula_ec_valida(numero[:10]) and int(numero[10:]) > 0
    return True
