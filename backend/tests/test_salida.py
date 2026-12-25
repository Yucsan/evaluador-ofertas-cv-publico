"""Tests de T12: salida por terminal, JSON y Markdown (`evaluador.salida`, diseño §4.8).

Cubre RF-28 a RF-30: CP-63 y CP-64 sobre el informe Markdown, y las piezas de la
tabla de terminal. Las ejecuciones se preparan a mano, sin LLM; las empresas,
citas, `id` y evidencias son ficticios. Los CP de la línea de comandos (CP-33,
CP-36, CP-39, CP-60 a CP-62) están en `test_cli.py`.
"""

from datetime import datetime
from pathlib import Path

import pytest
from evaluador.config import Config
from evaluador.modelos import (
    Aviso,
    Ejecucion,
    OfertaComparada,
    OfertaExtraida,
    OfertaSeparada,
    Perfil,
    RequisitoComparado,
    RequisitoLLM,
    Separacion,
)
from evaluador.salida import (
    ErrorSalida,
    avisos_de,
    comprobar_carpeta,
    config_usada,
    contar_colores,
    formatear_markdown,
    formatear_tabla,
    rutas_resultados,
)
from evaluador.semaforo import evaluar

CONFIG = Config()
RAIZ = Path(__file__).resolve().parents[2]

PERFIL = Perfil.model_validate(
    {
        "tecnologias": [
            {
                "id": "python",
                "nombre": "Python",
                "evidencia": "Proyecto ficticio «riego-inventado»",
                "nivel": "avanzado",
                "anios": 1,
            },
            {"id": "sql", "nombre": "SQL", "evidencia": "Curso ficticio de la Academia Nubaria", "nivel": "intermedio"},
        ],
        "idiomas": [{"id": "ingles", "nombre": "Inglés", "evidencia": "Certificado B1 ficticio", "nivel": "B1"}],
    }
)


def req(estado, cita, tipo="obligatorio", categoria="tecnologia", ids=(), justificacion="justificación de prueba"):
    return RequisitoComparado(
        requisito=RequisitoLLM(cita=cita, tipo=tipo, categoria=categoria),
        estado=estado,
        ids=list(ids),
        justificacion=justificacion,
        candidatos=list(ids),
    )


def comparada(*requisitos, numero=1, empresa="Conservas Inventadas S.L.", avisos_b1=(), avisos_b2=(), estado=None):
    separada = OfertaSeparada(numero=numero, empresa=empresa, url=None, texto="Texto ficticio.", avisos=list(avisos_b1))
    extraida = OfertaExtraida(
        oferta=separada,
        estado="extraida",
        puesto="Programador/a ficticio/a",
        requisitos=[r.requisito for r in requisitos],
        avisos=list(avisos_b2),
        modelo="falso",
        intentos=1,
    )
    if estado == "no_evaluada":
        return OfertaComparada(
            extraida=extraida, estado="no_evaluada", motivo="sin requisitos que comparar", modo="codigo"
        )
    return OfertaComparada(extraida=extraida, estado="comparada", requisitos=list(requisitos), modo="codigo")


def ejecucion(*evaluadas) -> Ejecucion:
    return Ejecucion(
        fecha="2026-12-13T10:30:00",
        modelo="modelo-falso:1b",
        modo_comparacion="codigo",
        perfil="perfil_ficticio.yaml",
        config=config_usada(CONFIG),
        separacion=Separacion(ofertas=[e.comparada.extraida.oferta for e in evaluadas]),
        ofertas=list(evaluadas),
    )


def seccion(md: str, empresa: str) -> str:
    """Texto de la sección de una oferta en el Markdown (hasta la siguiente sección)."""
    inicio = md.index("## ")
    partes = md[inicio:].split("\n## ")
    return next(p for p in partes if empresa in p.splitlines()[0])


# --- RF-30 y CP-63: lo que cumple lleva id y evidencia ---------------------------------


def test_cp63_cumple_con_id_y_evidencia():
    evaluada = evaluar(
        comparada(
            req("cumple", "Experiencia con Python", ids=["python"]),
            req("cumple", "Conocimientos de SQL", ids=["sql"]),
        ),
        CONFIG,
    )
    md = formatear_markdown(ejecucion(evaluada), PERFIL)
    texto = seccion(md, "Conservas Inventadas")
    assert "Experiencia con Python" in texto
    assert "`python`" in texto
    assert "Proyecto ficticio «riego-inventado»" in texto
    assert "`sql`" in texto
    assert "Curso ficticio de la Academia Nubaria" in texto


def test_rf30_parcial_con_id_evidencia_y_justificacion():
    evaluada = evaluar(
        comparada(
            req("parcial", "3 años de Python", ids=["python"], justificacion="pide 3 años; el perfil tiene 1 (python)"),
        ),
        CONFIG,
    )
    texto = seccion(formatear_markdown(ejecucion(evaluada), PERFIL), "Conservas Inventadas")
    assert "pide 3 años; el perfil tiene 1 (python)" in texto
    assert "`python`" in texto
    assert "Proyecto ficticio «riego-inventado»" in texto


def test_rf30_hueco_no_se_presenta_como_cumplido():
    evaluada = evaluar(comparada(req("hueco", "Experiencia con Kubernetes")), CONFIG)
    texto = seccion(formatear_markdown(ejecucion(evaluada), PERFIL), "Conservas Inventadas")
    cumple = texto.split("### Cumple")[1].split("###")[0] if "### Cumple" in texto else ""
    assert "Kubernetes" not in cumple
    assert "Experiencia con Kubernetes" in texto


# --- CP-64: el eliminatorio como motivo del rojo ------------------------------------


def test_cp64_informe_indica_eliminatorio():
    requisitos = [req("cumple", f"Tecnología ficticia {i}", ids=["python"]) for i in range(9)]
    requisitos.append(req("hueco", "Alemán C1 obligatorio", categoria="idioma"))
    evaluada = evaluar(comparada(*requisitos), CONFIG)
    assert evaluada.color == "rojo" and evaluada.puntuacion == 90
    texto = seccion(formatear_markdown(ejecucion(evaluada), PERFIL), "Conservas Inventadas")
    assert "Rojo" in texto
    assert "eliminatorio" in texto.lower()
    assert "Alemán C1 obligatorio" in texto.split("### Eliminatorios")[1].split("###")[0]


# --- RF-27: huecos obligatorios y deseables por separado -----------------------------


def test_rf27_huecos_obligatorios_y_deseables_separados():
    evaluada = evaluar(
        comparada(
            req("cumple", "Experiencia con Python", ids=["python"]),
            req("hueco", "Experiencia con Kubernetes"),
            req("hueco", "Conocimientos de Terraform", tipo="deseable"),
        ),
        CONFIG,
    )
    texto = seccion(formatear_markdown(ejecucion(evaluada), PERFIL), "Conservas Inventadas")
    obligatorios = texto.split("### Huecos obligatorios")[1].split("###")[0]
    deseables = texto.split("### Huecos deseables")[1].split("###")[0]
    assert "Kubernetes" in obligatorios and "Terraform" not in obligatorios
    assert "Terraform" in deseables and "Kubernetes" not in deseables
    # Orden del diseño §4.8: eliminatorios, huecos obligatorios, parciales, cumple, huecos deseables, avisos.
    assert texto.index("### Huecos obligatorios") < texto.index("### Cumple") < texto.index("### Huecos deseables")


# --- Avisos de los bloques 1 y 2 juntos (D23) ----------------------------------------


def test_avisos_juntan_bloque_1_y_extraccion():
    evaluada = evaluar(
        comparada(
            req("cumple", "Experiencia con Python", ids=["python"]),
            avisos_b1=[Aviso(codigo="cortada", mensaje="Posiblemente cortada (120 caracteres)")],
            avisos_b2=[Aviso(codigo="cita_no_encontrada", mensaje="cita descartada: «inventada»")],
        ),
        CONFIG,
    )
    assert [a.codigo for a in avisos_de(evaluada)] == ["cortada", "cita_no_encontrada"]
    texto = seccion(formatear_markdown(ejecucion(evaluada), PERFIL), "Conservas Inventadas")
    assert "Posiblemente cortada" in texto and "cita descartada" in texto
    # La última columna de la tabla es el número de avisos.
    assert formatear_tabla([evaluada]).splitlines()[-1].rstrip().endswith(" 2")


# --- RF-28: tabla de terminal y recuento ---------------------------------------------


def test_rf28_tabla_ordenada_por_color_y_puntuacion():
    roja = evaluar(comparada(req("hueco", "Experiencia con Kubernetes"), numero=1, empresa="Roja Ficticia"), CONFIG)
    verde = evaluar(
        comparada(req("cumple", "Experiencia con Python", ids=["python"]), numero=2, empresa="Verde Ficticia"), CONFIG
    )
    gris = evaluar(comparada(numero=3, empresa="Gris Ficticia", estado="no_evaluada"), CONFIG)
    tabla = formatear_tabla([roja, gris, verde])
    assert tabla.index("Verde Ficticia") < tabla.index("Roja Ficticia") < tabla.index("Gris Ficticia")
    cabecera = tabla.splitlines()[0]
    for columna in ("N.º", "Empresa", "Puesto", "Color", "Puntuación", "Huecos oblig.", "Avisos"):
        assert columna in cabecera
    assert "🟢" in tabla and "🔴" in tabla and "⚪" in tabla
    assert contar_colores([roja, gris, verde]) == {"verde": 1, "ambar": 0, "rojo": 1, "gris": 1}


def test_rf28_gris_muestra_motivo_en_markdown():
    gris = evaluar(comparada(numero=3, empresa="Gris Ficticia", estado="no_evaluada"), CONFIG)
    texto = seccion(formatear_markdown(ejecucion(gris), PERFIL), "Gris Ficticia")
    assert "sin requisitos que comparar" in texto


def test_rf29_markdown_lleva_fecha_modelo_umbrales_y_perfil():
    evaluada = evaluar(comparada(req("cumple", "Experiencia con Python", ids=["python"])), CONFIG)
    md = formatear_markdown(ejecucion(evaluada), PERFIL)
    cabecera = md.split("\n## ")[0]
    for texto in ("2026-12-13", "modelo-falso:1b", "perfil_ficticio.yaml", "codigo", "80", "50"):
        assert texto in cabecera


# --- RF-29: nombres de archivo y carpeta de salida ------------------------------------


def test_rf29_nombres_con_fecha_y_hora(tmp_path):
    json_, md = rutas_resultados(tmp_path, datetime(2026, 12, 13, 10, 30, 5))
    assert json_ == tmp_path / "evaluacion_20261213_103005.json"
    assert md == tmp_path / "evaluacion_20261213_103005.md"


def test_rf29_carpeta_dentro_del_repo_se_rechaza():
    with pytest.raises(ErrorSalida) as error:
        comprobar_carpeta(RAIZ / "data" / "salida_no_permitida", RAIZ)
    assert "dentro del repositorio" in str(error.value)


def test_rf29_carpeta_resultados_del_repo_se_permite_con_aviso():
    # `resultados/` está en .gitignore (RF-29): sirve para la demo con datos ficticios.
    aviso = comprobar_carpeta(RAIZ / "resultados" / "demo", RAIZ)
    assert aviso is not None and "resultados" in aviso


def test_rf29_carpeta_fuera_del_repo_sin_aviso(tmp_path):
    assert comprobar_carpeta(tmp_path / "salida", RAIZ) is None
