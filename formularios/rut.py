import itertools


def _validate_rut(rut):
    if not rut or '-' not in rut:
        return False
    try:
        rut_body, dv = rut.split('-')
        rut_body = rut_body.replace('.', '')
        if not rut_body.isdigit():
            return False

        rut_digits = map(int, reversed(rut_body))
        factors = itertools.cycle(range(2, 8))
        s = sum(d * f for d, f in zip(rut_digits, factors))
        res = 11 - (s % 11)

        if res == 11:
            expected_dv = '0'
        elif res == 10:
            expected_dv = 'K'
        else:
            expected_dv = str(res)

        return dv.upper() == expected_dv
    except (ValueError, TypeError):
        return False
