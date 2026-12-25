"""Tests de T11: semáforo (`evaluador.semaforo`, diseño §4.7).

Cubre RF-25 a RF-27: CP-50 a CP-59 y CP-64 a CP-67. Las comparaciones se
preparan a mano, sin LLM ni perfil; las empresas, citas e `id` son ficticios.

Cálculos a mano (valores por defecto: verde ≥ 80 con como máximo 1 hueco
obligatorio, ámbar ≥ 50, parcial = 0,5, eliminatorias idioma y formación):
- CP-50: 5/5 × 100 = 100 → verde.
- CP-51: 4/5 × 100 = 80; 1 hueco → verde.
- CP-52: 8/10 × 100 = 80; 2 huecos > 1 → ámbar.
- CP-53: (2 + 0,5 + 0,5)/4 × 100 = 75 → ámbar.
- CP-54: 2/4 × 100 = 50 → ámbar (límite exacto).
- CP-55: (1 + 0,5)/4 × 100 = 37,5 → 38 (ROUND_HALF_UP) → rojo.
- CP-56: sin obligatorios; deseables 1/2 × 100 = 50 → ámbar.
- CP-58: 9/10 × 100 = 90 en las dos; deseables 2/2 = 100 frente a 1/2 = 50.
- CP-59: 3/4 × 100 = 75; ámbar con verde ≥ 80, verde con verde ≥ 70.
- CP-64: 9/10 × 100 = 90, pero el idioma obligatorio en hueco → rojo.
- CP-65: (3 + 0,5)/4 × 100 = 87,5 → 88; la titulación en parcial no elimina → verde.
- CP-66: 5/5 = 100; el idioma deseable en hueco no elimina → verde; deseables 0/1 = 0.
- CP-67: 4/5 × 100 = 80; tecnología en hueco, 1 hueco → verde, sin eliminatorios.
"""

from pathlib import Path

from evaluador.comparacion import SEPARADOR_MOTIVOS
from evaluador.config import Config, cargar_config
from evaluador.modelos import (
    OfertaComparada,
    OfertaEvaluada,
    OfertaExtraida,
    OfertaSeparada,
    RequisitoComparado,
    RequisitoLLM,
)
from evaluador.semaforo import evaluar, huecos, motivos_eliminatorios, ordenar, parciales

CONFIG = Config()
DATOS_CONFIG = Path(__file__).parent / "datos" / "config"


def req(estado: str, tipo: str = "obligatorio", categoria: str = "tecnologia", cita: str | None = None):
    """Requisito comparado ficticio. `cumple` y `parcial` llevan un `id` inventado (D3)."""
    return RequisitoComparado(
        requisito=RequisitoLLM(cita=cita or f"Requisito ficticio ({estado})", tipo=tipo, categoria=categoria),
        estado=estado,
        ids=[] if estado == "hueco" else ["tec-ficticia"],
        justificacion=f"justificación de prueba: {estado}",
    )


def oferta(*requisitos: RequisitoComparado, numero: int = 1, estado: str = "comparada") -> OfertaComparada:
    """Oferta comparada ficticia con los requisitos dados."""
    separada = OfertaSeparada(numero=numero, empresa=f"Mermeladas Inventadas {numero} S.L.", url=None, texto="Oferta.")
    extraida = OfertaExtraida(
        oferta=separada,
        estado="extraida",
        puesto="Programador/a",
        requisitos=[r.requisito for r in requisitos],
        modelo="falso",
        intentos=1,
    )
    return OfertaComparada(extraida=extraida, estado=estado, requisitos=list(requisitos), modo="codigo")


def obligatorios(cumple: int = 0, parcial: int = 0, hueco: int = 0) -> list[RequisitoComparado]:
    return [req("cumple")] * cumple + [req("parcial")] * parcial + [req("hueco")] * hueco


# --- RF-25 y RF-26: puntuación y color -----------------------------------------


def test_cp50_todo_cumple_verde():
    """5 cumple de 5: 5/5 × 100 = 100 → verde."""
    resultado = evaluar(oferta(*obligatorios(cumple=5)), CONFIG)
    assert isinstance(resultado, OfertaEvaluada)
    assert resultado.puntuacion == 100
    assert resultado.color == "verde"
    assert resultado.eliminatorios == []


def test_cp51_un_hueco_sigue_verde():
    """4 cumple y 1 hueco: 4/5 × 100 = 80, un solo hueco obligatorio → verde."""
    resultado = evaluar(oferta(*obligatorios(cumple=4, hueco=1)), CONFIG)
    assert resultado.puntuacion == 80
    assert resultado.color == "verde"


def test_cp52_dos_huecos_ambar():
    """8 cumple y 2 huecos: 8/10 × 100 = 80, pero 2 huecos > 1 → ámbar."""
    resultado = evaluar(oferta(*obligatorios(cumple=8, hueco=2)), CONFIG)
    assert resultado.puntuacion == 80
    assert resultado.color == "ambar"


def test_cp53_parciales_ambar():
    """2 cumple y 2 parcial: (2 + 0,5 + 0,5)/4 × 100 = 75 → ámbar."""
    resultado = evaluar(oferta(*obligatorios(cumple=2, parcial=2)), CONFIG)
    assert resultado.puntuacion == 75
    assert resultado.color == "ambar"


def test_cp54_limite_exacto_ambar():
    """2 cumple y 2 huecos: 2/4 × 100 = 50 → ámbar (≥ 50)."""
    resultado = evaluar(oferta(*obligatorios(cumple=2, hueco=2)), CONFIG)
    assert resultado.puntuacion == 50
    assert resultado.color == "ambar"


def test_cp55_redondeo_hacia_arriba_rojo():
    """1 cumple, 1 parcial y 2 huecos: 1,5/4 × 100 = 37,5 → 38 (ROUND_HALF_UP) → rojo."""
    resultado = evaluar(oferta(*obligatorios(cumple=1, parcial=1, hueco=2)), CONFIG)
    assert resultado.puntuacion == 38
    assert resultado.color == "rojo"


def test_cp55_redondeo_medio_no_va_al_par():
    """Los valores medios suben siempre: 0,5/4 × 100 = 12,5 → 13 (round() daría 12, al par).

    Y 1,5/8 × 100 = 18,75 → 19 (no es valor medio; redondeo normal).
    """
    assert evaluar(oferta(*obligatorios(cumple=1, parcial=1, hueco=6)), CONFIG).puntuacion == 19
    assert evaluar(oferta(*obligatorios(parcial=1, hueco=3)), CONFIG).puntuacion == 13


def test_cp56_sin_obligatorios_usa_deseables():
    """Sin obligatorios; 2 deseables, 1 cumple: 1/2 × 100 = 50 → ámbar."""
    resultado = evaluar(oferta(req("cumple", tipo="deseable"), req("hueco", tipo="deseable")), CONFIG)
    assert resultado.puntuacion == 50
    assert resultado.puntuacion_deseables == 50
    assert resultado.color == "ambar"


def test_cp57_no_evaluada_gris():
    """Oferta `no_evaluada`: gris, sin puntuación ni eliminatorios, y no es un error."""
    no_evaluada = oferta(estado="no_evaluada")
    no_evaluada = no_evaluada.model_copy(update={"motivo": "sin requisitos que comparar"})
    resultado = evaluar(no_evaluada, CONFIG)
    assert resultado.color == "gris"
    assert resultado.puntuacion is None
    assert resultado.puntuacion_deseables is None
    assert resultado.eliminatorios == []


def test_cp57_comparada_sin_requisitos_gris():
    """Sin requisitos no hay datos para dar un color (RF-26): gris."""
    resultado = evaluar(oferta(), CONFIG)
    assert resultado.color == "gris"
    assert resultado.puntuacion is None


def test_cp58_desempate_por_deseables():
    """Dos verdes de 90 (9/10): va primero la de deseables 100 (2/2) frente a 50 (1/2)."""
    deseables_50 = [req("cumple", tipo="deseable"), req("hueco", tipo="deseable")]
    deseables_100 = [req("cumple", tipo="deseable"), req("cumple", tipo="deseable")]
    a = evaluar(oferta(*obligatorios(cumple=9, hueco=1), *deseables_50, numero=1), CONFIG)
    b = evaluar(oferta(*obligatorios(cumple=9, hueco=1), *deseables_100, numero=2), CONFIG)
    assert (a.color, a.puntuacion, a.puntuacion_deseables) == ("verde", 90, 50)
    assert (b.color, b.puntuacion, b.puntuacion_deseables) == ("verde", 90, 100)
    assert [o.comparada.extraida.oferta.numero for o in ordenar([a, b])] == [2, 1]


def test_cp58_orden_por_color_y_puntuacion():
    """Orden: verde, ámbar, rojo y gris; dentro de cada color, de mayor a menor puntuación."""
    gris = evaluar(oferta(numero=1, estado="no_evaluada"), CONFIG)
    rojo = evaluar(oferta(*obligatorios(cumple=1, hueco=3), numero=2), CONFIG)  # 25
    ambar_75 = evaluar(oferta(*obligatorios(cumple=3, hueco=1), numero=3), CONFIG)  # 75
    verde = evaluar(oferta(*obligatorios(cumple=5), numero=4), CONFIG)  # 100
    ambar_50 = evaluar(oferta(*obligatorios(cumple=2, hueco=2), numero=5), CONFIG)  # 50
    ordenadas = ordenar([gris, rojo, ambar_50, verde, ambar_75])
    assert [o.comparada.extraida.oferta.numero for o in ordenadas] == [4, 3, 5, 2, 1]


def test_cp59_umbral_verde_configurable():
    """3 cumple y 1 hueco: 3/4 × 100 = 75. Ámbar por defecto (verde ≥ 80); verde con el TOML de verde ≥ 70."""
    comparada = oferta(*obligatorios(cumple=3, hueco=1))
    assert evaluar(comparada, CONFIG).color == "ambar"
    config_70 = cargar_config(DATOS_CONFIG / "cp59_umbral_verde_70.toml")
    resultado = evaluar(comparada, config_70)
    assert resultado.puntuacion == 75
    assert resultado.color == "verde"


def test_cp59_otros_valores_configurables():
    """valor_parcial, max_huecos_verde, umbral_ambar y categorías eliminatorias salen de la configuración."""
    # 2 cumple y 2 parcial con parcial = 0,25: (2 + 0,5)/4 × 100 = 62,5 → 63.
    assert evaluar(oferta(*obligatorios(cumple=2, parcial=2)), Config(valor_parcial=0.25)).puntuacion == 63
    # 4 cumple y 1 hueco = 80, pero con max_huecos_verde = 0 ya no es verde.
    assert evaluar(oferta(*obligatorios(cumple=4, hueco=1)), Config(max_huecos_verde=0)).color == "ambar"
    # 2 cumple y 2 huecos = 50: con umbral_ambar = 60 pasa a rojo.
    assert evaluar(oferta(*obligatorios(cumple=2, hueco=2)), Config(umbral_ambar=60)).color == "rojo"
    # Tecnología obligatoria en hueco: eliminatoria solo si se configura así.
    comparada = oferta(*obligatorios(cumple=4), req("hueco", categoria="tecnologia"))
    resultado = evaluar(comparada, Config(categorias_eliminatorias=["tecnologia"]))
    assert (resultado.color, resultado.eliminatorios) == ("rojo", [4])


# --- Eliminatorios (RF-26) ------------------------------------------------------


def test_cp64_idioma_obligatorio_hueco_rojo():
    """9 cumple y 1 idioma obligatorio en hueco: 9/10 × 100 = 90, pero es eliminatorio → rojo, con el motivo."""
    idioma = req("hueco", categoria="idioma", cita="Alemán C1 imprescindible")
    resultado = evaluar(oferta(*obligatorios(cumple=4), idioma, *obligatorios(cumple=5)), CONFIG)
    assert resultado.puntuacion == 90
    assert resultado.color == "rojo"
    assert resultado.eliminatorios == [4]
    motivos = motivos_eliminatorios(resultado)
    assert len(motivos) == 1
    assert "Alemán C1 imprescindible" in motivos[0]
    assert "idioma" in motivos[0]


def test_cp64_formacion_obligatoria_hueco_rojo():
    """Formación obligatoria en hueco también es eliminatoria (categorías por defecto)."""
    titulo = req("hueco", categoria="formacion", cita="Grado en Astronomía Recreativa")
    resultado = evaluar(oferta(titulo, *obligatorios(cumple=9)), CONFIG)
    assert (resultado.puntuacion, resultado.color, resultado.eliminatorios) == (90, "rojo", [0])


def test_cp65_titulacion_parcial_no_eliminatoria():
    """3 cumple y titulación obligatoria en parcial: 3,5/4 × 100 = 87,5 → 88 → verde, sin eliminatorios."""
    titulo = req("parcial", categoria="formacion", cita="Grado en Astronomía Recreativa")
    resultado = evaluar(oferta(*obligatorios(cumple=3), titulo), CONFIG)
    assert resultado.eliminatorios == []
    assert resultado.puntuacion == 88
    assert resultado.color == "verde"


def test_cp66_idioma_deseable_hueco_no_eliminatorio():
    """5 cumple obligatorios e idioma deseable en hueco: 100 → verde; deseables 0/1 = 0."""
    idioma = req("hueco", tipo="deseable", categoria="idioma", cita="Se valorará noruego")
    resultado = evaluar(oferta(*obligatorios(cumple=5), idioma), CONFIG)
    assert resultado.eliminatorios == []
    assert resultado.color == "verde"
    assert resultado.puntuacion == 100
    assert resultado.puntuacion_deseables == 0


def test_cp67_tecnologia_obligatoria_hueco_solo_resta():
    """4 cumple y tecnología obligatoria en hueco: 4/5 × 100 = 80 → verde, sin eliminatorios."""
    tecnologia = req("hueco", categoria="tecnologia", cita="Experiencia con Cobolito")
    resultado = evaluar(oferta(*obligatorios(cumple=4), tecnologia), CONFIG)
    assert resultado.eliminatorios == []
    assert resultado.puntuacion == 80
    assert resultado.color == "verde"
    assert motivos_eliminatorios(resultado) == []


# --- RF-27: huecos y parciales --------------------------------------------------


def test_rf27_huecos_obligatorios_primero_con_cita():
    """Los huecos salen primero los obligatorios y después los deseables, cada uno con su cita literal."""
    comparada = oferta(
        req("hueco", tipo="deseable", cita="Se valorará Kotlinés"),
        req("cumple"),
        req("hueco", cita="Dominio de Fortranix"),
        req("parcial"),
        req("hueco", tipo="deseable", cita="Se valorará Rubíes"),
        req("hueco", cita="Carné de grúa espacial"),
    )
    lista = huecos(evaluar(comparada, CONFIG))
    assert [r.requisito.cita for r in lista] == [
        "Dominio de Fortranix",
        "Carné de grúa espacial",
        "Se valorará Kotlinés",
        "Se valorará Rubíes",
    ]


def test_rf27_parciales_con_justificacion_completa():
    """Los parciales se listan con su justificación íntegra, también la de varias reglas (« | »)."""
    justificacion = SEPARADOR_MOTIVOS.join(["pide C1; el perfil tiene B2 (ingles)", "pide 3 años; el perfil tiene 1"])
    parcial = RequisitoComparado(
        requisito=RequisitoLLM(cita="Inglés C1 y 3 años en Londres", tipo="obligatorio", categoria="idioma"),
        estado="parcial",
        ids=["ingles"],
        justificacion=justificacion,
    )
    deseable = req("parcial", tipo="deseable", cita="Se valorará Pythonés avanzado")
    lista = parciales(evaluar(oferta(deseable, req("cumple"), parcial), CONFIG))
    assert [r.requisito.cita for r in lista] == ["Inglés C1 y 3 años en Londres", "Se valorará Pythonés avanzado"]
    assert lista[0].justificacion == justificacion
