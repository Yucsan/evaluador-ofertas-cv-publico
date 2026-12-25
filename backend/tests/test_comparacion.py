"""Tests de T10 y T14: comparación (`evaluador.comparacion`, diseño §4.6).

T10, modo `codigo`: RF-20, RF-21 (paso 1), RF-23 y RF-24; CP-40, CP-41, CP-47 y
CP-48, y las reglas de `parcial` (idiomas y años).
T14, modo `llm`: RF-21 (paso 2) y RF-22; CP-42 a CP-46 y CP-49. El perfil de `datos/comparacion/` y las
ofertas son ficticios: empresas y personas inventadas.
"""

import json
from datetime import date
from pathlib import Path

import pytest
from evaluador.comparacion import SEPARADOR_MOTIVOS, anios_de, anios_pedidos, candidatos, comparar
from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.llm import ErrorOllama, LLMFalso, OllamaLLM
from evaluador.modelos import (
    OfertaComparada,
    OfertaExtraida,
    OfertaSeparada,
    RequisitoComparado,
    RequisitoLLM,
    RespuestaComparacion,
)
from evaluador.perfil import cargar_perfil
from evaluador.prompts import COMPARACION_V1, PROMPT_COMPARACION, VERSION_COMPARACION
from pydantic import ValidationError

DATOS = Path(__file__).parent / "datos" / "comparacion"
PERFIL = cargar_perfil(DATOS / "perfil.yaml")
CONFIG = Config()
HOY = date(2026, 12, 13)  # exp-soporte va de 2025-01 a 2026-12: 2 años justos.


def extraida(*requisitos: tuple[str, str, str], estado: str = "extraida", motivo: str | None = None) -> OfertaExtraida:
    """Oferta extraída ficticia a partir de tuplas (cita, tipo, categoria)."""
    oferta = OfertaSeparada(numero=1, empresa="Conservas Imaginarias S.L.", url=None, texto="Oferta ficticia.")
    return OfertaExtraida(
        oferta=oferta,
        estado=estado,
        motivo=motivo,
        puesto="Programador/a",
        requisitos=[RequisitoLLM(cita=c, tipo=t, categoria=k) for c, t, k in requisitos],
        modelo="falso",
        intentos=1,
    )


def comparar_cita(cita: str, categoria: str = "tecnologia", hoy: date = HOY) -> RequisitoComparado:
    """Compara una oferta de un solo requisito obligatorio en modo código y devuelve ese requisito."""
    resultado = comparar(extraida((cita, "obligatorio", categoria)), PERFIL, CONFIG, hoy=hoy)
    assert resultado.estado == "comparada"
    return resultado.requisitos[0]


# --- CP-40 y CP-41: candidatos (RF-21, paso 1) -------------------------------------


def test_cp40_candidato_por_nombre():
    assert candidatos("Experiencia con Python", PERFIL) == ["python"]


def test_cp41_candidato_por_alias():
    assert candidatos("Py", PERFIL) == ["python"]


def test_candidatos_ignoran_mayusculas_tildes_y_espacios():
    assert candidatos("nivel  alto de INGLES", PERFIL) == ["ingles"]


def test_candidatos_varios_en_orden_del_perfil():
    assert candidatos("SQL, Java y Python", PERFIL) == ["python", "java", "sql"]


def test_candidatos_sin_coincidencia():
    assert candidatos("Experiencia con Kubernetes", PERFIL) == []


def test_candidatos_nombre_corto_go_como_palabra_completa():
    assert candidatos("Desarrollo en Go", PERFIL) == ["go"]
    assert candidatos("Go/Rust", PERFIL) == ["go"]
    assert candidatos("Despliegue en Google Cloud", PERFIL) == []
    assert candidatos("Buen manejo de herramientas de logística", PERFIL) == []


def test_candidatos_java_no_casa_con_javascript():
    assert candidatos("Experiencia con JavaScript", PERFIL) == []
    assert candidatos("Java 17", PERFIL) == ["java"]


# --- CP-47 y CP-48: ofertas que no se comparan (RF-23) -------------------------------


def test_cp47_no_evaluada_no_se_compara():
    llm = LLMFalso([])
    entrada = extraida(estado="no_evaluada", motivo="oferta demasiado larga")
    for config in (CONFIG, Config(comparacion="llm")):
        resultado = comparar(entrada, PERFIL, config, llm=llm, hoy=HOY)
        assert resultado.estado == "no_evaluada"
        assert resultado.motivo == "oferta demasiado larga"
        assert resultado.requisitos == []
        assert resultado.extraida == entrada
    assert llm.llamadas == 0


def test_cp48_sin_requisitos_no_se_compara():
    llm = LLMFalso([])
    for config in (CONFIG, Config(comparacion="llm")):
        resultado = comparar(extraida(), PERFIL, config, llm=llm, hoy=HOY)
        assert resultado.estado == "no_evaluada"
        assert resultado.motivo == "sin requisitos que comparar"
        assert resultado.requisitos == []
    assert llm.llamadas == 0


# --- RF-20, RF-21 (paso 1) y RF-24: estados en modo código ---------------------------


def test_modo_codigo_cumple_hueco_y_salida_validada():
    entrada = extraida(
        ("Experiencia con Python", "obligatorio", "tecnologia"),
        ("Conocimientos de Kubernetes", "deseable", "tecnologia"),
    )
    resultado = comparar(entrada, PERFIL, CONFIG, hoy=HOY)
    assert isinstance(resultado, OfertaComparada)
    assert resultado.estado == "comparada"
    assert resultado.modo == "codigo"
    assert resultado.extraida == entrada
    cumple, hueco = resultado.requisitos
    assert cumple.requisito == entrada.requisitos[0]
    assert (cumple.estado, cumple.ids, cumple.candidatos) == ("cumple", ["python"], ["python"])
    assert "python" in cumple.justificacion
    assert (hueco.estado, hueco.ids, hueco.candidatos) == ("hueco", [], [])
    assert hueco.justificacion
    # RF-24: el objeto se puede volver a validar con Pydantic.
    assert OfertaComparada.model_validate_json(resultado.model_dump_json()) == resultado


def test_modo_codigo_no_llama_al_llm():
    llm = LLMFalso([])
    comparar(extraida(("Python", "obligatorio", "tecnologia")), PERFIL, CONFIG, llm=llm, hoy=HOY)
    assert llm.llamadas == 0


def test_cumple_sin_ids_no_es_valido():
    """D3: un `cumple` o `parcial` sin ningún `id` no se puede construir; un `hueco` no lleva `id`."""
    requisito = RequisitoLLM(cita="Python", tipo="obligatorio", categoria="tecnologia")
    for estado in ("cumple", "parcial"):
        with pytest.raises(ValidationError):
            RequisitoComparado(requisito=requisito, estado=estado, ids=[], justificacion="x", candidatos=[])
    with pytest.raises(ValidationError):
        RequisitoComparado(requisito=requisito, estado="hueco", ids=["python"], justificacion="x", candidatos=[])


# --- Regla de idiomas (MCER) --------------------------------------------------------


def test_idioma_b2_pedido_b1_en_perfil_es_parcial():
    resultado = comparar_cita("Nivel B2 de inglés", "idioma")
    assert resultado.estado == "parcial"
    assert resultado.ids == ["ingles"]
    assert resultado.justificacion == "pide B2; el perfil tiene B1 (ingles)"


def test_idioma_mismo_nivel_o_inferior_cumple():
    assert comparar_cita("Inglés B1", "idioma").estado == "cumple"
    assert comparar_cita("English (A2 or higher)", "idioma").estado == "cumple"


def test_idioma_nativo_cubre_c2():
    assert comparar_cita("Español nivel C2", "idioma").estado == "cumple"


def test_idioma_sin_nivel_mcer_no_se_interpreta():
    assert comparar_cita("Inglés fluido", "idioma").estado == "cumple"


def test_idioma_varios_niveles_se_toma_el_mas_bajo():
    assert comparar_cita("Inglés B1 o B2", "idioma").estado == "cumple"


def test_idioma_varios_idiomas_se_mira_el_de_nivel_mas_bajo():
    resultado = comparar_cita("Inglés y español, nivel B2", "idioma")
    assert resultado.estado == "parcial"
    assert resultado.ids == ["ingles", "espanol"]
    assert resultado.justificacion == "pide B2; el perfil tiene B1 (ingles)"


def test_idioma_nivel_dentro_de_palabra_no_cuenta():
    assert comparar_cita("Inglés para ventas B2B", "idioma").estado == "cumple"


# --- Regla de años ------------------------------------------------------------------


def test_anios_n_mas_es_parcial():
    resultado = comparar_cita("3+ años de experiencia con Python")
    assert resultado.estado == "parcial"
    assert resultado.ids == ["python"]
    assert resultado.justificacion == "pide 3 años; el perfil tiene 2 (python)"


def test_anios_rango_toma_el_minimo():
    assert comparar_cita("1-2 años de experiencia con Go").estado == "cumple"
    assert comparar_cita("2-4 años de experiencia con Go").estado == "parcial"


def test_anios_en_ingles():
    resultado = comparar_cita("3 years of experience with Python")
    assert resultado.estado == "parcial"
    assert comparar_cita("1 year of Go").estado == "cumple"


def test_anios_al_menos_n():
    assert comparar_cita("Al menos 2 años programando en Python").estado == "cumple"
    assert comparar_cita("Mínimo 5 años con Java").estado == "parcial"


def test_anios_decimales_en_la_justificacion():
    resultado = comparar_cita("1,5 años con Go")
    assert resultado.estado == "parcial"
    assert resultado.justificacion == "pide 1,5 años; el perfil tiene 1 (go)"


def test_anios_desconocidos_no_bajan_a_parcial():
    assert comparar_cita("5 años de SQL").estado == "cumple"


def test_anios_desconocidos_lo_dice_la_justificacion():
    resultado = comparar_cita("5 años de SQL")
    assert resultado.estado == "cumple"
    assert resultado.ids == ["sql"]
    assert resultado.justificacion == "aparece en la cita: sql | pide 5 años, años no indicados en el perfil"


def test_cumple_sin_anios_pedidos_no_anade_nota():
    assert comparar_cita("Experiencia con SQL").justificacion == "aparece en la cita: sql"


@pytest.mark.parametrize(
    ("cita", "esperado"),
    [
        ("3 años de experiencia", 3),
        ("3+ años", 3),
        ("1-2 años", 1),
        ("3 years", 3),
        ("3 o más años de experiencia", 3),
        ("3 or more years of experience", 3),
        ("Entre 2 y 4 años de experiencia", 2),
        ("3 to 5 years of experience", 3),
        ("2-4 years", 2),
        ("2 – 4 años", 2),
        ("5+ yrs", 5),
        ("5 yrs of Python", 5),
        ("1 año", 1),
        ("un año de experiencia", 1),
        ("Al menos dos años con Python", 2),
        ("tres años", 3),
        ("diez años", 10),
        ("one year of experience", 1),
        ("three years", 3),
        ("ten years", 10),
        ("entre dos y cuatro años", 2),
        ("1,5 años", 1.5),
        ("Experiencia con Python", None),
        ("Python 3", None),
    ],
)
def test_anios_pedidos_formas_reconocidas(cita, esperado):
    assert anios_pedidos(cita) == esperado


@pytest.mark.parametrize(
    "cita",
    [
        "Ser mayor de 18 años",
        "Mayores de 18 años",
        "Mayor de edad",
        "Over 18",
        "Over 18 years",
        "18 years or older",
        "At least 18 years old",
        "Aged 18 years or over",
        "Edad entre 18 y 30 años",
        "18 años de edad",
    ],
)
def test_anios_pedidos_no_cuenta_la_edad(cita):
    assert anios_pedidos(cita) is None


def test_anios_pedidos_edad_y_experiencia_en_la_misma_cita():
    assert anios_pedidos("Mayor de 18 años y 3 años de experiencia") == 3


def test_anios_por_edad_no_bajan_a_parcial():
    resultado = comparar_cita("Python; ser mayor de 18 años")
    assert resultado.estado == "cumple"
    assert resultado.justificacion == "aparece en la cita: python"


def test_motivos_de_varias_reglas_se_separan_con_barra():
    """Las dos reglas usan «;» por dentro, así que entre motivos va « | »."""
    assert SEPARADOR_MOTIVOS == " | "
    resultado = comparar_cita("Inglés B2 y 3 años de Python", "otro")
    assert resultado.estado == "parcial"
    assert resultado.ids == ["python", "ingles"]
    assert resultado.justificacion == "pide B2; el perfil tiene B1 (ingles) | pide 3 años; el perfil tiene 2 (python)"


def test_anios_se_toma_el_mejor_candidato():
    """Basta con que un candidato con años conocidos cubra lo pedido (RF-20: «al menos un elemento»)."""
    assert comparar_cita("4 años con Java o Python").estado == "cumple"
    assert comparar_cita("5 años con Java o Python").estado == "parcial"


def test_anios_de_experiencia_con_hoy_inyectable():
    experiencia = PERFIL.experiencia[0]
    assert anios_de(experiencia, HOY) == 2
    assert anios_de(PERFIL.tecnologias[0], HOY) == 2
    assert anios_de(PERFIL.tecnologias[3], HOY) is None
    assert anios_de(PERFIL.idiomas[0], HOY) is None
    assert comparar_cita("Soporte técnico: 3 años", "experiencia").estado == "parcial"
    assert comparar_cita("Soporte técnico: 3 años", "experiencia", hoy=date(2027, 12, 1)).estado == "cumple"


def test_sin_anios_en_la_cita_cumple():
    assert comparar_cita("Experiencia con Go").estado == "cumple"


# --- T14: modo `llm` (RF-21, paso 2, y RF-22) ------------------------------------------
# El LLM falso devuelve respuestas preparadas. Los requisitos se numeran desde 1.

CONFIG_LLM = Config(comparacion="llm")


def resultado(indice: int, estado: str, ids: list[str], justificacion: str = "decisión ficticia") -> dict:
    return {"indice": indice, "estado": estado, "ids": ids, "justificacion": justificacion}


def respuesta(*resultados: dict) -> str:
    return json.dumps({"resultados": list(resultados)}, ensure_ascii=False)


def comparar_llm(entrada: OfertaExtraida, *respuestas: str | BaseException) -> tuple[OfertaComparada, LLMFalso]:
    llm = LLMFalso(list(respuestas))
    return comparar(entrada, PERFIL, CONFIG_LLM, llm=llm, hoy=HOY), llm


def codigos(requisito: RequisitoComparado) -> list[str]:
    return [a.codigo for a in requisito.avisos]


def test_cp42_cumple_con_id_existente():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    comparada, llm = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["python"], "Python en el perfil")))
    assert llm.llamadas == 1
    assert comparada.estado == "comparada"
    assert comparada.modo == "llm"
    (r,) = comparada.requisitos
    assert (r.estado, r.ids, r.candidatos) == ("cumple", ["python"], ["python"])
    assert r.justificacion == "Python en el perfil"
    assert r.avisos == []
    assert OfertaComparada.model_validate_json(comparada.model_dump_json()) == comparada


def test_cp43_cumple_con_id_inexistente_es_hueco():
    entrada = extraida(("Experiencia con Kubernetes", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["kubernetes"])))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids) == ("hueco", [])
    assert "sin_respaldo" in codigos(r)
    assert any("kubernetes" in a.mensaje for a in r.avisos)


def test_cp44_parcial_sin_ids_es_hueco():
    entrada = extraida(("Experiencia con Kubernetes", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "parcial", [])))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids) == ("hueco", [])
    assert codigos(r) == ["sin_respaldo"]


def test_cp45_hueco_con_candidato_genera_aviso_de_revision():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "hueco", [])))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids, r.candidatos) == ("hueco", [], ["python"])
    assert codigos(r) == ["revisar_hueco"]
    assert "python" in r.avisos[0].mensaje


def test_cp46_menos_resultados_que_requisitos_se_reintenta():
    entrada = extraida(
        ("Experiencia con Python", "obligatorio", "tecnologia"),
        ("Experiencia con Java", "obligatorio", "tecnologia"),
        ("Conocimientos de Kubernetes", "deseable", "tecnologia"),
    )
    dos = respuesta(resultado(1, "cumple", ["python"]), resultado(2, "cumple", ["java"]))
    tres = respuesta(resultado(1, "cumple", ["python"]), resultado(2, "cumple", ["java"]), resultado(3, "hueco", []))
    comparada, llm = comparar_llm(entrada, dos, tres)
    assert llm.llamadas == 2
    assert comparada.estado == "comparada"
    assert [r.estado for r in comparada.requisitos] == ["cumple", "cumple", "hueco"]


def test_cp49_dos_respuestas_no_validas_no_evaluada():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    comparada, llm = comparar_llm(entrada, "{json roto", respuesta(resultado(1, "aprobado", ["python"])))
    assert llm.llamadas == 2
    assert comparada.estado == "no_evaluada"
    assert comparada.modo == "llm"
    assert comparada.requisitos == []
    assert "respuesta no válida" in comparada.motivo


@pytest.mark.parametrize(
    "resultados",
    [
        [resultado(1, "cumple", ["python"]), resultado(1, "hueco", [])],  # índice repetido
        [resultado(1, "cumple", ["python"]), resultado(3, "hueco", [])],  # índice fuera de rango
        [resultado(0, "cumple", ["python"]), resultado(1, "hueco", [])],  # índices desde 0
        [resultado(1, "cumple", ["python"]), resultado(2, "hueco", []), resultado(3, "hueco", [])],  # de más
    ],
)
def test_rf22_formato_indices_no_validos_se_reintenta(resultados):
    entrada = extraida(
        ("Experiencia con Python", "obligatorio", "tecnologia"),
        ("Conocimientos de Kubernetes", "deseable", "tecnologia"),
    )
    buena = respuesta(resultado(1, "cumple", ["python"]), resultado(2, "hueco", []))
    comparada, llm = comparar_llm(entrada, respuesta(*resultados), buena)
    assert llm.llamadas == 2
    assert [r.estado for r in comparada.requisitos] == ["cumple", "hueco"]


def test_rf22_resultados_desordenados_se_asignan_por_indice():
    entrada = extraida(
        ("Experiencia con Python", "obligatorio", "tecnologia"),
        ("Conocimientos de Kubernetes", "deseable", "tecnologia"),
    )
    comparada, llm = comparar_llm(entrada, respuesta(resultado(2, "hueco", []), resultado(1, "cumple", ["python"])))
    assert llm.llamadas == 1
    assert [(r.requisito.cita, r.estado) for r in comparada.requisitos] == [
        ("Experiencia con Python", "cumple"),
        ("Conocimientos de Kubernetes", "hueco"),
    ]


def test_rf22_justificacion_demasiado_larga_no_es_valida():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    larga = respuesta(resultado(1, "cumple", ["python"], "x" * 201))
    comparada, llm = comparar_llm(entrada, larga, larga)
    assert llm.llamadas == 2
    assert comparada.estado == "no_evaluada"


def test_rf22_ids_inexistentes_se_descartan_y_quedan_los_validos():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["python", "django"])))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids) == ("cumple", ["python"])
    assert codigos(r) == ["id_inexistente"]
    assert "django" in r.avisos[0].mensaje


def test_rf22_ids_repetidos_se_quedan_una_vez():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["python", "python"])))
    assert comparada.requisitos[0].ids == ["python"]


def test_rf22_hueco_con_ids_no_lleva_ids():
    entrada = extraida(("Experiencia con Kubernetes", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "hueco", ["python"])))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids) == ("hueco", [])
    assert r.avisos == []  # sin candidatos: no hay nada que revisar


def test_rf22_el_codigo_nunca_sube_un_hueco():
    """El LLM dice hueco y no hay candidatos: sigue hueco y sin avisos."""
    entrada = extraida(("Conocimientos de Kubernetes", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "hueco", [])))
    (r,) = comparada.requisitos
    assert (r.estado, r.avisos) == ("hueco", [])


def test_rf21_llm_relaciona_lo_que_el_codigo_no_ve():
    """«Programación orientada a objetos» no tiene candidatos, pero el LLM la respalda con `java`."""
    entrada = extraida(("Programación orientada a objetos", "obligatorio", "tecnologia"))
    comparada, _ = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["java"], "Java es orientado a objetos")))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids, r.candidatos) == ("cumple", ["java"], [])


def test_experiencia_sin_tecnologia_respaldada_por_experiencia():
    """Limitación de T12 en modo código: «Experiencia mínima de dos años» no tiene candidatos.
    En modo llm se respalda con un `id` de experiencia (exp-soporte tiene 2 años justos)."""
    entrada = extraida(("Experiencia mínima de dos años", "obligatorio", "experiencia"))
    assert comparar(entrada, PERFIL, CONFIG, hoy=HOY).requisitos[0].estado == "hueco"
    comparada, llm = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["exp-soporte"], "2 años de soporte")))
    (r,) = comparada.requisitos
    assert (r.estado, r.ids, r.candidatos) == ("cumple", ["exp-soporte"], [])
    # El perfil del mensaje lleva el id de la experiencia con sus años.
    usuario = llm.peticiones[0][1]
    linea = next(linea for linea in usuario.splitlines() if "exp-soporte" in linea)
    assert "2 años" in linea


def test_reglas_fijas_bajan_cumple_a_parcial():
    """Las reglas de idiomas y años del modo código hacen de tope: solo bajan `cumple` a `parcial`."""
    entrada = extraida(
        ("Nivel B2 de inglés", "obligatorio", "idioma"),
        ("3+ años de experiencia con Python", "obligatorio", "tecnologia"),
        ("Experiencia mínima de tres años", "obligatorio", "experiencia"),
    )
    comparada, _ = comparar_llm(
        entrada,
        respuesta(
            resultado(1, "cumple", ["ingles"], "inglés en el perfil"),
            resultado(2, "cumple", ["python"], "Python en el perfil"),
            resultado(3, "cumple", ["exp-soporte"], "experiencia en soporte"),
        ),
    )
    idioma, python, experiencia = comparada.requisitos
    assert (idioma.estado, idioma.ids) == ("parcial", ["ingles"])
    assert idioma.justificacion == "inglés en el perfil | pide B2; el perfil tiene B1 (ingles)"
    assert python.estado == "parcial"
    assert python.justificacion.endswith("pide 3 años; el perfil tiene 2 (python)")
    assert experiencia.estado == "parcial"
    assert experiencia.justificacion.endswith("pide 3 años; el perfil tiene 2 (exp-soporte)")


def test_reglas_fijas_no_suben_ni_tocan_lo_que_cumple():
    entrada = extraida(
        ("Inglés B1", "obligatorio", "idioma"),
        ("Nivel B2 de inglés", "obligatorio", "idioma"),
    )
    comparada, _ = comparar_llm(
        entrada,
        respuesta(resultado(1, "cumple", ["ingles"], "B1"), resultado(2, "parcial", ["ingles"], "B1 frente a B2")),
    )
    cumple, parcial = comparada.requisitos
    assert (cumple.estado, cumple.justificacion) == ("cumple", "B1")
    assert (parcial.estado, parcial.justificacion) == ("parcial", "B1 frente a B2")


def test_error_de_ollama_no_se_reintenta():
    entrada = extraida(("Experiencia con Python", "obligatorio", "tecnologia"))
    comparada, llm = comparar_llm(entrada, ErrorOllama("tiempo agotado"))
    assert llm.llamadas == 1
    assert comparada.estado == "no_evaluada"
    assert "tiempo agotado" in comparada.motivo


def test_una_llamada_por_oferta_con_esquema_y_mensaje():
    entrada = extraida(
        ("Experiencia con Python", "obligatorio", "tecnologia"),
        ("Conocimientos de Kubernetes", "deseable", "tecnologia"),
    )
    comparada, llm = comparar_llm(entrada, respuesta(resultado(1, "cumple", ["python"]), resultado(2, "hueco", [])))
    assert llm.llamadas == 1
    sistema, usuario, esquema = llm.peticiones[0]
    assert sistema == PROMPT_COMPARACION
    assert esquema == RespuestaComparacion.model_json_schema()
    # Requisitos numerados desde 1, con su cita y sus candidatos.
    assert "[1]" in usuario and "[2]" in usuario
    assert "Experiencia con Python" in usuario and "Conocimientos de Kubernetes" in usuario
    # Perfil resumido: todos los id, sin la evidencia (diseño §4.6).
    for _, _, elemento in PERFIL.elementos():
        assert elemento.id in usuario
        assert elemento.evidencia not in usuario


def test_modo_llm_sin_llm_es_un_error_de_programacion():
    with pytest.raises(ValueError):
        comparar(extraida(("Python", "obligatorio", "tecnologia")), PERFIL, CONFIG_LLM, hoy=HOY)


def test_version_del_prompt_de_comparacion():
    assert VERSION_COMPARACION == "COMPARACION_V1"
    assert PROMPT_COMPARACION == COMPARACION_V1


@pytest.mark.ollama
def test_ollama_real_comparacion_llm():
    """Comparación real con Ollama sobre una oferta de los datos de ejemplo y el perfil ficticio."""
    raiz = Path(__file__).resolve().parents[2]
    config = Config(comparacion="llm")
    llm = OllamaLLM(resolver_modelo(None, config), resolver_url(None), config.num_ctx, config.num_predict)
    try:
        llm.comprobar()
    except ErrorOllama as error:
        pytest.skip(f"Ollama no disponible: {error}")
    perfil = cargar_perfil(raiz / "data" / "ejemplos" / "perfil_ejemplo.yaml")
    oferta = OfertaSeparada(
        numero=1,
        empresa="Quelvia Logística",
        url=None,
        texto="Quelvia busca programador/a Python para su almacén. Experiencia mínima de dos años.",
    )
    entrada = OfertaExtraida(
        oferta=oferta,
        estado="extraida",
        puesto="programador/a Python",
        requisitos=[
            RequisitoLLM(cita="programador/a Python", tipo="obligatorio", categoria="tecnologia"),
            RequisitoLLM(cita="Experiencia mínima de dos años", tipo="obligatorio", categoria="experiencia"),
        ],
        modelo=llm.nombre,
        intentos=1,
    )
    comparada = comparar(entrada, perfil, config, llm=llm)
    assert comparada.modo == "llm"
    if comparada.estado == "comparada":
        ids_perfil = {e.id for _, _, e in perfil.elementos()}
        assert len(comparada.requisitos) == 2
        for r in comparada.requisitos:
            assert set(r.ids) <= ids_perfil
            assert (r.estado == "hueco") == (not r.ids)
