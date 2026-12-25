"""Tests del guardián con LLM (T20, RF-44): G7 `afirmacion_sin_id` y el aviso `exagera`. Usan `LLMFalso`."""

import json
from datetime import date

import pytest
from evaluador import prompts
from evaluador.fase2.guardian import ContextoGuardian, comprobar_con_llm
from evaluador.fase2.modelos import FraseLLM
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import ErrorOllama, LLMFalso
from evaluador.modelos import Perfil

PERFIL = Perfil.model_validate(
    {
        "contacto": {"nombre": "Marta Ejemplo Quiroga"},
        "tecnologias": [
            {
                "id": "python",
                "nombre": "Python",
                "evidencia": "Dos proyectos personales ficticios",
                "nivel": "avanzado",
                "anios": 5,
            },
            {"id": "java", "nombre": "Java", "evidencia": "Curso corto ficticio", "nivel": "basico"},
        ],
    }
)


def ctx() -> ContextoGuardian:
    return ContextoGuardian(
        perfil=PERFIL,
        requisitos=[],
        vocabulario=cargar_vocabulario(),
        idioma="es",
        min_palabras=0,
        max_palabras=10_000,
        hoy=date(2026, 12, 14),
    )


def frase(texto: str, *ids: str) -> FraseLLM:
    return FraseLLM(texto=texto, ids=list(ids))


def respuesta(*veredictos: tuple[int, str]) -> str:
    return json.dumps({"veredictos": [{"frase": n, "si_no": s, "motivo": "motivo ficticio"} for n, s in veredictos]})


def falso_por_prompt(g7: str | BaseException, exagera: str | BaseException) -> LLMFalso:
    """LLM que responde según el prompt de sistema recibido (G7 o `exagera`)."""

    def calculo(sistema, usuario, esquema):
        elegido = g7 if sistema == prompts.AFIRMACIONES_V1 else exagera
        if isinstance(elegido, BaseException):
            raise elegido
        return elegido

    return LLMFalso(calculo)


def test_cp95_frase_sin_ids_que_afirma_da_g7():
    frases = [frase("Tengo amplia experiencia liderando equipos")]
    llm = falso_por_prompt(respuesta((1, "si")), respuesta())
    errores, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert [e.codigo for e in errores] == ["afirmacion_sin_id"]
    assert errores[0].frase == 1
    assert "motivo ficticio" in errores[0].mensaje
    assert not [a for a in avisos if a.codigo == "guardian_llm_no_disponible"]


def test_cp96_frase_sin_ids_que_no_afirma_pasa():
    frases = [frase("Me interesa su apuesta por la IA aplicada a la salud")]
    llm = falso_por_prompt(respuesta((1, "no")), respuesta())
    errores, _ = comprobar_con_llm(frases, ctx(), llm)
    assert errores == []
    assert llm.llamadas == 1  # solo G7: no hay frases con ids para `exagera`


def test_g7_solo_recibe_las_frases_sin_ids_con_su_numero_global():
    frases = [frase("Trabajo con Python.", "python"), frase("Me atrae el sector."), frase("Admiro su producto.")]
    llm = falso_por_prompt(respuesta((2, "no"), (3, "si")), respuesta((1, "no")))
    errores, _ = comprobar_con_llm(frases, ctx(), llm)
    assert [(e.codigo, e.frase) for e in errores] == [("afirmacion_sin_id", 3)]
    g7 = next(p for p in llm.peticiones if p[0] == prompts.AFIRMACIONES_V1)
    assert "Me atrae el sector." in g7[1] and "Admiro su producto." in g7[1]
    assert "Trabajo con Python." not in g7[1]


def test_exagera_es_aviso_y_lleva_la_evidencia_de_los_ids():
    frases = [frase("Soy un gran conocedor de Java.", "java")]
    llm = falso_por_prompt(respuesta(), respuesta((1, "si")))
    errores, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert errores == []  # `exagera` no bloquea
    exagera = [a for a in avisos if a.codigo == "exagera"]
    assert len(exagera) == 1 and "1" in exagera[0].mensaje and "motivo ficticio" in exagera[0].mensaje
    peticion = next(p for p in llm.peticiones if p[0] == prompts.EXAGERA_V1)
    assert "Curso corto ficticio" in peticion[1]  # la evidencia del id citado
    assert llm.llamadas == 1  # no hay frases sin ids: no se llama a G7


def test_exagera_no_confunde_frases_que_no_se_preguntaron():
    frases = [frase("Trabajo con Python.", "python")]
    llm = falso_por_prompt(respuesta(), respuesta((7, "si")))
    _, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert not [a for a in avisos if a.codigo == "exagera"]


def test_las_comprobaciones_de_llm_solo_si_pasan_las_de_codigo():
    # La primera frase cita un id inexistente (G2): no se debe llamar al LLM.
    frases = [frase("Trabajo con Python.", "no-existe"), frase("Me atrae el sector.")]
    llm = LLMFalso([])
    errores, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert "id_inexistente" in [e.codigo for e in errores]
    assert llm.llamadas == 0
    assert not [a for a in avisos if a.codigo == "guardian_llm_no_disponible"]


@pytest.mark.parametrize("fallo", [ErrorOllama("tiempo agotado"), "esto no es json", '{"veredictos": "x"}'])
def test_llm_que_falla_da_aviso_y_no_bloquea(fallo):
    frases = [frase("Tengo amplia experiencia liderando equipos"), frase("Trabajo con Python.", "python")]
    llm = falso_por_prompt(fallo, fallo)
    errores, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert errores == []
    assert [a.codigo for a in avisos].count("guardian_llm_no_disponible") == 2


def test_g7_sin_veredicto_para_una_frase_da_aviso_con_su_numero():
    frases = [frase("Tengo amplia experiencia liderando equipos"), frase("Me atrae el sector.")]
    llm = falso_por_prompt(respuesta((2, "no")), respuesta())
    errores, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert errores == []
    assert [a.codigo for a in avisos] == ["guardian_llm_no_disponible"]
    assert "1" in avisos[0].mensaje and "faltan" in avisos[0].mensaje


def test_exagera_sin_veredicto_para_una_frase_da_aviso():
    frases = [frase("Trabajo con Python.", "python"), frase("Uso Java.", "java")]
    llm = falso_por_prompt(respuesta(), respuesta((1, "no")))
    _, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert [a.codigo for a in avisos] == ["guardian_llm_no_disponible"]
    assert "2" in avisos[0].mensaje


def test_veredicto_repetido_no_duplica_errores_y_motivo_largo_se_recorta():
    frases = [frase("Tengo amplia experiencia liderando equipos")]
    larga = json.dumps(
        {"veredictos": [{"frase": 1, "si_no": "si", "motivo": "x" * 500}, {"frase": 1, "si_no": "si", "motivo": "y"}]}
    )
    llm = falso_por_prompt(larga, respuesta())
    errores, avisos = comprobar_con_llm(frases, ctx(), llm)
    assert [e.codigo for e in errores] == ["afirmacion_sin_id"]
    assert avisos == []


def test_prompts_guardian_versionados():
    assert prompts.VERSION_AFIRMACIONES == "AFIRMACIONES_V1"
    assert prompts.PROMPT_AFIRMACIONES == prompts.AFIRMACIONES_V1
    assert prompts.VERSION_EXAGERA == "EXAGERA_V1"
    assert prompts.PROMPT_EXAGERA == prompts.EXAGERA_V1
