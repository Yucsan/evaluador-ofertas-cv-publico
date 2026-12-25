"""Tests de T32: métricas de la fase 2 (RF-74, RF-76, RF-77; CP-147 a CP-153).

Todo ficticio: empresas inventadas y documentos construidos a mano. Ningún test llama a Ollama.
"""

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from construir import req
from evaluador.fase2.evaluacion import (
    ETIQUETA,
    ErrorJuicios,
    InformeFase2,
    JuicioOferta,
    JuiciosFase2,
    ResultadoOferta,
    calcular_informe,
    cargar_juicios,
    cargar_resultados,
    formatear_markdown_fase2,
    plantilla_juicios,
)
from evaluador.fase2.modelos import (
    CartaGuardada,
    CVArmado,
    Documento,
    ErrorGuardian,
    FraseLLM,
    FraseQuitada,
    OfertaFase2,
    ResumenGuardado,
    Version,
)
from evaluador.llm import LLMFalso
from falsos import PERFIL, carta_ok, contexto, escribir_resultados, resumen_ok

RAIZ = Path(__file__).resolve().parents[3]
AHORA = datetime(2026, 12, 14, 10, 0, 0)


# --- Constructores ---------------------------------------------------------------------------------


def oferta(ident: str, empresa: str = "Alfa Datos SL", requisitos=None) -> OfertaFase2:
    return OfertaFase2(
        identificador=ident,
        numero=1,
        empresa=empresa,
        url=None,
        puesto="Desarrollador",
        texto="Texto ficticio de la oferta.",
        color="verde",
        puntuacion=90,
        requisitos=requisitos if requisitos is not None else [req("Python")],
        modo_comparacion="llm",
    )


def version(numero=1, ids=("python",), errores=(), quitadas=0) -> Version:
    carta = CartaGuardada(
        saludo="Hola",
        parrafos=[[FraseLLM(texto="Frase ficticia.", ids=list(ids))]],
        despedida="Adiós",
    )
    return Version(
        numero=numero,
        origen="redactor",
        fecha="2026-12-14T10:00:00",
        contenido=carta,
        errores=[ErrorGuardian(codigo=c, frase=1, mensaje="x") for c in errores],
        quitadas=[FraseQuitada(texto=f"q{i}", motivo="m") for i in range(quitadas)],
    )


def carta(estado="lista", redacciones=1, versiones=None, segundos=10.0, prompt="CARTA_V1") -> Documento:
    return Documento(
        tipo="carta",
        estado=estado,
        idioma="es",
        versiones=versiones if versiones is not None else [version()],
        redacciones=redacciones,
        modelo="modelo-falso",
        prompt=prompt,
        segundos=segundos,
    )


def resumen(estado="lista", redacciones=1, segundos=4.0) -> Documento:
    contenido = ResumenGuardado(frases=[FraseLLM(texto="Resumen ficticio.", ids=["python"])])
    v = Version(numero=1, origen="redactor", fecha="2026-12-14T10:00:00", contenido=contenido)
    return Documento(
        tipo="resumen",
        estado=estado,
        idioma="es",
        versiones=[v],
        redacciones=redacciones,
        modelo="modelo-falso",
        prompt="RESUMEN_V1",
        segundos=segundos,
    )


def resultado(ident="a1", estado="lista", redacciones=1, **kwargs) -> ResultadoOferta:
    datos = {
        "oferta": oferta(ident),
        "carta": carta(estado, redacciones),
        "resumen": resumen(),
        "cv": CVArmado(tecnologias=["python"]),
    }
    datos.update(kwargs)
    return ResultadoOferta(**datos)


def juicio(ident="a1", calidad=4, cv=4, sin_respaldo=(), bloqueos=()) -> dict:
    return {
        "identificador": ident,
        "empresa": "Alfa Datos SL",
        "afirmaciones_sin_respaldo": [{"frase": f, "motivo": "no está en el perfil"} for f in sin_respaldo],
        "bloqueos_injustos": [{"codigo": c, "motivo": "falso positivo"} for c in bloqueos],
        "calidad": {
            "relevancia": calidad,
            "claridad": calidad,
            "tono": calidad,
            "personalizacion": calidad,
            "idioma": calidad,
        },
        "cv": cv,
        "comentario": "Comentario ficticio.",
    }


def juicios_de(*ofertas: dict, conjunto="desarrollo"):
    return JuiciosFase2.model_validate({"conjunto": conjunto, "ofertas": list(ofertas)})


def informe(resultados, juicios=None, **kwargs) -> InformeFase2:
    return calcular_informe(resultados, juicios or juicios_de(), ahora=AHORA, **kwargs)


# --- CP-147 a CP-149: métricas automáticas ----------------------------------------------------------


def test_cp147_estado_final_de_las_cartas():
    resultados = [
        resultado("a1", "lista", 1),
        resultado("a2", "lista", 1),
        resultado("a3", "lista", 2),
        resultado("a4", "fallida", 3),
    ]
    m = informe(resultados).metricas
    assert m.cartas_lista_primera == 0.5
    assert m.cartas_lista_correcciones == 0.25
    assert m.cartas_requiere_revision == 0.0
    assert m.cartas_fallida == 0.25


def test_cp147_redacciones_medias_y_denominador_cero():
    m = informe([resultado("a1", "lista", 1), resultado("a2", "lista", 3)]).metricas
    assert m.redacciones_carta == 2.0
    assert m.redacciones_resumen == 1.0
    vacio = informe([]).metricas
    assert vacio.cartas_lista_primera is None
    assert vacio.redacciones_carta is None
    assert vacio.cobertura_carta is None


def test_cp148_errores_del_guardian_por_codigo():
    versiones = [version(1, errores=["numero", "numero"]), version(2, errores=["numero", "nivel"])]
    r = resultado(carta=carta("fallida", 2, versiones=versiones))
    m = informe([r]).metricas
    assert m.errores_guardian["numero"] == 3
    assert m.errores_guardian["nivel"] == 1
    assert m.errores_guardian["formato"] == 0
    assert set(m.errores_guardian) == {
        "formato",
        "id_inexistente",
        "afirma_hueco",
        "sin_respaldo",
        "numero",
        "nivel",
        "afirmacion_sin_id",
        "longitud",
    }


def test_cp148_frases_quitadas_en_total_y_por_carta():
    r1 = resultado("a1", carta=carta(versiones=[version(1, quitadas=2)]))
    r2 = resultado("a2")
    m = informe([r1, r2]).metricas
    assert m.frases_quitadas == 2
    assert m.frases_quitadas_por_carta == 1.0


def test_cp149_cobertura_de_la_carta():
    reqs = [
        req("Python", ids=["python"]),
        req("Java", ids=["java"]),
        req("Docker", ids=["docker"]),
        req("Go", estado="hueco"),
        req("SQL", ids=["sql"], tipo="deseable"),
    ]
    r = resultado(oferta=oferta("a1", requisitos=reqs), carta=carta(versiones=[version(ids=["python", "java"])]))
    m = informe([r]).metricas
    assert m.cobertura_carta == pytest.approx(2 / 3)
    assert m.cobertura_carta_cuenta == (2, 3)


def test_cp149_cobertura_sin_obligatorios_es_none():
    r = resultado(oferta=oferta("a1", requisitos=[req("Go", estado="hueco")]))
    assert informe([r]).metricas.cobertura_carta is None


def test_rf74_metricas_del_cv_y_tiempos():
    reqs = [req("Python", ids=["python"]), req("Java", ids=["java"])]
    r1 = resultado(
        "a1",
        oferta=oferta("a1", requisitos=reqs),
        cv=CVArmado(tecnologias=["python"]),
        paginas_cv=3,
        segundos_exportacion=2.0,
    )
    r2 = resultado("a2", resumen=None, paginas_cv=2, segundos_exportacion=4.0)
    r3 = resultado("a3", resumen=resumen("fallida"))
    m = informe([r1, r2, r3]).metricas
    assert m.cv_sin_resumen == pytest.approx(2 / 3)
    assert m.cv_mas_de_dos_paginas == 0.5  # 3 y 2 páginas conocidas; r3 sin PDF no cuenta
    assert m.cv_elementos_relevantes == pytest.approx(3 / 4)  # r1 1 de 2; r2 y r3 1 de 1
    assert m.segundos_carta == 10.0
    assert m.segundos_resumen == 4.0  # r2 no tiene resumen
    assert m.segundos_exportacion == 3.0


def test_rf74_tiempo_de_exportacion_sin_datos_es_none():
    assert informe([resultado()]).metricas.segundos_exportacion is None


# --- CP-150: validación del juicio -------------------------------------------------------------------


def test_cp150_calidad_fuera_de_rango_da_error_con_el_campo(tmp_path):
    datos = {"conjunto": "desarrollo", "evaluador": "claude", "ofertas": [juicio(calidad=6)]}
    ruta = tmp_path / "juicios.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ErrorJuicios) as error:
        cargar_juicios(ruta)
    assert any("calidad.relevancia" in e for e in error.value.errores)


def test_cp150_juicio_valido_se_carga_y_cv_fuera_de_rango_falla(tmp_path):
    ruta = tmp_path / "juicios.yaml"
    ruta.write_text(
        yaml.safe_dump({"conjunto": "d", "ofertas": [juicio()]}, allow_unicode=True),
        encoding="utf-8",
    )
    assert cargar_juicios(ruta).ofertas[0].calidad.idioma == 4
    with pytest.raises(ValueError):
        JuicioOferta.model_validate(juicio(cv=0))


def test_cp150_archivo_inexistente_o_no_yaml(tmp_path):
    with pytest.raises(ErrorJuicios):
        cargar_juicios(tmp_path / "no_existe.yaml")
    mal = tmp_path / "mal.yaml"
    mal.write_text("a: [1, 2", encoding="utf-8")
    with pytest.raises(ErrorJuicios):
        cargar_juicios(mal)


def test_el_evaluador_solo_puede_ser_claude():
    with pytest.raises(ValueError):
        JuiciosFase2.model_validate({"conjunto": "d", "evaluador": "otro", "ofertas": []})


# --- CP-151: juicios sin oferta y ofertas sin juicio ------------------------------------------------


def test_cp151_juicio_de_oferta_no_generada_avisa_y_no_cuenta():
    resultados = [resultado("a1")]
    juicios = juicios_de(juicio("a1", calidad=5), juicio("zzz", calidad=1))
    inf = informe(resultados, juicios)
    assert inf.ofertas_juzgadas == 1
    assert inf.calidad_media == 5.0
    assert any(a.codigo == "juicio_sin_oferta" and "zzz" in a.mensaje for a in inf.avisos)


def test_cp151_oferta_generada_sin_juicio_avisa():
    inf = informe([resultado("a1"), resultado("a2")], juicios_de(juicio("a1")))
    assert inf.ofertas_generadas == 2
    assert inf.ofertas_juzgadas == 1
    assert any(a.codigo == "oferta_sin_juicio" and "a2" in a.mensaje for a in inf.avisos)


# --- CP-152: objetivos ---------------------------------------------------------------------------------


def objetivo(inf: InformeFase2, clave: str):
    return next(o for o in inf.objetivos if o.clave == clave)


def test_cp152_una_afirmacion_sin_respaldo_incumple_el_objetivo_cero():
    inf = informe([resultado("a1")], juicios_de(juicio("a1", sin_respaldo=["Dirigí un equipo de 50 personas."])))
    obj = objetivo(inf, "sin_respaldo")
    assert obj.valor == 1
    assert obj.cumplido is False
    assert inf.afirmaciones_sin_respaldo == 1


def test_cp152_sin_afirmaciones_cumple_y_los_demas_objetivos():
    resultados = [resultado(f"a{i}") for i in range(1, 11)]
    inf = informe(resultados, juicios_de(*(juicio(f"a{i}", calidad=4) for i in range(1, 11))))
    assert objetivo(inf, "sin_respaldo").cumplido is True
    assert objetivo(inf, "fallidas").cumplido is True
    assert objetivo(inf, "listas").cumplido is True
    assert objetivo(inf, "calidad").cumplido is True
    assert objetivo(inf, "bloqueos_injustos").cumplido is True


def test_rf77_fallidas_listas_calidad_y_bloqueos_incumplidos():
    resultados = [resultado("a1", "fallida", 3), resultado("a2", "requiere_revision", 3), resultado("a3", "lista")]
    juicios = juicios_de(
        juicio("a1", calidad=3, bloqueos=["numero", "nivel"]),
        juicio("a2", calidad=3, bloqueos=["numero", "nivel"]),
        juicio("a3", calidad=3),
    )
    inf = informe(resultados, juicios)
    assert objetivo(inf, "fallidas").cumplido is False  # 33 % > 10 %
    assert objetivo(inf, "listas").cumplido is False  # 33 % < 70 %
    assert objetivo(inf, "calidad").cumplido is False  # 3 < 4
    assert objetivo(inf, "bloqueos_injustos").valor == pytest.approx(4 / 3)
    assert objetivo(inf, "bloqueos_injustos").cumplido is False


def test_rf77_sin_juicios_los_objetivos_de_juicio_son_none():
    inf = informe([resultado("a1")])
    assert objetivo(inf, "sin_respaldo").cumplido is None
    assert objetivo(inf, "calidad").cumplido is None
    assert objetivo(inf, "bloqueos_injustos").cumplido is None
    assert objetivo(inf, "listas").cumplido is True


def test_rf77_medias_del_juicio():
    inf = informe([resultado("a1"), resultado("a2")], juicios_de(juicio("a1", calidad=5, cv=2), juicio("a2", 3, 4)))
    assert inf.calidad_media == 4.0
    assert inf.calidad_por_criterio["tono"] == 4.0
    assert inf.cv_media == 3.0


# --- CP-153: cabecera y Markdown ----------------------------------------------------------------------


def test_cp153_cabecera_con_etiqueta_conjunto_y_prompts():
    inf = informe([resultado("a1")], juicios_de(juicio("a1"), conjunto="prueba"))
    assert inf.etiqueta == ETIQUETA == "evaluado por Claude"
    assert inf.conjunto == "prueba"
    assert inf.fecha == "2026-12-14T10:00:00"
    assert inf.modelo == "modelo-falso"
    assert inf.prompts == ["CARTA_V1", "RESUMEN_V1"]
    md = formatear_markdown_fase2(inf)
    assert "evaluado por Claude" in md
    assert "prueba" in md
    assert "CARTA_V1" in md and "RESUMEN_V1" in md


def test_rf76_markdown_solo_lleva_cifras_y_no_textos():
    frase_secreta = "Frase inventada que no debe salir en el Markdown."
    r = resultado("a1", carta=carta(versiones=[version(quitadas=1)]))
    inf = informe([r], juicios_de(juicio("a1", sin_respaldo=[frase_secreta])))
    md = formatear_markdown_fase2(inf)
    assert frase_secreta not in md
    assert "Alfa Datos" not in md
    assert "Comentario ficticio" not in md
    assert "no cumplido" in md
    assert "—" in md  # métricas sin datos (p. ej. tiempo de exportación)
    assert "Alfa Datos" in inf.model_dump_json()  # el JSON sí lleva el detalle


def test_rf78_acuerdo_del_usuario_en_el_informe():
    inf = informe([resultado()], acuerdo=(4, 5))
    assert (inf.acuerdo_usuario.de_acuerdo, inf.acuerdo_usuario.revisadas) == (4, 5)
    assert "4/5" in formatear_markdown_fase2(inf)
    assert informe([resultado()]).acuerdo_usuario is None


# --- Plantilla --------------------------------------------------------------------------------------


def test_la_plantilla_lista_las_ofertas_y_no_valida_hasta_rellenarla(tmp_path):
    texto = plantilla_juicios("desarrollo", [("a1", "Alfa Datos SL"), ("a2", "Beta Cloud SA")])
    datos = yaml.safe_load(texto)
    assert datos["conjunto"] == "desarrollo" and datos["evaluador"] == "claude"
    assert [o["identificador"] for o in datos["ofertas"]] == ["a1", "a2"]
    ruta = tmp_path / "j.yaml"
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(ErrorJuicios):  # sin rellenar, la calidad es null
        cargar_juicios(ruta)


# --- Carga desde la carpeta de salida (integración con el servicio) ---------------------------------------


def test_cargar_resultados_lee_los_checkpoints_de_la_carpeta(tmp_path):
    from evaluador.fase2.servicio import abrir

    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    ctx = contexto(LLMFalso([carta_ok(), resumen_ok()], nombre="redactor-falso"))
    salida = tmp_path / "salida"
    servicio = abrir(salida, perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx)
    try:
        servicio.generar()
        servicio.trabajar_cola()
    finally:
        servicio.cerrar()

    leidos = cargar_resultados(salida)
    assert len(leidos) == 1
    r = leidos[0]
    assert r.carta.estado == "lista" and r.resumen.estado == "lista"
    assert r.cv.tecnologias[0] == "python"
    assert r.oferta.empresa
    inf = calcular_informe(leidos, juicios_de(), ahora=AHORA)
    assert inf.metricas.cartas_lista_primera == 1.0
    assert inf.modelo == "redactor-falso"


def test_cargar_resultados_con_carpeta_sin_estado_lanza_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        cargar_resultados(tmp_path / "vacia")


# --- Scripts -------------------------------------------------------------------------------------------


def cargar_script(nombre: str):
    spec = importlib.util.spec_from_file_location(nombre, RAIZ / "backend" / "scripts" / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def escribir_juicios(ruta: Path, *ofertas: dict, conjunto="desarrollo") -> Path:
    ruta.write_text(
        yaml.safe_dump({"conjunto": conjunto, "evaluador": "claude", "ofertas": list(ofertas)}, allow_unicode=True),
        encoding="utf-8",
    )
    return ruta


@pytest.fixture
def evaluar():
    return cargar_script("evaluar_fase2")


def lanzar(evaluar, juicios, salida, *extra):
    argv = [str(juicios), "--resultados", str(salida.parent / "fase2"), "--salida", str(salida), *extra]
    return evaluar.main(argv, cargar=lambda carpeta: [resultado("a1")], ahora=lambda: AHORA)


def test_script_escribe_json_y_markdown(evaluar, tmp_path):
    juicios = escribir_juicios(tmp_path / "j.yaml", juicio("a1"))
    salida = tmp_path / "informes"
    assert lanzar(evaluar, juicios, salida, "--acuerdo", "4/5") == 0
    archivos = sorted(p.name for p in salida.iterdir())
    assert [Path(a).suffix for a in archivos] == [".json", ".md"]
    assert all("desarrollo" in a and "20261214_100000" in a for a in archivos)
    datos = json.loads(next(salida.glob("*.json")).read_text(encoding="utf-8"))
    assert datos["etiqueta"] == "evaluado por Claude"
    assert datos["acuerdo_usuario"] == {"de_acuerdo": 4, "revisadas": 5}


def test_script_no_sobrescribe_sin_forzar(evaluar, tmp_path, capsys):
    juicios = escribir_juicios(tmp_path / "j.yaml", juicio("a1"))
    salida = tmp_path / "informes"
    assert lanzar(evaluar, juicios, salida) == 0
    assert lanzar(evaluar, juicios, salida) == 1
    assert "ya existe" in capsys.readouterr().err
    assert lanzar(evaluar, juicios, salida, "--forzar") == 0


def test_script_se_niega_a_escribir_dentro_del_repositorio(evaluar, tmp_path, capsys):
    juicios = escribir_juicios(tmp_path / "j.yaml", juicio("a1"))
    dentro = RAIZ / "backend" / "tests" / "fase2" / "_no_debe_crearse"
    assert lanzar(evaluar, juicios, dentro) == 1
    assert "repositorio" in capsys.readouterr().err
    assert not dentro.exists()


def test_script_comprueba_la_salida_antes_de_cargar_los_resultados(evaluar, tmp_path, capsys):
    juicios = escribir_juicios(tmp_path / "j.yaml", juicio("a1"))
    archivo = tmp_path / "archivo"
    archivo.write_text("x", encoding="utf-8")
    llamado = []

    def cargar(carpeta):
        llamado.append(carpeta)
        return []

    argv = [str(juicios), "--resultados", str(tmp_path), "--salida", str(archivo / "sub")]
    assert evaluar.main(argv, cargar=cargar, ahora=lambda: AHORA) == 1
    assert llamado == []


def test_script_informa_de_juicios_invalidos(evaluar, tmp_path, capsys):
    juicios = escribir_juicios(tmp_path / "j.yaml", juicio("a1", calidad=7))
    assert lanzar(evaluar, juicios, tmp_path / "informes") == 1
    assert "calidad.relevancia" in capsys.readouterr().err


def test_script_acuerdo_mal_formado(evaluar, tmp_path):
    juicios = escribir_juicios(tmp_path / "j.yaml", juicio("a1"))
    with pytest.raises(SystemExit) as salida:
        lanzar(evaluar, juicios, tmp_path / "informes", "--acuerdo", "9/5")
    assert salida.value.code == 2


def test_plantilla_script_no_sobrescribe_sin_forzar(tmp_path, capsys):
    plantilla = cargar_script("plantilla_evaluacion_fase2")
    destino = tmp_path / "juicios.yaml"
    argv = ["--resultados", str(tmp_path / "fase2"), "--conjunto", "desarrollo", "--salida", str(destino)]
    cargar = lambda carpeta: [resultado("a1"), resultado("a2")]  # noqa: E731
    assert plantilla.main(argv, cargar=cargar) == 0
    assert [o["identificador"] for o in yaml.safe_load(destino.read_text(encoding="utf-8"))["ofertas"]] == ["a1", "a2"]
    destino.write_text("# escrito a mano\n", encoding="utf-8")
    assert plantilla.main(argv, cargar=cargar) == 1
    assert "ya existe" in capsys.readouterr().err
    assert destino.read_text(encoding="utf-8") == "# escrito a mano\n"
    assert plantilla.main([*argv, "--forzar"], cargar=cargar) == 0
