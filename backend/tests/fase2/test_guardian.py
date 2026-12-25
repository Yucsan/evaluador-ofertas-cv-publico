"""Tests del guardián por código (T19, RF-44 y RF-60): G2 a G6, G8 y avisos de empresa, puesto e idioma."""

import json
from datetime import date

import pytest
from construir import req
from evaluador.fase2.guardian import (
    ContextoGuardian,
    comprobar,
    comprobar_edicion,
    dividir_en_frases,
    validar_formato,
)
from evaluador.fase2.modelos import FraseLLM, RespuestaCarta
from evaluador.fase2.vocabulario import cargar_vocabulario, terminos_en_texto
from evaluador.modelos import Perfil

HOY = date(2026, 12, 14)

PERFIL = Perfil.model_validate(
    {
        "contacto": {"nombre": "Marta Ejemplo Quiroga"},
        "tecnologias": [
            {"id": "python", "nombre": "Python", "evidencia": "Proyectos ficticios", "nivel": "avanzado", "anios": 5},
            {
                "id": "java",
                "nombre": "Java",
                "alias": ["JDK"],
                "evidencia": "Prácticas",
                "nivel": "intermedio",
                "anios": 3.5,
            },
            {"id": "react", "nombre": "React", "evidencia": "Panel ficticio", "nivel": "intermedio"},
            {"id": "spring-boot", "nombre": "Spring Boot", "evidencia": "Curso", "nivel": "basico"},
        ],
        "experiencia": [
            {
                "id": "exp-acme",
                "nombre": "Acme Ficticia",
                "evidencia": "Contrato con Acme Ficticia",
                "puesto": "Desarrolladora",
                "empresa": "Acme Ficticia",
                "desde": "2019-01",
                "hasta": "2022-12",
                "tareas": ["Migración de 12 servicios a contenedores"],
            }
        ],
        "idiomas": [
            {"id": "ingles", "nombre": "Inglés", "evidencia": "Título ficticio", "nivel": "B2"},
            {"id": "espanol", "nombre": "Español", "evidencia": "Lengua materna", "nivel": "nativo"},
        ],
    }
)

VOCABULARIO = cargar_vocabulario()


def ctx(requisitos=None, **extra) -> ContextoGuardian:
    """Contexto de pruebas sin límites de longitud (salvo que se pidan)."""
    datos = {
        "perfil": PERFIL,
        "requisitos": requisitos or [],
        "vocabulario": VOCABULARIO,
        "idioma": "es",
        "min_palabras": 0,
        "max_palabras": 10_000,
        "hoy": HOY,
    }
    datos.update(extra)
    return ContextoGuardian(**datos)


def frase(texto: str, *ids: str) -> FraseLLM:
    return FraseLLM(texto=texto, ids=list(ids))


def frases_de(palabras: int) -> list[FraseLLM]:
    """Frases de 10 palabras (la última, con el resto) que suman `palabras` en total."""
    pendientes, frases = palabras, []
    while pendientes > 0:
        n = min(10, pendientes)
        frases.append(frase(" ".join(["palabra"] * n)))
        pendientes -= n
    return frases


def codigos(errores) -> list[str]:
    return [e.codigo for e in errores]


# --- G1 (validación del formato) -------------------------------------------------


def test_g1_formato_valido_y_no_valido():
    valida = {
        "saludo": "Estimados señores:",
        "parrafos": [[{"texto": f"Frase {i}.", "ids": ["python"]}] for i in range(3)],
        "despedida": "Atentamente,",
    }
    objeto, error = validar_formato(valida, RespuestaCarta)
    assert error is None and len(objeto.parrafos) == 3
    objeto, error = validar_formato(json.dumps(valida), RespuestaCarta)
    assert error is None and objeto.saludo == "Estimados señores:"
    ok = '{"saludo": "Hola", "parrafos": [[{"texto": "x", "ids": []}]] , "despedida": "Adiós"}'
    # 1 párrafo: el esquema pide de 3 a 4, así que no valida.
    objeto, error = validar_formato(ok, RespuestaCarta)
    assert objeto is None and error.codigo == "formato"
    objeto, error = validar_formato("esto no es json", RespuestaCarta)
    assert objeto is None and error.codigo == "formato"


# --- CP-88 a CP-94 ---------------------------------------------------------------


def test_cp88_id_inexistente():
    errores, _ = comprobar([frase("Uso Kubernetes a diario.", "kubernetes")], ctx())
    e = [x for x in errores if x.codigo == "id_inexistente"]
    assert len(e) == 1 and e[0].frase == 1 and "kubernetes" in e[0].mensaje


def test_cp89_afirma_hueco():
    requisitos = [req("Experiencia con Kubernetes", estado="hueco")]
    errores, _ = comprobar([frase("He usado Kubernetes en producción.", "python")], ctx(requisitos))
    assert "afirma_hueco" in codigos(errores)
    # Una frase que no lo nombra no da el error.
    errores, _ = comprobar([frase("He usado Python en producción.", "python")], ctx(requisitos))
    assert "afirma_hueco" not in codigos(errores)


def test_cp89_hueco_sin_claves_no_se_decide_por_codigo():
    requisitos = [req("Experiencia en el sector sanitario", estado="hueco")]
    errores, _ = comprobar([frase("Conozco bien el sector sanitario.", "python")], ctx(requisitos))
    assert "afirma_hueco" not in codigos(errores)


def test_cp90_sin_respaldo_go():
    errores, _ = comprobar([frase("Trabajé con Python y Go.", "python")], ctx())
    e = [x for x in errores if x.codigo == "sin_respaldo"]
    assert len(e) == 1 and "go" in e[0].mensaje.lower()


def test_cp90_elemento_del_perfil_fuera_de_los_ids():
    errores, _ = comprobar([frase("Trabajé con Python y Java.", "python")], ctx())
    e = [x for x in errores if x.codigo == "sin_respaldo"]
    assert len(e) == 1 and "Java" in e[0].mensaje
    errores, _ = comprobar([frase("Trabajé con Python y Java.", "python", "java")], ctx())
    assert errores == []


def test_cp90_tecnologia_de_proyecto_citado_vale():
    perfil = Perfil.model_validate(
        {
            "tecnologias": [{"id": "python", "nombre": "Python", "evidencia": "x", "nivel": "avanzado"}],
            "proyectos": [
                {
                    "id": "proy-uno",
                    "nombre": "Panel de pruebas",
                    "evidencia": "Repositorio ficticio",
                    "descripcion": "Panel de ejemplo.",
                    "tecnologias": ["python"],
                    "anio": 2024,
                }
            ],
        }
    )
    errores, _ = comprobar([frase("En el Panel de pruebas usé Python.", "proy-uno")], ctx(perfil=perfil))
    assert errores == []


def test_cp91_numero_de_anios_excesivo():
    # El perfil del test lleva `anios: 3` literal en esta tecnología.
    perfil = Perfil.model_validate(
        {"tecnologias": [{"id": "java", "nombre": "Java", "evidencia": "x", "nivel": "intermedio", "anios": 3}]}
    )
    errores, _ = comprobar([frase("Tengo 5 años de experiencia con Java.", "java")], ctx(perfil=perfil))
    assert codigos(errores) == ["numero"]
    errores, _ = comprobar([frase("Tengo 3 años de experiencia con Java.", "java")], ctx(perfil=perfil))
    assert errores == []


def test_cp91_anios_sin_dato_de_anios_es_error():
    errores, _ = comprobar([frase("Tengo 3 años con React.", "react")], ctx())
    assert codigos(errores) == ["numero"]


def test_g5_solo_cuenta_el_anio_de_las_fechas_y_los_miles():
    # «2019-01»: el mes 1 no es un número respaldado.
    errores, _ = comprobar([frase("Trabajé 1 mes en Acme Ficticia.", "exp-acme")], ctx())
    assert codigos(errores) == ["numero"]
    # «2.000» son dos mil, no un 2.
    errores, _ = comprobar([frase("Gestioné 2.000 usuarios con Python.", "python")], ctx())
    assert codigos(errores) == ["numero"]
    errores, _ = comprobar([frase("Gestioné 2 usuarios con Python.", "python")], ctx())
    assert codigos(errores) == ["numero"]


def test_g6_verbo_domino():
    errores, _ = comprobar([frase("Domino React.", "react")], ctx())
    assert codigos(errores) == ["nivel"]


def test_cp92_anios_redondeados_hacia_abajo_pasa():
    errores, _ = comprobar([frase("Tengo 3 años con Java.", "java")], ctx())
    assert errores == []


def test_cp93_anios_no_se_redondean_hacia_arriba():
    errores, _ = comprobar([frase("Tengo 4 años con Java.", "java")], ctx())
    assert codigos(errores) == ["numero"]


def test_cp93_numero_escrito_en_palabras():
    errores, _ = comprobar([frase("Tengo cinco años con Java.", "java")], ctx())
    assert codigos(errores) == ["numero"]
    errores, _ = comprobar([frase("I have five years of Java.", "java")], ctx(idioma="en"))
    assert codigos(errores) == ["numero"]


def test_cp93_otros_numeros_deben_estar_en_los_datos():
    errores, _ = comprobar([frase("Migré 12 servicios en Acme Ficticia.", "exp-acme")], ctx())
    assert errores == []
    errores, _ = comprobar([frase("Migré 40 servicios en Acme Ficticia.", "exp-acme")], ctx())
    assert codigos(errores) == ["numero"]
    errores, _ = comprobar([frase("Trabajé en Acme Ficticia desde 2019.", "exp-acme")], ctx())
    assert errores == []
    errores, _ = comprobar([frase("Trabajé en Acme Ficticia desde 2015.", "exp-acme")], ctx())
    assert codigos(errores) == ["numero"]


def test_cp93_anios_de_una_experiencia_se_calculan_con_las_fechas():
    # 2019-01 a 2022-12: 4 años exactos.
    errores, _ = comprobar([frase("Cuatro años en Acme Ficticia.", "exp-acme")], ctx())
    assert errores == []
    errores, _ = comprobar([frase("Cinco años en Acme Ficticia.", "exp-acme")], ctx())
    assert codigos(errores) == ["numero"]


def test_cp94_nivel_alto_sobre_tecnologia_intermedia():
    errores, _ = comprobar([frase("Tengo un dominio avanzado de React.", "react")], ctx())
    assert codigos(errores) == ["nivel"]


def test_cp94_nivel_alto_sobre_tecnologia_avanzada_pasa():
    errores, _ = comprobar([frase("Tengo un dominio avanzado de Python.", "python")], ctx())
    assert errores == []


def test_cp94_nivel_alto_sobre_idioma():
    errores, _ = comprobar([frase("Tengo un nivel avanzado de inglés.", "ingles")], ctx())
    assert codigos(errores) == ["nivel"]
    errores, _ = comprobar([frase("Mi nivel de español es avanzado.", "espanol")], ctx())
    assert errores == []


# --- CP-97 y avisos --------------------------------------------------------------


def test_cp97_longitud_insuficiente():
    errores, _ = comprobar(frases_de(120), ctx(min_palabras=150, max_palabras=350))
    assert codigos(errores) == ["longitud"] and errores[0].frase is None


def test_cp97_longitud_excesiva_y_correcta():
    errores, _ = comprobar(frases_de(400), ctx(min_palabras=150, max_palabras=350))
    assert codigos(errores) == ["longitud"]
    errores, _ = comprobar(frases_de(200), ctx(min_palabras=150, max_palabras=350))
    assert errores == []


def test_cp105_aviso_sin_empresa_y_sin_puesto():
    frases = [frase("Me interesa mucho este proyecto de datos.")]
    errores, avisos = comprobar(frases, ctx(empresa="Nimbus Ficticia", puesto="Ingeniera de datos"))
    assert errores == []
    assert {a.codigo for a in avisos} == {"sin_empresa", "sin_puesto"}
    frases = [frase("Me interesa el puesto de Ingeniera de datos.")]
    errores, avisos = comprobar(frases, ctx(empresa="Nimbus Ficticia", puesto="Ingeniera de datos"))
    assert errores == [] and [a.codigo for a in avisos] == ["sin_empresa"]


def test_cp105_sin_aviso_si_se_nombran():
    frases = [frase("Me interesa el puesto de Ingeniera de datos en Nimbus Ficticia.")]
    errores, avisos = comprobar(frases, ctx(empresa="Nimbus Ficticia", puesto="Ingeniera de datos"))
    assert errores == [] and avisos == []


def test_aviso_idioma_distinto():
    ingles = (
        "We are looking for a team that will offer you the chance to work with the people "
        "of our company and you will be part of the team that is working on the product."
    )
    _, avisos = comprobar([frase(ingles)], ctx(idioma="es"))
    assert [a.codigo for a in avisos] == ["idioma_distinto"]
    _, avisos = comprobar([frase(ingles)], ctx(idioma="en"))
    assert avisos == []


# --- Modo «contra todo el perfil» (RF-60) ------------------------------------------


def test_dividir_en_frases():
    assert dividir_en_frases("Hola. Tengo 3,5 años de Java; me gusta.\nFin") == [
        "Hola.",
        "Tengo 3,5 años de Java;",
        "me gusta.",
        "Fin",
    ]


def test_cp124_edicion_todo_son_avisos():
    texto = "Trabajé con Python y Go. Tengo 9 años con Java. Soy experta en React."
    avisos = comprobar_edicion(texto, ctx())
    assert sorted(a.codigo for a in avisos) == ["nivel", "numero", "sin_respaldo"]


def test_cp124_edicion_no_exige_ids_y_usa_todo_el_perfil():
    # Python y Java están en el perfil: sin ids de la frase no hay aviso por ellos.
    assert comprobar_edicion("Trabajé con Python y Java durante tres años.", ctx()) == []


def test_cp124_edicion_avisa_de_huecos_y_longitud():
    requisitos = [req("Experiencia con Kubernetes", estado="hueco")]
    avisos = comprobar_edicion("Uso Kubernetes.", ctx(requisitos, min_palabras=50))
    assert {a.codigo for a in avisos} == {"afirma_hueco", "longitud"}


# --- Términos ambiguos del vocabulario (aviso de T18) ------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        "Quiero ir a la oficina y go to market no me interesa.",
        "Trabajo con menos recursos, less is more.",
        "Un servicio rest sin estado, de forma safe y solid.",
        "Una cocina lean con chef propio y un entorno sketch ligero.",
        "Con la unity del equipo, express y de forma lambda.",
    ],
)
def test_ambiguos_en_minuscula_no_son_tecnologia(texto):
    assert terminos_en_texto(texto, VOCABULARIO) == []
    errores, _ = comprobar([frase(texto, "python")], ctx())
    assert errores == []


def test_ambiguos_escritos_como_tecnologia_si_cuentan():
    assert "go" in terminos_en_texto("Programo en Go y en Python.", VOCABULARIO)
    assert "spring" in terminos_en_texto("Uso Spring.", VOCABULARIO)
    assert "r" in terminos_en_texto("Análisis con R.", VOCABULARIO)
    assert "c" in terminos_en_texto("Sé C y C++.", VOCABULARIO)
    assert "c" not in terminos_en_texto("Sé C++.", VOCABULARIO)


def test_ambiguo_que_esta_en_el_perfil_no_da_error():
    # «Spring Boot» está en el perfil (tecnología básica): «Spring» no es un término ajeno.
    errores, _ = comprobar([frase("Hice un curso de Spring Boot.", "spring-boot")], ctx())
    assert errores == []


def test_ambiguo_no_da_falso_aviso_en_g3():
    requisitos = [req("Se valora Go o Rust", estado="hueco")]
    errores, _ = comprobar([frase("Me gusta ir a por todas, go figure.", "python")], ctx(requisitos))
    assert "afirma_hueco" not in codigos(errores)
    errores, _ = comprobar([frase("Trabajé con Go.", "python")], ctx(requisitos))
    assert "afirma_hueco" in codigos(errores)


# --- Términos del vocabulario dentro de nombres de otros elementos (D3) ------------

PERFIL_CURSO = Perfil.model_validate(
    {
        "tecnologias": [{"id": "python", "nombre": "Python", "evidencia": "x", "nivel": "avanzado", "anios": 5}],
        "formacion": [
            {
                "id": "curso-k8s",
                "nombre": "Curso de Docker y Kubernetes",
                "evidencia": "Certificado ficticio",
                "titulo": "Curso de contenedores",
                "centro": "Academia Ficticia",
                "anio": 2022,
            }
        ],
        "certificaciones": [
            {
                "id": "aws-cp",
                "nombre": "AWS Cloud Practitioner",
                "evidencia": "Certificado ficticio",
                "emisor": "Nube Ficticia",
                "anio": 2023,
            }
        ],
    }
)


def test_cp89_termino_dentro_del_nombre_de_un_curso_sigue_siendo_hueco():
    requisitos = [req("Experiencia con Kubernetes", estado="hueco")]
    errores, _ = comprobar(
        [frase("He usado Kubernetes en producción.", "python")], ctx(requisitos, perfil=PERFIL_CURSO)
    )
    assert "afirma_hueco" in codigos(errores)


def test_cp90_termino_dentro_del_nombre_de_un_elemento_no_citado_es_sin_respaldo():
    errores, _ = comprobar([frase("He usado AWS en producción.", "python")], ctx(perfil=PERFIL_CURSO))
    assert codigos(errores) == ["sin_respaldo"]
    # Con el id citado, el término está en el nombre de un id permitido y vale.
    errores, _ = comprobar([frase("Tengo la certificación de AWS.", "aws-cp")], ctx(perfil=PERFIL_CURSO))
    assert errores == []
