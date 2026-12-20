import unittest

from apps.core.identificacion_ec import cedula_ec_valida, ruc_ec_formato_valido


class IdentificacionEcTests(unittest.TestCase):
    def test_cedula_modulo_10(self):
        self.assertTrue(cedula_ec_valida('1719304188'))
        self.assertFalse(cedula_ec_valida('1719304189'))
        self.assertFalse(cedula_ec_valida('0019304188'))
        self.assertFalse(cedula_ec_valida('171930418A'))

    def test_ruc_natural_y_sociedad(self):
        self.assertTrue(ruc_ec_formato_valido('1719304188001'))
        self.assertFalse(ruc_ec_formato_valido('1719304189001'))
        self.assertFalse(ruc_ec_formato_valido('1719304188000'))
        # El SRI no establece un algoritmo general para RUC de sociedades.
        self.assertTrue(ruc_ec_formato_valido('1799999999001'))
